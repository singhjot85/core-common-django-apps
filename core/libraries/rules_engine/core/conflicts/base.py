"""
Conflict detection primitives and base policy contract for Core Engine 2.

Uses canonical token-tuple paths for overlap checks so sibling prefixes such
as ``("output", "a")`` and ``("output", "ab")`` never collide falsely.
"""

from __future__ import annotations

import copy
from abc import ABC, abstractmethod
from dataclasses import dataclass
from enum import Enum
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Sequence

    from core.libraries.rules_engine.core.types import JSONValue, Path


class _MissingType:
    """
    Sentinel type distinguishing absent paths from explicit JSON ``null``.
    """

    def __repr__(self) -> str:
        """
        Return a stable readable representation for debugging.
        """
        return "<MISSING>"


MISSING = _MissingType()


class MutationDecision(str, Enum):
    """
    Outcome returned by a conflict policy for a proposed mutation.
    """

    APPLY = "apply"
    SKIP = "skip"
    REJECT = "reject"


@dataclass(frozen=True)
class Mutation:
    """
    Immutable record of a proposed or applied working memory mutation.

    Attributes:
        state (str): State name in which the mutation occurred.
        rule_id (str): Atomic rule identifier issuing the mutation.
        action (str): Registered action name (for example, ``"set"``).
        path (Path): Canonical token tuple representing the conflict scope.
        previous_value (JSONValue | _MissingType): Isolated copy of the value
            before mutation, or ``MISSING`` if the target did not exist.
        new_value (JSONValue | _MissingType): Isolated copy of the proposed
            value, or ``MISSING`` for deletions.
        operation (str): Mutation kind (``"write"`` or ``"delete"``).
    """

    state: str
    rule_id: str
    action: str
    path: Path
    previous_value: JSONValue | _MissingType
    new_value: JSONValue | _MissingType
    operation: str = "write"

    def __post_init__(self) -> None:
        """
        Deep-copy mutable JSON payloads so history records remain isolated.
        """
        if not isinstance(self.previous_value, _MissingType):
            object.__setattr__(
                self, "previous_value", copy.deepcopy(self.previous_value)
            )
        if not isinstance(self.new_value, _MissingType):
            object.__setattr__(self, "new_value", copy.deepcopy(self.new_value))


def paths_overlap(left: Path, right: Path) -> bool:
    """
    Return True when two canonical token paths are equal, ancestor, or descendant.

    Compares normalized tuple segments element by element rather than using
    string prefixes, preventing false collisions like ``output.a`` vs ``output.ab``.

    Args:
        left (Path): First canonical path tuple.
        right (Path): Second canonical path tuple.

    Returns:
        bool: True when ``left`` and ``right`` share an exact or ancestor/descendant
            prefix.
    """
    prefix_len = min(len(left), len(right))
    return left[:prefix_len] == right[:prefix_len]


class BaseConflictPolicy(ABC):
    """
    Extension contract deciding how overlapping mutations within a visit resolve.
    """

    @abstractmethod
    def resolve(
        self,
        proposed: Mutation,
        history: Sequence[Mutation],
    ) -> MutationDecision:
        """
        Decide whether ``proposed`` should be applied, skipped, or rejected.

        Args:
            proposed (Mutation): Candidate mutation about to execute.
            history (Sequence[Mutation]): Applied mutations recorded during the
                current state visit.

        Returns:
            MutationDecision: ``APPLY``, ``SKIP``, or ``REJECT``.
        """
