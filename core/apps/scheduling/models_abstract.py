"""
Abstract models for ``core.apps.scheduling``.
"""

from django.conf import settings
from django.db import models
from django.db.models import QuerySet
from django.utils.translation import gettext_lazy as _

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
        Return the queryset of eligible provisioned tenants for this schedule.

        When ``run_for_all_tenants`` is True, returns all provisioned tenants
        and ignores explicit ``tenants`` membership. Otherwise, returns only
        explicitly selected tenants that are currently provisioned.
        """
        Tenant = get_tenant_model()
        provisioned_qs = Tenant.objects.provisioned()
        if self.run_for_all_tenants:
            return provisioned_qs
        return provisioned_qs.filter(pk__in=self.tenants.values("pk"))
