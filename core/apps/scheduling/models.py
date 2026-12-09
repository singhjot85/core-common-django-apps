"""
Concrete swappable database models for ``core.apps.scheduling``.
"""

from core.apps.scheduling.models_abstract import AbstractPeriodicTaskConfig


class PeriodicTaskConfig(AbstractPeriodicTaskConfig):
    """
    Concrete swappable PeriodicTaskConfig model.
    """

    class Meta(AbstractPeriodicTaskConfig.Meta):
        swappable = "SCHEDULING_PERIODIC_TASK_CONFIG_MODEL"
