from flask import Blueprint, jsonify

from app import db, serialize

bp = Blueprint("employees", __name__)

_BASE = (
    "SELECT e.employee_id, e.first_name, e.last_name, e.email, e.phone_number, e.hire_date, "
    "       e.fire_date, k.name AS kindergarten, "
    "       (SELECT p.title FROM employee_positions ep JOIN positions p ON p.position_id = ep.position_id "
    "         WHERE ep.employee_id = e.employee_id ORDER BY ep.start_date DESC LIMIT 1) AS position "
    "FROM employees e JOIN kindergartens k ON k.kindergarten_id = e.kindergarten_id "
)


@bp.get("/employees")
def list_employees():
    """Список працівників з поточною посадою
    ---
    tags: [employees]
    responses:
      200: {description: Масив працівників}
    """
    return jsonify(serialize.rows(db.fetch_all(_BASE + "ORDER BY e.employee_id")))


@bp.get("/employees/<int:employee_id>")
def get_employee(employee_id):
    """Один працівник
    ---
    tags: [employees]
    parameters:
      - {in: path, name: employee_id, type: integer, required: true}
    responses:
      200: {description: Дані працівника}
      404: {description: Не знайдено}
    """
    row = db.fetch_one(_BASE + "WHERE e.employee_id = %s", (employee_id,))
    if row is None:
        return jsonify(error="employee not found"), 404
    return jsonify(serialize.row(row))
