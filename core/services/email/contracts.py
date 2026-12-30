"""
Data contracts for Email delivery service.
"""

from dataclasses import dataclass, field
from typing import Any

from core.services.base import BaseServiceContract


@dataclass
class EmailAttachment:
    """
    Binary attachment payload passed to Django's email message builder.
    """

    filename: str
    content: bytes
    mimetype: str = "application/pdf"

    def to_log_dict(self) -> dict[str, Any]:
        """
        Return attachment metadata without raw binary content for logging.
        """
        return {
            "filename": self.filename,
            "mimetype": self.mimetype,
            "size_bytes": len(self.content),
        }


@dataclass
class EmailInput(BaseServiceContract):
    """
    Describe an email recipient, rendered content, sender, and delivery metadata.
    """

    to: str
    subject: str = ""
    plain_body: str = ""
    html_body: str | None = None
    from_email: str | None = None
    template_key: str | None = None
    context: dict[str, Any] = field(default_factory=dict)
    attachments: list[EmailAttachment] = field(default_factory=list)
    tracking_id: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)

    def _normalize_attachments(
        self, value: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        """
        Strip raw attachment bytes before serializing service logs.
        """
        return [
            item.to_log_dict()
            if isinstance(item, EmailAttachment)
            else {
                "filename": item.get("filename", ""),
                "mimetype": item.get("mimetype", "application/octet-stream"),
                "size_bytes": len(item.get("content", b"")),
            }
            for item in self.attachments
        ]


@dataclass
class EmailOutput(BaseServiceContract):
    """
    Describe whether email dispatch succeeded and its tracking and error details.
    """

    success: bool
    tracking_id: str
    # backend: str
    status: str = "failed"
    message: str = ""
    traceback: str = ""
