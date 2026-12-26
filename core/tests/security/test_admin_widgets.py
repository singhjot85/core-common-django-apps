"""Tests for admin JSONWidget, EncryptedJSONWidget, and decrypt permission gating."""

import json

import pytest
from django.contrib.auth.models import Permission
from django.contrib.messages.storage.fallback import FallbackStorage
from django.db import models
from django.test import RequestFactory

from core.apps.integrations import get_credentials_manager_model
from core.apps.integrations.admin import CredentialsManagerAdmin
from core.apps.integrations.factories import CredentialsManagerFactory
from core.apps.security import get_security_key_model
from core.apps.security.admin import SecurityKeyAdmin
from core.apps.security.admin_mixins import DECRYPT_PERMISSION
from core.apps.security.constants import KeyProviderType, KeyStatus
from core.apps.security.services.encryption import EncryptionService
from core.apps.security.services.key_manager import KeyManager
from core.apps.security.widgets import EncryptedJSONWidget
from core.apps.users.factories import UserFactory
from core.libraries.admin_settings.sites import private_admin_site
from core.libraries.admin_settings.utils import CoreAdminBase
from core.libraries.admin_settings.widgets import JSONWidget

CredentialsManager = get_credentials_manager_model()


class TestJSONAndEncryptedWidgets:
    """Verify JSONWidget, CoreAdminBase default, and EncryptedJSONWidget rendering."""

    def test_core_admin_base_defaults_json_field_to_json_widget(self) -> None:
        """CoreAdminBase maps models.JSONField to JSONWidget by default."""
        override = CoreAdminBase.formfield_overrides[models.JSONField]
        assert override["widget"] is JSONWidget

    def test_json_widget_renders_format_and_wrap_controls(self) -> None:
        """JSONWidget formats dicts cleanly and renders Format and Wrap buttons."""
        widget = JSONWidget()
        html = widget.render("details", {"key": "value"})

        assert "json-widget__textarea" in html
        assert 'data-json-action="format"' in html
        assert 'data-json-action="wrap"' in html
        assert "&quot;key&quot;: &quot;value&quot;" in html

    def test_json_widget_preserves_raw_string_value(self) -> None:
        """Raw strings round-trip untouched so invalid input stays visible."""
        widget = JSONWidget()
        assert widget.format_value("{broken") == "{broken"
        assert widget.format_value(None) == ""

    def test_encrypted_widget_hides_decrypt_button_without_permission(self) -> None:
        """Decrypt button is omitted when can_decrypt=False."""
        widget = EncryptedJSONWidget(
            can_decrypt=False,
            toggle_url="/admin/integrations/credentialsmanager/1/field-encryption/",
            field_name="details",
            is_encrypted=True,
        )
        html = widget.render("details", {"api_key": "enc:v1:..."})

        assert 'data-json-action="format"' in html
        assert 'data-json-action="wrap"' in html
        assert 'data-json-action="toggle-encryption"' not in html
        assert "readonly" in html

    def test_encrypted_widget_shows_decrypt_button_with_permission(self) -> None:
        """Decrypt button renders when can_decrypt=True and toggle_url is provided."""
        widget = EncryptedJSONWidget(
            can_decrypt=True,
            toggle_url="/admin/integrations/credentialsmanager/1/field-encryption/",
            field_name="details",
            is_encrypted=True,
        )
        html = widget.render("details", {"api_key": "enc:v1:..."})

        assert 'data-json-action="toggle-encryption"' in html
        assert "Decrypt" in html
        assert "admin_settings/js/json_widget.js" in JSONWidget().media._js
        assert "security/js/encrypted_json_widget.js" not in JSONWidget().media._js
        assert "admin_settings/js/json_widget.js" in widget.media._js
        assert "security/js/encrypted_json_widget.js" in widget.media._js


@pytest.mark.django_db
class TestEncryptedFieldAdminPermissions:
    """Verify server-side permission enforcement on the admin decrypt/encrypt endpoint."""

    def _build_post(self, user, payload: dict):
        factory = RequestFactory()
        request = factory.post(
            "/field-encryption/",
            data=json.dumps(payload),
            content_type="application/json",
        )
        request.user = user
        return request

    def test_toggle_denies_user_without_decrypt_permission(self) -> None:
        """Staff users without security.decrypt_encrypted_fields receive 403."""
        creds = CredentialsManagerFactory(
            details={"api_key": "secret-val"}  # pragma: allowlist secret
        )
        user = UserFactory(is_staff=True)
        model_admin = CredentialsManagerAdmin(CredentialsManager, private_admin_site)
        request = self._build_post(user, {"action": "decrypt", "field": "details"})

        response = model_admin.toggle_field_encryption(request, str(creds.pk))

        assert response.status_code == 403
        assert "Permission denied" in json.loads(response.content)["error"]

    def test_toggle_decrypt_and_encrypt_for_authorized_user(self) -> None:
        """Users with security.decrypt_encrypted_fields can decrypt and re-encrypt."""
        creds = CredentialsManagerFactory(
            details={"api_key": "admin-secret"}  # pragma: allowlist secret
        )
        user = UserFactory(is_staff=True)
        app_label, codename = DECRYPT_PERMISSION.split(".")
        perm = Permission.objects.get(
            content_type__app_label=app_label,
            codename=codename,
        )
        user.user_permissions.add(perm)
        model_admin = CredentialsManagerAdmin(CredentialsManager, private_admin_site)

        decrypt_req = self._build_post(user, {"action": "decrypt", "field": "details"})
        decrypt_resp = model_admin.toggle_field_encryption(decrypt_req, str(creds.pk))
        assert decrypt_resp.status_code == 200
        decrypt_data = json.loads(decrypt_resp.content)
        assert decrypt_data == {
            "mode": "decrypted",
            "value": {"api_key": "admin-secret"},  # pragma: allowlist secret
        }

        encrypt_req = self._build_post(
            user,
            {
                "action": "encrypt",
                "field": "details",
                "value": {"api_key": "updated-secret"},  # pragma: allowlist secret
            },
        )
        encrypt_resp = model_admin.toggle_field_encryption(encrypt_req, str(creds.pk))
        assert encrypt_resp.status_code == 200
        encrypt_data = json.loads(encrypt_resp.content)
        assert encrypt_data["mode"] == "encrypted"
        assert EncryptionService.is_encrypted(encrypt_data["value"]["api_key"]) is True

    def test_toggle_rejects_invalid_action_and_field(self) -> None:
        """Malformed actions or non-encrypted fields return 400."""
        creds = CredentialsManagerFactory(details={"api_key": "x"})
        user = UserFactory(is_staff=True, is_superuser=True)
        model_admin = CredentialsManagerAdmin(CredentialsManager, private_admin_site)

        bad_field = self._build_post(user, {"action": "decrypt", "field": "name"})
        assert (
            model_admin.toggle_field_encryption(bad_field, str(creds.pk)).status_code
            == 400
        )

        bad_action = self._build_post(user, {"action": "wipe", "field": "details"})
        assert (
            model_admin.toggle_field_encryption(bad_action, str(creds.pk)).status_code
            == 400
        )

    def test_security_key_admin_writeable_only_for_superuser(self) -> None:
        """Superusers can add/change/delete SecurityKey metadata; staff cannot."""
        security_key_model = get_security_key_model()
        model_admin = SecurityKeyAdmin(security_key_model, private_admin_site)
        factory = RequestFactory()

        superuser_req = factory.get("/")
        superuser_req.user = UserFactory(is_staff=True, is_superuser=True)
        assert model_admin.has_add_permission(superuser_req) is True
        assert model_admin.has_change_permission(superuser_req) is True
        assert model_admin.has_delete_permission(superuser_req) is True
        assert "status" not in model_admin.get_readonly_fields(superuser_req)
        assert "encrypted_key" in model_admin.exclude

        staff_req = factory.get("/")
        staff_req.user = UserFactory(is_staff=True, is_superuser=False)
        assert model_admin.has_add_permission(staff_req) is False
        assert model_admin.has_change_permission(staff_req) is False
        assert model_admin.has_delete_permission(staff_req) is False
        assert "status" in model_admin.get_readonly_fields(staff_req)

    def test_security_key_admin_save_model_wraps_dek_when_empty(self) -> None:
        """Creating a SecurityKey via admin generates and wraps a valid DEK."""
        security_key_model = get_security_key_model()
        model_admin = SecurityKeyAdmin(security_key_model, private_admin_site)
        request = RequestFactory().post("/")
        request.user = UserFactory(is_staff=True, is_superuser=True)

        key = security_key_model(
            provider=KeyProviderType.ENV,
            provider_key_id="test-v1",
            version=1,
            status=KeyStatus.ACTIVE,
            is_primary=True,
        )
        model_admin.save_model(request, key, form=None, change=False)

        assert key.encrypted_key.startswith("env:v1:test-v1:")
        raw_dek = KeyManager().get_raw_dek(key, for_encrypt=True)
        assert len(raw_dek) == 32

    def test_security_key_admin_retire_and_revoke_actions(self, run_on_commit) -> None:
        """Superuser retire and revoke admin actions rotate and revoke DEKs safely."""
        security_key_model = get_security_key_model()
        model_admin = SecurityKeyAdmin(security_key_model, private_admin_site)
        request = RequestFactory().post("/")
        request.user = UserFactory(is_staff=True, is_superuser=True)
        request.session = {}
        request._messages = FallbackStorage(request)

        key_v1 = KeyManager().provision_primary_key()
        with run_on_commit():
            model_admin.retire_selected_keys(
                request, security_key_model.objects.filter(pk=key_v1.pk)
            )

        key_v1.refresh_from_db()
        assert key_v1.status == KeyStatus.RETIRED
        assert key_v1.is_primary is False

        with run_on_commit():
            model_admin.revoke_selected_keys(
                request, security_key_model.objects.filter(pk=key_v1.pk)
            )

        key_v1.refresh_from_db()
        assert key_v1.status == KeyStatus.REVOKED
