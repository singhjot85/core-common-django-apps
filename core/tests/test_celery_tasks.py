import inspect
from unittest.mock import MagicMock, patch

from celery import shared_task
from celery.app.trace import build_tracer
from django.conf import settings

from core.apps.crm.tasks import process_unverified_identifications
from core.apps.integrations.email.tasks import log_email_dispatch
from core.apps.integrations.payments.tasks import log_payment_dispatch
from core.apps.integrations.sms.tasks import log_sms_dispatch
from core.apps.scheduling.celery import celery_app
from core.apps.scheduling.celery.tenant_aware import (
    restore_schema_context,
    switch_schema_context,
)
from core.apps.tenants.tasks import provision_tenant_schema
from core.apps.users.tasks import (
    create_otp_log_task,
    send_account_unlock_email_task,
    send_otp_task,
)


@shared_task(bind=True, ignore_result=True)
def dummy_parameter_task(self, tenant_id: str):
    return f"processed-{tenant_id}"


@shared_task(bind=True, ignore_result=True)
def dummy_failing_task(self):
    raise ValueError("forced failure for retry test")


class TestTenantAwareCeleryTasks:
    def test_tenant_aware_task_attributes(self):
        """Verify default 3x retry attributes on tasks."""
        assert dummy_parameter_task.autoretry_for == (Exception,)
        assert dummy_parameter_task.max_retries == 3
        assert dummy_parameter_task.default_retry_delay == 60

    def test_schema_name_stripped_before_task_execution(self):
        """Verify _schema_name is stripped from kwargs before task execution."""
        tracer = build_tracer(
            dummy_parameter_task.name, dummy_parameter_task, app=celery_app
        )
        kwargs = {"tenant_id": "test-uuid-123", "_schema_name": "public"}

        res = tracer("test-task-uuid-1", (), kwargs, request={})
        assert res.retval == "processed-test-uuid-123"

    def test_provision_tenant_schema_signature(self):
        """Verify provision_tenant_schema has explicit tenant_id signature."""
        sig = inspect.signature(provision_tenant_schema)
        params = list(sig.parameters.keys())
        # Bound tasks have 'self' bound at runtime, signature shows tenant_id
        assert "tenant_id" in params

    @patch("django.db.connection.set_schema_to_public")
    def test_switch_schema_context_public(self, mock_set_public):
        """Verify switch_schema_context correctly handles public schema without querying tenant model."""
        task = MagicMock()
        kwargs = {"tenant_id": "123", "_schema_name": "public"}

        with patch("django.db.connection.schema_name", "some_other_tenant"):
            switch_schema_context(task, kwargs)

        assert "_schema_name" not in kwargs
        mock_set_public.assert_called_once()

    @patch("django.db.connection.set_schema_to_public")
    @patch("django.db.connection.set_schema")
    def test_restore_schema_context(self, mock_set_schema, mock_set_public):
        """Verify restore_schema_context correctly restores previous schema."""
        task = MagicMock()
        task._old_schema = ("public", True)

        with patch("django.db.connection.schema_name", "tenant_a"):
            restore_schema_context(task)

        mock_set_public.assert_called_once()
        mock_set_schema.assert_not_called()

    def test_task_autoretry_on_failure(self):
        """Verify Celery task triggers retry on unhandled exception."""
        with patch.object(
            dummy_failing_task, "retry", wraps=dummy_failing_task.retry
        ) as mock_retry:
            try:
                dummy_failing_task.apply()
            except Exception:
                pass
            assert mock_retry.called
            assert mock_retry.call_count >= 1

    def test_celery_queues_and_task_routing(self):
        """Verify default, scheduled, light, and heavy queues and task assignments."""
        queue_names = {q.name for q in settings.CELERY_TASK_QUEUES}
        assert queue_names == {"default", "scheduled", "light", "heavy"}
        assert settings.CELERY_TASK_DEFAULT_QUEUE == "default"
        assert process_unverified_identifications.queue == "scheduled"
        assert log_email_dispatch.queue == "light"
        assert log_sms_dispatch.queue == "light"
        assert log_payment_dispatch.queue == "light"
        assert create_otp_log_task.queue == "light"
        assert send_otp_task.queue == "heavy"
        assert send_account_unlock_email_task.queue == "heavy"
        assert provision_tenant_schema.queue == "heavy"
