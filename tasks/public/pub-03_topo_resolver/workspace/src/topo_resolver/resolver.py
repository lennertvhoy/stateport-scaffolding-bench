"""Starter dependency resolver (naive DFS without tie-breaking or minimal cycle diagnostics)."""

from __future__ import annotations

from collections.abc import Iterable, Mapping


class CycleError(ValueError):
    """Raised when a dependency graph contains a directed cycle."""

    def __init__(self, cycle: tuple[str, ...]) -> None:
        self.cycle = tuple(cycle)
        super().__init__(f"dependency cycle detected: {' -> '.join(self.cycle)}")


def resolve(deps: Mapping[str, Iterable[str]]) -> list[str]:
    """Return a topological ordering where every dependency precedes its dependent."""
    visited: set[str] = set()
    active: set[str] = set()
    order: list[str] = []

    def dfs(node: str) -> None:
        if node in active:
            raise ValueError("cycle detected")
        if node in visited:
            return
        active.add(node)
        for dep in deps.get(node, ()):
            dfs(dep)
        active.remove(node)
        visited.add(node)
        order.append(node)

    for node in deps:
        dfs(node)
    return order
