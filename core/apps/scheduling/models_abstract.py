"""
Abstract models for ``core.apps.scheduling``.
"""

from django.conf import settings
from django.db import models
from django.db.models import Q, QuerySet
from django.utils.translation import gettext_lazy as _
from django_tenants.utils import get_public_schema_name

from core.apps.tenants import get_tenant_model
from core.utils.models import BaseModel


class AbstractPeriodicTaskConfig(BaseModel):
    """
    Tenant fan-out configuration attached to a ``django_celery_beat.PeriodicTask``.

    Stored in the public schema alongside ``PeriodicTask``. Controls whether a
    scheduled task runs for all provisioned tenants or a selected subset.
    """

    periodic_task = models.OneToOneField(
        "django_celery_beat.PeriodicTask",
        on_delete=models.CASCADE,
        related_name="tenant_config",
        verbose_name=_("Periodic Task"),
    )
    tenants = models.ManyToManyField(
        settings.TENANTS_TENANT_MODEL,
        blank=True,
        related_name="periodic_task_configs",
        verbose_name=_("Tenants"),
        help_text=_(
            "Explicitly targeted tenants when 'Run for all tenants' is disabled."
        ),
    )
    run_for_all_tenants = models.BooleanField(
        default=False,
        verbose_name=_("Run for all tenants"),
        help_text=_(
            "When enabled, targets every provisioned active tenant and ignores explicit tenant selection."
        ),
    )
    run_in_public = models.BooleanField(
        default=False,
        verbose_name=_("Run in public"),
        help_text=_(
            "When enabled, also targets the public schema. Disabled by default so tenant tasks do not leak into public."
        ),
    )

    class Meta:
        abstract = True
        verbose_name = _("Periodic Task Config")
        verbose_name_plural = _("Periodic Task Configs")

    def __str__(self) -> str:
        target = (
            "all provisioned tenants"
            if self.run_for_all_tenants
            else "selected tenants"
        )
        return f"{self.periodic_task.name} ({target})"

    def get_target_tenants(self) -> QuerySet:
        """
        Return the queryset of eligible provisioned schemas for this schedule.

        - ``run_in_public=False`` (default): excludes the ``public`` schema.
        - ``run_for_all_tenants=True``: returns all provisioned tenants (plus
          ``public`` only when ``run_in_public=True``).
        - ``run_for_all_tenants=False``: returns explicitly selected provisioned
          tenants, plus ``public`` when ``run_in_public=True``.
        """
        Tenant = get_tenant_model()
        public_schema = get_public_schema_name()
        provisioned_qs = Tenant.objects.provisioned()

        if self.run_for_all_tenants:
            if self.run_in_public:
                return provisioned_qs
            return provisioned_qs.exclude(schema_name=public_schema)

        tenant_filter = Q(pk__in=self.tenants.values("pk"))
        if self.run_in_public:
            tenant_filter |= Q(schema_name=public_schema)
        else:
            provisioned_qs = provisioned_qs.exclude(schema_name=public_schema)
        return provisioned_qs.filter(tenant_filter)
