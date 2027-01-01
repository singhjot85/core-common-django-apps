# ----------------------------
# Model and App Naming
# Naming Convention:
#   APPS: APP_<app_name>,
#   MODELS: <app_name>_<model_name>
# ----------------------------


# Django Tenants App
TENANTS_APP = "core.apps.tenants"
TENANTS_TENANT_MODEL = "tenants.Tenants"
TENANTS_DOMAIN_MODEL = "tenants.Domain"
TENANTS_CONTACT_INFO_MODEL = "tenants.TenantContactInfo"
TENANTS_BRANDING_MODEL = "tenants.TenantBranding"
TENANTS_BRANDING_ASSET_MODEL = "tenants.TenantBrandingAsset"

# App Settings & Seeder Library Apps
SWAPPABLE_SETTINGS_APP = "core.libraries.swappable_settings"
SWAPPABLE_SETTINGS_CONFIGURATION_MODEL = "swappable_settings.Configuration"
SWAPPABLE_SETTINGS_CONFIGURATION_SCHEMA_MODEL = "swappable_settings.ConfigurationSchema"
SEEDER_APP = "core.libraries.seeder"

# Admin Settings Library App
ADMIN_SETTINGS_APP = "core.libraries.admin_settings"
ADMIN_SETTINGS_ADMIN_SETTINGS_MODEL = "admin_settings.AdminSettings"

# Rules Engine Library App
RULES_ENGINE_APP = "core.libraries.rules_engine"
RULES_ENGINE_RULE_MODEL = "rules_engine.RuleEngineRules"

# Scheduling App
SCHEDULING_APP = "core.apps.scheduling"
SCHEDULING_PERIODIC_TASK_CONFIG_MODEL = "scheduling.PeriodicTaskConfig"

# Security App
SECURITY_APP = "core.apps.security"
SECURITY_SECURITY_KEY_MODEL = "security.SecurityKey"

# CRM App
CRM_APP = "core.apps.crm"
CRM_CUSTOMER_MODEL = "crm.Customer"
CRM_CUSTOMER_PHONE_MODEL = "crm.CustomerPhone"
CRM_CUSTOMER_EMAIL_MODEL = "crm.CustomerEmail"
CRM_CUSTOMER_ADDRESS_MODEL = "crm.CustomerAddress"
CRM_CUSTOMER_IDENTIFICATION_MODEL = "crm.CustomerIdentification"
CRM_CUSTOMER_PREFERENCE_TYPE_MODEL = "crm.CustomerPreferenceType"
CRM_CUSTOMER_PREFERENCE_MODEL = "crm.CustomerPreference"


# Billing App
BILLING_APP = "core.apps.billing"
BILLING_PARTY_MODEL = "billing.Party"
BILLING_PARTY_TAX_ID_MODEL = "billing.PartyTaxId"
BILLING_TAX_RATE_MODEL = "billing.TaxRate"
BILLING_INVOICE_TEMPLATE_MODEL = "billing.InvoiceTemplate"
BILLING_DOCUMENT_SERIES_MODEL = "billing.DocumentSeries"
BILLING_INVOICE_MODEL = "billing.Invoice"
BILLING_RECEIPT_MODEL = "billing.Receipt"

# Users App
USERS_APP = "core.apps.users"
AUTH_USER_MODEL = "users.User"
USERS_USER_MODEL = "users.User"
USERS_SOCIAL_ACCOUNT_MODEL = "users.SocialAccount"
USERS_OTP_LOG_MODEL = "users.OTPLog"

# Integrations App
INTEGRATIONS_APP = "core.apps.integrations"
INTEGRATIONS_INTEGRATION_MODEL = "integrations.Integration"
INTEGRATIONS_CREDENTIALS_MANAGER_MODEL = "integrations.CredentialsManager"

# Communications Apps
COMMUNICATIONS_APP = "core.apps.communications"
COMMUNICATIONS_EMAIL_LOG_MODEL = "communications.EmailLog"
COMMUNICATIONS_EMAIL_TEMPLATE_MODEL = "communications.EmailTemplate"
COMMUNICATIONS_SMS_LOG_MODEL = "communications.SMSLog"
COMMUNICATIONS_SMS_TEMPLATE_MODEL = "communications.SMSTemplate"

INTEGRATIONS_PAYMENTS_APP = "core.apps.integrations.payments"
INTEGRATIONS_PAYMENTS_PAYMENT_LOG_MODEL = "integrations_payments.PaymentLog"


# ----------------------------
#   Runtime App Classification
# ----------------------------

SHARED_DJANGO_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
]
PUBLIC_ONLY_DJANGO_APPS = []
TENANT_ONLY_DJANGO_APPS = []

SHARED_EXTRA_DEPENDENCIES = [
    "django_tenants",
    "rest_framework",
    "rest_framework_simplejwt",
    "rest_framework_simplejwt.token_blacklist",
    "dj_rest_auth",
    "constance",
    "django_jsonform",
    "drf_spectacular",
    "storages",
]
PUBLIC_ONLY_EXTRA_DEPENDENCIES = [
    "django_celery_results",
    "django_celery_beat",
]
TENANT_ONLY_EXTRA_DEPENDENCIES = []

PROJECT_APPS = [
    ADMIN_SETTINGS_APP,
    TENANTS_APP,
    SCHEDULING_APP,
    SECURITY_APP,
    SWAPPABLE_SETTINGS_APP,
    SEEDER_APP,
    RULES_ENGINE_APP,
    CRM_APP,
    BILLING_APP,
    USERS_APP,
    INTEGRATIONS_APP,
    COMMUNICATIONS_APP,
    # INTEGRATIONS_PAYMENTS_APP,
]


# -----------------------------
#   Database App Classification
# -----------------------------
DJANGO_TENANT_PUBLIC_APPS = [
    *SHARED_DJANGO_APPS,
    *PUBLIC_ONLY_DJANGO_APPS,
    *SHARED_EXTRA_DEPENDENCIES,
    *PUBLIC_ONLY_EXTRA_DEPENDENCIES,
    ADMIN_SETTINGS_APP,
    TENANTS_APP,
    SCHEDULING_APP,
    SECURITY_APP,
    SWAPPABLE_SETTINGS_APP,
    USERS_APP,
]

DJANGO_TENANT_PRIVATE_APPS = [
    *SHARED_DJANGO_APPS,
    *TENANT_ONLY_DJANGO_APPS,
    *SHARED_EXTRA_DEPENDENCIES,
    *TENANT_ONLY_EXTRA_DEPENDENCIES,
    ADMIN_SETTINGS_APP,
    SECURITY_APP,
    CRM_APP,
    SWAPPABLE_SETTINGS_APP,
    SEEDER_APP,
    RULES_ENGINE_APP,
    BILLING_APP,
    USERS_APP,
    INTEGRATIONS_APP,
    COMMUNICATIONS_APP,
    # INTEGRATIONS_PAYMENTS_APP,
]

# -----------------------------
#   Application Override Map
# -----------------------------
APP_OVERRIDE_MAP: dict[str, str] = {}
