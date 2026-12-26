"""Dependency graph topological resolver and cycle diagnostic."""

from topo_resolver.resolver import CycleError, resolve

__all__ = ["CycleError", "resolve"]
