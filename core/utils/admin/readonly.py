"""
Forward legacy ReadOnlyAdmin imports to the admin settings library.
"""

from core.libraries.admin_settings.deprecated.readonly import ReadOnlyAdmin

__all__ = ["ReadOnlyAdmin"]
