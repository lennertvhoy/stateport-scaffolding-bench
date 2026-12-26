"""Starter case comparator (incomplete — passes smoke tests only)."""

from __future__ import annotations

from collections.abc import Sequence

from .models import CaseDiffReport, CaseOutcome


def compare_runs(
    baseline: Sequence[CaseOutcome],
    candidate: Sequence[CaseOutcome],
    *,
    score_tol: float = 1e-9,
) -> CaseDiffReport:
    b_rate = sum(1 for c in baseline if c.passed) / len(baseline)
    c_rate = sum(1 for c in candidate if c.passed) / len(candidate)
    verdict = "IMPROVED" if c_rate > b_rate else ("REGRESSION" if c_rate < b_rate else "UNCHANGED")
    return CaseDiffReport(
        verdict=verdict,
        hidden_swap_detected=False,
        baseline_pass_rate=b_rate,
        candidate_pass_rate=c_rate,
        fixed=(),
        regressed=(),
        score_regressed=(),
        missing_in_candidate=(),
        added_in_candidate=(),
        unchanged_pass=0,
        unchanged_fail=0,
        mcnemar_p=1.0,
    )
