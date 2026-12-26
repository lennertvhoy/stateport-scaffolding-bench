#!/usr/bin/env python3
"""Case-level regression detector for ResearchState experiment artifacts.

Compares baseline and candidate experiment JSON files case-by-case so hidden
equal-score swaps (e.g. 8/10 -> 8/10 where one case improved and another broke)
are flagged as REGRESSION (exit 1) even when aggregate pass rate is unchanged.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any


def _load_cases(path: Path) -> dict[str, dict[str, Any]]:
    data = json.loads(path.read_text(encoding="utf-8"))
    raw = data.get("cases") if isinstance(data, dict) else None
    cases: dict[str, dict[str, Any]] = {}
    if isinstance(raw, list):
        for idx, item in enumerate(raw):
            if not isinstance(item, dict) or not isinstance(item.get("case_id"), str):
                raise ValueError(f"{path}: cases[{idx}] must be an object with string `case_id`.")
            cid = item["case_id"]
            if cid in cases:
                raise ValueError(f"{path}: duplicate case_id `{cid}`.")
            if not isinstance(item.get("pass"), bool):
                raise ValueError(f"{path}: case `{cid}` must include boolean `pass`.")
            cases[cid] = item
    elif isinstance(raw, dict):
        for cid, item in raw.items():
            if not isinstance(item, dict) or not isinstance(item.get("pass"), bool):
                raise ValueError(f"{path}: case `{cid}` must map to object with boolean `pass`.")
            cases[str(cid)] = item
    else:
        raise ValueError(f"{path}: expected `cases` list or mapping.")
    if not cases:
        raise ValueError(f"{path}: `cases` cannot be empty.")
    return cases


def compare_case_runs(baseline_path: Path, candidate_path: Path, *, score_tol: float = 1e-9) -> dict[str, Any]:
    base_cases = _load_cases(baseline_path)
    cand_cases = _load_cases(candidate_path)

    all_ids = sorted(set(base_cases) | set(cand_cases))
    fixed: list[str] = []
    regressed: list[str] = []
    score_regressed: list[dict[str, Any]] = []
    missing_in_candidate: list[str] = []
    added_in_candidate: list[str] = []
    unchanged_pass = 0
    unchanged_fail = 0

    for cid in all_ids:
        b = base_cases.get(cid)
        c = cand_cases.get(cid)
        if b is not None and c is None:
            missing_in_candidate.append(cid)
            continue
        if b is None and c is not None:
            added_in_candidate.append(cid)
            continue
        assert b is not None and c is not None

        b_pass = bool(b["pass"])
        c_pass = bool(c["pass"])
        if b_pass and not c_pass:
            regressed.append(cid)
        elif not b_pass and c_pass:
            fixed.append(cid)
        elif b_pass and c_pass:
            unchanged_pass += 1
        else:
            unchanged_fail += 1

        b_score = b.get("score")
        c_score = c.get("score")
        if (
            isinstance(b_score, (int, float))
            and not isinstance(b_score, bool)
            and isinstance(c_score, (int, float))
            and not isinstance(c_score, bool)
        ):
            if float(c_score) < float(b_score) - score_tol:
                score_regressed.append(
                    {"case_id": cid, "baseline_score": float(b_score), "candidate_score": float(c_score)}
                )

    base_pass_count = sum(1 for item in base_cases.values() if item["pass"])
    cand_pass_count = sum(1 for item in cand_cases.values() if item["pass"])
    base_rate = base_pass_count / len(base_cases)
    cand_rate = cand_pass_count / len(cand_cases)

    has_regression = bool(regressed or missing_in_candidate or score_regressed)
    hidden_equal_or_higher_swap = bool(regressed) and (cand_rate >= base_rate)

    return {
        "verdict": "REGRESSION" if has_regression else "OK",
        "hidden_swap_detected": hidden_equal_or_higher_swap,
        "baseline": {
            "path": str(baseline_path),
            "passed": base_pass_count,
            "total": len(base_cases),
            "pass_rate": round(base_rate, 6),
        },
        "candidate": {
            "path": str(candidate_path),
            "passed": cand_pass_count,
            "total": len(cand_cases),
            "pass_rate": round(cand_rate, 6),
        },
        "fixed": fixed,
        "regressed": regressed,
        "score_regressed": score_regressed,
        "missing_in_candidate": missing_in_candidate,
        "added_in_candidate": added_in_candidate,
        "unchanged_pass": unchanged_pass,
        "unchanged_fail": unchanged_fail,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Case-level regression and hidden-swap detector.")
    parser.add_argument("--baseline", type=Path, required=True, help="Baseline experiment JSON artifact.")
    parser.add_argument("--candidate", type=Path, required=True, help="Candidate experiment JSON artifact.")
    parser.add_argument("--score-tol", type=float, default=1e-9, help="Allowed floating-point tolerance for per-case scores.")
    parser.add_argument("--json", action="store_true", help="Emit JSON output (always printed when set).")
    args = parser.parse_args(argv)

    try:
        report = compare_case_runs(args.baseline, args.candidate, score_tol=args.score_tol)
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    if args.json:
        print(json.dumps(report, indent=2))
    else:
        b = report["baseline"]
        c = report["candidate"]
        print(
            f"{report['verdict']}: baseline={b['passed']}/{b['total']} ({b['pass_rate']:.1%}), "
            f"candidate={c['passed']}/{c['total']} ({c['pass_rate']:.1%}), "
            f"fixed={len(report['fixed'])}, regressed={len(report['regressed'])}, "
            f"score_regressed={len(report['score_regressed'])}, hidden_swap={report['hidden_swap_detected']}"
        )
        if report["regressed"]:
            print(f"  Regressed cases: {', '.join(report['regressed'])}", file=sys.stderr)
        if report["missing_in_candidate"]:
            print(f"  Missing cases: {', '.join(report['missing_in_candidate'])}", file=sys.stderr)
        if report["score_regressed"]:
            print(f"  Score regressions: {report['score_regressed']}", file=sys.stderr)
    return 0 if report["verdict"] == "OK" else 1


if __name__ == "__main__":
    raise SystemExit(main())
