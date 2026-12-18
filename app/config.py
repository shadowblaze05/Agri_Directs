import os
import secrets
from urllib.parse import quote_plus, urlsplit
from sqlalchemy.engine import make_url

from dotenv import load_dotenv

load_dotenv()

_PLACEHOLDER_SECRETS = {
    "change-this-secret-key",
    "change-this-jwt-secret",
    "your-secret-key",
    "your-jwt-secret",
}


def _configured_secret(name, app_env):
    value = os.environ.get(name)
    if app_env != "production" and (
        not value or value.strip().lower() in _PLACEHOLDER_SECRETS
    ):
        return secrets.token_urlsafe(48)
    return value


def validate_security_config(config):
    """Fail closed when production security settings are incomplete."""
    app_env = str(config.get("APP_ENV", "development")).strip().lower()
    if app_env not in {"development", "testing", "production"}:
        raise RuntimeError("APP_ENV must be development, testing, or production")
    payment_provider_mode = str(
        config.get("PAYMENT_PROVIDER_MODE", "xendit")
    ).strip().lower()
    if payment_provider_mode not in {"xendit", "demo"}:
        raise RuntimeError("PAYMENT_PROVIDER_MODE must be xendit or demo")
    if payment_provider_mode == "demo" and app_env not in {"development", "testing"}:
        raise RuntimeError(
            "PAYMENT_PROVIDER_MODE=demo is only allowed in development or testing"
        )
    if not config.get("SQLALCHEMY_DATABASE_URI"):
        raise RuntimeError("Set DATABASE_URL or explicit PostgreSQL connection variables")

    if app_env != "production":
        return

    rate_limit_storage = urlsplit(str(config.get("RATELIMIT_STORAGE_URI", "memory://")))
    if rate_limit_storage.scheme not in {"redis", "rediss"} or not rate_limit_storage.netloc:
        raise RuntimeError("Production requires a shared Redis RATELIMIT_STORAGE_URI")

    for name in ("SECRET_KEY", "JWT_SECRET"):
        value = config.get(name)
        if (
            not isinstance(value, str)
            or len(value.encode("utf-8")) < 32
            or value.strip().lower() in _PLACEHOLDER_SECRETS
        ):
            raise RuntimeError(f"Production requires a unique, non-placeholder {name} of at least 32 bytes")

    if config.get("DEBUG"):
        raise RuntimeError("DEBUG must be disabled in production")
    if not config.get("SESSION_COOKIE_SECURE"):
        raise RuntimeError("SESSION_COOKIE_SECURE must be enabled in production")
    base_url = urlsplit(str(config.get("APP_BASE_URL", "")))
    if base_url.scheme.lower() != "https" or not base_url.hostname:
        raise RuntimeError("APP_BASE_URL must use HTTPS in production")

    database_url = make_url(config["SQLALCHEMY_DATABASE_URI"])
    if database_url.get_backend_name() != "postgresql":
        raise RuntimeError("Production must use PostgreSQL")
    if not database_url.username or not database_url.database:
        raise RuntimeError("Production requires a named PostgreSQL role and database")
    if (database_url.username or "").lower() == "postgres":
        raise RuntimeError("Production must use a least-privilege PostgreSQL role, not postgres")
    if not config.get("SESSION_COOKIE_HTTPONLY"):
        raise RuntimeError("SESSION_COOKIE_HTTPONLY must be enabled in production")
    if str(config.get("SESSION_COOKIE_SAMESITE", "")).lower() not in {"lax", "strict"}:
        raise RuntimeError("SESSION_COOKIE_SAMESITE must be Lax or Strict in production")

    if not str(config.get("MAIL_DEFAULT_SENDER", "")).strip():
        raise RuntimeError("Production requires MAIL_DEFAULT_SENDER")
    if config.get("MAIL_SUPPRESS_SEND"):
        raise RuntimeError("MAIL_SUPPRESS_SEND must be disabled in production")
    mailjet_credentials = (
        str(config.get("MAILJET_API_KEY") or "").strip(),
        str(config.get("MAILJET_API_SECRET") or "").strip(),
    )
    mailjet_configured = all(mailjet_credentials)
    if any(mailjet_credentials) and not mailjet_configured:
        raise RuntimeError(
            "Production Mailjet API requires MAILJET_API_KEY and "
            "MAILJET_API_SECRET"
        )
    if not mailjet_configured:
        mail_server = str(config.get("MAIL_SERVER", "")).strip().lower()
        if not mail_server or mail_server == "localhost":
            raise RuntimeError(
                "Production requires Mailjet API credentials or a configured SMTP MAIL_SERVER"
            )
        if bool(config.get("MAIL_USE_TLS")) == bool(config.get("MAIL_USE_SSL")):
            raise RuntimeError("Production SMTP must enable exactly one of TLS or SSL")


class Config:
    APP_ENV = os.environ.get("APP_ENV", "development").strip().lower()
    DATABASE_URL = os.environ.get("DATABASE_URL")
    if not DATABASE_URL:
        postgres_user = os.environ.get("POSTGRES_USER")
        postgres_password = os.environ.get("POSTGRES_PASSWORD")
        postgres_host = os.environ.get("POSTGRES_HOST", "localhost")
        postgres_port = os.environ.get("POSTGRES_PORT", "5432")
        postgres_database = os.environ.get("POSTGRES_DB")
        if postgres_user and postgres_password and postgres_database:
            credentials = f"{postgres_user}:{quote_plus(postgres_password)}"
            DATABASE_URL = (
                f"postgresql+psycopg2://{credentials}@"
                f"{postgres_host}:{postgres_port}/{postgres_database}"
            )

    SQLALCHEMY_DATABASE_URI = DATABASE_URL
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SLOW_QUERY_THRESHOLD_MS = float(os.environ.get("SLOW_QUERY_THRESHOLD_MS", "500"))
    RATELIMIT_STORAGE_URI = os.environ.get("RATELIMIT_STORAGE_URI", "memory://")
    # Apply a baseline ceiling to every route; authentication routes also have
    # stricter per-view limits in app.routes.auth.
    RATELIMIT_DEFAULT = os.environ.get("RATELIMIT_DEFAULT", "600 per hour")
    RATELIMIT_HEADERS_ENABLED = True

    SECRET_KEY = _configured_secret("SECRET_KEY", APP_ENV)
    JWT_SECRET = _configured_secret("JWT_SECRET", APP_ENV)
    DEBUG = APP_ENV == "development"
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SECURE = APP_ENV == "production"
    SESSION_COOKIE_SAMESITE = "Lax"
    MAX_CROP_DISTANCE_METERS = int(os.environ.get("MAX_CROP_DISTANCE_METERS", "15000"))
    MAX_CROP_DISTANCE_KM = MAX_CROP_DISTANCE_METERS / 1000
    MAX_CROP_PHOTO_SIZE_BYTES = 5 * 1024 * 1024
    MAX_PROFILE_PHOTO_SIZE_BYTES = 5 * 1024 * 1024
    MAX_CHAT_ATTACHMENT_SIZE_BYTES = 50 * 1024 * 1024
    MAX_PROFILE_REPORT_EVIDENCE_SIZE_BYTES = 10 * 1024 * 1024
    MAX_KNOWLEDGE_MEDIA_SIZE_BYTES = int(
        os.environ.get("MAX_KNOWLEDGE_MEDIA_SIZE_MB", "500")
    ) * 1024 * 1024
    MAX_CONTENT_LENGTH = int(
        os.environ.get("MAX_REQUEST_SIZE_MB", "510")
    ) * 1024 * 1024

    MAIL_SERVER = os.environ.get("MAIL_SERVER", "localhost")
    MAIL_PORT = int(os.environ.get("MAIL_PORT", "587"))
    MAIL_USERNAME = os.environ.get("MAIL_USERNAME")
    MAIL_PASSWORD = os.environ.get("MAIL_PASSWORD")
    MAILJET_API_KEY = os.environ.get("MAILJET_API_KEY", "").strip()
    MAILJET_API_SECRET = os.environ.get("MAILJET_API_SECRET", "").strip()
    MAIL_DEFAULT_SENDER = os.environ.get("MAIL_DEFAULT_SENDER") or os.environ.get("MAIL_USERNAME", "noreply@agridirect.local")
    AGRI_DIRECT_OFFICIAL_EMAIL = os.environ.get("AGRI_DIRECT_OFFICIAL_EMAIL") or MAIL_DEFAULT_SENDER
    INITIAL_ADMIN_USERNAME = os.environ.get("INITIAL_ADMIN_USERNAME", "")
    SUPERADMIN_USERNAME = (
        os.environ.get("SUPERADMIN_USERNAME")
        or INITIAL_ADMIN_USERNAME
        or "admin"
    ).strip()
    INITIAL_ADMIN_PASSWORD = os.environ.get("INITIAL_ADMIN_PASSWORD", "")
    MAIL_USE_TLS = os.environ.get("MAIL_USE_TLS", "true").lower() in {"1", "true", "yes", "on"}
    MAIL_USE_SSL = os.environ.get("MAIL_USE_SSL", "false").lower() in {"1", "true", "yes", "on"}
    # SMTP debug output can include AUTH payloads. Never enable it, even in development.
    MAIL_DEBUG = False

    _mail_suppress_override = os.environ.get("MAIL_SUPPRESS_SEND")
    if _mail_suppress_override is None:
        smtp_configured = bool(MAIL_SERVER and MAIL_USERNAME and MAIL_PASSWORD and MAIL_SERVER != "localhost")
        mailjet_configured = bool(MAILJET_API_KEY and MAILJET_API_SECRET)
        MAIL_SUPPRESS_SEND = not (smtp_configured or mailjet_configured)
    else:
        MAIL_SUPPRESS_SEND = _mail_suppress_override.lower() in {"1", "true", "yes", "on"}

    APP_BASE_URL = os.environ.get("APP_BASE_URL", "http://localhost:5000")
    XENDIT_SECRET_KEY = os.environ.get("XENDIT_SECRET_KEY", "").strip()
    XENDIT_WEBHOOK_TOKEN = os.environ.get("XENDIT_WEBHOOK_TOKEN", "").strip()
    XENDIT_SPLIT_WEBHOOK_TOKEN = os.environ.get("XENDIT_SPLIT_WEBHOOK_TOKEN", "").strip()
    XENDIT_PAYOUT_WEBHOOK_TOKEN = os.environ.get("XENDIT_PAYOUT_WEBHOOK_TOKEN", "").strip()
    XENDIT_ACCOUNT_WEBHOOK_TOKEN = os.environ.get("XENDIT_ACCOUNT_WEBHOOK_TOKEN", "").strip()
    XENDIT_MASTER_ACCOUNT_ID = os.environ.get("XENDIT_MASTER_ACCOUNT_ID", "").strip()
    PAYMENT_PROVIDER_MODE = os.environ.get("PAYMENT_PROVIDER_MODE", "xendit").strip().lower()
    XENDIT_COUNTRY = os.environ.get("XENDIT_COUNTRY", "PH").strip().upper()
    XENDIT_CURRENCY = os.environ.get("XENDIT_CURRENCY", "PHP").strip().upper()
    SELLER_PAYOUT_ENCRYPTION_KEY = os.environ.get("SELLER_PAYOUT_ENCRYPTION_KEY", "").strip()

    @staticmethod
    def validate(config):
        validate_security_config(config)
