"""
Consolidated development mock seeders for ``sample_project``.
"""

from __future__ import annotations

from django.conf import settings

from core.apps.billing import (
    get_document_series_model,
    get_invoice_model,
    get_party_model,
    get_receipt_model,
    get_tax_rate_model,
)
from core.apps.billing.fixtures.seeder import BillingTemplateFixtureSeeder
from core.apps.crm import (
    get_customer_address_model,
    get_customer_email_model,
    get_customer_model,
    get_customer_phone_model,
)
from core.apps.security.fixtures.seeder import SecurityKeyFixtureSeeder
from core.apps.users import get_user_model
from core.libraries.seeder import BaseSeeder, FileBasedLoader, GetorCreateObject

User = get_user_model()
Customer = get_customer_model()
CustomerPhone = get_customer_phone_model()
CustomerEmail = get_customer_email_model()
CustomerAddress = get_customer_address_model()
BillingParty = get_party_model()
BillingTaxRate = get_tax_rate_model()
BillingDocumentSeries = get_document_series_model()
BillingInvoice = get_invoice_model()
BillingReceipt = get_receipt_model()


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


class DevPublicUserSeeder(DevUserSeeder):
    """
    Development mock seeder for Users app in the public schema.
    """

    tenant_type: str = getattr(settings, "TENANT_TYPE_PUBLIC", "public")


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

    depends_on = [SecurityKeyFixtureSeeder, DevUserSeeder]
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


class DevBillingPartySeeder(BaseSeeder):
    """
    Dev seeder for reusable billing issuer and recipient parties.
    """

    execution_order: int = 3
    loader = FileBasedLoader(
        dir_name="dev_billing_parties",
        load_method=FileBasedLoader.LOAD_COMPILED,
    )
    method = GetorCreateObject(
        model=BillingParty,
        lookup_fields=["name"],
        default_fields=["party_type", "legal_name", "email", "phone", "address"],
    )


class DevBillingTaxRateSeeder(BaseSeeder):
    """
    Dev seeder for effective-dated billing tax rates.
    """

    execution_order: int = 3
    loader = FileBasedLoader(
        dir_name="dev_billing_tax_rates",
        load_method=FileBasedLoader.LOAD_COMPILED,
    )
    method = GetorCreateObject(
        model=BillingTaxRate,
        lookup_fields=["name", "country", "valid_from"],
        default_fields=["tax_type", "rate", "is_active"],
    )


class DevBillingDocumentSeriesSeeder(BaseSeeder):
    """
    Dev seeder for invoice and receipt numbering series.
    """

    depends_on = [DevBillingPartySeeder]
    execution_order: int = 4
    loader = FileBasedLoader(
        dir_name="dev_billing_series",
        load_method=FileBasedLoader.LOAD_COMPILED,
    )
    method = GetorCreateObject(
        model=BillingDocumentSeries,
        lookup_fields=["doc_type", "prefix"],
        default_fields=["issuer", "suffix", "next_value"],
    )


class DevBillingInvoiceSeeder(BaseSeeder):
    """
    Dev seeder for a sample issued invoice mirroring the invoice mockup.
    """

    depends_on = [BillingTemplateFixtureSeeder, DevBillingDocumentSeriesSeeder]
    execution_order: int = 5
    loader = FileBasedLoader(
        dir_name="dev_billing_invoices",
        load_method=FileBasedLoader.LOAD_COMPILED,
    )
    method = GetorCreateObject(
        model=BillingInvoice,
        lookup_fields=["currency", "grand_total", "due_date"],
        default_fields=[
            "series",
            "template",
            "issuer",
            "recipient",
            "status",
            "issued_at",
            "payload",
        ],
    )


class DevBillingReceiptSeeder(BaseSeeder):
    """
    Dev seeder for a sample payment receipt.
    """

    depends_on = [BillingTemplateFixtureSeeder, DevBillingDocumentSeriesSeeder]
    execution_order: int = 5
    loader = FileBasedLoader(
        dir_name="dev_billing_receipts",
        load_method=FileBasedLoader.LOAD_COMPILED,
    )
    method = GetorCreateObject(
        model=BillingReceipt,
        lookup_fields=["payment_ref"],
        default_fields=[
            "series",
            "template",
            "issuer",
            "recipient",
            "currency",
            "amount_paid",
            "payment_method",
            "paid_at",
            "issued_at",
            "payload",
        ],
    )
