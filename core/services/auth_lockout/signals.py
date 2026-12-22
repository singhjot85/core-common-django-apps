"""
Lifecycle signals for authentication lockout and unlock operations.
"""

from django.dispatch import Signal

# Signal fired before locking an identity after failed authentication attempts.
pre_auth_lockout = Signal()

# Signal fired after locking an identity and issuing a one-time unlock token.
post_auth_lockout = Signal()

# Signal fired before verifying a one-time unlock token.
pre_auth_unlock = Signal()

# Signal fired after clearing lockout state for an unlocked identity.
post_auth_unlock = Signal()
