from core.apps.crm import get_customer_model
from core.apps.invoices import get_billing_organization_model, get_invoice_model
from core.apps.tenants import get_domain_model, get_tenant_model
from core.libraries.admin_settings import get_admin_settings_model
from core.libraries.admin_settings.sites import private_admin_site, public_admin_site
from core.libraries.swappable_settings import (
    get_configuration_model,
    get_configuration_schema_model,
)
from core.libraries.swappable_settings.admin import CoreConstanceAdmin


class TestAdminSitesRegistration:
    def test_admin_settings_registered_on_both_sites(self):
        """
        Expose admin policy management in public and tenant schemas.
        """
        model = get_admin_settings_model()

        assert public_admin_site.is_registered(model)
        assert private_admin_site.is_registered(model)

    def test_public_admin_site_registered_models(self):
        """Verify public schema models are registered under public_admin_site."""
        Tenants = get_tenant_model()
        Domain = get_domain_model()
        Configuration = get_configuration_model()
        ConfigurationSchema = get_configuration_schema_model()

        assert Tenants in public_admin_site._registry
        assert Domain in public_admin_site._registry

        # Tenant-private models should NOT be in public_admin_site
        Customer = get_customer_model()
        Invoice = get_invoice_model()
        assert Customer not in public_admin_site._registry
        assert Invoice not in public_admin_site._registry
        assert Configuration not in public_admin_site._registry
        assert ConfigurationSchema not in public_admin_site._registry

    def test_private_admin_site_registered_models(self):
        """Verify tenant schema models are registered under private_admin_site."""
        Customer = get_customer_model()
        Invoice = get_invoice_model()
        BillingOrganization = get_billing_organization_model()
        Configuration = get_configuration_model()
        ConfigurationSchema = get_configuration_schema_model()

        assert Customer in private_admin_site._registry
        assert Invoice in private_admin_site._registry
        assert BillingOrganization in private_admin_site._registry
        assert Configuration in private_admin_site._registry
        assert ConfigurationSchema in private_admin_site._registry

        # Public-only tenant management models should NOT be in private_admin_site
        Tenants = get_tenant_model()
        Domain = get_domain_model()
        assert Tenants not in private_admin_site._registry
        assert Domain not in private_admin_site._registry

    def test_admin_site_headers_and_titles(self):
        """Verify titles and headers configured for both admin sites."""
        assert public_admin_site.site_header == "Public Administration"
        assert public_admin_site.site_title == "Public Admin"
        assert public_admin_site.index_title == "Public Portal"

        assert private_admin_site.site_header == "Tenant Administration"
        assert private_admin_site.site_title == "Tenant Admin"
        assert private_admin_site.index_title == "Tenant Portal"

    def test_constance_fieldset_meta_parsing(self):
        """Verify Constance fieldset metadata parsing for _SETTINGS and raw keys."""
        assert CoreConstanceAdmin.parse_fieldset_meta("CORE_USERS_SETTINGS") == {
            "source": "AppSettings",
            "app_label": "Core Users",
            "raw_key": "CORE_USERS_SETTINGS",
        }
        assert CoreConstanceAdmin.parse_fieldset_meta("CUSTOM_GROUP") == {
            "source": "RawConstances",
            "app_label": "None",
            "raw_key": "CUSTOM_GROUP",
        }
