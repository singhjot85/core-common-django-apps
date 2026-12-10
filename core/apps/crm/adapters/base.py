"""
Base adapter interfaces for CRM integrations with external apps.
"""

from typing import Any


class BaseUserCustomerAdapter:
    """
    Template adapter for creating and retrieving CRM customer profiles for users.
    """

    def create(self, user: Any, **kwargs: Any) -> dict[str, Any]:
        """Create or retrieve a customer profile for ``user`` and return serialized data."""
        raise NotImplementedError

    def get(self, user: Any) -> dict[str, Any]:
        """Return serialized customer data for ``user``, or ``{}`` when unavailable."""
        raise NotImplementedError
