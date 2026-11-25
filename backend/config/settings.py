"""Django settings for the OPDly backend.

Values that differ between machines come from environment variables, read from
the repo's .env file in local development (see .env.example).
"""

from pathlib import Path

import environ
from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = BASE_DIR.parent

env = environ.Env()
if (REPO_ROOT / ".env").exists():
    environ.Env.read_env(REPO_ROOT / ".env")

SECRET_KEY = env("DJANGO_SECRET_KEY")
DEBUG = env.bool("DJANGO_DEBUG", default=False)
ALLOWED_HOSTS = env.list("DJANGO_ALLOWED_HOSTS", default=["localhost", "127.0.0.1"])
CSRF_TRUSTED_ORIGINS = env.list("DJANGO_CSRF_TRUSTED_ORIGINS", default=[])

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.postgres",
    "ninja",
    "clinics",
    "accounts",
    "patients",
    "queues",
    "visits",
    "medicines",
    "catalogue",
    "prescriptions",
    "billing",
    "handoffs",
    "printing",
    "live",
    "scans",
    "assist",
    "activity",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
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
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

DATABASES = {"default": env.db("DATABASE_URL")}
DATABASES["default"]["ATOMIC_REQUESTS"] = True

REDIS_URL = env("REDIS_URL")

CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.redis.RedisCache",
        "LOCATION": REDIS_URL,
    }
}

# Live updates (D-0016). The prefix starts every Redis channel and key they use.
LIVE_PREFIX = "opdly"
# A stream ends after this long and the browser reconnects, which checks the login again.
LIVE_STREAM_SECONDS = env.int("LIVE_STREAM_SECONDS", default=300)
LIVE_KEEPALIVE_SECONDS = 20
# Streams per server process. Past this, screens check for changes on a timer instead.
LIVE_MAX_STREAMS = env.int("LIVE_MAX_STREAMS", default=500)

# S3 and SQS (D-0017), and DynamoDB (D-0018). Locally, moto stands in for them
# (scripts/services.sh), and this is its address. Empty in production: the clients
# then find AWS by themselves.
AWS_ENDPOINT_URL = env("OPDLY_AWS_ENDPOINT_URL", default="")
AWS_REGION = env("OPDLY_AWS_REGION", default="ap-south-1")
# Where scans are kept. Empty: scans are switched off, and everything else works.
SCANS_BUCKET = env("SCANS_BUCKET", default="")
# What the browser uses in place of the S3 address in upload and view links. Locally
# it is a path the web dev server forwards to moto, so a phone on the Wi-Fi reaches
# it too. Empty in production: the browser talks to S3 directly.
S3_BROWSER_URL = env("S3_BROWSER_URL", default="")
SCAN_MAX_BYTES = env.int("SCAN_MAX_BYTES", default=10 * 1024 * 1024)
# How long an upload or view link works.
SCAN_LINK_SECONDS = 300
# The queue the extraction service takes its jobs from. Empty: nothing is read
# automatically, and scans are still saved.
EXTRACTION_QUEUE = env("EXTRACTION_QUEUE", default="")
# What the extraction service sends with every request, so nobody else can ask
# for a job or answer one. Empty: its endpoints refuse everyone.
EXTRACTION_SERVICE_TOKEN = env("EXTRACTION_SERVICE_TOKEN", default="")

# The activity log (D-0018): a DynamoDB table, written to as each change commits.
# Empty: entries stay in PostgreSQL, where screens still read them.
ACTIVITY_TABLE = env("ACTIVITY_TABLE", default="")
# How long the table keeps an entry before DynamoDB deletes it by itself. The
# pre-release checklist asks for at least a year.
ACTIVITY_KEEP_DAYS = env.int("ACTIVITY_KEEP_DAYS", default=3 * 365)
if ACTIVITY_KEEP_DAYS < 365:
    raise ImproperlyConfigured("ACTIVITY_KEEP_DAYS must be at least 365: a year of the log.")

AUTH_USER_MODEL = "accounts.User"

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

# Staff stay logged in on their own phones (D-0003). Every request extends the
# session, so it only ends after 90 days without use, on logout, or when the
# user logs out their other devices.
SESSION_COOKIE_AGE = 60 * 60 * 24 * 90
SESSION_SAVE_EVERY_REQUEST = True
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SAMESITE = "Lax"

LANGUAGE_CODE = "en-in"
TIME_ZONE = "Asia/Kolkata"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# Public QR form: requests per client IP address. Patients in the waiting room
# often share the clinic's Wi-Fi, so this is generous; per-device duplicates
# are handled separately (queues.services).
PUBLIC_JOIN_RATE = env("PUBLIC_JOIN_RATE", default="30/10m")
# Number of proxies in front of the app, so the client IP is read correctly.
NUM_PROXIES = env.int("NUM_PROXIES", default=0)

MAILERS = {
    "default": {
        "BACKEND": "django.core.mail.backends.console.EmailBackend",
    },
}
