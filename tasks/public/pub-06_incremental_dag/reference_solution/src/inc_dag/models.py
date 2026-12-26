"""Data models, status enums, and exception hierarchy for inc_dag."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class DagError(Exception):
    """Base exception for all incremental DAG scheduler errors."""


class CycleError(DagError):
    """Raised when a build graph contains a directed dependency cycle.

    Attributes:
        cycle: Canonical shortest, lexicographically smallest directed cycle in
            execution order (`dep -> dependent`), starting and ending at the
            lexicographically smallest node in the cycle, e.g. `("A", "B", "A")`.
    """

    def __init__(self, cycle: Iterable[str], message: str | None = None) -> None:
        self.cycle: tuple[str, ...] = tuple(cycle)
        super().__init__(message or f"dependency cycle detected: {' -> '.join(self.cycle)}")


class DuplicateTaskError(DagError):
    """Raised when two TaskSpecs share the same task_id."""


class UnknownDependencyError(DagError):
    """Raised when a task or target references a task_id absent from the graph."""


class ResourceUnsatisfiableError(DagError):
    """Raised before execution when a task's resource request cannot fit ResourceLimits."""


class CacheCorruptionError(DagError):
    """Raised when a persisted BuildCache file is malformed or fails integrity verification."""


class TaskStatus(str, Enum):
    """Execution outcome status for a task in a BuildReport."""

    SUCCEEDED = "SUCCEEDED"
    CACHE_HIT = "CACHE_HIT"
    SKIPPED_EARLY_CUTOFF = "SKIPPED_EARLY_CUTOFF"
    FAILED = "FAILED"
    BLOCKED_BY_UPSTREAM = "BLOCKED_BY_UPSTREAM"
    CANCELLED = "CANCELLED"


@dataclass(frozen=True)
class TaskSpec:
    """Declarative specification for a single build graph task."""

    task_id: str
    fn: Callable[[dict[str, Any]], Any]
    deps: tuple[str, ...] = ()
    params: dict[str, Any] = field(default_factory=dict)
    env_keys: tuple[str, ...] = ()
    version: str = "1"
    priority: int = 0
    resources: dict[str, int] = field(default_factory=dict)

    def __post_init__(self) -> None:
        object.__setattr__(self, "deps", tuple(self.deps))
        object.__setattr__(self, "env_keys", tuple(self.env_keys))
        object.__setattr__(self, "params", dict(self.params))
        object.__setattr__(self, "resources", dict(self.resources))


@dataclass(frozen=True)
class ResourceLimits:
    """Named concurrency resource pool capacities (e.g. {'cpu': 4, 'gpu': 1})."""

    limits: dict[str, int] = field(default_factory=dict)

    def __post_init__(self) -> None:
        normalized: dict[str, int] = {}
        for key, value in self.limits.items():
            if not isinstance(key, str) or not key:
                raise ValueError(f"resource name must be a non-empty string, got {key!r}")
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                raise ValueError(f"resource capacity for {key!r} must be a non-negative int")
            normalized[key] = value
        object.__setattr__(self, "limits", normalized)


@dataclass(frozen=True)
class TaskOutcome:
    """Result record for a single task in a BuildReport."""

    task_id: str
    status: TaskStatus
    output: Any = None
    output_hash: str | None = None
    error: str | None = None


@dataclass(frozen=True)
class BuildReport:
    """Aggregate result returned by BuildScheduler.build()."""

    outcomes: dict[str, TaskOutcome]
    execution_order: tuple[str, ...]
    succeeded: bool
    status_counts: dict[TaskStatus, int]
