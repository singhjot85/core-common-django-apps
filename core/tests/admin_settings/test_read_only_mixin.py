"""
Test read-only admin pages and actions using the sample tenant database.
"""

import pytest
from django.contrib import admin
from django.contrib.admin.helpers import ACTION_CHECKBOX_NAME
from django.contrib.auth.models import Permission
from django.contrib.contenttypes.models import ContentType
from django.contrib.messages.storage.fallback import FallbackStorage
from django.core.exceptions import PermissionDenied
from django.http import HttpResponse
from django_tenants.utils import get_public_schema_name, schema_context

from core.apps.crm import get_customer_model, get_customer_phone_model
from core.apps.crm.factories import CustomerFactory, CustomerPhoneFactory
from core.apps.users import get_user_model
from core.apps.users.factories import UserFactory
from core.libraries.admin_settings import get_admin_settings_model
from core.libraries.admin_settings.factories import AdminSettingsFactory
from core.libraries.admin_settings.mixins import ReadOnlyMixin
from core.libraries.admin_settings.sites import private_admin_site
from core.libraries.admin_settings.utils import CoreAdminBase

AdminSettings = get_admin_settings_model()
Customer = get_customer_model()
CustomerPhone = get_customer_phone_model()
User = get_user_model()


class PhoneInline(admin.TabularInline):
    """
    Show a customer's phone on the object page.
    """

    model = CustomerPhone
    fields = ("phone",)
    extra = 1


@admin.action(permissions=["change"])
def mark_inactive(model_admin, request, queryset):
    """
    Update selected customers through a custom action requiring change permission.
    """
    queryset.update(is_active=False)
    return HttpResponse(status=204)


class CustomerAdmin(CoreAdminBase):
    """
    Exercise the mixin with editable list fields, an inline and a custom action.
    """

    fields = ("first_name", "last_name")
    list_display = ("first_name", "last_name")
    list_editable = ("last_name",)
    inlines = (PhoneInline,)
    actions = (mark_inactive,)
    save_as = True


class UserAdmin(ReadOnlyMixin, admin.ModelAdmin):
    """
    Exercise policy lookup for a model present in both schemas.
    """


@pytest.fixture
def model_admin():
    return CustomerAdmin(Customer, admin.AdminSite())


@pytest.fixture
def locked_policy():
    return AdminSettingsFactory(
        content_type=ContentType.objects.get_for_model(Customer), read_only=True
    )


@pytest.fixture
def admin_request(rf):
    staff = UserFactory(is_staff=True, is_superuser=True)

    def request(data=None, *, user=staff):
        if data is None:
            admin_http_request = rf.get("/admin/crm/customer/")
        else:
            admin_http_request = rf.post("/admin/crm/customer/", data=data)
        admin_http_request.user = user
        admin_http_request._dont_enforce_csrf_checks = True
        admin_http_request.session = {}
        admin_http_request._messages = FallbackStorage(admin_http_request)
        return admin_http_request

    return request


@pytest.mark.django_db
class TestReadOnlyMixin:
    def test_admin_settings_remain_editable_when_their_policy_is_locked(
        self, admin_request
    ):
        """
        Authorized operators can still edit a policy that targets the settings model.
        """
        policy = AdminSettingsFactory(
            content_type=ContentType.objects.get_for_model(AdminSettings),
            read_only=True,
        )
        model_admin = private_admin_site.get_model_admin(AdminSettings)

        assert model_admin.has_change_permission(admin_request(), policy)

    @pytest.mark.parametrize("has_settings", [False, True])
    def test_model_can_be_edited_without_an_enabled_policy(
        self, model_admin, admin_request, has_settings
    ):
        """
        Missing and disabled policies keep ordinary changelist editing enabled.
        """
        if has_settings:
            AdminSettingsFactory(
                content_type=ContentType.objects.get_for_model(Customer)
            )

        request = admin_request()
        response = model_admin.changelist_view(request)

        assert model_admin.has_change_permission(request)
        assert response.context_data["cl"].formset is not None

    @pytest.mark.usefixtures("locked_policy")
    def test_object_and_inline_forms_render_read_only(self, model_admin, admin_request):
        """
        The customer and existing inline details are visible without editable fields.
        """
        customer = CustomerFactory()
        CustomerPhoneFactory(customer=customer)

        response = model_admin.change_view(admin_request(), str(customer.pk))

        context = response.context_data
        assert context["has_view_permission"]
        assert not context["has_change_permission"]
        assert not context["has_delete_permission"]
        assert set(context["adminform"].readonly_fields) == {"first_name", "last_name"}
        inline = context["inline_admin_formsets"][0]
        assert not inline.has_add_permission
        assert not inline.has_change_permission
        assert not inline.has_delete_permission
        assert inline.formset.initial_form_count() == 1

    @pytest.mark.usefixtures("locked_policy")
    @pytest.mark.parametrize(
        ("view_name", "data"),
        [
            ("add_view", {"_save": "1"}),
            ("change_view", {"_save": "1"}),
            ("change_view", {"_saveasnew": "1"}),
            ("delete_view", {"post": "yes"}),
            ("changelist_view", {"_save": "1"}),
        ],
    )
    def test_ordinary_write_posts_are_denied(
        self, model_admin, admin_request, view_name, data
    ):
        """
        Direct submissions to each standard Django write path are denied.
        """
        customer = CustomerFactory()
        args = (
            (str(customer.pk),) if view_name in {"change_view", "delete_view"} else ()
        )

        with pytest.raises(PermissionDenied):
            getattr(model_admin, view_name)(admin_request(data), *args)

    @pytest.mark.usefixtures("locked_policy")
    def test_custom_action_can_write_but_builtin_delete_is_blocked(
        self, model_admin, admin_request
    ):
        """
        Authorized actions remain available and ordinary bulk deletion stays blocked.
        """
        customer = CustomerFactory()
        selection = {"index": "0", ACTION_CHECKBOX_NAME: str(customer.pk)}

        listing = model_admin.changelist_view(admin_request())
        assert listing.context_data["cl"].formset is None

        rejected = model_admin.changelist_view(
            admin_request({**selection, "action": "delete_selected"})
        )
        assert rejected.status_code == 302

        response = model_admin.changelist_view(
            admin_request({**selection, "action": "mark_inactive"})
        )
        customer.refresh_from_db()
        assert response.status_code == 204
        assert not customer.is_active

    @pytest.mark.usefixtures("locked_policy")
    def test_read_only_does_not_grant_permissions(self, model_admin, admin_request):
        """
        A viewer cannot run a change-gated action and a user without view is denied.
        """
        staff = UserFactory(is_staff=True)
        request = admin_request(user=staff)
        with pytest.raises(PermissionDenied):
            model_admin.changelist_view(request)

        content_type = ContentType.objects.get_for_model(Customer)
        staff.user_permissions.add(
            Permission.objects.get(content_type=content_type, codename="view_customer")
        )
        viewer = User.objects.get(pk=staff.pk)

        assert (
            model_admin.changelist_view(admin_request(user=viewer)).status_code == 200
        )
        assert "mark_inactive" not in model_admin.get_actions(
            admin_request(user=viewer)
        )

    def test_public_policy_does_not_apply_in_a_tenant(self, admin_request):
        """
        A model registered in both schemas uses only the active schema's settings.
        """
        user_admin = UserAdmin(User, admin.AdminSite())
        with schema_context(get_public_schema_name()):
            AdminSettingsFactory(
                content_type=ContentType.objects.get_for_model(User), read_only=True
            )
            assert user_admin.is_read_only(admin_request())

        assert not user_admin.is_read_only(admin_request())
