"""
Tenant-aware email template rendering and dispatch helpers.
"""

from typing import Any

from core.apps.integrations.email import app_settings, get_email_template_model
from core.apps.integrations.email.adapters import IntegrationEmailServiceLogAdapter
from core.services import get_email_service
from core.services.email import EmailInput, EmailOutput


def render_email_template(
    template_key: str, context: dict[str, Any]
) -> tuple[str, str, str | None]:
    """
    Resolve and render a cached ``EmailTemplate`` for the current tenant schema.

    Args:
        template_key (str): Interface type key identifying the template.
        context (dict[str, Any]): Context mapping for placeholder substitution.

    Returns:
        tuple[str, str, str | None]: Rendered ``(subject, plain_body, html_body)``.
    """
    EmailTemplate = get_email_template_model()
    template_data = EmailTemplate.get_template(template_key) or {}
    subject = EmailTemplate.render_template(template_data.get("subject", ""), context)
    raw_plain = template_data.get("plain_text") or template_data.get("template") or ""
    plain_content = EmailTemplate.render_template(raw_plain, context)
    raw_html = template_data.get("html_template") or ""
    html_content = (
        EmailTemplate.render_template(raw_html, context) if raw_html else None
    )
    return subject, plain_content, html_content


def send_email_result(
    to: str,
    template: str | None = None,
    subject: str | None = None,
    context: dict[str, Any] | None = None,
    plain_body: str | None = None,
    html_body: str | None = None,
    integration: Any = None,
    **kwargs: Any,
) -> EmailOutput:
    """
    Dispatch an email through ``core.services.get_email_service`` and return full output contract.
    """
    service = (
        get_email_service(integration=integration)
        if integration is not None
        else get_email_service()
    )
    template_id = kwargs.pop("template_id", None)
    return service.send(
        EmailInput(
            to=to,
            subject=subject or "",
            plain_body=plain_body or "",
            html_body=html_body,
            template_key=template,
            context=context or {},
            extra=kwargs,
        ),
        backend_class=app_settings.BACKEND,
        default_from_email=app_settings.DEFAULT_FROM_EMAIL,
        template_renderer=render_email_template if template else None,
        log_adapter=IntegrationEmailServiceLogAdapter(),
        template_id=template_id,
    )


def send_email(
    to: str,
    template: str | None = None,
    subject: str | None = None,
    context: dict[str, Any] | None = None,
    plain_body: str | None = None,
    html_body: str | None = None,
    integration: Any = None,
    **kwargs: Any,
) -> bool:
    """
    Dispatch an email via the active integration service and return success flag.
    """
    return send_email_result(
        to=to,
        template=template,
        subject=subject,
        context=context,
        plain_body=plain_body,
        html_body=html_body,
        integration=integration,
        **kwargs,
    ).success
