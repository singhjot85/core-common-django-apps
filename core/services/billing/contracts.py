"""
Data contracts for the domain-agnostic billing orchestration service.
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Literal

from core.services.base import BaseServiceContract

if TYPE_CHECKING:
    from core.services.email.contracts import EmailInput, EmailOutput

DEFAULT_ATTACH_PDF_MAX_BYTES = 5 * 1024 * 1024


@dataclass
class BillingRecipient:
    """
    Target party for delivering an issued billing document via email.
    """

    email: str = ""
    role: str = "recipient"
    name: str | None = None
    template_key: str | None = None
    context: dict[str, Any] = field(default_factory=dict)


@dataclass
class BillingDeliveryOptions:
    """
    Optional multi-party email delivery settings for one orchestration call.
    """

    enabled: bool = False
    recipients: list[BillingRecipient] = field(default_factory=list)
    attach_pdf_max_bytes: int = DEFAULT_ATTACH_PDF_MAX_BYTES
    from_email: str | None = None
    template_key: str | None = None
    locale: str | None = None
    email_integration: str | None = None
    backend_class: str | None = None
    log_key: str | None = None


@dataclass
class BillingDocumentResult:
    """
    Normalized summary of an issued invoice or receipt returned by hooks.
    """

    doc_type: str
    doc_id: str
    number: str | None = None
    created: bool = True
    render_status: str = "pending"
    currency: str = ""
    total: str = "0"
    already_sent: bool = False
    pdf_filename: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)


@dataclass
class BillingDeliveryResult:
    """
    Per-recipient outcome produced by billing document email delivery.
    """

    recipient: str
    role: str
    success: bool
    skipped: bool = False
    skip_reason: str = ""
    tracking_id: str = ""
    attached: bool = False
    error: str = ""


@dataclass
class BillingHooks:
    """
    Domain callbacks allowing apps and hosts to plug into billing orchestration.
    """

    issue_document: Callable[["BillingInput"], BillingDocumentResult] | None = None
    render_document: Callable[[BillingDocumentResult], bytes | None] | None = None
    deliver_email: Callable[["EmailInput"], "EmailOutput"] | None = None
    render_email_content: (
        Callable[
            [BillingDocumentResult, BillingRecipient, dict[str, Any]],
            tuple[str, str, str | None],
        ]
        | None
    ) = None
    get_signed_url: Callable[[BillingDocumentResult], str | None] | None = None
    on_issued: Callable[[BillingDocumentResult], None] | None = None
    on_rendered: Callable[[BillingDocumentResult, bytes], None] | None = None
    on_delivered: (
        Callable[[BillingDocumentResult, list[BillingDeliveryResult]], None] | None
    ) = None
    on_delivery_failed: (
        Callable[[BillingDocumentResult, BillingDeliveryResult], None] | None
    ) = None


@dataclass
class BillingInput(BaseServiceContract):
    """
    Standard input payload for issuing and optionally delivering a billing document.
    """

    doc_type: Literal["invoice", "receipt"]
    payload: dict[str, Any]
    delivery: BillingDeliveryOptions = field(default_factory=BillingDeliveryOptions)
    hooks: BillingHooks | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def _normalize_hooks(self, value: Any) -> None:
        """
        Exclude runtime callable hooks from serialized log representations.
        """
        return None


@dataclass
class BillingOutput(BaseServiceContract):
    """
    Outcome of issuing and optionally delivering a billing document.
    """

    success: bool
    document: BillingDocumentResult
    deliveries: list[BillingDeliveryResult] = field(default_factory=list)
    error: str = ""
