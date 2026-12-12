"""
Define the fields shared by core and host admin settings models.
"""

from django.db import models


class AbstractAdminSettings(models.Model):
    """
    Store one set of admin options per content type in the active schema.

    The content type identifies the exact admin model, including proxy models.
    The post_search_enabled field is reserved for future search behavior.
    """

    content_type = models.OneToOneField(
        "contenttypes.ContentType", on_delete=models.CASCADE
    )
    read_only = models.BooleanField(default=False)
    post_search_enabled = models.BooleanField(default=False)

    class Meta:
        """
        Keep these fields abstract so hosts can substitute their own model.
        """

        abstract = True
        verbose_name_plural = "admin settings"

    def __str__(self) -> str:
        """
        Display the model whose admin these settings control.
        """
        return str(self.content_type)
