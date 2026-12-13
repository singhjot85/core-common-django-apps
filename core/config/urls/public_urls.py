"""
Public-schema URL configuration for the core framework.

Routes:
    - Root URL: ``""`` via ``settings.ROOT_URL_PATH``
    - OpenAPI / Docs: ``settings.DOCS_PATH_NAME`` via ``settings.DOCS_PATH``
    - Django Admin: ``/admin/`` (public_admin_site)
    - Public APIs: ``settings.API_PATH_NAME`` (``settings.API_PUBLIC_PATH``) and
      ``settings.API_PROTECTED_PATH_NAME`` (``settings.API_PROTECTED_PUBLIC_PATH``)
    - UI / Template Endpoints: ``settings.TEMPLATE_PATH_NAME`` via ``settings.TEMPLATE_URLS``
      when ``settings.ENABLE_PROJECT_TEMPLATES`` is True
"""

from django.conf import settings
from django.conf.urls.static import static
from django.urls import include, path

from core.libraries.admin_settings.sites import public_admin_site
from core.utils.urls import resolve_root_view

urlpatterns = [
    path("", resolve_root_view(settings.ROOT_URL_PATH), name="ui-root"),
    path(settings.DOCS_PATH_NAME, include(settings.DOCS_PATH)),
    path("admin/", public_admin_site.urls),
    # TODO: research protected api's and implement them
    path(settings.API_PROTECTED_PATH_NAME, include(settings.API_PROTECTED_PUBLIC_PATH)),
    path(settings.API_PATH_NAME, include(settings.API_PUBLIC_PATH)),
]

if settings.ENABLE_PROJECT_TEMPLATES:
    urlpatterns.append(
        path(settings.TEMPLATE_PATH_NAME, include(settings.TEMPLATE_URLS))
    )

if settings.DEBUG and settings.SERVE_MEDIA_IN_DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
