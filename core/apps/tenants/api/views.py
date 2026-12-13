from rest_framework import viewsets
from rest_framework.exceptions import MethodNotAllowed
from rest_framework.permissions import IsAuthenticatedOrReadOnly

from core.apps.tenants import get_tenant_branding_model
from core.apps.tenants.api.serializers import TenantBrandingSerializer

TenantBranding = get_tenant_branding_model()


class TenantBrandingViewSet(viewsets.ReadOnlyModelViewSet):
    """
    Viewset for managing TenantBranding objects.
    """

    queryset = TenantBranding.available_objects.all()
    serializer_class = TenantBrandingSerializer

    permission_classes = [IsAuthenticatedOrReadOnly]

    lookup_field = "tenant__label"
    lookup_url_kwarg = "tenant_name"

    def list(self, request, *args, **kwargs):
        raise MethodNotAllowed("list not allowed on endpoint.")
