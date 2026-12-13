"""
Execute registered quick actions through one admin-protected endpoint.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.http import Http404, HttpRequest, JsonResponse
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_http_methods

from core.libraries.admin_settings.quick_actions.contracts import (
    ActionSubType,
    GetActionRequest,
    GetActionResponse,
    PostActionRequest,
    PostActionResponse,
    QuickActionError,
)

if TYPE_CHECKING:
    from core.libraries.admin_settings.sites import CoreAdminSite


def _read_envelope(request: HttpRequest) -> dict[str, Any]:
    """
    Read the same action envelope from GET parameters or a POST JSON body.
    """
    try:
        if request.method == "GET":
            envelope = {
                "action_key": request.GET["action_key"],
                "action_type": request.GET["action_type"],
                "action_sub_type": request.GET["action_sub_type"],
                "data": json.loads(request.GET["data"]),
            }
        else:
            envelope = json.loads(request.body)
    except (KeyError, ValueError, UnicodeDecodeError) as exc:
        raise QuickActionError("Invalid quick action request.") from exc
    if not isinstance(envelope, dict) or not isinstance(envelope.get("data"), dict):
        raise QuickActionError("Invalid quick action request.")
    return envelope


@require_http_methods(["GET", "POST"])
def execute_action(
    request: HttpRequest, key: str, *, site: CoreAdminSite
) -> JsonResponse:
    """
    Resolve one selected action, check permission, and call its method hook.

    The admin site wraps this view with staff access and CSRF checks. Expected
    hook errors become JSON and, for POST, an admin message on the next page.
    """
    if key not in site.get_quick_action_keys(request):
        raise Http404("Quick action is unavailable on this site.")

    action_class = site.quick_action_registry.get(key)
    if action_class is None:
        raise Http404("Quick action not found.")

    action = action_class()
    if not action.has_permission(request, site):
        raise PermissionDenied

    try:
        envelope = _read_envelope(request)
        if (
            envelope.get("action_key") != key
            or envelope.get("action_type") != request.method
            or envelope.get("action_sub_type") != action.action_sub_type.value
        ):
            raise QuickActionError("Quick action request does not match its URL.")

        if request.method == "GET":
            if action.action_sub_type != ActionSubType.SEARCH_BAR:
                return JsonResponse(
                    {"error": "This action does not support GET."}, status=405
                )
            result = action.get(
                GetActionRequest(
                    key, action.action_sub_type, envelope["data"], request, site
                )
            )
            if not isinstance(result, GetActionResponse):
                raise TypeError("GET hooks must return GetActionResponse.")
        else:
            if (
                action.requires_confirmation
                and envelope["data"].get("confirmed") is not True
            ):
                raise QuickActionError("Confirm this action first.")
            result = action.post(
                PostActionRequest(
                    key, action.action_sub_type, envelope["data"], request, site
                )
            )
            if not isinstance(result, PostActionResponse):
                raise TypeError("POST hooks must return PostActionResponse.")
            if result.redirect_url and not url_has_allowed_host_and_scheme(
                result.redirect_url,
                allowed_hosts={request.get_host()},
                require_https=request.is_secure(),
            ):
                raise ValueError(
                    "Quick action redirects must stay on the current host."
                )
            if result.message:
                messages.success(request, result.message)
    except QuickActionError as exc:
        if request.method == "POST":
            messages.error(request, str(exc))
        return JsonResponse({"error": str(exc)}, status=400)

    return JsonResponse(
        {
            "action_key": key,
            "action_type": request.method,
            "action_sub_type": action.action_sub_type.value,
            "data": result.data,
            "message": result.message,
            "redirect_url": result.redirect_url if request.method == "POST" else None,
        }
    )
