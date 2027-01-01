"""
Tests for permissions, ``RuleEngineRulesAdmin``, ``RuleEngineRulesAdminForm``, and registries.
"""

from __future__ import annotations

from typing import Any

import pytest
from django.contrib.admin.sites import AdminSite
from django.contrib.auth.models import AnonymousUser
from django.core.exceptions import ValidationError
from django.test import RequestFactory

from core.apps.users.factories import UserFactory
from core.libraries.rules_engine.admin import RuleEngineRulesAdmin
from core.libraries.rules_engine.core.registries.functions import FunctionSpec
from core.libraries.rules_engine.core.registries.registry import ComponentMetadata
from core.libraries.rules_engine.exceptions import (
    RulePermissionError,
    RuleRegistryError,
)
from core.libraries.rules_engine.factories import RuleEngineRulesFactory
from core.libraries.rules_engine.forms import RuleEngineRulesAdminForm
from core.libraries.rules_engine.model_access import get_rule_model
from core.libraries.rules_engine.models_abstract import RuleStatus
from core.libraries.rules_engine.permissions import (
    ADD_CODENAME,
    CHANGE_CODENAME,
    DEBUG_CODENAME,
    DELETE_CODENAME,
    EVALUATE_CODENAME,
    PUBLISH_CODENAME,
    RETIRE_CODENAME,
    VIEW_CODENAME,
    authorize_add,
    authorize_change,
    authorize_debug,
    authorize_delete,
    authorize_evaluate,
    authorize_publish,
    authorize_retire,
    authorize_view,
)
from core.libraries.rules_engine.registrations import (
    RegistryBundle,
    bootstrap_default_registries,
)
from core.libraries.rules_engine.runtime import build_revision_token
from core.utils.admin.base import CoreAdminBase

RuleModel = get_rule_model()


@pytest.mark.django_db
class TestPermissions:
    """
    Verify server-side authorize_* checks across anonymous, inactive, unprivileged, and allowed users.
    """

    @pytest.mark.parametrize(
        ("guard", "codename"),
        [
            (authorize_view, VIEW_CODENAME),
            (authorize_add, ADD_CODENAME),
            (authorize_change, CHANGE_CODENAME),
            (authorize_delete, DELETE_CODENAME),
            (authorize_evaluate, EVALUATE_CODENAME),
            (authorize_debug, DEBUG_CODENAME),
            (authorize_publish, PUBLISH_CODENAME),
            (authorize_retire, RETIRE_CODENAME),
        ],
    )
    def test_authorize_guards_enforce_active_user_permission(
        self,
        guard: Any,
        codename: str,
        grant_perms: Any,
    ) -> None:
        """
        Each guard rejects anonymous, inactive, and unprivileged users and permits granted users.
        """
        with pytest.raises(RulePermissionError):
            guard(AnonymousUser())

        plain_user = UserFactory(is_active=True)
        with pytest.raises(RulePermissionError):
            guard(plain_user)

        inactive_user = grant_perms(UserFactory(is_active=False), codename)
        with pytest.raises(RulePermissionError):
            guard(inactive_user)

        allowed_user = grant_perms(UserFactory(is_active=True), codename)
        guard(allowed_user)


@pytest.mark.django_db
class TestAdminAndForms:
    """
    Verify CoreAdminBase subclassing, read-only published fields, and form validation bounds.
    """

    def test_admin_subclasses_core_admin_base_and_locks_non_draft_fields(self) -> None:
        """
        RuleEngineRulesAdmin inherits CoreAdminBase and locks immutable fields on published rows.
        """
        assert issubclass(RuleEngineRulesAdmin, CoreAdminBase)
        admin_obj = RuleEngineRulesAdmin(RuleModel, AdminSite())
        request = RequestFactory().get("/admin/")
        request.user = UserFactory(is_staff=True, is_superuser=True)

        draft = RuleEngineRulesFactory(status=RuleStatus.DRAFT)
        published = RuleEngineRulesFactory(status=RuleStatus.PUBLISHED)

        draft_ro = admin_obj.get_readonly_fields(request, draft)
        pub_ro = admin_obj.get_readonly_fields(request, published)

        assert "rule" not in draft_ro
        assert "context" not in draft_ro
        assert "rule" in pub_ro
        assert "context" in pub_ro
        assert "input_schema" in pub_ro
        assert "output_schema" in pub_ro
        assert "status" in pub_ro

    def test_admin_form_rejects_stale_token_and_oversized_snapshot(
        self,
        settings: Any,
    ) -> None:
        """
        Form rejects stale revision tokens and snapshots exceeding MAX_SNAPSHOT_BYTES.
        """
        draft = RuleEngineRulesFactory(name="form-rule", version="1.0.0")
        data = {
            "name": draft.name,
            "version": draft.version,
            "description": "Updated",
            "status": RuleStatus.DRAFT,
            "input_schema": draft.input_schema,
            "output_schema": draft.output_schema,
            "rule": draft.rule,
            "context": draft.context,
            "revision_token": "0" * 32,
        }
        stale_form = RuleEngineRulesAdminForm(data=data, instance=draft)
        assert not stale_form.is_valid()

        draft.refresh_from_db()
        data["revision_token"] = build_revision_token(draft)
        settings.RULES_ENGINE_SETTINGS = {"MAX_SNAPSHOT_BYTES": 64}
        from core.libraries.rules_engine import runtime  # noqa: PLC0415

        old_singleton = runtime._SETTINGS_INSTANCE
        runtime._SETTINGS_INSTANCE = None
        try:
            oversized_form = RuleEngineRulesAdminForm(data=data, instance=draft)
            assert not oversized_form.is_valid()
            assert isinstance(
                oversized_form.errors.as_data()["__all__"][0], ValidationError
            )
        finally:
            runtime._SETTINGS_INSTANCE = old_singleton

    def test_admin_form_blocks_mutating_published_rule_content(self) -> None:
        """
        Form rejects changing immutable content fields on a published rule row.
        """
        published = RuleEngineRulesFactory(
            name="pub-form-rule",
            version="1.0.0",
            status=RuleStatus.PUBLISHED,
        )
        data = {
            "name": published.name,
            "version": published.version,
            "description": "Tampered",
            "status": RuleStatus.PUBLISHED,
            "input_schema": published.input_schema,
            "output_schema": published.output_schema,
            "rule": published.rule,
            "context": published.context,
            "revision_token": build_revision_token(published),
        }
        form = RuleEngineRulesAdminForm(data=data, instance=published)
        assert not form.is_valid()


class TestRegistryBootstrapAndFreeze:
    """
    Verify idempotent startup registration, revision hashing, and post-freeze guard.
    """

    def test_bootstrap_default_registries_is_idempotent(self) -> None:
        """
        Repeated bootstrap calls return the exact same bundle instance.
        """
        first = bootstrap_default_registries()
        second = bootstrap_default_registries()

        assert first is second

    def test_bundle_revision_hash_and_post_freeze_rejection(self) -> None:
        """
        Custom registration changes revision hash; registering after freeze raises RuleRegistryError.
        """
        baseline = RegistryBundle()
        baseline_rev = baseline.freeze()
        assert baseline.freeze() == baseline_rev
        assert baseline.frozen is True

        custom = RegistryBundle()
        spec = FunctionSpec(
            func=lambda x: x * 2,
            min_args=1,
            max_args=1,
        )
        meta = ComponentMetadata(
            id="double_it",
            kind="function",
            label="Double",
            description="Double a number.",
            parameter_schema={},
            capabilities={},
        )
        custom.register_function("double_it", spec, metadata=meta)
        custom_rev = custom.freeze()

        assert custom_rev != baseline_rev
        with pytest.raises(RuleRegistryError):
            custom.register_function("late_fn", spec, metadata=meta)
