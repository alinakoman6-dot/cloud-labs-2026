import datetime as dt
import json
import uuid

import pymysql
from flask import Blueprint, jsonify, request

from app import cache, db, serialize
from app.auth import jwt_required
from app.config import Config
from app.idempotency import idempotent
from app.redis_client import get_redis

bp = Blueprint("children", __name__)

LIST_PREFIX = "children:list:"


def _validate_child(body, partial=False):
    errors = {}
    for field in ("first_name", "last_name"):
        value = body.get(field)
        if value is None:
            if not partial:
                errors[field] = "required"
        elif not isinstance(value, str) or not 1 <= len(value.strip()) <= 60:
            errors[field] = "must be a string of 1..60 characters"
    birth = body.get("birth_date")
    if birth is None:
        if not partial:
            errors["birth_date"] = "required"
    else:
        try:
            dt.date.fromisoformat(str(birth))
        except ValueError:
            errors["birth_date"] = "must be a date in format YYYY-MM-DD"
    return errors


@bp.get("/children")
def list_children():
    """Список вихованців (найновіші першими). Кешується за схемою cache-aside.
    ---
    tags: [children]
    parameters:
      - {in: query, name: limit, type: integer, default: 50, maximum: 200}
    responses:
      200:
        description: Масив вихованців. Заголовок X-Cache — HIT / MISS / BYPASS.
    """
    limit = max(1, min(request.args.get("limit", default=50, type=int), 200))

    def load():
        return serialize.rows(db.fetch_all(
            "SELECT child_id, first_name, last_name, birth_date FROM children "
            "ORDER BY child_id DESC LIMIT %s", (limit,)))

    data, status = cache.get_or_load(f"{LIST_PREFIX}{limit}", load)
    resp = jsonify(data)
    resp.headers["X-Cache"] = status
    return resp


@bp.get("/children/<int:child_id>")
def get_child(child_id):
    """Один вихованець разом з групою та садочком
    ---
    tags: [children]
    parameters:
      - {in: path, name: child_id, type: integer, required: true}
    responses:
      200: {description: Дані вихованця}
      404: {description: Не знайдено}
    """
    child = db.fetch_one(
        "SELECT c.child_id, c.first_name, c.last_name, c.birth_date, "
        "       g.name AS group_name, k.name AS kindergarten "
        "FROM children c "
        "LEFT JOIN child_enrollment e ON e.child_id = c.child_id AND e.end_date IS NULL "
        "LEFT JOIN child_groups g ON g.group_id = e.group_id "
        "LEFT JOIN kindergartens k ON k.kindergarten_id = g.kindergarten_id "
        "WHERE c.child_id = %s LIMIT 1", (child_id,))
    if child is None:
        return jsonify(error="child not found"), 404
    return jsonify(serialize.row(child))


@bp.get("/children/<int:child_id>/parents")
def get_child_parents(child_id):
    """Батьки вихованця
    ---
    tags: [children]
    parameters:
      - {in: path, name: child_id, type: integer, required: true}
    responses:
      200: {description: Масив батьків}
    """
    rows = db.fetch_all(
        "SELECT p.parent_id, p.first_name, p.last_name, p.phone_number, p.email, cp.relation_type "
        "FROM parents p JOIN child_parents cp ON cp.parent_id = p.parent_id "
        "WHERE cp.child_id = %s ORDER BY p.parent_id", (child_id,))
    return jsonify(serialize.rows(rows))


@bp.post("/children")
@jwt_required
@idempotent
def create_child():
    """Створити вихованця (потрібен JWT; підтримує Idempotency-Key)
    ---
    tags: [children]
    security: [{Bearer: []}]
    parameters:
      - {in: header, name: Idempotency-Key, type: string, required: false}
      - in: body
        name: body
        required: true
        schema:
          type: object
          required: [first_name, last_name, birth_date]
          properties:
            first_name: {type: string, example: Тарас}
            last_name: {type: string, example: Коваленко}
            birth_date: {type: string, format: date, example: "2021-03-15"}
    responses:
      201: {description: Створено}
      400: {description: Помилка валідації}
      401: {description: Немає або недійсний токен}
    """
    body = request.get_json(silent=True) or {}
    errors = _validate_child(body)
    if errors:
        return jsonify(error="validation failed", fields=errors), 400
    new_id, _ = db.execute(
        "INSERT INTO children (first_name, last_name, birth_date) VALUES (%s, %s, %s)",
        (body["first_name"].strip(), body["last_name"].strip(), body["birth_date"]))
    if Config.CACHE_INVALIDATE_ON_WRITE:
        cache.invalidate_prefix(LIST_PREFIX)
    resp = jsonify(child_id=new_id, first_name=body["first_name"].strip(),
                   last_name=body["last_name"].strip(), birth_date=body["birth_date"])
    resp.status_code = 201
    resp.headers["Location"] = f"/children/{new_id}"
    return resp


@bp.put("/children/<int:child_id>")
@jwt_required
def update_child(child_id):
    """Оновити вихованця (потрібен JWT)
    ---
    tags: [children]
    security: [{Bearer: []}]
    parameters:
      - {in: path, name: child_id, type: integer, required: true}
      - in: body
        name: body
        schema:
          type: object
          properties:
            first_name: {type: string}
            last_name: {type: string}
            birth_date: {type: string, format: date}
    responses:
      200: {description: Оновлено}
      404: {description: Не знайдено}
    """
    body = request.get_json(silent=True) or {}
    errors = _validate_child(body, partial=True)
    fields = {k: body[k] for k in ("first_name", "last_name", "birth_date") if k in body}
    if errors or not fields:
        return jsonify(error="validation failed", fields=errors or {"body": "nothing to update"}), 400
    sets = ", ".join(f"{k} = %s" for k in fields)
    _, count = db.execute(f"UPDATE children SET {sets} WHERE child_id = %s",
                          (*fields.values(), child_id))
    row = db.fetch_one("SELECT child_id, first_name, last_name, birth_date FROM children "
                       "WHERE child_id = %s", (child_id,))
    if row is None:
        return jsonify(error="child not found"), 404
    if Config.CACHE_INVALIDATE_ON_WRITE:
        cache.invalidate_prefix(LIST_PREFIX)
    return jsonify(serialize.row(row))


@bp.delete("/children/<int:child_id>")
@jwt_required
def delete_child(child_id):
    """Видалити вихованця (потрібен JWT)
    ---
    tags: [children]
    security: [{Bearer: []}]
    parameters:
      - {in: path, name: child_id, type: integer, required: true}
    responses:
      204: {description: Видалено}
      404: {description: Не знайдено}
      409: {description: Є пов'язані записи (зарахування в групу)}
    """
    try:
        _, count = db.execute("DELETE FROM children WHERE child_id = %s", (child_id,))
    except pymysql.err.IntegrityError:
        return jsonify(error="child has related enrollment records"), 409
    if count == 0:
        return jsonify(error="child not found"), 404
    if Config.CACHE_INVALIDATE_ON_WRITE:
        cache.invalidate_prefix(LIST_PREFIX)
    return "", 204


# ---------- Lab 2, бонус 6: асинхронний запис через чергу SQS ----------

@bp.post("/children/async")
@jwt_required
def create_child_async():
    """Поставити створення вихованця в чергу (202 Accepted)
    ---
    tags: [children]
    security: [{Bearer: []}]
    parameters:
      - in: body
        name: body
        required: true
        schema:
          type: object
          properties:
            first_name: {type: string}
            last_name: {type: string}
            birth_date: {type: string, format: date}
    responses:
      202: {description: Прийнято в чергу; статус — за адресою з заголовка Location}
      400: {description: Помилка валідації}
      503: {description: Черга не налаштована}
    """
    if not Config.QUEUE_URL:
        return jsonify(error="queue is not configured"), 503
    body = request.get_json(silent=True) or {}
    errors = _validate_child(body)
    if errors:
        return jsonify(error="validation failed", fields=errors), 400

    from app.queue import send_message  # boto3 імпортуємо лише за потреби

    op_id = str(uuid.uuid4())
    r = get_redis()
    if r is not None:
        r.set(f"op:{op_id}", json.dumps({"status": "queued"}), ex=86400)
    send_message({"op_id": op_id, "type": "create_child", "payload": {
        "first_name": body["first_name"].strip(),
        "last_name": body["last_name"].strip(),
        "birth_date": body["birth_date"],
    }})
    resp = jsonify(op_id=op_id, status="queued", status_url=f"/operations/{op_id}")
    resp.status_code = 202
    resp.headers["Location"] = f"/operations/{op_id}"
    return resp


@bp.get("/operations/<op_id>")
def get_operation(op_id):
    """Статус асинхронної операції
    ---
    tags: [children]
    parameters:
      - {in: path, name: op_id, type: string, required: true}
    responses:
      200: {description: "queued | done (з child_id) | failed"}
      404: {description: Невідома операція}
    """
    r = get_redis()
    raw = r.get(f"op:{op_id}") if r is not None else None
    if raw is None:
        row = db.fetch_one("SELECT child_id FROM async_operations WHERE op_id = %s", (op_id,))
        if row is None:
            return jsonify(error="operation not found"), 404
        return jsonify(op_id=op_id, status="done", child_id=row["child_id"])
    return jsonify(op_id=op_id, **json.loads(raw))
