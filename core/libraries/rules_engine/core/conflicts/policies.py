"""
Built-in conflict resolution policies and default registry.

Ships ``last_write_win`` (default), ``first_write_win``, and
``raise_on_conflict`` evaluated against visit-local mutation history.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from core.libraries.rules_engine.core.conflicts.base import (
    BaseConflictPolicy,
    Mutation,
    MutationDecision,
    paths_overlap,
)
from core.libraries.rules_engine.core.registries.registry import (
    ComponentMetadata,
    Registry,
)

if TYPE_CHECKING:
    from collections.abc import Sequence

DEFAULT_CONFLICT_POLICY = "last_write_win"


def _has_overlap(proposed: Mutation, history: Sequence[Mutation]) -> bool:
    """
    Return True when ``proposed.path`` overlaps any prior mutation in ``history``.
    """
    return any(paths_overlap(prior.path, proposed.path) for prior in history)


class LastWriteWinPolicy(BaseConflictPolicy):
    """
    Always allow the latest mutation to overwrite earlier writes in the visit.
    """

    def resolve(
        self,
        proposed: Mutation,
        history: Sequence[Mutation],
    ) -> MutationDecision:
        """
        Return ``APPLY`` regardless of prior overlapping mutations.

        Args:
            proposed (Mutation): Candidate mutation.
            history (Sequence[Mutation]): Prior mutations in this state visit.

        Returns:
            MutationDecision: Always ``MutationDecision.APPLY``.
        """
        return MutationDecision.APPLY


class FirstWriteWinPolicy(BaseConflictPolicy):
    """
    Preserve the first mutation on a path scope and skip later overlapping ones.
    """

    def resolve(
        self,
        proposed: Mutation,
        history: Sequence[Mutation],
    ) -> MutationDecision:
        """
        Skip ``proposed`` if an overlapping path was already written this visit.

        Args:
            proposed (Mutation): Candidate mutation.
            history (Sequence[Mutation]): Prior mutations in this state visit.

        Returns:
            MutationDecision: ``SKIP`` on overlap, otherwise ``APPLY``.
        """
        if _has_overlap(proposed, history):
            return MutationDecision.SKIP
        return MutationDecision.APPLY


class RaiseOnConflictPolicy(BaseConflictPolicy):
    """
    Reject any mutation whose path scope overlaps an earlier write this visit.
    """

    def resolve(
        self,
        proposed: Mutation,
        history: Sequence[Mutation],
    ) -> MutationDecision:
        """
        Reject ``proposed`` if an overlapping path was already written this visit.

        Args:
            proposed (Mutation): Candidate mutation.
            history (Sequence[Mutation]): Prior mutations in this state visit.

        Returns:
            MutationDecision: ``REJECT`` on overlap, otherwise ``APPLY``.
        """
        if _has_overlap(proposed, history):
            return MutationDecision.REJECT
        return MutationDecision.APPLY


def build_default_conflict_policy_registry(
    *,
    freeze: bool = True,
) -> Registry[BaseConflictPolicy]:
    """
    Create a conflict policy registry populated with built-in v1 policies.

    Args:
        freeze (bool, optional): Freeze the registry before returning it.
            Defaults to True.

    Returns:
        Registry[BaseConflictPolicy]: Populated conflict policy registry.
    """
    registry: Registry[BaseConflictPolicy] = Registry(kind="conflict_policy")
    entries: list[tuple[str, BaseConflictPolicy, str, str]] = [
        (
            "last_write_win",
            LastWriteWinPolicy(),
            "Last Write Win",
            "Apply every mutation in order so later writes overwrite earlier ones.",
        ),
        (
            "first_write_win",
            FirstWriteWinPolicy(),
            "First Write Win",
            "Keep the first mutation per overlapping path scope within a visit.",
        ),
        (
            "raise_on_conflict",
            RaiseOnConflictPolicy(),
            "Raise on Conflict",
            "Abort execution when overlapping writes occur within a state visit.",
        ),
    ]
    for policy_id, impl, label, description in entries:
        registry.register(
            policy_id,
            impl,
            metadata=ComponentMetadata(
                kind="conflict_policy",
                id=policy_id,
                label=label,
                description=description,
                parameter_schema={"type": "object"},
                capabilities={"visit_local": True},
            ),
        )
    if freeze:
        registry.freeze()
    return registry
