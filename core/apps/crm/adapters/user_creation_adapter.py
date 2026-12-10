"""
Adapter bridging ``core.apps.users`` authentication flows with tenant-scoped CRM ``Customer`` records.
"""

import logging
from typing import Any

from django.db import connection
from django_tenants.utils import get_public_schema_name

from core.apps.crm import get_customer_model
from core.apps.crm.adapters.base import BaseUserCustomerAdapter

Customer = get_customer_model()
LOGGER = logging.getLogger(__name__)


class UserCustomerAdapter(BaseUserCustomerAdapter):
    """
    Create and fetch CRM ``Customer`` data for a ``User`` within tenant schemas.

    In the ``public`` schema (where ``crm`` is not installed), both ``create`` and
    ``get`` safely no-op and return ``{}``.
    """

    @staticmethod
    def _is_public_schema() -> bool:
        return connection.schema_name == get_public_schema_name()

    @staticmethod
    def _serialize_customer(customer: Any) -> dict[str, Any]:
        return {
            "id": str(customer.pk),
            "full_name": customer.full_name,
            "customer_type": customer.customer_type,
            "status": customer.status,
        }

    def create(self, user: Any, **kwargs: Any) -> dict[str, Any]:
        if self._is_public_schema():
            LOGGER.debug(
                "Skipping Customer creation for user %s in public schema.", user.pk
            )
            return {}

        customer, created = Customer.objects.get_or_create_for_user(user=user, **kwargs)
        if not customer:
            return {}
        LOGGER.info(
            "Customer: %s, created for user: %s (newly_created=%s)",
            customer,
            user,
            created,
        )
        return self._serialize_customer(customer)

    def get(self, user: Any) -> dict[str, Any]:
        if self._is_public_schema():
            return {}

        customer = Customer.available_objects.filter(user=user).first()
        if not customer:
            return {}
        return self._serialize_customer(customer)
