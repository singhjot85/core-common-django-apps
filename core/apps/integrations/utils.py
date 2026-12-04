"""
Unified dispatch facade utilities for email and SMS integrations.
"""

from core.apps.integrations.email.utils import send_email
from core.apps.integrations.sms.utils import send_sms

__all__ = [
    "send_email",
    "send_sms",
]
