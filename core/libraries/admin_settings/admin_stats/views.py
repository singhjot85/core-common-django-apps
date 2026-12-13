"""
Refresh one authorized admin stat through the current admin site.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from django.core.exceptions import PermissionDenied
from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import redirect
from django.views.decorators.http import require_POST

from .contracts import AdminStatsInput

if TYPE_CHECKING:
    from core.libraries.admin_settings.sites import CoreAdminSite


@require_POST
def refresh_stat(
    request: HttpRequest, key: str, *, site: CoreAdminSite
) -> HttpResponse:
    """Refresh one permitted stat and redirect to the dashboard.

    The admin site checks staff access and CSRF. A missing key returns 404,
    denied access returns 403, and query errors leave the cache untouched.
    """
    if key not in site.get_admin_stat_keys(request):
        raise Http404("Admin stat is unavailable on this site.")

    stat_class = site.admin_stat_registry.get(key)
    if stat_class is None:
        raise Http404("Admin stat is not registered.")

    stat = stat_class(AdminStatsInput(request, site))
    if not stat.has_permission():
        raise PermissionDenied

    stat.get_response(refresh=True)
    return redirect(f"{site.name}:index")
