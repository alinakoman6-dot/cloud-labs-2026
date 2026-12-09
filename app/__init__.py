"""Kindergarten REST API — Flask-застосунок для лабораторних з хмарних технологій."""
import logging
import os

from flasgger import Swagger
from flask import Flask, jsonify

from app.config import Config

SWAGGER_TEMPLATE = {
    "swagger": "2.0",
    "info": {
        "title": "Kindergarten REST API",
        "description": (
            "REST API дитячих садочків (схема з курсу «Бази даних і знань»). "
            "Операції читання відкриті; операції запису потребують JWT: "
            "отримайте токен через POST /auth/login і натисніть Authorize."
        ),
        "version": Config.APP_VERSION,
    },
    "securityDefinitions": {
        "Bearer": {
            "type": "apiKey",
            "name": "Authorization",
            "in": "header",
            "description": "Введіть: Bearer <JWT>",
        }
    },
}

SWAGGER_CONFIG = {
    "headers": [],
    "specs": [{"endpoint": "apispec", "route": "/apispec.json",
               "rule_filter": lambda rule: True, "model_filter": lambda tag: True}],
    "static_url_path": "/flasgger_static",
    "swagger_ui": True,
    "specs_route": "/apidocs/",
}


def create_app() -> Flask:
    logging.basicConfig(
        level=os.environ.get("LOG_LEVEL", "INFO"),
        format='{"time":"%(asctime)s","level":"%(levelname)s","logger":"%(name)s","message":"%(message)s"}',
    )
    app = Flask(__name__)
    app.json.ensure_ascii = False
    app.json.sort_keys = False

    if not Config.JWT_SECRET:
        raise RuntimeError("JWT_SECRET is not set")

    Swagger(app, template=SWAGGER_TEMPLATE, config=SWAGGER_CONFIG)

    from app.routes.admin import bp as admin_bp
    from app.routes.auth import bp as auth_bp
    from app.routes.children import bp as children_bp
    from app.routes.employees import bp as employees_bp
    from app.routes.health import bp as health_bp
    from app.routes.kindergartens import bp as kindergartens_bp

    for bp in (health_bp, auth_bp, children_bp, employees_bp, kindergartens_bp, admin_bp):
        app.register_blueprint(bp)

    @app.errorhandler(404)
    def not_found(_):
        return jsonify(error="not found"), 404

    @app.errorhandler(405)
    def method_not_allowed(_):
        return jsonify(error="method not allowed"), 405

    @app.errorhandler(Exception)
    def unhandled(exc):
        app.logger.exception("unhandled error: %s", exc)
        return jsonify(error="internal server error"), 500

    return app
