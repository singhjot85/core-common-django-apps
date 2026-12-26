import base64

from core.config.settings.local import *  # noqa: F401

PROJECT_NAME = "sample_project"
PROJECT_LABEL = "Sample Project"

WSGI_APPLICATION = "sample_project.config.wsgi.application"

API_TENANT_PATH = "sample_project.config.api_urls"
# TODO: research protected api's and implement them
API_PROTECTED_TENANT_PATH = "sample_project.config.api_protected"

BASE_DIR = BASE_DIR.parent
SAMPLE_PROJECT_DIR = os.path.join(BASE_DIR, PROJECT_NAME)
DEV_SETUP_DIR = os.path.join(SAMPLE_PROJECT_DIR, "setup")

LOGIN_REDIRECT_URL = "/admin/"

PROJECT_MIGRATION_PATH = "sample_project.db_migrations"
MIGRATION_MODULES = {
    "admin_settings": f"{PROJECT_MIGRATION_PATH}.admin_settings",
    "swappable_settings": f"{PROJECT_MIGRATION_PATH}.swappable_settings",
    "crm": f"{PROJECT_MIGRATION_PATH}.crm",
    "integrations": f"{PROJECT_MIGRATION_PATH}.integrations",
    "communications": f"{PROJECT_MIGRATION_PATH}.communications",
    "invoices": f"{PROJECT_MIGRATION_PATH}.invoices",
    "billing": f"{PROJECT_MIGRATION_PATH}.billing",
    "scheduling": f"{PROJECT_MIGRATION_PATH}.scheduling",
    "security": f"{PROJECT_MIGRATION_PATH}.security",
    "tenants": f"{PROJECT_MIGRATION_PATH}.tenants",
    "users": f"{PROJECT_MIGRATION_PATH}.users",
}

_LOCAL_DEV_KEK_ID = env.str("CORE_SECURITY_ACTIVE_KEK_ID", default="local-dev-v1")
_LOCAL_DEV_KEK = env.str(
    "CORE_SECURITY_DEV_KEK",
    default=base64.b64encode(b"local-dev-only-kek-do-not-use-00").decode("ascii"),
)

CORE_SECURITY_SETTINGS = {
    **CORE_SECURITY_SETTINGS,
    "DEFAULT_ALGORITHM": env.str("CORE_SECURITY_DEFAULT_ALGORITHM", default="fernet"),
    "KEY_PROVIDER": env.str("CORE_SECURITY_KEY_PROVIDER", default="ENV"),
    "ACTIVE_KEK_ID": _LOCAL_DEV_KEK_ID,
    "ENV_KEKS": {
        _LOCAL_DEV_KEK_ID: _LOCAL_DEV_KEK,
    },
}
