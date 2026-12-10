"""
Concrete adapters for the CRM app.
"""

from core.apps.crm.adapters.base import BaseUserCustomerAdapter
from core.apps.crm.adapters.ocr_log_adapter import CRMOCRServiceLogAdapter
from core.apps.crm.adapters.user_creation_adapter import UserCustomerAdapter

__all__ = [
    "BaseUserCustomerAdapter",
    "CRMOCRServiceLogAdapter",
    "UserCustomerAdapter",
]
