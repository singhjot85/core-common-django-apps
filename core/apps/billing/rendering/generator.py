"""
Validate a billing payload and render a pinned template to PDF bytes.

Uses the template model's cached, tenant-bound Jinja2 sandbox for HTML
rendering (with CSS embedded in ``base_template``) and WeasyPrint with a
restricted URL fetcher and hard timeout.
"""

import signal
from collections.abc import Generator, Mapping
from contextlib import contextmanager
from typing import TYPE_CHECKING

import pydantic
from django.db import connection
from jinja2 import TemplateError
from weasyprint import HTML

from core.apps.billing import app_settings
from core.apps.billing.schemas import PAYLOAD_SCHEMA_REGISTRY
from core.utils.jinja2.environment import environment_for_model

from .context import build_context
from .exceptions import InvalidPayloadError, RenderEngineError, TemplateRenderError
from .url_fetcher import billing_url_fetcher

if TYPE_CHECKING:
    from core.apps.billing.models_abstract import AbstractBillingInvoiceTemplate
    from core.apps.billing.schemas import InvoicePayload, ReceiptPayload


def generate_pdf(
    doc_type: str,
    payload: Mapping[str, object],
    template: "AbstractBillingInvoiceTemplate",
    *,
    timeout_seconds: int | None = None,
) -> bytes:
    """
    Validate ``payload``, render ``template``, and return PDF bytes.

    Raises:
        InvalidPayloadError: If ``doc_type`` or ``payload`` fails schema validation.
        TemplateRenderError: If Jinja rendering or URL policy fails.
        RenderEngineError: If WeasyPrint times out or crashes.
    """
    validated = _validate_payload(doc_type, payload)
    context = build_context(validated, validated.locale, doc_type=doc_type)

    env = environment_for_model(type(template))
    parent_name = f"{connection.schema_name}::{template.interface_type}::template.html"
    try:
        code = env.compile(template.template, name=parent_name)
        compiled = env.template_class.from_code(env, code, env.globals)
        html_output = compiled.render(context)
    except TemplateError as exc:
        raise TemplateRenderError(str(exc)) from exc

    effective_timeout = (
        app_settings.RENDER_TIMEOUT_SECONDS
        if timeout_seconds is None
        else timeout_seconds
    )
    return _html_to_pdf(html_output, effective_timeout)


def _validate_payload(
    doc_type: str,
    payload: Mapping[str, object],
) -> "InvoicePayload | ReceiptPayload":
    """
    Validate a raw payload dict against the registered schema for ``doc_type``.
    """
    schema_cls = PAYLOAD_SCHEMA_REGISTRY.get(doc_type)
    if schema_cls is None:
        raise InvalidPayloadError(f"Unsupported billing document type: {doc_type}")
    try:
        return schema_cls.model_validate(payload)
    except pydantic.ValidationError as exc:
        raise InvalidPayloadError(str(exc)) from exc


def _html_to_pdf(html_output: str, timeout_seconds: int) -> bytes:
    """
    Convert rendered HTML (with embedded CSS) to PDF bytes under a hard time limit.
    """
    try:
        with _render_timeout(timeout_seconds):
            document = HTML(string=html_output, url_fetcher=billing_url_fetcher)
            pdf_bytes = document.write_pdf()
    except TemplateRenderError:
        raise
    except TimeoutError as exc:
        raise RenderEngineError(
            f"PDF render exceeded {timeout_seconds}s time limit."
        ) from exc
    except Exception as exc:
        raise RenderEngineError(f"PDF engine failed: {exc}") from exc

    if pdf_bytes is None:
        raise RenderEngineError("WeasyPrint returned no PDF bytes.")
    return pdf_bytes


@contextmanager
def _render_timeout(seconds: int) -> Generator[None, None, None]:
    """
    Interrupt long-running renders using SIGALRM when available on the main thread.
    """
    if seconds <= 0:
        yield
        return

    def _handle_timeout(signum: int, frame: object) -> None:
        raise TimeoutError("Render timeout")

    previous_handler = signal.getsignal(signal.SIGALRM)
    try:
        signal.signal(signal.SIGALRM, _handle_timeout)
        signal.alarm(seconds)
    except ValueError:
        # SIGALRM can only be registered on the main thread.
        yield
        return

    try:
        yield
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, previous_handler)
