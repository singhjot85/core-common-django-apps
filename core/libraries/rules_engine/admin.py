"""
Django Admin registration for ``core.libraries.rules_engine``.

Uses ``CoreAdminBase`` so per-model read-only policy, encrypted-field mixins,
and JSON widgets apply consistently across the project.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from django.contrib import admin, messages
from django.urls import URLPattern, path, reverse
from django.utils.html import format_html

from core.libraries.admin_settings.sites import private_admin_site
from core.libraries.rules_engine import get_rule_model
from core.libraries.rules_engine.admin_views import (
    build_capabilities,
    dry_run_candidate_view,
    metadata_view,
    rule_clone_view,
    rule_create_view,
    rule_detail_view,
    rule_dry_run_view,
    rule_publish_view,
    rule_retire_view,
    rule_save_view,
    rule_validate_candidate_view,
    rule_validate_view,
    rules_list_view,
    workbench_view,
)
from core.libraries.rules_engine.authoring import RuleAuthoringService
from core.libraries.rules_engine.core.exceptions import RuleEngineError
from core.libraries.rules_engine.forms import RuleEngineRulesAdminForm
from core.libraries.rules_engine.models_abstract import (
    IMMUTABLE_CONTENT_FIELDS,
    RuleStatus,
)
from core.utils.admin.base import CoreAdminBase

if TYPE_CHECKING:
    from django.db.models import QuerySet
    from django.http import HttpRequest, HttpResponse

    from core.libraries.rules_engine.models_abstract import AbstractRuleEngineRules

RuleModel = get_rule_model()


@admin.register(RuleModel, site=private_admin_site)
class RuleEngineRulesAdmin(CoreAdminBase):
    """
    Maintenance admin for tenant-scoped versioned rules.

    Published and retired rows expose read-only content fields and can only
    transition via permission-checked lifecycle actions.
    """

    form = RuleEngineRulesAdminForm
    change_list_template = "admin/rules_engine/change_list.html"
    change_form_template = "admin/rules_engine/change_form.html"
    list_display = (
        "name",
        "version",
        "status",
        "is_removed",
        "modified",
        "workbench_link",
    )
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

    def _admin_url_name(self, suffix: str) -> str:
        """
        Return the admin URL name prefix for this model's workbench routes.
        """
        return f"{self.opts.app_label}_{self.opts.model_name}_{suffix}"

    def _workbench_url(self, rule_id: str | None = None) -> str:
        """
        Build the workbench URL, optionally focused on ``rule_id``.
        """
        base = reverse(f"{self.admin_site.name}:{self._admin_url_name('workbench')}")
        if rule_id:
            return f"{base}?rule_id={rule_id}"
        return base

    @admin.display(description="Workbench")
    def workbench_link(self, obj: AbstractRuleEngineRules) -> str:
        """
        Render a per-row link opening this rule version in the workbench.
        """
        return format_html(
            '<a class="button" href="{}">Open</a>',
            self._workbench_url(str(obj.pk)),
        )

    def get_urls(self) -> list[URLPattern]:
        """
        Mount authenticated, CSRF-protected workbench page and JSON endpoints.
        """
        custom: list[URLPattern] = [
            path(
                "workbench/",
                self.admin_site.admin_view(self._wrap_view(workbench_view)),
                name=self._admin_url_name("workbench"),
            ),
            path(
                "workbench/api/metadata/",
                self.admin_site.admin_view(self._wrap_view(metadata_view)),
                name=self._admin_url_name("workbench_metadata"),
            ),
            path(
                "workbench/api/rules/",
                self.admin_site.admin_view(self._wrap_view(rules_list_view)),
                name=self._admin_url_name("workbench_rules"),
            ),
            path(
                "workbench/api/rules/create/",
                self.admin_site.admin_view(self._wrap_view(rule_create_view)),
                name=self._admin_url_name("workbench_rule_create"),
            ),
            path(
                "workbench/api/rules/validate-candidate/",
                self.admin_site.admin_view(
                    self._wrap_view(rule_validate_candidate_view)
                ),
                name=self._admin_url_name("workbench_validate_candidate"),
            ),
            path(
                "workbench/api/dry-run/",
                self.admin_site.admin_view(self._wrap_view(dry_run_candidate_view)),
                name=self._admin_url_name("workbench_dry_run_candidate"),
            ),
            path(
                "workbench/api/rules/<uuid:rule_id>/",
                self.admin_site.admin_view(self._wrap_view(rule_detail_view)),
                name=self._admin_url_name("workbench_rule_detail"),
            ),
            path(
                "workbench/api/rules/<uuid:rule_id>/clone/",
                self.admin_site.admin_view(self._wrap_view(rule_clone_view)),
                name=self._admin_url_name("workbench_rule_clone"),
            ),
            path(
                "workbench/api/rules/<uuid:rule_id>/save/",
                self.admin_site.admin_view(self._wrap_view(rule_save_view)),
                name=self._admin_url_name("workbench_rule_save"),
            ),
            path(
                "workbench/api/rules/<uuid:rule_id>/validate/",
                self.admin_site.admin_view(self._wrap_view(rule_validate_view)),
                name=self._admin_url_name("workbench_rule_validate"),
            ),
            path(
                "workbench/api/rules/<uuid:rule_id>/publish/",
                self.admin_site.admin_view(self._wrap_view(rule_publish_view)),
                name=self._admin_url_name("workbench_rule_publish"),
            ),
            path(
                "workbench/api/rules/<uuid:rule_id>/retire/",
                self.admin_site.admin_view(self._wrap_view(rule_retire_view)),
                name=self._admin_url_name("workbench_rule_retire"),
            ),
            path(
                "workbench/api/rules/<uuid:rule_id>/dry-run/",
                self.admin_site.admin_view(self._wrap_view(rule_dry_run_view)),
                name=self._admin_url_name("workbench_rule_dry_run"),
            ),
        ]
        return [*custom, *super().get_urls()]

    def _wrap_view(self, view_func: Any) -> Any:
        """
        Bind ``self`` as ``model_admin`` while keeping Django view decorators intact.
        """

        def _inner(request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
            return view_func(request, self, *args, **kwargs)

        return _inner

    def changelist_view(
        self,
        request: HttpRequest,
        extra_context: dict[str, Any] | None = None,
    ) -> HttpResponse:
        """
        Add the workbench entry URL and user capability flags to the changelist.
        """
        ctx = dict(extra_context or {})
        ctx["workbench_url"] = self._workbench_url()
        ctx["rule_capabilities"] = build_capabilities(request.user)
        return super().changelist_view(request, extra_context=ctx)

    def change_view(
        self,
        request: HttpRequest,
        object_id: str,
        form_url: str = "",
        extra_context: dict[str, Any] | None = None,
    ) -> HttpResponse:
        """
        Add the focused workbench URL and capability flags to the change form.
        """
        ctx = dict(extra_context or {})
        ctx["workbench_url"] = self._workbench_url(object_id)
        ctx["rule_capabilities"] = build_capabilities(request.user)
        return super().change_view(
            request, object_id, form_url=form_url, extra_context=ctx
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
