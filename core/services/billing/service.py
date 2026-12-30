"""
Domain-agnostic orchestration service for billing issuance and delivery.

Coordinates document issuance, optional PDF rendering, and optional multi-party
email delivery via caller-supplied ``BillingHooks`` without importing Django
models or domain apps.
"""

import abc
import logging
from typing import Any

from core.services.base import BaseService
from core.services.billing.contracts import (
    BillingDeliveryOptions,
    BillingDeliveryResult,
    BillingDocumentResult,
    BillingHooks,
    BillingInput,
    BillingOutput,
    BillingRecipient,
)
from core.services.email import (
    EmailAttachment,
    EmailInput,
    EmailOutput,
    get_email_service,
)

LOGGER = logging.getLogger(__name__)


class BaseBillingService(BaseService, abc.ABC):
    """
    Orchestrate billing issuance, optional rendering, and multi-party delivery.
    """

    service_label = "CoreBillingService"
    INPUT_CONTRACT: type[BillingInput] = BillingInput
    OUTPUT_CONTRACT: type[BillingOutput] = BillingOutput

    def generate_and_deliver(
        self,
        input_data: BillingInput,
        *,
        hooks: BillingHooks | None = None,
    ) -> BillingOutput:
        """
        Issue a billing document, optionally render its PDF, and deliver emails.

        Email delivery failures never fail the issued document or alter its
        ``render_status``; they are reported in ``deliveries``.
        """
        active_hooks = self._resolve_hooks(input_data.hooks, hooks)
        if active_hooks.issue_document is None:
            raise ValueError("BillingHooks.issue_document is required.")

        document = active_hooks.issue_document(input_data)
        if active_hooks.on_issued is not None:
            active_hooks.on_issued(document)

        if not input_data.delivery.enabled:
            return self.OUTPUT_CONTRACT(success=True, document=document)

        pdf_bytes = self._maybe_render_pdf(document, active_hooks)
        deliveries = self.deliver_existing(
            document,
            input_data.delivery,
            pdf_bytes=pdf_bytes,
            hooks=active_hooks,
        )
        return self.OUTPUT_CONTRACT(
            success=True,
            document=document,
            deliveries=deliveries,
        )

    def deliver_existing(
        self,
        document: BillingDocumentResult,
        delivery: BillingDeliveryOptions,
        *,
        pdf_bytes: bytes | None = None,
        hooks: BillingHooks | None = None,
    ) -> list[BillingDeliveryResult]:
        """
        Deliver an already-issued document to every configured recipient.

        Skips all sends when ``document.already_sent`` is true and treats
        recipients without an email address as logged no-ops.
        """
        active_hooks = hooks or BillingHooks()
        if not delivery.enabled:
            return []

        if document.already_sent:
            LOGGER.info(
                "billing.service.deliver skipped doc_type=%s doc_id=%s reason=already_sent",
                document.doc_type,
                document.doc_id,
            )
            return [
                BillingDeliveryResult(
                    recipient=recipient.email,
                    role=recipient.role,
                    success=True,
                    skipped=True,
                    skip_reason="already_sent",
                )
                for recipient in delivery.recipients
            ]

        results: list[BillingDeliveryResult] = []
        for recipient in delivery.recipients:
            result = self._deliver_to_recipient(
                document,
                recipient,
                delivery,
                pdf_bytes=pdf_bytes,
                hooks=active_hooks,
            )
            results.append(result)
            if (
                not result.success
                and not result.skipped
                and active_hooks.on_delivery_failed is not None
            ):
                active_hooks.on_delivery_failed(document, result)

        if (
            any(r.success and not r.skipped for r in results)
            and active_hooks.on_delivered is not None
        ):
            active_hooks.on_delivered(document, results)

        return results

    def _deliver_to_recipient(
        self,
        document: BillingDocumentResult,
        recipient: BillingRecipient,
        delivery: BillingDeliveryOptions,
        *,
        pdf_bytes: bytes | None,
        hooks: BillingHooks,
    ) -> BillingDeliveryResult:
        """
        Build and dispatch one email for ``recipient`` without raising on failure.
        """
        address = (recipient.email or "").strip()
        if not address:
            LOGGER.info(
                "billing.service.deliver skipped doc_type=%s doc_id=%s role=%s reason=missing_email",
                document.doc_type,
                document.doc_id,
                recipient.role,
            )
            return BillingDeliveryResult(
                recipient="",
                role=recipient.role,
                success=True,
                skipped=True,
                skip_reason="missing_email",
            )

        attachments, signed_url = self._resolve_pdf_delivery(
            document, pdf_bytes, delivery.attach_pdf_max_bytes, hooks
        )
        email_input = self._build_email_input(
            document=document,
            recipient=recipient,
            delivery=delivery,
            attachments=attachments,
            signed_url=signed_url,
            hooks=hooks,
        )
        output = self._dispatch_email(email_input, delivery, hooks)
        return BillingDeliveryResult(
            recipient=address,
            role=recipient.role,
            success=output.success,
            tracking_id=output.tracking_id,
            attached=bool(attachments),
            error="" if output.success else output.message,
        )

    @staticmethod
    def _resolve_hooks(
        input_hooks: BillingHooks | None,
        override_hooks: BillingHooks | None,
    ) -> BillingHooks:
        """
        Prefer call-level hooks over input-level hooks when both are supplied.
        """
        return override_hooks or input_hooks or BillingHooks()

    @staticmethod
    def _maybe_render_pdf(
        document: BillingDocumentResult,
        hooks: BillingHooks,
    ) -> bytes | None:
        """
        Invoke the optional render hook and notify ``on_rendered`` when bytes return.
        """
        if hooks.render_document is None:
            return None
        pdf_bytes = hooks.render_document(document)
        if pdf_bytes is not None and hooks.on_rendered is not None:
            hooks.on_rendered(document, pdf_bytes)
        return pdf_bytes

    @staticmethod
    def _resolve_pdf_delivery(
        document: BillingDocumentResult,
        pdf_bytes: bytes | None,
        max_bytes: int,
        hooks: BillingHooks,
    ) -> tuple[list[EmailAttachment], str | None]:
        """
        Attach the PDF when within size limit; otherwise request a signed URL.
        """
        if pdf_bytes is not None and len(pdf_bytes) <= max_bytes:
            filename = (
                document.pdf_filename
                or f"{document.doc_type}-{document.number or document.doc_id}.pdf"
            )
            return ([EmailAttachment(filename=filename, content=pdf_bytes)], None)
        signed_url = hooks.get_signed_url(document) if hooks.get_signed_url else None
        return ([], signed_url)

    def _build_email_input(
        self,
        *,
        document: BillingDocumentResult,
        recipient: BillingRecipient,
        delivery: BillingDeliveryOptions,
        attachments: list[EmailAttachment],
        signed_url: str | None,
        hooks: BillingHooks,
    ) -> EmailInput:
        """
        Assemble an ``EmailInput`` using the content hook or a concise default body.
        """
        label = document.number or document.doc_id
        context: dict[str, Any] = {
            "doc_type": document.doc_type,
            "doc_id": document.doc_id,
            "number": document.number,
            "currency": document.currency,
            "total": document.total,
            "recipient_name": recipient.name or "",
            "role": recipient.role,
            "locale": delivery.locale or "",
            "download_url": signed_url or "",
            **recipient.context,
        }
        if hooks.render_email_content is not None:
            subject, plain_body, html_body = hooks.render_email_content(
                document, recipient, context
            )
        else:
            subject = f"{document.doc_type.title()} {label}"
            plain_body = self._default_plain_body(document, label, signed_url)
            html_body = None

        return EmailInput(
            to=recipient.email.strip(),
            subject=subject,
            plain_body=plain_body,
            html_body=html_body,
            from_email=delivery.from_email,
            template_key=recipient.template_key or delivery.template_key,
            context=context,
            attachments=attachments,
        )

    @staticmethod
    def _default_plain_body(
        document: BillingDocumentResult,
        label: str,
        signed_url: str | None,
    ) -> str:
        """
        Produce a minimal plain-text body when no email template hook is supplied.
        """
        lines = [
            f"Your {document.doc_type} {label} ({document.currency} {document.total}) is ready."
        ]
        if signed_url:
            lines.append(f"Download link: {signed_url}")
        return "\n".join(lines)

    @staticmethod
    def _dispatch_email(
        email_input: EmailInput,
        delivery: BillingDeliveryOptions,
        hooks: BillingHooks,
    ) -> EmailOutput:
        """
        Send ``email_input`` via the hook override or ``get_email_service()``.
        """
        if hooks.deliver_email is not None:
            return hooks.deliver_email(email_input)

        email_service = get_email_service(integration=delivery.email_integration)
        return email_service.send(
            email_input,
            backend_class=delivery.backend_class,
            log_key=delivery.log_key,
            default_from_email=delivery.from_email,
        )


class MockBillingService(BaseBillingService):
    """
    Mock billing orchestration service for tests and mock-mode integrations.
    """


class BillingService(BaseBillingService):
    """
    Default billing orchestration service.
    """

    MOCK_SERVICE_CLASS: type[BaseBillingService] = MockBillingService
