"""Starter lab file leak auditor (incomplete — passes smoke tests only)."""

from __future__ import annotations

from collections.abc import Mapping

from .models import LeakFinding


def audit_lab_files(
    starter_files: Mapping[str, str],
    solution_files: Mapping[str, str],
) -> list[LeakFinding]:
    return []
