"""Conftest for seeder tests.

Ensure all seeder modules are imported so __init_subclass__
registers them in the global and fixture registries.
"""

import core.apps.crm.fixtures.seeder  # noqa: F401
import core.libraries.swappable_settings.fixtures.seeders  # noqa: F401
import sample_project.setup.seeders  # noqa: F401
