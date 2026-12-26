#!/usr/bin/env python3
"""Strictly blinded 50% interim operational health check (§4.3).

Hard blinding guarantees:
- Replaces every treatment label with a one-way salted SHA-256 rank -> arm_A..arm_E.
- Never prints raw treatment names, treatment means, differences, multipliers, or p-values.
- Audits all 6 operational health gates and computes blinded pooled within-block residual SD.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import secrets
import sys
import tempfile
from collections import defaultdict
from pathlib import Path

EXOGENOUS_STATES = {"game_yielded", "quota_exhausted", "infra_error"}
STREAM_BUG_MARKERS = ("trace-streaming-deadline-bypass", "trace-fixed-poll-cap")
ALPHA_HOLM_WORST = 0.05 / 8.0  # 0.00625 for M=8 confirmatory contrasts


def norm_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def norm_ppf_approx(p: float) -> float:
    """Inverse standard normal CDF via bisection (pure stdlib, ~1e-7 accuracy)."""
    lo, hi = -8.0, 8.0
    for _ in range(60):
        mid = 0.5 * (lo + hi)
        if norm_cdf(mid) < p:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


def paired_power(n_pairs: int, effect_size: float, sd_within: float, alpha: float = ALPHA_HOLM_WORST) -> float:
    """Two-sided paired power approximation using pooled within-block residual SD.

    For paired difference between two arms, SD(diff) = sqrt(2) * sd_within.
    """
    if n_pairs <= 1 or sd_within <= 0:
        return 1.0 if effect_size > 0 else 0.0
    sd_diff = math.sqrt(2.0) * sd_within
    se = sd_diff / math.sqrt(n_pairs)
    ncp = abs(effect_size) / se
    z_crit = norm_ppf_approx(1.0 - alpha / 2.0)
    return norm_cdf(ncp - z_crit) + norm_cdf(-ncp - z_crit)


def percentile(vals: list[float], q: float) -> float:
    if not vals:
        return 0.0
    s = sorted(vals)
    idx = min(len(s) - 1, max(0, int(math.ceil(q * len(s)) - 1)))
    return s[idx]


def blind_arm_map(treatments: set[str], salt: str) -> dict[str, str]:
    hashed = sorted(
        (hashlib.sha256(f"{salt}:{t}".encode("utf-8")).hexdigest(), t)
        for t in treatments
    )
    return {t: f"arm_{chr(ord('A') + i)}" for i, (_, t) in enumerate(hashed)}


def pooled_within_block_sd(rows: list[dict[str, object]], metric_fn) -> tuple[float, int, int]:
    """Compute strictly blinded pooled within-block residual SD.

    Groups strictly by (model_key, task_id, block_id) — NO treatment grouping!
    Returns (sd_within, n_obs, n_blocks).
    """
    blocks: dict[tuple[str, str, int], list[float]] = defaultdict(list)
    for r in rows:
        val = metric_fn(r)
        if val is None:
            continue
        blocks[(str(r["model_key"]), str(r["task_id"]), int(r["block_id"]))].append(float(val))

    ss_resid = 0.0
    df = 0
    n_obs = 0
    used_blocks = 0
    for vals in blocks.values():
        if len(vals) < 2:
            continue
        mean_b = sum(vals) / len(vals)
        ss_resid += sum((v - mean_b) ** 2 for v in vals)
        df += len(vals) - 1
        n_obs += len(vals)
        used_blocks += 1

    if df <= 0:
        return 0.0, n_obs, used_blocks
    return math.sqrt(ss_resid / df), n_obs, used_blocks


def run_health_check(rows: list[dict[str, object]], salt: str) -> dict[str, object]:
    if not rows:
        return {"overall_status": "FAIL", "error": "No rows supplied"}

    surfaces = sorted({str(r["protocol_surface"]) for r in rows})
    if len(surfaces) != 1:
        return {"overall_status": "FAIL", "error": f"Mixed protocol_surface forbidden: {surfaces}"}
    surface = surfaces[0]

    raw_treatments = {str(r["treatment"]) for r in rows}
    arm_map = blind_arm_map(raw_treatments, salt)
    arm_counts: dict[str, int] = defaultdict(int)
    for r in rows:
        arm_counts[arm_map[str(r["treatment"])]] += 1

    # Exclude exogenous preemptions from censoring denominator per §1.3 & §4.3
    non_exo = [r for r in rows if r.get("run_state") not in EXOGENOUS_STATES]
    valid_rows = [r for r in non_exo if r.get("valid_completed") is True]
    censored_non_exo = [r for r in non_exo if r.get("valid_completed") is not True]

    # Gate 1: Attrition / Censoring Rate (<10% overall, <20% per model×task stratum)
    overall_censor = (len(censored_non_exo) / len(non_exo)) if non_exo else 1.0
    stratum_tot: dict[str, int] = defaultdict(int)
    stratum_cen: dict[str, int] = defaultdict(int)
    for r in non_exo:
        sk = f"{r['model_key']}__{r['task_id']}"
        stratum_tot[sk] += 1
        if r.get("valid_completed") is not True:
            stratum_cen[sk] += 1
    stratum_breaches = {
        sk: round(stratum_cen[sk] / tot, 4)
        for sk, tot in sorted(stratum_tot.items())
        if (stratum_cen[sk] / tot) >= 0.20
    }
    gate1_pass = overall_censor < 0.10 and not stratum_breaches

    # Gate 2: Proxy & Usage Telemetry Completeness
    if surface == "coding":
        matched = [
            r for r in valid_rows
            if isinstance(r.get("proxy_calls"), int)
            and r["proxy_calls"] >= 1
            and r.get("proxy_calls") == r.get("attempts")
            and bool(r.get("proxy_log_path"))
        ]
        telem_rate = (len(matched) / len(valid_rows)) if valid_rows else 0.0
        gate2_thresh = 0.99
    else:
        matched = [r for r in valid_rows if r.get("tokens_availability") != "missing"]
        telem_rate = (len(matched) / len(valid_rows)) if valid_rows else 0.0
        gate2_thresh = 0.98
    gate2_pass = bool(valid_rows) and telem_rate >= gate2_thresh

    # Gate 3: Timer & Stream Integrity
    stream_marker_hits = 0
    wall_diffs: list[float] = []
    for r in rows:
        blob = f"{r.get('runner_error') or ''} {r.get('censor_reason') or ''}"
        if any(m in blob for m in STREAM_BUG_MARKERS):
            stream_marker_hits += 1
        if r.get("valid_completed") and r.get("duration_ms") is not None:
            wall_diffs.append(abs(float(r["wall_seconds"]) - float(r["duration_ms"]) / 1000.0))
    wall_diff_p95 = percentile(wall_diffs, 0.95)
    gate3_pass = stream_marker_hits == 0 and wall_diff_p95 < 25.0

    # Gate 4: Zero Driver Drift
    completed_state = [r for r in rows if r.get("run_state") == "completed"]
    drift_count = sum(1 for r in completed_state if r.get("model_driver_mismatch") is True)
    gate4_pass = drift_count == 0

    # Gate 5: Grader & Workspace Integrity + blinded pooled frontier ceiling check
    tampered_count = sum(1 for r in valid_rows if r.get("visible_tampered") is True)
    noise_file_runs = sum(1 for r in valid_rows if len(r.get("noise_files_in_diff") or []) > 0)
    hard_frontier = [
        float(r["hidden_score"])
        for r in valid_rows
        if r.get("model_capability_tier") == "frontier"
        and r.get("task_id") in {"pub-05_mvcc_kv", "pub-06_incremental_dag"}
    ]
    if hard_frontier:
        pooled_mean = sum(hard_frontier) / len(hard_frontier)
        pooled_var = sum((x - pooled_mean) ** 2 for x in hard_frontier) / len(hard_frontier)
        ceiling_observation = (
            "BLINDED_POOLED_CEILING_100PCT"
            if (pooled_mean >= 1.0 and pooled_var == 0.0)
            else "NON_TRIVIAL_VARIANCE_OBSERVED"
        )
    else:
        pooled_var = None
        ceiling_observation = "NO_FRONTIER_HARD_TASKS_IN_SLICE"
    gate5_pass = tampered_count == 0 and noise_file_runs == 0

    # Gate 6: Blinded Pooled Within-Block Residual SD & Power Recalibration
    sd_score, n_score, blk_score = pooled_within_block_sd(valid_rows, lambda r: r.get("hidden_score"))
    sd_lntok, n_lntok, blk_lntok = pooled_within_block_sd(
        valid_rows,
        lambda r: math.log(r["total_tokens"]) if (isinstance(r.get("total_tokens"), int) and r["total_tokens"] > 0) else None,
    )
    # Estimate planned pairs at r=3 and r=4 (4 core tasks * r)
    n_models = max(1, len({str(r["model_key"]) for r in valid_rows}))
    n_tasks = max(1, len({str(r["task_id"]) for r in valid_rows}))
    pairs_r3 = n_models * n_tasks * 3
    pairs_r4 = n_models * n_tasks * 4
    pwr_score_r3 = paired_power(pairs_r3, 0.10, sd_score) if n_score >= 2 else None
    pwr_score_r4 = paired_power(pairs_r4, 0.10, sd_score) if n_score >= 2 else None
    pwr_tok_r3 = paired_power(pairs_r3, math.log(1.25), sd_lntok) if n_lntok >= 2 else None
    pwr_tok_r4 = paired_power(pairs_r4, math.log(1.25), sd_lntok) if n_lntok >= 2 else None

    recommend_r4 = (
        (pwr_score_r3 is not None and pwr_score_r3 < 0.80)
        or (pwr_tok_r3 is not None and pwr_tok_r3 < 0.80)
    )

    all_pass = all([gate1_pass, gate2_pass, gate3_pass, gate4_pass, gate5_pass])

    return {
        "blinding_mode": "STRICT_SALTED_SHA256",
        "salt_digest": f"sha256:{hashlib.sha256(salt.encode('utf-8')).hexdigest()[:16]}",
        "protocol_surface": surface,
        "total_rows": len(rows),
        "exogenous_preemptions_excluded": len(rows) - len(non_exo),
        "non_exogenous_rows": len(non_exo),
        "valid_completed_rows": len(valid_rows),
        "blinded_arm_counts": dict(sorted(arm_counts.items())),
        "overall_status": "PASS" if all_pass else "HOLD_AND_DIAGNOSE",
        "gates": {
            "gate1_censoring": {
                "status": "PASS" if gate1_pass else "FAIL",
                "overall_non_exogenous_censor_rate": round(overall_censor, 4),
                "threshold_overall": "< 0.10",
                "stratum_breaches_ge_0_20": stratum_breaches,
            },
            "gate2_telemetry_completeness": {
                "status": "PASS" if gate2_pass else "FAIL",
                "completeness_rate": round(telem_rate, 4),
                "threshold": f">= {gate2_thresh}",
                "matched_valid_rows": len(matched),
                "valid_rows": len(valid_rows),
            },
            "gate3_timer_stream_integrity": {
                "status": "PASS" if gate3_pass else "FAIL",
                "stream_bug_marker_hits": stream_marker_hits,
                "wall_vs_duration_abs_diff_p95_s": round(wall_diff_p95, 3),
                "threshold_p95_s": "< 25.0",
            },
            "gate4_driver_drift": {
                "status": "PASS" if gate4_pass else "FAIL",
                "model_driver_mismatch_count": drift_count,
            },
            "gate5_grader_workspace_integrity": {
                "status": "PASS" if gate5_pass else "FAIL",
                "visible_tampered_count": tampered_count,
                "noise_files_in_diff_runs": noise_file_runs,
                "hard_tasks_frontier_ceiling_check": ceiling_observation,
                "hard_tasks_frontier_pooled_n": len(hard_frontier),
                "hard_tasks_frontier_pooled_var": round(pooled_var, 6) if pooled_var is not None else None,
            },
            "gate6_blinded_variance_power": {
                "status": "PASS",
                "pooled_within_block_sd_hidden_score": round(sd_score, 5),
                "hidden_score_obs": n_score,
                "hidden_score_blocks": blk_score,
                "power_hidden_score_delta_10pp_r3": round(pwr_score_r3, 4) if pwr_score_r3 is not None else None,
                "power_hidden_score_delta_10pp_r4": round(pwr_score_r4, 4) if pwr_score_r4 is not None else None,
                "pooled_within_block_sd_ln_tokens": round(sd_lntok, 5),
                "ln_tokens_obs": n_lntok,
                "ln_tokens_blocks": blk_lntok,
                "power_tokens_gmm_1_25x_r3": round(pwr_tok_r3, 4) if pwr_tok_r3 is not None else None,
                "power_tokens_gmm_1_25x_r4": round(pwr_tok_r4, 4) if pwr_tok_r4 is not None else None,
                "alpha_holm_worst": ALPHA_HOLM_WORST,
                "design_adaptation_recommendation": "CONSIDER_R3_TO_R4" if recommend_r4 else "KEEP_R3",
            },
        },
    }


def make_fixture_rows(surface: str = "conversation") -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    if surface == "conversation":
        models = [("gemini-4-neon-high", "frontier"), ("gemini-helium-high", "mid_cloud")]
        treats = ["H0_bare", "H1_v1", "H2_v5", "H3_v65", "S_len_ctrl"]
        tasks = ["pub-04_config_merge", "sp-03_approval_expiry", "pub-05_mvcc_kv", "pub-06_incremental_dag"]
        blocks = [1, 2]  # 60/120 style 50% check uses subset or 80
    else:
        models = [
            ("deepseek-coder-6.7b-q4km", "local_7b"),
            ("qwen2.5-coder-7b-q2k", "local_7b"),
            ("qwen2.5-coder-7b-q4km", "local_7b"),
            ("qwen2.5-coder-7b-q8_0", "local_7b"),
        ]
        treats = ["raw", "curated", "overscaffolded", "S_len_ctrl_prompt"]
        tasks = ["pub-04_config_merge", "sp-03_approval_expiry", "pub-05_mvcc_kv", "pub-06_incremental_dag"]
        blocks = [1, 2]

    seq = 0
    for b in blocks:
        for m, tier in models:
            for t_idx, task in enumerate(tasks):
                for tr_idx, tr in enumerate(treats):
                    seq += 1
                    if surface == "conversation" and seq > 60:
                        continue
                    if surface == "coding" and seq > 96:
                        continue
                    # Synthetic varied scores with zero leak
                    score = round(((t_idx + tr_idx + b) % 5) / 4.0, 6)
                    rows.append({
                        "protocol_surface": surface,
                        "model_key": m,
                        "model_capability_tier": tier,
                        "task_id": task,
                        "treatment": tr,
                        "block_id": b,
                        "run_state": "completed",
                        "valid_completed": True,
                        "model_driver_mismatch": False,
                        "tokens_availability": "proxy_exact" if surface == "coding" else "exact",
                        "total_tokens": 20000 + (seq % 7) * 800,
                        "attempts": 2 if surface == "coding" else 1,
                        "proxy_calls": 2 if surface == "coding" else 0,
                        "proxy_log_path": "/tmp/proxy.jsonl" if surface == "coding" else None,
                        "wall_seconds": 100.0 + (seq % 5) * 2.0,
                        "duration_ms": 96000.0 + (seq % 5) * 2000.0,
                        "runner_error": None,
                        "censor_reason": None,
                        "visible_tampered": False,
                        "noise_files_in_diff": [],
                        "hidden_score": score,
                    })
    return rows


def run_self_test() -> int:
    forbidden_output_tokens = [
        "H0_bare", "H1_v1", "H2_v5", "H3_v65", "S_len_ctrl",
        "raw", "curated", "overscaffolded", "S_len_ctrl_prompt",
        "p-value", "p_value", "treatment_mean", "difference",
    ]
    failures: list[str] = []

    for surf in ("conversation", "coding"):
        rows = make_fixture_rows(surf)
        rep = run_health_check(rows, salt="selftest-salt-20261225")
        if rep["overall_status"] != "PASS":
            failures.append(f"Healthy {surf} fixture failed: {rep}")
        rendered = json.dumps(rep)
        for bad in forbidden_output_tokens:
            if bad in rendered:
                failures.append(f"Blinding leak in {surf} report: found {bad!r}")

    # Fault 1: >10% non-exogenous censoring
    f1 = make_fixture_rows("conversation")
    for i in range(10):
        f1[i]["run_state"] = "timeout"
        f1[i]["valid_completed"] = False
    r1 = run_health_check(f1, salt="s1")
    if r1["gates"]["gate1_censoring"]["status"] != "FAIL":
        failures.append("Fault 1 (censoring >=10%) did not FAIL gate1")

    # Fault 2: driver drift
    f2 = make_fixture_rows("conversation")
    f2[0]["model_driver_mismatch"] = True
    r2 = run_health_check(f2, salt="s2")
    if r2["gates"]["gate4_driver_drift"]["status"] != "FAIL":
        failures.append("Fault 2 (driver drift) did not FAIL gate4")

    # Fault 3: noise files in diff
    f3 = make_fixture_rows("coding")
    f3[3]["noise_files_in_diff"] = ["__pycache__/mod.cpython-314.pyc"]
    r3 = run_health_check(f3, salt="s3")
    if r3["gates"]["gate5_grader_workspace_integrity"]["status"] != "FAIL":
        failures.append("Fault 3 (noise file) did not FAIL gate5")

    # Fault 4: coding missing proxy match
    f4 = make_fixture_rows("coding")
    f4[0]["proxy_calls"] = 1
    f4[0]["attempts"] = 3
    r4 = run_health_check(f4, salt="s4")
    if r4["gates"]["gate2_telemetry_completeness"]["status"] != "FAIL":
        failures.append("Fault 4 (proxy mismatch) did not FAIL gate2")

    # Fault 5: timer drift > 25s
    f5 = make_fixture_rows("conversation")
    for i in range(10):
        f5[i]["wall_seconds"] = 200.0
        f5[i]["duration_ms"] = 100000.0
    r5 = run_health_check(f5, salt="s5")
    if r5["gates"]["gate3_timer_stream_integrity"]["status"] != "FAIL":
        failures.append("Fault 5 (timer drift) did not FAIL gate3")

    if failures:
        print("SELF-TEST FAILED:")
        for f in failures:
            print(f"  - {f}")
        return 1
    print("interim_health_check --self-test: PASS (2 blinded 50% fixtures passed, zero blinding leaks, 5/5 gate faults caught)")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=None, help="Phase 2 JSONL file")
    parser.add_argument("--salt", default=None, help="Optional blinding salt (random if omitted)")
    parser.add_argument("--blinded", action="store_true", default=True, help="Blinded mode (always enforced)")
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()

    if args.self_test:
        return run_self_test()

    if args.input is None:
        parser.error("Provide --input <file.jsonl> or --self-test")

    if not args.input.is_file():
        print(f"Missing input file: {args.input}", file=sys.stderr)
        return 1

    rows = [
        json.loads(ln)
        for ln in args.input.read_text(encoding="utf-8").splitlines()
        if ln.strip()
    ]
    salt = args.salt or secrets.token_hex(16)
    report = run_health_check(rows, salt=salt)
    print(json.dumps(report, indent=2))
    return 0 if report.get("overall_status") == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
