"""
Exercise commit-time task dispatch through the email OTP API.
"""

from uuid import uuid4

import pytest

from core.apps.communications.fixtures.seeder import EmailTemplateFixtureSeeder
from core.apps.users.factories import UserFactory
from core.tests.e2e import steps


@pytest.mark.e2e
@pytest.mark.django_db
class TestEmailOTPDispatchFlow:
    """
    Check queued OTP delivery and tenant isolation through HTTP.
    """

    def test_otp_dispatches_after_commit_only_for_own_tenant(
        self, tenant_client, other_tenant_client, run_on_commit, mailoutbox
    ):
        """
        Deliver an OTP after commit and keep it unusable in another tenant.
        """
        EmailTemplateFixtureSeeder().run()
        email = f"scheduled_{uuid4().hex}@example.test"
        UserFactory(email=email)

        with run_on_commit() as callbacks:
            steps.send_email_otp(tenant_client, email=email)
            assert mailoutbox == []

        # 1. send_otp_task, 2. email record_service_log_task, 3. OTP record_service_log_task
        assert len(callbacks) == 3
        assert len(mailoutbox) == 1
        assert mailoutbox[0].to == [email]
        code = steps.extract_otp_from_email(mailoutbox[0])

        with run_on_commit():
            steps.send_email_otp(other_tenant_client, email=email)

        assert len(mailoutbox) == 1
        steps.login_with_email_otp(
            other_tenant_client, email=email, otp_code=code, expected_status=400
        )

        login = steps.login_with_email_otp(tenant_client, email=email, otp_code=code)
        assert login["access"]
        assert login["user"]["email"] == email
