"""
Concrete swappable model for the core security framework.
"""

from core.apps.security import models_abstract


class SecurityKey(models_abstract.AbstractSecurityKey):
    """
    Concrete swappable model storing a schema-local wrapped Data Encryption Key.
    """

    class Meta(models_abstract.AbstractSecurityKey.Meta):
        swappable = "SECURITY_SECURITY_KEY_MODEL"
