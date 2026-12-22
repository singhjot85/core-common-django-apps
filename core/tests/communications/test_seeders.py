"""Unit tests for communications template fixture seeders."""

import pytest

from core.apps.communications import get_email_template_model, get_sms_template_model
from core.apps.communications.fixtures.seeder import (
    EmailTemplateFixtureSeeder,
    SMSTemplateFixtureSeeder,
    _load_template_file,
)
from core.libraries.seeder.exceptions import SeederDataLoaderException

EmailTemplate = get_email_template_model()
SMSTemplate = get_sms_template_model()


@pytest.mark.django_db
class TestCommunicationsFixtureSeeders:
    """Verify production email and SMS template fixture seeders."""

    def test_load_template_file_validation_errors(self):
        """_load_template_file returns None for None and raises on blank or missing paths."""
        assert _load_template_file("test", None) is None
        with pytest.raises(SeederDataLoaderException):
            _load_template_file("test", "   ")
        with pytest.raises(SeederDataLoaderException):
            _load_template_file("test", "does_not_exist.txt")

    def test_email_template_fixture_seeder_loads_all_fixtures(self):
        """EmailTemplateFixtureSeeder creates otp_send, otp_verification, and account_unlock."""
        seeder = EmailTemplateFixtureSeeder()
        seeder.run()

        types = set(EmailTemplate.objects.values_list("interface_type", flat=True))
        assert {"otp_send", "otp_verification", "account_unlock"}.issubset(types)
        tpl = EmailTemplate.objects.get(interface_type="otp_send")
        assert tpl.subject
        assert tpl.template
        assert tpl.html_template

    def test_sms_template_fixture_seeder_loads_all_fixtures(self):
        """SMSTemplateFixtureSeeder creates otp, otp_send, and account_unlock."""
        seeder = SMSTemplateFixtureSeeder()
        seeder.run()

        types = set(SMSTemplate.objects.values_list("interface_type", flat=True))
        assert {"otp", "otp_send", "account_unlock"}.issubset(types)
        tpl = SMSTemplate.objects.get(interface_type="otp_send")
        assert tpl.template
