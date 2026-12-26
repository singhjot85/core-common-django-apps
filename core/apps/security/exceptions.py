"""
Typed exceptions raised by the core security framework.

All cryptographic and key-lifecycle failures fail closed.
"""


class SecurityError(Exception):
    """
    Base exception for all security and encryption errors.
    """


class KeyProviderError(SecurityError):
    """
    Raised when a key provider cannot resolve, wrap, or unwrap a DEK.
    """


class KeyNotFoundError(SecurityError):
    """
    Raised when a requested SecurityKey does not exist in the active schema.
    """


class KeyNotActiveError(SecurityError):
    """
    Raised when encryption is attempted with a non-ACTIVE key.
    """


class KeyRevokedError(SecurityError):
    """
    Raised when a REVOKED key is used for encryption or decryption.
    """


class InvalidKeyTransitionError(SecurityError):
    """
    Raised when a SecurityKey lifecycle state transition violates the FSM.
    """


class KeyRevocationBlockedError(SecurityError):
    """
    Raised when finalizing revocation while live rows still reference the key.
    """


class EncryptionError(SecurityError):
    """
    Raised when encryption fails due to invalid algorithm, key, or payload.
    """


class DecryptionError(SecurityError):
    """
    Raised when decryption fails due to wrong key, tampering, or bad envelope.
    """


class UnsupportedAlgorithmError(SecurityError):
    """
    Raised when an unsupported encryption algorithm identifier is encountered.
    """


class UnsupportedWriteOperationError(SecurityError):
    """
    Raised when a bulk ORM write would bypass model-level field encryption.
    """
