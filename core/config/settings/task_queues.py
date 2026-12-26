from django.core.exceptions import ImproperlyConfigured
from kombu import Queue

from core.config.settings.env import env

# -----------------------------
#   Celery Broker Settings
# -----------------------------
BROKER_PROTOCOL = env.str("BROKER_PROTOCOL", default="redis")
BROKER_HOST = env.str("BROKER_HOST", default="broker")
BROKER_PORT = env.str("BROKER_PORT", default="6378")
BROKER_DATABASE = env.int("BROKER_DATABASE", default=0)


def get_broker_url():
    if not all([BROKER_PROTOCOL, BROKER_HOST, BROKER_PORT]):
        raise ImproperlyConfigured("Celery Broker url is incorrect")

    return f"{BROKER_PROTOCOL}://{BROKER_HOST}:{BROKER_PORT}/{BROKER_DATABASE}"


CELERY_QUEUE_DEFAULT = env.str("CELERY_DEFAULT_TASK_QUEUE", default="default")
CELERY_QUEUE_SCHEDULED = env.str("CELERY_SCHEDULED_TASK_QUEUE", default="scheduled")
CELERY_QUEUE_LIGHT = env.str("CELERY_LIGHT_TASK_QUEUE", default="light")
CELERY_QUEUE_HEAVY = env.str("CELERY_HEAVY_TASK_QUEUE", default="heavy")

DEFAULT_TASK_QUEUE_NAME = CELERY_QUEUE_DEFAULT
CELERY_TASK_QUEUES_CONFIG = (
    Queue(CELERY_QUEUE_DEFAULT),
    Queue(CELERY_QUEUE_SCHEDULED),
    Queue(CELERY_QUEUE_LIGHT),
    Queue(CELERY_QUEUE_HEAVY),
)
RESULT_BACKEND = env.str("CELERY_RESULT_BACKEND", default="django-db")
TASK_TIME_LIMIT = env.int("CELERY_TASK_TIME_LIMIT", default=9 * 60)
TASK_SOFT_TIME_LIMIT = env.int("CELERY_TASK_SOFT_TIME_LIMIT", default=8 * 60)
TASK_DEFAULT_RETRY_DELAY = env.int("CELERY_TASK_DEFAULT_RETRY_DELAY", default=60)
TASK_MAX_RETRIES = env.int("CELERY_TASK_MAX_RETRIES", default=3)
TASK_AUTORETRY_FOR = (Exception,)


DEFAULT_TASK_RETRY_COUNT = env.int("CELERY_TASK_RETRY_COUNT", default=3)
DEFAULT_TASK_RETRY_DELAY = env.int("CELERY_TASK_RETRY_DELAY", default=180)
