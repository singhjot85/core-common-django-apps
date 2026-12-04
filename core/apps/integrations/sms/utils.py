"""
Tenant-aware SMS template rendering and dispatch helpers.
"""

from typing import Any

from core.apps.integrations.sms import app_settings, get_sms_template_model
from core.apps.integrations.sms.adapters import IntegrationSMSServiceLogAdapter
from core.services import get_sms_service
from core.services.sms import SMSOutput


def render_sms_template(template_key: str, context: dict[str, Any]) -> str:
    """
    Resolve and render a cached ``SMSTemplate`` for the current tenant schema.

    Args:
        template_key (str): Interface type key identifying the SMS template.
        context (dict[str, Any]): Context mapping for placeholder substitution.

    Returns:
        str: Rendered SMS message body.
    """
    SMSTemplate = get_sms_template_model()
    template_data = SMSTemplate.get_template(template_key) or {}
    raw_template = template_data.get("template", "") or ""
    return SMSTemplate.render_template(raw_template, context)


def send_sms_result(
    to: str,
    message: str | None = None,
    template: str | None = None,
    context: dict[str, Any] | None = None,
    integration: Any = None,
    **kwargs: Any,
) -> SMSOutput:
    """
    Dispatch an SMS through ``core.services.get_sms_service`` and return full output contract.
    """
    service = (
        get_sms_service(integration=integration)
        if integration is not None
        else get_sms_service()
    )
    template_id = kwargs.pop("template_id", None)
    return service.send(
        service.INPUT_CONTRACT(
            to=to,
            message=message or "",
            template_key=template,
            context=context or {},
            extra=kwargs,
        ),
        backend_class=app_settings.BACKEND,
        template_renderer=render_sms_template if template else None,
        log_adapter=IntegrationSMSServiceLogAdapter(),
        template_id=template_id,
    )


def send_sms(
    to: str,
    message: str | None = None,
    template: str | None = None,
    context: dict[str, Any] | None = None,
    integration: Any = None,
    **kwargs: Any,
) -> bool:
    """
    Dispatch an SMS via the active integration service and return success flag.
    """
    return send_sms_result(
        to=to,
        message=message,
        template=template,
        context=context,
        integration=integration,
        **kwargs,
    ).success
