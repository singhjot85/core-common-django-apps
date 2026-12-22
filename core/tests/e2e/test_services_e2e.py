"""End-to-end tests for every refactored core service, including Celery tasks and Beat jobs."""

from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from django.contrib.sessions.backends.db import SessionStore
from django.contrib.sessions.models import Session
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from rest_framework_simplejwt.token_blacklist.models import (
    BlacklistedToken,
    OutstandingToken,
)
from rest_framework_simplejwt.tokens import RefreshToken

from core.apps.communications import get_email_log_model, get_sms_log_model
from core.apps.communications.constants import (
    EmailLogStatusChoices,
    EmailTemplateInterfaceTypeChoices,
    SMSLogStatusChoices,
    SMSTemplateInterfaceTypeChoices,
)
from core.apps.communications.factories import EmailTemplateFactory, SMSTemplateFactory
from core.apps.communications.utils import send_email, send_sms
from core.apps.crm.constants import IdentityStatusChoices, IdentityTypeChoices
from core.apps.crm.factories import CustomerFactory, CustomerIdentificationFactory
from core.apps.crm.interface_types import CRMInterfaceTypeChoices
from core.apps.crm.tasks import process_unverified_identifications
from core.apps.integrations.payments.utils import charge_payment, refund_payment
from core.apps.users import get_otp_log_model
from core.apps.users.constants import OTPChannelChoices, OTPPurposeChoices
from core.apps.users.factories import UserFactory
from core.apps.users.tasks import send_otp_task
from core.apps.users.utils import (
    OTP_NAMESPACE,
    is_user_locked,
    record_user_failed_attempt,
    unlock_user_account,
)
from core.libraries.swappable_settings.factories import ConfigurationFactory
from core.services.otp import OTPVerifyInput, get_verify_otp_service
from core.services.payments.backends import ConsolePaymentBackend
from core.services.registry import service_log_registry
from core.tests.e2e import steps

EmailLog = get_email_log_model()
SMSLog = get_sms_log_model()
OTPLog = get_otp_log_model()


@pytest.fixture(autouse=True)
def _clear_cache():
    cache.clear()
    yield
    cache.clear()


@pytest.mark.e2e
@pytest.mark.django_db
class TestCommunicationsServicesE2E:
    """E2E flows for Email and SMS services backed by templates and record_service_log_task."""

    def test_email_service_end_to_end_delivery_and_log(self, run_on_commit, mailoutbox):
        """Seed EmailTemplate, send via communications.send_email, verify outbox and EmailLog."""
        EmailTemplateFactory(
            interface_type=EmailTemplateInterfaceTypeChoices.OTP_SEND,
            subject="Welcome {{ name }}",
            template="Hello {{ name }}, code is {{ code }}",
            html_template="<p>Hello {{ name }}, code is {{ code }}</p>",
        )

        with run_on_commit():
            output = send_email(
                "e2e_email@example.test",
                EmailTemplateInterfaceTypeChoices.OTP_SEND,
                {"name": "Ada", "code": "654321"},
            )

        assert output.success is True
        assert len(mailoutbox) == 1
        assert mailoutbox[0].subject == "Welcome Ada"
        assert "654321" in mailoutbox[0].body

        log = EmailLog.objects.get(reference_id=output.tracking_id)
        assert log.recipient == "e2e_email@example.test"
        assert log.status == EmailLogStatusChoices.SUCCESS.value

    def test_sms_service_end_to_end_delivery_and_log(self, run_on_commit):
        """Seed SMSTemplate, send via communications.send_sms, verify SMSLog."""
        SMSTemplateFactory(
            interface_type=SMSTemplateInterfaceTypeChoices.OTP_SEND,
            template="SMS OTP: {{ code }}",
        )

        with run_on_commit():
            output = send_sms(
                "+12025550142",
                SMSTemplateInterfaceTypeChoices.OTP_SEND,
                {"code": "112233"},
            )

        assert output.success is True
        log = SMSLog.objects.get(reference_id=output.tracking_id)
        assert log.recipient == "+12025550142"
        assert log.status == SMSLogStatusChoices.SUCCESS.value


@pytest.mark.e2e
@pytest.mark.django_db
class TestOTPAndAuthLockoutTasksE2E:
    """E2E flows for Celery-initiated OTP send/verify/lockout and auth_lockout services."""

    def test_send_otp_task_verify_and_append_only_logs(self, run_on_commit, mailoutbox):
        """Seed user and templates, run send_otp_task, verify OTP, and inspect linked OTPLog rows."""
        user = UserFactory(email="e2e_otp_svc@example.test")
        EmailTemplateFactory(
            interface_type=EmailTemplateInterfaceTypeChoices.OTP_SEND,
            subject="Login OTP",
            template="Your OTP is {{ code }}",
            html_template="<p>{{ code }}</p>",
        )

        with run_on_commit():
            send_otp_task(
                identifier=user.email,
                channel=OTPChannelChoices.EMAIL,
                purpose=OTPPurposeChoices.LOGIN,
            )

        assert len(mailoutbox) == 1
        code = steps.extract_otp_from_email(mailoutbox[0])

        with run_on_commit():
            verify_out = get_verify_otp_service().verify(
                OTPVerifyInput(
                    identifier=user.email,
                    code=code,
                    namespace=OTP_NAMESPACE,
                ),
                log_key="users.otplog",
            )

        assert verify_out.valid is True
        logs = list(
            OTPLog.objects.filter(reference_id=verify_out.reference_id).order_by(
                "created"
            )
        )
        assert [row.status for row in logs] == ["sent", "verified"]

    def test_auth_lockout_revokes_sessions_emails_unlock_and_restores_user(
        self, run_on_commit, mailoutbox, settings
    ):
        """Seed user with active session and JWT, exhaust attempts, unlock via emailed token."""
        settings.FRONTEND_URL = "https://app.example.test"
        user = UserFactory(
            username="e2e_auth_lock",
            email="e2e_auth_lock@example.test",
            is_active=True,
        )
        EmailTemplateFactory(
            interface_type=EmailTemplateInterfaceTypeChoices.ACCOUNT_UNLOCK,
            subject="Unlock Account",
            template="Click: {{ unlock_url }}",
            html_template='<a href="{{ unlock_url }}">Unlock</a>',
        )
        session = SessionStore()
        session["_auth_user_id"] = str(user.pk)
        session.save()
        RefreshToken.for_user(user)

        for _ in range(4):
            _, locked = record_user_failed_attempt(user.email)
            assert locked is False

        with run_on_commit():
            remaining, locked = record_user_failed_attempt(user.email)

        assert remaining == 0
        assert locked is True
        assert is_user_locked(user.email) is True
        user.refresh_from_db()
        assert user.is_active is False
        assert not Session.objects.filter(session_key=session.session_key).exists()
        token_ids = list(
            OutstandingToken.objects.filter(user=user).values_list("id", flat=True)
        )
        assert BlacklistedToken.objects.filter(token_id__in=token_ids).count() == len(
            token_ids
        )

        assert len(mailoutbox) == 1
        token = steps.extract_unlock_token_from_email(mailoutbox[0])
        unlocked, _ = unlock_user_account(token)
        assert unlocked is True
        user.refresh_from_db()
        assert user.is_active is True
        assert is_user_locked(user.email) is False


@pytest.mark.e2e
@pytest.mark.django_db
class TestOCRBeatJobE2E:
    """E2E flow for the OCR Celery Beat periodic task seeded via factories."""

    def test_process_unverified_identifications_beat_task(self):
        """Seed OCR configs and pending identification, run Beat task with fake text extraction."""
        ConfigurationFactory(
            interface_type=CRMInterfaceTypeChoices.CRM_CONFIGURATION.value,
            details={
                "max_document_upload_size": 10 * 1024 * 1024,
                "ocr_native_text_min_chars": 50,
            },
        )
        ConfigurationFactory(
            interface_type=CRMInterfaceTypeChoices.OCR_CONFIGURATION.value,
            details={
                "ocr_dpi": 200,
                "ocr_lang": "eng+hin",
                "ocr_min_chars": 30,
                "ocr_mask_pii": True,
                "ocr_max_document_size": 10 * 1024 * 1024,
                "ocr_max_page_count": 5,
            },
        )
        customer = CustomerFactory(first_name="E2E", last_name="OCR")
        identification = CustomerIdentificationFactory(
            customer=customer,
            type=IdentityTypeChoices.AADHAAR,
            document=SimpleUploadedFile(
                "aadhaar.pdf", b"%PDF-1.4 fake pdf", content_type="application/pdf"
            ),
            status=IdentityStatusChoices.PENDING.value,
        )
        try:
            with (
                patch("core.services.ocr.service.validate_pdf"),
                patch(
                    "core.services.ocr.service.extract_text",
                    return_value=(
                        "GOVERNMENT OF INDIA\nE2E OCR\n"
                        "DOB: 15/08/1990\nFEMALE\n9999 1234 5678"
                    ),
                ),
            ):
                stats = process_unverified_identifications(batch_size=10)

            assert stats["total"] >= 1
            assert stats["verified"] >= 1
            identification.refresh_from_db()
            assert identification.status == IdentityStatusChoices.VERIFIED.value
            assert identification.is_verified is True
            assert identification.details["aadhaar_number"] == "XXXXXXXX5678"
        finally:
            if identification.document:
                identification.document.delete(save=False)


@pytest.mark.e2e
@pytest.mark.django_db
class TestPaymentsServicesE2E:
    """E2E flow for split payment charge and refund services with queued log persistence."""

    def test_charge_and_refund_end_to_end_with_redacted_log(
        self, run_on_commit, monkeypatch
    ):
        """Charge then refund via ConsolePaymentBackend and confirm redacted log payload."""
        recorded: list[tuple[dict, dict]] = []

        class _E2EPaymentLog:
            @classmethod
            def record_service_log(cls, input_data: dict, output: dict, **log_fields):
                recorded.append((input_data, output))
                return SimpleNamespace(pk=f"e2e-pay-{len(recorded)}")

        monkeypatch.setitem(
            service_log_registry._registry,
            "e2e.paymentlog",
            _E2EPaymentLog,
        )

        with run_on_commit():
            charge_out = charge_payment(
                amount=Decimal("100.00"),
                currency="inr",
                source="tok_sensitive",
                backend_class=ConsolePaymentBackend,
                log_key="e2e.paymentlog",
            )
            refund_out = refund_payment(
                transaction_id=charge_out.transaction_id,
                amount=Decimal("25.00"),
                currency="inr",
                backend_class=ConsolePaymentBackend,
                log_key="e2e.paymentlog",
            )

        assert charge_out.success is True
        assert refund_out.success is True
        assert len(recorded) == 2
        assert recorded[0][0]["source"] != "tok_sensitive"
        assert recorded[0][0]["source"] == "default"
        assert recorded[0][0]["amount"] == "100.00"
        assert recorded[0][1]["currency"] == "INR"
        assert recorded[1][1]["transaction_id"] == charge_out.transaction_id
