"""
Payment gateway backend implementations and adapters.
"""

from .base import BasePaymentBackend
from .console import ConsolePaymentBackend

__all__ = [
    "BasePaymentBackend",
    "ConsolePaymentBackend",
]
