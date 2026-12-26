"""BuildGraph validation, canonical shortest-cycle detection, and target subgraph extraction."""

from __future__ import annotations

from collections import deque
from collections.abc import Iterable

from inc_dag.models import (
    CycleError,
    DuplicateTaskError,
    TaskSpec,
    UnknownDependencyError,
)


class BuildGraph:
    """Validated directed acyclic build graph."""

    def __init__(self, tasks: Iterable[TaskSpec] = ()) -> None:
        self._tasks: dict[str, TaskSpec] = {}
        for spec in tasks:
            self.add_task(spec)

    def add_task(self, spec: TaskSpec) -> None:
        if not isinstance(spec.task_id, str) or not spec.task_id:
            raise ValueError("task_id must be a non-empty string")
        if spec.task_id in self._tasks:
            raise DuplicateTaskError(f"duplicate task_id {spec.task_id!r}")
        self._tasks[spec.task_id] = spec

    def get_task(self, task_id: str) -> TaskSpec:
        if task_id not in self._tasks:
            raise UnknownDependencyError(f"unknown task_id {task_id!r}")
        return self._tasks[task_id]

    def tasks(self) -> dict[str, TaskSpec]:
        return dict(self._tasks)

    def _execution_adjacency(self) -> dict[str, list[str]]:
        adj: dict[str, list[str]] = {tid: [] for tid in self._tasks}
        for tid, spec in self._tasks.items():
            seen: set[str] = set()
            for dep in spec.deps:
                if dep not in self._tasks:
                    raise UnknownDependencyError(
                        f"task {tid!r} depends on unknown task {dep!r}"
                    )
                if dep not in seen:
                    adj[dep].append(tid)
                    seen.add(dep)
        for tid in adj:
            adj[tid].sort()
        return adj

    def validate(self) -> None:
        """Validate dependencies and raise CycleError with shortest canonical cycle if cyclic."""
        adj = self._execution_adjacency()

        best_cycle: tuple[str, ...] | None = None
        for start in sorted(self._tasks.keys()):
            # Early bound: self-loop is length 2 tuple (start, start).
            if start in adj[start]:
                cand = (start, start)
                if best_cycle is None or (len(cand), cand) < (len(best_cycle), best_cycle):
                    best_cycle = cand
                continue

            visited: set[str] = {start}
            level_paths: dict[str, tuple[str, ...]] = {start: (start,)}

            while level_paths:
                # Prune search if current paths already cannot beat best_cycle length.
                sample_len = len(next(iter(level_paths.values())))
                if best_cycle is not None and sample_len + 1 > len(best_cycle):
                    break

                next_level: dict[str, tuple[str, ...]] = {}
                found_at_depth: list[tuple[str, ...]] = []

                for node, path in sorted(level_paths.items(), key=lambda item: item[1]):
                    for nxt in adj[node]:
                        if nxt == start:
                            found_at_depth.append(path + (start,))
                        elif nxt > start and nxt not in visited:
                            cand_path = path + (nxt,)
                            prev = next_level.get(nxt)
                            if prev is None or cand_path < prev:
                                next_level[nxt] = cand_path

                if found_at_depth:
                    cand = min(found_at_depth)
                    if best_cycle is None or (len(cand), cand) < (len(best_cycle), best_cycle):
                        best_cycle = cand
                    break

                visited.update(next_level.keys())
                level_paths = next_level

        if best_cycle is not None:
            raise CycleError(best_cycle)

    def subgraph_for_targets(self, targets: Iterable[str] | None) -> set[str]:
        """Validate graph and return the ancestor closure of targets (or all tasks if None)."""
        self.validate()
        if targets is None:
            return set(self._tasks.keys())

        target_list = list(targets)
        for target in target_list:
            if target not in self._tasks:
                raise UnknownDependencyError(f"unknown build target {target!r}")

        closure: set[str] = set()
        queue: deque[str] = deque(target_list)
        while queue:
            tid = queue.popleft()
            if tid in closure:
                continue
            closure.add(tid)
            for dep in self._tasks[tid].deps:
                if dep not in closure:
                    queue.append(dep)
        return closure
