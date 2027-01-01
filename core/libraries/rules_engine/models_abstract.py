"""
Abstract tenant-local model, lifecycle status choices, queryset, and manager
for versioned rules in ``core.libraries.rules_engine``.
"""

from __future__ import annotations

import typing

from django.core.exceptions import ValidationError
from django.db import IntegrityError, models

from core.libraries.rules_engine.core.exceptions import (
    RuleNotFoundError,
    RuleVersionNotFoundError,
)
from core.libraries.rules_engine.exceptions import (
    RuleConcurrencyError,
    RuleImmutabilityError,
    RuleLifecycleError,
)
from core.libraries.rules_engine.runtime import (
    get_current_schema_name,
    normalize_rule_name,
    parse_semver,
)
from core.utils.models.base_models.version_base import BaseSemanticVersionModel
from core.utils.models.soft_delete import DeletionTrackingModel
from core.utils.models.version import SemanticVersionQuerySet

if typing.TYPE_CHECKING:
    from collections.abc import Iterable, Sequence
    from uuid import UUID

EXECUTABLE_FIELDS: tuple[str, ...] = (
    "input_schema",
    "output_schema",
    "rule",
    "context",
)
IDENTITY_FIELDS: tuple[str, ...] = (
    "name",
    "version",
    "version_major",
    "version_minor",
    "version_patch",
)
IMMUTABLE_CONTENT_FIELDS: tuple[str, ...] = (
    *IDENTITY_FIELDS,
    *EXECUTABLE_FIELDS,
    "description",
)
SOFT_DELETE_MUTABLE_FIELDS: frozenset[str] = frozenset(
    {"is_removed", "removed_by", "removed_by_id", "modified"}
)


class RuleStatus(models.TextChoices):
    """
    Publication lifecycle states for a versioned rule definition.

    Status flow:
        draft -> published -> retired
    """

    DRAFT = "draft", "Draft"
    PUBLISHED = "published", "Published"
    RETIRED = "retired", "Retired"


def _touches_non_soft_delete_field(field_names: Iterable[str]) -> bool:
    """
    Return True when any field name falls outside soft-delete housekeeping.
    """
    return any(name not in SOFT_DELETE_MUTABLE_FIELDS for name in field_names)


class RuleQuerySet(SemanticVersionQuerySet):
    """
    Tenant-local queryset with version-resolution helpers and immutability guards.
    """

    def active(self) -> RuleQuerySet:
        """
        Exclude soft-deleted rule rows.

        Returns:
            RuleQuerySet: Chainable queryset where ``is_removed`` is False.
        """
        return self.filter(is_removed=False)

    def published(self) -> RuleQuerySet:
        """
        Match active published rule rows eligible for latest-version lookup.

        Returns:
            RuleQuerySet: Chainable queryset of active ``published`` rules.
        """
        return self.filter(status=RuleStatus.PUBLISHED, is_removed=False)

    def executable_explicit(self) -> RuleQuerySet:
        """
        Match active published or retired rows eligible for explicit-version lookup.

        Returns:
            RuleQuerySet: Chainable queryset of active executable rules.
        """
        return self.filter(
            status__in=(RuleStatus.PUBLISHED, RuleStatus.RETIRED),
            is_removed=False,
        )

    def for_name(self, name: str) -> RuleQuerySet:
        """
        Filter rows matching the normalized rule ``name``.

        Args:
            name (str): Raw rule identifier.

        Returns:
            RuleQuerySet: Chainable queryset filtered by normalized name.
        """
        return self.filter(name=normalize_rule_name(name))

    def latest_published(self, name: str) -> AbstractRuleEngineRules | None:
        """
        Return the highest numeric semantic version among active published rows.

        Args:
            name (str): Raw rule identifier.

        Returns:
            AbstractRuleEngineRules | None: Latest published rule, or None.
        """
        return (
            self.for_name(name)
            .published()
            .order_by("-version_major", "-version_minor", "-version_patch")
            .first()
        )

    def resolve_latest(self, name: str) -> AbstractRuleEngineRules:
        """
        Return the highest numeric active ``published`` version for ``name``.

        Args:
            name (str): Raw rule identifier (normalized before lookup).

        Returns:
            AbstractRuleEngineRules: Latest active published rule row.

        Raises:
            RuleTenantContextError: Missing or ``public`` schema context.
            RuleNotFoundError: No active published rule exists for ``name``.
        """
        get_current_schema_name()
        normalized = normalize_rule_name(name)
        rule_obj = self.latest_published(normalized)
        if rule_obj is None:
            raise RuleNotFoundError(
                f"No active published rule found for '{normalized}'.",
                details={"name": normalized},
            )
        return rule_obj

    def resolve_version(self, name: str, version: str) -> AbstractRuleEngineRules:
        """
        Return an active ``published`` or ``retired`` row for ``(name, version)``.

        Drafts and soft-deleted rows are never returned for execution.

        Args:
            name (str): Raw rule identifier.
            version (str): Semantic version string (``"major.minor.patch"``).

        Returns:
            AbstractRuleEngineRules: Executable rule row.

        Raises:
            RuleTenantContextError: Missing or ``public`` schema context.
            RuleVersionNotFoundError: Matching active executable row not found.
        """
        get_current_schema_name()
        normalized = normalize_rule_name(name)
        major, minor, patch = parse_semver(version)
        rule_obj = (
            self.for_name(normalized)
            .executable_explicit()
            .filter(
                version_major=major,
                version_minor=minor,
                version_patch=patch,
            )
            .first()
        )
        if rule_obj is None:
            raise RuleVersionNotFoundError(
                f"No executable rule found for '{normalized}@{major}.{minor}.{patch}'.",
                details={"name": normalized, "version": f"{major}.{minor}.{patch}"},
            )
        return rule_obj

    def resolve_for_execution(
        self,
        name: str,
        version: str | None = None,
    ) -> AbstractRuleEngineRules:
        """
        Resolve the rule row to execute: latest published or explicit version.

        Args:
            name (str): Raw rule identifier.
            version (str | None, optional): Optional explicit semantic version.

        Returns:
            AbstractRuleEngineRules: Active executable rule row.

        Raises:
            RuleTenantContextError: Missing or ``public`` schema context.
            RuleNotFoundError: Latest lookup finds no active published rule.
            RuleVersionNotFoundError: Explicit version missing or not executable.
        """
        if version is None:
            return self.resolve_latest(name)
        return self.resolve_version(name, version)

    def get_by_id(
        self,
        rule_id: str | UUID,
        *,
        for_update: bool = False,
    ) -> AbstractRuleEngineRules:
        """
        Fetch a single rule row by primary key within the active tenant schema.

        Args:
            rule_id (str | UUID): Primary key UUID.
            for_update (bool, optional): Acquire a row lock inside an active
                transaction. Defaults to False.

        Returns:
            AbstractRuleEngineRules: Matching rule row.

        Raises:
            RuleTenantContextError: Missing or ``public`` schema context.
            RuleVersionNotFoundError: No rule exists with ``rule_id``.
        """
        get_current_schema_name()
        qs = self.select_for_update() if for_update else self
        rule_obj = qs.filter(pk=rule_id).first()
        if rule_obj is None:
            raise RuleVersionNotFoundError(
                f"Rule with id '{rule_id}' was not found.",
                details={"id": str(rule_id)},
            )
        return rule_obj

    def list_versions(
        self,
        name: str,
        *,
        include_removed: bool = False,
    ) -> list[AbstractRuleEngineRules]:
        """
        List all versions of ``name`` ordered newest-first by semantic version.

        Args:
            name (str): Raw rule identifier.
            include_removed (bool, optional): Include soft-deleted rows.
                Defaults to False.

        Returns:
            list[AbstractRuleEngineRules]: Ordered rule versions.

        Raises:
            RuleTenantContextError: Missing or ``public`` schema context.
        """
        get_current_schema_name()
        qs = self.for_name(name)
        if not include_removed:
            qs = qs.active()
        return list(qs.order_by("-version_major", "-version_minor", "-version_patch"))

    def next_version(self, name: str, *, bump_type: str = "minor") -> str:
        """
        Compute the next unused semantic version string for ``name``.

        Considers all persisted rows (including retired and soft-deleted) so
        the returned version never collides with the uniqueness constraint.

        Args:
            name (str): Raw rule identifier.
            bump_type (str, optional): ``"major"``, ``"minor"``, or ``"patch"``.
                Defaults to ``"minor"``.

        Returns:
            str: Semantic version string such as ``"1.0.0"`` or ``"1.1.0"``.

        Raises:
            RuleTenantContextError: Missing or ``public`` schema context.
            ValueError: ``bump_type`` is not ``"major"``, ``"minor"``, or ``"patch"``.
        """
        get_current_schema_name()
        latest = (
            self.for_name(name)
            .order_by("-version_major", "-version_minor", "-version_patch")
            .values_list("version_major", "version_minor", "version_patch")
            .first()
        )
        if latest is None:
            return "1.0.0"
        return _bumped_semver(latest[0], latest[1], latest[2], bump_type)

    def update(self, **kwargs: typing.Any) -> int:
        """
        Update matching rows while blocking bulk mutations on non-draft rules.

        Args:
            **kwargs (Any): Field updates to apply.

        Returns:
            int: Number of updated rows.

        Raises:
            RuleImmutabilityError: Matched set includes published or retired
                rows and ``kwargs`` modifies fields beyond soft-delete flags.
        """
        if _touches_non_soft_delete_field(kwargs.keys()):
            if self.exclude(status=RuleStatus.DRAFT).exists():
                raise RuleImmutabilityError(
                    "Bulk update cannot modify published or retired rule versions."
                )
        return super().update(**kwargs)

    def delete(self) -> tuple[int, dict[str, int]]:
        """
        Block uncontrolled bulk deletion across rule versions.

        Rules must be soft-deleted individually through
        ``RuleAuthoringService.remove()`` so permissions, ``removed_by``,
        revision tokens, and cache invalidation are enforced.

        Raises:
            RuleImmutabilityError: Always raised for queryset bulk deletes.
        """
        raise RuleImmutabilityError(
            "Bulk delete is disabled for rules; soft-delete individual versions "
            "through RuleAuthoringService.remove()."
        )

    def bulk_update(
        self,
        objs: Iterable[AbstractRuleEngineRules],
        fields: Sequence[str],
        batch_size: int | None = None,
    ) -> int:
        """
        Bulk-update rows while blocking mutations on non-draft rules.

        Args:
            objs (Iterable[AbstractRuleEngineRules]): Instances to update.
            fields (Sequence[str]): Field names to persist.
            batch_size (int | None, optional): Batch size for SQL updates.

        Returns:
            int: Number of updated rows.

        Raises:
            RuleImmutabilityError: Any instance is non-draft (or persisted as
                non-draft) and ``fields`` touches immutable columns.
        """
        obj_list = list(objs)
        if obj_list and _touches_non_soft_delete_field(fields):
            _ensure_bulk_objects_are_drafts(self.model, obj_list)
        return super().bulk_update(obj_list, fields, batch_size=batch_size)

    def bulk_create(
        self,
        objs: Iterable[AbstractRuleEngineRules],
        batch_size: int | None = None,
        ignore_conflicts: bool = False,
        update_conflicts: bool = False,
        update_fields: Sequence[str] | None = None,
        unique_fields: Sequence[str] | None = None,
    ) -> list[AbstractRuleEngineRules]:
        """
        Bulk-create rows while rejecting direct creation of non-draft rules.

        Args:
            objs (Iterable[AbstractRuleEngineRules]): Instances to insert.
            batch_size (int | None, optional): Insert batch size.
            ignore_conflicts (bool, optional): Ignore unique conflicts.
            update_conflicts (bool, optional): Update on unique conflicts.
            update_fields (Sequence[str] | None, optional): Fields for upsert.
            unique_fields (Sequence[str] | None, optional): Conflict target columns.

        Returns:
            list[AbstractRuleEngineRules]: Inserted instances.

        Raises:
            RuleImmutabilityError: Any object has a status other than ``draft``.
        """
        obj_list = list(objs)
        for obj in obj_list:
            if obj.status != RuleStatus.DRAFT:
                raise RuleImmutabilityError(
                    "bulk_create only permits creating rules in 'draft' status."
                )
            obj.name = normalize_rule_name(obj.name)
        return super().bulk_create(
            obj_list,
            batch_size=batch_size,
            ignore_conflicts=ignore_conflicts,
            update_conflicts=update_conflicts,
            update_fields=update_fields,
            unique_fields=unique_fields,
        )


def _ensure_bulk_objects_are_drafts(
    model: type[AbstractRuleEngineRules],
    objs: Sequence[AbstractRuleEngineRules],
) -> None:
    """
    Reject bulk updates when either in-memory or persisted status is non-draft.
    """
    for obj in objs:
        if obj.status != RuleStatus.DRAFT:
            raise RuleImmutabilityError(
                "bulk_update cannot modify published or retired rule versions."
            )
    pks = [obj.pk for obj in objs if obj.pk is not None]
    if not pks:
        return
    has_non_draft = (
        model._default_manager.filter(pk__in=pks)
        .exclude(status=RuleStatus.DRAFT)
        .exists()
    )
    if has_non_draft:
        raise RuleImmutabilityError(
            "bulk_update cannot modify persisted published or retired rule versions."
        )


def _bumped_semver(major: int, minor: int, patch: int, bump_type: str) -> str:
    """
    Compute the next semantic version string from an existing triple.
    """
    if bump_type == "major":
        return f"{major + 1}.0.0"
    if bump_type == "minor":
        return f"{major}.{minor + 1}.0"
    if bump_type == "patch":
        return f"{major}.{minor}.{patch + 1}"
    raise ValueError(
        f"Invalid bump_type '{bump_type}'. Expected 'major', 'minor', or 'patch'."
    )


class RuleManager(models.Manager.from_queryset(RuleQuerySet)):
    """
    Manager exposing ``RuleQuerySet`` methods across all rows in the schema.
    """

    def create_draft(
        self,
        *,
        name: str,
        version: str,
        description: str,
        input_schema: dict[str, typing.Any],
        output_schema: dict[str, typing.Any],
        rule: dict[str, typing.Any],
        context: dict[str, typing.Any],
    ) -> AbstractRuleEngineRules:
        """
        Insert a new ``draft`` rule row, translating unique collisions cleanly.

        Args:
            name (str): Raw rule identifier.
            version (str): Semantic version string.
            description (str): Human-readable version description.
            input_schema (dict[str, Any]): Input JSON Schema.
            output_schema (dict[str, Any]): Output JSON Schema.
            rule (dict[str, Any]): Rule workflow DSL document.
            context (dict[str, Any]): Static read-only configuration.

        Returns:
            AbstractRuleEngineRules: Persisted draft row.

        Raises:
            RuleTenantContextError: Missing or ``public`` schema context.
            RuleConcurrencyError: A row with the same ``(name, version)``
                already exists in this tenant schema.
        """
        get_current_schema_name()
        normalized = normalize_rule_name(name)
        major, minor, patch = parse_semver(version)
        canonical_version = f"{major}.{minor}.{patch}"
        try:
            instance = self.model(
                name=normalized,
                version=canonical_version,
                version_major=major,
                version_minor=minor,
                version_patch=patch,
                description=description,
                input_schema=input_schema,
                output_schema=output_schema,
                rule=rule,
                context=context,
                status=RuleStatus.DRAFT,
            )
            instance.save()
            return instance
        except IntegrityError as exc:
            raise RuleConcurrencyError(
                f"Rule version '{normalized}@{canonical_version}' already exists.",
                code="rule_version_conflict",
                details={"name": normalized, "version": canonical_version},
            ) from exc


class AbstractRuleEngineRules(BaseSemanticVersionModel, DeletionTrackingModel):
    """
    Versioned, tenant-scoped declarative rule definition.

    Stores JSON schemas, rule DSL, and read-only configuration context for a
    single semantic version of a rule. Published and retired rows are immutable
    except for retiring a published row or soft-deleting.

    Relations:
        removed_by (ForeignKey): User who soft-deleted the rule, if any.

    Status flow:
        draft -> published -> retired

    Attributes:
        name (str): Normalized lowercase rule identifier.
        description (str): Human-readable summary of this version.
        input_schema (dict): Draft 2020-12 input JSON Schema.
        output_schema (dict): Draft 2020-12 output JSON Schema.
        rule (dict): Declarative rule workflow DSL document.
        context (dict): Static read-only configuration exposed during evaluation.
        status (str): Lifecycle state (``draft``, ``published``, ``retired``).
    """

    name = models.CharField(max_length=255, db_index=True)
    description = models.TextField(blank=True, default="")
    input_schema = models.JSONField(default=dict)
    output_schema = models.JSONField(default=dict)
    rule = models.JSONField(default=dict)
    context = models.JSONField(default=dict, blank=True)
    status = models.CharField(
        max_length=16,
        choices=RuleStatus.choices,
        default=RuleStatus.DRAFT,
        db_index=True,
    )

    objects: RuleManager = RuleManager()

    if typing.TYPE_CHECKING:
        objects: RuleQuerySet

    class Meta:
        abstract = True
        ordering = ("-version_major", "-version_minor", "-version_patch")
        constraints = [
            models.UniqueConstraint(
                fields=("name", "version_major", "version_minor", "version_patch"),
                name="%(app_label)s_rule_uniq_semver",
            ),
        ]
        indexes = [
            models.Index(
                fields=(
                    "name",
                    "status",
                    "-version_major",
                    "-version_minor",
                    "-version_patch",
                ),
                name="%(app_label)s_rule_lookup_idx",
            ),
        ]
        permissions = [
            ("evaluate_rule", "Can evaluate rules"),
            ("debug_rule", "Can debug rules with execution traces"),
            ("publish_rule", "Can publish rule versions"),
            ("retire_rule", "Can retire rule versions"),
        ]

    def __str__(self) -> str:
        """
        Return a readable identifier with rule name, version, and status.
        """
        return f"{self.name}@{self.version} ({self.status})"

    def clean(self) -> None:
        """
        Normalize ``name`` and validate semantic version and lifecycle status.

        Raises:
            ValidationError: ``name`` is blank or ``status`` is invalid.
        """
        super().clean()
        try:
            self.name = normalize_rule_name(self.name)
        except ValueError as exc:
            raise ValidationError({"name": str(exc)}) from exc
        if self.status not in RuleStatus.values:
            raise ValidationError({"status": f"Invalid rule status '{self.status}'."})

    def save(self, *args: typing.Any, **kwargs: typing.Any) -> None:
        """
        Persist the rule after normalizing ``name`` and enforcing immutability.

        Side effects:
        - Normalizes ``self.name`` to stripped lowercase.
        - Syncs ``version`` with ``version_major/minor/patch``.
        - Queries persisted state on updates to block non-draft mutations.

        Raises:
            RuleImmutabilityError: Updating immutable fields on a published or
                retired rule.
            RuleLifecycleError: Performing a disallowed status transition.
        """
        self.name = normalize_rule_name(self.name)
        self._sync_version_and_parts()
        if not self._state.adding and self.pk is not None:
            self._enforce_persisted_immutability(kwargs.get("update_fields"))
        super().save(*args, **kwargs)

    def _enforce_persisted_immutability(
        self,
        update_fields: Iterable[str] | None,
    ) -> None:
        """
        Compare pending field values against the persisted row to protect immutability.
        """
        fields_to_fetch = ("status", *IMMUTABLE_CONTENT_FIELDS)
        persisted = (
            self.__class__._default_manager.filter(pk=self.pk)
            .values(*fields_to_fetch)
            .first()
        )
        if persisted is None:
            return
        old_status = persisted["status"]
        if old_status == RuleStatus.DRAFT:
            return
        check_fields = (
            IMMUTABLE_CONTENT_FIELDS
            if update_fields is None
            else tuple(f for f in update_fields if f in IMMUTABLE_CONTENT_FIELDS)
        )
        self._check_immutable_fields(persisted, check_fields, old_status)
        if update_fields is None or "status" in update_fields:
            self._check_non_draft_transition(old_status, self.status)

    def _check_immutable_fields(
        self,
        persisted: dict[str, typing.Any],
        fields: Sequence[str],
        old_status: str,
    ) -> None:
        """
        Raise ``RuleImmutabilityError`` if any protected column changed.
        """
        changed = [
            field_name
            for field_name in fields
            if getattr(self, field_name) != persisted[field_name]
        ]
        if changed:
            joined = ", ".join(changed)
            raise RuleImmutabilityError(
                f"Cannot modify immutable field(s) [{joined}] on '{old_status}' rule '{self.name}@{self.version}'."
            )

    def _check_non_draft_transition(self, old_status: str, new_status: str) -> None:
        """
        Enforce allowed transitions out of ``published`` and ``retired``.
        """
        if old_status == new_status:
            return
        if old_status == RuleStatus.PUBLISHED and new_status == RuleStatus.RETIRED:
            return
        raise RuleLifecycleError(
            f"Cannot transition rule '{self.name}@{self.version}' from '{old_status}' to '{new_status}'."
        )
