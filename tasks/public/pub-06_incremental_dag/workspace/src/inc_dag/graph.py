"""Starter BuildGraph implementation (naive container without cycle or validation checks)."""

from __future__ import annotations

from collections.abc import Iterable

from inc_dag.models import TaskSpec


class BuildGraph:
    """Directed acyclic task graph (starter naive implementation)."""

    def __init__(self, tasks: Iterable[TaskSpec] = ()) -> None:
        self._tasks: dict[str, TaskSpec] = {}
        for spec in tasks:
            self.add_task(spec)

    def add_task(self, spec: TaskSpec) -> None:
        self._tasks[spec.task_id] = spec

    def get_task(self, task_id: str) -> TaskSpec:
        return self._tasks[task_id]

    def tasks(self) -> dict[str, TaskSpec]:
        return dict(self._tasks)

    def validate(self) -> None:
        """Validate graph structure (missing validation in starter)."""
        return None

    def subgraph_for_targets(self, targets: Iterable[str] | None) -> set[str]:
        """Return task IDs needed to build targets (starter returns all tasks)."""
        return set(self._tasks.keys())
