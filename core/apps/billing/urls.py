"""
URL configuration for tenant-scoped billing REST APIs.

Mounted under ``/api/billing/`` via ``core_tenant_url_mapping``.
"""

from django.urls import include, path

from core.apps.billing.api.views import (
    DocumentSeriesViewSet,
    InvoiceTemplateViewSet,
    InvoiceViewSet,
    PartyTaxIdViewSet,
    PartyViewSet,
    ReceiptViewSet,
    TaxRateViewSet,
)
from core.utils.routers import get_api_router_instance, get_nested_api_router_instance

base_billing_router = get_api_router_instance()
base_billing_router.register(r"parties", PartyViewSet, basename="billing-party")
base_billing_router.register(r"tax-rates", TaxRateViewSet, basename="billing-tax-rate")
base_billing_router.register(
    r"templates", InvoiceTemplateViewSet, basename="billing-template"
)
base_billing_router.register(
    r"series", DocumentSeriesViewSet, basename="billing-series"
)
base_billing_router.register(r"invoices", InvoiceViewSet, basename="billing-invoice")
base_billing_router.register(r"receipts", ReceiptViewSet, basename="billing-receipt")

party_router = get_nested_api_router_instance(
    base_billing_router, r"parties", lookup="party"
)
party_router.register(r"tax-ids", PartyTaxIdViewSet, basename="billing-party-tax-id")

urlpatterns = [
    path("", include([*base_billing_router.urls, *party_router.urls])),
]
