"""
Verify EmailTemplate base layout inheritance across communications and billing fixtures.
"""

import pytest

from core.apps.communications import get_email_template_model
from core.apps.communications.fixtures.seeder import EmailTemplateFixtureSeeder

EmailTemplate = get_email_template_model()


@pytest.mark.django_db
class TestEmailTemplateFixtures:
    """
    Seed email template fixtures and verify billing and communications templates
    inherit ``base_template::html_template.html``.
    """

    def test_seed_and_render_invoice_and_receipt_templates(self, tenant_schema) -> None:
        """
        ``EmailTemplateFixtureSeeder`` loads ``base_template`` from communications
        and ``invoice`` / ``receipt`` from billing, rendering via inheritance.
        """
        seeder = EmailTemplateFixtureSeeder()
        seeder.run()

        for iface in (
            "base_template",
            "invoice",
            "receipt",
            "otp_send",
            "otp_verification",
            "account_unlock",
        ):
            assert EmailTemplate.objects.filter(interface_type=iface).exists(), iface

        inv_subject, inv_html, inv_text = EmailTemplate.render_email_template(
            "invoice",
            {
                "number": "INV-001",
                "currency": "INR",
                "total": "118.00",
                "recipient_name": "Alice",
                "brand_name": "Acme",
            },
        )
        assert "INV-001" in inv_subject
        assert "INV-001" in inv_text
        assert "INV-001" in inv_html
        assert "Acme" in inv_html
        assert "#255d76" in inv_html

        rcp_subject, rcp_html, rcp_text = EmailTemplate.render_email_template(
            "receipt",
            {
                "number": "RCP-001",
                "currency": "INR",
                "total": "118.00",
                "recipient_name": "Alice",
                "download_url": "https://example.com/rcp.pdf",
            },
        )
        assert "RCP-001" in rcp_subject
        assert "https://example.com/rcp.pdf" in rcp_text
        assert "https://example.com/rcp.pdf" in rcp_html
        assert "#255d76" in rcp_html
