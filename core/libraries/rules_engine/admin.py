"""
Django Admin registration for ``core.libraries.rules_engine``.

Uses ``CoreAdminBase`` so per-model read-only policy, encrypted-field mixins,
and JSON widgets apply consistently across the project.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from django.contrib import admin, messages

from core.libraries.rules_engine.authoring import RuleAuthoringService
from core.libraries.rules_engine.core.exceptions import RuleEngineError
from core.libraries.rules_engine.forms import RuleEngineRulesAdminForm
from core.libraries.rules_engine.model_access import get_rule_model
from core.libraries.rules_engine.models_abstract import (
    IMMUTABLE_CONTENT_FIELDS,
    RuleStatus,
)
from core.utils.admin.base import CoreAdminBase

if TYPE_CHECKING:
    from django.db.models import QuerySet
    from django.http import HttpRequest

    from core.libraries.rules_engine.models_abstract import AbstractRuleEngineRules

RuleModel = get_rule_model()


@admin.register(RuleModel)
class RuleEngineRulesAdmin(CoreAdminBase):
    """
    Maintenance admin for tenant-scoped versioned rules.

    Published and retired rows expose read-only content fields and can only
    transition via permission-checked lifecycle actions.
    """

    form = RuleEngineRulesAdminForm
    list_display = ("name", "version", "status", "is_removed", "modified")
    list_filter = ("status", "is_removed")
    search_fields = ("name", "description", "version")
    ordering = ("name", "-version_major", "-version_minor", "-version_patch")
    actions = ("publish_selected", "retire_selected")

    _base_readonly_fields: tuple[str, ...] = (
        "version_major",
        "version_minor",
        "version_patch",
        "is_removed",
        "removed_by",
        "created",
        "modified",
    )

    def get_readonly_fields(
        self,
        request: HttpRequest,
        obj: AbstractRuleEngineRules | None = None,
    ) -> tuple[str, ...]:
        """
        Lock executable and identity fields once a rule leaves ``draft`` status.
        """
        readonly = tuple(super().get_readonly_fields(request, obj))
        combined = (*readonly, *self._base_readonly_fields)
        if obj is not None and obj.status != RuleStatus.DRAFT:
            combined = (*combined, *IMMUTABLE_CONTENT_FIELDS, "status")
        return tuple(dict.fromkeys(combined))

    def delete_model(
        self,
        request: HttpRequest,
        obj: AbstractRuleEngineRules,
    ) -> None:
        """
        Soft-delete rules through ``RuleAuthoringService`` so cache invalidates.
        """
        service = RuleAuthoringService()
        service.remove(
            request.user,
            obj.pk,
            revision_token=service.revision_token(obj),
        )

    def delete_queryset(
        self,
        request: HttpRequest,
        queryset: QuerySet[AbstractRuleEngineRules],
    ) -> None:
        """
        Soft-delete selected rules one by one through ``RuleAuthoringService``.

        Ensures delete permissions, ``removed_by`` tracking, revision checks,
        and compiled-cache invalidation run for every row instead of issuing a
        bulk SQL ``DELETE``.
        """
        service = RuleAuthoringService()
        removed = 0
        for rule_obj in queryset:
            try:
                service.remove(
                    request.user,
                    rule_obj.pk,
                    revision_token=service.revision_token(rule_obj),
                )
                removed += 1
            except RuleEngineError as exc:
                self.message_user(
                    request,
                    f"{rule_obj}: {exc.message}",
                    level=messages.ERROR,
                )
        if removed:
            self.message_user(
                request,
                f"Successfully soft-deleted {removed} rule(s).",
                level=messages.SUCCESS,
            )

    @admin.action(description="Publish selected draft rules")
    def publish_selected(
        self,
        request: HttpRequest,
        queryset: QuerySet[AbstractRuleEngineRules],
    ) -> None:
        """
        Validate and publish selected draft rules with permission checks.
        """
        self._run_lifecycle_action(request, queryset, action="publish")

    @admin.action(description="Retire selected published rules")
    def retire_selected(
        self,
        request: HttpRequest,
        queryset: QuerySet[AbstractRuleEngineRules],
    ) -> None:
        """
        Retire selected published rules with permission and cache handling.
        """
        self._run_lifecycle_action(request, queryset, action="retire")

    def _run_lifecycle_action(
        self,
        request: HttpRequest,
        queryset: QuerySet[AbstractRuleEngineRules],
        *,
        action: str,
    ) -> None:
        """
        Execute a per-row authoring lifecycle transition and report results.
        """
        service = RuleAuthoringService()
        succeeded = 0
        for rule_obj in queryset:
            try:
                token = service.revision_token(rule_obj)
                if action == "publish":
                    service.publish(request.user, rule_obj.pk, revision_token=token)
                else:
                    service.retire(request.user, rule_obj.pk, revision_token=token)
                succeeded += 1
            except RuleEngineError as exc:
                self.message_user(
                    request,
                    f"{rule_obj}: {exc.message}",
                    level=messages.ERROR,
                )
        if succeeded:
            self.message_user(
                request,
                f"Successfully ran '{action}' on {succeeded} rule(s).",
                level=messages.SUCCESS,
            )

    def get_form(
        self,
        request: HttpRequest,
        obj: AbstractRuleEngineRules | None = None,
        change: bool = False,
        **kwargs: Any,
    ) -> type[Any]:
        """
        Return the admin form bound to the active swappable rule model.
        """
        return super().get_form(request, obj=obj, change=change, **kwargs)
