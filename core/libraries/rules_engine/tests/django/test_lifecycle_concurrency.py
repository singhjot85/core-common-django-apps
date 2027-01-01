"""
Lifecycle, validation diagnostics, and optimistic-concurrency tests for ``RuleAuthoringService``.
"""

from __future__ import annotations

from typing import Any

import pytest

from core.libraries.rules_engine import get_rule_model
from core.libraries.rules_engine.core.exceptions import InvalidDefinitionError
from core.libraries.rules_engine.exceptions import (
    RuleConcurrencyError,
    RuleImmutabilityError,
    RuleLifecycleError,
)
from core.libraries.rules_engine.models_abstract import RuleStatus
from core.libraries.rules_engine.tests.django.conftest import (
    make_threshold_rule_definition,
)


@pytest.mark.django_db
class TestRuleLifecycleAndConcurrency:
    """
    Verify draft editing, publish gating, clone, retire, soft-remove, and concurrency checks.
    """

    def test_draft_edit_updates_content_and_rotates_revision_token(
        self,
        authoring_service: Any,
        rule_admin_user: Any,
    ) -> None:
        """
        Editing a draft updates its fields and changes its revision token.
        """
        defn = make_threshold_rule_definition(threshold=50)
        draft = authoring_service.create_draft(
            rule_admin_user,
            name="edit-rule",
            version="1.0.0",
            **defn,
        )
        old_token = authoring_service.revision_token(draft)

        updated = authoring_service.update_draft(
            rule_admin_user,
            draft.pk,
            revision_token=old_token,
            description="Raised threshold",
            context={"threshold": 75},
        )
        new_token = authoring_service.revision_token(updated)

        assert updated.description == "Raised threshold"
        assert updated.context == {"threshold": 75}
        assert new_token != old_token

    def test_publish_invalid_draft_returns_structured_issues_and_keeps_draft(
        self,
        authoring_service: Any,
        rule_admin_user: Any,
    ) -> None:
        """
        Publishing an invalid draft raises InvalidDefinitionError with ValidationIssue entries.
        """
        draft = authoring_service.create_draft(
            rule_admin_user,
            name="bad-rule",
            version="1.0.0",
            rule={"dsl_version": 1, "initial_state": "missing", "states": {}},
        )

        with pytest.raises(InvalidDefinitionError) as exc_info:
            authoring_service.publish(
                rule_admin_user,
                draft.pk,
                revision_token=authoring_service.revision_token(draft),
            )

        assert exc_info.value.issues
        draft.refresh_from_db()
        assert draft.status == RuleStatus.DRAFT

    def test_published_and_retired_rules_cannot_be_edited_or_republished(
        self,
        authoring_service: Any,
        rule_admin_user: Any,
    ) -> None:
        """
        Published and retired rules reject update_draft and publish calls.
        """
        defn = make_threshold_rule_definition(threshold=50)
        draft = authoring_service.create_draft(
            rule_admin_user, name="locked-rule", version="1.0.0", **defn
        )
        published = authoring_service.publish(
            rule_admin_user,
            draft.pk,
            revision_token=authoring_service.revision_token(draft),
        )
        pub_token = authoring_service.revision_token(published)

        with pytest.raises(RuleImmutabilityError):
            authoring_service.update_draft(
                rule_admin_user,
                published.pk,
                revision_token=pub_token,
                description="nope",
            )
        with pytest.raises(RuleLifecycleError):
            authoring_service.publish(
                rule_admin_user,
                published.pk,
                revision_token=pub_token,
            )

        retired = authoring_service.retire(
            rule_admin_user,
            published.pk,
            revision_token=pub_token,
        )
        ret_token = authoring_service.revision_token(retired)

        with pytest.raises(RuleImmutabilityError):
            authoring_service.update_draft(
                rule_admin_user,
                retired.pk,
                revision_token=ret_token,
                description="nope",
            )
        with pytest.raises(RuleLifecycleError):
            authoring_service.retire(
                rule_admin_user,
                retired.pk,
                revision_token=ret_token,
            )

    def test_clone_creates_new_mutable_draft_without_changing_source(
        self,
        authoring_service: Any,
        rule_admin_user: Any,
    ) -> None:
        """
        Cloning a published rule creates a new draft version leaving the source intact.
        """
        defn = make_threshold_rule_definition(threshold=50)
        draft = authoring_service.create_draft(
            rule_admin_user, name="clone-rule", version="1.0.0", **defn
        )
        published = authoring_service.publish(
            rule_admin_user,
            draft.pk,
            revision_token=authoring_service.revision_token(draft),
        )

        cloned = authoring_service.clone_version(
            rule_admin_user,
            published.pk,
            description="Cloned draft",
        )

        assert cloned.pk != published.pk
        assert cloned.status == RuleStatus.DRAFT
        assert cloned.version == "1.1.0"
        assert cloned.description == "Cloned draft"
        published.refresh_from_db()
        assert published.status == RuleStatus.PUBLISHED

    def test_retire_and_soft_remove_enforce_state_and_remove_once(
        self,
        authoring_service: Any,
        rule_admin_user: Any,
    ) -> None:
        """
        Draft cannot be retired; removing a rule sets is_removed and blocks later mutations.
        """
        defn = make_threshold_rule_definition(threshold=50)
        draft = authoring_service.create_draft(
            rule_admin_user, name="remove-rule", version="1.0.0", **defn
        )

        with pytest.raises(RuleLifecycleError):
            authoring_service.retire(
                rule_admin_user,
                draft.pk,
                revision_token=authoring_service.revision_token(draft),
            )

        removed = authoring_service.remove(
            rule_admin_user,
            draft.pk,
            revision_token=authoring_service.revision_token(draft),
        )
        assert removed.is_removed is True
        assert removed.removed_by_id == rule_admin_user.pk

        with pytest.raises(RuleLifecycleError):
            authoring_service.remove(
                rule_admin_user,
                draft.pk,
                revision_token=authoring_service.revision_token(removed),
            )
        with pytest.raises(RuleLifecycleError):
            authoring_service.publish(
                rule_admin_user,
                draft.pk,
                revision_token=authoring_service.revision_token(removed),
            )

    def test_duplicate_version_creation_raises_concurrency_error(
        self,
        authoring_service: Any,
        rule_admin_user: Any,
    ) -> None:
        """
        Creating two drafts with the same (name, version) raises RuleConcurrencyError.
        """
        defn = make_threshold_rule_definition(threshold=50)
        authoring_service.create_draft(
            rule_admin_user, name="race-rule", version="1.0.0", **defn
        )

        with pytest.raises(RuleConcurrencyError):
            authoring_service.create_draft(
                rule_admin_user, name="race-rule", version="1.0.0", **defn
            )

    def test_stale_revision_token_rejected_on_edit_publish_retire_remove(
        self,
        authoring_service: Any,
        rule_admin_user: Any,
    ) -> None:
        """
        Stale revision tokens fail fast with RuleConcurrencyError on every mutating transition.
        """
        defn = make_threshold_rule_definition(threshold=50)
        draft = authoring_service.create_draft(
            rule_admin_user, name="stale-rule", version="1.0.0", **defn
        )
        stale_token = authoring_service.revision_token(draft)
        authoring_service.update_draft(
            rule_admin_user,
            draft.pk,
            revision_token=stale_token,
            description="Newer edit",
        )

        with pytest.raises(RuleConcurrencyError):
            authoring_service.update_draft(
                rule_admin_user,
                draft.pk,
                revision_token=stale_token,
                description="Old writer",
            )
        with pytest.raises(RuleConcurrencyError):
            authoring_service.publish(
                rule_admin_user,
                draft.pk,
                revision_token=stale_token,
            )

        draft.refresh_from_db()
        published = authoring_service.publish(
            rule_admin_user,
            draft.pk,
            revision_token=authoring_service.revision_token(draft),
        )
        with pytest.raises(RuleConcurrencyError):
            authoring_service.retire(
                rule_admin_user,
                published.pk,
                revision_token=stale_token,
            )
        with pytest.raises(RuleConcurrencyError):
            authoring_service.remove(
                rule_admin_user,
                published.pk,
                revision_token=stale_token,
            )

    def test_next_version_skips_retired_and_removed_versions(
        self,
        authoring_service: Any,
        rule_admin_user: Any,
    ) -> None:
        """
        next_version accounts for retired and soft-deleted rows so new drafts never collide.
        """
        rule_model = get_rule_model()
        defn = make_threshold_rule_definition(threshold=50)
        draft = authoring_service.create_draft(
            rule_admin_user, name="next-ver-rule", version="1.2.0", **defn
        )
        published = authoring_service.publish(
            rule_admin_user,
            draft.pk,
            revision_token=authoring_service.revision_token(draft),
        )
        retired = authoring_service.retire(
            rule_admin_user,
            published.pk,
            revision_token=authoring_service.revision_token(published),
        )
        authoring_service.remove(
            rule_admin_user,
            retired.pk,
            revision_token=authoring_service.revision_token(retired),
        )

        assert (
            rule_model.objects.next_version("next-ver-rule", bump_type="minor")
            == "1.3.0"
        )
        assert (
            rule_model.objects.next_version("next-ver-rule", bump_type="patch")
            == "1.2.1"
        )
        assert (
            rule_model.objects.next_version("next-ver-rule", bump_type="major")
            == "2.0.0"
        )
