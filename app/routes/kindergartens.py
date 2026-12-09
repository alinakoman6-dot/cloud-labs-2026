from flask import Blueprint, jsonify

from app import db, serialize

bp = Blueprint("kindergartens", __name__)


@bp.get("/kindergartens")
def list_kindergartens():
    """Список садочків з адресами
    ---
    tags: [kindergartens]
    responses:
      200: {description: Масив садочків}
    """
    rows = db.fetch_all(
        "SELECT k.kindergarten_id, k.name, k.phone, a.city, a.district, a.street, a.building "
        "FROM kindergartens k JOIN addresses a ON a.address_id = k.address_id "
        "ORDER BY k.kindergarten_id")
    return jsonify(serialize.rows(rows))


@bp.get("/kindergartens/<int:kindergarten_id>")
def get_kindergarten(kindergarten_id):
    """Один садочок
    ---
    tags: [kindergartens]
    parameters:
      - {in: path, name: kindergarten_id, type: integer, required: true}
    responses:
      200: {description: Дані садочка}
      404: {description: Не знайдено}
    """
    row = db.fetch_one(
        "SELECT k.kindergarten_id, k.name, k.phone, a.city, a.district, a.street, a.building "
        "FROM kindergartens k JOIN addresses a ON a.address_id = k.address_id "
        "WHERE k.kindergarten_id = %s", (kindergarten_id,))
    if row is None:
        return jsonify(error="kindergarten not found"), 404
    return jsonify(serialize.row(row))


@bp.get("/kindergartens/<int:kindergarten_id>/groups")
def get_groups(kindergarten_id):
    """Групи садочка
    ---
    tags: [kindergartens]
    parameters:
      - {in: path, name: kindergarten_id, type: integer, required: true}
    responses:
      200: {description: Масив груп}
    """
    rows = db.fetch_all("SELECT group_id, name FROM child_groups WHERE kindergarten_id = %s "
                        "ORDER BY group_id", (kindergarten_id,))
    return jsonify(serialize.rows(rows))
