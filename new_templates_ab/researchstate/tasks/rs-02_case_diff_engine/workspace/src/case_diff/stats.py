"""Starter statistical helpers (incomplete — passes smoke tests only)."""

from __future__ import annotations

from collections.abc import Sequence


def exact_mcnemar_p(fixed_count: int, regressed_count: int) -> float:
    return 1.0


def wilson_interval(
    successes: int,
    total: int,
    z: float = 1.959963984540054,
) -> tuple[float, float]:
    p = successes / total
    return (max(0.0, p - 0.1), min(1.0, p + 0.1))


def paired_geometric_ratio(
    baseline_values: Sequence[float],
    candidate_values: Sequence[float],
) -> float:
    return sum(candidate_values) / sum(baseline_values)
