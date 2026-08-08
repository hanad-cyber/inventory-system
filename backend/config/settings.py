import os
from datetime import timedelta
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


def _split_csv_env(name: str, default: str) -> list[str]:
    raw = os.getenv(name, default)
    return [item.strip() for item in raw.split(",") if item.strip()]


SECRET_KEY = os.getenv(
    "DJANGO_SECRET_KEY",
    "dev-secret-key-change-me-please-use-a-strong-random-value-1234567890",
)
JWT_SIGNING_KEY = os.getenv(
    "JWT_SIGNING_KEY",
    SECRET_KEY if len(SECRET_KEY) >= 32 else f"{SECRET_KEY}::jwt-signing-key::use-a-longer-secret",
)
DEBUG = os.getenv("DJANGO_DEBUG", "false").lower() == "true"
ALLOWED_HOSTS = _split_csv_env("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1")
CORS_ALLOWED_ORIGINS = _split_csv_env(
    "DJANGO_CORS_ALLOWED_ORIGINS",
    "http://localhost:3000,http://127.0.0.1:3000,http://localhost:3001,http://127.0.0.1:3001",
)
CSRF_TRUSTED_ORIGINS = _split_csv_env(
    "DJANGO_CSRF_TRUSTED_ORIGINS",
    "http://localhost:3000,http://127.0.0.1:3000,http://localhost:3001,http://127.0.0.1:3001",
)
CORS_ALLOW_CREDENTIALS = True
# Read-only credential used by the n8n daily administration summary workflow.
# It deliberately has no relationship to a staff user or frontend session.
N8N_DAILY_ADMIN_SUMMARY_TOKEN = os.getenv("N8N_DAILY_ADMIN_SUMMARY_TOKEN", "")


def _looks_like_weak_secret(value: str) -> bool:
    return (
        value in {"change-me", "changeme"}
        or value.startswith("dev-secret-key")
        or len(value) < 50
        or len(set(value)) < 5
    )

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "corsheaders",
    "rest_framework",
    "rest_framework_simplejwt.token_blacklist",
    "django_filters",
    "drf_spectacular",
    "accounts",
    "catalog",
    "inventory",
    "pos",
    "ai_assistant",
    "analytics_app",
    "reports",
    "backups",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ]
        },
    }
]

WSGI_APPLICATION = "config.wsgi.application"

DB_ENGINE = os.getenv("DB_ENGINE", "django.db.backends.sqlite3")
DB_NAME_DEFAULT = BASE_DIR / "db.sqlite3"
DB_NAME = os.getenv("DB_NAME", str(DB_NAME_DEFAULT))
DB_USER = os.getenv("DB_USER", "")
DB_PASSWORD = os.getenv("DB_PASSWORD", "")
DB_HOST = os.getenv("DB_HOST", "")
DB_PORT = os.getenv("DB_PORT", "")

# ── CRITICAL FIX: PostgreSQL Enforcement ──
# SQLite locks the entire database file on writes, causing fatal 500 errors 
# under simultaneous cashier load. We are enforcing PostgreSQL to guarantee 
# true row-level locking (select_for_update) for financial integrity.
DATABASES = {
    "default": {
        "ENGINE": DB_ENGINE,
        "NAME": DB_NAME,
        "USER": DB_USER,
        "PASSWORD": DB_PASSWORD,
        "HOST": DB_HOST,
        "PORT": DB_PORT,
    }
}

if not DEBUG:
    if _looks_like_weak_secret(SECRET_KEY):
        raise ImproperlyConfigured("DJANGO_SECRET_KEY must be a long, random value for production.")
    if _looks_like_weak_secret(JWT_SIGNING_KEY):
        raise ImproperlyConfigured("JWT_SIGNING_KEY must be a long, random value for production.")
    if "*" in ALLOWED_HOSTS:
        raise ImproperlyConfigured("DJANGO_ALLOWED_HOSTS cannot contain '*' when DJANGO_DEBUG=false.")
    if DATABASES["default"]["ENGINE"] == "django.db.backends.sqlite3":
        raise ImproperlyConfigured("Production deployments must use PostgreSQL or another production database.")

AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"
    },
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "en-us"
TIME_ZONE = "Africa/Mogadishu"
USE_I18N = True
USE_TZ = True

STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"
BACKUP_ROOT = Path(os.getenv("BACKUP_ROOT", BASE_DIR / "private_backups"))
N8N_NIGHTLY_BACKUP_TOKEN = os.getenv("N8N_NIGHTLY_BACKUP_TOKEN", "")
BACKUP_RETENTION_DAILY = int(os.getenv("BACKUP_RETENTION_DAILY", "7"))
BACKUP_RETENTION_WEEKLY = int(os.getenv("BACKUP_RETENTION_WEEKLY", "4"))
BACKUP_RETENTION_MONTHLY = int(os.getenv("BACKUP_RETENTION_MONTHLY", "12"))
BACKUP_RESTORE_ENABLED = os.getenv("BACKUP_RESTORE_ENABLED", "false").lower() == "true"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
AUTH_USER_MODEL = "accounts.User"

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": (
        "accounts.authentication.CookieJWTAuthentication",
    ),
    "DEFAULT_PERMISSION_CLASSES": ("rest_framework.permissions.IsAuthenticated",),
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "DEFAULT_PAGINATION_CLASS": "config.pagination.StandardResultsSetPagination",
    "PAGE_SIZE": 50,
    "DEFAULT_FILTER_BACKENDS": (
        "django_filters.rest_framework.DjangoFilterBackend",
        "rest_framework.filters.SearchFilter",
        "rest_framework.filters.OrderingFilter",
    ),
}

SPECTACULAR_SETTINGS = {
    "TITLE": "Al-raxma Inventory System API",
    "DESCRIPTION": "Modern Inventory + Cashier + AI API",
    "VERSION": "1.0.0",
}

SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=30),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=7),
    "ROTATE_REFRESH_TOKENS": True,
    "BLACKLIST_AFTER_ROTATION": True,
    "SIGNING_KEY": JWT_SIGNING_KEY,
    "AUTH_HEADER_TYPES": ("Bearer",),
}

JWT_COOKIE_ACCESS = "access_token"
JWT_COOKIE_REFRESH = "refresh_token"
JWT_COOKIE_SAMESITE = "Lax"
JWT_COOKIE_SECURE = not DEBUG
JWT_COOKIE_HTTPONLY = True

# A POS unlock is separate from normal JWT authentication. The browser keeps an
# opaque HttpOnly token while the server enforces idle timeout, expiry, user
# binding, and revocation from the PosSession record.
POS_SESSION_COOKIE = "pos_session"
POS_SESSION_COOKIE_PATH = "/api/v1/"
POS_SESSION_IDLE_TIMEOUT_SECONDS = int(os.getenv("POS_SESSION_IDLE_TIMEOUT_SECONDS", "300"))
POS_SESSION_MAX_AGE_SECONDS = int(os.getenv("POS_SESSION_MAX_AGE_SECONDS", "43200"))
DISCOUNT_APPROVAL_TTL_SECONDS = int(os.getenv("DISCOUNT_APPROVAL_TTL_SECONDS", "120"))
DISCOUNT_REQUEST_TTL_SECONDS = int(os.getenv("DISCOUNT_REQUEST_TTL_SECONDS", "600"))
# PIN failures are stored on the User row, so these limits apply across every
# worker and deployment replica. Keep the defaults deliberately conservative:
# five failures lock that account's PIN factor for fifteen minutes.
PIN_FAILURE_LIMIT = int(os.getenv("PIN_FAILURE_LIMIT", "5"))
PIN_LOCKOUT_SECONDS = int(os.getenv("PIN_LOCKOUT_SECONDS", "900"))
if POS_SESSION_IDLE_TIMEOUT_SECONDS <= 0 or POS_SESSION_MAX_AGE_SECONDS <= 0:
    raise ImproperlyConfigured("POS session timeout settings must be positive.")
if POS_SESSION_IDLE_TIMEOUT_SECONDS > POS_SESSION_MAX_AGE_SECONDS:
    raise ImproperlyConfigured("POS session idle timeout cannot exceed its maximum age.")
if DISCOUNT_APPROVAL_TTL_SECONDS <= 0:
    raise ImproperlyConfigured("Discount approval TTL must be positive.")
if DISCOUNT_REQUEST_TTL_SECONDS <= 0:
    raise ImproperlyConfigured("Discount request TTL must be positive.")
if PIN_FAILURE_LIMIT <= 0 or PIN_LOCKOUT_SECONDS <= 0:
    raise ImproperlyConfigured("PIN lockout settings must be positive.")

SESSION_COOKIE_SECURE = not DEBUG
CSRF_COOKIE_SECURE = not DEBUG
SECURE_CONTENT_TYPE_NOSNIFF = True
X_FRAME_OPTIONS = "DENY"
SECURE_REFERRER_POLICY = "same-origin"
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_SSL_REDIRECT = os.getenv("SECURE_SSL_REDIRECT", str(not DEBUG)).lower() == "true"
SECURE_HSTS_SECONDS = 0 if DEBUG else int(os.getenv("SECURE_HSTS_SECONDS", "31536000"))
SECURE_HSTS_INCLUDE_SUBDOMAINS = not DEBUG
SECURE_HSTS_PRELOAD = not DEBUG
DATA_UPLOAD_MAX_MEMORY_SIZE = int(os.getenv("DATA_UPLOAD_MAX_MEMORY_SIZE", str(5 * 1024 * 1024)))
FILE_UPLOAD_MAX_MEMORY_SIZE = int(os.getenv("FILE_UPLOAD_MAX_MEMORY_SIZE", str(5 * 1024 * 1024)))

CELERY_BROKER_URL = os.getenv("CELERY_BROKER_URL", "redis://localhost:6379/0")
CELERY_RESULT_BACKEND = os.getenv("CELERY_RESULT_BACKEND", CELERY_BROKER_URL)

LOG_LEVEL = os.getenv("DJANGO_LOG_LEVEL", "INFO").upper()
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "verbose": {
            "format": "%(levelname)s %(asctime)s %(name)s %(message)s",
        },
    },
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "formatter": "verbose",
        },
    },
    "root": {
        "handlers": ["console"],
        "level": LOG_LEVEL,
    },
    "loggers": {
        "django.request": {
            "handlers": ["console"],
            "level": "WARNING",
            "propagate": False,
        },
        "accounts": {
            "handlers": ["console"],
            "level": LOG_LEVEL,
            "propagate": False,
        },
        "catalog": {
            "handlers": ["console"],
            "level": LOG_LEVEL,
            "propagate": False,
        },
        "inventory": {
            "handlers": ["console"],
            "level": LOG_LEVEL,
            "propagate": False,
        },
        "pos": {
            "handlers": ["console"],
            "level": LOG_LEVEL,
            "propagate": False,
        },
        "analytics_app": {
            "handlers": ["console"],
            "level": LOG_LEVEL,
            "propagate": False,
        },
        "reports": {
            "handlers": ["console"],
            "level": LOG_LEVEL,
            "propagate": False,
        },
        "backups": {
            "handlers": ["console"],
            "level": LOG_LEVEL,
            "propagate": False,
        },
    },
}
