"""
Production settings for core-common-django-apps.

Configures Cloudflare R2 (S3-compatible) object storage via django-storages,
disables debug mode, and enforces production security defaults.
"""

from core.config.settings.base import *  # noqa: F401
from core.config.settings.env import env

DEBUG = False

# --------------------------------------------------
# Cloudflare R2 Object Storage (S3-Compatible)
# --------------------------------------------------
CLOUDFLARE_R2_ACCOUNT_ID = env.str("CLOUDFLARE_R2_ACCOUNT_ID", default="")
CLOUDFLARE_R2_BUCKET_NAME = env.str(
    "CLOUDFLARE_R2_BUCKET_NAME",
    default=env.str("AWS_STORAGE_BUCKET_NAME", default=""),
)
CLOUDFLARE_R2_ACCESS_KEY_ID = env.str(
    "CLOUDFLARE_R2_ACCESS_KEY_ID",
    default=env.str("AWS_ACCESS_KEY_ID", default=""),
)
CLOUDFLARE_R2_SECRET_ACCESS_KEY = env.str(
    "CLOUDFLARE_R2_SECRET_ACCESS_KEY",
    default=env.str("AWS_SECRET_ACCESS_KEY", default=""),
)
CLOUDFLARE_R2_CUSTOM_DOMAIN = env.str(
    "CLOUDFLARE_R2_CUSTOM_DOMAIN",
    default=env.str("AWS_S3_CUSTOM_DOMAIN", default=""),
)
CLOUDFLARE_R2_ENDPOINT_URL = env.str(
    "CLOUDFLARE_R2_ENDPOINT_URL",
    default=(
        f"https://{CLOUDFLARE_R2_ACCOUNT_ID}.r2.cloudflarestorage.com"
        if CLOUDFLARE_R2_ACCOUNT_ID
        else ""
    ),
)

r2_options = {
    "bucket_name": CLOUDFLARE_R2_BUCKET_NAME,
    "endpoint_url": CLOUDFLARE_R2_ENDPOINT_URL,
    "region_name": "auto",
    "signature_version": "s3v4",
    "file_overwrite": False,
    "default_acl": None,
    "querystring_auth": True,
}

if CLOUDFLARE_R2_ACCESS_KEY_ID and CLOUDFLARE_R2_SECRET_ACCESS_KEY:
    r2_options["access_key"] = CLOUDFLARE_R2_ACCESS_KEY_ID
    r2_options["secret_key"] = CLOUDFLARE_R2_SECRET_ACCESS_KEY

if CLOUDFLARE_R2_CUSTOM_DOMAIN:
    r2_options["custom_domain"] = CLOUDFLARE_R2_CUSTOM_DOMAIN
    MEDIA_URL = f"https://{CLOUDFLARE_R2_CUSTOM_DOMAIN}/"
else:
    MEDIA_URL = "/media/"

PUBLIC_BRANDING_BUCKET_NAME = env.str("PUBLIC_BRANDING_BUCKET_NAME", default="")
PUBLIC_BRANDING_CUSTOM_DOMAIN = env.str("PUBLIC_BRANDING_CUSTOM_DOMAIN", default="")

if PUBLIC_BRANDING_BUCKET_NAME:
    public_branding_storage = {
        "BACKEND": "storages.backends.s3boto3.S3Boto3Storage",
        "OPTIONS": {
            "bucket_name": PUBLIC_BRANDING_BUCKET_NAME,
            "endpoint_url": CLOUDFLARE_R2_ENDPOINT_URL,
            "region_name": "auto",
            "signature_version": "s3v4",
            "file_overwrite": False,
            "default_acl": None,
            "querystring_auth": False,
            **(
                {
                    "access_key": CLOUDFLARE_R2_ACCESS_KEY_ID,
                    "secret_key": CLOUDFLARE_R2_SECRET_ACCESS_KEY,
                }
                if CLOUDFLARE_R2_ACCESS_KEY_ID and CLOUDFLARE_R2_SECRET_ACCESS_KEY
                else {}
            ),
            **(
                {"custom_domain": PUBLIC_BRANDING_CUSTOM_DOMAIN}
                if PUBLIC_BRANDING_CUSTOM_DOMAIN
                else {}
            ),
        },
    }
else:
    # Fall back to persistent disk mounted read-only into Nginx when no public bucket is configured.
    public_branding_storage = {
        "BACKEND": "django.core.files.storage.FileSystemStorage",
        "OPTIONS": {
            "location": PUBLIC_BRANDING_ROOT,
            "base_url": PUBLIC_BRANDING_URL,
        },
    }

STORAGES = {
    "default": {
        "BACKEND": "storages.backends.s3boto3.S3Boto3Storage",
        "OPTIONS": r2_options,
    },
    "public_branding": public_branding_storage,
    "staticfiles": {
        "BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage",
    },
}
