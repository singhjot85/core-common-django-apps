"""
Static and file-based loaders for seeder framework.
"""

from __future__ import annotations

import importlib.util
import json
import logging
import pathlib
import typing

from django.apps import apps
from django.conf import settings

from core.libraries.seeder.exceptions import SeederDataLoaderException
from core.libraries.seeder.loaders.base import BaseFileDataSource

if typing.TYPE_CHECKING:
    from factory.django import DjangoModelFactory

LOGGER = logging.getLogger(__name__)


class FileBasedLoader(BaseFileDataSource):
    """
    File-based data loader resolving JSON records from ``settings.DEV_SETUP_DIR / dir_name``.

    When ``is_fixture=True`` is passed, ``__new__`` returns a ``FileBasedFixtureLoader``
    that scans each installed app's ``fixtures / dir_name`` directory instead.
    """

    loader_type: str = "file_loader"

    def __new__(
        cls,
        dir_name: str,
        load_method: str | None = None,
        is_fixture: bool = False,
    ):
        if is_fixture and cls is FileBasedLoader:
            return super().__new__(FileBasedFixtureLoader)
        return super().__new__(cls)

    def resolve_search_directories(self) -> list[pathlib.Path]:
        """
        Resolve data directory under ``settings.DEV_SETUP_DIR / self.dir_name``.
        """
        dev_setup_dir = getattr(settings, "DEV_SETUP_DIR", None)
        if not dev_setup_dir:
            return []

        resolved = pathlib.Path(dev_setup_dir) / self.dir_name
        return [resolved] if resolved.exists() else []

    def load_files(self, target_path: pathlib.Path) -> list[pathlib.Path]:
        """
        Discover file or directory of files to read.

        If ``target_path`` is a file, returns a single-item list.
        If ``target_path`` is a directory, returns sorted ``*.json`` files.
        """
        if not target_path.exists():
            return []

        if target_path.is_file():
            return [target_path]

        return sorted(target_path.glob("*.json"))

    def load(self, file: pathlib.Path) -> typing.Any:
        """
        Read and parse JSON from the given file.
        """
        return json.loads(file.read_text(encoding="utf-8"))

    def get_data(self) -> list[dict]:
        """
        Retrieve all records as a flat list of dictionaries.
        """
        search_dirs = self.resolve_search_directories()
        if not search_dirs:
            LOGGER.warning(
                "Data path '%s' configured for seeder could not be resolved.",
                self.dir_name,
            )
            return []

        compiled_data: list[dict] = []
        for target_path in search_dirs:
            files = self.load_files(target_path)
            for file in files:
                try:
                    data = self.load(file)
                    validated = self.validate_data(data, file)
                    if validated is None:
                        continue

                    if isinstance(validated, list):
                        compiled_data.extend(validated)
                    elif isinstance(validated, dict):
                        compiled_data.append(validated)
                except Exception as exc:
                    LOGGER.error("Failed to load seeder file: %s", file, exc_info=exc)
                    raise SeederDataLoaderException(self.loader_type, str(exc)) from exc

        return compiled_data


class FileBasedFixtureLoader(FileBasedLoader):
    """
    Fixture data loader scanning ``<app>/fixtures/<dir_name>`` across all installed apps.

    When an installed app overrides a core app via ``settings.APP_OVERRIDE_MAP``,
    also falls back to the overridden core app's ``fixtures/<dir_name>`` directory
    for any JSON filename not already provided by the host app.
    """

    loader_type: str = "file_fixture_loader"

    @staticmethod
    def _resolve_package_dir(target_label_or_path: str) -> pathlib.Path | None:
        candidates = (
            [target_label_or_path]
            if "." in target_label_or_path
            else [
                f"core.apps.{target_label_or_path}",
                f"core.libraries.{target_label_or_path}",
                target_label_or_path,
            ]
        )
        for module_path in candidates:
            try:
                spec = importlib.util.find_spec(module_path)
            except (ModuleNotFoundError, ValueError):
                continue
            if spec and spec.submodule_search_locations:
                return pathlib.Path(next(iter(spec.submodule_search_locations)))
        return None

    def resolve_search_directories(self) -> list[pathlib.Path]:
        """
        Collect existing ``<app_config.path>/fixtures/<dir_name>`` directories,
        plus ``APP_OVERRIDE_MAP`` core fallback directories.
        """
        resolved_paths: list[pathlib.Path] = []
        seen: set[str] = set()
        self._fallback_exclusions: dict[pathlib.Path, set[str]] = {}

        override_map = getattr(settings, "APP_OVERRIDE_MAP", {}) or {}
        reverse_overrides = {host: core for core, host in override_map.items()}

        def _add_dir(candidate: pathlib.Path) -> bool:
            if not candidate.exists():
                return False
            canonical = str(candidate.resolve())
            if canonical in seen:
                return False
            seen.add(canonical)
            resolved_paths.append(candidate)
            return True

        for app_config in apps.get_app_configs():
            host_dir = pathlib.Path(app_config.path) / "fixtures" / self.dir_name
            _add_dir(host_dir)

            core_module = reverse_overrides.get(app_config.name)
            if not core_module:
                continue

            core_pkg_dir = self._resolve_package_dir(core_module)
            if not core_pkg_dir:
                continue

            core_dir = core_pkg_dir / "fixtures" / self.dir_name
            if _add_dir(core_dir) and host_dir.exists():
                self._fallback_exclusions[core_dir] = {
                    f.name for f in super().load_files(host_dir)
                }

        return resolved_paths

    def load_files(self, target_path: pathlib.Path) -> list[pathlib.Path]:
        """
        Return fixture files in ``target_path``, excluding files overridden by a host app.
        """
        files = super().load_files(target_path)
        excluded = getattr(self, "_fallback_exclusions", {}).get(target_path)
        if not excluded:
            return files
        return [f for f in files if f.name not in excluded]


class FactoryBasedLoader(FileBasedLoader):
    """
    Loader integrating factory-boy factories for generating dynamic mock data.
    """

    loader_type: str = "factory_loader"
    factory: type[DjangoModelFactory]

    def __init__(
        self,
        factory: type[DjangoModelFactory],
        dir_name: str,
        load_method: str | None = None,
        is_fixture: bool = False,
    ) -> None:
        self.factory = factory
        super().__init__(
            dir_name=dir_name,
            load_method=load_method,
            is_fixture=is_fixture,
        )
