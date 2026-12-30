"""
Exceptions raised during billing payload validation and PDF rendering.
"""


class BillingRenderError(Exception):
    """
    Base exception for all billing PDF rendering failures.
    """


class InvalidPayloadError(BillingRenderError):
    """
    Permanent failure: the document payload does not satisfy the schema.
    """


class TemplateRenderError(BillingRenderError):
    """
    Permanent failure: Jinja template compilation, context, or sandbox error.
    """


class RenderEngineError(BillingRenderError):
    """
    Potentially transient failure: PDF engine crash or render timeout.
    """


PERMANENT_RENDER_ERRORS: tuple[type[Exception], ...] = (
    InvalidPayloadError,
    TemplateRenderError,
)
TRANSIENT_RENDER_ERRORS: tuple[type[Exception], ...] = (
    RenderEngineError,
    OSError,
)
