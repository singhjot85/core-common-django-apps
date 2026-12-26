"""
Shared ``django-environ`` instance for typed environment variable loading.

All core and sample project settings modules import ``env`` from here instead
of calling ``os.getenv`` / ``os.environ.get`` with manual type casts.
"""

import environ

env = environ.Env(
    DEBUG=(bool, False),
    ENABLE_REQUEST_LOGGING=(bool, False),
    SERVE_MEDIA_IN_DEBUG=(bool, False),
    SENSITIVE_PHRASES=(list, []),
    CACHE_SMALL_SMALL_TIMEOUT=(int, 30),
    CACHE_SMALL_TIMEOUT=(int, 60),
    CACHE_LARGE_TIMEOUT=(int, 1200),
    CACHE_LARGE_LARGE_TIMEOUT=(int, 3600),
    CACHE_DATABASE=(int, 0),
    BROKER_DATABASE=(int, 0),
    CELERY_TASK_TIME_LIMIT=(int, 540),
    CELERY_TASK_SOFT_TIME_LIMIT=(int, 480),
    CELERY_TASK_DEFAULT_RETRY_DELAY=(int, 60),
    CELERY_TASK_MAX_RETRIES=(int, 3),
    CELERY_TASK_RETRY_COUNT=(int, 3),
    CELERY_TASK_RETRY_DELAY=(int, 180),
    BACKEND_LOGFILE_BYTES=(int, 5 * 1024 * 1024),
    BACKEND_LOGFILE_BACKUPS=(int, 5),
    CORE_SECURITY_CACHE_TTL_SECONDS=(int, 300),
    CORE_SECURITY_CACHE_MAX_SIZE=(int, 128),
    CORE_SECURITY_MIGRATION_BATCH_SIZE=(int, 100),
)

__all__ = ["env"]
