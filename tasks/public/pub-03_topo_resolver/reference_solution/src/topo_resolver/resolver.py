"""Deterministic topological resolver with minimal canonical cycle diagnostics."""

from __future__ import annotations

from collections import deque
from collections.abc import Iterable, Mapping
import heapq


class CycleError(ValueError):
    """Raised when a dependency graph contains a directed cycle."""

    def __init__(self, cycle: tuple[str, ...]) -> None:
        self.cycle = tuple(cycle)
        super().__init__(f"dependency cycle detected: {' -> '.join(self.cycle)}")


def _find_minimal_cycle(adj: dict[str, list[str]]) -> tuple[str, ...]:
    """Return the shortest canonical directed cycle (u -> v where u depends on v).

    Canonical form starts at the lexicographically smallest node in the cycle;
    ties of equal length break lexicographically by the full cycle tuple.
    """
    best_len: int | None = None
    best_cycle: tuple[str, ...] | None = None

    for start in sorted(adj):
        if start in adj[start]:
            return (start, start)
        if best_len is not None and best_len <= 1:
            break

        dist: dict[str, int] = {start: 0}
        best_path: dict[str, tuple[str, ...]] = {start: (start,)}
        queue: deque[str] = deque([start])

        while queue:
            u = queue.popleft()
            d = dist[u]
            if best_len is not None and d + 1 > best_len:
                break
            path_u = best_path[u]
            for v in adj[u]:
                if v < start:
                    continue
                if v == start:
                    candidate = path_u + (start,)
                    cand_len = d + 1
                    if best_len is None or cand_len < best_len or (
                        cand_len == best_len and (best_cycle is None or candidate < best_cycle)
                    ):
                        best_len = cand_len
                        best_cycle = candidate
                    continue
                if best_len is not None and d + 1 >= best_len:
                    continue
                cand_path = path_u + (v,)
                if v not in dist:
                    dist[v] = d + 1
                    best_path[v] = cand_path
                    queue.append(v)
                elif dist[v] == d + 1 and cand_path < best_path[v]:
                    best_path[v] = cand_path

    assert best_cycle is not None
    return best_cycle


def resolve(deps: Mapping[str, Iterable[str]]) -> list[str]:
    """Return the lexicographically smallest topological ordering of `deps`.

    `deps[node]` lists prerequisites that must appear before `node`.
    Nodes referenced only as prerequisites are included automatically.
    Raises `CycleError` carrying a shortest canonical cycle if cyclic.
    """
    if not deps:
        return []

    nodes: set[str] = set()
    adj: dict[str, list[str]] = {}
    for node, prereqs in deps.items():
        if not isinstance(node, str) or not node:
            raise ValueError("node names must be non-empty strings")
        nodes.add(node)
        deduped: set[str] = set()
        for prereq in prereqs:
            if not isinstance(prereq, str) or not prereq:
                raise ValueError("dependency names must be non-empty strings")
            nodes.add(prereq)
            deduped.add(prereq)
        adj[node] = sorted(deduped)

    for node in nodes:
        adj.setdefault(node, [])

    # Build reverse edges (prereq -> dependents) and in-degree (number of unmet prereqs).
    dependents: dict[str, list[str]] = {node: [] for node in nodes}
    in_degree: dict[str, int] = {}
    for node in nodes:
        prereqs = adj[node]
        in_degree[node] = len(prereqs)
        for prereq in prereqs:
            dependents[prereq].append(node)

    ready: list[str] = [node for node, deg in in_degree.items() if deg == 0]
    heapq.heapify(ready)

    order: list[str] = []
    while ready:
        current = heapq.heappop(ready)
        order.append(current)
        for nxt in dependents[current]:
            in_degree[nxt] -= 1
            if in_degree[nxt] == 0:
                heapq.heappush(ready, nxt)

    if len(order) != len(nodes):
        remaining = {node for node in nodes if in_degree[node] > 0}
        sub_adj = {
            node: [p for p in adj[node] if p in remaining]
            for node in remaining
        }
        raise CycleError(_find_minimal_cycle(sub_adj))

    return order
