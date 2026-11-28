"""
Core application and dependency resolver.

Performs bundle expansion, app overrides, deduplication, and stable topological
dependency sorting for Django and django-tenants app configurations.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any, Iterable

from .bundles import CORE_APP_BUNDLES
from .dependencies import CORE_APP_DEPENDENCIES
from .exceptions import (
    AppBundleNotFoundError,
    AppDependencyCycleError,
    AppResolverError,
)

LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True)
class AppResolverResult:
    """
    Result container for resolved application lists.

    Can be accessed via attributes or unpacked as a 3-tuple:
    ``installed_apps, shared_apps, tenant_apps = resolve_apps(...)``
    """

    installed_apps: list[str]
    shared_apps: list[str]
    tenant_apps: list[str]

    def __iter__(self):
        return iter((self.installed_apps, self.shared_apps, self.tenant_apps))

    def as_dict(self) -> dict[str, list[str]]:
        return {
            "installed_apps": self.installed_apps,
            "shared_apps": self.shared_apps,
            "tenant_apps": self.tenant_apps,
        }


class AppResolver:
    """
    Resolves Django app lists with bundle expansion, override mapping, and stable topological sorting.
    """

    def __init__(
        self,
        override_map: dict[str, str] | None = None,
        bundles: dict[str, list[str]] | None = None,
        dependencies: dict[str, list[str]] | None = None,
    ) -> None:
        """
        Initialize the resolver with optional custom overrides, bundles, and dependencies.

        Args:
            override_map: Map of ``{"target_label_or_path": "replacement_app_path"}``.
            bundles: Map of bundle name to list of app specifications. Defaults to ``CORE_APP_BUNDLES``.
            dependencies: Dependency graph mapping app to required prerequisite apps.
                Defaults to ``CORE_APP_DEPENDENCIES``.
        """
        self.override_map: dict[str, str] = dict(override_map or {})
        self.bundles: dict[str, list[str]] = (
            dict(bundles) if bundles is not None else dict(CORE_APP_BUNDLES)
        )
        self.dependencies: dict[str, list[str]] = (
            dict(dependencies)
            if dependencies is not None
            else dict(CORE_APP_DEPENDENCIES)
        )

    def _matches_target(self, app_name: str, target: str) -> bool:
        """Check if an app name matches a target specification."""
        if app_name == target:
            return True
        if app_name.endswith(f".{target}"):
            return True
        return app_name.split(".")[-1] == target

    def _apply_overrides(
        self,
        app_name: str,
        local_overrides: dict[str, str],
    ) -> str:
        """Apply global and local overrides to a single app name."""
        all_overrides = {**self.override_map, **local_overrides}
        for target, replacement in all_overrides.items():
            if self._matches_target(app_name, target):
                return replacement
        return app_name

    def _unpack_and_override(
        self,
        specs: Iterable[Any],
        local_overrides: dict[str, str],
        active_bundle_stack: set[str] | None = None,
    ) -> list[str]:
        """
        Unpack bundles, process override tuples, and apply override mappings.

        Args:
            specs: Iterable of app specifications (string app name, bundle name, or override tuple).
            local_overrides: Dict of local override tuples collected during resolution.
            active_bundle_stack: Set tracking nested bundle unpacking to prevent cycles.

        Returns:
            List of unpacked app names with overrides applied.
        """
        if active_bundle_stack is None:
            active_bundle_stack = set()

        unpacked: list[str] = []

        for spec in specs:
            if isinstance(spec, (tuple, list)):
                if len(spec) != 2:
                    raise AppResolverError(
                        f"Override tuple must have length 2 (target, replacement), got: {spec}"
                    )
                target, replacement = str(spec[0]), str(spec[1])
                local_overrides[target] = replacement

                # If target is already in unpacked list, replace it in-place
                replaced = False
                for i, existing in enumerate(unpacked):
                    if self._matches_target(existing, target):
                        unpacked[i] = replacement
                        replaced = True

                # If target was not already in unpacked list, append replacement
                if not replaced and replacement not in unpacked:
                    unpacked.append(replacement)

            elif isinstance(spec, str):
                # Bundle expansion
                if spec.startswith("$bundle_") or spec in self.bundles:
                    bundle_key = (
                        spec
                        if spec in self.bundles
                        else f"$bundle_{spec.removeprefix('$bundle_')}"
                    )
                    if bundle_key not in self.bundles:
                        raise AppBundleNotFoundError(
                            f"Unknown app bundle: '{spec}'. Available bundles: {list(self.bundles.keys())}"
                        )
                    if bundle_key in active_bundle_stack:
                        raise AppDependencyCycleError(
                            f"Circular bundle reference detected: {' -> '.join(active_bundle_stack)} -> {bundle_key}"
                        )
                    active_bundle_stack.add(bundle_key)
                    nested_items = self._unpack_and_override(
                        self.bundles[bundle_key], local_overrides, active_bundle_stack
                    )
                    active_bundle_stack.remove(bundle_key)

                    for item in nested_items:
                        if item not in unpacked:
                            unpacked.append(item)
                else:
                    # Regular app name
                    app_name = self._apply_overrides(spec, local_overrides)
                    if app_name not in unpacked:
                        unpacked.append(app_name)
            else:
                raise AppResolverError(
                    f"Invalid app specification type: {type(spec)}. Expected str or (target, replacement) tuple."
                )

        # Final pass over unpacked list to apply any overrides defined later in the list
        result: list[str] = []
        for app in unpacked:
            final_app = self._apply_overrides(app, local_overrides)
            if final_app not in result:
                result.append(final_app)

        return result

    def _build_effective_dependencies(
        self,
        local_overrides: dict[str, str],
    ) -> dict[str, set[str]]:
        """
        Build dependency graph remapping prerequisites for overridden apps.
        """
        all_overrides = {**self.override_map, **local_overrides}
        remapped_deps: dict[str, set[str]] = {}

        for app, prerequisites in self.dependencies.items():
            # Remap app key if overridden
            effective_app = self._apply_overrides(app, all_overrides)
            if effective_app not in remapped_deps:
                remapped_deps[effective_app] = set()

            for prereq in prerequisites:
                effective_prereq = self._apply_overrides(prereq, all_overrides)
                remapped_deps[effective_app].add(effective_prereq)

        return remapped_deps

    def _topological_sort(
        self,
        apps: list[str],
        effective_deps: dict[str, set[str]],
    ) -> list[str]:
        """
        Perform stable topological sort preserving relative definition order.
        """
        if not apps:
            return []

        # Deduplicate while preserving order
        unique_nodes = list(dict.fromkeys(apps))
        node_set = set(unique_nodes)
        node_indices = {node: i for i, node in enumerate(unique_nodes)}

        # Build in-degrees and dependents restricted to nodes present in this list
        in_degree: dict[str, int] = {node: 0 for node in unique_nodes}
        dependents: dict[str, list[str]] = {node: [] for node in unique_nodes}

        for node in unique_nodes:
            # Check prerequisites for node
            prereqs = effective_deps.get(node, set())
            for prereq in prereqs:
                # Match either exact name or target suffix match in node_set
                matching_in_nodes = [
                    n
                    for n in node_set
                    if n == prereq or self._matches_target(n, prereq)
                ]
                for matched_prereq in matching_in_nodes:
                    if matched_prereq != node:
                        in_degree[node] += 1
                        dependents[matched_prereq].append(node)

        # Kahn's algorithm selecting earliest original index among in_degree == 0
        sorted_result: list[str] = []
        ready = [node for node in unique_nodes if in_degree[node] == 0]
        # Keep ready sorted by original relative definition order
        ready.sort(key=lambda n: node_indices[n])

        while ready:
            current = ready.pop(0)
            sorted_result.append(current)

            for dep in dependents[current]:
                in_degree[dep] -= 1
                if in_degree[dep] == 0:
                    ready.append(dep)
                    ready.sort(key=lambda n: node_indices[n])

        if len(sorted_result) != len(unique_nodes):
            remaining = [node for node in unique_nodes if node not in sorted_result]
            raise AppDependencyCycleError(
                f"Circular dependency detected among applications: {remaining}"
            )

        return sorted_result

    def resolve_list(self, specs: Iterable[Any]) -> list[str]:
        """
        Resolve a single list of app specifications into an ordered list of app strings.

        Args:
            specs: Iterable of app strings, bundle names, or override tuples.

        Returns:
            Resolved, deduplicated, and topologically sorted list of app strings.
        """
        local_overrides: dict[str, str] = {}
        unpacked = self._unpack_and_override(specs, local_overrides)
        effective_deps = self._build_effective_dependencies(local_overrides)
        return self._topological_sort(unpacked, effective_deps)

    def resolve(
        self,
        project_apps: Iterable[Any] | None = None,
        public_apps: Iterable[Any] | None = None,
        tenant_apps: Iterable[Any] | None = None,
    ) -> AppResolverResult:
        """
        Resolve INSTALLED_APPS, SHARED_APPS, and TENANT_APPS with overrides and dependencies.

        Args:
            project_apps: Project application specifications.
            public_apps: Public schema application specifications (SHARED_APPS).
            tenant_apps: Tenant schema application specifications (TENANT_APPS).

        Returns:
            AppResolverResult containing installed_apps, shared_apps, and tenant_apps.
        """
        local_overrides: dict[str, str] = {}

        # Unpack each list
        unpacked_project = (
            self._unpack_and_override(project_apps, local_overrides)
            if project_apps is not None
            else []
        )
        unpacked_public = (
            self._unpack_and_override(public_apps, local_overrides)
            if public_apps is not None
            else []
        )
        unpacked_tenant = (
            self._unpack_and_override(tenant_apps, local_overrides)
            if tenant_apps is not None
            else []
        )

        effective_deps = self._build_effective_dependencies(local_overrides)

        # Resolve public/shared apps
        resolved_shared = self._topological_sort(unpacked_public, effective_deps)

        # Resolve tenant/private apps
        resolved_tenant = self._topological_sort(unpacked_tenant, effective_deps)

        # Installed apps is the union of public, tenant, and project apps
        combined_installed = list(
            dict.fromkeys([*unpacked_public, *unpacked_tenant, *unpacked_project])
        )
        resolved_installed = self._topological_sort(combined_installed, effective_deps)

        return AppResolverResult(
            installed_apps=resolved_installed,
            shared_apps=resolved_shared,
            tenant_apps=resolved_tenant,
        )


def resolve_app_list(
    apps: Iterable[Any],
    override_map: dict[str, str] | None = None,
    bundles: dict[str, list[str]] | None = None,
    dependencies: dict[str, list[str]] | None = None,
) -> list[str]:
    """
    Convenience function to resolve a single app list with bundles, overrides, and dependencies.
    """
    resolver = AppResolver(
        override_map=override_map,
        bundles=bundles,
        dependencies=dependencies,
    )
    return resolver.resolve_list(apps)


def resolve_apps(
    project_apps: Iterable[Any] | None = None,
    public_apps: Iterable[Any] | None = None,
    tenant_apps: Iterable[Any] | None = None,
    override_map: dict[str, str] | None = None,
    bundles: dict[str, list[str]] | None = None,
    dependencies: dict[str, list[str]] | None = None,
) -> AppResolverResult:
    """
    Convenience function to resolve INSTALLED_APPS, SHARED_APPS, and TENANT_APPS.
    """
    resolver = AppResolver(
        override_map=override_map,
        bundles=bundles,
        dependencies=dependencies,
    )
    return resolver.resolve(
        project_apps=project_apps,
        public_apps=public_apps,
        tenant_apps=tenant_apps,
    )
