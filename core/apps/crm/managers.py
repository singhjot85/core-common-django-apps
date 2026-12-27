"""
Custom managers for CRM domain entities.

Provides:
- CustomerManager: Domain manager for customer records.
- CustomerAttributeManager: Attribute manager for single-primary constraints (phones, emails, addresses).
"""

import typing
import uuid

from django.db import models, transaction

from core.apps.security.database.mixin import EncryptedModelManager


class CustomerManager(EncryptedModelManager):
    """
    Manager for Customer models with encrypted-field bulk-write guards.
    """


class CustomerAttributeManager(
    models.Manager.from_queryset(queryset_class=models.QuerySet)
):
    """
    Manager for customer-related attributes such as Phone, Email, and Address.

    Enforces single-primary record semantics per customer across attribute types.
    """

    def get_primary(
        self, customer: typing.Union["models.Model", uuid.UUID, str]
    ) -> typing.Optional[models.Model]:
        """
        Return the single primary record for the specified customer.

        Args:
            customer (models.Model | uuid.UUID | str): Customer instance or customer primary key.

        Returns:
            models.Model | None: The active primary attribute record, or None if no primary is set.
        """
        return self.filter(customer=customer, is_primary=True, is_removed=False).first()

    def set_primary(
        self,
        attribute: typing.Union[models.Model, uuid.UUID, str],
        customer: typing.Optional[typing.Union["models.Model", uuid.UUID, str]] = None,
    ) -> models.Model:
        """
        Set the specified record as primary and unset primary on all siblings.

        Executes an atomic database transaction that resets ``is_primary=False`` on
        all other active attribute records belonging to the customer, and then updates
        the target record to ``is_primary=True``.

        Side effects:
            - Updates sibling attribute rows in the database to ``is_primary=False``.
            - Updates the target row to ``is_primary=True``.

        Args:
            attribute (models.Model | uuid.UUID | str): Attribute instance or primary key.
            customer (models.Model | uuid.UUID | str, optional): Customer instance or ID.
                Inferred from ``attribute.customer`` if omitted.

        Returns:
            models.Model: The updated attribute instance with ``is_primary=True``.
        """
        instance = (
            attribute if isinstance(attribute, models.Model) else self.get(pk=attribute)
        )
        resolved_customer = customer or instance.customer

        with transaction.atomic():
            self.filter(customer=resolved_customer).exclude(pk=instance.pk).filter(
                is_primary=True
            ).update(is_primary=False)
            if not instance.is_primary:
                instance.is_primary = True
                instance.save(update_fields=["is_primary"])

        return instance
