"""
High-level billing orchestration helpers bridging ``core.apps.billing`` and
``core.services.billing``.
"""

from collections.abc import Mapping, Sequence
from typing import TYPE_CHECKING

from core.apps.billing import app_settings
from core.apps.billing.constants import BillingDocumentType
from core.apps.billing.rendering.generator import generate_pdf
from core.apps.billing.schemas import PaymentInfo
from core.apps.billing.services import issue_invoice, issue_receipt
from core.services.billing import (
    BillingDeliveryOptions,
    BillingDocumentResult,
    BillingHooks,
    BillingInput,
    BillingOutput,
    BillingRecipient,
    get_billing_service,
)

if TYPE_CHECKING:
    from core.apps.billing.models_abstract import AbstractBillingFinancialDocument


def _document_to_result(
    doc: "AbstractBillingFinancialDocument",
    *,
    created: bool,
) -> BillingDocumentResult:
    """
    Convert a persisted invoice or receipt into a ``BillingDocumentResult``.
    """
    total = getattr(doc, "grand_total", None)
    if total is None:
        total = getattr(doc, "amount_paid", "0")
    return BillingDocumentResult(
        doc_type=str(doc.DOC_TYPE),
        doc_id=str(doc.pk),
        number=doc.number,
        created=created,
        render_status=doc.render_status,
        currency=doc.currency,
        total=str(total),
        already_sent=doc.sent_at is not None,
        pdf_filename=f"{doc.DOC_TYPE}-{doc.number or doc.pk}.pdf",
    )


def _default_recipients(
    doc: "AbstractBillingFinancialDocument",
    recipients: Sequence[BillingRecipient] | None,
) -> list[BillingRecipient]:
    """
    Return explicit recipients or default to ``payload.recipient.email``.
    """
    if recipients is not None:
        return list(recipients)
    recipient_data = doc.payload.get("recipient") or {}
    return [
        BillingRecipient(
            email=str(recipient_data.get("email") or ""),
            role="recipient",
            name=recipient_data.get("name"),
        )
    ]


def _resolve_delivery_options(
    *,
    deliver_email: bool | None,
    recipients: Sequence[BillingRecipient] | None,
    delivery: BillingDeliveryOptions | None,
    doc: "AbstractBillingFinancialDocument | None" = None,
) -> BillingDeliveryOptions:
    """
    Build ``BillingDeliveryOptions`` respecting runtime-over-app-setting precedence.
    """
    if delivery is not None:
        return delivery
    enabled = (
        bool(deliver_email)
        if deliver_email is not None
        else bool(app_settings.AUTO_SEND_EMAIL_ON_RENDER)
    )
    resolved_recipients = (
        _default_recipients(doc, recipients)
        if doc is not None
        else list(recipients or [])
    )
    return BillingDeliveryOptions(
        enabled=enabled,
        recipients=resolved_recipients,
        template_key=app_settings.EMAIL_TEMPLATE_KEY or None,
        locale=str(doc.payload.get("locale") or "") if doc is not None else None,
    )


def _merge_hooks(
    default_hooks: BillingHooks,
    overrides: BillingHooks | None,
) -> BillingHooks:
    """
    Overlay caller-supplied hook overrides onto default billing hooks.
    """
    if overrides is None:
        return default_hooks
    return BillingHooks(
        issue_document=overrides.issue_document or default_hooks.issue_document,
        render_document=overrides.render_document or default_hooks.render_document,
        deliver_email=overrides.deliver_email or default_hooks.deliver_email,
        render_email_content=overrides.render_email_content
        or default_hooks.render_email_content,
        get_signed_url=overrides.get_signed_url or default_hooks.get_signed_url,
        on_issued=overrides.on_issued or default_hooks.on_issued,
        on_rendered=overrides.on_rendered or default_hooks.on_rendered,
        on_delivered=overrides.on_delivered or default_hooks.on_delivered,
        on_delivery_failed=overrides.on_delivery_failed
        or default_hooks.on_delivery_failed,
    )


def generate_and_deliver_invoice(
    payload: Mapping[str, object],
    *,
    recipients: Sequence[BillingRecipient] | None = None,
    deliver_email: bool | None = None,
    delivery: BillingDeliveryOptions | None = None,
    hooks: BillingHooks | None = None,
    render_sync: bool = False,
) -> BillingOutput:
    """
    Issue an invoice and optionally render/email it via ``get_billing_service()``.

    Precedence for email delivery: explicit ``delivery`` -> runtime
    ``deliver_email`` flag -> ``app_settings.AUTO_SEND_EMAIL_ON_RENDER``.
    """
    issued_doc_holder: list[AbstractBillingFinancialDocument] = []

    def _issue(_input: BillingInput) -> BillingDocumentResult:
        doc, created = issue_invoice(_input.payload)
        issued_doc_holder.append(doc)
        return _document_to_result(doc, created=created)

    def _render(_result: BillingDocumentResult) -> bytes | None:
        if not render_sync or not issued_doc_holder:
            return None
        doc = issued_doc_holder[0]
        return generate_pdf(str(doc.DOC_TYPE), doc.payload, doc.template)

    resolved_delivery = _resolve_delivery_options(
        deliver_email=deliver_email,
        recipients=recipients,
        delivery=delivery,
    )
    if resolved_delivery.enabled and not resolved_delivery.recipients:
        # Defer defaulting to payload.recipient until after issue_invoice() runs.
        def _issue_with_default_recipient(
            _input: BillingInput,
        ) -> BillingDocumentResult:
            result = _issue(_input)
            resolved_delivery.recipients.extend(
                _default_recipients(issued_doc_holder[0], None)
            )
            return result

        issue_hook = _issue_with_default_recipient
    else:
        issue_hook = _issue

    billing_hooks = _merge_hooks(
        BillingHooks(issue_document=issue_hook, render_document=_render),
        hooks,
    )
    billing_input = BillingInput(
        doc_type=BillingDocumentType.INVOICE,
        payload=dict(payload),
        delivery=resolved_delivery,
        hooks=billing_hooks,
    )
    return get_billing_service().generate_and_deliver(billing_input)


def generate_and_deliver_receipt(
    payment_info: "Mapping[str, object] | PaymentInfo",
    *,
    recipients: Sequence[BillingRecipient] | None = None,
    deliver_email: bool | None = None,
    delivery: BillingDeliveryOptions | None = None,
    hooks: BillingHooks | None = None,
    render_sync: bool = False,
) -> BillingOutput:
    """
    Issue a receipt from ``PaymentInfo`` and optionally render/email it via
    ``get_billing_service()``.
    """
    normalized = (
        payment_info.to_service_payload()
        if isinstance(payment_info, PaymentInfo)
        else dict(payment_info)
    )
    issued_doc_holder: list[AbstractBillingFinancialDocument] = []

    def _issue(_input: BillingInput) -> BillingDocumentResult:
        doc, created = issue_receipt(_input.payload)
        issued_doc_holder.append(doc)
        return _document_to_result(doc, created=created)

    def _render(_result: BillingDocumentResult) -> bytes | None:
        if not render_sync or not issued_doc_holder:
            return None
        doc = issued_doc_holder[0]
        return generate_pdf(str(doc.DOC_TYPE), doc.payload, doc.template)

    resolved_delivery = _resolve_delivery_options(
        deliver_email=deliver_email,
        recipients=recipients,
        delivery=delivery,
    )
    if resolved_delivery.enabled and not resolved_delivery.recipients:

        def _issue_with_default_recipient(
            _input: BillingInput,
        ) -> BillingDocumentResult:
            result = _issue(_input)
            resolved_delivery.recipients.extend(
                _default_recipients(issued_doc_holder[0], None)
            )
            return result

        issue_hook = _issue_with_default_recipient
    else:
        issue_hook = _issue

    billing_hooks = _merge_hooks(
        BillingHooks(issue_document=issue_hook, render_document=_render),
        hooks,
    )
    billing_input = BillingInput(
        doc_type=BillingDocumentType.RECEIPT,
        payload=normalized,
        delivery=resolved_delivery,
        hooks=billing_hooks,
    )
    return get_billing_service().generate_and_deliver(billing_input)
