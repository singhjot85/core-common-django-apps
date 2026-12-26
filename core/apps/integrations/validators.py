"""
Validators for uploaded provider credential files.
"""

import base64
import binascii
import re
import typing

from cryptography import x509
from cryptography.hazmat.primitives import serialization
from django.core.exceptions import ValidationError

if typing.TYPE_CHECKING:
    from django.core.files.base import File

MAX_CREDENTIAL_FILE_SIZE_BYTES = 1024 * 1024  # 1 MiB

_PEM_BLOCK_RE = re.compile(
    r"-----BEGIN ([A-Z0-9 ]+)-----\r?\n([A-Za-z0-9+/=\r\n]+)-----END \1-----"
)
_PRIVATE_KEY_LABELS = frozenset(
    {"PRIVATE KEY", "RSA PRIVATE KEY", "EC PRIVATE KEY", "DSA PRIVATE KEY"}
)
_PUBLIC_KEY_LABELS = frozenset({"PUBLIC KEY", "RSA PUBLIC KEY"})
_ENCRYPTED_KEY_LABELS = frozenset({"ENCRYPTED PRIVATE KEY"})
_CERT_LABELS = frozenset({"CERTIFICATE"})
_ALLOWED_LABELS = (
    _PRIVATE_KEY_LABELS | _PUBLIC_KEY_LABELS | _ENCRYPTED_KEY_LABELS | _CERT_LABELS
)


def validate_credential_pem_file(file_obj: "File") -> None:
    """
    Validate that an uploaded credential file is a bounded, valid PEM document.

    Inspects actual file content and parses recognized cryptographic structures
    rather than trusting filename extensions or MIME types. Restores the
    file stream position after reading.

    Args:
        file_obj (File): Uploaded Django file object to inspect.

    Raises:
        ValidationError:
        - File exceeds ``MAX_CREDENTIAL_FILE_SIZE_BYTES``.
        - File is empty, non-ASCII, contains no PEM blocks, or uses an unsupported label.
        - PEM base64 body or cryptographic key/certificate structure is invalid.
    """
    _check_file_size(file_obj)
    raw = _read_file_bytes(file_obj)
    if not raw.strip():
        raise ValidationError("Credential file must not be empty.")
    text = _decode_pem_text(raw)
    matches = list(_PEM_BLOCK_RE.finditer(text))
    if not matches:
        raise ValidationError("Credential file must contain valid PEM content.")
    for match in matches:
        label = match.group(1)
        block_bytes = match.group(0).encode("ascii")
        body = "".join(match.group(2).split())
        _check_pem_label(label)
        _check_pem_base64(body, label)
        _parse_pem_structure(label, block_bytes)


def _check_file_size(file_obj: "File") -> None:
    """
    Reject credential files exceeding ``MAX_CREDENTIAL_FILE_SIZE_BYTES``.
    """
    size = file_obj.size
    if size is not None and size > MAX_CREDENTIAL_FILE_SIZE_BYTES:
        raise ValidationError(
            f"Credential file exceeds maximum size of {MAX_CREDENTIAL_FILE_SIZE_BYTES} bytes."
        )


def _read_file_bytes(file_obj: "File") -> bytes:
    """
    Read the full file bytes and restore the original stream position.
    """
    position = file_obj.tell()
    try:
        file_obj.seek(0)
        data = file_obj.read()
    finally:
        file_obj.seek(position)
    if isinstance(data, str):
        return data.encode("utf-8")
    return data


def _decode_pem_text(raw: bytes) -> str:
    """
    Decode PEM bytes strictly as ASCII text.
    """
    try:
        return raw.decode("ascii")
    except UnicodeDecodeError as exc:
        raise ValidationError(
            "Credential file must contain valid ASCII PEM text."
        ) from exc


def _check_pem_label(label: str) -> None:
    """
    Allow only recognized cryptographic key or certificate PEM block labels.
    """
    if label not in _ALLOWED_LABELS:
        raise ValidationError(f"Unsupported PEM block type: '{label}'.")


def _check_pem_base64(body: str, label: str) -> None:
    """
    Verify the PEM body decodes cleanly as non-empty base64.
    """
    if not body:
        raise ValidationError(f"PEM block '{label}' has an empty body.")
    try:
        decoded = base64.b64decode(body, validate=True)
    except (ValueError, binascii.Error) as exc:
        raise ValidationError(f"PEM block '{label}' contains invalid base64.") from exc
    if not decoded:
        raise ValidationError(f"PEM block '{label}' decoded to empty content.")


def _parse_pem_structure(label: str, block_bytes: bytes) -> None:
    """
    Parse recognized PEM blocks with ``cryptography`` to catch corrupt payloads.
    """
    if label in _ENCRYPTED_KEY_LABELS:
        return
    try:
        if label in _PRIVATE_KEY_LABELS:
            serialization.load_pem_private_key(block_bytes, password=None)
        elif label in _PUBLIC_KEY_LABELS:
            serialization.load_pem_public_key(block_bytes)
        elif label in _CERT_LABELS:
            x509.load_pem_x509_certificate(block_bytes)
    except (TypeError, ValueError) as exc:
        raise ValidationError(f"Invalid PEM {label} structure.") from exc


__all__ = [
    "MAX_CREDENTIAL_FILE_SIZE_BYTES",
    "validate_credential_pem_file",
]
