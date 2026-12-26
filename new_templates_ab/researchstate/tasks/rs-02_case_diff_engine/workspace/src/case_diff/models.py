"""Data models and exceptions for case-level experiment comparison."""

from __future__ import annotations

from dataclasses import dataclass


class EmptyRunError(ValueError):
    """Raised when a baseline or candidate run contains zero cases."""


class DuplicateCaseError(ValueError):
    """Raised when a run contains duplicate case_id entries."""


@dataclass(frozen=True)
class CaseOutcome:
    case_id: str
    passed: bool
    score: float | None = None


@dataclass(frozen=True)
class CaseDiffReport:
    verdict: str  # "REGRESSION", "IMPROVED", or "UNCHANGED"
    hidden_swap_detected: bool
    baseline_pass_rate: float
    candidate_pass_rate: float
    fixed: tuple[str, ...]
    regressed: tuple[str, ...]
    score_regressed: tuple[str, ...]
    missing_in_candidate: tuple[str, ...]
    added_in_candidate: tuple[str, ...]
    unchanged_pass: int
    unchanged_fail: int
    mcnemar_p: float
