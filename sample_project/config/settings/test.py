import base64
import os

from core.config.settings.test import *

PROJECT_NAME = "sample_project"
PROJECT_LABEL = "Sample Project"

BASE_DIR = BASE_DIR.parent
SAMPLE_PROJECT_DIR = os.path.join(BASE_DIR, PROJECT_NAME)
DEV_SETUP_DIR = os.path.join(SAMPLE_PROJECT_DIR, "setup")

API_TENANT_PATH = "sample_project.config.api_urls"
# TODO: research protected api's and implement them
API_PROTECTED_TENANT_PATH = "sample_project.config.api_protected"

PROJECT_MIGRATION_PATH = "sample_project.db_migrations"
MIGRATION_MODULES = {
    "admin_settings": f"{PROJECT_MIGRATION_PATH}.admin_settings",
    "swappable_settings": f"{PROJECT_MIGRATION_PATH}.swappable_settings",
    "rules_engine": f"{PROJECT_MIGRATION_PATH}.rules_engine",
    "crm": f"{PROJECT_MIGRATION_PATH}.crm",
    "integrations": f"{PROJECT_MIGRATION_PATH}.integrations",
    "communications": f"{PROJECT_MIGRATION_PATH}.communications",
    "billing": f"{PROJECT_MIGRATION_PATH}.billing",
    "scheduling": f"{PROJECT_MIGRATION_PATH}.scheduling",
    "security": f"{PROJECT_MIGRATION_PATH}.security",
    "tenants": f"{PROJECT_MIGRATION_PATH}.tenants",
    "users": f"{PROJECT_MIGRATION_PATH}.users",
}

_TEST_KEK_ID = "test-v1"
_TEST_KEK = base64.b64encode(b"0" * 32).decode("ascii")

CORE_SECURITY_SETTINGS = {
    "DEFAULT_ALGORITHM": "fernet",
    "KEY_PROVIDER": "ENV",
    "ACTIVE_KEK_ID": _TEST_KEK_ID,
    "ENV_KEKS": {
        _TEST_KEK_ID: _TEST_KEK,
    },
}
