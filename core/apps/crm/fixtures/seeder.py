"""
Fixture seeders for CRM application.
"""

from __future__ import annotations

from django.conf import settings

from core.apps.crm import get_customer_preference_type_model
from core.libraries.seeder import BaseSeeder, FileBasedLoader, GetorCreateObject

PreferenceType = get_customer_preference_type_model()


class CustomerPreferenceTypeSeeder(BaseSeeder):
    """Production seeder for customer preference type definitions."""

    is_fixture: bool = True
    tenant_type: str = getattr(settings, "TENANT_TYPE_ORGANIZATION", "organization")

    loader = FileBasedLoader(
        dir_name="customer_preference_type",
        load_method=FileBasedLoader.LOAD_INDIVIDUAL,
        is_fixture=True,
    )
    method = GetorCreateObject(
        model=PreferenceType,
        lookup_fields=["code"],
        default_fields=["label", "data_type", "default_value", "values"],
    )
