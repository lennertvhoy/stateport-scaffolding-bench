"""Reference deterministic prerequisite DAG solver (lexicographical Kahn's algorithm)."""

from __future__ import annotations

import heapq
from collections.abc import Sequence

from .models import (
    CyclicPrerequisiteError,
    DuplicateModuleError,
    MissingPrerequisiteError,
    ModuleSpec,
)


def topological_order(modules: Sequence[ModuleSpec]) -> list[str]:
    by_id: dict[str, ModuleSpec] = {}
    for mod in modules:
        if not isinstance(mod.id, str) or not mod.id.strip():
            raise ValueError("Module id must be a non-empty string.")
        if mod.id in by_id:
            raise DuplicateModuleError(f"Duplicate module id: {mod.id}")
        by_id[mod.id] = mod

    indegree: dict[str, int] = {mid: 0 for mid in by_id}
    dependents: dict[str, list[str]] = {mid: [] for mid in by_id}

    for mid, mod in by_id.items():
        seen_deps: set[str] = set()
        for dep in mod.prerequisites:
            if dep == mid:
                raise CyclicPrerequisiteError([mid])
            if dep not in by_id:
                raise MissingPrerequisiteError(f"Module `{mid}` references unknown prerequisite `{dep}`.")
            if dep in seen_deps:
                continue
            seen_deps.add(dep)
            dependents[dep].append(mid)
            indegree[mid] += 1

    heap: list[str] = [mid for mid, deg in indegree.items() if deg == 0]
    heapq.heapify(heap)
    order: list[str] = []

    while heap:
        cur = heapq.heappop(heap)
        order.append(cur)
        for nxt in dependents[cur]:
            indegree[nxt] -= 1
            if indegree[nxt] == 0:
                heapq.heappush(heap, nxt)

    if len(order) < len(by_id):
        cyclic = [mid for mid, deg in indegree.items() if deg > 0]
        raise CyclicPrerequisiteError(cyclic)

    return order
