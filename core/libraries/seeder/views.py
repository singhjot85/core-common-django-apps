"""
Admin views for the seeder library.
"""

from django.contrib.admin import AdminSite
from django.core.exceptions import PermissionDenied
from django.http import HttpRequest
from django.shortcuts import render
from django.template.response import TemplateResponse


def fixture_management(request: HttpRequest, *, site: AdminSite) -> TemplateResponse:
    """
    Render the fixture management page for superusers.

    The admin site wraps this view with its staff access check. Fixture writes
    can overwrite tenant data, so the page itself stays superuser-only until the
    real management controls replace the placeholder.

    Args:
        request: The current admin request.
        site: The admin site that mounted this view; supplies admin context.

    Raises:
        PermissionDenied: When the signed-in staff user is not a superuser.
    """
    if not request.user.is_superuser:
        raise PermissionDenied

    context = {**site.each_context(request), "title": "Fixture Management"}
    return render(request, "seeder/fixture_management.html", context)
