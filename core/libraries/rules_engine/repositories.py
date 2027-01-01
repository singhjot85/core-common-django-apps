"""
Tenant-scoped persistence repository for ``core.libraries.rules_engine``.

Every method validates that the current PostgreSQL connection is bound to a
non-public tenant schema before issuing queries, ensuring zero cross-tenant
or public-schema fallback behavior.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from django.db import IntegrityError

from core.libraries.rules_engine.core.exceptions import (
    RuleNotFoundError,
    RuleVersionNotFoundError,
)
from core.libraries.rules_engine.exceptions import RuleConcurrencyError
from core.libraries.rules_engine.model_access import get_rule_model
from core.libraries.rules_engine.models_abstract import RuleStatus
from core.libraries.rules_engine.runtime import (
    get_current_schema_name,
    normalize_rule_name,
    parse_semver,
)

if TYPE_CHECKING:
    from uuid import UUID

    from core.libraries.rules_engine.models_abstract import AbstractRuleEngineRules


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


class RuleRepository:
    """
    Tenant-scoped query and creation repository for versioned rules.

    All methods call ``get_current_schema_name()`` before querying the active
    swappable rule model.
    """

    def _model(self) -> type[AbstractRuleEngineRules]:
        """
        Validate tenant schema context and return the active rule model class.
        """
        get_current_schema_name()
        return get_rule_model()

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
        normalized = normalize_rule_name(name)
        rule_obj = self._model().objects.latest_published(normalized)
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
        normalized = normalize_rule_name(name)
        major, minor, patch = parse_semver(version)
        rule_obj = (
            self._model()
            .objects.for_name(normalized)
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
            RuleVersionNotFoundError: No rule exists with ``rule_id``.
        """
        qs = self._model().objects.all()
        if for_update:
            qs = qs.select_for_update()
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
        """
        qs = self._model().objects.for_name(name)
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
        """
        latest = (
            self._model()
            .objects.for_name(name)
            .order_by("-version_major", "-version_minor", "-version_patch")
            .values_list("version_major", "version_minor", "version_patch")
            .first()
        )
        if latest is None:
            return "1.0.0"
        return _bumped_semver(latest[0], latest[1], latest[2], bump_type)

    def create_draft(
        self,
        *,
        name: str,
        version: str,
        description: str,
        input_schema: dict[str, Any],
        output_schema: dict[str, Any],
        rule: dict[str, Any],
        context: dict[str, Any],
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
            RuleConcurrencyError: A row with the same ``(name, version)``
                already exists in this tenant schema.
        """
        normalized = normalize_rule_name(name)
        major, minor, patch = parse_semver(version)
        canonical_version = f"{major}.{minor}.{patch}"
        model = self._model()
        try:
            instance = model(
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
