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
SAMPLE_PROJECT_TEMPLATES_DIR = os.path.join(SAMPLE_PROJECT_DIR, "templates")

TEMPLATES[0]["DIRS"] = [
    *TEMPLATES[0]["DIRS"],
    SAMPLE_PROJECT_TEMPLATES_DIR,
]

PROJECT_MIGRATION_PATH = "sample_project.db_migrations"
MIGRATION_MODULES = {
    "swappable_settings": f"{PROJECT_MIGRATION_PATH}.swappable_settings",
    "crm": f"{PROJECT_MIGRATION_PATH}.crm",
    "integrations": f"{PROJECT_MIGRATION_PATH}.integrations",
    "integrations_email": f"{PROJECT_MIGRATION_PATH}.integrations_email",
    "integrations_sms": f"{PROJECT_MIGRATION_PATH}.integrations_sms",
    "invoices": f"{PROJECT_MIGRATION_PATH}.invoices",
    "scheduling": f"{PROJECT_MIGRATION_PATH}.scheduling",
    "tenants": f"{PROJECT_MIGRATION_PATH}.tenants",
    "users": f"{PROJECT_MIGRATION_PATH}.users",
}
