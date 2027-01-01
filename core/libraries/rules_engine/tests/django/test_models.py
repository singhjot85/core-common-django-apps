"""
Tests for ``AbstractRuleEngineRules``, ``RuleQuerySet``, and ``RuleManager``.
"""

from __future__ import annotations

import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction

from core.libraries.rules_engine.exceptions import (
    RuleImmutabilityError,
    RuleLifecycleError,
)
from core.libraries.rules_engine.factories import RuleEngineRulesFactory
from core.libraries.rules_engine.model_access import get_rule_model
from core.libraries.rules_engine.models_abstract import RuleStatus

RuleModel = get_rule_model()


@pytest.mark.django_db
class TestRuleModelAndManager:
    """
    Verify inherited fields, normalization, uniqueness, ordering, and immutability.
    """

    def test_factory_creates_draft_with_inherited_version_and_tracking_fields(
        self,
    ) -> None:
        """
        Factory persists a draft with BaseSemanticVersionModel and DeletionTrackingModel fields.
        """
        rule = RuleEngineRulesFactory(name="  Pricing_Rule  ", version="1.2.3")

        assert rule.pk is not None
        assert rule.name == "pricing_rule"
        assert rule.status == RuleStatus.DRAFT
        assert (rule.version_major, rule.version_minor, rule.version_patch) == (1, 2, 3)
        assert rule.is_removed is False
        assert rule.removed_by is None
        assert rule.created is not None
        assert rule.modified is not None
        assert str(rule) == "pricing_rule@1.2.3 (draft)"

    def test_uniqueness_constraint_rejects_duplicate_including_retired_and_removed(
        self,
    ) -> None:
        """
        Duplicate (name, major, minor, patch) is rejected even when existing row is retired or removed.
        """
        retired = RuleEngineRulesFactory(
            name="dup-rule",
            version="1.0.0",
            status=RuleStatus.PUBLISHED,
        )
        retired.status = RuleStatus.RETIRED
        retired.save(update_fields=["status", "modified"])
        retired.delete(soft=True)

        with pytest.raises(IntegrityError):
            with transaction.atomic():
                RuleEngineRulesFactory(name="DUP-RULE", version="1.0.0")

    def test_latest_published_uses_numeric_semver_ordering(self) -> None:
        """
        Numeric ordering resolves 1.10.0 ahead of 1.2.0 and skips drafts/retired/removed.
        """
        RuleEngineRulesFactory(
            name="order-rule", version="1.2.0", status=RuleStatus.PUBLISHED
        )
        highest = RuleEngineRulesFactory(
            name="order-rule", version="1.10.0", status=RuleStatus.PUBLISHED
        )
        RuleEngineRulesFactory(
            name="order-rule", version="2.0.0", status=RuleStatus.DRAFT
        )
        retired = RuleEngineRulesFactory(
            name="order-rule", version="1.11.0", status=RuleStatus.PUBLISHED
        )
        retired.status = RuleStatus.RETIRED
        retired.save(update_fields=["status", "modified"])
        removed = RuleEngineRulesFactory(
            name="order-rule", version="1.12.0", status=RuleStatus.PUBLISHED
        )
        removed.delete(soft=True)

        resolved = RuleModel.objects.latest_published(" ORDER-RULE ")

        assert resolved is not None
        assert resolved.pk == highest.pk

    def test_save_blocks_mutating_immutable_fields_on_published_and_retired(
        self,
    ) -> None:
        """
        Saving changes to content or identity fields raises RuleImmutabilityError on non-draft rows.
        """
        rule = RuleEngineRulesFactory(
            name="immutable-rule",
            version="1.0.0",
            status=RuleStatus.PUBLISHED,
        )

        rule.description = "Attempted mutation"
        with pytest.raises(RuleImmutabilityError):
            rule.save()

        rule.refresh_from_db()
        rule.status = RuleStatus.RETIRED
        rule.save(update_fields=["status", "modified"])

        rule.context = {"tampered": True}
        with pytest.raises(RuleImmutabilityError):
            rule.save()

    def test_save_blocks_disallowed_status_transitions(self) -> None:
        """
        Published cannot revert to draft and retired cannot return to published.
        """
        rule = RuleEngineRulesFactory(
            name="transition-rule",
            version="1.0.0",
            status=RuleStatus.PUBLISHED,
        )

        rule.status = RuleStatus.DRAFT
        with pytest.raises(RuleLifecycleError):
            rule.save()

        rule.refresh_from_db()
        rule.status = RuleStatus.RETIRED
        rule.save(update_fields=["status", "modified"])

        rule.status = RuleStatus.PUBLISHED
        with pytest.raises(RuleLifecycleError):
            rule.save()

    def test_queryset_update_blocks_non_draft_content_but_allows_soft_delete(
        self,
    ) -> None:
        """
        Bulk queryset update blocks content edits on non-drafts but allows is_removed updates.
        """
        rule = RuleEngineRulesFactory(
            name="bulk-upd-rule",
            version="1.0.0",
            status=RuleStatus.PUBLISHED,
        )

        with pytest.raises(RuleImmutabilityError):
            RuleModel.objects.filter(pk=rule.pk).update(description="nope")

        updated = RuleModel.objects.filter(pk=rule.pk).update(is_removed=True)
        assert updated == 1

    def test_queryset_delete_raises_immutability_error_and_leaves_rows_intact(
        self,
    ) -> None:
        """
        RuleQuerySet.delete() raises RuleImmutabilityError and does not delete rows.
        """
        draft = RuleEngineRulesFactory(name="no-bulk-del-draft", version="1.0.0")
        published = RuleEngineRulesFactory(
            name="no-bulk-del-pub",
            version="1.0.0",
            status=RuleStatus.PUBLISHED,
        )

        with pytest.raises(RuleImmutabilityError):
            RuleModel.objects.filter(pk__in=[draft.pk, published.pk]).delete()

        assert RuleModel.objects.filter(pk__in=[draft.pk, published.pk]).count() == 2

    def test_bulk_update_rejects_in_memory_and_persisted_non_draft_rows(self) -> None:
        """
        bulk_update rejects published instances even if caller flips status in memory to draft.
        """
        rule = RuleEngineRulesFactory(
            name="bulk-obj-rule",
            version="1.0.0",
            status=RuleStatus.PUBLISHED,
        )

        rule.description = "bad"
        with pytest.raises(RuleImmutabilityError):
            RuleModel.objects.bulk_update([rule], ["description"])

        rule.status = RuleStatus.DRAFT
        with pytest.raises(RuleImmutabilityError):
            RuleModel.objects.bulk_update([rule], ["description"])

    def test_bulk_create_rejects_non_draft_and_normalizes_draft_names(self) -> None:
        """
        bulk_create refuses published rows and normalizes names on valid draft rows.
        """
        non_draft = RuleModel(
            name="Bad-Bulk",
            version="1.0.0",
            version_major=1,
            version_minor=0,
            version_patch=0,
            status=RuleStatus.PUBLISHED,
        )
        with pytest.raises(RuleImmutabilityError):
            RuleModel.objects.bulk_create([non_draft])

        draft = RuleModel(
            name="  Good-Bulk  ",
            version="1.0.0",
            version_major=1,
            version_minor=0,
            version_patch=0,
            status=RuleStatus.DRAFT,
        )
        created = RuleModel.objects.bulk_create([draft])

        assert len(created) == 1
        assert created[0].name == "good-bulk"

    def test_clean_rejects_blank_name_and_invalid_status(self) -> None:
        """
        Model clean() raises ValidationError for blank names or unknown statuses.
        """
        blank = RuleModel(name="   ", status=RuleStatus.DRAFT)
        with pytest.raises(ValidationError) as exc_info:
            blank.clean()
        assert "name" in exc_info.value.message_dict

        bad_status = RuleModel(name="valid-name", status="archived")
        with pytest.raises(ValidationError) as exc_info:
            bad_status.clean()
        assert "status" in exc_info.value.message_dict
