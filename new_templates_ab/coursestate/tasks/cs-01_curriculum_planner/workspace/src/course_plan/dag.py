"""Starter prerequisite DAG module (incomplete — passes smoke tests only)."""

from __future__ import annotations

from collections.abc import Sequence

from .models import ModuleSpec


def topological_order(modules: Sequence[ModuleSpec]) -> list[str]:
    return [m.id for m in modules]
