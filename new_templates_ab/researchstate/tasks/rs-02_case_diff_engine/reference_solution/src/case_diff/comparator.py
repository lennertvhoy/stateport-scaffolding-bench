"""Reference paired case-level comparator and hidden-swap detector."""

from __future__ import annotations

import math
from collections.abc import Sequence

from .models import CaseDiffReport, CaseOutcome, DuplicateCaseError, EmptyRunError
from .stats import exact_mcnemar_p


def _index_outcomes(outcomes: Sequence[CaseOutcome], label: str) -> dict[str, CaseOutcome]:
    if not outcomes:
        raise EmptyRunError(f"{label} run cannot be empty.")
    indexed: dict[str, CaseOutcome] = {}
    for item in outcomes:
        if not isinstance(item.case_id, str) or not item.case_id.strip():
            raise ValueError(f"{label} contains empty case_id.")
        if item.case_id in indexed:
            raise DuplicateCaseError(f"{label} contains duplicate case_id: {item.case_id}")
        indexed[item.case_id] = item
    return indexed


def _is_finite_score(val: float | None) -> bool:
    return isinstance(val, (int, float)) and not isinstance(val, bool) and math.isfinite(float(val))


def compare_runs(
    baseline: Sequence[CaseOutcome],
    candidate: Sequence[CaseOutcome],
    *,
    score_tol: float = 1e-9,
) -> CaseDiffReport:
    if isinstance(score_tol, bool) or not isinstance(score_tol, (int, float)) or not math.isfinite(score_tol) or score_tol < 0.0:
        raise ValueError(f"Invalid score_tol: {score_tol!r}")

    base_map = _index_outcomes(baseline, "baseline")
    cand_map = _index_outcomes(candidate, "candidate")

    fixed: list[str] = []
    regressed: list[str] = []
    score_regressed: list[str] = []
    missing_in_candidate: list[str] = []
    added_in_candidate: list[str] = []
    unchanged_pass = 0
    unchanged_fail = 0

    for cid in sorted(set(base_map) | set(cand_map)):
        b = base_map.get(cid)
        c = cand_map.get(cid)
        if b is not None and c is None:
            missing_in_candidate.append(cid)
            continue
        if b is None and c is not None:
            added_in_candidate.append(cid)
            continue
        assert b is not None and c is not None

        if b.passed and not c.passed:
            regressed.append(cid)
        elif not b.passed and c.passed:
            fixed.append(cid)
        elif b.passed and c.passed:
            unchanged_pass += 1
        else:
            unchanged_fail += 1

        if _is_finite_score(b.score) and _is_finite_score(c.score):
            if float(c.score) < float(b.score) - float(score_tol):  # type: ignore[arg-type]
                score_regressed.append(cid)

    base_rate = sum(1 for item in base_map.values() if item.passed) / len(base_map)
    cand_rate = sum(1 for item in cand_map.values() if item.passed) / len(cand_map)

    has_regression = bool(regressed or missing_in_candidate or score_regressed)
    hidden_swap = bool(regressed) and (cand_rate >= base_rate)

    if has_regression:
        verdict = "REGRESSION"
    elif fixed:
        verdict = "IMPROVED"
    else:
        verdict = "UNCHANGED"

    return CaseDiffReport(
        verdict=verdict,
        hidden_swap_detected=hidden_swap,
        baseline_pass_rate=base_rate,
        candidate_pass_rate=cand_rate,
        fixed=tuple(fixed),
        regressed=tuple(regressed),
        score_regressed=tuple(score_regressed),
        missing_in_candidate=tuple(missing_in_candidate),
        added_in_candidate=tuple(added_in_candidate),
        unchanged_pass=unchanged_pass,
        unchanged_fail=unchanged_fail,
        mcnemar_p=exact_mcnemar_p(len(fixed), len(regressed)),
    )
