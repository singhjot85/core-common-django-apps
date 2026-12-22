"""
Lifecycle signals for OTP send, delivery, lockout, and unlock operations.
"""

from django.dispatch import Signal

# Signal fired before generating and caching an OTP code.
pre_otp_send = Signal()

# Signal fired after generating and caching an OTP code (before optional delivery).
post_otp_send = Signal()

# Signal fired before invoking the caller-supplied delivery callable.
pre_otp_deliver = Signal()

# Signal fired after delivering an OTP via the caller-supplied callable.
post_otp_deliver = Signal()

# Signal fired before verifying a submitted OTP code against cache.
pre_otp_verify = Signal()

# Signal fired after verifying a submitted OTP code (success, mismatch, or expiry).
post_otp_verify = Signal()

# Signal fired before locking a target after failed attempts exceed the threshold.
pre_otp_lockout = Signal()

# Signal fired after locking a target and issuing an unlock token.
post_otp_lockout = Signal()

# Signal fired before verifying a one-time unlock token and restoring a target.
pre_otp_unlock = Signal()

# Signal fired after unlocking a target record and clearing cached lockout state.
post_otp_unlock = Signal()
