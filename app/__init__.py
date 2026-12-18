"""Agri Directs Flask application package.

This module creates the Flask application and keeps a compatibility layer for
older imports without forcing a circular dependency during package import.
"""

from pathlib import Path
from datetime import datetime
import time
import re
import json
from urllib.parse import urlsplit

from flask import Flask, abort, g, jsonify, request, session, url_for
from sqlalchemy.exc import SQLAlchemyError

from .config import Config
from .extensions import bcrypt, db, limiter, login_manager, mail, migrate
from .models.database import update_analytics
from .services.auth_service import get_active_user_role
from .services.audit_service import record_request_event, should_audit_request
from .services.slow_query_monitor import install_slow_query_monitor

BASE_DIR = Path(__file__).resolve().parent.parent
DB_PATH = BASE_DIR / "database.db"


def create_app(config_overrides=None):
    """Create and configure the Flask app instance."""
    app = Flask(
        __name__,
        template_folder=str(BASE_DIR / "app" / "templates"),
        static_folder=str(BASE_DIR / "app" / "static"),
    )
    app.config.from_object(Config)
    if config_overrides:
        app.config.update(config_overrides)
    app.config.setdefault("CSRF_ENFORCE_ORIGIN", True)
    app.config.setdefault("CSRF_ENFORCE_IN_TESTS", False)
    Config.validate(app.config)
    app.config.setdefault("UPLOAD_FOLDER", str(BASE_DIR / "uploads"))
    app.secret_key = app.config["SECRET_KEY"]
    tab_id_pattern = re.compile(r"^[A-Za-z0-9_-]{16,128}$")
    tab_session_table_ready = False

    def tab_session_table():
        nonlocal tab_session_table_ready
        if tab_session_table_ready:
            return
        conn = get_db()
        cur = conn.cursor()
        cur.execute("""
        CREATE TABLE IF NOT EXISTS tab_sessions(
            tab_id TEXT PRIMARY KEY,
            user_id INTEGER,
            session_data TEXT NOT NULL,
            last_used_at TEXT NOT NULL
        )
        """)
        tab_columns = {
            column["name"] for column in cur.execute("PRAGMA table_info(tab_sessions)").fetchall()
        } if str(db.engine.url).startswith("sqlite") else set()
        if tab_columns and "user_id" not in tab_columns:
            cur.execute("ALTER TABLE tab_sessions ADD COLUMN user_id INTEGER")
        conn.commit()
        conn.close()
        tab_session_table_ready = True

    def load_tab_session(tab_id):
        tab_session_table()
        conn = get_db()
        cur = conn.cursor()
        cur.execute(
            "SELECT session_data FROM tab_sessions WHERE tab_id=?",
            (tab_id,),
        )
        row = cur.fetchone()
        conn.close()
        if not row:
            return {}
        try:
            data = json.loads(row["session_data"])
            return data if isinstance(data, dict) else {}
        except (TypeError, json.JSONDecodeError):
            return {}

    def save_tab_session(tab_id):
        tab_session_table()
        allowed_keys = {
            "user",
            "role",
            "auth_version",
            "_login_nonce",
            "email_verification_email",
            "password_reset_email",
            "password_reset_user_id",
            "password_reset_expires_at",
        }
        data = {key: session[key] for key in allowed_keys if key in session}
        user_id = None
        username = data.get("user")
        if username:
            conn = get_db()
            cur = conn.cursor()
            cur.execute("SELECT id FROM users WHERE username=?", (username,))
            user_row = cur.fetchone()
            conn.close()
            if user_row:
                user_id = user_row["id"]

        conn = get_db()
        cur = conn.cursor()
        cur.execute(
            "SELECT tab_id FROM tab_sessions WHERE tab_id=?",
            (tab_id,),
        )
        exists = cur.fetchone() is not None
        if exists:
            cur.execute(
                "UPDATE tab_sessions SET user_id=?, session_data=?, last_used_at=? WHERE tab_id=?",
                (
                    user_id,
                    json.dumps(data, ensure_ascii=True),
                    datetime.now().isoformat(),
                    tab_id,
                ),
            )
        else:
            cur.execute(
                "INSERT INTO tab_sessions(tab_id, user_id, session_data, last_used_at) "
                "VALUES (?, ?, ?, ?)",
                (
                    tab_id,
                    user_id,
                    json.dumps(data, ensure_ascii=True),
                    datetime.now().isoformat(),
                ),
            )
        conn.commit()
        conn.close()

    def get_tab_id():
        tab_id = (
            request.headers.get("X-Agri-Tab-ID")
            or request.args.get("__tab_id")
            or (request.form.get("_tab_id") if request.form else None)
        )
        tab_id = str(tab_id or "").strip()
        return tab_id if tab_id_pattern.fullmatch(tab_id) else None

    @app.before_request
    def isolate_tab_session():
        tab_id = get_tab_id()
        g.agri_tab_id = tab_id
        if not tab_id:
            return None

        session.clear()
        session.update(load_tab_session(tab_id))
        return None

    @app.template_filter("datetime_format")
    def datetime_format(value, format_string="%Y-%m-%d %H:%M"):
        """Format database datetimes consistently across SQLite and PostgreSQL."""
        if not value:
            return ""
        if isinstance(value, datetime):
            return value.strftime(format_string)
        return str(value)[:10] if format_string == "%Y-%m-%d" else str(value)[:16]

    db.init_app(app)
    migrate.init_app(app, db)
    with app.app_context():
        install_slow_query_monitor(
            db.engine,
            app.config["SLOW_QUERY_THRESHOLD_MS"],
            app.logger,
        )
    bcrypt.init_app(app)
    mail.init_app(app)
    limiter.init_app(app)
    login_manager.login_view = "login"
    login_manager.init_app(app)

    @login_manager.user_loader
    def load_user(user_id):
        try:
            from .models.auth.models import User
            return db.session.get(User, int(user_id))
        except (ValueError, TypeError):
            return None

    from . import routes
    routes.register_routes(app)

    @app.cli.command("init-db")
    def initialize_database():
        """Create compatibility tables and bootstrap the initial administrator."""
        from .models.database import init_db as initialize_legacy_database

        with app.app_context():
            initialize_legacy_database()
        app.logger.info("Database initialization completed")

    @app.before_request
    def start_request_timer():
        g.request_started_at = time.perf_counter()
        g.audit_actor = session.get("user")
        g.audit_role = session.get("role")

    @app.before_request
    def refresh_authenticated_session():
        username = session.get("user")
        if not username or request.endpoint == "static":
            return None

        role = get_active_user_role(username)
        if role is None:
            session.clear()
            g.audit_role = None
            return None

        session["role"] = role
        g.audit_role = role
        return None

    @app.before_request
    def block_legacy_public_profile_photo_urls():
        legacy_photo_prefix = (
            app.static_url_path.rstrip("/") + "/uploads/profiles/"
        ).lower()
        if request.path.lower().startswith(legacy_photo_prefix):
            abort(404)

    @app.before_request
    def enforce_same_origin_mutations():
        if request.method not in {"POST", "PUT", "PATCH", "DELETE"}:
            return None
        if request.endpoint in {
            "xendit_payment_webhook",
            "xendit_split_webhook",
            "xendit_payout_webhook",
            "xendit_account_verification_webhook",
        }:
            return None
        if not app.config["CSRF_ENFORCE_ORIGIN"]:
            return None
        if app.testing and not app.config["CSRF_ENFORCE_IN_TESTS"]:
            return None
        if (
            request.endpoint == "api_harvest"
            and (request.headers.get("Authorization") or "").startswith("Bearer ")
        ):
            return None

        source = request.headers.get("Origin") or request.headers.get("Referer")
        if not source:
            allowed = False
        else:
            parsed_source = urlsplit(source)
            source_origin = f"{parsed_source.scheme}://{parsed_source.netloc}".lower()
            configured_origin = urlsplit(app.config["APP_BASE_URL"])
            allowed_origins = {
                f"{configured_origin.scheme}://{configured_origin.netloc}".lower(),
                f"{urlsplit(request.host_url).scheme}://{urlsplit(request.host_url).netloc}".lower(),
            }
            allowed = parsed_source.scheme in {"http", "https"} and source_origin in allowed_origins

        if allowed:
            return None
        if request.is_json or request.endpoint in {
            "issue_profile_photo_challenge",
            "submit_profile_photo_scan_stage",
            "capture_profile_location",
        }:
            return jsonify({"error": "Cross-origin request rejected"}), 403
        return "Cross-origin request rejected", 403

    @app.errorhandler(429)
    def handle_rate_limit_error(error):
        if request.endpoint in {
            "issue_profile_photo_challenge",
            "submit_profile_photo_scan_stage",
            "capture_profile_location",
        }:
            return jsonify({
                "error": "Too many profile-photo requests. Wait briefly before trying again."
            }), 429
        return error

    @app.errorhandler(413)
    def handle_profile_upload_too_large(error):
        if request.endpoint in {
            "issue_profile_photo_challenge",
            "submit_profile_photo_scan_stage",
            "capture_profile_location",
        }:
            return jsonify({
                "error": "The uploaded photo or scan frame exceeds the allowed size."
            }), 413
        if request.endpoint in {
            "create_knowledge_post",
            "edit_knowledge_post",
        }:
            return jsonify({
                "error": "The video upload exceeds the 500 MB limit or the server request limit."
            }), 413
        return error

    @app.after_request
    def write_audit_event(response):
        if should_audit_request(request.endpoint, request.method, request.path):
            started_at = getattr(g, "request_started_at", time.perf_counter())
            try:
                record_request_event(
                    response.status_code,
                    (time.perf_counter() - started_at) * 1000,
                    session.get("user") or getattr(g, "audit_actor", None),
                    session.get("role") or getattr(g, "audit_role", None),
                )
            except SQLAlchemyError:
                app.logger.exception("Unable to persist request audit event")
        return response

    @app.after_request
    def persist_tab_session(response):
        tab_id = getattr(g, "agri_tab_id", None)
        if not tab_id:
            return response

        save_tab_session(tab_id)
        response.delete_cookie(app.config["SESSION_COOKIE_NAME"])
        return response

    @app.after_request
    def inject_loading_indicator(response):
        if response.mimetype != "text/html" or response.is_streamed:
            return response

        html = response.get_data(as_text=True)
        body_end = html.lower().rfind("</body>")
        if body_end < 0:
            return response

        loading_assets = (
            '<link rel="stylesheet" href="'
            + url_for("static", filename="css/global-loading.css")
            + '">'
            '<link rel="stylesheet" href="'
            + url_for("static", filename="css/password-toggle.css")
            + '">'
            '<div id="global-loading" class="global-loading" role="status" '
            'aria-live="polite" aria-atomic="true" hidden>'
            '<div class="global-loading__card">'
            '<span class="global-loading__spinner" aria-hidden="true"></span>'
            '<span id="global-loading-message">Loading...</span>'
            '<span class="global-loading__track" aria-hidden="true">'
            '<span></span></span></div></div>'
            '<div id="network-status" class="network-status" role="status" '
            'aria-live="polite" hidden>You are offline. Check your internet connection.</div>'
            '<script defer src="'
            + url_for("static", filename="js/global-loading.js")
            + '"></script>'
            '<script defer src="'
            + url_for("static", filename="js/password-toggle.js")
            + '"></script>'
        )
        response.set_data(html[:body_end] + loading_assets + html[body_end:])
        return response

    @app.after_request
    def set_security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault("Permissions-Policy", "geolocation=(self), camera=(self)")
        if (
            request.endpoint != "static"
            and (
                getattr(g, "audit_actor", None)
                or session.get("user")
                or request.endpoint in {"login", "logout"}
            )
        ):
            response.headers["Cache-Control"] = "no-store, private, max-age=0, must-revalidate"
            response.headers["Pragma"] = "no-cache"
            response.headers["Expires"] = "0"
        if app.config.get("SESSION_COOKIE_SECURE"):
            response.headers.setdefault("Strict-Transport-Security", "max-age=31536000")
        return response

    return app


app = create_app()


def get_db():
    from .legacy import get_db as _legacy_get_db
    return _legacy_get_db()


def init_db():
    from .legacy import init_db as _legacy_init_db
    with app.app_context():
        return _legacy_init_db()


__all__ = [
    "app",
    "create_app",
    "get_db",
    "init_db",
    "update_analytics",
    "db",
    "migrate",
    "bcrypt",
    "login_manager",
    "DB_PATH",
]
