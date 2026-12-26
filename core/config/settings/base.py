import os
from datetime import timedelta
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured

from core.config.logging import get_logging_config
from core.config.settings.base_models import *
from core.config.settings.databases import *
from core.config.settings.env import env
from core.config.settings.task_queues import *
from core.config.settings.template import (
    DEFAULT_LANGUAGE_COOKIE_NAME,
    DEFAULT_SUPPORTED_LANGUAGES,
    DEFAULT_TEMPLATE_LABELS_FILES,
    DEFAULT_USE_DB_TEMPLATE_LABELS,
)

# ------------------
#  Custom Settings
# ------------------
APP_NAME = "apps"
PROJECT_NAME = env.str("PROJECT_NAME", default=None)
PROJECT_LABEL = env.str("PROJECT_LABEL", default=None)
DJANGO_ENV = env.str("DJANGO_ENV", default="dev")
LOGGING_CONFIG_PATH = "config.logs"

BASE_DIR = Path(__file__).resolve().parent.parent.parent  # Path to /backend
APP_DIR = os.path.join(BASE_DIR, APP_NAME)  # Path to /backend/apps
DEV_SETUP_DIR = None
CORE_BASE_DIR = Path(__file__).resolve().parent.parent.parent  # Path to core-submodule/
CORE_APP_DIR = os.path.join(CORE_BASE_DIR, APP_NAME)  # Path to core-submodule/apps

SENSITIVE_PHRASES = env.list("SENSITIVE_PHRASES", default=[])
APPLICATION_TIMEZONE = env.str("TIME_ZONE", default="UTC")
PROJECT_MIGRATION_PATH = f"{PROJECT_NAME}.db_migrations"


# -----------------------------
#   Common Django Settings
# -----------------------------
USE_TZ = True
USE_I18N = True
LANGUAGE_CODE = "en-us"
PHONENUMBER_DEFAULT_REGION = env.str("BACKEND_PHONENUMBER_DEFAULT_REGION", default="IN")

WSGI_APPLICATION = "config.wsgi.application"
DEBUG = env.bool("DEBUG", default=(DJANGO_ENV == "dev"))
ENABLE_REQUEST_LOGGING = env.bool("ENABLE_REQUEST_LOGGING", default=False)
ALLOWED_HOSTS = []

TIME_ZONE = APPLICATION_TIMEZONE
TEMPLATES_DIR = os.path.join(BASE_DIR, "django_templates", "templates")
SECRET_KEY = env.str("SECRET_KEY", default=None)
if not SECRET_KEY:
    if DJANGO_ENV == "production":
        raise ImproperlyConfigured("Secret key not defined for app")
    SECRET_KEY = "django-insecure-core-common-apps-secret-key-default"  # pragma: allowlist secret

LOGGING = get_logging_config(LOGGING_CONFIG_PATH)

STATIC_URL = "/static/"
BASE_URL = env.str("BASE_URL", default="localhost")
SERVE_MEDIA_IN_DEBUG = env.bool("SERVE_MEDIA_IN_DEBUG", default=False)
# NOTE: Host overrides these only in desperate scenarios
ROOT_URLCONF = "core.config.urls.urls"
PUBLIC_SCHEMA_URLCONF = "core.config.urls.public_urls"

API_PATH_NAME = "api/"
API_PROTECTED_PATH_NAME = "api/protected/"
TEMPLATE_PATH_NAME = ""
DOCS_PATH_NAME = "schema/"

# TODO: research protected api's and implement them
API_TENANT_PATH = "core.config.urls.api.api_urls"
API_PROTECTED_TENANT_PATH = "core.config.urls.api.api_urls"
API_PUBLIC_PATH = "core.config.urls.api.api_public_urls"
API_PROTECTED_PUBLIC_PATH = "core.config.urls.api.api_public_urls"
DOCS_PATH = "core.config.urls.docs"

ENABLE_PROJECT_TEMPLATES = True
TEMPLATE_URLS = "core.config.urls.template_urls"
ROOT_URL_PATH = "core.apps.users.api.template_views.LoginView"
LANGUAGE_COOKIE_NAME = DEFAULT_LANGUAGE_COOKIE_NAME
SUPPORTED_LANGUAGES = DEFAULT_SUPPORTED_LANGUAGES
TEMPLATE_LABELS_FILES = DEFAULT_TEMPLATE_LABELS_FILES
USE_DB_TEMPLATE_LABELS = DEFAULT_USE_DB_TEMPLATE_LABELS

TENANT_TYPE_PUBLIC = "public"
TENANT_TYPE_ORGANIZATION = "organization"
TENANT_TYPES = {
    TENANT_TYPE_PUBLIC: {
        "label": "Public Tenant",
        "models": [
            *SHARED_DJANGO_APPS,
            *PUBLIC_ONLY_DJANGO_APPS,
            *PUBLIC_ONLY_EXTRA_DEPENDENCIES,
        ],
    },
    TENANT_TYPE_ORGANIZATION: {
        "label": "Organization Tenant",
        "models": [
            *SHARED_DJANGO_APPS,
            *TENANT_ONLY_DJANGO_APPS,
            *TENANT_ONLY_EXTRA_DEPENDENCIES,
        ],
    },
}

TENANT_MODEL = TENANTS_TENANT_MODEL
TENANT_DOMAIN_MODEL = TENANTS_DOMAIN_MODEL

# -----------------------------
#   Application Resolution
# -----------------------------
from core.libraries.app_resolver import resolve_apps  # noqa: E402

RESOLVED_APPS = resolve_apps(
    project_apps=PROJECT_APPS,
    public_apps=DJANGO_TENANT_PUBLIC_APPS,
    tenant_apps=DJANGO_TENANT_PRIVATE_APPS,
    override_map=globals().get("APP_OVERRIDE_MAP", {}),
)

INSTALLED_APPS = RESOLVED_APPS.installed_apps
SHARED_APPS = RESOLVED_APPS.shared_apps
TENANT_APPS = RESOLVED_APPS.tenant_apps
DJANGO_TENANT_PUBLIC_APPS = SHARED_APPS
DJANGO_TENANT_PRIVATE_APPS = TENANT_APPS

# -----------------------------
#   Database Configuration
# -----------------------------
DATABASE_ROUTERS = ("django_tenants.routers.TenantSyncRouter",)

DATABASES = {
    DEAFULT_DATABASE: {
        "ENGINE": "django_tenants.postgresql_backend",
        "NAME": DATABASE_NAME,
        "USER": DATABASE_USER,
        "PASSWORD": DATABASE_PASSWORD,
        "HOST": DATABASE_HOST,
        "PORT": DATABASE_PORT,
    }
}

# -----------------------------
#   Cache Configuration
# -----------------------------
CACHE_URL = get_cache_url()
CACHE_BACKEND, RESOLVED_CACHE_OPTIONS = get_cache_ops()

CACHES = {
    DEFAULT_CACHE_DATABASE: {
        "BACKEND": CACHE_BACKEND,
        "LOCATION": CACHE_URL,
        "KEY_FUNCTION": "django_tenants.cache.make_key",
        "REVERSE_KEY_FUNCTION": "django_tenants.cache.reverse_key",
        "OPTIONS": RESOLVED_CACHE_OPTIONS,
        "IGNORE_EXCEPTIONS": True,
        "TIMEOUT": CACHE_LARGE_TIMEOUT,
    },
}

# -----------------------------
#   Celery Configuration
# UserGuide: https://docs.celeryq.dev/en/latest/userguide/configuration.html#
# -----------------------------
CELERY_BROKER_URL = get_broker_url()
CELERY_RESULT_BACKEND = RESULT_BACKEND

CELERY_ACCEPT_CONTENT = ["json"]
CELERY_TASK_SERIALIZER = "json"
CELERY_RESULT_SERIALIZER = "json"
CELERY_IMPORTS = ("core.services.tasks",)

CELERY_MAX_RETRIES = DEFAULT_TASK_RETRY_COUNT
CELERY_DEFAULT_RETRY_DELAY = DEFAULT_TASK_RETRY_DELAY

CELERY_TIMEZONE = APPLICATION_TIMEZONE

CELERY_TASK_ALWAYS_EAGER = False  # Eager task run on same caller process
CELERY_TASK_TRACK_STARTED = True  # Save's `Started` as one of the task status.
CELERY_TASK_TIME_LIMIT = TASK_TIME_LIMIT
CELERY_TASK_SOFT_TIME_LIMIT = TASK_SOFT_TIME_LIMIT

# Writes extended results to backend (name, args, kwargs, worker, retries, queue, delivery_info).
CELERY_RESULT_EXTENDED = True
CELERY_DEFAULT_TASK_QUEUE = DEFAULT_TASK_QUEUE_NAME
CELERY_TASK_DEFAULT_QUEUE = DEFAULT_TASK_QUEUE_NAME
CELERY_TASK_QUEUES = CELERY_TASK_QUEUES_CONFIG
CELERY_TASK_MAX_RETRIES = TASK_MAX_RETRIES
CELERY_TASK_DEFAULT_RETRY_DELAY = TASK_DEFAULT_RETRY_DELAY
CELERY_TASK_AUTORETRY_FOR = TASK_AUTORETRY_FOR
CELERY_WORKER_HIJACK_ROOT_LOGGER = False
CELERY_WORKER_REDIRECT_STDOUTS = False

# Need to define this explicilty fo celery
TENANT_DB_ALIAS = DEAFULT_DATABASE

# CELERY_TASK_ROUTES = {
#     "task_name": {"queue": "queue_name"}
# }
CELERY_BEAT_SCHEDULER = (
    "core.apps.scheduling.beat.database_scheduler:TenantDatabaseScheduler"
)

# -----------------------------
#   Django & Jinja2 Templates
# -----------------------------
TEMPLATES = [
    {
        "NAME": "jinja2",
        "BACKEND": "core.utils.jinja2.Jinja2Backend",
        "DIRS": [
            os.path.join(BASE_DIR, "templates"),
            # os.path.join(BASE_DIR.parent, "sample_project", "templates"),
        ],
        "APP_DIRS": True,
        "OPTIONS": {
            # "loader": "core.utils.jinja2.loaders.SafeDatabaseLoader",
            "environment": "core.utils.jinja2.environment.jinja2_environment",
        },
    },
    {
        "NAME": "django",
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [TEMPLATES_DIR],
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

STATIC_ROOT = env.str(
    "DJANGO_STATIC_ROOT", default=os.path.join(BASE_DIR, "staticfiles")
)
STATICFILES_DIRS = [
    os.path.join(CORE_BASE_DIR, "static"),
]

# -----------------------------
#   Media Files & Storage Configuration
# -----------------------------
MEDIA_URL = "/media/"
MEDIA_ROOT = os.path.join(BASE_DIR, "media")
PUBLIC_BRANDING_URL = "/branding/"
PUBLIC_BRANDING_ROOT = env.str(
    "DJANGO_PUBLIC_BRANDING_ROOT", default=os.path.join(BASE_DIR, "public_branding")
)

STORAGES = {
    "default": {
        "BACKEND": "django.core.files.storage.FileSystemStorage",
    },
    "public_branding": {
        "BACKEND": "django.core.files.storage.FileSystemStorage",
        "OPTIONS": {
            "location": PUBLIC_BRANDING_ROOT,
            "base_url": PUBLIC_BRANDING_URL,
        },
    },
    "staticfiles": {
        "BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage",
    },
}

# -----------------------------
#   Django Middleware
# -----------------------------
MIDDLEWARE = [
    "django_tenants.middleware.main.TenantMainMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "core.config.middlewares.jwt_cookie_auth.JWTCookieAuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

# -----------------------------
#   Django Password Validators
# -----------------------------
AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.CommonPasswordValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.NumericPasswordValidator",
    },
]


# -----------------------------
#   dj-rest-auth & SimpleJWT
# -----------------------------
REST_AUTH = {
    "USE_JWT": True,
    "TOKEN_MODEL": None,
    "USER_DETAILS_SERIALIZER": "core.apps.users.api.serializers.UserDetailsSerializer",
}

SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=60),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=2),
    "ROTATE_REFRESH_TOKENS": True,
    "BLACKLIST_AFTER_ROTATION": True,
    "AUTH_HEADER_TYPES": ("Bearer",),
}

# TODO: Encrypt and put these in database
GOOGLE_AUTH_CLIENT_ID = env.str("GOOGLE_AUTH_CLIENT_ID", default="")


# ---------------------------------
#  Custom Authentication Settings
# ---------------------------------
LOGIN_URL = "/login/"
FRONTEND_URL = env.str("FRONTEND_URL", default="http://localhost:3000")
DEFAULT_REDIRECT = env.str("DEFAULT_REDIRECT", default="")
LOGIN_REDIRECT_URL = DEFAULT_REDIRECT if DEFAULT_REDIRECT else "/"
ACCESS_TOKEN_COOKIE_NAME = "access_token"
REFRESH_TOKEN_COOKIE_NAME = "refresh_token"
DISABLE_SENSITIVE_CONTENT_FILTER = False
DEFAULT_ERROR_CODE = "UNKWN0001"
DEFAULT_ERROR_MSG = "An unexpected error occurred."
DEFAULT_VALIDATION_ERROR_MSG = "Validation failed."


# ------------------
#  drf settings
# ------------------
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework_simplejwt.authentication.JWTAuthentication",
        "rest_framework.authentication.SessionAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.IsAuthenticated",
    ],
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "EXCEPTION_HANDLER": "core.config.api_exception_handler.api_exception_handler",
}

SPECTACULAR_SETTINGS = {
    "TITLE": "My Django Project API",
    "DESCRIPTION": "Comprehensive API documentation for my backend service.",
    "VERSION": "1.0.0",
    "SERVE_INCLUDE_SCHEMA": False,
    "REDOC_DIST": "https://cdn.jsdelivr.net/npm/redoc@2.2.0",
}

# ------------------
#  django-mail
#  NOTE: communication settings (if set) takes precedence over these values
# ------------------
EMAIL_BACKEND = "core.services.email.backends.console.CoreConsoleEmailBackend"
DEFAULT_FROM_EMAIL = env.str("DEFAULT_FROM_EMAIL", default="")
DEFAULT_FROM_PHONE_NUMBER = env.str("DEFAULT_FROM_PHONE", default="")

# ------------------
#  django-constance
#  NOTE: Avoid setting CONSTANCE_CONFIG, CONSTANCE_CONFIG_FIELDSETS here, use app_settings
# ------------------
CONSTANCE_BACKEND = "constance.backends.database.DatabaseBackend"
CONSTANCE_DATABASE_CACHE_BACKEND = DEFAULT_CACHE_DATABASE

CONSTANCE_CONFIG = {}
CONSTANCE_CONFIG_FIELDSETS = {}


# ------------------
# core app-settings
# ------------------
CORE_SECURITY_SETTINGS = {
    "ACTIVE_KEK_ID": env.str("CORE_SECURITY_ACTIVE_KEK_ID", default=""),
    "ENV_KEKS": env.json("CORE_SECURITY_ENV_KEKS", default={}),
}
