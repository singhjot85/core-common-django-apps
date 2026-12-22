"""
Send rendered email and SMS templates through configured communication services.
"""

from typing import Any

from core.apps.communications import (
    app_settings,
    get_email_template_model,
    get_sms_template_model,
)
from core.apps.communications.constants import (
    EMAIL_LOG_REGISTRY_KEY,
    SMS_LOG_REGISTRY_KEY,
)
from core.services import get_email_service, get_sms_service
from core.services.email import EmailOutput
from core.services.sms import SMSOutput


def send_email(
    to: str, template_name: str, rendering_context: dict[str, Any], **kwargs
) -> EmailOutput:
    """
    Render a tenant email template and send it using communications defaults.

    Side effects:
        - Dispatches one email and queues its delivery log through the service.

    Args:
        to (str): Recipient email address.
        template_name (str): Email template interface type.
        rendering_context (dict[str, Any]): Values used to render template fields.

    Returns:
        EmailOutput: The service's delivery result.
    """
    EmailTemplate = get_email_template_model()
    context = {**rendering_context, **kwargs}
    subject, html_body, plain_body = EmailTemplate.render_email_template(
        template_name, context
    )

    service = get_email_service(integration=app_settings.EMAIL_INTEGRATION)
    return service.send(
        service.INPUT_CONTRACT(
            to=to,
            subject=subject,
            plain_body=plain_body,
            html_body=html_body,
            template_key=template_name,
            context=context,
        ),
        backend_class=app_settings.EMAIL_BACKEND,
        log_key=EMAIL_LOG_REGISTRY_KEY,
        default_from_email=app_settings.DEFAULT_FROM_EMAIL,
    )


def send_sms(
    to: str, template_name: str, rendering_context: dict[str, Any], **kwargs
) -> SMSOutput:
    """
    Render a tenant SMS template and send it using communications defaults.

    Side effects:
        - Dispatches one SMS and queues its delivery log through the service.

    Args:
        to (str): Recipient phone number.
        template_name (str): SMS template interface type.
        rendering_context (dict[str, Any]): Values used to render the message.

    Returns:
        SMSOutput: The service's delivery result.
    """
    SMSTemplate = get_sms_template_model()
    context = {**rendering_context, **kwargs}
    message = SMSTemplate.render_sms_template(template_name, context)

    service = get_sms_service(integration=app_settings.SMS_INTEGRATION)
    return service.send(
        service.INPUT_CONTRACT(
            to=to,
            message=message,
            template_key=template_name,
            context=context,
        ),
        backend_class=app_settings.SMS_BACKEND,
        log_key=SMS_LOG_REGISTRY_KEY,
        default_from_number=app_settings.DEFAULT_FROM_NUMBER,
    )
