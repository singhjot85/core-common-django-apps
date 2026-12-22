"""
Shared base class for payment charge and refund services.
"""

import abc
from typing import Any

from django.utils.module_loading import import_string

from core.services.base import BaseService


class BasePaymentService(BaseService, abc.ABC):
    """
    Provide shared currency normalization and caller-selected backend
    instantiation for payment charge and refund services.
    """

    service_label = "CorePaymentService"

    @staticmethod
    def _resolve_currency(currency: str | None, default_currency: str) -> str:
        """
        Return normalized explicit currency or ``default_currency``.
        """
        return currency or default_currency.strip().upper()

    def _get_backend(self, backend_class: Any = None) -> Any:
        """
        Instantiate the caller-selected payment backend.

        Raises:
            ValueError: ``backend_class`` was not supplied.
        """
        if backend_class is None:
            raise ValueError("Payment backend_class must be provided.")
        if isinstance(backend_class, str):
            return import_string(backend_class)()
        if callable(backend_class):
            return backend_class()
        return backend_class
