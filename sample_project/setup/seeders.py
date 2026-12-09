"""
Consolidated development mock seeders for ``sample_project``.
"""

from __future__ import annotations

from core.apps.crm import (
    get_customer_address_model,
    get_customer_email_model,
    get_customer_model,
    get_customer_phone_model,
)
from core.apps.invoices import (
    get_billing_organization_model,
    get_invoice_item_model,
    get_invoice_party_email_model,
    get_invoice_party_model,
    get_invoice_party_phone_model,
    get_organization_email_model,
    get_organization_phone_model,
)
from core.apps.users import get_user_model
from core.libraries.seeder import BaseSeeder, FileBasedLoader, GetorCreateObject
from core.libraries.swappable_settings.fixtures.seeders import ConfigurationSeeder

User = get_user_model()
Customer = get_customer_model()
CustomerPhone = get_customer_phone_model()
CustomerEmail = get_customer_email_model()
CustomerAddress = get_customer_address_model()
BillingOrg = get_billing_organization_model()
OrgEmail = get_organization_email_model()
OrgPhone = get_organization_phone_model()
InvoiceParty = get_invoice_party_model()
InvoicePartyEmail = get_invoice_party_email_model()
InvoicePartyPhone = get_invoice_party_phone_model()
InvoiceItem = get_invoice_item_model()


class DevUsersTemplateLabelSeeder(ConfigurationSeeder):
    """
    Development seeder for users template labels configuration.
    """

    is_fixture: bool = False


class UserCreationMethod(GetorCreateObject):
    """
    Custom method selecting ``get_or_create_user`` vs ``get_or_create_superuser``.
    """

    def perform_seed(self, prepared_fields, seeder):
        lookups, defaults, related_fields = self.split_fields(prepared_fields, seeder)
        is_superuser = defaults.pop("create_superuser", False)

        manager = self.model._default_manager
        create_fn = (
            manager.get_or_create_superuser
            if is_superuser
            else manager.get_or_create_user
        )
        kwargs = {**lookups, **defaults}
        instance, _ = create_fn(**kwargs)
        self._link_related_instances(instance, related_fields)
        return instance


class DevUserSeeder(BaseSeeder):
    """
    Development mock seeder for Users app.
    """

    execution_order: int = 1
    loader = FileBasedLoader(
        dir_name="dev_users",
        load_method=FileBasedLoader.LOAD_COMPILED,
    )
    method = UserCreationMethod(
        model=User,
        lookup_fields=["username"],
        default_fields=[
            "password",
            "email",
            "first_name",
            "last_name",
            "phone_number",
            "create_superuser",
        ],
    )


class DevCustomerPhoneSeeder(BaseSeeder):
    """
    Dev child seeder for customer phone numbers.
    """

    is_root: bool = False
    method = GetorCreateObject(
        model=CustomerPhone,
        lookup_fields=["customer", "phone"],
        default_fields=["phone_type", "is_primary"],
    )


class DevCustomerEmailSeeder(BaseSeeder):
    """
    Dev child seeder for customer email addresses.
    """

    is_root: bool = False
    method = GetorCreateObject(
        model=CustomerEmail,
        lookup_fields=["customer", "email"],
        default_fields=["email_type", "is_primary"],
    )


class DevCustomerAddressSeeder(BaseSeeder):
    """
    Dev child seeder for customer addresses.
    """

    is_root: bool = False
    method = GetorCreateObject(
        model=CustomerAddress,
        lookup_fields=["customer", "address_line_1", "city"],
        default_fields=[
            "state",
            "postal_code",
            "country",
            "address_type",
            "is_primary",
        ],
    )


class DevCustomerSeeder(BaseSeeder):
    """
    Dev root seeder for customers, coordinating nested attributes via ``related_seeder_map``.
    """

    depends_on = [DevUserSeeder]
    execution_order: int = 2
    loader = FileBasedLoader(
        dir_name="dev_customer",
        load_method=FileBasedLoader.LOAD_INDIVIDUAL,
    )
    method = GetorCreateObject(
        model=Customer,
        related_seeder_map={
            "phones": DevCustomerPhoneSeeder,
            "emails": DevCustomerEmailSeeder,
            "addresses": DevCustomerAddressSeeder,
        },
        lookup_fields=["first_name", "last_name"],
        default_fields=[
            "business_name",
            "customer_type",
            "status",
            "user",
            "phones",
            "emails",
            "addresses",
        ],
    )


class DevBillingOrganizationSeeder(BaseSeeder):
    """
    Dev seeder for mock billing organizations.
    """

    loader = FileBasedLoader(
        dir_name="dev_billing_organization",
        load_method=FileBasedLoader.LOAD_COMPILED,
    )
    method = GetorCreateObject(
        model=BillingOrg,
        lookup_fields=["organization_name"],
        default_fields=["billing_suffix", "billing_start_sequence"],
    )


class DevOrganizationEmailSeeder(BaseSeeder):
    """
    Dev seeder for mock organization emails.
    """

    depends_on = [DevBillingOrganizationSeeder]
    loader = FileBasedLoader(
        dir_name="dev_organization_email",
        load_method=FileBasedLoader.LOAD_COMPILED,
    )
    method = GetorCreateObject(
        model=OrgEmail,
        lookup_fields=["organization", "email"],
        default_fields=["type", "is_primary"],
    )


class DevOrganizationPhoneSeeder(BaseSeeder):
    """
    Dev seeder for mock organization phones.
    """

    depends_on = [DevBillingOrganizationSeeder]
    loader = FileBasedLoader(
        dir_name="dev_organization_phone",
        load_method=FileBasedLoader.LOAD_COMPILED,
    )
    method = GetorCreateObject(
        model=OrgPhone,
        lookup_fields=["organization", "phone"],
        default_fields=["type", "is_primary"],
    )


class DevInvoicePartySeeder(BaseSeeder):
    """
    Dev seeder for mock invoice parties.
    """

    depends_on = [DevCustomerSeeder]
    execution_order: int = 3
    loader = FileBasedLoader(
        dir_name="dev_invoice_party",
        load_method=FileBasedLoader.LOAD_COMPILED,
    )
    method = GetorCreateObject(
        model=InvoiceParty,
        lookup_fields=["first_name", "last_name"],
        default_fields=["party_type", "customer"],
    )


class DevInvoicePartyEmailSeeder(BaseSeeder):
    """
    Dev seeder for mock invoice party emails.
    """

    depends_on = [DevInvoicePartySeeder]
    loader = FileBasedLoader(
        dir_name="dev_invoice_party_email",
        load_method=FileBasedLoader.LOAD_COMPILED,
    )
    method = GetorCreateObject(
        model=InvoicePartyEmail,
        lookup_fields=["invoice_party", "email"],
        default_fields=["email_type"],
    )


class DevInvoicePartyPhoneSeeder(BaseSeeder):
    """
    Dev seeder for mock invoice party phones.
    """

    depends_on = [DevInvoicePartySeeder]
    loader = FileBasedLoader(
        dir_name="dev_invoice_party_phone",
        load_method=FileBasedLoader.LOAD_COMPILED,
    )
    method = GetorCreateObject(
        model=InvoicePartyPhone,
        lookup_fields=["invoice_party", "phone"],
        default_fields=["phone_type"],
    )


class DevInvoiceItemSeeder(BaseSeeder):
    """
    Dev seeder for mock invoice catalog items.
    """

    loader = FileBasedLoader(
        dir_name="dev_invoice_item",
        load_method=FileBasedLoader.LOAD_COMPILED,
    )
    method = GetorCreateObject(
        model=InvoiceItem,
        lookup_fields=["name"],
        default_fields=["description", "price", "HSN_code", "is_active"],
    )
