"""
Production fixture seeders for default email and SMS templates.
"""

from __future__ import annotations

from pathlib import Path

from django.apps import apps
from django.conf import settings

from core.apps.communications import get_email_template_model, get_sms_template_model
from core.libraries.seeder import BaseSeeder, FileBasedLoader, GetorCreateObject
from core.libraries.seeder.exceptions import SeederDataLoaderException

EmailTemplate = get_email_template_model()
SMSTemplate = get_sms_template_model()

FIXTURES_DIR = Path(__file__).resolve().parent


def _load_template_file(seeder_label: str, raw_value: str | None) -> str | None:
    """
    Read a formatted ``.txt`` or ``.html`` template file from disk.

    Checks ``<BASE_DIR>/fixtures_templates/<raw_value>`` first for host overrides, then
    falls back to this app's ``fixtures/<raw_value>`` directory.

    Args:
        seeder_label (str): Label reported in ``SeederDataLoaderException``.
        raw_value (str | None): Relative file path under ``fixtures/``, or ``None``.

    Returns:
        str | None: UTF-8 file contents, or ``None`` when ``raw_value`` is ``None``.

    Raises:
        SeederDataLoaderException: ``raw_value`` is empty, not a string, or the
            referenced file does not exist.
    """
    if raw_value is None:
        return None
    if not isinstance(raw_value, str) or not raw_value.strip():
        raise SeederDataLoaderException(
            seeder_label, "Template file path must be a non-empty string."
        )

    candidates = [
        Path(settings.BASE_DIR) / "fixtures_templates" / raw_value,
        FIXTURES_DIR / raw_value,
        *(
            Path(config.path) / "fixtures" / raw_value
            for config in apps.get_app_configs()
        ),
    ]
    source_path = next((p for p in candidates if p.is_file()), None)
    if source_path is None:
        raise SeederDataLoaderException(
            seeder_label, f"Template fixture file not found: {raw_value}"
        )

    return source_path.read_text(encoding="utf-8")


class EmailTemplateFixtureSeeder(BaseSeeder):
    """
    Seed default tenant-scoped ``EmailTemplate`` definitions without overwriting
    existing customized templates.

    Discovers ``fixtures/email_template/*.json`` across installed apps and loads
    formatted plain-text and HTML template bodies from separate files via
    ``get_template`` and ``get_html_template``.
    """

    is_fixture: bool = True
    tenant_type: str = settings.TENANT_TYPE_ORGANIZATION

    loader = FileBasedLoader(
        dir_name="email_template",
        load_method=FileBasedLoader.LOAD_INDIVIDUAL,
        is_fixture=True,
    )
    method = GetorCreateObject(
        model=EmailTemplate,
        lookup_fields=["interface_type"],
        default_fields=["subject", "template", "html_template", "is_active"],
    )

    def get_template(self, raw_value: str | None) -> str | None:
        """
        Load the plain-text email body from the referenced fixture file.
        """
        return _load_template_file("email_template_fixture", raw_value)

    def get_html_template(self, raw_value: str | None) -> str | None:
        """
        Load the HTML email body from the referenced fixture file.
        """
        return _load_template_file("email_template_fixture", raw_value)


class SMSTemplateFixtureSeeder(BaseSeeder):
    """
    Seed default tenant-scoped ``SMSTemplate`` definitions without overwriting
    existing customized templates.

    Discovers ``fixtures/sms_template/*.json`` across installed apps and loads
    formatted SMS body text from separate files via ``get_template``.
    """

    is_fixture: bool = True
    tenant_type: str = settings.TENANT_TYPE_ORGANIZATION

    loader = FileBasedLoader(
        dir_name="sms_template",
        load_method=FileBasedLoader.LOAD_INDIVIDUAL,
        is_fixture=True,
    )
    method = GetorCreateObject(
        model=SMSTemplate,
        lookup_fields=["interface_type"],
        default_fields=["template", "is_active"],
    )

    def get_template(self, raw_value: str | None) -> str | None:
        """
        Load the SMS body text from the referenced fixture file.
        """
        return _load_template_file("sms_template_fixture", raw_value)
