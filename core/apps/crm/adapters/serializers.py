"""
Serializers for CRM adapter payloads.
"""

from core.apps.crm import get_customer_model
from core.utils.serializers import ReadOnlyModelSerializer

Customer = get_customer_model()


class UserCustomerAdapterSerializer(ReadOnlyModelSerializer):
    """
    Read-only serializer for ``Customer`` summary data returned by ``UserCustomerAdapter``.
    """

    class Meta:
        model = Customer
        fields = [
            "id",
            "full_name",
            "customer_type",
            "status",
        ]
