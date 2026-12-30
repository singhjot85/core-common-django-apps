"""
Pure context builder for billing Jinja template rendering.
"""

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from core.apps.billing.schemas import InvoicePayload, ReceiptPayload


def build_context(
    payload: "InvoicePayload | ReceiptPayload",
    locale: str,
    *,
    doc_type: str,
) -> dict[str, object]:
    """
    Build a plain dictionary context from a validated billing payload.

    No ORM objects or live service handles are placed in the rendering context.
    """
    data = payload.model_dump(mode="python")
    return {
        **data,
        "doc_type": doc_type,
        "locale": locale,
        "payload": data,
    }
