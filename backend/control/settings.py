import os
import secrets
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured

ROOT = Path(__file__).resolve().parents[2]
STATE = Path(os.getenv("RELAY_STATE", ROOT / ".local"))
LOCAL = os.getenv("RELAY_MODE") == "local"
TESTING = os.getenv("RELAY_MODE") == "test"
if LOCAL or TESTING:
    STATE.mkdir(exist_ok=True, parents=True)
    SECRET_KEY = secrets.token_urlsafe(48)
    if LOCAL:
        key = STATE / "session.key"
        if not key.exists():
            with os.fdopen(
                os.open(key, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w"
            ) as stream:
                stream.write(SECRET_KEY)
        SECRET_KEY = key.read_text()
    ALLOWED_HOSTS = ["localhost", "127.0.0.1"] + (["testserver"] if TESTING else [])
else:
    SECRET_KEY = os.environ["DJANGO_SECRET_KEY"]
    ALLOWED_HOSTS = [os.environ["RELAY_HOST"]]
    SESSION_COOKIE_SECURE = CSRF_COOKIE_SECURE = True
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SECURE_SSL_REDIRECT = True
    SECURE_REDIRECT_EXEMPT = [r"^health/$"]
    SECURE_HSTS_SECONDS = 31536000
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True
    SECURE_HSTS_PRELOAD = True

EXTERNAL_STORAGE = not (LOCAL or TESTING) or os.getenv("RELAY_STORAGE") == "services"
REDIS_URL = os.getenv("REDIS_URL") if EXTERNAL_STORAGE else None
MODEL = os.getenv("BEDROCK_MODEL_ID", "") if os.getenv("RELAY_BEDROCK") == "enabled" else ""
if os.getenv("RELAY_BEDROCK") == "enabled" and not MODEL:
    raise ImproperlyConfigured("BEDROCK_MODEL_ID required")
if EXTERNAL_STORAGE:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.postgresql",
            "HOST": os.environ["PGHOST"],
            "PORT": os.getenv("PGPORT", "5432"),
            "NAME": os.environ["PGDATABASE"],
            "USER": os.environ["PGUSER"],
            "PASSWORD": os.getenv("PGPASSWORD", ""),
            "OPTIONS": {"sslmode": "prefer" if LOCAL or TESTING else "require"},
        }
    }
else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": STATE / "relay.sqlite3",
            "OPTIONS": {"timeout": 20, "transaction_mode": "IMMEDIATE"},
        }
    }
if not (LOCAL or TESTING) and not (REDIS_URL or "").startswith("rediss://"):
    raise ImproperlyConfigured("Production requires Redis over TLS")

TOOL_LIMIT = int(os.getenv("RELAY_TOOL_LIMIT", "60"))
LEASE_SECONDS = 90
MAX_ATTEMPTS = 3
ROOT_URLCONF = "control.urls"
LANGUAGE_CODE = "en-us"
USE_TZ = True
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
INSTALLED_APPS = [
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "workflow",
]
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]
DIST = ROOT / "frontend" / "dist"
WHITENOISE_ROOT = DIST if DIST.exists() else None
TEMPLATES = [
    {"BACKEND": "django.template.backends.django.DjangoTemplates", "DIRS": [DIST], "APP_DIRS": True}
]
LOGIN_REDIRECT_URL = "/"
DATA_UPLOAD_MAX_MEMORY_SIZE = 1024 * 1024
