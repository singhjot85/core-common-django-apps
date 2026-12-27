"""
Production fixture seeder for default billing document templates.
"""

from pathlib import Path

from django.conf import settings

from core.apps.billing import app_settings, get_invoice_template_model
from core.libraries.seeder import BaseSeeder, FileBasedLoader, GetorCreateObject

InvoiceTemplate = get_invoice_template_model()


class BillingTemplateFixtureSeeder(BaseSeeder):
    """
    Seed default base_template, invoice, and receipt v1.0.0 templates per tenant.
    """

    method = GetorCreateObject(
        model=InvoiceTemplate,
        lookup_fields=(
            "interface_type",
            "name",
            "version",
        ),
        default_fields=(
            "interface_type",
            "name",
            "version",
            "template",
            "is_active",
        ),
    )
    loader = FileBasedLoader(
        dir_name="billing_templates",
        load_method=FileBasedLoader.LOAD_COMPILED,
        is_fixture=True,
    )
    tenant_type = settings.TENANT_TYPE_ORGANIZATION
    is_fixture = True

    def set_template(self, value: str) -> str:
        """
        Load HTML template source from the configured templates directory.
        """
        return _read_template_file(value)


def _resolve_templates_dir() -> Path:
    """
    Return ``app_settings.TEMPLATES_DIR`` or default to ``CORE_APP_DIR/billing/templates_default``.
    """
    configured = app_settings.TEMPLATES_DIR
    if configured:
        return Path(configured).resolve()
    return (Path(settings.CORE_APP_DIR) / "billing" / "templates_default").resolve()


def _read_template_file(filename: str) -> str:
    """
    Read a default template asset from the resolved billing templates directory.
    """
    templates_dir = _resolve_templates_dir()
    candidate = (templates_dir / filename).resolve()
    if not candidate.is_relative_to(templates_dir) or not candidate.is_file():
        return filename
    return candidate.read_text(encoding="utf-8")
