"""Reference exact statistical helpers for paired evaluation."""

from __future__ import annotations

import math
from collections.abc import Sequence


def exact_mcnemar_p(fixed_count: int, regressed_count: int) -> float:
    """Exact two-sided binomial McNemar p-value over discordant pairs."""
    if (
        not isinstance(fixed_count, int)
        or isinstance(fixed_count, bool)
        or not isinstance(regressed_count, int)
        or isinstance(regressed_count, bool)
        or fixed_count < 0
        or regressed_count < 0
    ):
        raise ValueError("fixed_count and regressed_count must be non-negative integers.")
    n = fixed_count + regressed_count
    if n == 0:
        return 1.0
    k = min(fixed_count, regressed_count)
    tail = sum(math.comb(n, i) for i in range(k + 1)) * (0.5 ** n)
    return min(1.0, 2.0 * tail)


def wilson_interval(
    successes: int,
    total: int,
    z: float = 1.959963984540054,
) -> tuple[float, float]:
    """Wilson score confidence interval clamped to [0.0, 1.0]."""
    if (
        not isinstance(successes, int)
        or isinstance(successes, bool)
        or not isinstance(total, int)
        or isinstance(total, bool)
        or total <= 0
        or successes < 0
        or successes > total
    ):
        raise ValueError(f"Invalid binomial counts: successes={successes!r}, total={total!r}")
    if not isinstance(z, (int, float)) or isinstance(z, bool) or not math.isfinite(z) or z < 0.0:
        raise ValueError(f"Invalid z-score: {z!r}")
    p = successes / total
    z2 = z * z
    denom = 1.0 + z2 / total
    center = (p + z2 / (2.0 * total)) / denom
    half = (z * math.sqrt((p * (1.0 - p) + z2 / (4.0 * total)) / total)) / denom
    return (max(0.0, center - half), min(1.0, center + half))


def paired_geometric_ratio(
    baseline_values: Sequence[float],
    candidate_values: Sequence[float],
) -> float:
    """Compute exact paired geometric mean multiplier exp(mean(ln(c_i / b_i)))."""
    if not baseline_values or len(baseline_values) != len(candidate_values):
        raise ValueError("baseline_values and candidate_values must be non-empty and equal length.")
    log_sum = 0.0
    for b, c in zip(baseline_values, candidate_values):
        if (
            isinstance(b, bool)
            or isinstance(c, bool)
            or not isinstance(b, (int, float))
            or not isinstance(c, (int, float))
            or not math.isfinite(float(b))
            or not math.isfinite(float(c))
            or float(b) <= 0.0
            or float(c) <= 0.0
        ):
            raise ValueError("All paired values must be finite positive numbers.")
        log_sum += math.log(float(c) / float(b))
    return math.exp(log_sum / len(baseline_values))
