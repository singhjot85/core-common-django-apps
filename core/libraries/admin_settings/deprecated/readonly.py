"""
Provide the deprecated read-only admin class for existing host imports.
"""

from django.contrib import admin
from django.db import models
from django.http import HttpRequest


class ReadOnlyAdmin(admin.ModelAdmin):
    """
    Deny add and change permissions for legacy admin integrations.
    """

    def get_readonly_fields(
        self, request: HttpRequest, obj: models.Model | None = None
    ) -> list[str]:
        """
        Return every concrete model field as read-only.
        """
        return [field.name for field in self.model._meta.fields]

    def has_add_permission(self, request: HttpRequest) -> bool:
        """
        Deny creation from the model admin.
        """
        return False

    def has_change_permission(
        self, request: HttpRequest, obj: models.Model | None = None
    ) -> bool:
        """
        Deny edits from the object admin.
        """
        return False
