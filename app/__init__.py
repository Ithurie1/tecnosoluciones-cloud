"""TecnoSoluciones Global - prototipo de solución empresarial en Azure.

Fábrica de la aplicación Flask. La configuración se toma de variables de
entorno para que el mismo código funcione en local (SQLite) y en Azure
(App Service + PostgreSQL Flexible Server + Blob Storage).
"""
import logging
import os

import flask

from .models import db

log = logging.getLogger("app")
_telemetry_ready = False


def _configure_telemetry() -> None:
    """Activa Application Insights UNA sola vez y ANTES de crear la app.

    La instrumentación de OpenTelemetry reemplaza la clase flask.Flask; por eso
    la app se crea después con flask.Flask (ya instrumentada). Así se registran
    las solicitudes y el CLI de Flask reconoce la aplicación.
    """
    global _telemetry_ready
    logging.basicConfig(
        level=os.getenv("LOG_LEVEL", "INFO"),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    # Las trazas HTTP del propio SDK de Azure son ruido en los registros.
    logging.getLogger("azure").setLevel(logging.WARNING)
    conn = os.getenv("APPLICATIONINSIGHTS_CONNECTION_STRING")
    if conn and not _telemetry_ready:
        try:
            from azure.monitor.opentelemetry import configure_azure_monitor

            configure_azure_monitor(connection_string=conn, logger_name="app")
            _telemetry_ready = True
            log.info("Application Insights habilitado")
        except Exception as exc:  # pragma: no cover - solo en Azure
            log.warning("No se pudo iniciar Application Insights: %s", exc)


def _database_url() -> str:
    url = os.getenv("DATABASE_URL")
    if url:
        # Azure/Heroku a veces entregan postgres:// ; SQLAlchemy exige postgresql://
        return url.replace("postgres://", "postgresql://", 1)
    return "sqlite:///" + os.path.join(os.getcwd(), "tecnosoluciones.db")


def _version() -> str:
    """El pipeline escribe el SHA del commit en VERSION; así se ve qué está desplegado."""
    path = os.path.join(os.path.dirname(os.path.dirname(__file__)), "VERSION")
    if os.path.exists(path):
        with open(path) as fh:
            return fh.read().strip()[:40]
    return os.getenv("APP_VERSION", "local")


def create_app(test_config: dict | None = None) -> flask.Flask:
    _configure_telemetry()
    app = flask.Flask(__name__)
    app.config.update(
        SECRET_KEY=os.getenv("SECRET_KEY", "solo-para-desarrollo-local"),
        SQLALCHEMY_DATABASE_URI=_database_url(),
        SQLALCHEMY_ENGINE_OPTIONS={"pool_pre_ping": True},
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=os.getenv("FLASK_ENV_AZURE") == "1",
        MAX_CONTENT_LENGTH=2 * 1024 * 1024,  # imágenes de hasta 2 MB
        APP_VERSION=_version(),
    )
    if test_config:
        app.config.update(test_config)

    db.init_app(app)

    from .cli import register_cli
    from .routes import bp

    app.register_blueprint(bp)
    register_cli(app)

    @app.after_request
    def security_headers(resp):
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("X-Frame-Options", "DENY")
        resp.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        if app.config["SESSION_COOKIE_SECURE"]:
            resp.headers.setdefault(
                "Strict-Transport-Security", "max-age=31536000; includeSubDomains"
            )
        return resp

    return app
