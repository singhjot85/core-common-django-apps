"""
Admin views for the seeder library.

Provides the superuser-only Fixture Management page for discovering production
fixture and development seed JSON files across installed apps, overridden core
apps, and ``DEV_SETUP_DIR``, and loading selected files into the database.
"""

from __future__ import annotations

import json
import logging
import pathlib
import typing

from django.apps import apps
from django.conf import settings
from django.core.exceptions import PermissionDenied
from django.db import DEFAULT_DB_ALIAS, connection, transaction
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import render
from django.views.decorators.http import require_http_methods

from core.libraries.seeder.exceptions import SeederException
from core.libraries.seeder.loaders.static import FileBasedFixtureLoader
from core.libraries.seeder.management.commands.seed_development_data import (
    auto_discover_seeders,
)
from core.libraries.seeder.management.commands.seed_fixtures import (
    autodiscover_fixtures,
)
from core.libraries.seeder.methods.defaults import (
    GetorCreateObject,
    UpdateOrCreateObject,
)
from core.libraries.seeder.registry import fixture_registry, seeder_registry
from core.libraries.seeder.runner import SeederRunner
from core.utils.checks import is_multi_tenant
from core.utils.database import core_schema_context, get_public_schema_name

if typing.TYPE_CHECKING:
    from django.contrib.admin import AdminSite

    from core.libraries.seeder.seeder import BaseSeeder

LOGGER = logging.getLogger(__name__)


class SourceOption(typing.TypedDict):
    """
    A single selectable file source for a fixture or development data entry.
    """

    id: str
    origin: str
    label: str
    path: pathlib.Path


class DiscoveredFileEntry(typing.TypedDict):
    """
    A discovered JSON fixture or development data file grouped with its sources.
    """

    key: str
    dir_name: str
    filename: str
    display_name: str
    sources: list[SourceOption]


class CatalogItem(typing.TypedDict):
    """
    Server-side validated metadata for a selectable source file.
    """

    path: pathlib.Path
    dir_name: str
    label: str
    display_name: str


# ---------------------------------------------------------------------------
# Discovery helpers
# ---------------------------------------------------------------------------


def _classify_source(file_path: pathlib.Path) -> tuple[str, str]:
    """
    Classify a file path as ``core`` or ``host-repo`` and return its display label.

    Files inside ``settings.CORE_BASE_DIR`` are labeled relative to ``core/``.
    Files inside ``settings.BASE_DIR`` are labeled relative to ``host-repo/``.

    Args:
        file_path (pathlib.Path): Path to the discovered JSON file.

    Returns:
        tuple[str, str]: ``(origin, display_label)`` pair.
    """
    resolved = file_path.resolve()
    core_base = pathlib.Path(settings.CORE_BASE_DIR).resolve()

    if resolved.is_relative_to(core_base):
        rel = resolved.relative_to(core_base).as_posix()
        return "core", f"core/{rel}"

    base_dir = pathlib.Path(settings.BASE_DIR).resolve()
    if resolved.is_relative_to(base_dir):
        rel = resolved.relative_to(base_dir).as_posix()
        return "host-repo", f"host-repo/{rel}"

    return "host-repo", f"host-repo/{resolved.as_posix()}"


def _collect_json_entries(
    scan_dirs: typing.Iterable[pathlib.Path],
) -> list[DiscoveredFileEntry]:
    """
    Scan ``<scan_dir>/<dir_name>/*.json`` across deduplicated directories.

    Groups available source files by ``<dir_name>/<filename>`` so that core
    and host overrides for the same fixture appear under one row.

    Args:
        scan_dirs (typing.Iterable[pathlib.Path]): Root directories to scan.

    Returns:
        list[DiscoveredFileEntry]: Sorted list of discovered file entries.
    """
    entries_by_key: dict[str, DiscoveredFileEntry] = {}
    seen_dirs: set[str] = set()
    seen_files: set[str] = set()

    for root_dir in scan_dirs:
        if not root_dir.exists() or not root_dir.is_dir():
            continue

        canonical_dir = str(root_dir.resolve())
        if canonical_dir in seen_dirs:
            continue
        seen_dirs.add(canonical_dir)

        for sub_dir in sorted(root_dir.iterdir()):
            if not sub_dir.is_dir() or sub_dir.name.startswith((".", "__")):
                continue

            dir_name = sub_dir.name
            for json_file in sorted(sub_dir.glob("*.json")):
                canonical_file = str(json_file.resolve())
                if canonical_file in seen_files:
                    continue
                seen_files.add(canonical_file)

                key = f"{dir_name}/{json_file.name}"
                origin, label = _classify_source(json_file)
                source_id = f"{origin}:{label}"

                if key not in entries_by_key:
                    entries_by_key[key] = {
                        "key": key,
                        "dir_name": dir_name,
                        "filename": json_file.name,
                        "display_name": json_file.stem.replace("_", " ").title(),
                        "sources": [],
                    }

                entries_by_key[key]["sources"].append(
                    {
                        "id": source_id,
                        "origin": origin,
                        "label": label,
                        "path": json_file.resolve(),
                    }
                )

    return [entries_by_key[k] for k in sorted(entries_by_key)]


def discover_fixture_files() -> list[DiscoveredFileEntry]:
    """
    Discover production fixture JSON files across installed and overridden apps.

    Scans ``<app>/fixtures/<dir_name>/*.json`` for every app in
    ``INSTALLED_APPS`` plus the original core packages listed in
    ``settings.APP_OVERRIDE_MAP``.

    Returns:
        list[DiscoveredFileEntry]: Discovered production fixture entries.
    """
    scan_dirs: list[pathlib.Path] = []

    for app_config in apps.get_app_configs():
        scan_dirs.append(pathlib.Path(app_config.path) / "fixtures")

    override_map = getattr(settings, "APP_OVERRIDE_MAP", {}) or {}
    for core_target in override_map:
        core_pkg_dir = FileBasedFixtureLoader._resolve_package_dir(core_target)
        if core_pkg_dir is not None:
            scan_dirs.append(core_pkg_dir / "fixtures")

    return _collect_json_entries(scan_dirs)


def discover_development_files() -> list[DiscoveredFileEntry]:
    """
    Discover development seed JSON files from ``DEV_SETUP_DIR`` and ``setup/``.

    Scans ``settings.DEV_SETUP_DIR`` (if configured), ``<app>/setup/`` for
    installed apps, and ``<CORE_BASE_DIR>/setup/``.

    Returns:
        list[DiscoveredFileEntry]: Discovered development data entries.
    """
    scan_dirs: list[pathlib.Path] = []

    dev_setup_dir = getattr(settings, "DEV_SETUP_DIR", None)
    if dev_setup_dir:
        scan_dirs.append(pathlib.Path(dev_setup_dir))

    for app_config in apps.get_app_configs():
        scan_dirs.append(pathlib.Path(app_config.path) / "setup")

    scan_dirs.append(pathlib.Path(settings.CORE_BASE_DIR) / "setup")

    return _collect_json_entries(scan_dirs)


def _build_catalog(
    *, include_development: bool
) -> dict[str, dict[str, dict[str, CatalogItem]]]:
    """
    Build a server-side lookup mapping for validating POST load selections.

    Args:
        include_development (bool): Whether to include development data files.

    Returns:
        dict[str, dict[str, dict[str, CatalogItem]]]: Mapping of
        ``{category: {key: {source_id: CatalogItem}}}``.
    """
    catalog: dict[str, dict[str, dict[str, CatalogItem]]] = {
        "fixture": {},
        "development": {},
    }

    for entry in discover_fixture_files():
        catalog["fixture"][entry["key"]] = {
            src["id"]: {
                "path": src["path"],
                "dir_name": entry["dir_name"],
                "label": src["label"],
                "display_name": entry["display_name"],
            }
            for src in entry["sources"]
        }

    if include_development:
        for entry in discover_development_files():
            catalog["development"][entry["key"]] = {
                src["id"]: {
                    "path": src["path"],
                    "dir_name": entry["dir_name"],
                    "label": src["label"],
                    "display_name": entry["display_name"],
                }
                for src in entry["sources"]
            }

    return catalog


# ---------------------------------------------------------------------------
# Seeder resolution and loading helpers
# ---------------------------------------------------------------------------


def _find_seeders_for_dir(category: str, dir_name: str) -> list[type[BaseSeeder]]:
    """
    Discover and return registered root seeders whose loader ``dir_name`` matches.

    Args:
        category (str): Either ``"fixture"`` or ``"development"``.
        dir_name (str): Target subdirectory name under ``fixtures/`` or ``setup/``.

    Returns:
        list[type[BaseSeeder]]: Matching root seeder classes.
    """
    if category == "fixture":
        autodiscover_fixtures()
        candidates = fixture_registry.values
    else:
        auto_discover_seeders()
        candidates = [
            s for s in seeder_registry.values if not getattr(s, "is_fixture", False)
        ]

    return [
        seeder_cls
        for seeder_cls in candidates
        if getattr(seeder_cls, "is_root", True)
        and getattr(getattr(seeder_cls, "loader", None), "dir_name", None) == dir_name
    ]


def _resolve_target_schemas(
    seeder_cls: type[BaseSeeder],
    runner: SeederRunner,
    site: AdminSite,
) -> list[str]:
    """
    Determine the database schema(s) in which ``seeder_cls`` should execute.

    On a tenant-scoped admin site (``private_admin``) running inside a non-public
    schema, tenant-scoped seeders target only the active tenant schema.

    Args:
        seeder_cls (type[BaseSeeder]): Seeder class being executed.
        runner (SeederRunner): Runner providing active tenant schema lookup.
        site (AdminSite): Admin site handling the current request.

    Returns:
        list[str]: Ordered schema names where the seeder should run.
    """
    public_schema = get_public_schema_name()
    public_type = getattr(settings, "TENANT_TYPE_PUBLIC", "public")
    org_type = getattr(settings, "TENANT_TYPE_ORGANIZATION", "organization")

    if not is_multi_tenant():
        return [public_schema]

    active_schema = connection.schema_name
    is_tenant_site = site.name == "private_admin" and active_schema != public_schema

    explicit_schemas = getattr(seeder_cls, "schemas", None)
    if explicit_schemas:
        raw_schemas = (
            [explicit_schemas]
            if isinstance(explicit_schemas, str)
            else list(explicit_schemas)
        )
        resolved: list[str] = []
        for sch in raw_schemas:
            if sch == org_type:
                resolved.extend(
                    [active_schema] if is_tenant_site else runner.get_tenant_schemas()
                )
            elif sch == public_type:
                resolved.append(public_schema)
            else:
                resolved.append(sch)
        return resolved

    explicit_schema = getattr(seeder_cls, "schema_name", None)
    if explicit_schema:
        return [explicit_schema]

    if getattr(seeder_cls, "tenant_type", None) == public_type:
        return [public_schema]

    if is_tenant_site:
        return [active_schema]

    return runner.get_tenant_schemas()


def _load_item(
    *,
    category: str,
    dir_name: str,
    file_path: pathlib.Path,
    site: AdminSite,
) -> int:
    """
    Load ``file_path`` through all matching registered seeders inside an atomic
    transaction.

    Side effects:
        - Inserts or updates database records in the resolved target schema(s).

    Args:
        category (str): Either ``"fixture"`` or ``"development"``.
        dir_name (str): Subdirectory name used to match registered seeders.
        file_path (pathlib.Path): Validated path to the JSON file to load.
        site (AdminSite): Admin site handling the current request.

    Returns:
        int: Total number of model instances seeded.

    Raises:
        SeederException:
        - No registered seeder matches ``dir_name``.
        - JSON parsing, validation, or model persistence fails.
    """
    matching_seeders = _find_seeders_for_dir(category, dir_name)
    if not matching_seeders:
        raise SeederException(
            dir_name, f"No registered seeder found for directory '{dir_name}'."
        )

    registry = fixture_registry if category == "fixture" else seeder_registry
    runner = SeederRunner(seeder_registry=registry)
    total_seeded = 0

    with transaction.atomic(using=DEFAULT_DB_ALIAS):
        for seeder_cls in matching_seeders:
            loader = seeder_cls.loader
            raw_data = loader.load(file_path)
            validated = loader.validate_data(raw_data, file_path)
            if validated is None:
                continue

            for schema_name in _resolve_target_schemas(seeder_cls, runner, site):
                with core_schema_context(schema_name):
                    seeder = seeder_cls()
                    # Explicit UI loads should overwrite existing records with the chosen source.
                    if type(seeder.method) is GetorCreateObject:
                        seeder.method = UpdateOrCreateObject(
                            model=seeder.method.model,
                            lookup_fields=seeder.method.lookup_fields,
                            default_fields=seeder.method.default_fields,
                            related_seeder_map=seeder.method.related_seeder_map,
                        )
                    instances = seeder.run(data=validated)
                    total_seeded += len(instances)

    return total_seeded


def _handle_load_post(request: HttpRequest, *, site: AdminSite) -> JsonResponse:
    """
    Validate and execute a JSON POST request to load selected fixture or
    development data files.

    Side effects:
        - Writes seeded database records via ``_load_item``.
        - Logs each loaded file at INFO level and failures at ERROR level.

    Args:
        request (HttpRequest): Incoming POST request with JSON ``{"items": [...]}``.
        site (AdminSite): Admin site handling the current request.

    Returns:
        JsonResponse: ``200`` with ``status="ok"``, ``loaded`` list, and ``message``;
        ``400`` on invalid payload/selection or seeder error; ``403`` if
        development loading is requested when ``DEBUG`` is False.
    """
    try:
        payload = json.loads(request.body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return JsonResponse(
            {"status": "error", "message": "Invalid JSON request body."},
            status=400,
        )

    items = payload.get("items") if isinstance(payload, dict) else None
    if not isinstance(items, list) or not items:
        return JsonResponse(
            {"status": "error", "message": "Select at least one file to load."},
            status=400,
        )

    include_dev = bool(settings.DEBUG)
    catalog = _build_catalog(include_development=include_dev)
    resolved_items: list[dict[str, typing.Any]] = []

    for item in items:
        if not isinstance(item, dict):
            return JsonResponse(
                {"status": "error", "message": "Invalid item format."},
                status=400,
            )

        category = item.get("category")
        key = item.get("key")
        source = item.get("source")

        if category == "development" and not include_dev:
            return JsonResponse(
                {
                    "status": "error",
                    "message": "Development data loading is disabled.",
                },
                status=403,
            )

        entry = catalog.get(category, {}).get(key, {}).get(source)
        if entry is None:
            return JsonResponse(
                {
                    "status": "error",
                    "message": f"Invalid file or source selection: {key}",
                },
                status=400,
            )

        resolved_items.append({"category": category, "key": key, **entry})

    loaded: list[dict[str, typing.Any]] = []
    try:
        for entry in resolved_items:
            count = _load_item(
                category=entry["category"],
                dir_name=entry["dir_name"],
                file_path=entry["path"],
                site=site,
            )
            LOGGER.info(
                "Loaded %s '%s' from '%s' (%d record(s)) by user_id=%s in schema='%s'",
                entry["category"],
                entry["key"],
                entry["label"],
                count,
                request.user.pk,
                connection.schema_name,
            )
            loaded.append(
                {
                    "key": entry["key"],
                    "source": entry["label"],
                    "records": count,
                }
            )
    except SeederException as exc:
        LOGGER.error("Fixture load failed: %s", exc, exc_info=exc)
        return JsonResponse(
            {"status": "error", "message": str(exc)},
            status=400,
        )

    if len(loaded) == 1:
        item = loaded[0]
        message = (
            f"Loaded {item['key']} from {item['source']} ({item['records']} record(s))."
        )
    else:
        total_records = sum(item["records"] for item in loaded)
        message = (
            f"Loaded {len(loaded)} selected file(s) ({total_records} record(s) total)."
        )

    return JsonResponse({"status": "ok", "loaded": loaded, "message": message})


# ---------------------------------------------------------------------------
# Admin view
# ---------------------------------------------------------------------------


@require_http_methods(["GET", "POST"])
def fixture_management(request: HttpRequest, *, site: AdminSite) -> HttpResponse:
    """
    Render or execute the superuser-only fixture management page.

    GET scans installed apps and ``APP_OVERRIDE_MAP`` targets for production
    fixtures, plus ``DEV_SETUP_DIR`` and ``setup/`` directories for development
    data when ``settings.DEBUG`` is True. POST loads the selected files from
    their chosen sources.

    Args:
        request (HttpRequest): Current Django admin request.
        site (AdminSite): Admin site that mounted this view.

    Returns:
        HttpResponse: Rendered HTML page on GET, or JSON result on POST.

    Raises:
        PermissionDenied:
        - The signed-in user is not a superuser.
    """
    if not request.user.is_superuser:
        raise PermissionDenied

    if request.method == "POST":
        return _handle_load_post(request, site=site)

    fixture_files = discover_fixture_files()
    development_files = discover_development_files() if settings.DEBUG else []

    context = {
        **site.each_context(request),
        "title": "Fixture Management",
        "fixture_files": fixture_files,
        "development_files": development_files,
        "show_development_section": bool(settings.DEBUG),
    }
    return render(request, "seeder/fixture_management.html", context)
