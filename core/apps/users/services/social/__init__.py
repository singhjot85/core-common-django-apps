# TODO: Extract social auth services into core/services/social/ with dataclass contracts and log adapters.
from core.apps.users.services.social.base import BaseSocialAuthService
from core.apps.users.services.social.factory import SocialAuthServiceFactory
from core.apps.users.services.social.google import GoogleAuthService

__all__ = [
    "BaseSocialAuthService",
    "GoogleAuthService",
    "SocialAuthServiceFactory",
]
