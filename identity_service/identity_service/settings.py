import os
from pathlib import Path
from urllib.parse import unquote, urlparse

from dotenv import load_dotenv

load_dotenv()

BASE_DIR = Path(__file__).resolve().parents[2]
APP_ENV = os.getenv("APP_ENV", "development")
DEBUG = os.getenv("DEBUG", "false").lower() in {"1", "true", "yes"}
SECRET_KEY = os.getenv(
    "DJANGO_SECRET_KEY",
    os.getenv("JWT_SECRET_KEY", "local-development-only-secret-change-me"),
)
default_allowed_hosts = "*" if APP_ENV != "production" else "localhost,127.0.0.1"
ALLOWED_HOSTS = [
    host.strip()
    for host in os.getenv("ALLOWED_HOSTS", default_allowed_hosts).split(",")
    if host.strip()
]
JWT_SECRET_KEY = os.getenv("JWT_SECRET_KEY", SECRET_KEY)
if APP_ENV == "production":
    if (
        not os.getenv("DJANGO_SECRET_KEY")
        or len(SECRET_KEY) < 32
        or SECRET_KEY.startswith("replace-with-")
        or SECRET_KEY == "local-development-only-secret-change-me"
        or DEBUG
    ):
        raise RuntimeError(
            "Set a strong DJANGO_SECRET_KEY and DEBUG=false in production"
        )
    if (
        len(JWT_SECRET_KEY) < 32
        or JWT_SECRET_KEY.startswith("replace-with-")
        or JWT_SECRET_KEY == "local-development-only-secret-change-me"
        or not os.getenv("JWT_SECRET_KEY")
    ):
        raise RuntimeError("Set a strong shared JWT_SECRET_KEY in production")
    if "*" in ALLOWED_HOSTS:
        raise RuntimeError("Set explicit ALLOWED_HOSTS in production")
JWT_ISSUER = "social-network-identity"
JWT_ACCESS_TOKEN_SECONDS = int(os.getenv("JWT_ACCESS_TOKEN_SECONDS", "3600"))

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "identity_service.identity_service.apps.IdentityServiceConfig",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "identity_service.identity_service.cors.LocalFrontendCorsMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "identity_service.identity_service.urls"
WSGI_APPLICATION = "identity_service.identity_service.wsgi.application"
ASGI_APPLICATION = "identity_service.identity_service.asgi.application"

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
            ],
        },
    },
]


def _database_settings():
    database_url = os.getenv("IDENTITY_DATABASE_URL") or os.getenv("DATABASE_URL")
    if database_url:
        parsed = urlparse(database_url)
        if parsed.scheme in {"postgres", "postgresql", "postgresql+psycopg"}:
            return {
                "ENGINE": "django.db.backends.postgresql",
                "NAME": parsed.path.lstrip("/"),
                "USER": unquote(parsed.username or ""),
                "PASSWORD": unquote(parsed.password or ""),
                "HOST": parsed.hostname or "",
                "PORT": parsed.port or 5432,
            }
        if parsed.scheme == "sqlite":
            path = unquote(parsed.path)
            if path in {"", "/:memory:"}:
                name = ":memory:"
            else:
                name = path.lstrip("/") if not path.startswith("//") else path[1:]
            return {"ENGINE": "django.db.backends.sqlite3", "NAME": name}
        raise RuntimeError("Unsupported identity database URL scheme")

    if os.getenv("DB_HOST"):
        return {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": os.getenv("DB_NAME", "identity_service_db"),
            "USER": os.getenv("DB_USER", "postgres"),
            "PASSWORD": os.getenv("DB_PASSWORD", ""),
            "HOST": os.getenv("DB_HOST", "localhost"),
            "PORT": os.getenv("DB_PORT", "5432"),
        }
    return {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": Path(__file__).resolve().parents[1] / "identity.sqlite3",
    }


DATABASES = {"default": _database_settings()}
AUTH_PASSWORD_VALIDATORS = []
LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True
STATIC_URL = "static/"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
APPEND_SLASH = False
