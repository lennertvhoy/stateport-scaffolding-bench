"""Paired case-level diff engine, hidden-swap detector, and exact statistics."""

from .comparator import compare_runs
from .models import CaseDiffReport, CaseOutcome, DuplicateCaseError, EmptyRunError
from .stats import exact_mcnemar_p, paired_geometric_ratio, wilson_interval

__all__ = [
    "CaseDiffReport",
    "CaseOutcome",
    "DuplicateCaseError",
    "EmptyRunError",
    "compare_runs",
    "exact_mcnemar_p",
    "paired_geometric_ratio",
    "wilson_interval",
]
