from django.core.exceptions import ImproperlyConfigured

from core.config.settings.env import env

# -----------------------------
#   Application-wide db configuration
# -----------------------------
DEAFULT_DATABASE = "default"
DEFAULT_CACHE_DATABASE = "default"

CACHE_SMALL_SMALL_TIMEOUT = env.int("CACHE_SMALL_SMALL_TIMEOUT", default=30)
CACHE_SMALL_TIMEOUT = env.int("CACHE_SMALL_TIMEOUT", default=30 * 2)
CACHE_LARGE_TIMEOUT = env.int("CACHE_LARGE_TIMEOUT", default=60 * 20)
CACHE_LARGE_LARGE_TIMEOUT = env.int("CACHE_LARGE_LARGE_TIMEOUT", default=60 * 60)

# -----------------------------
#   POSTGRESQL Database Settings
# -----------------------------
DATABASE_NAME = env.str("POSTGRES_DB", default=None)
DATABASE_USER = env.str("POSTGRES_USER", default=None)
DATABASE_PASSWORD = env.str("POSTGRES_PASSWORD", default=None)
DATABASE_HOST = env.str("POSTGRES_HOST", default=None)
DATABASE_PORT = env.str("POSTGRES_PORT", default=None)


# -----------------------------
#   Redis/Valkey Database Settings
# -----------------------------
CACHE_PROTCOL = env.str("CACHE_PROTOCOL", default="redis")
CACHE_HOST = env.str("CACHE_HOST", default="cache")
CACHE_PORT = env.str("CACHE_PORT", default="6379")
CACHE_DATABASE = env.int("CACHE_DATABASE", default=0)


def get_cache_url():
    if not all([CACHE_PROTCOL, CACHE_HOST, CACHE_PORT]):
        raise ImproperlyConfigured("Cache url is incorrect")

    return f"{CACHE_PROTCOL}://{CACHE_HOST}:{CACHE_PORT}/{CACHE_DATABASE}"


def get_cache_ops():
    CACHE_BACKEND = None
    RESOLVED_CACHE_OPTIONS = None

    if CACHE_PROTCOL == "valkey":
        CACHE_BACKEND = "django_valkey.cluster_cache.cache.ClusterValkeyCache"
        RESOLVED_CACHE_OPTIONS = "django_valkey.client.DefaultClient"

    elif CACHE_PROTCOL == "redis":  # Redis cold-swap readiness
        CACHE_BACKEND = "django_redis.cache.RedisCache"
        RESOLVED_CACHE_OPTIONS = {
            "CLIENT_CLASS": "django_redis.client.DefaultClient",
            "PICKLED_VERSION": 5,
        }

    else:
        raise ImproperlyConfigured(f"Invalid Cache provider [{CACHE_PROTCOL}].")

    return CACHE_BACKEND, RESOLVED_CACHE_OPTIONS
