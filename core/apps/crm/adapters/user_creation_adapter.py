"""
Adapter bridging ``core.apps.users`` authentication flows with tenant-scoped CRM ``Customer`` records.
"""

import logging
from typing import Any

from django.db import connection, transaction
from django_tenants.utils import get_public_schema_name

from core.apps.crm import get_customer_model
from core.apps.crm.adapters.serializers import UserCustomerAdapterSerializer
from core.apps.crm.constants import CustomerStatusChoices, CustomerTypeChoices

Customer = get_customer_model()
LOGGER = logging.getLogger(__name__)


class UserCustomerAdapter:
    """
    Create and fetch CRM ``Customer`` data for a ``User`` within tenant schemas.

    In the ``public`` schema (where ``crm`` is not installed), both ``create`` and
    ``get`` safely no-op and return ``{}``.
    """

    @staticmethod
    def _is_public_schema() -> bool:
        return connection.schema_name == get_public_schema_name()

    def create(
        self,
        user: Any,
        status: str = CustomerStatusChoices.ONBOARDING,
        **kwargs: Any,
    ) -> dict[str, Any]:
        """
        Retrieve or create a ``Customer`` profile and primary contacts for ``user``.

        No-ops and returns ``{}`` when running in the ``public`` schema.
        """
        if self._is_public_schema():
            LOGGER.debug(
                "Skipping Customer creation for user %s in public schema.", user.pk
            )
            return {}

        defaults = {
            "first_name": user.first_name,
            "last_name": user.last_name,
            "customer_type": CustomerTypeChoices.INDIVIDUAL.value,
            "status": status,
            "is_active": True,
        }

        with transaction.atomic():
            customer, created = Customer.objects.get_or_create(
                user=user, defaults=defaults
            )
            if not customer:
                return {}

            if email := getattr(user, "email", None):
                verified = kwargs.get("email_verified", False)
                customer.emails.get_or_create(
                    email=email,
                    defaults={"is_primary": True, "is_verified": verified},
                )

            if phone := getattr(user, "phone_number", None):
                verified = kwargs.get("phone_verified", False)
                customer.phones.get_or_create(
                    phone=phone,
                    defaults={"is_primary": True, "is_verified": verified},
                )

        LOGGER.info(
            "Customer: %s, created for user: %s (newly_created=%s)",
            customer,
            user,
            created,
        )
        return UserCustomerAdapterSerializer(customer).data

    def get(self, user: Any) -> dict[str, Any]:
        """
        Fetch serialized ``Customer`` summary data for ``user``, or ``{}`` if unavailable.
        """
        if self._is_public_schema():
            return {}

        customer = Customer.available_objects.filter(user=user).first()
        if not customer:
            return {}
        return UserCustomerAdapterSerializer(customer).data
