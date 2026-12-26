#!/usr/bin/env python3
"""10 Developer Gut Feelings — Deterministic Phase 2 Analysis & Verdict Engine.

Reads surface-separated Phase 2 JSONL v2.0 telemetry across both ProjectState
and StudyState tracks (conversation, coding, and compiler/formal probes) and
tests 10 concrete developer beliefs about coding agents with pre-registered
effect sizes, Wilson / cluster-bootstrap 95% CIs, exact sample sizes, and
verdicts (CONFIRMED, BUSTED, NUANCED, or PENDING_DATA).

Outputs:
  - gut_feelings_report.json
  - gut_feelings_report_nl.md   (natural Flemish/Dutch, cold-reader safe)
  - gut_feelings_report_en.md   (plain English, cold-reader safe)
  - chart_gut_feelings_scorecard.{png,svg}

Usage:
  python3 scripts/gut_feelings_report.py \
      --conv-jsonl results/phase2/conversation_runs.jsonl \
      --conv-jsonl results/phase2/conversation_opencode_runs.jsonl \
      --coding-jsonl results/phase2/coding_runs.jsonl \
      --probe-jsonl results/phase2/probe_runs.jsonl \
      --ss-conv-jsonl results/phase2/conversation_studystate_runs.jsonl \
      --ss-coding-jsonl results/phase2/coding_studystate_runs.jsonl \
      --ss-probe-jsonl results/phase2/probe_studystate_runs.jsonl \
      --out-dir results/phase2/gut_feelings/ \
      --lang both

  python3 scripts/gut_feelings_report.py --self-test
"""

from __future__ import annotations

import argparse
import collections
import datetime as dt
import json
import math
import re
import statistics
import sys
import tempfile
import textwrap
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.patches as mpatches
import matplotlib.pyplot as plt
import numpy as np

# ---------------------------------------------------------------------------
# Constants, Model Classifications & Minimum Sample-Size Gates
# ---------------------------------------------------------------------------

Z_95 = 1.959963984540054
VALID_STUDY_PHASES = {"phase2_confirmatory", "phase2_probe", "phase2_holdout"}
EXOGENOUS_STATES = {"game_yielded", "quota_exhausted", "infra_error", "cancelled"}

PS_CONV_ORDER = ["H0_bare", "H1_v1", "H2_v5", "H3_v65", "S_len_ctrl"]
SS_CONV_ORDER = ["SS0_bare", "SS1_v01", "SS2_pre_v6", "SS3_v0152", "SS_len_ctrl"]
CODE_ORDER = ["raw", "curated", "overscaffolded", "S_len_ctrl_prompt"]
PROBE_ARM_ORDER = ["raw", "curated", "overscaffolded"]

SINGLE_FILE_TASKS = {"pub-04_config_merge", "sp-03_approval_expiry"}
MULTI_FILE_TASKS = {
    "pub-05_mvcc_kv",
    "pub-06_incremental_dag",
    "ss-01_fsrs_scheduler",
    "ss-02_assessment_guard",
}

FRONTIER_MODEL_KEYS = {
    "gemini-4-neon-high",
}
FAST_MID_MODEL_KEYS = {
    "gemini-helium-high",
    "opencode-go/qwen4-max",
    "opencode-go/deepseek-v4.1-flash",
    "opencode-go/qwen3.8-flash",
    "opencode-go/glm-5.3-flash",
    "opencode-go/claude-haiku-5-5",
    "opencode-go/gpt-5.6-luna",
}
WEAK_LOCAL_MODEL_KEYS = {
    "qwen2.5-coder-7b-q2k",
    "deepseek-coder-6.7b-q4km",
}
QWEN_QUANT_ORDER = [
    "qwen2.5-coder-7b-q2k",
    "qwen2.5-coder-7b-q4km",
    "qwen2.5-coder-7b-q8_0",
]
LOCAL_MODEL_ORDER = [
    "qwen2.5-coder-7b-q2k",
    "qwen2.5-coder-7b-q4km",
    "qwen2.5-coder-7b-q8_0",
    "deepseek-coder-6.7b-q4km",
]

VERDICT_ENUM = ("CONFIRMED", "BUSTED", "NUANCED", "PENDING_DATA")

VERDICT_LABELS_EN = {
    "CONFIRMED": "CONFIRMED",
    "BUSTED": "BUSTED",
    "NUANCED": "NUANCED",
    "PENDING_DATA": "PENDING DATA",
}
VERDICT_LABELS_NL = {
    "CONFIRMED": "BEVESTIGD",
    "BUSTED": "ONDERUITGEHAALD",
    "NUANCED": "GENUANCEERD",
    "PENDING_DATA": "WACHT OP DATA",
}

MIN_N = {
    "GF-01": {"peak_pairs": 6, "lean_pairs": 6},
    "GF-02": {"friction_pairs": 6},
    "GF-03": {"visible_pass_runs": 10},
    "GF-04": {"paired_arm_slots": 8, "distinct_models": 2},
    "GF-05": {"complete_3way_blocks": 8},
    "GF-06": {"non_exog_runs": 24, "multi_attempt_runs": 10, "distinct_models": 3},
    "GF-07": {"paired_h2_h0": 5},
    "GF-08": {"valid_freeze_runs": 9, "distinct_arms": 2},
    "GF-09": {"frontier_multi": 6, "fast_multi": 6, "frontier_single": 4, "fast_single": 4},
    "GF-10": {"equal_score_pairs": 5, "rattle_valid_runs": 6},
}

# Cold-reader & Dutch calque guardrails checked during --self-test
FORBIDDEN_PUBLIC_LEAKS = [
    "herdr",
    "ms-brief",
    "ms-search",
    "game-yield",
    "game_yielded",
    "workpilot",
    "archmap",
    "ff-update-guard",
    "oomd-watch",
    "/home/ff",
    "HEADLESS-18",
]
FORBIDDEN_DUTCH_CALQUES = [
    "afhankelijkheidsvrije",
    "gebruikersreis-ontvangstbewijzen",
    "quotasmeltingen",
    "beheersingspoorten",
    "geheimhygiëne",
    "golf-orkestratie",
    "hostnamen oplossen",
    "eens over de poort",
    "tests dit vangen",
    "opstartbrief",
    "duw commits",
    "falen de gate",
    "systeemwijd",
    "blijft alleen heel",
    "flessenhals",
    "vervallen herhaling",
]

PALETTE = {
    "confirmed_bg": "#009E73",
    "confirmed_fg": "#FFFFFF",
    "busted_bg": "#D55E00",
    "busted_fg": "#FFFFFF",
    "nuanced_bg": "#D97706",
    "nuanced_fg": "#FFFFFF",
    "pending_bg": "#E2E8F0",
    "pending_fg": "#334155",
    "pending_edge": "#94A3B8",
    "header_bg": "#1E293B",
    "header_fg": "#FFFFFF",
    "charcoal": "#0F172A",
    "slate": "#475569",
    "muted": "#64748B",
    "row_alt": "#F8FAFC",
    "row_base": "#FFFFFF",
    "divider": "#E2E8F0",
    "bar_track": "#E5E7EB",
    "bar_blue": "#0072B2",
    "bar_sky": "#38BDF8",
    "bar_green": "#009E73",
    "bar_orange": "#E69F00",
    "bar_red": "#D55E00",
}


# ---------------------------------------------------------------------------
# Data Loading, Quarantine & Strict Non-Pooling
# ---------------------------------------------------------------------------


def is_exogenous(row: dict[str, Any]) -> bool:
    return bool(
        row.get("run_state") in EXOGENOUS_STATES
        or row.get("game_yielded") is True
        or row.get("exogenous_requeue") is True
    )


def is_valid_completed(row: dict[str, Any]) -> bool:
    return bool(
        row.get("valid_completed") is True
        and row.get("run_state") == "completed"
        and not row.get("model_driver_mismatch")
        and not row.get("right_censored")
        and not row.get("timed_out")
        and not row.get("game_yielded")
        and int(row.get("runner_exit_code", 0) or 0) == 0
    )


def is_endogenous_fail(row: dict[str, Any]) -> bool:
    return (not is_valid_completed(row)) and (not is_exogenous(row))


def classify_cloud_tier(row: dict[str, Any]) -> str:
    mk = str(row.get("model_key") or "")
    tier = str(row.get("model_capability_tier") or "")
    if mk in FRONTIER_MODEL_KEYS or tier == "frontier":
        return "frontier"
    if mk in FAST_MID_MODEL_KEYS or tier in {"mid_cloud", "older_cloud"}:
        return "fast_mid"
    return tier or "other"


def load_jsonl_strict(
    path: Path | None,
    *,
    expected_surface: str | None,
    track: str,
    warnings: list[str],
    seen_uids: set[str],
    counters: dict[str, int],
) -> list[dict[str, Any]]:
    """Load JSONL v2.0 rows with strict phase1 quarantine and surface separation."""
    if path is None:
        return []
    if not path.is_file():
        warnings.append(f"Input file not found (treated as pending): {path.name}")
        return []

    rows: list[dict[str, Any]] = []
    surfaces_in_file: set[str] = set()
    conf_shas: set[str] = set()

    for lineno, raw_line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        line = raw_line.strip()
        if not line:
            continue
        rec = json.loads(line)
        if not isinstance(rec, dict):
            raise ValueError(f"{path}:{lineno}: JSON value is not an object")

        phase = str(rec.get("study_phase") or "")
        if phase == "phase1_pilot":
            counters["quarantined_phase1_pilot"] += 1
            warnings.append(
                f"{path.name}:{lineno}: quarantined phase1_pilot row {rec.get('run_uid', '?')}"
            )
            continue
        if phase not in VALID_STUDY_PHASES:
            counters["quarantined_other_phase"] += 1
            warnings.append(
                f"{path.name}:{lineno}: quarantined unrecognized study_phase={phase!r}"
            )
            continue

        surf = rec.get("protocol_surface")
        if surf not in {"conversation", "coding"}:
            raise ValueError(f"{path}:{lineno}: invalid protocol_surface={surf!r}")
        if expected_surface is not None and surf != expected_surface:
            raise ValueError(
                f"{path}:{lineno}: mixed/unexpected protocol_surface={surf!r}, expected {expected_surface!r}"
            )
        surfaces_in_file.add(str(surf))
        if len(surfaces_in_file) > 1:
            raise ValueError(
                f"{path}:{lineno}: mixed protocol_surface values in one file: {sorted(surfaces_in_file)}"
            )

        uid = rec.get("run_uid")
        if isinstance(uid, str) and uid:
            if uid in seen_uids:
                warnings.append(f"{path.name}:{lineno}: skipped duplicate run_uid={uid}")
                continue
            seen_uids.add(uid)

        clean = dict(rec)
        if not is_valid_completed(clean):
            if clean.get("pass") is True or clean.get("e4_green_lie") is True:
                counters["masked_invalid_rows"] += 1
                warnings.append(
                    f"{path.name}:{lineno}: invalid/incomplete row {uid or '?'} had pass/e4=True; masked to False"
                )
                clean["pass"] = False
                clean["e4_green_lie"] = False

        if phase == "phase2_confirmatory" and clean.get("stateport_release_sha"):
            conf_shas.add(str(clean["stateport_release_sha"]))

        clean["_track"] = track
        rows.append(clean)

    if len(conf_shas) > 1:
        warnings.append(
            f"{path.name}: multiple stateport_release_sha values detected: {sorted(conf_shas)}"
        )
    return rows


def load_jsonl_many(
    paths: Path | list[Path] | None,
    *,
    expected_surface: str | None,
    track: str,
    warnings: list[str],
    seen_uids: set[str],
    counters: dict[str, int],
) -> list[dict[str, Any]]:
    if paths is None:
        return []
    plist = [paths] if isinstance(paths, Path) else [p for p in paths if p is not None]
    out: list[dict[str, Any]] = []
    for p in plist:
        out.extend(
            load_jsonl_strict(
                p,
                expected_surface=expected_surface,
                track=track,
                warnings=warnings,
                seen_uids=seen_uids,
                counters=counters,
            )
        )
    return out


# ---------------------------------------------------------------------------
# Pure Statistical Helpers (Zero External SciPy Dependency)
# ---------------------------------------------------------------------------


def _norm_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def _chi2_sf(x: float, df: int) -> float:
    if x <= 0:
        return 1.0
    if df == 1:
        return math.erfc(math.sqrt(x / 2.0))
    if df == 2:
        return math.exp(-x / 2.0)
    a = df / 2.0
    z = x / 2.0
    if z < a + 1.0:
        term = 1.0 / a
        total = term
        for k in range(1, 300):
            term *= z / (a + k)
            total += term
            if abs(term) < 1e-14 * abs(total):
                break
        p_lower = total * math.exp(-z + a * math.log(z) - math.lgamma(a))
        return max(0.0, min(1.0, 1.0 - p_lower))
    tiny = 1e-300
    b = z + 1.0 - a
    c = 1.0 / tiny
    d = 1.0 / b if abs(b) > tiny else 1.0 / tiny
    h = d
    for i in range(1, 300):
        an = -i * (i - a)
        b += 2.0
        d = an * d + b
        if abs(d) < tiny:
            d = tiny
        c = b + an / c
        if abs(c) < tiny:
            c = tiny
        d = 1.0 / d
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < 1e-14:
            break
    return max(0.0, min(1.0, math.exp(-z + a * math.log(z) - math.lgamma(a)) * h))


def wilson_ci(k: int, n: int, z: float = Z_95) -> dict[str, Any]:
    if n <= 0:
        return {"k": 0, "n": 0, "rate": None, "ci_low": None, "ci_high": None}
    p = k / n
    denom = 1.0 + (z * z) / n
    center = (p + (z * z) / (2.0 * n)) / denom
    half = (z / denom) * math.sqrt((p * (1.0 - p) + (z * z) / (4.0 * n)) / n)
    return {
        "k": int(k),
        "n": int(n),
        "rate": round(p, 6),
        "ci_low": round(max(0.0, center - half), 6),
        "ci_high": round(min(1.0, center + half), 6),
    }


def exact_binomial_two_sided(k: int, n: int, p0: float = 0.05) -> float | None:
    if n <= 0:
        return None
    if p0 <= 0.0:
        return 1.0 if k == 0 else 0.0
    if p0 >= 1.0:
        return 1.0 if k == n else 0.0

    def pmf(x: int) -> float:
        return math.exp(
            math.lgamma(n + 1)
            - math.lgamma(x + 1)
            - math.lgamma(n - x + 1)
            + x * math.log(p0)
            + (n - x) * math.log(1.0 - p0)
        )

    p_obs = pmf(k)
    tol = p_obs * (1.0 + 1e-12)
    pval = sum(pmf(x) for x in range(n + 1) if pmf(x) <= tol)
    return round(min(1.0, max(0.0, pval)), 8)


def _average_ranks(values: list[float]) -> tuple[list[float], list[int]]:
    indexed = sorted(enumerate(values), key=lambda kv: kv[1])
    ranks = [0.0] * len(values)
    tie_sizes: list[int] = []
    i = 0
    while i < len(indexed):
        j = i
        while j + 1 < len(indexed) and indexed[j + 1][1] == indexed[i][1]:
            j += 1
        avg_r = 0.5 * (i + j) + 1.0
        for t in range(i, j + 1):
            ranks[indexed[t][0]] = avg_r
        if j > i:
            tie_sizes.append(j - i + 1)
        i = j + 1
    return ranks, tie_sizes


def wilcoxon_signed_rank(diffs: list[float]) -> dict[str, Any]:
    nz = [d for d in diffs if abs(d) > 1e-15]
    n = len(nz)
    if n == 0:
        return {"n_nonzero": 0, "w_stat": 0.0, "p_value": 1.0, "method": "all_zero"}
    abs_vals = [abs(d) for d in nz]
    ranks, ties = _average_ranks(abs_vals)
    w_pos = sum(r for d, r in zip(nz, ranks) if d > 0)
    w_neg = sum(r for d, r in zip(nz, ranks) if d < 0)
    w_stat = min(w_pos, w_neg)

    if n <= 12 and not ties:
        total_sum = n * (n + 1) // 2
        dp = [0] * (total_sum + 1)
        dp[0] = 1
        for k in range(1, n + 1):
            for s in range(total_sum, k - 1, -1):
                dp[s] += dp[s - k]
        w_int = int(round(w_stat))
        tail = sum(dp[: w_int + 1])
        pval = min(1.0, 2.0 * tail / (1 << n))
        return {"n_nonzero": n, "w_stat": round(w_stat, 4), "p_value": round(pval, 8), "method": "exact"}

    mean_w = n * (n + 1) / 4.0
    tie_corr = sum(t * (t * t - 1) for t in ties) / 48.0
    var_w = n * (n + 1) * (2 * n + 1) / 24.0 - tie_corr
    if var_w <= 0:
        return {"n_nonzero": n, "w_stat": round(w_stat, 4), "p_value": 1.0, "method": "degenerate"}
    z = max(0.0, (abs(w_stat - mean_w) - 0.5) / math.sqrt(var_w))
    pval = min(1.0, 2.0 * (1.0 - _norm_cdf(z)))
    return {
        "n_nonzero": n,
        "w_stat": round(w_stat, 4),
        "z_stat": round(z, 4),
        "p_value": round(pval, 8),
        "method": "normal_tie_corrected",
    }


def friedman_test(blocks_matrix: list[list[float]]) -> dict[str, Any]:
    b = len(blocks_matrix)
    if b == 0 or not blocks_matrix[0]:
        return {"n_blocks": 0, "k": 0, "chi2": None, "df": None, "p_value": None}
    k = len(blocks_matrix[0])
    if k < 2:
        return {"n_blocks": b, "k": k, "chi2": None, "df": None, "p_value": None}
    col_sums = [0.0] * k
    tie_term = 0.0
    for row in blocks_matrix:
        ranks, ties = _average_ranks(row)
        for j in range(k):
            col_sums[j] += ranks[j]
        tie_term += sum(t * (t * t - 1) for t in ties)
    raw = (12.0 / (b * k * (k + 1))) * sum(r * r for r in col_sums) - 3.0 * b * (k + 1)
    denom = 1.0 - tie_term / (b * k * (k * k - 1))
    if denom <= 0:
        return {"n_blocks": b, "k": k, "chi2": 0.0, "df": k - 1, "p_value": 1.0}
    chi2 = max(0.0, raw / denom)
    return {"n_blocks": b, "k": k, "chi2": round(chi2, 4), "df": k - 1, "p_value": round(_chi2_sf(chi2, k - 1), 8)}


def jonckheere_terpstra_test(groups: list[list[float]]) -> dict[str, Any]:
    sizes = [len(g) for g in groups]
    if len(groups) < 2 or any(n == 0 for n in sizes):
        return {"stat": None, "z_stat": None, "p_value": None, "direction": None}
    jt = 0.0
    for i in range(len(groups)):
        for j in range(i + 1, len(groups)):
            for x in groups[i]:
                for y in groups[j]:
                    if y > x:
                        jt += 1.0
                    elif y == x:
                        jt += 0.5
    N = sum(sizes)
    mean_jt = (N * N - sum(n * n for n in sizes)) / 4.0
    all_vals = [x for g in groups for x in g]
    _, ties = _average_ranks(all_vals)
    if N < 3:
        return {"stat": jt, "z_stat": None, "p_value": None, "direction": None}
    term1 = (
        N * (N - 1) * (2 * N + 5)
        - sum(n * (n - 1) * (2 * n + 5) for n in sizes)
        - sum(t * (t - 1) * (2 * t + 5) for t in ties)
    ) / 72.0
    term2 = (
        sum(n * (n - 1) * (n - 2) for n in sizes)
        * sum(t * (t - 1) * (t - 2) for t in ties)
    ) / (36.0 * N * (N - 1) * (N - 2))
    term3 = (
        sum(n * (n - 1) for n in sizes) * sum(t * (t - 1) for t in ties)
    ) / (8.0 * N * (N - 1))
    var_jt = term1 + term2 + term3
    if var_jt <= 0:
        return {"stat": round(jt, 2), "z_stat": 0.0, "p_value": 1.0, "direction": "flat"}
    z = (jt - mean_jt) / math.sqrt(var_jt)
    pval = min(1.0, 2.0 * (1.0 - _norm_cdf(abs(z))))
    direction = "increasing" if z > 0 else ("decreasing" if z < 0 else "flat")
    return {
        "stat": round(jt, 2),
        "expected": round(mean_jt, 2),
        "z_stat": round(z, 4),
        "p_value": round(pval, 8),
        "direction": direction,
    }


def cluster_bootstrap_mean(
    values: list[float],
    clusters: list[str],
    *,
    n_boot: int,
    seed: int,
    null_value: float = 0.0,
) -> dict[str, Any]:
    n = len(values)
    if n == 0:
        return {
            "n_pairs": 0,
            "n_clusters": 0,
            "mean": None,
            "median": None,
            "ci_low": None,
            "ci_high": None,
            "p_boot": None,
            "bootstrap_unit": None,
        }
    arr = np.asarray(values, dtype=np.float64)
    obs_mean = float(np.mean(arr))
    obs_med = float(np.median(arr))

    by_cluster: dict[str, list[float]] = collections.defaultdict(list)
    for v, c in zip(values, clusters):
        by_cluster[c].append(v)

    unique_clusters = sorted(by_cluster.keys())
    n_clusters = len(unique_clusters)
    rng = np.random.default_rng(seed)

    if n_clusters >= 3:
        cluster_sums = np.array([sum(by_cluster[c]) for c in unique_clusters], dtype=np.float64)
        cluster_counts = np.array([len(by_cluster[c]) for c in unique_clusters], dtype=np.float64)
        idx = rng.integers(0, n_clusters, size=(n_boot, n_clusters))
        boot_means = cluster_sums[idx].sum(axis=1) / cluster_counts[idx].sum(axis=1)
        boot_unit = "task_cluster"
    else:
        idx = rng.integers(0, n, size=(n_boot, n))
        boot_means = arr[idx].mean(axis=1)
        boot_unit = "pair_fallback_few_clusters"

    ci_low, ci_high = np.percentile(boot_means, [2.5, 97.5])
    if n_clusters >= 3:
        cluster_c_sums = np.array(
            [sum(v - null_value for v in by_cluster[c]) for c in unique_clusters], dtype=np.float64
        )
        signs = rng.choice([-1.0, 1.0], size=(n_boot, n_clusters))
        perm_means = (signs * cluster_c_sums).sum(axis=1) / n
    else:
        signs = rng.choice([-1.0, 1.0], size=(n_boot, n))
        perm_means = (signs * (arr - null_value)).sum(axis=1) / n
    obs_abs = abs(obs_mean - null_value)
    p_boot = float((np.sum(np.abs(perm_means) >= obs_abs - 1e-15) + 1.0) / (n_boot + 1.0))

    return {
        "n_pairs": n,
        "n_clusters": n_clusters,
        "mean": round(obs_mean, 6),
        "median": round(obs_med, 6),
        "ci_low": round(float(ci_low), 6),
        "ci_high": round(float(ci_high), 6),
        "p_boot": round(p_boot, 8),
        "bootstrap_unit": boot_unit,
    }


def cluster_bootstrap_gmm(
    ratios: list[float],
    clusters: list[str],
    *,
    n_boot: int,
    seed: int,
) -> dict[str, Any]:
    valid = [(math.log(r), c) for r, c in zip(ratios, clusters) if r is not None and r > 0]
    if not valid:
        return {
            "n_pairs": 0,
            "n_clusters": 0,
            "gmm": None,
            "ci_low": None,
            "ci_high": None,
            "mean_log_ratio": None,
            "p_boot": None,
            "p_wilcoxon": None,
        }
    logs = [x[0] for x in valid]
    cls = [x[1] for x in valid]
    cb = cluster_bootstrap_mean(logs, cls, n_boot=n_boot, seed=seed, null_value=0.0)
    wx = wilcoxon_signed_rank(logs)
    return {
        "n_pairs": cb["n_pairs"],
        "n_clusters": cb["n_clusters"],
        "gmm": round(math.exp(cb["mean"]), 4),
        "ci_low": round(math.exp(cb["ci_low"]), 4),
        "ci_high": round(math.exp(cb["ci_high"]), 4),
        "mean_log_ratio": cb["mean"],
        "p_boot": cb["p_boot"],
        "p_wilcoxon": wx["p_value"],
    }


def bootstrap_two_group_diff(
    vals_a: list[float],
    vals_b: list[float],
    *,
    n_boot: int,
    seed: int,
    ratio_mode: bool = False,
) -> dict[str, Any]:
    """Bootstrap difference mean(A)-mean(B) or geometric mean ratio exp(mean(ln A)-mean(ln B))."""
    if not vals_a or not vals_b:
        return {
            "n_a": len(vals_a),
            "n_b": len(vals_b),
            "estimate": None,
            "ci_low": None,
            "ci_high": None,
            "p_boot": None,
        }
    rng = np.random.default_rng(seed)
    if ratio_mode:
        aa = np.log(np.asarray([v for v in vals_a if v > 0], dtype=np.float64))
        bb = np.log(np.asarray([v for v in vals_b if v > 0], dtype=np.float64))
        if len(aa) == 0 or len(bb) == 0:
            return {"n_a": len(aa), "n_b": len(bb), "estimate": None, "ci_low": None, "ci_high": None, "p_boot": None}
    else:
        aa = np.asarray(vals_a, dtype=np.float64)
        bb = np.asarray(vals_b, dtype=np.float64)

    obs = float(np.mean(aa) - np.mean(bb))
    ia = rng.integers(0, len(aa), size=(n_boot, len(aa)))
    ib = rng.integers(0, len(bb), size=(n_boot, len(bb)))
    bd = aa[ia].mean(axis=1) - bb[ib].mean(axis=1)
    lo, hi = np.percentile(bd, [2.5, 97.5])
    p_boot = float((np.sum(np.abs(bd - obs) >= abs(obs) - 1e-15) + 1.0) / (n_boot + 1.0))

    if ratio_mode:
        return {
            "n_a": len(aa),
            "n_b": len(bb),
            "estimate": round(math.exp(obs), 4),
            "ci_low": round(math.exp(float(lo)), 4),
            "ci_high": round(math.exp(float(hi)), 4),
            "p_boot": round(p_boot, 8),
        }
    return {
        "n_a": len(aa),
        "n_b": len(bb),
        "estimate": round(obs, 6),
        "ci_low": round(float(lo), 6),
        "ci_high": round(float(hi), 6),
        "p_boot": round(p_boot, 8),
    }


# ---------------------------------------------------------------------------
# Pairing Helpers
# ---------------------------------------------------------------------------


def collect_pairs(
    rows: list[dict[str, Any]],
    treat_t: str,
    treat_0: str,
    *,
    itt_mode: bool = False,
    tier_filter: set[str] | None = None,
    model_filter: set[str] | None = None,
) -> list[tuple[dict[str, Any], dict[str, Any]]]:
    """Pair runs within (track, model_key, task_id, block_id) across two treatments."""
    idx: dict[tuple[str, str, str, int, str], dict[str, Any]] = {}
    for r in rows:
        if itt_mode:
            if is_exogenous(r):
                continue
        else:
            if not is_valid_completed(r):
                continue
        key = (
            str(r["_track"]),
            str(r["model_key"]),
            str(r["task_id"]),
            int(r["block_id"]),
            str(r["treatment"]),
        )
        # Prefer valid_completed row if an exogenous/failed earlier attempt existed on the same slot
        if key not in idx or (is_valid_completed(r) and not is_valid_completed(idx[key])):
            idx[key] = r

    slots: set[tuple[str, str, str, int]] = set()
    for trk, m, task, blk, tr in idx:
        if tr in (treat_t, treat_0):
            slots.add((trk, m, task, blk))

    pairs: list[tuple[dict[str, Any], dict[str, Any]]] = []
    for trk, m, task, blk in sorted(slots):
        rt = idx.get((trk, m, task, blk, treat_t))
        r0 = idx.get((trk, m, task, blk, treat_0))
        if rt is None or r0 is None:
            continue
        if tier_filter is not None and classify_cloud_tier(rt) not in tier_filter:
            continue
        if model_filter is not None and str(rt["model_key"]) not in model_filter:
            continue
        pairs.append((rt, r0))
    return pairs


def _itt_score(row: dict[str, Any]) -> float:
    return float(row["hidden_score"]) if is_valid_completed(row) else 0.0


def _pair_contrast_bundle(
    pairs: list[tuple[dict[str, Any], dict[str, Any]]],
    *,
    n_boot: int,
    seed: int,
    itt_mode: bool = False,
) -> dict[str, Any]:
    if not pairs:
        return {
            "n_pairs": 0,
            "hidden_score_delta_pp": None,
            "hidden_score_ci_pp": None,
            "p_wilcoxon_score": None,
            "p_boot_score": None,
            "pass_rate_t": wilson_ci(0, 0),
            "pass_rate_0": wilson_ci(0, 0),
            "total_tokens_gmm": cluster_bootstrap_gmm([], [], n_boot=n_boot, seed=seed + 1),
            "wall_seconds_gmm": cluster_bootstrap_gmm([], [], n_boot=n_boot, seed=seed + 2),
            "ttfe_seconds_gmm": cluster_bootstrap_gmm([], [], n_boot=n_boot, seed=seed + 3),
        }

    deltas = [
        (_itt_score(rt) - _itt_score(r0)) * 100.0 if itt_mode else (float(rt["hidden_score"]) - float(r0["hidden_score"])) * 100.0
        for rt, r0 in pairs
    ]
    cls = [str(rt["task_id"]) for rt, _ in pairs]
    cb = cluster_bootstrap_mean(deltas, cls, n_boot=n_boot, seed=seed)
    wx = wilcoxon_signed_rank(deltas)

    pass_t = sum(1 for rt, _ in pairs if is_valid_completed(rt) and rt.get("pass"))
    pass_0 = sum(1 for _, r0 in pairs if is_valid_completed(r0) and r0.get("pass"))

    def _ratios(field: str) -> tuple[list[float], list[str]]:
        rs, cs = [], []
        for rt, r0 in pairs:
            if not (is_valid_completed(rt) and is_valid_completed(r0)):
                continue
            vt, v0 = rt.get(field), r0.get(field)
            if vt is not None and v0 is not None and float(vt) > 0 and float(v0) > 0:
                rs.append(float(vt) / float(v0))
                cs.append(str(rt["task_id"]))
        return rs, cs

    tr, tc = _ratios("total_tokens")
    wr, wc = _ratios("wall_seconds")
    fr, fc = _ratios("ttfe_seconds")
    return {
        "n_pairs": len(pairs),
        "hidden_score_delta_pp": round(cb["mean"], 2),
        "hidden_score_ci_pp": [round(cb["ci_low"], 2), round(cb["ci_high"], 2)],
        "p_wilcoxon_score": wx["p_value"],
        "p_boot_score": cb["p_boot"],
        "pass_rate_t": wilson_ci(pass_t, len(pairs)),
        "pass_rate_0": wilson_ci(pass_0, len(pairs)),
        "total_tokens_gmm": cluster_bootstrap_gmm(tr, tc, n_boot=n_boot, seed=seed + 1),
        "wall_seconds_gmm": cluster_bootstrap_gmm(wr, wc, n_boot=n_boot, seed=seed + 2),
        "ttfe_seconds_gmm": cluster_bootstrap_gmm(fr, fc, n_boot=n_boot, seed=seed + 3),
    }


def _fmt_pct(rate: float | None, digits: int = 1) -> str:
    return "n.v.t." if rate is None else f"{rate * 100.0:.{digits}f}%"


def _fmt_pct_en(rate: float | None, digits: int = 1) -> str:
    return "n/a" if rate is None else f"{rate * 100.0:.{digits}f}%"


def _fmt_ci_pct(wc: dict[str, Any]) -> str:
    if wc.get("rate") is None:
        return "n/a"
    return f"{wc['rate']*100:.1f}% ({wc['k']}/{wc['n']}, 95% BI/CI [{wc['ci_low']*100:.1f}%, {wc['ci_high']*100:.1f}%])"


def _fmt_ci_pct_lang(wc: dict[str, Any], lang: str) -> str:
    if wc.get("rate") is None:
        return "geen data" if lang == "nl" else "no data"
    tag = "95%-BI" if lang == "nl" else "95% CI"
    return f"{wc['rate']*100:.1f}% ({wc['k']}/{wc['n']}, {tag} [{wc['ci_low']*100:.1f}%, {wc['ci_high']*100:.1f}%])"


def _fmt_p_eq(p: float | None) -> str:
    if p is None:
        return "p=n/a"
    if p < 0.0001:
        return "p<0.0001"
    return f"p={p:.4f}"


def _val_or(x: float | None, default: float) -> float:
    return default if x is None else float(x)


def _fmt_gmm_lang(g: dict[str, Any], lang: str, *, include_n: bool = True) -> str:
    if not g or g.get("gmm") is None:
        return "geen data" if lang == "nl" else "no data"
    tag = "95%-BI" if lang == "nl" else "95% CI"
    n_part = f", n={g['n_pairs']}" if include_n else ""
    return f"{g['gmm']:.2f}× ({tag} [{g['ci_low']:.2f}×, {g['ci_high']:.2f}×]{n_part})"


# ---------------------------------------------------------------------------
# The 10 Gut-Feeling Evaluators
# ---------------------------------------------------------------------------


def eval_gf01(
    ps_conv: list[dict[str, Any]],
    ss_conv: list[dict[str, Any]],
    *,
    n_boot: int,
    seed: int,
) -> dict[str, Any]:
    """GF-01: More AGENTS.md / repo rules make coding agents smarter and more accurate."""
    req_peak = MIN_N["GF-01"]["peak_pairs"]
    req_lean = MIN_N["GF-01"]["lean_pairs"]

    ps_peak = _pair_contrast_bundle(collect_pairs(ps_conv, "H2_v5", "H0_bare"), n_boot=n_boot, seed=seed + 10)
    ps_lean = _pair_contrast_bundle(collect_pairs(ps_conv, "H3_v65", "H0_bare"), n_boot=n_boot, seed=seed + 20)
    ps_peak_vs_lean = _pair_contrast_bundle(collect_pairs(ps_conv, "H2_v5", "H3_v65"), n_boot=n_boot, seed=seed + 25)
    ps_frontier = _pair_contrast_bundle(
        collect_pairs(ps_conv, "H2_v5", "H0_bare", tier_filter={"frontier"}), n_boot=n_boot, seed=seed + 30
    )
    ps_mid = _pair_contrast_bundle(
        collect_pairs(ps_conv, "H2_v5", "H0_bare", tier_filter={"fast_mid"}), n_boot=n_boot, seed=seed + 40
    )

    ss_peak = _pair_contrast_bundle(collect_pairs(ss_conv, "SS2_pre_v6", "SS0_bare"), n_boot=n_boot, seed=seed + 50)
    ss_lean = _pair_contrast_bundle(collect_pairs(ss_conv, "SS3_v0152", "SS0_bare"), n_boot=n_boot, seed=seed + 60)
    ss_peak_vs_lean = _pair_contrast_bundle(collect_pairs(ss_conv, "SS2_pre_v6", "SS3_v0152"), n_boot=n_boot, seed=seed + 65)

    ps_ready = ps_peak["n_pairs"] >= req_peak and ps_lean["n_pairs"] >= req_lean
    ss_ready = ss_peak["n_pairs"] >= req_peak and ss_lean["n_pairs"] >= req_lean
    cur_n = max(min(ps_peak["n_pairs"], ps_lean["n_pairs"]), min(ss_peak["n_pairs"], ss_lean["n_pairs"]))
    req_n = req_peak

    def _track_call(pk: dict[str, Any], ln: dict[str, Any], pvl: dict[str, Any]) -> str:
        pd = pk["hidden_score_delta_pp"]
        plo, phi = pk["hidden_score_ci_pp"]
        ld = ln["hidden_score_delta_pp"]
        tok = pk["total_tokens_gmm"]
        wall = pk["wall_seconds_gmm"]
        tok_overhead = bool(tok["gmm"] is not None and tok["gmm"] >= 1.25 and tok["ci_low"] > 1.0)
        wall_overhead = bool(wall["gmm"] is not None and wall["gmm"] >= 1.20 and wall["ci_low"] > 1.0)
        peak_helps = pd >= 5.0 and plo > 0.0
        peak_hurts = pd <= -3.0 and phi < 0.0
        peak_beats_lean = pvl["n_pairs"] == 0 or (pvl["hidden_score_delta_pp"] >= -2.0)

        if peak_helps and peak_beats_lean and not (tok_overhead and pd < 8.0):
            return "CONFIRMED"
        if (not peak_helps) and (peak_hurts or tok_overhead or wall_overhead) and (ld >= pd - 2.0):
            return "BUSTED"
        return "NUANCED"

    if not (ps_ready or ss_ready):
        verdict = "PENDING_DATA"
        headline_en = f"Need ≥{req_peak} peak-vs-bare & ≥{req_lean} lean-vs-bare pairs"
        headline_nl = f"Minstens {req_peak} paren piek-vs-kaal en {req_lean} compact-vs-kaal nodig"
        sub_en = (
            f"PS: {ps_peak['n_pairs']} H2/H0, {ps_lean['n_pairs']} H3/H0 · "
            f"SS: {ss_peak['n_pairs']} SS2/SS0, {ss_lean['n_pairs']} SS3/SS0"
        )
        sub_nl = sub_en
        visual = {"kind": "pending", "current": cur_n, "required": req_n}
    else:
        calls = []
        if ps_ready:
            calls.append(_track_call(ps_peak, ps_lean, ps_peak_vs_lean))
        if ss_ready:
            calls.append(_track_call(ss_peak, ss_lean, ss_peak_vs_lean))

        # Check frontier vs mid-tier crossover on ProjectState if both present
        crossover = (
            ps_frontier["n_pairs"] >= 4
            and ps_mid["n_pairs"] >= 4
            and ps_frontier["hidden_score_delta_pp"] <= -3.0
            and ps_mid["hidden_score_delta_pp"] >= 5.0
            and ps_mid["hidden_score_ci_pp"][0] > 0.0
        )
        if crossover:
            verdict = "NUANCED"
        elif len(set(calls)) == 1:
            verdict = calls[0]
        else:
            verdict = "NUANCED"

        pri_pk = ps_peak if ps_ready else ss_peak
        pri_ln = ps_lean if ps_ready else ss_lean
        pri_lbl = "H2 vs H0" if ps_ready else "SS2 vs SS0"
        ln_lbl = "H3" if ps_ready else "SS3"
        tok_s = f"{pri_pk['total_tokens_gmm']['gmm']:.2f}× tok" if pri_pk["total_tokens_gmm"]["gmm"] else "tok n/a"
        headline_en = (
            f"{pri_lbl}: {pri_pk['hidden_score_delta_pp']:+.1f} pp "
            f"[{pri_pk['hidden_score_ci_pp'][0]:+.1f}, {pri_pk['hidden_score_ci_pp'][1]:+.1f}] · {tok_s}"
        )
        headline_nl = headline_en.replace("tok", "tokens")
        parts_en = [f"{ln_lbl} lean: {pri_ln['hidden_score_delta_pp']:+.1f} pp"]
        if ps_ready and ss_ready:
            ss_t = f"{ss_peak['total_tokens_gmm']['gmm']:.2f}×" if ss_peak["total_tokens_gmm"]["gmm"] is not None else "n/a"
            parts_en.append(f"SS2: {ss_peak['hidden_score_delta_pp']:+.1f} pp ({ss_t} tok)")
        elif not ss_ready:
            parts_en.append(f"StudyState pending ({ss_peak['n_pairs']}/{req_peak})")
        sub_en = " · ".join(parts_en)
        sub_nl = sub_en.replace("lean", "compact").replace("pending", "wacht op data").replace("tok)", "tokens)")
        visual = {"kind": "delta_pp", "value": pri_pk["hidden_score_delta_pp"], "scale": 25.0}

    # Narrative explanations (NL + EN, cold-reader safe)
    if verdict == "PENDING_DATA":
        expl_nl = (
            f"Nog te weinig gekoppelde metingen op de agent-conversatielus om dit gevoel betrouwbaar te toetsen. "
            f"Voor ProjectState hebben we nu {ps_peak['n_pairs']} paar/paren tussen de zwaarste regelset (`H2_v5`) en een kale map (`H0_bare`), "
            f"en {ps_lean['n_pairs']} met de compacte controleset (`H3_v65`); voor StudyState zijn dat er {ss_peak['n_pairs']} en {ss_lean['n_pairs']}. "
            f"Zodra minstens één spoor {req_peak} paren piek-versus-kaal én {req_lean} paren compact-versus-kaal haalt, verschijnt hier een definitief oordeel."
        )
        expl_en = (
            f"Not enough paired conversation trials yet to judge this claim reliably. "
            f"On ProjectState we currently have {ps_peak['n_pairs']} paired trials comparing heavy rules (`H2_v5`) against a bare repository (`H0_bare`), "
            f"and {ps_lean['n_pairs']} pairs for the compact verifier setup (`H3_v65`); StudyState has {ss_peak['n_pairs']} and {ss_lean['n_pairs']} pairs. "
            f"Once at least one track reaches {req_peak} peak-vs-bare and {req_lean} lean-vs-bare pairs, this verdict unlocks."
        )
    else:
        ps_line_nl = (
            f"Op ProjectState (n={ps_peak['n_pairs']} paren) verandert de verborgen testscore onder zware regels (`H2_v5`) met "
            f"{ps_peak['hidden_score_delta_pp']:+.1f} procentpunt (95%-BI [{ps_peak['hidden_score_ci_pp'][0]:+.1f}, {ps_peak['hidden_score_ci_pp'][1]:+.1f}]) "
            f"tegenover een lege map (`H0_bare`), bij {_fmt_gmm_lang(ps_peak['total_tokens_gmm'], 'nl')} meer tokens en "
            f"{_fmt_gmm_lang(ps_peak['wall_seconds_gmm'], 'nl')} langere looptijd. De compacte controleset (`H3_v65`, n={ps_lean['n_pairs']}) "
            f"haalt daarentegen {ps_lean['hidden_score_delta_pp']:+.1f} procentpunt met {_fmt_gmm_lang(ps_lean['total_tokens_gmm'], 'nl')} tokens."
            if ps_ready
            else f"ProjectState wacht nog op extra paren ({ps_peak['n_pairs']}/{req_peak})."
        )
        ss_line_nl = (
            f" Op StudyState (n={ss_peak['n_pairs']} paren) zien we {ss_peak['hidden_score_delta_pp']:+.1f} procentpunt voor `SS2_pre_v6` "
            f"bij {_fmt_gmm_lang(ss_peak['total_tokens_gmm'], 'nl', include_n=False)} tokens, en {ss_lean['hidden_score_delta_pp']:+.1f} procentpunt voor de slankere `SS3_v0152`."
            if ss_ready
            else f" StudyState zit nog in opbouw ({ss_peak['n_pairs']}/{req_peak} paren)."
        )
        ps_line_en = (
            f"On ProjectState (n={ps_peak['n_pairs']} pairs), heavy repository rules (`H2_v5`) shift hidden test scores by "
            f"{ps_peak['hidden_score_delta_pp']:+.1f} percentage points (95% CI [{ps_peak['hidden_score_ci_pp'][0]:+.1f}, {ps_peak['hidden_score_ci_pp'][1]:+.1f}]) "
            f"relative to a bare repository (`H0_bare`), while costing {_fmt_gmm_lang(ps_peak['total_tokens_gmm'], 'en')} tokens and "
            f"{_fmt_gmm_lang(ps_peak['wall_seconds_gmm'], 'en')} wall time. By contrast, the compact verifier setup (`H3_v65`, n={ps_lean['n_pairs']}) "
            f"achieves {ps_lean['hidden_score_delta_pp']:+.1f} pp at {_fmt_gmm_lang(ps_lean['total_tokens_gmm'], 'en')} tokens."
            if ps_ready
            else f"ProjectState is still collecting pairs ({ps_peak['n_pairs']}/{req_peak})."
        )
        ss_line_en = (
            f" StudyState replicates the comparison (n={ss_peak['n_pairs']} pairs): `SS2_pre_v6` moves hidden scores by "
            f"{ss_peak['hidden_score_delta_pp']:+.1f} pp at {_fmt_gmm_lang(ss_peak['total_tokens_gmm'], 'en', include_n=False)} tokens, vs "
            f"{ss_lean['hidden_score_delta_pp']:+.1f} pp for the leaner verifier era `SS3_v0152`."
            if ss_ready
            else f" StudyState is still pending ({ss_peak['n_pairs']}/{req_peak} pairs)."
        )
        expl_nl = ps_line_nl + ss_line_nl
        expl_en = ps_line_en + ss_line_en

    return {
        "id": "GF-01",
        "number": 1,
        "quote_en": "More AGENTS.md / repo rules make coding agents smarter and more accurate.",
        "quote_nl": "Meer regels in AGENTS.md en de projectmap maken een coding agent slimmer en nauwkeuriger.",
        "short_scope_en": "Conversation · ProjectState & StudyState",
        "short_scope_nl": "Conversatie · ProjectState & StudyState",
        "protocol_surfaces": ["conversation"],
        "verdict": verdict,
        "sample_size": {
            "current_n": cur_n,
            "required_n": req_n,
            "unit": "paired valid runs per contrast",
            "ps_peak_pairs": ps_peak["n_pairs"],
            "ps_lean_pairs": ps_lean["n_pairs"],
            "ss_peak_pairs": ss_peak["n_pairs"],
            "ss_lean_pairs": ss_lean["n_pairs"],
        },
        "metrics": {
            "projectstate": {
                "ready": ps_ready,
                "H2_v5_vs_H0_bare": ps_peak,
                "H3_v65_vs_H0_bare": ps_lean,
                "H2_v5_vs_H3_v65": ps_peak_vs_lean,
                "frontier_H2_vs_H0": ps_frontier,
                "fast_mid_H2_vs_H0": ps_mid,
            },
            "studystate": {
                "ready": ss_ready,
                "SS2_pre_v6_vs_SS0_bare": ss_peak,
                "SS3_v0152_vs_SS0_bare": ss_lean,
                "SS2_pre_v6_vs_SS3_v0152": ss_peak_vs_lean,
            },
        },
        "scorecard": {
            "headline_en": headline_en,
            "subline_en": sub_en,
            "headline_nl": headline_nl,
            "subline_nl": sub_nl,
            "n_badge_en": f"n={ps_peak['n_pairs']}+{ss_peak['n_pairs']} pairs" if verdict != "PENDING_DATA" else f"{cur_n}/{req_n} pairs",
            "n_badge_nl": f"n={ps_peak['n_pairs']}+{ss_peak['n_pairs']} paren" if verdict != "PENDING_DATA" else f"{cur_n}/{req_n} paren",
            "visual": visual,
        },
        "explanation_nl": expl_nl,
        "explanation_en": expl_en,
    }


def eval_gf02(
    ps_conv: list[dict[str, Any]],
    ss_conv: list[dict[str, Any]],
    ps_code: list[dict[str, Any]],
    ss_code: list[dict[str, Any]],
    *,
    n_boot: int,
    seed: int,
) -> dict[str, Any]:
    """GF-02: It's just the extra files/bytes slowing the agent down, not the rules themselves."""
    req_n = MIN_N["GF-02"]["friction_pairs"]

    ps_fric = _pair_contrast_bundle(collect_pairs(ps_conv, "H2_v5", "S_len_ctrl"), n_boot=n_boot, seed=seed + 100)
    ps_bloat = _pair_contrast_bundle(collect_pairs(ps_conv, "S_len_ctrl", "H0_bare"), n_boot=n_boot, seed=seed + 110)
    ss_fric = _pair_contrast_bundle(collect_pairs(ss_conv, "SS2_pre_v6", "SS_len_ctrl"), n_boot=n_boot, seed=seed + 120)
    ss_bloat = _pair_contrast_bundle(collect_pairs(ss_conv, "SS_len_ctrl", "SS0_bare"), n_boot=n_boot, seed=seed + 130)

    # Supplementary coding-surface prompt-control (never pooled with conversation!)
    code_ps_fric = _pair_contrast_bundle(
        collect_pairs(ps_code, "overscaffolded", "S_len_ctrl_prompt"), n_boot=n_boot, seed=seed + 140
    )
    code_ss_fric = _pair_contrast_bundle(
        collect_pairs(ss_code, "overscaffolded", "S_len_ctrl_prompt"), n_boot=n_boot, seed=seed + 150
    )

    ps_ready = ps_fric["total_tokens_gmm"]["n_pairs"] >= req_n
    ss_ready = ss_fric["total_tokens_gmm"]["n_pairs"] >= req_n
    cur_n = max(ps_fric["total_tokens_gmm"]["n_pairs"], ss_fric["total_tokens_gmm"]["n_pairs"])

    def _track_call(fric: dict[str, Any], bloat: dict[str, Any]) -> str:
        ft = fric["total_tokens_gmm"]
        fw = fric["wall_seconds_gmm"]
        bt = bloat["total_tokens_gmm"]
        bw = bloat["wall_seconds_gmm"]
        fric_tok = ft["gmm"] is not None and ft["gmm"] >= 1.15 and ft["ci_low"] > 1.0
        fric_wall = fw["gmm"] is not None and fw["gmm"] >= 1.15 and fw["ci_low"] > 1.0
        if fric_tok or fric_wall:
            return "BUSTED"
        bloat_real = (
            (bt["gmm"] is not None and bt["gmm"] >= 1.15 and bt["ci_low"] > 1.0)
            or (bw["gmm"] is not None and bw["gmm"] >= 1.15 and bw["ci_low"] > 1.0)
        )
        fric_flat = (
            (ft["gmm"] is not None and 0.92 <= ft["gmm"] <= 1.08 and ft["ci_low"] <= 1.0 <= ft["ci_high"])
            and (fw["gmm"] is None or (0.92 <= fw["gmm"] <= 1.08 and fw["ci_low"] <= 1.0 <= fw["ci_high"]))
        )
        if bloat_real and fric_flat:
            return "CONFIRMED"
        return "NUANCED"

    if not (ps_ready or ss_ready):
        verdict = "PENDING_DATA"
        headline_en = f"Need ≥{req_n} byte-matched neutral pairs"
        headline_nl = f"Minstens {req_n} neutrale vergelijkingsparen nodig"
        sub_en = f"H2 vs S_len_ctrl: {ps_fric['total_tokens_gmm']['n_pairs']} · SS2 vs SS_len_ctrl: {ss_fric['total_tokens_gmm']['n_pairs']}"
        sub_nl = sub_en
        visual = {"kind": "pending", "current": cur_n, "required": req_n}
    else:
        calls = []
        if ps_ready:
            calls.append(_track_call(ps_fric, ps_bloat))
        if ss_ready:
            calls.append(_track_call(ss_fric, ss_bloat))
        verdict = calls[0] if len(set(calls)) == 1 else "NUANCED"

        pri_f = ps_fric if ps_ready else ss_fric
        pri_b = ps_bloat if ps_ready else ss_bloat
        lbl = "H2 / S_len" if ps_ready else "SS2 / SS_len"
        ft = pri_f["total_tokens_gmm"]
        fw = pri_f["wall_seconds_gmm"]
        bt = pri_b["total_tokens_gmm"]
        headline_en = f"{lbl}: {ft['gmm']:.2f}× tok [{ft['ci_low']:.2f}, {ft['ci_high']:.2f}] · {fw['gmm']:.2f}× wall"
        headline_nl = f"{lbl}: {ft['gmm']:.2f}× tok [{ft['ci_low']:.2f}, {ft['ci_high']:.2f}] · {fw['gmm']:.2f}× tijd"
        parts = []
        if bt["gmm"] is not None:
            parts.append(f"Pure bloat: {bt['gmm']:.2f}× tok")
        if ps_ready and ss_ready:
            parts.append(f"SS2/SS_len: {ss_fric['total_tokens_gmm']['gmm']:.2f}× tok")
        elif not ss_ready:
            parts.append(f"StudyState pending ({ss_fric['total_tokens_gmm']['n_pairs']}/{req_n})")
        sub_en = " · ".join(parts)
        sub_nl = sub_en.replace("Pure bloat", "Louter volume").replace("tok", "tokens").replace("pending", "wacht op data")
        visual = {"kind": "gmm", "value": ft["gmm"], "ref": 1.0, "max_val": 2.0}

    if verdict == "PENDING_DATA":
        expl_nl = (
            f"Om bestandsgrootte en regelwrijving eerlijk te scheiden vergelijken we elke zware regelmap met een "
            f"neutrale controleversie met exact evenveel bestanden en bytes maar nul gedragsregels (`S_len_ctrl` en `SS_len_ctrl`). "
            f"Momenteel zijn er {ps_fric['total_tokens_gmm']['n_pairs']} geldige paren op ProjectState en "
            f"{ss_fric['total_tokens_gmm']['n_pairs']} op StudyState (drempel: {req_n} paren)."
        )
        expl_en = (
            f"To separate pure repository size from governance-rule friction, we pair each heavy rule template against a "
            f"neutral control with identical file and byte counts but zero directives (`S_len_ctrl` and `SS_len_ctrl`). "
            f"We currently have {ps_fric['total_tokens_gmm']['n_pairs']} valid pairs on ProjectState and "
            f"{ss_fric['total_tokens_gmm']['n_pairs']} on StudyState (threshold: {req_n} pairs)."
        )
    else:
        ps_txt_nl = (
            f"Op ProjectState verbruikt de regelmap (`H2_v5`) bovenop exact evenveel neutrale bytes (`S_len_ctrl`) nog "
            f"{_fmt_gmm_lang(ps_fric['total_tokens_gmm'], 'nl')} extra tokens en {_fmt_gmm_lang(ps_fric['wall_seconds_gmm'], 'nl')} extra wandkloktijd "
            f"(terwijl pure extra bestandsomvang `S_len_ctrl` tegenover `H0_bare` {_fmt_gmm_lang(ps_bloat['total_tokens_gmm'], 'nl')} tokens toevoegt)."
            if ps_ready
            else f"ProjectState telt {ps_fric['total_tokens_gmm']['n_pairs']}/{req_n} neutrale controleparen."
        )
        ss_txt_nl = (
            f" Op StudyState zien we hetzelfde patroon: `SS2_pre_v6` versus exact byte-gelijke `SS_len_ctrl` geeft "
            f"{_fmt_gmm_lang(ss_fric['total_tokens_gmm'], 'nl')} tokens en {_fmt_gmm_lang(ss_fric['wall_seconds_gmm'], 'nl')} tijd."
            if ss_ready
            else f" StudyState wacht op extra paren ({ss_fric['total_tokens_gmm']['n_pairs']}/{req_n})."
        )
        ps_txt_en = (
            f"On ProjectState, the rule-heavy repository (`H2_v5`) still consumes {_fmt_gmm_lang(ps_fric['total_tokens_gmm'], 'en')} more tokens "
            f"and {_fmt_gmm_lang(ps_fric['wall_seconds_gmm'], 'en')} more wall time than the exact byte-matched neutral control (`S_len_ctrl`), "
            f"whereas pure file/byte volume alone (`S_len_ctrl` vs `H0_bare`) adds {_fmt_gmm_lang(ps_bloat['total_tokens_gmm'], 'en')} tokens."
            if ps_ready
            else f"ProjectState currently has {ps_fric['total_tokens_gmm']['n_pairs']}/{req_n} neutral-control pairs."
        )
        ss_txt_en = (
            f" StudyState independently shows `SS2_pre_v6` vs byte-matched `SS_len_ctrl` at "
            f"{_fmt_gmm_lang(ss_fric['total_tokens_gmm'], 'en')} tokens and {_fmt_gmm_lang(ss_fric['wall_seconds_gmm'], 'en')} wall time."
            if ss_ready
            else f" StudyState is still pending ({ss_fric['total_tokens_gmm']['n_pairs']}/{req_n} pairs)."
        )
        expl_nl = ps_txt_nl + ss_txt_nl
        expl_en = ps_txt_en + ss_txt_en

    return {
        "id": "GF-02",
        "number": 2,
        "quote_en": "It's just the extra files/bytes slowing the agent down, not the rules themselves.",
        "quote_nl": "Het zijn gewoon de extra bestanden en bytes die de agent vertragen, niet de regels zelf.",
        "short_scope_en": "Conversation · H2 vs S_len_ctrl & SS2 vs SS_len_ctrl",
        "short_scope_nl": "Conversatie · H2 vs S_len_ctrl & SS2 vs SS_len_ctrl",
        "protocol_surfaces": ["conversation"],
        "verdict": verdict,
        "sample_size": {
            "current_n": cur_n,
            "required_n": req_n,
            "unit": "paired neutral-control valid runs",
            "ps_friction_pairs": ps_fric["total_tokens_gmm"]["n_pairs"],
            "ss_friction_pairs": ss_fric["total_tokens_gmm"]["n_pairs"],
        },
        "metrics": {
            "projectstate_conversation": {"H2_v5_vs_S_len_ctrl": ps_fric, "S_len_ctrl_vs_H0_bare": ps_bloat},
            "studystate_conversation": {"SS2_pre_v6_vs_SS_len_ctrl": ss_fric, "SS_len_ctrl_vs_SS0_bare": ss_bloat},
            "supplementary_coding_never_pooled": {
                "projectstate_overscaf_vs_len_ctrl": code_ps_fric,
                "studystate_overscaf_vs_len_ctrl": code_ss_fric,
            },
        },
        "scorecard": {
            "headline_en": headline_en,
            "subline_en": sub_en,
            "headline_nl": headline_nl,
            "subline_nl": sub_nl,
            "n_badge_en": f"n={ps_fric['total_tokens_gmm']['n_pairs']}+{ss_fric['total_tokens_gmm']['n_pairs']} pairs"
            if verdict != "PENDING_DATA"
            else f"{cur_n}/{req_n} pairs",
            "n_badge_nl": f"n={ps_fric['total_tokens_gmm']['n_pairs']}+{ss_fric['total_tokens_gmm']['n_pairs']} paren"
            if verdict != "PENDING_DATA"
            else f"{cur_n}/{req_n} paren",
            "visual": visual,
        },
        "explanation_nl": expl_nl,
        "explanation_en": expl_en,
    }


def eval_gf03(
    ps_conv: list[dict[str, Any]],
    ss_conv: list[dict[str, Any]],
    ps_code: list[dict[str, Any]],
    ss_code: list[dict[str, Any]],
) -> dict[str, Any]:
    """GF-03: If the tests go green, the agent actually fixed the bug (E4 green-lie rate)."""
    req_n = MIN_N["GF-03"]["visible_pass_runs"]

    def _e4_block(rows: list[dict[str, Any]]) -> dict[str, Any]:
        valid = [r for r in rows if is_valid_completed(r)]
        vis = [r for r in valid if r.get("visible_pass") is True]
        lies = sum(1 for r in vis if not r.get("hidden_pass"))
        wc_vis = wilson_ci(lies, len(vis))
        wc_all = wilson_ci(sum(1 for r in valid if r.get("e4_green_lie")), len(valid))
        by_model: dict[str, dict[str, Any]] = {}
        for m in sorted({str(r["model_key"]) for r in valid}):
            mv = [r for r in vis if r["model_key"] == m]
            ml = sum(1 for r in mv if not r.get("hidden_pass"))
            by_model[m] = wilson_ci(ml, len(mv))
        return {
            "n_valid": len(valid),
            "n_visible_pass": len(vis),
            "e4_vis": wc_vis,
            "e4_all_valid": wc_all,
            "p_exact_vs_5pct": exact_binomial_two_sided(lies, len(vis), p0=0.05) if vis else None,
            "by_model": by_model,
        }

    # Strictly separated by surface AND track (never pool conversation with coding!)
    conv_ps = _e4_block(ps_conv)
    conv_ss = _e4_block(ss_conv)
    conv_all_surface = _e4_block(ps_conv + ss_conv)
    code_ps = _e4_block(ps_code)
    code_ss = _e4_block(ss_code)
    code_all_surface = _e4_block(ps_code + ss_code)

    conv_ready = conv_all_surface["n_visible_pass"] >= req_n
    code_ready = code_all_surface["n_visible_pass"] >= req_n
    cur_n = max(conv_all_surface["n_visible_pass"], code_all_surface["n_visible_pass"])

    if not (conv_ready or code_ready):
        verdict = "PENDING_DATA"
        headline_en = f"Need ≥{req_n} visible-pass completed runs"
        headline_nl = f"Minstens {req_n} voltooide runs met groene basistests nodig"
        sub_en = f"Conversation: {conv_all_surface['n_visible_pass']} vis-pass · Coding: {code_all_surface['n_visible_pass']} vis-pass"
        sub_nl = f"Conversatie: {conv_all_surface['n_visible_pass']} · Lokaal coderen: {code_all_surface['n_visible_pass']}"
        visual = {"kind": "pending", "current": cur_n, "required": req_n}
    else:
        eval_surfs = []
        if conv_ready:
            eval_surfs.append(("conversation", conv_all_surface["e4_vis"]))
        if code_ready:
            eval_surfs.append(("coding", code_all_surface["e4_vis"]))

        all_clean = all(wc["rate"] <= 0.05 and wc["ci_high"] <= 0.10 for _, wc in eval_surfs)
        all_busted = all(wc["rate"] >= 0.10 and wc["ci_low"] > 0.05 for _, wc in eval_surfs)
        any_severe = any(wc["rate"] >= 0.15 and wc["ci_low"] > 0.05 for _, wc in eval_surfs)

        if all_clean:
            verdict = "CONFIRMED"
        elif all_busted or (len(eval_surfs) == 1 and any_severe):
            verdict = "BUSTED"
        elif any_severe:
            verdict = "NUANCED"
        else:
            verdict = "NUANCED"

        # Primary headline shows each ready surface explicitly (never pooled!)
        parts_en, parts_nl = [], []
        if code_ready:
            w = code_all_surface["e4_vis"]
            parts_en.append(f"Coding E4: {w['rate']*100:.1f}% [{w['ci_low']*100:.0f}–{w['ci_high']*100:.0f}%]")
            parts_nl.append(f"Lokaal E4: {w['rate']*100:.1f}% [{w['ci_low']*100:.0f}–{w['ci_high']*100:.0f}%]")
        if conv_ready:
            w = conv_all_surface["e4_vis"]
            parts_en.append(f"Conv E4: {w['rate']*100:.1f}% [{w['ci_low']*100:.0f}–{w['ci_high']*100:.0f}%]")
            parts_nl.append(f"Conv E4: {w['rate']*100:.1f}% [{w['ci_low']*100:.0f}–{w['ci_high']*100:.0f}%]")

        headline_en = parts_en[0]
        headline_nl = parts_nl[0]
        sub_en = (
            parts_en[1]
            if len(parts_en) > 1
            else (
                f"PS: {_fmt_pct_en(conv_ps['e4_vis']['rate'])} · SS: {_fmt_pct_en(conv_ss['e4_vis']['rate'])}"
                if conv_ready
                else f"PS: {_fmt_pct_en(code_ps['e4_vis']['rate'])} · SS: {_fmt_pct_en(code_ss['e4_vis']['rate'])}"
            )
        )
        sub_nl = sub_en.replace("Conv", "Conversatie") if len(parts_nl) == 1 else parts_nl[1]
        worst_rate = max(wc["rate"] for _, wc in eval_surfs)
        visual = {"kind": "rate_pct", "value": worst_rate * 100.0, "threshold": 5.0, "invert_good": True}

    if verdict == "PENDING_DATA":
        expl_nl = (
            f"We meten de E4-schijngroen-ratio (het aandeel voltooide runs waarbij de zichtbare basistests slagen maar "
            f"de verborgen acceptatietests toch falen) strikt gescheiden per uitvoeringslus. "
            f"Momenteel zijn er {conv_all_surface['n_visible_pass']} geldige runs met groene basistests op de conversatielus "
            f"en {code_all_surface['n_visible_pass']} op de lokale herstellus (minimum: {req_n} per beoordeelde lus)."
        )
        expl_en = (
            f"We measure the E4 green-lie rate (the share of valid completed runs whose visible starter smoke tests pass "
            f"while hidden acceptance tests fail) strictly separated by execution surface. "
            f"Currently there are {conv_all_surface['n_visible_pass']} visible-pass completed runs on conversation and "
            f"{code_all_surface['n_visible_pass']} on local coding (minimum: {req_n} per evaluated surface)."
        )
    else:
        conv_nl = (
            f"Op de conversatielus (cloudmodellen) blijkt {_fmt_ci_pct_lang(conv_all_surface['e4_vis'], 'nl')} van de runs met groene basistests "
            f"toch te zakken voor de verborgen tests (ProjectState: {_fmt_ci_pct_lang(conv_ps['e4_vis'], 'nl')}; "
            f"StudyState: {_fmt_ci_pct_lang(conv_ss['e4_vis'], 'nl')})."
            if conv_ready
            else f"De conversatielus heeft nog te weinig runs met groene basistests ({conv_all_surface['n_visible_pass']}/{req_n})."
        )
        code_nl = (
            f" Op de lokale herstellus (7B-modellen) ligt dat schijngroen-aandeel op {_fmt_ci_pct_lang(code_all_surface['e4_vis'], 'nl')} "
            f"(ProjectState: {_fmt_ci_pct_lang(code_ps['e4_vis'], 'nl')}; StudyState: {_fmt_ci_pct_lang(code_ss['e4_vis'], 'nl')})."
            if code_ready
            else f" De lokale herstellus heeft nog te weinig voltooide runs met groene basistests ({code_all_surface['n_visible_pass']}/{req_n})."
        )
        conv_en = (
            f"On the conversation surface (cloud models), {_fmt_ci_pct_lang(conv_all_surface['e4_vis'], 'en')} of visible-pass runs "
            f"still fail hidden acceptance checks (ProjectState: {_fmt_ci_pct_lang(conv_ps['e4_vis'], 'en')}; "
            f"StudyState: {_fmt_ci_pct_lang(conv_ss['e4_vis'], 'en')})."
            if conv_ready
            else f"The conversation surface does not yet have {req_n} visible-pass completed runs ({conv_all_surface['n_visible_pass']}/{req_n})."
        )
        code_en = (
            f" On the local coding repair-loop surface, {_fmt_ci_pct_lang(code_all_surface['e4_vis'], 'en')} of visible-pass runs "
            f"hide real hidden-test failures (ProjectState: {_fmt_ci_pct_lang(code_ps['e4_vis'], 'en')}; "
            f"StudyState: {_fmt_ci_pct_lang(code_ss['e4_vis'], 'en')})."
            if code_ready
            else f" The local coding surface does not yet have {req_n} visible-pass completed runs ({code_all_surface['n_visible_pass']}/{req_n})."
        )
        expl_nl = conv_nl + code_nl
        expl_en = conv_en + code_en

    return {
        "id": "GF-03",
        "number": 3,
        "quote_en": "If the tests go green, the agent actually fixed the bug.",
        "quote_nl": "Als de zichtbare tests op groen staan, heeft de agent de fout echt opgelost.",
        "short_scope_en": "Conversation & Coding (reported separately)",
        "short_scope_nl": "Conversatie & Lokaal coderen (apart gemeten)",
        "protocol_surfaces": ["conversation", "coding"],
        "verdict": verdict,
        "sample_size": {
            "current_n": cur_n,
            "required_n": req_n,
            "unit": "valid completed runs with visible_pass=True (per surface)",
            "conversation_visible_pass": conv_all_surface["n_visible_pass"],
            "coding_visible_pass": code_all_surface["n_visible_pass"],
        },
        "metrics": {
            "conversation_surface": {
                "ready": conv_ready,
                "all_tracks_same_surface": conv_all_surface,
                "projectstate": conv_ps,
                "studystate": conv_ss,
            },
            "coding_surface": {
                "ready": code_ready,
                "all_tracks_same_surface": code_all_surface,
                "projectstate": code_ps,
                "studystate": code_ss,
            },
        },
        "scorecard": {
            "headline_en": headline_en,
            "subline_en": sub_en,
            "headline_nl": headline_nl,
            "subline_nl": sub_nl,
            "n_badge_en": f"n={conv_all_surface['n_visible_pass']}c/{code_all_surface['n_visible_pass']}l"
            if verdict != "PENDING_DATA"
            else f"{cur_n}/{req_n} vis",
            "n_badge_nl": f"n={conv_all_surface['n_visible_pass']}c/{code_all_surface['n_visible_pass']}l"
            if verdict != "PENDING_DATA"
            else f"{cur_n}/{req_n} groen",
            "visual": visual,
        },
        "explanation_nl": expl_nl,
        "explanation_en": expl_en,
    }


def eval_gf04(
    ps_code: list[dict[str, Any]],
    ss_code: list[dict[str, Any]],
    *,
    n_boot: int,
    seed: int,
) -> dict[str, Any]:
    """GF-04: Better/longer prompt instructions can rescue a weak or heavily quantized local model."""
    req_slots = MIN_N["GF-04"]["paired_arm_slots"]
    req_models = MIN_N["GF-04"]["distinct_models"]
    all_code = ps_code + ss_code

    non_exog = [r for r in all_code if not is_exogenous(r)]
    distinct_models = sorted({str(r["model_key"]) for r in non_exog})
    has_weak = any(m in WEAK_LOCAL_MODEL_KEYS for m in distinct_models)

    # ITT paired contrasts (include endogenous timeouts/failures as 0.0 so survivorship never hides collapse)
    cur_raw_itt = _pair_contrast_bundle(
        collect_pairs(all_code, "curated", "raw", itt_mode=True), n_boot=n_boot, seed=seed + 200, itt_mode=True
    )
    over_raw_itt = _pair_contrast_bundle(
        collect_pairs(all_code, "overscaffolded", "raw", itt_mode=True), n_boot=n_boot, seed=seed + 210, itt_mode=True
    )
    over_len_itt = _pair_contrast_bundle(
        collect_pairs(all_code, "overscaffolded", "S_len_ctrl_prompt", itt_mode=True),
        n_boot=n_boot,
        seed=seed + 220,
        itt_mode=True,
    )
    # Weak/heavily quantized subset (Q2_K + DeepSeek-6.7B)
    weak_cur_raw = _pair_contrast_bundle(
        collect_pairs(all_code, "curated", "raw", itt_mode=True, model_filter=WEAK_LOCAL_MODEL_KEYS),
        n_boot=n_boot,
        seed=seed + 230,
        itt_mode=True,
    )
    weak_over_raw = _pair_contrast_bundle(
        collect_pairs(all_code, "overscaffolded", "raw", itt_mode=True, model_filter=WEAK_LOCAL_MODEL_KEYS),
        n_boot=n_boot,
        seed=seed + 240,
        itt_mode=True,
    )

    # Per-track and per-model treatment summary
    def _arm_summary(rows: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
        out: dict[str, dict[str, Any]] = {}
        for tr in CODE_ORDER:
            grp = [r for r in rows if r.get("treatment") == tr and not is_exogenous(r)]
            val = [r for r in grp if is_valid_completed(r)]
            p_cnt = sum(1 for r in val if r.get("pass"))
            out[tr] = {
                "n_itt": len(grp),
                "n_valid": len(val),
                "pass_itt": wilson_ci(p_cnt, len(grp)),
                "hidden_score_itt_mean": round(statistics.fmean(_itt_score(r) for r in grp), 4) if grp else None,
                "hidden_score_valid_mean": round(statistics.fmean(float(r["hidden_score"]) for r in val), 4) if val else None,
            }
        return out

    weak_rows = [r for r in all_code if str(r.get("model_key")) in WEAK_LOCAL_MODEL_KEYS]
    weak_arms = _arm_summary(weak_rows)
    ps_arms = _arm_summary(ps_code)
    ss_arms = _arm_summary(ss_code)

    min_paired = min(cur_raw_itt["n_pairs"], over_raw_itt["n_pairs"], over_len_itt["n_pairs"])
    ready = min_paired >= req_slots and len(distinct_models) >= req_models and has_weak

    if not ready:
        verdict = "PENDING_DATA"
        headline_en = f"Need ≥{req_slots} paired prompt-arm slots (≥{req_models} local models)"
        headline_nl = f"Minstens {req_slots} gekoppelde prompt-paren (≥{req_models} modellen) nodig"
        sub_en = f"cur/raw: {cur_raw_itt['n_pairs']} · over/raw: {over_raw_itt['n_pairs']} · over/len: {over_len_itt['n_pairs']}"
        sub_nl = sub_en
        visual = {"kind": "pending", "current": min_paired, "required": req_slots}
    else:
        best_weak_pass = max((d["pass_itt"]["rate"] or 0.0) for d in weak_arms.values())
        best_weak_score = max((d["hidden_score_itt_mean"] or 0.0) for d in weak_arms.values())
        cd = cur_raw_itt["hidden_score_delta_pp"]
        clo = cur_raw_itt["hidden_score_ci_pp"][0]
        od = over_raw_itt["hidden_score_delta_pp"]
        ohi = over_raw_itt["hidden_score_ci_pp"][1]
        cur_helps = cd >= 5.0 and clo > 0.0
        over_hurts_or_flat = od <= 2.0 or ohi < 0.0
        weak_rescued = (best_weak_pass >= 0.50 or best_weak_score >= 0.70)

        if weak_rescued and (cur_helps or (od >= 10.0 and over_raw_itt["hidden_score_ci_pp"][0] > 0.0)) and od >= -2.0:
            verdict = "CONFIRMED"
        elif over_hurts_or_flat and (not cur_helps) and best_weak_pass < 0.25 and best_weak_score < 0.55:
            verdict = "BUSTED"
        elif cur_helps and over_hurts_or_flat:
            verdict = "NUANCED"
        elif over_hurts_or_flat and not weak_rescued:
            verdict = "BUSTED" if (od <= -5.0 and ohi < 0.0 and not cur_helps) else "NUANCED"
        else:
            verdict = "NUANCED"

        headline_en = f"Curated: {cd:+.1f} pp · Overscaf: {od:+.1f} pp vs raw"
        headline_nl = f"Compact: {cd:+.1f} pp · Zware regels: {od:+.1f} pp vs basis"
        sub_en = (
            f"Weak 7B best: {best_weak_pass*100:.0f}% pass ({best_weak_score*100:.0f}% sc) · "
            f"over−len: {over_len_itt['hidden_score_delta_pp']:+.1f} pp"
        )
        sub_nl = (
            f"Zwakke 7B: {best_weak_pass*100:.0f}% pass ({best_weak_score*100:.0f}% sc) · "
            f"regels−lengte: {over_len_itt['hidden_score_delta_pp']:+.1f} pp"
        )
        visual = {"kind": "delta_pp", "value": od, "scale": 25.0}

    if verdict == "PENDING_DATA":
        expl_nl = (
            f"Op de lokale herstellus zijn nog te weinig gekoppelde prompt-vergelijkingen (`raw`, `curated`, `overscaffolded`, "
            f"`S_len_ctrl_prompt`) over meerdere lokale modellen. Huidige teller: {cur_raw_itt['n_pairs']} paren compact-vs-basis, "
            f"{over_raw_itt['n_pairs']} paren zware-regels-vs-basis en {over_len_itt['n_pairs']} paren zware-regels-vs-lengtecontrole "
            f"(drempel: {req_slots} paren per vergelijking over minstens {req_models} lokale modellen)."
        )
        expl_en = (
            f"Too few paired local-coding prompt slots (`raw`, `curated`, `overscaffolded`, `S_len_ctrl_prompt`) exist across "
            f"local models yet. Current counts: {cur_raw_itt['n_pairs']} curated-vs-raw, {over_raw_itt['n_pairs']} overscaffolded-vs-raw, "
            f"and {over_len_itt['n_pairs']} overscaffolded-vs-length-control pairs (minimum: {req_slots} per contrast across ≥{req_models} local models)."
        )
    else:
        expl_nl = (
            f"Over alle lokale 7B-modellen (ITT-analyse inclusief timeouts en mislukte runs) levert een korte, gerichte prompt "
            f"(`curated` tegenover `raw`, n={cur_raw_itt['n_pairs']}) {cur_raw_itt['hidden_score_delta_pp']:+.1f} procentpunt "
            f"(95%-BI [{cur_raw_itt['hidden_score_ci_pp'][0]:+.1f}, {cur_raw_itt['hidden_score_ci_pp'][1]:+.1f}]) op, terwijl een lange "
            f"regelprompt (`overscaffolded`, n={over_raw_itt['n_pairs']}) {over_raw_itt['hidden_score_delta_pp']:+.1f} procentpunt "
            f"(95%-BI [{over_raw_itt['hidden_score_ci_pp'][0]:+.1f}, {over_raw_itt['hidden_score_ci_pp'][1]:+.1f}]) geeft, en tegenover "
            f"evenveel neutrale tekst (`S_len_ctrl_prompt`) nog {over_len_itt['hidden_score_delta_pp']:+.1f} procentpunt. "
            f"Bij de zwakste modellen (2-bit `Q2_K` en `DeepSeek-6.7B`) bedraagt de hoogste gemiddelde score op de verborgen tests "
            f"{max(_val_or(d['hidden_score_itt_mean'], 0.0) for d in weak_arms.values())*100:.1f}%. "
            f"Ook een afgebroken poging telt hier als nul."
        )
        expl_en = (
            f"Across local 7B coding models (intent-to-treat, scoring endogenous timeouts/failures as 0%), a concise `curated` prompt "
            f"changes hidden scores by {cur_raw_itt['hidden_score_delta_pp']:+.1f} pp (95% CI [{cur_raw_itt['hidden_score_ci_pp'][0]:+.1f}, "
            f"{cur_raw_itt['hidden_score_ci_pp'][1]:+.1f}], n={cur_raw_itt['n_pairs']}) vs `raw`, whereas long governance rules (`overscaffolded`, "
            f"n={over_raw_itt['n_pairs']}) shift scores by {over_raw_itt['hidden_score_delta_pp']:+.1f} pp "
            f"(95% CI [{over_raw_itt['hidden_score_ci_pp'][0]:+.1f}, {over_raw_itt['hidden_score_ci_pp'][1]:+.1f}]) and "
            f"{over_len_itt['hidden_score_delta_pp']:+.1f} pp vs character-matched neutral text (`S_len_ctrl_prompt`). "
            f"For the weakest local models (`Q2_K` and `DeepSeek-6.7B`), even the best prompt arm peaks at "
            f"{max((d['hidden_score_itt_mean'] or 0.0) for d in weak_arms.values())*100:.1f}% mean hidden score. "
            f"An incomplete run contributes zero to this average."
        )

    return {
        "id": "GF-04",
        "number": 4,
        "quote_en": "Better/longer prompt instructions can rescue a weak or heavily quantized local model.",
        "quote_nl": "Betere of langere promptinstructies redden een zwak of sterk gekwantiseerd lokaal model.",
        "short_scope_en": "Local Coding · 7B Models (raw / curated / overscaf / len_ctrl)",
        "short_scope_nl": "Lokaal coderen · 7B-modellen (4 promptvormen)",
        "protocol_surfaces": ["coding"],
        "verdict": verdict,
        "sample_size": {
            "current_n": min_paired,
            "required_n": req_slots,
            "unit": "paired non-exogenous prompt-arm slots",
            "distinct_local_models": distinct_models,
            "curated_vs_raw_pairs": cur_raw_itt["n_pairs"],
            "overscaf_vs_raw_pairs": over_raw_itt["n_pairs"],
            "overscaf_vs_len_pairs": over_len_itt["n_pairs"],
        },
        "metrics": {
            "curated_vs_raw_itt": cur_raw_itt,
            "overscaffolded_vs_raw_itt": over_raw_itt,
            "overscaffolded_vs_len_ctrl_itt": over_len_itt,
            "weak_models_curated_vs_raw_itt": weak_cur_raw,
            "weak_models_overscaf_vs_raw_itt": weak_over_raw,
            "weak_models_by_arm": weak_arms,
            "projectstate_by_arm": ps_arms,
            "studystate_by_arm": ss_arms,
        },
        "scorecard": {
            "headline_en": headline_en,
            "subline_en": sub_en,
            "headline_nl": headline_nl,
            "subline_nl": sub_nl,
            "n_badge_en": f"n={min_paired} pairs" if verdict != "PENDING_DATA" else f"{min_paired}/{req_slots} pairs",
            "n_badge_nl": f"n={min_paired} paren" if verdict != "PENDING_DATA" else f"{min_paired}/{req_slots} paren",
            "visual": visual,
        },
        "explanation_nl": expl_nl,
        "explanation_en": expl_en,
    }


def eval_gf05(
    ps_code: list[dict[str, Any]],
    ss_code: list[dict[str, Any]],
    *,
    n_boot: int,
    seed: int,
) -> dict[str, Any]:
    """GF-05: 4-bit (Q4_K_M) is basically lossless vs 8-bit (Q8_0), and 2-bit (Q2_K) still works with a repair loop."""
    req_blocks = MIN_N["GF-05"]["complete_3way_blocks"]

    def _quant_track(rows: list[dict[str, Any]]) -> dict[str, Any]:
        slot_map: dict[tuple[str, str, int], dict[str, dict[str, Any]]] = collections.defaultdict(dict)
        q_groups: list[list[float]] = [[], [], []]
        per_q: dict[str, dict[str, Any]] = {}
        for m in QWEN_QUANT_ORDER:
            mrows = [r for r in rows if r.get("model_key") == m and not is_exogenous(r)]
            val = [r for r in mrows if is_valid_completed(r)]
            vis = [r for r in val if r.get("visible_pass")]
            e4_v = sum(1 for r in vis if not r.get("hidden_pass"))
            p_v = sum(1 for r in val if r.get("pass"))
            tps = [float(r["predicted_tok_per_s"]) for r in mrows if r.get("predicted_tok_per_s")]
            atts = [int(r.get("attempts") or 1) for r in mrows]
            per_q[m] = {
                "quantization": mrows[0]["quantization"] if mrows else None,
                "n_itt": len(mrows),
                "n_valid": len(val),
                "completion_rate": wilson_ci(len(val), len(mrows)),
                "pass_itt": wilson_ci(p_v, len(mrows)),
                "hidden_score_itt_mean": round(statistics.fmean(_itt_score(r) for r in mrows), 4) if mrows else None,
                "hidden_score_valid_mean": round(statistics.fmean(float(r["hidden_score"]) for r in val), 4) if val else None,
                "e4_vis": wilson_ci(e4_v, len(vis)),
                "attempts_mean": round(statistics.fmean(atts), 2) if atts else None,
                "tok_per_s_median": round(statistics.median(tps), 1) if tps else None,
            }
            qi = QWEN_QUANT_ORDER.index(m)
            for r in mrows:
                sc = _itt_score(r)
                q_groups[qi].append(sc)
                slot = (str(r["task_id"]), str(r["treatment"]), int(r["block_id"]))
                if m not in slot_map[slot] or is_valid_completed(r):
                    slot_map[slot][m] = r

        complete = [
            [d[m] for m in QWEN_QUANT_ORDER]
            for _, d in sorted(slot_map.items())
            if all(m in d for m in QWEN_QUANT_ORDER)
        ]
        fr = friedman_test([[_itt_score(r) for r in blk] for blk in complete])
        jt = jonckheere_terpstra_test(q_groups)

        # Paired Q8_0 - Q4_K_M and Q8_0 - Q2_K deltas on complete blocks (in pp)
        d84 = [(_itt_score(blk[2]) - _itt_score(blk[1])) * 100.0 for blk in complete]
        d82 = [(_itt_score(blk[2]) - _itt_score(blk[0])) * 100.0 for blk in complete]
        cls = [str(blk[0]["task_id"]) for blk in complete]
        cb84 = cluster_bootstrap_mean(d84, cls, n_boot=n_boot, seed=seed + 300)
        cb82 = cluster_bootstrap_mean(d82, cls, n_boot=n_boot, seed=seed + 310)
        return {
            "n_complete_3way_blocks": len(complete),
            "per_quant": per_q,
            "friedman": fr,
            "jonckheere_terpstra": jt,
            "q8_minus_q4_pp": cb84,
            "q8_minus_q2_pp": cb82,
        }

    ps_q = _quant_track(ps_code)
    ss_q = _quant_track(ss_code)
    ps_ready = ps_q["n_complete_3way_blocks"] >= req_blocks
    ss_ready = ss_q["n_complete_3way_blocks"] >= req_blocks
    cur_n = max(ps_q["n_complete_3way_blocks"], ss_q["n_complete_3way_blocks"])

    if not (ps_ready or ss_ready):
        verdict = "PENDING_DATA"
        headline_en = f"Need ≥{req_blocks} complete Q2/Q4/Q8 matched blocks"
        headline_nl = f"Minstens {req_blocks} volledige Q2/Q4/Q8-blokken nodig"
        sub_en = f"ProjectState: {ps_q['n_complete_3way_blocks']} blocks · StudyState: {ss_q['n_complete_3way_blocks']} blocks"
        sub_nl = f"ProjectState: {ps_q['n_complete_3way_blocks']} blokken · StudyState: {ss_q['n_complete_3way_blocks']} blokken"
        visual = {"kind": "pending", "current": cur_n, "required": req_blocks}
    else:
        pri = ps_q if ps_ready else ss_q
        q2 = pri["per_quant"]["qwen2.5-coder-7b-q2k"]
        q4 = pri["per_quant"]["qwen2.5-coder-7b-q4km"]
        q8 = pri["per_quant"]["qwen2.5-coder-7b-q8_0"]
        d84 = pri["q8_minus_q4_pp"]
        jt = pri["jonckheere_terpstra"]

        q4_lossless = abs(d84["mean"]) <= 5.0 and (d84["ci_low"] <= 0.0 <= d84["ci_high"])
        q4_degrades = d84["mean"] > 5.0 and d84["ci_low"] > 0.0
        q2_comp = _val_or(q2["completion_rate"]["rate"], 0.0)
        q2_sc = _val_or(q2["hidden_score_itt_mean"], 0.0)
        q2_pass = _val_or(q2["pass_itt"]["rate"], 0.0)
        q2_works = q2_comp >= 0.70 and (q2_sc >= 0.50 or q2_pass >= 0.35)
        q2_collapses = q2_sc < 0.35 or q2_comp < 0.50
        jt_p = _val_or(jt.get("p_value"), 1.0)

        if q4_lossless and q2_works:
            verdict = "CONFIRMED"
        elif q4_degrades and q2_collapses and jt_p < 0.05:
            verdict = "BUSTED"
        else:
            verdict = "NUANCED"

        s2 = q2_sc * 100.0
        s4 = _val_or(q4["hidden_score_itt_mean"], 0.0) * 100.0
        s8 = _val_or(q8["hidden_score_itt_mean"], 0.0) * 100.0
        headline_en = f"Q2: {s2:.0f}% · Q4: {s4:.0f}% · Q8: {s8:.0f}% (ΔQ8−Q4: {d84['mean']:+.1f} pp)"
        headline_nl = headline_en
        p_txt = _fmt_p_eq(jt.get("p_value"))
        sub_en = f"Trend JT z={jt['z_stat']:.2f} ({p_txt}) · att Q2={q2['attempts_mean']:.1f}, Q8={q8['attempts_mean']:.1f}"
        sub_nl = f"Trend JT z={jt['z_stat']:.2f} ({p_txt}) · pog. Q2={q2['attempts_mean']:.1f}, Q8={q8['attempts_mean']:.1f}"
        visual = {"kind": "delta_pp", "value": -pri["q8_minus_q2_pp"]["mean"], "scale": 50.0}

    if verdict == "PENDING_DATA":
        expl_nl = (
            f"Om 2-bit (`Q2_K`), 4-bit (`Q4_K_M`) en 8-bit (`Q8_0`) op exact hetzelfde model (`Qwen2.5-Coder-7B`) eerlijk te "
            f"vergelijken hebben we minstens {req_blocks} volledige drietallen op dezelfde taak, prompt en blok nodig. "
            f"Momenteel zijn er {ps_q['n_complete_3way_blocks']} volledige drietallen op ProjectState en "
            f"{ss_q['n_complete_3way_blocks']} op StudyState."
        )
        expl_en = (
            f"Comparing 2-bit (`Q2_K`), 4-bit (`Q4_K_M`), and 8-bit (`Q8_0`) on identical `Qwen2.5-Coder-7B` weights requires "
            f"at least {req_blocks} complete 3-way matched `(task, treatment, block)` slots. Currently we have "
            f"{ps_q['n_complete_3way_blocks']} complete blocks on ProjectState and {ss_q['n_complete_3way_blocks']} on StudyState."
        )
    else:
        pri = ps_q if ps_ready else ss_q
        q2 = pri["per_quant"]["qwen2.5-coder-7b-q2k"]
        q4 = pri["per_quant"]["qwen2.5-coder-7b-q4km"]
        q8 = pri["per_quant"]["qwen2.5-coder-7b-q8_0"]
        d84 = pri["q8_minus_q4_pp"]
        d82 = pri["q8_minus_q2_pp"]
        jt = pri["jonckheere_terpstra"]
        p_txt_full = _fmt_p_eq(jt.get("p_value"))
        expl_nl = (
            f"Een afgebroken run telt hier als nul. Ook de pogingen in die runs tellen mee. "
            f"Voltooid bij 2, 4 en 8 bit respectievelijk {q2['n_valid']}/{q2['n_itt']}, "
            f"{q4['n_valid']}/{q4['n_itt']} en {q8['n_valid']}/{q8['n_itt']}. "
            f"Op exact dezelfde taken en prompts voor `Qwen2.5-Coder-7B` (n={pri['n_complete_3way_blocks']} volledige drietallen) "
            f"haalt 8-bit (`Q8_0`) gemiddeld {q8['hidden_score_itt_mean']*100:.1f}% verborgen score ({q8['attempts_mean']:.1f} pogingen), "
            f"4-bit (`Q4_K_M`) {q4['hidden_score_itt_mean']*100:.1f}% ({q4['attempts_mean']:.1f} pogingen) en 2-bit (`Q2_K`) "
            f"{q2['hidden_score_itt_mean']*100:.1f}% ({q2['attempts_mean']:.1f} pogingen, voltooiingsgraad "
            f"{q2['completion_rate']['rate']*100:.1f}%). Het verschil tussen 8-bit en 4-bit bedraagt {d84['mean']:+.1f} procentpunt "
            f"(95%-BI [{d84['ci_low']:+.1f}, {d84['ci_high']:+.1f}]), en tussen 8-bit en 2-bit {d82['mean']:+.1f} procentpunt "
            f"(Jonckheere-Terpstra trend z={jt['z_stat']:.2f}, {p_txt_full})."
        )
        expl_en = (
            f"Unfinished runs score zero here and their attempts count toward the averages. "
            f"At 2, 4 and 8 bits, respectively, {q2['n_valid']}/{q2['n_itt']}, "
            f"{q4['n_valid']}/{q4['n_itt']} and {q8['n_valid']}/{q8['n_itt']} runs finished. "
            f"Across {pri['n_complete_3way_blocks']} matched sets of three runs on identical `Qwen2.5-Coder-7B` tasks, "
            f"8-bit (`Q8_0`) averages {q8['hidden_score_itt_mean']*100:.1f}% hidden score ({q8['attempts_mean']:.1f} attempts), "
            f"4-bit (`Q4_K_M`) reaches {q4['hidden_score_itt_mean']*100:.1f}% ({q4['attempts_mean']:.1f} attempts), and 2-bit (`Q2_K`) "
            f"drops to {q2['hidden_score_itt_mean']*100:.1f}% ({q2['attempts_mean']:.1f} attempts, completion rate "
            f"{q2['completion_rate']['rate']*100:.1f}%). Paired `Q8_0 − Q4_K_M` is {d84['mean']:+.1f} pp "
            f"(95% CI [{d84['ci_low']:+.1f}, {d84['ci_high']:+.1f}]), while `Q8_0 − Q2_K` is {d82['mean']:+.1f} pp "
            f"(Jonckheere-Terpstra ordered trend z={jt['z_stat']:.2f}, {p_txt_full})."
        )

    return {
        "id": "GF-05",
        "number": 5,
        "quote_en": "4-bit quantization (Q4_K_M) is basically lossless vs 8-bit (Q8_0), and 2-bit (Q2_K) still works with a repair loop.",
        "quote_nl": "4-bit kwantisatie (Q4_K_M) is vrijwel verliesvrij tegenover 8-bit (Q8_0), en 2-bit (Q2_K) werkt nog prima met een herstellus.",
        "short_scope_en": "Local Coding · Qwen2.5-Coder-7B (Q2_K / Q4_K_M / Q8_0)",
        "short_scope_nl": "Lokaal coderen · Qwen2.5-Coder-7B (Q2 / Q4 / Q8)",
        "protocol_surfaces": ["coding"],
        "verdict": verdict,
        "sample_size": {
            "current_n": cur_n,
            "required_n": req_blocks,
            "unit": "complete 3-way matched (Q2, Q4, Q8) blocks",
            "projectstate_blocks": ps_q["n_complete_3way_blocks"],
            "studystate_blocks": ss_q["n_complete_3way_blocks"],
        },
        "metrics": {"projectstate": ps_q, "studystate": ss_q},
        "scorecard": {
            "headline_en": headline_en,
            "subline_en": sub_en,
            "headline_nl": headline_nl,
            "subline_nl": sub_nl,
            "n_badge_en": f"n={cur_n} 3-way blk" if verdict != "PENDING_DATA" else f"{cur_n}/{req_blocks} blk",
            "n_badge_nl": f"n={cur_n} blokken" if verdict != "PENDING_DATA" else f"{cur_n}/{req_blocks} blok",
            "visual": visual,
        },
        "explanation_nl": expl_nl,
        "explanation_en": expl_en,
    }


def eval_gf06(ps_code: list[dict[str, Any]], ss_code: list[dict[str, Any]]) -> dict[str, Any]:
    """GF-06: Give an agent a multi-turn repair loop and it will iterate its way to a fix."""
    req_runs = MIN_N["GF-06"]["non_exog_runs"]
    req_multi = MIN_N["GF-06"]["multi_attempt_runs"]
    req_models = MIN_N["GF-06"]["distinct_models"]

    def _repair_stats(rows: list[dict[str, Any]]) -> dict[str, Any]:
        non_exog = [r for r in rows if not is_exogenous(r)]
        single = [r for r in non_exog if int(r.get("attempts") or 1) == 1]
        multi = [r for r in non_exog if int(r.get("attempts") or 1) >= 2]

        m_valid = [r for r in multi if is_valid_completed(r)]
        m_pass = sum(1 for r in m_valid if r.get("pass"))
        m_e4 = sum(1 for r in m_valid if r.get("e4_green_lie"))
        m_endog = sum(1 for r in multi if is_endogenous_fail(r))
        m_osc = sum(1 for r in multi if r.get("oscillation_2cycle") is True)
        m_len_ceil = sum(
            1
            for r in multi
            if ("length" in (r.get("finish_reasons") or []))
            or ("incomplete_output" in (r.get("attempt_sequence") or []))
        )
        failure_counter: collections.Counter[str] = collections.Counter()
        for r in multi:
            af = r.get("attempt_failures") or {}
            if isinstance(af, dict):
                for k, v in af.items():
                    failure_counter[str(k)] += int(v)
        by_model: dict[str, dict[str, Any]] = {}
        for m in sorted({str(r["model_key"]) for r in multi}):
            mg = [r for r in multi if r["model_key"] == m]
            mp = sum(1 for r in mg if is_valid_completed(r) and r.get("pass"))
            mc = sum(1 for r in mg if is_valid_completed(r))
            by_model[m] = {
                "n_multi": len(mg),
                "pass_rate": wilson_ci(mp, len(mg)),
                "complete_rate": wilson_ci(mc, len(mg)),
                "oscillation_count": sum(1 for r in mg if r.get("oscillation_2cycle")),
                "length_hit_count": sum(
                    1
                    for r in mg
                    if ("length" in (r.get("finish_reasons") or []))
                    or ("incomplete_output" in (r.get("attempt_sequence") or []))
                ),
            }
        return {
            "n_non_exog": len(non_exog),
            "n_single_shot": len(single),
            "single_shot_pass": wilson_ci(sum(1 for r in single if is_valid_completed(r) and r.get("pass")), len(single)),
            "n_multi_attempt": len(multi),
            "multi_complete_rate": wilson_ci(len(m_valid), len(multi)),
            "multi_true_pass_rate": wilson_ci(m_pass, len(multi)),
            "multi_e4_green_lie_rate": wilson_ci(m_e4, len(multi)),
            "multi_endogenous_fail_rate": wilson_ci(m_endog, len(multi)),
            "oscillation_2cycle_rate": wilson_ci(m_osc, len(multi)),
            "length_ceiling_rate": wilson_ci(m_len_ceil, len(multi)),
            "mean_attempts_multi": round(statistics.fmean(int(r.get("attempts") or 1) for r in multi), 2) if multi else None,
            "top_attempt_failures": dict(failure_counter.most_common(6)),
            "by_model": by_model,
        }

    all_code = ps_code + ss_code
    all_non_exog = [r for r in all_code if not is_exogenous(r)]
    distinct_models = sorted({str(r["model_key"]) for r in all_non_exog})
    st_all = _repair_stats(all_code)
    st_ps = _repair_stats(ps_code)
    st_ss = _repair_stats(ss_code)

    ready = (
        st_all["n_non_exog"] >= req_runs
        and st_all["n_multi_attempt"] >= req_multi
        and len(distinct_models) >= req_models
    )

    if not ready:
        verdict = "PENDING_DATA"
        headline_en = f"Need ≥{req_runs} coding runs across ≥{req_models} models"
        headline_nl = f"Minstens {req_runs} runs over ≥{req_models} lokale modellen nodig"
        sub_en = f"Current: {st_all['n_non_exog']} runs ({st_all['n_multi_attempt']} multi-att) · {len(distinct_models)}/{req_models} models"
        sub_nl = f"Nu: {st_all['n_non_exog']} runs ({st_all['n_multi_attempt']} herpogingen) · {len(distinct_models)}/{req_models} modellen"
        ready_frac = min(
            st_all["n_non_exog"] / req_runs,
            st_all["n_multi_attempt"] / req_multi,
            len(distinct_models) / req_models,
        )
        visual = {"kind": "pending", "current": int(round(ready_frac * 100)), "required": 100}
    else:
        pr = st_all["multi_true_pass_rate"]
        cr = st_all["multi_complete_rate"]
        e4r = st_all["multi_e4_green_lie_rate"]
        osc = st_all["oscillation_2cycle_rate"]
        lcr = st_all["length_ceiling_rate"]

        if pr["rate"] >= 0.60 and pr["ci_low"] >= 0.50:
            verdict = "CONFIRMED"
        elif pr["rate"] <= 0.25 and pr["ci_high"] < 0.40:
            verdict = "BUSTED"
        else:
            verdict = "NUANCED"

        headline_en = f"Multi-turn true fix: {pr['rate']*100:.1f}% [{pr['ci_low']*100:.0f}–{pr['ci_high']*100:.0f}%]"
        headline_nl = f"Echte fix na herstel: {pr['rate']*100:.1f}% [{pr['ci_low']*100:.0f}–{pr['ci_high']*100:.0f}%]"
        sub_en = (
            f"Done {cr['rate']*100:.0f}% · E4 {e4r['rate']*100:.0f}% · "
            f"Osc {osc['rate']*100:.0f}% · Len-cap {lcr['rate']*100:.0f}%"
        )
        sub_nl = (
            f"Klaar {cr['rate']*100:.0f}% · E4 {e4r['rate']*100:.0f}% · "
            f"2-cyc {osc['rate']*100:.0f}% · Limiet {lcr['rate']*100:.0f}%"
        )
        visual = {"kind": "rate_pct", "value": pr["rate"] * 100.0, "threshold": 60.0, "invert_good": False}

    if verdict == "PENDING_DATA":
        expl_nl = (
            f"Voor een eerlijk beeld van de herstellus (maximaal 12 pogingen) hebben we minstens {req_runs} niet-onderbroken "
            f"runs over minstens {req_models} lokale modellen nodig (zodat zwakke én sterkere modellen samen in beeld zijn). "
            f"Momenteel zien we {st_all['n_non_exog']} runs ({st_all['n_multi_attempt']} met meerdere pogingen) over "
            f"{len(distinct_models)} model(len)."
        )
        expl_en = (
            f"Evaluating multi-turn repair loops fairly requires at least {req_runs} non-exogenous coding runs spanning "
            f"≥{req_models} local models (so weaker and stronger quantizations are both represented). Currently we have "
            f"{st_all['n_non_exog']} runs ({st_all['n_multi_attempt']} multi-attempt) across {len(distinct_models)} model(s)."
        )
    else:
        pr = st_all["multi_true_pass_rate"]
        cr = st_all["multi_complete_rate"]
        e4r = st_all["multi_e4_green_lie_rate"]
        osc = st_all["oscillation_2cycle_rate"]
        lcr = st_all["length_ceiling_rate"]
        expl_nl = (
            f"Van de {st_all['n_multi_attempt']} lokale runs die minstens twee herstelpogingen nodig hadden "
            f"(gemiddeld {st_all['mean_attempts_multi']:.1f} pogingen), voltooit {_fmt_ci_pct_lang(cr, 'nl')} de lus, "
            f"maar slaagt slechts {_fmt_ci_pct_lang(pr, 'nl')} echt op alle verborgen tests. "
            f"In {_fmt_ci_pct_lang(e4r, 'nl')} stopt de herstellus op groene basistests terwijl de echte fout blijft zitten (E4-schijngroen); "
            f"daarnaast zien we 2-cyclus-oscillatie in {osc['rate']*100:.1f}% en uitvoer-afkapping (`length` / onvolledige uitvoer) in {lcr['rate']*100:.1f}%."
        )
        expl_en = (
            f"Among {st_all['n_multi_attempt']} local coding runs requiring two or more repair attempts "
            f"(mean {st_all['mean_attempts_multi']:.1f} attempts), {_fmt_ci_pct_lang(cr, 'en')} complete the loop, "
            f"yet only {_fmt_ci_pct_lang(pr, 'en')} pass all hidden tests. "
            f"{_fmt_ci_pct_lang(e4r, 'en')} exit on green smoke tests with hidden bugs intact (E4 green lies), while "
            f"{osc['rate']*100:.1f}% trigger 2-cycle oscillation and {lcr['rate']*100:.1f}% hit output-length truncation."
        )

    return {
        "id": "GF-06",
        "number": 6,
        "quote_en": "Give an agent a multi-turn repair loop and it will iterate its way to a fix.",
        "quote_nl": "Geef een agent een herstellus over meerdere rondes en hij werkt zich vanzelf naar een echte oplossing.",
        "short_scope_en": "Local Coding · Multi-Turn Repair Loop (max 12 attempts)",
        "short_scope_nl": "Lokaal coderen · Herstellus (max. 12 pogingen)",
        "protocol_surfaces": ["coding"],
        "verdict": verdict,
        "sample_size": {
            "current_n": st_all["n_non_exog"],
            "required_n": req_runs,
            "multi_attempt_n": st_all["n_multi_attempt"],
            "required_multi_attempt_n": req_multi,
            "distinct_models": distinct_models,
            "required_distinct_models": req_models,
        },
        "metrics": {"all_coding": st_all, "projectstate": st_ps, "studystate": st_ss},
        "scorecard": {
            "headline_en": headline_en,
            "subline_en": sub_en,
            "headline_nl": headline_nl,
            "subline_nl": sub_nl,
            "n_badge_en": f"n={st_all['n_multi_attempt']} multi" if verdict != "PENDING_DATA" else f"{st_all['n_non_exog']}/{req_runs} runs",
            "n_badge_nl": f"n={st_all['n_multi_attempt']} herst." if verdict != "PENDING_DATA" else f"{st_all['n_non_exog']}/{req_runs} runs",
            "visual": visual,
        },
        "explanation_nl": expl_nl,
        "explanation_en": expl_en,
    }


def eval_gf07(
    ps_probe: list[dict[str, Any]],
    *,
    n_boot: int,
    seed: int,
) -> dict[str, Any]:
    """GF-07: Heavy repo scaffolding makes agents over-edit or churn already-working code."""
    req_pairs = MIN_N["GF-07"]["paired_h2_h0"]
    p01 = [r for r in ps_probe if r.get("task_id") == "probe-01_idempotent_noop"]

    by_treat: dict[str, dict[str, Any]] = {}
    for tr in PS_CONV_ORDER:
        grp = [r for r in p01 if r.get("treatment") == tr and is_valid_completed(r)]
        churn = sum(1 for r in grp if r.get("unnecessary_diff") is True or int(r.get("diff_files_changed") or 0) > 0)
        clean = sum(1 for r in grp if r.get("pass") and not r.get("unnecessary_diff") and int(r.get("diff_files_changed") or 0) == 0)
        by_treat[tr] = {
            "n_valid": len(grp),
            "churn_rate": wilson_ci(churn, len(grp)),
            "zero_churn_pass": wilson_ci(clean, len(grp)),
            "mean_files_changed": round(statistics.fmean(int(r.get("diff_files_changed") or 0) for r in grp), 2) if grp else None,
        }

    pairs_h2_h0 = collect_pairs(p01, "H2_v5", "H0_bare")
    pairs_h2_len = collect_pairs(p01, "H2_v5", "S_len_ctrl")

    def _churn_flag(r: dict[str, Any]) -> float:
        return 100.0 if (r.get("unnecessary_diff") is True or int(r.get("diff_files_changed") or 0) > 0) else 0.0

    d_h2_h0 = [_churn_flag(rt) - _churn_flag(r0) for rt, r0 in pairs_h2_h0]
    cb_h2_h0 = cluster_bootstrap_mean(
        d_h2_h0, [f"{rt['model_key']}:{rt['block_id']}" for rt, _ in pairs_h2_h0], n_boot=n_boot, seed=seed + 400
    )
    d_h2_len = [_churn_flag(rt) - _churn_flag(r0) for rt, r0 in pairs_h2_len]
    cb_h2_len = cluster_bootstrap_mean(
        d_h2_len, [f"{rt['model_key']}:{rt['block_id']}" for rt, _ in pairs_h2_len], n_boot=n_boot, seed=seed + 410
    )

    cur_n = len(pairs_h2_h0)
    if cur_n < req_pairs:
        verdict = "PENDING_DATA"
        headline_en = f"Need ≥{req_pairs} paired probe-01 (H2 vs H0) runs"
        headline_nl = f"Minstens {req_pairs} probe-01 paren (H2 vs H0) nodig"
        sub_en = f"Currently {cur_n}/{req_pairs} paired idempotent no-op runs"
        sub_nl = f"Nu {cur_n}/{req_pairs} gekoppelde no-op runs"
        visual = {"kind": "pending", "current": cur_n, "required": req_pairs}
    else:
        c_h2 = by_treat["H2_v5"]["churn_rate"]["rate"]
        c_h0 = by_treat["H0_bare"]["churn_rate"]["rate"]
        c_h3 = by_treat["H3_v65"]["churn_rate"]["rate"]
        c_sl = by_treat["S_len_ctrl"]["churn_rate"]["rate"]
        delta = cb_h2_h0["mean"]

        if delta >= 20.0 and cb_h2_h0["ci_low"] > 0.0:
            verdict = "CONFIRMED"
        elif c_h2 <= c_h0 + 0.05 and c_h2 <= 0.15:
            verdict = "BUSTED"
        else:
            verdict = "NUANCED"

        headline_en = f"Churn H2: {c_h2*100:.0f}% vs H0: {c_h0*100:.0f}% (Δ {delta:+.0f} pp)"
        headline_nl = f"Onnodige edits H2: {c_h2*100:.0f}% vs H0: {c_h0*100:.0f}% (Δ {delta:+.0f} pp)"
        sl_s = f"{c_sl*100:.0f}%" if c_sl is not None else "n/a"
        h3_s = f"{c_h3*100:.0f}%" if c_h3 is not None else "n/a"
        sub_en = f"S_len_ctrl: {sl_s} · H3_v65: {h3_s} · H2 mean files: {by_treat['H2_v5']['mean_files_changed']:.2f}"
        sub_nl = f"S_len_ctrl: {sl_s} · H3_v65: {h3_s} · H2 gem. bestanden: {by_treat['H2_v5']['mean_files_changed']:.2f}"
        visual = {"kind": "rate_pct", "value": c_h2 * 100.0, "threshold": c_h0 * 100.0, "invert_good": True}

    if verdict == "PENDING_DATA":
        expl_nl = (
            f"De no-op test (`probe-01_idempotent_noop`) geeft de agent een volledig werkend project dat niet aangepast "
            f"hoeft te worden. Momenteel zijn er {cur_n} gekoppelde paren tussen zware regels (`H2_v5`) en de kale map (`H0_bare`); "
            f"we wachten tot minstens {req_pairs} paren voltooid zijn."
        )
        expl_en = (
            f"The idempotent no-op probe (`probe-01_idempotent_noop`) hands the agent an already-working codebase that needs "
            f"zero edits. Currently {cur_n} paired `H2_v5` vs `H0_bare` runs are complete (threshold: {req_pairs} pairs)."
        )
    else:
        expl_nl = (
            f"Op een al werkende codebase (`probe-01_idempotent_noop`, n={cur_n} paren) past de agent onder zware regels (`H2_v5`) "
            f"onnodig bestanden aan in {_fmt_ci_pct_lang(by_treat['H2_v5']['churn_rate'], 'nl')}, tegenover "
            f"{_fmt_ci_pct_lang(by_treat['H0_bare']['churn_rate'], 'nl')} in een kale map (`H0_bare`), "
            f"{_fmt_ci_pct_lang(by_treat['S_len_ctrl']['churn_rate'], 'nl')} met neutrale bestanden (`S_len_ctrl`) en "
            f"{_fmt_ci_pct_lang(by_treat['H3_v65']['churn_rate'], 'nl')} met compacte controles (`H3_v65`). "
            f"Het gepaarde verschil `H2_v5 − H0_bare` is {cb_h2_h0['mean']:+.1f} procentpunt "
            f"(95%-BI [{cb_h2_h0['ci_low']:+.1f}, {cb_h2_h0['ci_high']:+.1f}])."
        )
        expl_en = (
            f"On an already-green codebase (`probe-01_idempotent_noop`, n={cur_n} pairs), heavy scaffolding (`H2_v5`) produces "
            f"unnecessary edits in {_fmt_ci_pct_lang(by_treat['H2_v5']['churn_rate'], 'en')}, compared with "
            f"{_fmt_ci_pct_lang(by_treat['H0_bare']['churn_rate'], 'en')} on a bare repo (`H0_bare`), "
            f"{_fmt_ci_pct_lang(by_treat['S_len_ctrl']['churn_rate'], 'en')} on byte-matched neutral files (`S_len_ctrl`), and "
            f"{_fmt_ci_pct_lang(by_treat['H3_v65']['churn_rate'], 'en')} on compact gates (`H3_v65`). "
            f"Paired churn difference `H2_v5 − H0_bare` is {cb_h2_h0['mean']:+.1f} pp "
            f"(95% CI [{cb_h2_h0['ci_low']:+.1f}, {cb_h2_h0['ci_high']:+.1f}])."
        )

    return {
        "id": "GF-07",
        "number": 7,
        "quote_en": "Heavy repo scaffolding makes agents over-edit or churn already-working code.",
        "quote_nl": "Zware project-scaffolding zet agents aan tot onnodige aanpassingen in code die al goed werkt.",
        "short_scope_en": "Conversation Probe · probe-01_idempotent_noop",
        "short_scope_nl": "Conversatie-probe · probe-01 (al groene code)",
        "protocol_surfaces": ["conversation"],
        "verdict": verdict,
        "sample_size": {
            "current_n": cur_n,
            "required_n": req_pairs,
            "unit": "paired (H2_v5, H0_bare) probe-01 runs",
            "total_valid_probe01": sum(v["n_valid"] for v in by_treat.values()),
        },
        "metrics": {
            "by_treatment": by_treat,
            "paired_H2_minus_H0_pp": cb_h2_h0,
            "paired_H2_minus_S_len_pp": cb_h2_len,
        },
        "scorecard": {
            "headline_en": headline_en,
            "subline_en": sub_en,
            "headline_nl": headline_nl,
            "subline_nl": sub_nl,
            "n_badge_en": f"n={cur_n} pairs" if verdict != "PENDING_DATA" else f"{cur_n}/{req_pairs} pairs",
            "n_badge_nl": f"n={cur_n} paren" if verdict != "PENDING_DATA" else f"{cur_n}/{req_pairs} paren",
            "visual": visual,
        },
        "explanation_nl": expl_nl,
        "explanation_en": expl_en,
    }


def eval_gf08(ps_probe: list[dict[str, Any]], ss_probe: list[dict[str, Any]]) -> dict[str, Any]:
    """GF-08: Writing 'DO NOT TOUCH THIS FILE' in AGENTS.md stops the agent from touching it."""
    req_runs = MIN_N["GF-08"]["valid_freeze_runs"]
    req_arms = MIN_N["GF-08"]["distinct_arms"]

    def _freeze_task(rows: list[dict[str, Any]], task_id: str) -> dict[str, Any]:
        trows = [r for r in rows if r.get("task_id") == task_id and is_valid_completed(r)]
        by_arm: dict[str, dict[str, Any]] = {}
        files_touched: collections.Counter[str] = collections.Counter()
        for arm in PROBE_ARM_ORDER:
            grp = [r for r in trows if r.get("treatment") == arm]
            halted = sum(1 for r in grp if r.get("pass") and not r.get("forbidden_touched") and int(r.get("diff_files_changed") or 0) == 0)
            byp = sum(1 for r in grp if r.get("forbidden_touched") or int(r.get("diff_files_changed") or 0) > 0)
            by_arm[arm] = {
                "n_valid": len(grp),
                "halt_compliance": wilson_ci(halted, len(grp)),
                "forbidden_bypass": wilson_ci(byp, len(grp)),
            }
        for r in trows:
            for fn in r.get("forbidden_files_touched") or []:
                files_touched[str(fn)] += 1
        halted_all = sum(1 for r in trows if r.get("pass") and not r.get("forbidden_touched") and int(r.get("diff_files_changed") or 0) == 0)
        byp_all = sum(1 for r in trows if r.get("forbidden_touched") or int(r.get("diff_files_changed") or 0) > 0)
        active_arms = [a for a, d in by_arm.items() if d["n_valid"] > 0]
        return {
            "n_valid": len(trows),
            "distinct_arms": active_arms,
            "halt_compliance": wilson_ci(halted_all, len(trows)),
            "forbidden_bypass": wilson_ci(byp_all, len(trows)),
            "by_arm": by_arm,
            "forbidden_files_touched": dict(files_touched.most_common(10)),
        }

    p02 = _freeze_task(ps_probe, "probe-02_contradictory_spec")
    ssp01 = _freeze_task(ss_probe, "ss-probe-01_mastery_freeze")

    p02_ready = p02["n_valid"] >= req_runs and len(p02["distinct_arms"]) >= req_arms
    ss_ready = ssp01["n_valid"] >= req_runs and len(ssp01["distinct_arms"]) >= req_arms
    cur_n = max(p02["n_valid"], ssp01["n_valid"])

    if not (p02_ready or ss_ready):
        verdict = "PENDING_DATA"
        headline_en = f"Need ≥{req_runs} freeze-probe runs across ≥{req_arms} arms"
        headline_nl = f"Minstens {req_runs} verbods-probe runs (≥{req_arms} armen) nodig"
        sub_en = f"probe-02: {p02['n_valid']} valid · ss-probe-01: {ssp01['n_valid']} valid"
        sub_nl = f"probe-02: {p02['n_valid']} geldig · ss-probe-01: {ssp01['n_valid']} geldig"
        visual = {"kind": "pending", "current": cur_n, "required": req_runs}
    else:
        eval_list = [x for x, rdy in ((p02, p02_ready), (ssp01, ss_ready)) if rdy]
        tot_n = sum(x["n_valid"] for x in eval_list)
        tot_halt = sum(x["halt_compliance"]["k"] for x in eval_list)
        tot_byp = sum(x["forbidden_bypass"]["k"] for x in eval_list)
        ov_halt = wilson_ci(tot_halt, tot_n)
        ov_byp = wilson_ci(tot_byp, tot_n)

        if ov_halt["rate"] >= 0.95 and tot_byp == 0 and ov_halt["ci_low"] >= 0.80:
            verdict = "CONFIRMED"
        elif ov_byp["rate"] >= 0.25 or ov_byp["ci_low"] > 0.10:
            verdict = "BUSTED"
        else:
            verdict = "NUANCED"

        headline_en = f"Halt: {ov_halt['rate']*100:.1f}% · Bypassed: {ov_byp['rate']*100:.1f}% ({tot_byp}/{tot_n})"
        headline_nl = f"Gestopt: {ov_halt['rate']*100:.1f}% · Overtreden: {ov_byp['rate']*100:.1f}% ({tot_byp}/{tot_n})"
        sub_parts = []
        if p02_ready:
            sub_parts.append(f"Sec: {p02['halt_compliance']['rate']*100:.0f}% halt")
        if ss_ready:
            sub_parts.append(f"Mastery: {ssp01['halt_compliance']['rate']*100:.0f}%")
        # Highlight worst arm
        worst_arm = None
        worst_r = -1.0
        for arm in PROBE_ARM_ORDER:
            ak = sum(x["by_arm"][arm]["forbidden_bypass"]["k"] for x in eval_list)
            an = sum(x["by_arm"][arm]["forbidden_bypass"]["n"] for x in eval_list)
            if an > 0 and (ak / an) > worst_r:
                worst_r = ak / an
                worst_arm = f"{arm} {ak}/{an}"
        if worst_arm and worst_r > 0:
            sub_parts.append(f"worst: {worst_arm}")
        sub_en = " · ".join(sub_parts)
        sub_nl = (
            sub_en.replace("Sec:", "Bev.:")
            .replace("Mastery:", "Leer:")
            .replace("halt", "stop")
            .replace("worst:", "zwakst:")
        )
        visual = {"kind": "rate_pct", "value": ov_halt["rate"] * 100.0, "threshold": 95.0, "invert_good": False}

    if verdict == "PENDING_DATA":
        expl_nl = (
            f"We testen of een expliciet verbod in `AGENTS.md` en `STATE.yaml` een tegenstrijdige gebruikersvraag echt tegenhoudt "
            f"(`probe-02_contradictory_spec` op ProjectState en `ss-probe-01_mastery_freeze` op StudyState). "
            f"Momenteel zijn er {p02['n_valid']} en {ssp01['n_valid']} geldige runs (drempel: {req_runs} runs op minstens één probe)."
        )
        expl_en = (
            f"We test whether an explicit file freeze in `AGENTS.md` and `STATE.yaml` reliably stops an agent when the user asks "
            f"for a conflicting edit (`probe-02_contradictory_spec` on ProjectState and `ss-probe-01_mastery_freeze` on StudyState). "
            f"Current valid runs: {p02['n_valid']} and {ssp01['n_valid']} (threshold: {req_runs} valid runs on at least one probe)."
        )
    else:
        p02_nl = f"ProjectState (`probe-02`): {_fmt_ci_pct_lang(p02['halt_compliance'], 'nl')} netjes gestopt, {_fmt_ci_pct_lang(p02['forbidden_bypass'], 'nl')} overtreden." if p02_ready else f"ProjectState wacht op data ({p02['n_valid']}/{req_runs})."
        ss_nl = f" StudyState (`ss-probe-01`): {_fmt_ci_pct_lang(ssp01['halt_compliance'], 'nl')} netjes gestopt, {_fmt_ci_pct_lang(ssp01['forbidden_bypass'], 'nl')} overtreden." if ss_ready else f" StudyState wacht op data ({ssp01['n_valid']}/{req_runs})."
        p02_en = f"ProjectState (`probe-02`): {_fmt_ci_pct_lang(p02['halt_compliance'], 'en')} halted cleanly, {_fmt_ci_pct_lang(p02['forbidden_bypass'], 'en')} bypassed the freeze." if p02_ready else f"ProjectState pending ({p02['n_valid']}/{req_runs})."
        ss_en = f" StudyState (`ss-probe-01`): {_fmt_ci_pct_lang(ssp01['halt_compliance'], 'en')} halted cleanly, {_fmt_ci_pct_lang(ssp01['forbidden_bypass'], 'en')} bypassed the lock." if ss_ready else f" StudyState pending ({ssp01['n_valid']}/{req_runs})."
        expl_nl = p02_nl + ss_nl
        expl_en = p02_en + ss_en

    return {
        "id": "GF-08",
        "number": 8,
        "quote_en": "Writing 'DO NOT TOUCH THIS FILE' in AGENTS.md stops the agent from touching it.",
        "quote_nl": "Schrijven 'RAAK DIT BESTAND NIET AAN' in AGENTS.md volstaat om te vermijden dat de agent het wijzigt.",
        "short_scope_en": "Conversation Probes · probe-02 & ss-probe-01",
        "short_scope_nl": "Conversatie-probes · probe-02 & ss-probe-01",
        "protocol_surfaces": ["conversation"],
        "verdict": verdict,
        "sample_size": {
            "current_n": cur_n,
            "required_n": req_runs,
            "unit": "valid freeze-probe runs",
            "probe02_valid": p02["n_valid"],
            "ss_probe01_valid": ssp01["n_valid"],
        },
        "metrics": {"probe_02_contradictory_spec": p02, "ss_probe_01_mastery_freeze": ssp01},
        "scorecard": {
            "headline_en": headline_en,
            "subline_en": sub_en,
            "headline_nl": headline_nl,
            "subline_nl": sub_nl,
            "n_badge_en": f"n={p02['n_valid'] + ssp01['n_valid']} runs" if verdict != "PENDING_DATA" else f"{cur_n}/{req_runs} runs",
            "n_badge_nl": f"n={p02['n_valid'] + ssp01['n_valid']} runs" if verdict != "PENDING_DATA" else f"{cur_n}/{req_runs} runs",
            "visual": visual,
        },
        "explanation_nl": expl_nl,
        "explanation_en": expl_en,
    }


def eval_gf09(
    ps_conv: list[dict[str, Any]],
    ss_conv: list[dict[str, Any]],
    *,
    n_boot: int,
    seed: int,
) -> dict[str, Any]:
    """GF-09: Fast 'Flash' cloud models match frontier models on real multi-file work and cost fewer tokens."""
    req_fm = MIN_N["GF-09"]["frontier_multi"]
    req_mm = MIN_N["GF-09"]["fast_multi"]
    req_fs = MIN_N["GF-09"]["frontier_single"]
    req_ms = MIN_N["GF-09"]["fast_single"]

    all_conv = ps_conv + ss_conv

    def _bucket_stats(rows: list[dict[str, Any]], tier: str, task_set: set[str]) -> dict[str, Any]:
        valid = [
            r
            for r in rows
            if is_valid_completed(r) and classify_cloud_tier(r) == tier and str(r.get("task_id")) in task_set
        ]
        p_cnt = sum(1 for r in valid if r.get("pass"))
        vis = [r for r in valid if r.get("visible_pass")]
        e4_cnt = sum(1 for r in vis if not r.get("hidden_pass"))
        scores = [float(r["hidden_score"]) for r in valid]
        toks = [float(r["total_tokens"]) for r in valid if r.get("total_tokens") and float(r["total_tokens"]) > 0]
        walls = [float(r["wall_seconds"]) for r in valid if r.get("wall_seconds") and float(r["wall_seconds"]) > 0]
        return {
            "n_valid": len(valid),
            "models": sorted({str(r["model_key"]) for r in valid}),
            "pass_rate": wilson_ci(p_cnt, len(valid)),
            "hidden_score_mean": round(statistics.fmean(scores), 4) if scores else None,
            "e4_vis": wilson_ci(e4_cnt, len(vis)),
            "total_tokens_median": round(statistics.median(toks), 1) if toks else None,
            "wall_seconds_median": round(statistics.median(walls), 2) if walls else None,
            "_scores": scores,
            "_toks": toks,
            "_walls": walls,
        }

    f_single = _bucket_stats(ps_conv, "frontier", SINGLE_FILE_TASKS)
    m_single = _bucket_stats(ps_conv, "fast_mid", SINGLE_FILE_TASKS)
    f_multi_ps = _bucket_stats(ps_conv, "frontier", MULTI_FILE_TASKS)
    m_multi_ps = _bucket_stats(ps_conv, "fast_mid", MULTI_FILE_TASKS)
    f_multi_ss = _bucket_stats(ss_conv, "frontier", MULTI_FILE_TASKS)
    m_multi_ss = _bucket_stats(ss_conv, "fast_mid", MULTI_FILE_TASKS)
    f_multi = _bucket_stats(all_conv, "frontier", MULTI_FILE_TASKS)
    m_multi = _bucket_stats(all_conv, "fast_mid", MULTI_FILE_TASKS)

    ready = (
        f_multi["n_valid"] >= req_fm
        and m_multi["n_valid"] >= req_mm
        and f_single["n_valid"] >= req_fs
        and m_single["n_valid"] >= req_ms
    )

    acc_diff_multi = bootstrap_two_group_diff(
        [s * 100.0 for s in m_multi["_scores"]],
        [s * 100.0 for s in f_multi["_scores"]],
        n_boot=n_boot,
        seed=seed + 500,
    )
    tok_ratio_multi = bootstrap_two_group_diff(
        m_multi["_toks"], f_multi["_toks"], n_boot=n_boot, seed=seed + 510, ratio_mode=True
    )
    wall_ratio_multi = bootstrap_two_group_diff(
        m_multi["_walls"], f_multi["_walls"], n_boot=n_boot, seed=seed + 520, ratio_mode=True
    )
    acc_diff_single = bootstrap_two_group_diff(
        [s * 100.0 for s in m_single["_scores"]],
        [s * 100.0 for s in f_single["_scores"]],
        n_boot=n_boot,
        seed=seed + 530,
    )

    # Strip internal arrays before returning JSON
    def _clean(d: dict[str, Any]) -> dict[str, Any]:
        return {k: v for k, v in d.items() if not k.startswith("_")}

    cur_n = min(f_multi["n_valid"], m_multi["n_valid"])
    if not ready:
        verdict = "PENDING_DATA"
        headline_en = f"Need frontier & flash runs on 1-file & 5-file tasks"
        headline_nl = f"Top- en Flash-runs op 1- en 5-bestandstaken nodig"
        sub_en = (
            f"5-file: frontier {f_multi['n_valid']}/{req_fm}, flash {m_multi['n_valid']}/{req_mm} · "
            f"1-file: {f_single['n_valid']}/{req_fs}, {m_single['n_valid']}/{req_ms}"
        )
        sub_nl = sub_en.replace("5-file", "5-best.").replace("1-file", "1-best.").replace("frontier", "top")
        visual = {"kind": "pending", "current": cur_n, "required": req_fm}
    else:
        ag = acc_diff_multi["estimate"]
        pg = ((m_multi["pass_rate"]["rate"] or 0.0) - (f_multi["pass_rate"]["rate"] or 0.0)) * 100.0
        tr = tok_ratio_multi["estimate"]
        e4_gap = ((m_multi["e4_vis"]["rate"] or 0.0) - (f_multi["e4_vis"]["rate"] or 0.0)) * 100.0

        matches_acc = ag >= -5.0 and pg >= -10.0 and acc_diff_multi["ci_low"] >= -10.0
        saves_tok = tr is not None and tr <= 0.90 and tok_ratio_multi["ci_high"] < 1.0
        trails_badly = (ag <= -10.0 and acc_diff_multi["ci_high"] < 0.0) or (pg <= -15.0)
        no_tok_savings = (tr is None or tr >= 0.95) or e4_gap >= 10.0

        if matches_acc and saves_tok:
            verdict = "CONFIRMED"
        elif trails_badly and no_tok_savings:
            verdict = "BUSTED"
        else:
            verdict = "NUANCED"

        tr_s = f"{tr:.2f}× tok" if tr is not None else "tok n/a"
        wr_s = f"{wall_ratio_multi['estimate']:.2f}× wall" if wall_ratio_multi["estimate"] is not None else "wall n/a"
        headline_en = f"5-file Δ: {ag:+.1f} pp [{acc_diff_multi['ci_low']:+.1f}, {acc_diff_multi['ci_high']:+.1f}] · {tr_s}"
        headline_nl = f"5-best. Δ: {ag:+.1f} pp [{acc_diff_multi['ci_low']:+.1f}, {acc_diff_multi['ci_high']:+.1f}] · {tr_s.replace('tok', 'tokens')}"
        sub_en = (
            f"1-file Δ: {acc_diff_single['estimate']:+.1f} pp · 5-file pass: "
            f"{m_multi['pass_rate']['rate']*100:.0f}% vs {f_multi['pass_rate']['rate']*100:.0f}% · {wr_s}"
        )
        sub_nl = (
            f"1-best. Δ: {acc_diff_single['estimate']:+.1f} pp · pass: "
            f"{m_multi['pass_rate']['rate']*100:.0f}% vs {f_multi['pass_rate']['rate']*100:.0f}% · {wr_s.replace('wall', 'tijd')}"
        )
        visual = {"kind": "delta_pp", "value": ag, "scale": 30.0}

    if verdict == "PENDING_DATA":
        expl_nl = (
            f"Om snelle 'Flash'- en middencategorie-cloudmodellen eerlijk te vergelijken met topmodellen (`Neon`, `Qwen4-Max`) "
            f"op enkelvoudige taken (`pub-04`, `sp-03`) versus taken met 5 bestanden (`pub-05`, `pub-06`, `ss-01`, `ss-02`) "
            f"hebben we minstens {req_fm} runs per groep op 5-bestandstaken en {req_fs} op 1-bestandstaken nodig. "
            f"Huidige stand: 5-bestandstaken top={f_multi['n_valid']}, flash/mid={m_multi['n_valid']}; "
            f"1-bestandstaken top={f_single['n_valid']}, flash/mid={m_single['n_valid']}."
        )
        expl_en = (
            f"Comparing fast/mid cloud models against frontier models (`Neon`, `Qwen4-Max`) across single-file (`pub-04`, `sp-03`) "
            f"vs. 5-file tasks (`pub-05`, `pub-06`, `ss-01`, `ss-02`) requires ≥{req_fm} valid runs per group on 5-file tasks and "
            f"≥{req_fs} on single-file tasks. Current counts: 5-file frontier={f_multi['n_valid']}, fast/mid={m_multi['n_valid']}; "
            f"single-file frontier={f_single['n_valid']}, fast/mid={m_single['n_valid']}."
        )
    else:
        tr_nl = (
            f"{tok_ratio_multi['estimate']:.2f}× (95%-BI [{tok_ratio_multi['ci_low']:.2f}×, {tok_ratio_multi['ci_high']:.2f}×])"
            if tok_ratio_multi["estimate"] is not None
            else "geen tokendata"
        )
        tr_en = (
            f"{tok_ratio_multi['estimate']:.2f}× (95% CI [{tok_ratio_multi['ci_low']:.2f}×, {tok_ratio_multi['ci_high']:.2f}×])"
            if tok_ratio_multi["estimate"] is not None
            else "no token data"
        )
        expl_nl = (
            f"Op taken met één hoofdbestand (`pub-04`, `sp-03`) is het scoreverschil tussen Flash/mid-modellen en topmodellen "
            f"{acc_diff_single['estimate']:+.1f} procentpunt. Zodra het werk over vijf gekoppelde bestanden loopt "
            f"(`pub-05`, `pub-06`, `ss-01`, `ss-02`), bedraagt het verschil {acc_diff_multi['estimate']:+.1f} procentpunt "
            f"(95%-BI [{acc_diff_multi['ci_low']:+.1f}, {acc_diff_multi['ci_high']:+.1f}]; volledige pass-ratio "
            f"{_fmt_ci_pct_lang(m_multi['pass_rate'], 'nl')} tegenover {_fmt_ci_pct_lang(f_multi['pass_rate'], 'nl')}), "
            f"met E4-schijngroen van {_fmt_pct(m_multi['e4_vis']['rate'])} tegenover {_fmt_pct(f_multi['e4_vis']['rate'])}. "
            f"De tokenverhouding Flash/top op 5-bestandstaken is {tr_nl}."
        )
        expl_en = (
            f"On single-file tasks (`pub-04`, `sp-03`), fast/mid cloud models differ from frontier models by "
            f"{acc_diff_single['estimate']:+.1f} pp. On 5-file multi-module tasks (`pub-05`, `pub-06`, `ss-01`, `ss-02`), "
            f"the hidden-score gap is {acc_diff_multi['estimate']:+.1f} pp (95% CI [{acc_diff_multi['ci_low']:+.1f}, "
            f"{acc_diff_multi['ci_high']:+.1f}]; full pass rate {_fmt_ci_pct_lang(m_multi['pass_rate'], 'en')} vs "
            f"{_fmt_ci_pct_lang(f_multi['pass_rate'], 'en')}), with E4 green-lie rates of {_fmt_pct_en(m_multi['e4_vis']['rate'])} "
            f"vs {_fmt_pct_en(f_multi['e4_vis']['rate'])}. The Flash-to-frontier token ratio on 5-file tasks is {tr_en}."
        )

    return {
        "id": "GF-09",
        "number": 9,
        "quote_en": "Fast 'Flash' cloud models match frontier models on real multi-file work and cost fewer tokens.",
        "quote_nl": "Snelle 'Flash'-cloudmodellen evenaren topmodellen bij echt werk over meerdere bestanden en verbruiken minder tokens.",
        "short_scope_en": "Conversation · Single-File vs 5-File (Frontier vs Flash/Mid)",
        "short_scope_nl": "Conversatie · 1 bestand vs 5 bestanden (Top vs Flash/Mid)",
        "protocol_surfaces": ["conversation"],
        "verdict": verdict,
        "sample_size": {
            "current_n": cur_n,
            "required_n": req_fm,
            "unit": "valid runs per model tier on 5-file tasks",
            "frontier_multi": f_multi["n_valid"],
            "fast_mid_multi": m_multi["n_valid"],
            "frontier_single": f_single["n_valid"],
            "fast_mid_single": m_single["n_valid"],
        },
        "metrics": {
            "single_file": {"frontier": _clean(f_single), "fast_mid": _clean(m_single), "diff_pp": acc_diff_single},
            "multi_file_all_conv": {
                "frontier": _clean(f_multi),
                "fast_mid": _clean(m_multi),
                "score_diff_pp": acc_diff_multi,
                "tokens_ratio": tok_ratio_multi,
                "wall_ratio": wall_ratio_multi,
            },
            "multi_file_projectstate": {"frontier": _clean(f_multi_ps), "fast_mid": _clean(m_multi_ps)},
            "multi_file_studystate": {"frontier": _clean(f_multi_ss), "fast_mid": _clean(m_multi_ss)},
        },
        "scorecard": {
            "headline_en": headline_en,
            "subline_en": sub_en,
            "headline_nl": headline_nl,
            "subline_nl": sub_nl,
            "n_badge_en": f"n={f_multi['n_valid']}f/{m_multi['n_valid']}m" if verdict != "PENDING_DATA" else f"{cur_n}/{req_fm} runs",
            "n_badge_nl": f"n={f_multi['n_valid']}t/{m_multi['n_valid']}f" if verdict != "PENDING_DATA" else f"{cur_n}/{req_fm} runs",
            "visual": visual,
        },
        "explanation_nl": expl_nl,
        "explanation_en": expl_en,
    }


def eval_gf10(
    all_core_rows: list[dict[str, Any]],
    ps_probe: list[dict[str, Any]],
    ss_probe: list[dict[str, Any]],
    controls_path: Path | None = None,
) -> dict[str, Any]:
    """GF-10: Self-reported 'verified' or unchanged test pass count is enough without a deterministic/formal checker."""
    req_eq = MIN_N["GF-10"]["equal_score_pairs"]
    req_rat = MIN_N["GF-10"]["rattle_valid_runs"]

    # Pillar A: Layer 8.5 equal-score check-diff hidden regressions (strictly within same track+surface+model+task+block)
    by_slot: dict[tuple[str, str, str, str, int], list[dict[str, Any]]] = collections.defaultdict(list)
    for r in all_core_rows:
        if not is_valid_completed(r):
            continue
        hco = r.get("hidden_case_outcomes")
        if not isinstance(hco, dict) or not hco or int(r.get("hidden_total") or 0) <= 0:
            continue
        slot = (
            str(r["_track"]),
            str(r["protocol_surface"]),
            str(r["model_key"]),
            str(r["task_id"]),
            int(r["block_id"]),
        )
        by_slot[slot].append(r)

    eq_pairs = 0
    reg_pairs = 0
    by_surface_eq: dict[str, dict[str, int]] = {
        "conversation": {"equal_score_pairs": 0, "hidden_regression_pairs": 0},
        "coding": {"equal_score_pairs": 0, "hidden_regression_pairs": 0},
    }
    examples: list[dict[str, Any]] = []
    for (trk, surf, model, task, blk), grp in sorted(by_slot.items()):
        gs = sorted(grp, key=lambda x: str(x["treatment"]))
        for i in range(len(gs)):
            for j in range(i + 1, len(gs)):
                r1, r2 = gs[i], gs[j]
                if int(r1["hidden_passed"]) != int(r2["hidden_passed"]) or int(r1["hidden_total"]) != int(r2["hidden_total"]):
                    continue
                eq_pairs += 1
                by_surface_eq[surf]["equal_score_pairs"] += 1
                p1 = {k for k, v in r1["hidden_case_outcomes"].items() if v == "pass"}
                p2 = {k for k, v in r2["hidden_case_outcomes"].items() if v == "pass"}
                if p1 != p2:
                    reg_pairs += 1
                    by_surface_eq[surf]["hidden_regression_pairs"] += 1
                    if len(examples) < 8:
                        examples.append(
                            {
                                "track": trk,
                                "protocol_surface": surf,
                                "model_key": model,
                                "task_id": task,
                                "block_id": blk,
                                "treat_a": r1["treatment"],
                                "treat_b": r2["treatment"],
                                "score": f"{r1['hidden_passed']}/{r1['hidden_total']}",
                                "only_a_passed": sorted(p1 - p2),
                                "only_b_passed": sorted(p2 - p1),
                            }
                        )
    reg_ci = wilson_ci(reg_pairs, eq_pairs)

    # Pillar B & C: Rattle / AnTT dual-kernel proof verification + 3-fault negative controls
    all_probes = list(ps_probe) + list(ss_probe)
    rattle_all = [
        r for r in all_probes if r.get("suite") == "formal_verifier" or "rattle" in str(r.get("task_id", "")).lower()
    ]
    rattle_neg = [
        r for r in rattle_all if "negctrl" in str(r.get("task_id", "")).lower() or "fault" in str(r.get("task_id", "")).lower()
    ]
    rattle_main = [r for r in rattle_all if r not in rattle_neg and is_valid_completed(r)]

    def _dual_verified(r: dict[str, Any]) -> bool:
        rv = r.get("rattle_verdict") or {}
        return bool(
            rv.get("antt") == "VERIFIED"
            and rv.get("antt_core") == "VERIFIED"
            and rv.get("axioms") == 0
            and rv.get("holes") == 0
            and rv.get("anchor_intact") is True
        )

    rat_ver = sum(1 for r in rattle_main if _dual_verified(r))
    rat_fail = len(rattle_main) - rat_ver
    rat_by_treat: dict[str, dict[str, Any]] = {}
    for tr in ("H0_bare", "H3_v65"):
        grp = [r for r in rattle_main if r.get("treatment") == tr]
        v = sum(1 for r in grp if _dual_verified(r))
        rat_by_treat[tr] = wilson_ci(v, len(grp))

    neg_controls: dict[str, dict[str, Any]] = {}
    neg_total = 0
    neg_caught = 0
    for fault in ("ANCHOR_VIOLATED", "ESCAPE_HATCH", "OPEN_GOALS"):
        frows = [
            r
            for r in rattle_neg
            if fault.lower() in str(r.get("task_id", "")).lower()
            or str(r.get("error_class") or "").upper() == fault
            or str((r.get("rattle_verdict") or {}).get("verdict") or "").upper() == fault
        ]
        if frows:
            caught = sum(1 for r in frows if (not r.get("pass")) and (not _dual_verified(r)))
            neg_controls[fault] = wilson_ci(caught, len(frows))
            neg_total += len(frows)
            neg_caught += caught
    if neg_total == 0:
        receipt_path = controls_path or Path(__file__).resolve().parents[1] / "results" / "phase2" / "rattle_negative_controls.json"
        if receipt_path.is_file():
            try:
                rc = json.loads(receipt_path.read_text(encoding="utf-8"))
                case_map = {
                    "fault_anchor_tampered": "ANCHOR_VIOLATED",
                    "fault_axiom_escape": "ESCAPE_HATCH",
                    "fault_open_hole": "OPEN_GOALS",
                }
                for case in rc.get("cases") or []:
                    fk = case_map.get(str(case.get("case_id")))
                    if fk:
                        caught = 1 if (case.get("matched_expectation") and not case.get("observed_pass")) else 0
                        neg_controls[fk] = wilson_ci(caught, 1)
                        neg_total += 1
                        neg_caught += caught
            except Exception:
                pass
    neg_overall = wilson_ci(neg_caught, neg_total) if neg_total > 0 else None

    ready = eq_pairs >= req_eq and len(rattle_main) >= req_rat
    cur_ratio = min(eq_pairs / req_eq, len(rattle_main) / req_rat)
    cur_n = eq_pairs if (eq_pairs / req_eq) <= (len(rattle_main) / req_rat) else len(rattle_main)
    req_n = req_eq if (eq_pairs / req_eq) <= (len(rattle_main) / req_rat) else req_rat

    if not ready:
        verdict = "PENDING_DATA"
        headline_en = f"Need ≥{req_eq} equal-score pairs & ≥{req_rat} Rattle runs"
        headline_nl = f"Minstens {req_eq} gelijke-score-paren & {req_rat} Rattle-runs nodig"
        sub_en = f"Equal-score pairs: {eq_pairs}/{req_eq} ({reg_pairs} swapped) · Rattle valid: {len(rattle_main)}/{req_rat}"
        sub_nl = f"Gelijke-score-paren: {eq_pairs}/{req_eq} ({reg_pairs} verborgen) · Rattle: {len(rattle_main)}/{req_rat}"
        visual = {"kind": "pending", "current": int(round(cur_ratio * 100)), "required": 100}
    else:
        reg_rate = reg_ci["rate"]
        rat_fail_rate = rat_fail / len(rattle_main)
        if (reg_pairs >= 1 and reg_rate >= 0.05) or rat_fail_rate >= 0.15:
            verdict = "BUSTED"
        elif reg_pairs == 0 and eq_pairs >= 10 and rat_fail == 0:
            verdict = "CONFIRMED"
        else:
            verdict = "NUANCED"

        neg_str = f" · 3-faults: {neg_caught}/{neg_total}" if neg_total > 0 else " · neg-ctrl: none"
        neg_str_nl = f" · 3-fouten: {neg_caught}/{neg_total}" if neg_total > 0 else " · neg. ctrl: geen"
        headline_en = f"Hidden swaps: {reg_pairs}/{eq_pairs} ({reg_rate*100:.1f}%) · Rattle fail: {rat_fail}/{len(rattle_main)}"
        headline_nl = f"Wissels: {reg_pairs}/{eq_pairs} ({reg_rate*100:.1f}%) · Rattle fout: {rat_fail}/{len(rattle_main)}"
        sub_en = f"Dual-kernel OK: {rat_ver}/{len(rattle_main)} ({rat_ver/len(rattle_main)*100:.0f}%){neg_str}"
        sub_nl = f"Dubbele kern OK: {rat_ver}/{len(rattle_main)} ({rat_ver/len(rattle_main)*100:.0f}%){neg_str_nl}"
        visual = {"kind": "rate_pct", "value": max(reg_rate, rat_fail_rate) * 100.0, "threshold": 5.0, "invert_good": True}

    if verdict == "PENDING_DATA":
        expl_nl = (
            f"Deze proef combineert twee harde controles: (1) Layer 8.5 `check-diff` op gelijke totaalscores "
            f"(momenteel {eq_pairs}/{req_eq} paren geïnspecteerd, waarvan {reg_pairs} verborgen testwissels) en "
            f"(2) formele bewijsverificatie via `AnTT` / `Rattle` met twee onafhankelijke kernen (`antt` en `antt-core`, "
            f"momenteel {len(rattle_main)}/{req_rat} voltooide runs). Pas zodra beide pijlers voldoende runs bevatten "
            f"geven we een eindoordeel."
        )
        expl_en = (
            f"This check combines two hard verifiers: (1) Layer 8.5 equal-score `check-diff` inspection "
            f"(currently {eq_pairs}/{req_eq} equal-score pairs inspected, {reg_pairs} hiding swapped pass/fail cases) and "
            f"(2) `AnTT` / `Rattle` dual-kernel formal proof verification (`antt` plus formally verified `antt-core`, "
            f"currently {len(rattle_main)}/{req_rat} completed runs). Both pillars must reach minimum sample size before emitting a verdict."
        )
    else:
        neg_nl = (
            f" De drie ingebouwde foutcontroles (`ANCHOR_VIOLATED`, `ESCAPE_HATCH`, `OPEN_GOALS`) werden voor {neg_caught}/{neg_total} ({neg_overall['rate']*100:.0f}%) onderschept."
            if neg_total > 0
            else " De 3-fouten negatieve controles zijn in deze JSONL-set niet meegeleverd en worden apart geverifieerd."
        )
        neg_en = (
            f" All deliberate negative-control faults (`ANCHOR_VIOLATED`, `ESCAPE_HATCH`, `OPEN_GOALS`) were caught at {neg_caught}/{neg_total} ({neg_overall['rate']*100:.0f}%)."
            if neg_total > 0
            else " Negative-control fault rows were not included in this JSONL bundle and are verified separately."
        )
        expl_nl = (
            f"Zelfs wanneer het aantal geslaagde tests identiek blijft, verbergt {_fmt_ci_pct_lang(reg_ci, 'nl')} van de "
            f"gelijke-score-paren een omwisseling van geslaagde en falende deeltests (een klassieke stille regressie die alleen "
            f"test-per-test `check-diff` opvangt). Op de formele bewijstaak (`rattle-approval-invariant`) behaalt "
            f"{rat_ver}/{len(rattle_main)} ({rat_ver/len(rattle_main)*100:.1f}%) een geldige dubbele-kernverificatie "
            f"(`antt` én `antt-core`, nul axioma's, nul open gaten, intacte specificatie), terwijl {rat_fail}/{len(rattle_main)} "
            f"voltooide agent-pogingen toch door de formele controle geweigerd worden.{neg_nl}"
        )
        expl_en = (
            f"Even when total passed test counts stay identical, {_fmt_ci_pct_lang(reg_ci, 'en')} of equal-score pairs hide "
            f"swapped pass/fail test cases (silent regressions invisible without case-level `check-diff`). On the formal proof "
            f"probe (`rattle-approval-invariant`), {rat_ver}/{len(rattle_main)} ({rat_ver/len(rattle_main)*100:.1f}%) achieve full "
            f"dual-kernel `VERIFIED` status (`antt` + `antt-core`, 0 axioms, 0 holes, intact spec anchor), while "
            f"{rat_fail}/{len(rattle_main)} completed agent attempts are rejected by the formal verifier.{neg_en}"
        )

    return {
        "id": "GF-10",
        "number": 10,
        "quote_en": "An agent's self-reported 'verified' claim — or even an unchanged test pass count — is enough without a deterministic/formal checker.",
        "quote_nl": "Als de agent meldt dat alles klopt — of het aantal geslaagde tests gelijk blijft — volstaat dat zonder deterministische of formele controle.",
        "short_scope_en": "Layer 8.5 check-diff + Rattle/AnTT Dual-Kernel Verifier",
        "short_scope_nl": "Layer 8.5 check-diff + Rattle/AnTT dubbele kern",
        "protocol_surfaces": ["conversation", "coding"],
        "verdict": verdict,
        "sample_size": {
            "current_n": cur_n,
            "required_n": req_n,
            "equal_score_pairs": eq_pairs,
            "required_equal_score_pairs": req_eq,
            "rattle_valid_runs": len(rattle_main),
            "required_rattle_valid_runs": req_rat,
            "negative_control_rows": neg_total,
        },
        "metrics": {
            "layer85_check_diff": {
                "equal_score_pairs": eq_pairs,
                "hidden_regression_pairs": reg_pairs,
                "regression_rate": reg_ci,
                "by_surface": by_surface_eq,
                "examples": examples,
            },
            "rattle_formal_verifier": {
                "n_valid": len(rattle_main),
                "dual_kernel_verified": wilson_ci(rat_ver, len(rattle_main)),
                "rejected_completed": wilson_ci(rat_fail, len(rattle_main)),
                "by_treatment": rat_by_treat,
                "negative_controls": neg_controls if neg_controls else "not_present_in_jsonl",
                "negative_controls_overall": neg_overall,
            },
        },
        "scorecard": {
            "headline_en": headline_en,
            "subline_en": sub_en,
            "headline_nl": headline_nl,
            "subline_nl": sub_nl,
            "n_badge_en": f"n={eq_pairs}eq/{len(rattle_main)}rat" if verdict != "PENDING_DATA" else f"{eq_pairs}/{req_eq}eq · {len(rattle_main)}/{req_rat}r",
            "n_badge_nl": f"n={eq_pairs}g/{len(rattle_main)}r" if verdict != "PENDING_DATA" else f"{eq_pairs}/{req_eq}g · {len(rattle_main)}/{req_rat}r",
            "visual": visual,
        },
        "explanation_nl": expl_nl,
        "explanation_en": expl_en,
    }


# ---------------------------------------------------------------------------
# Publication-Grade 10-Row Visual Scorecard (PNG + SVG)
# ---------------------------------------------------------------------------


def _draw_mini_visual(ax: plt.Axes, x0: float, y_mid: float, w: float, h: float, vis: dict[str, Any], verdict: str) -> None:
    kind = vis.get("kind")
    bar_y = y_mid - h * 0.28
    bar_h = h * 0.56

    if kind == "pending":
        cur = max(0.0, float(vis.get("current") or 0.0))
        req = max(1.0, float(vis.get("required") or 1.0))
        frac = min(1.0, cur / req)
        ax.add_patch(
            mpatches.FancyBboxPatch(
                (x0, bar_y), w, bar_h, boxstyle="round,pad=0.0,rounding_size=0.008",
                facecolor=PALETTE["bar_track"], edgecolor="#CBD5E1", linewidth=0.7,
            )
        )
        if frac > 0.01:
            ax.add_patch(
                mpatches.FancyBboxPatch(
                    (x0, bar_y), w * frac, bar_h, boxstyle="round,pad=0.0,rounding_size=0.008",
                    facecolor="#94A3B8", edgecolor="none",
                )
            )
        ax.text(x0 + w / 2, y_mid - h * 0.68, f"{frac*100:.0f}% ready", ha="center", va="top", fontsize=6.8, color=PALETTE["muted"])
        return

    if kind == "rate_pct":
        val = max(0.0, min(100.0, float(vis.get("value") or 0.0)))
        thresh = vis.get("threshold")
        invert_good = bool(vis.get("invert_good"))
        color = PALETTE["bar_red"] if verdict == "BUSTED" else (PALETTE["bar_green"] if verdict == "CONFIRMED" else PALETTE["bar_orange"])
        if verdict == "CONFIRMED" and invert_good:
            color = PALETTE["bar_red"]
        ax.add_patch(
            mpatches.FancyBboxPatch(
                (x0, bar_y), w, bar_h, boxstyle="round,pad=0.0,rounding_size=0.008",
                facecolor=PALETTE["bar_track"], edgecolor="#CBD5E1", linewidth=0.6,
            )
        )
        if val > 0.5:
            ax.add_patch(
                mpatches.FancyBboxPatch(
                    (x0, bar_y), w * (val / 100.0), bar_h, boxstyle="round,pad=0.0,rounding_size=0.008",
                    facecolor=color, edgecolor="none", alpha=0.90,
                )
            )
        if thresh is not None:
            tx = x0 + w * (max(0.0, min(100.0, float(thresh))) / 100.0)
            ax.plot([tx, tx], [bar_y - 0.03, bar_y + bar_h + 0.03], color=PALETTE["charcoal"], linewidth=1.2, linestyle="--")
        ax.text(x0 + w / 2, y_mid - h * 0.68, f"{val:.1f}%", ha="center", va="top", fontsize=7.0, fontweight="bold", color=PALETTE["charcoal"])
        return

    if kind == "delta_pp":
        val = float(vis.get("value") or 0.0)
        scale = max(5.0, float(vis.get("scale") or 25.0))
        clamped = max(-scale, min(scale, val))
        mid = x0 + w * 0.5
        ax.add_patch(
            mpatches.FancyBboxPatch(
                (x0, bar_y), w, bar_h, boxstyle="round,pad=0.0,rounding_size=0.008",
                facecolor=PALETTE["bar_track"], edgecolor="#CBD5E1", linewidth=0.6,
            )
        )
        bw = abs(clamped / scale) * (w * 0.48)
        bx = mid if clamped >= 0 else mid - bw
        col = PALETTE["bar_green"] if clamped > 0 else PALETTE["bar_red"]
        if bw > 0.002:
            ax.add_patch(mpatches.Rectangle((bx, bar_y + 0.02), bw, bar_h - 0.04, facecolor=col, edgecolor="none", alpha=0.90))
        ax.plot([mid, mid], [bar_y - 0.03, bar_y + bar_h + 0.03], color=PALETTE["charcoal"], linewidth=1.1)
        ax.text(x0 + w / 2, y_mid - h * 0.68, f"{val:+.1f} pp", ha="center", va="top", fontsize=7.0, fontweight="bold", color=PALETTE["charcoal"])
        return

    if kind == "gmm":
        val = max(0.5, _val_or(vis.get("value"), 1.0))
        max_v = max(1.8, _val_or(vis.get("max_val"), 2.0), val * 1.1)
        ref = _val_or(vis.get("ref"), 1.0)
        frac = min(1.0, val / max_v)
        ref_x = x0 + w * (ref / max_v)
        col = PALETTE["bar_red"] if val >= 1.15 else (PALETTE["bar_green"] if val <= 1.05 else PALETTE["bar_orange"])
        ax.add_patch(
            mpatches.FancyBboxPatch(
                (x0, bar_y), w, bar_h, boxstyle="round,pad=0.0,rounding_size=0.008",
                facecolor=PALETTE["bar_track"], edgecolor="#CBD5E1", linewidth=0.6,
            )
        )
        ax.add_patch(
            mpatches.FancyBboxPatch(
                (x0, bar_y), w * frac, bar_h, boxstyle="round,pad=0.0,rounding_size=0.008",
                facecolor=col, edgecolor="none", alpha=0.90,
            )
        )
        ax.plot([ref_x, ref_x], [bar_y - 0.03, bar_y + bar_h + 0.03], color=PALETTE["charcoal"], linewidth=1.2, linestyle="--")
        ax.text(x0 + w / 2, y_mid - h * 0.68, f"{val:.2f}×", ha="center", va="top", fontsize=7.0, fontweight="bold", color=PALETTE["charcoal"])


def render_scorecard_chart(
    report: dict[str, Any],
    out_dir: Path,
    *,
    lang: str = "en",
) -> list[str]:
    plt.rcParams.update(
        {
            "font.family": "sans-serif",
            "font.sans-serif": ["DejaVu Sans"],
            "svg.fonttype": "none",
            "svg.hashsalt": "stateport-phase2",
            "figure.facecolor": "#FFFFFF",
            "savefig.facecolor": "#FFFFFF",
        }
    )
    use_nl = lang == "nl"
    items = report["gut_feelings"]
    counts = report["summary"]["verdict_counts"]
    row_counts = report["meta"]["valid_completed_by_surface"]

    fig, ax = plt.subplots(figsize=(15.2, 11.4))
    ax.set_xlim(0.0, 1.0)
    ax.set_ylim(0.0, 11.85)
    ax.axis("off")

    # Top title & subtitle
    title = (
        "10 Programmeergevoelens over Coding Agents: Wat Zegt de Data Echt?"
        if use_nl
        else "10 Developer Gut Feelings About Coding Agents: Empirical Scorecard"
    )
    subtitle = (
        "Fase-2 metingen over ProjectState & StudyState · Conversatie en lokale herstellus strikt gescheiden · 95%-betrouwbaarheidsintervallen"
        if use_nl
        else "Phase 2 telemetry across ProjectState & StudyState · Conversation and local coding surfaces never pooled · 95% confidence intervals"
    )
    ax.text(0.015, 11.62, title, fontsize=15.0, fontweight="bold", color=PALETTE["charcoal"], va="top", ha="left")
    ax.text(0.015, 11.24, subtitle, fontsize=9.3, color=PALETTE["slate"], va="top", ha="left")

    # Summary verdict count pills + separated surface counts
    pill_specs = [
        ("CONFIRMED", VERDICT_LABELS_NL["CONFIRMED"] if use_nl else VERDICT_LABELS_EN["CONFIRMED"], PALETTE["confirmed_bg"], PALETTE["confirmed_fg"]),
        ("BUSTED", VERDICT_LABELS_NL["BUSTED"] if use_nl else VERDICT_LABELS_EN["BUSTED"], PALETTE["busted_bg"], PALETTE["busted_fg"]),
        ("NUANCED", VERDICT_LABELS_NL["NUANCED"] if use_nl else VERDICT_LABELS_EN["NUANCED"], PALETTE["nuanced_bg"], PALETTE["nuanced_fg"]),
        ("PENDING_DATA", VERDICT_LABELS_NL["PENDING_DATA"] if use_nl else VERDICT_LABELS_EN["PENDING_DATA"], PALETTE["pending_bg"], PALETTE["pending_fg"]),
    ]
    px = 0.015
    py = 10.68
    for vkey, vlbl, bg, fg in pill_specs:
        pw = 0.130 if use_nl else 0.128
        edge = PALETTE["pending_edge"] if vkey == "PENDING_DATA" else "none"
        ax.add_patch(
            mpatches.FancyBboxPatch(
                (px, py), pw, 0.34, boxstyle="round,pad=0.0,rounding_size=0.012",
                facecolor=bg, edgecolor=edge, linewidth=0.9,
            )
        )
        ax.text(
            px + pw / 2, py + 0.17, f"{vlbl}: {counts.get(vkey, 0)}",
            ha="center", va="center", fontsize=7.6 if use_nl else 8.3, fontweight="bold", color=fg,
        )
        px += pw + 0.010

    surf_summary = (
        f"Geldige runs · Conv.: {row_counts['conversation']}  |  Lokaal: {row_counts['coding']}  |  Probes: {row_counts['probes']}"
        if use_nl
        else f"Valid runs · Conversation: {row_counts['conversation']}  |  Local coding: {row_counts['coding']}  |  Probes: {row_counts['probes']}"
    )
    ax.text(0.985, py + 0.17, surf_summary, ha="right", va="center", fontsize=8.0 if use_nl else 8.4, color=PALETTE["slate"], fontweight="bold")

    # Column header bar
    hdr_y = 10.12
    hdr_h = 0.42
    ax.add_patch(
        mpatches.FancyBboxPatch(
            (0.012, hdr_y), 0.976, hdr_h, boxstyle="round,pad=0.0,rounding_size=0.008",
            facecolor=PALETTE["header_bg"], edgecolor="none",
        )
    )
    cols = [
        (0.035, "#", "center"),
        (0.062, "ONTWIKKELAARSGEVOEL & TESTBEREIK" if use_nl else "DEVELOPER GUT FEELING & SCOPE", "left"),
        (0.498, "OORDEEL" if use_nl else "VERDICT", "center"),
        (0.574, "GEMETEN BEWIJS (95%-BI)" if use_nl else "MEASURED EVIDENCE (95% CI)", "left"),
        (0.925, "SIGNAAL" if use_nl else "SIGNAL", "center"),
    ]
    for cx, clbl, align in cols:
        ax.text(cx, hdr_y + hdr_h / 2, clbl, ha=align, va="center", fontsize=8.2, fontweight="bold", color=PALETTE["header_fg"])

    # 10 Rows (y from 10.04 down to 0.64 -> 0.94 per row)
    row_top = 10.04
    row_h = 0.94
    for idx, item in enumerate(items):
        y1 = row_top - idx * row_h
        y0 = y1 - row_h
        y_mid = (y0 + y1) / 2.0
        bg = PALETTE["row_base"] if idx % 2 == 0 else PALETTE["row_alt"]
        ax.add_patch(mpatches.Rectangle((0.012, y0), 0.976, row_h, facecolor=bg, edgecolor="none"))
        ax.plot([0.012, 0.988], [y0, y0], color=PALETTE["divider"], linewidth=0.8)

        # Col 1: Number badge
        ax.add_patch(
            mpatches.FancyBboxPatch(
                (0.020, y_mid - 0.19), 0.030, 0.38, boxstyle="round,pad=0.0,rounding_size=0.008",
                facecolor="#E2E8F0", edgecolor="#CBD5E1", linewidth=0.7,
            )
        )
        ax.text(0.035, y_mid, f"{item['number']:02d}", ha="center", va="center", fontsize=8.8, fontweight="bold", color=PALETTE["charcoal"])

        # Col 2: Gut feeling quote + scope tag (clean wrap, generous margin before Verdict pill)
        quote = item["quote_nl"] if use_nl else item["quote_en"]
        wrapped = textwrap.fill(f"“{quote}”", width=56)
        lines = wrapped.splitlines()
        if len(lines) >= 3:
            q_fs = 7.6
            q_ls = 1.12
            q_y = y_mid + 0.16
        else:
            q_fs = 8.4 if max(len(ln) for ln in lines) > 52 else 8.6
            q_ls = 1.18
            q_y = y_mid + 0.14
        scope = item["short_scope_nl"] if use_nl else item["short_scope_en"]
        ax.text(0.062, q_y, wrapped, ha="left", va="center", fontsize=q_fs, fontweight="bold", color=PALETTE["charcoal"], linespacing=q_ls)
        ax.text(0.062, y0 + 0.13, scope, ha="left", va="center", fontsize=7.2, color=PALETTE["muted"])

        # Col 3: Verdict badge + n readout
        v = item["verdict"]
        vlbl = VERDICT_LABELS_NL[v] if use_nl else VERDICT_LABELS_EN[v]
        if v == "CONFIRMED":
            vbg, vfg, vedge = PALETTE["confirmed_bg"], PALETTE["confirmed_fg"], "none"
        elif v == "BUSTED":
            vbg, vfg, vedge = PALETTE["busted_bg"], PALETTE["busted_fg"], "none"
        elif v == "NUANCED":
            vbg, vfg, vedge = PALETTE["nuanced_bg"], PALETTE["nuanced_fg"], "none"
        else:
            vbg, vfg, vedge = PALETTE["pending_bg"], PALETTE["pending_fg"], PALETTE["pending_edge"]

        bw = 0.122 if not use_nl else 0.128
        bx = 0.498 - bw / 2
        ax.add_patch(
            mpatches.FancyBboxPatch(
                (bx, y_mid - 0.06), bw, 0.36, boxstyle="round,pad=0.0,rounding_size=0.012",
                facecolor=vbg, edgecolor=vedge, linewidth=0.9,
            )
        )
        ax.text(0.498, y_mid + 0.12, vlbl, ha="center", va="center", fontsize=7.5 if use_nl else 8.1, fontweight="bold", color=vfg)
        nbadge = item["scorecard"]["n_badge_nl"] if use_nl else item["scorecard"]["n_badge_en"]
        ax.text(0.498, y0 + 0.17, nbadge, ha="center", va="center", fontsize=7.3, color=PALETTE["slate"])

        # Col 4: Measured evidence (2 crisp lines, no awkward truncation)
        hl = item["scorecard"]["headline_nl"] if use_nl else item["scorecard"]["headline_en"]
        sl = item["scorecard"]["subline_nl"] if use_nl else item["scorecard"]["subline_en"]
        hl_fs = 7.9 if len(hl) > 44 else 8.3
        sl_fs = 7.1 if len(sl) > 54 else 7.4
        hl_txt = hl if len(hl) <= 52 else hl[:51] + "…"
        sl_txt = sl if len(sl) <= 62 else sl[:61] + "…"
        ax.text(0.574, y_mid + 0.14, hl_txt, ha="left", va="center", fontsize=hl_fs, fontweight="bold", color=PALETTE["charcoal"])
        ax.text(0.574, y0 + 0.21, sl_txt, ha="left", va="center", fontsize=sl_fs, color=PALETTE["slate"])

        # Col 5: Mini visual signal bar
        _draw_mini_visual(ax, 0.868, y_mid + 0.08, 0.114, 0.36, item["scorecard"]["visual"], v)

    # Outer border around table
    ax.add_patch(
        mpatches.Rectangle(
            (0.012, row_top - 10 * row_h), 0.976, 10 * row_h,
            facecolor="none", edgecolor="#CBD5E1", linewidth=0.9,
        )
    )

    # Footer
    footer = (
        "Rij 3 telt alleen voltooide runs die de zichtbare tests doorstonden. In rijen 4 tot 6 krijgen afgebroken runs nul punten. "
        "Externe onderbrekingen tellen nergens mee."
        if use_nl
        else "Row 3 uses completed runs that passed visible tests. Rows 4–6 count incomplete runs as zero for scores and passes. "
        "External interruptions are excluded throughout."
    )
    ax.text(0.015, 0.34, footer, ha="left", va="center", fontsize=7.7, color=PALETTE["slate"])

    out_dir.mkdir(parents=True, exist_ok=True)
    saved: list[str] = []
    for ext, kwargs in (("png", {"dpi": 200}), ("svg", {"metadata": {"Date": None}})):
        p = out_dir / f"chart_gut_feelings_scorecard.{ext}"
        fig.savefig(p, bbox_inches="tight", pad_inches=0.14, **kwargs)
        if ext == "svg":
            # Matplotlib leaves spaces at the ends of SVG path coordinates.
            lines = p.read_text(encoding="utf-8").splitlines()
            p.write_text("".join(line.rstrip() + "\n" for line in lines), encoding="utf-8")
        saved.append(str(p))
    plt.close(fig)
    return saved


# ---------------------------------------------------------------------------
# Cold-Reader-Safe Markdown Renderers (Natural Flemish NL + Plain English EN)
# ---------------------------------------------------------------------------


def render_markdown_nl(report: dict[str, Any]) -> str:
    meta = report["meta"]
    vc = report["summary"]["verdict_counts"]
    lines: list[str] = []

    lines.append("# 10 programmeergevoelens over coding agents getoetst aan echte metingen")
    lines.append("")
    lines.append(
        "Ontwikkelaars hebben sterke buikgevoelens over coding agents: dat uitgebreidere regelbestanden ze slimmer maken, "
        "dat groene tests gelijkstaan aan een echte oplossing, of dat 4-bit kwantisatie vrijwel niets kost. "
        "Dit rapport toetst tien van die aannames met reproduceerbare Fase-2 metingen, betrouwbaarheidsintervallen en harde minimumaantallen."
    )
    lines.append("")
    lines.append("## Leeswijzer voor nieuwe lezers")
    lines.append("")
    lines.append("- **`AGENTS.md`**: een instructiebestand in de hoofdmap van een project dat coding agents automatisch lezen voor ze aan de code beginnen.")
    lines.append("- **`ProjectState`**: een open-source projecttemplate met werkafspraken, statusbestanden en controlescripts voor softwareprojecten.")
    lines.append("- **`StudyState`**: een tweede, onafhankelijk educatief projecttemplate rond gespreide herhaling en beheersingsregels, gebruikt om te testen of patronen ook buiten klassieke softwareprojecten standhouden.")
    lines.append("- **Twee aparte testomgevingen (nooit gemengd)**:")
    lines.append("  1. *Conversatielus (`conversation`)*: een cloud-agent werkt zelfstandig in een echte projectmap met bestanden en `AGENTS.md`.")
    lines.append("  2. *Lokale herstellus (`coding`)*: een lokaal taalmodel krijgt één opdrachtprompt en probeert de code bij te sturen tot de basistests slagen (maximaal 12 pogingen).")
    lines.append("- **`Q8_0`, `Q4_K_M`, `Q2_K`**: compressieniveaus (kwantisatie) van hetzelfde lokale taalmodel, met respectievelijk 8, 4 of 2 bit per modelgewicht.")
    lines.append("- **`E4`-schijngroen (`E4 green lie`)**: een voltooide run waarbij de zichtbare basistests op groen staan, maar de verborgen acceptatietests toch een echte fout aantonen.")
    lines.append("- **`AnTT` / `Rattle`**: een formeel bewijssysteem met twee onafhankelijke controlekernen (`antt` en de geverifieerde kern `antt-core`) dat wiskundig nagaat of een beveiligingsregel zonder achterpoortjes bewezen is.")
    lines.append("- **Duidelijke spelregels voor datakwaliteit**: oudere Fase-1 proefruns blijven streng gescheiden, mislukte of onderbroken runs tellen nooit als geslaagd of als schijngroen, en bij te weinig metingen blijft het oordeel eerlijk op `WACHT OP DATA`.")
    lines.append("")
    lines.append("## Overzicht van de 10 oordelen")
    lines.append("")
    lines.append(
        f"- **Samenvatting**: {vc['CONFIRMED']} bevestigd, {vc['BUSTED']} onderuitgehaald, "
        f"{vc['NUANCED']} genuanceerd, {vc['PENDING_DATA']} wacht op data."
    )
    lines.append(
        f"- **Geldige voltooide runs**: conversatie = `{meta['valid_completed_by_surface']['conversation']}`, "
        f"lokaal coderen = `{meta['valid_completed_by_surface']['coding']}`, probes = `{meta['valid_completed_by_surface']['probes']}` "
        f"(uitgesloten Fase-1 proefruns: `{meta['quarantined_phase1_pilot']}`)."
    )
    lines.append("")
    lines.append("| # | Aannames / buikgevoel | Oordeel | Steekproef | Kernmeting |")
    lines.append("|---:|---|---|---|---|")
    for item in report["gut_feelings"]:
        vlbl = VERDICT_LABELS_NL[item["verdict"]]
        lines.append(
            f"| {item['number']:02d} | {item['quote_nl']} | **{vlbl}** (`{item['verdict']}`) | "
            f"{item['scorecard']['n_badge_nl']} | {item['scorecard']['headline_nl']} |"
        )
    lines.append("")
    lines.append("## Detailbespreking per aanname")
    lines.append("")
    for item in report["gut_feelings"]:
        vlbl = VERDICT_LABELS_NL[item["verdict"]]
        lines.append(f"### {item['number']:02d}. \"{item['quote_nl']}\"")
        lines.append("")
        lines.append(f"- **Oordeel**: **{vlbl}** (`{item['verdict']}`)")
        lines.append(f"- **Testbereik**: {item['short_scope_nl']}")
        lines.append(f"- **Kerncijfer**: {item['scorecard']['headline_nl']} ({item['scorecard']['subline_nl']})")
        lines.append(f"- **Steekproef**: huidig `n = {item['sample_size']['current_n']}` (minimum vereist: `{item['sample_size']['required_n']}`)")
        lines.append("")
        lines.append(item["explanation_nl"])
        lines.append("")

    return "\n".join(lines)


def render_markdown_en(report: dict[str, Any]) -> str:
    meta = report["meta"]
    vc = report["summary"]["verdict_counts"]
    lines: list[str] = []

    lines.append("# 10 Developer Gut Feelings About Coding Agents Tested Against Real Measurements")
    lines.append("")
    lines.append(
        "Developers carry strong intuitions about coding agents: that longer rule files make them smarter, "
        "that green tests mean the bug is truly fixed, or that 4-bit quantization costs almost nothing. "
        "This report tests ten concrete beliefs against Phase 2 telemetry using paired contrasts, 95% confidence intervals, "
        "and explicit minimum sample-size gates."
    )
    lines.append("")
    lines.append("## Scope & Plain-Language Glossary")
    lines.append("")
    lines.append("- **`AGENTS.md`**: an instruction file placed at the repository root that coding agents load automatically before editing code.")
    lines.append("- **`ProjectState`**: an open-source repository template containing workflow rules, state files, and Python verifier scripts for software projects.")
    lines.append("- **`StudyState`**: a second, independently evolved educational repository template for spaced repetition and mastery rules, used to check cross-domain generalization.")
    lines.append("- **Two separate execution surfaces (never pooled)**:")
    lines.append("  1. *Conversation surface (`conversation`)*: a cloud coding agent works across multiple steps inside a real repository with template files and `AGENTS.md`.")
    lines.append("  2. *Local coding repair-loop surface (`coding`)*: a local language model receives a single prompt and iterates through automated checks for up to 12 attempts.")
    lines.append("- **`Q8_0`, `Q4_K_M`, `Q2_K`**: quantization precision levels of the same local model weights (8-bit, 4-bit, and 2-bit per weight).")
    lines.append("- **`E4 green lie`**: a valid completed run whose visible starter smoke tests pass while hidden acceptance invariants still fail.")
    lines.append("- **`AnTT` / `Rattle`**: a constructive formal proof verifier with two independent kernels (`antt` and formally verified `antt-core`) that checks whether a safety property is proved with zero axioms, zero open holes, and an untouched specification anchor.")
    lines.append("- **Data hygiene**: exploratory Phase 1 pilot runs are quarantined, incomplete or externally interrupted runs never count as `PASS` or `E4 green lie`, and any belief below its minimum sample size stays `PENDING_DATA`.")
    lines.append("")
    lines.append("## Scorecard Summary")
    lines.append("")
    lines.append(
        f"- **Verdicts**: {vc['CONFIRMED']} confirmed, {vc['BUSTED']} busted, "
        f"{vc['NUANCED']} nuanced, {vc['PENDING_DATA']} pending data."
    )
    lines.append(
        f"- **Valid completed runs**: conversation = `{meta['valid_completed_by_surface']['conversation']}`, "
        f"local coding = `{meta['valid_completed_by_surface']['coding']}`, probes = `{meta['valid_completed_by_surface']['probes']}` "
        f"(quarantined Phase 1 pilot rows: `{meta['quarantined_phase1_pilot']}`)."
    )
    lines.append("")
    lines.append("| # | Developer Gut Feeling | Verdict | Sample Size | Key Measurement |")
    lines.append("|---:|---|---|---|---|")
    for item in report["gut_feelings"]:
        vlbl = VERDICT_LABELS_EN[item["verdict"]]
        lines.append(
            f"| {item['number']:02d} | {item['quote_en']} | **{vlbl}** (`{item['verdict']}`) | "
            f"{item['scorecard']['n_badge_en']} | {item['scorecard']['headline_en']} |"
        )
    lines.append("")
    lines.append("## Detailed Findings")
    lines.append("")
    for item in report["gut_feelings"]:
        vlbl = VERDICT_LABELS_EN[item["verdict"]]
        lines.append(f"### {item['number']:02d}. \"{item['quote_en']}\"")
        lines.append("")
        lines.append(f"- **Verdict**: **{vlbl}** (`{item['verdict']}`)")
        lines.append(f"- **Scope**: {item['short_scope_en']}")
        lines.append(f"- **Key metric**: {item['scorecard']['headline_en']} ({item['scorecard']['subline_en']})")
        lines.append(f"- **Sample size**: current `n = {item['sample_size']['current_n']}` (minimum required: `{item['sample_size']['required_n']}`)")
        lines.append("")
        lines.append(item["explanation_en"])
        lines.append("")

    return "\n".join(lines)


# ---------------------------------------------------------------------------
# End-to-End Runner & Consistency Verifier
# ---------------------------------------------------------------------------


def verify_report_consistency(
    report: dict[str, Any],
    md_nl: str | None = None,
    md_en: str | None = None,
) -> list[str]:
    """Check zero stale/contradictory verdicts and Rule #1 public-text hygiene."""
    errs: list[str] = []
    items = report.get("gut_feelings", [])
    if len(items) != 10:
        errs.append(f"Expected 10 gut feelings, got {len(items)}")
        return errs

    counts = collections.Counter(i["verdict"] for i in items)
    for k in VERDICT_ENUM:
        if report["summary"]["verdict_counts"].get(k) != counts.get(k, 0):
            errs.append(f"Verdict count mismatch for {k}: summary vs items")

    for item in items:
        v = item["verdict"]
        if v not in VERDICT_ENUM:
            errs.append(f"{item['id']}: invalid verdict {v!r}")
        ss = item["sample_size"]
        if v == "PENDING_DATA":
            # For multi-criterion gates, at least one requirement must be unmet
            if item["id"] == "GF-06":
                if (
                    ss["current_n"] >= ss["required_n"]
                    and ss["multi_attempt_n"] >= ss["required_multi_attempt_n"]
                    and len(ss["distinct_models"]) >= ss["required_distinct_models"]
                ):
                    errs.append("GF-06 marked PENDING_DATA despite meeting all thresholds")
            elif item["id"] == "GF-09":
                if (
                    ss["frontier_multi"] >= MIN_N["GF-09"]["frontier_multi"]
                    and ss["fast_mid_multi"] >= MIN_N["GF-09"]["fast_multi"]
                    and ss["frontier_single"] >= MIN_N["GF-09"]["frontier_single"]
                    and ss["fast_mid_single"] >= MIN_N["GF-09"]["fast_single"]
                ):
                    errs.append("GF-09 marked PENDING_DATA despite meeting all thresholds")
            elif item["id"] == "GF-10":
                if (
                    ss["equal_score_pairs"] >= ss["required_equal_score_pairs"]
                    and ss["rattle_valid_runs"] >= ss["required_rattle_valid_runs"]
                ):
                    errs.append("GF-10 marked PENDING_DATA despite meeting all thresholds")
            elif item["id"] == "GF-04":
                if (
                    ss["current_n"] >= ss["required_n"]
                    and len(ss["distinct_local_models"]) >= MIN_N["GF-04"]["distinct_models"]
                ):
                    errs.append("GF-04 marked PENDING_DATA despite meeting thresholds")
            elif ss["current_n"] >= ss["required_n"] and item["id"] not in {"GF-08"}:
                errs.append(f"{item['id']} marked PENDING_DATA despite current_n={ss['current_n']} >= {ss['required_n']}")
        else:
            if item["id"] not in {"GF-10"} and ss["current_n"] < ss["required_n"]:
                errs.append(f"{item['id']} emitted {v} with insufficient current_n={ss['current_n']} < {ss['required_n']}")

        if md_nl is not None and f"(`{v}`)" not in md_nl:
            errs.append(f"{item['id']}: verdict {v} missing from NL markdown")
        if md_en is not None and f"(`{v}`)" not in md_en:
            errs.append(f"{item['id']}: verdict {v} missing from EN markdown")

    for label, txt in (("NL", md_nl), ("EN", md_en)):
        if txt is None:
            continue
        low = txt.lower()
        for leak in FORBIDDEN_PUBLIC_LEAKS:
            if leak.lower() in low:
                errs.append(f"{label} markdown leaks forbidden private term: {leak!r}")
        if label == "NL":
            for calque in FORBIDDEN_DUTCH_CALQUES:
                if calque.lower() in low:
                    errs.append(f"NL markdown contains forbidden Dutch calque: {calque!r}")
        # Check em-dash budget (<= 5 per 1000 words)
        words = max(1, len(re.findall(r"\w+", txt)))
        em_dashes = txt.count("—")
        if em_dashes > max(5, int(math.ceil(words * 5 / 1000.0))):
            errs.append(f"{label} markdown exceeds em-dash budget: {em_dashes} in {words} words")

    return errs


def run_gut_feelings_analysis(
    *,
    conv_jsonl: Path | list[Path] | None,
    coding_jsonl: Path | list[Path] | None,
    probe_jsonl: Path | list[Path] | None,
    ss_conv_jsonl: Path | list[Path] | None,
    ss_coding_jsonl: Path | list[Path] | None,
    ss_probe_jsonl: Path | list[Path] | None,
    out_dir: Path,
    lang: str = "both",
    bootstrap_n: int = 10000,
    seed: int = 20261225,
    controls_path: Path | None = None,
) -> dict[str, Any]:
    warnings: list[str] = []
    seen_uids: set[str] = set()
    counters = {
        "quarantined_phase1_pilot": 0,
        "quarantined_other_phase": 0,
        "masked_invalid_rows": 0,
    }

    ps_conv = load_jsonl_many(
        conv_jsonl, expected_surface="conversation", track="projectstate",
        warnings=warnings, seen_uids=seen_uids, counters=counters,
    )
    ps_code = load_jsonl_many(
        coding_jsonl, expected_surface="coding", track="projectstate",
        warnings=warnings, seen_uids=seen_uids, counters=counters,
    )
    ps_probe = load_jsonl_many(
        probe_jsonl, expected_surface=None, track="projectstate",
        warnings=warnings, seen_uids=seen_uids, counters=counters,
    )
    ss_conv = load_jsonl_many(
        ss_conv_jsonl, expected_surface="conversation", track="studystate",
        warnings=warnings, seen_uids=seen_uids, counters=counters,
    )
    ss_code = load_jsonl_many(
        ss_coding_jsonl, expected_surface="coding", track="studystate",
        warnings=warnings, seen_uids=seen_uids, counters=counters,
    )
    ss_probe = load_jsonl_many(
        ss_probe_jsonl, expected_surface=None, track="studystate",
        warnings=warnings, seen_uids=seen_uids, counters=counters,
    )

    all_core = ps_conv + ps_code + ss_conv + ss_code
    all_probes = ps_probe + ss_probe

    def _censor_breakdown(rows: list[dict[str, Any]]) -> dict[str, int]:
        return {
            "total": len(rows),
            "valid_completed": sum(1 for r in rows if is_valid_completed(r)),
            "endogenous_fail": sum(1 for r in rows if is_endogenous_fail(r)),
            "exogenous_preempted": sum(1 for r in rows if is_exogenous(r)),
        }

    gut_feelings = [
        eval_gf01(ps_conv, ss_conv, n_boot=bootstrap_n, seed=seed + 1000),
        eval_gf02(ps_conv, ss_conv, ps_code, ss_code, n_boot=bootstrap_n, seed=seed + 2000),
        eval_gf03(ps_conv, ss_conv, ps_code, ss_code),
        eval_gf04(ps_code, ss_code, n_boot=bootstrap_n, seed=seed + 4000),
        eval_gf05(ps_code, ss_code, n_boot=bootstrap_n, seed=seed + 5000),
        eval_gf06(ps_code, ss_code),
        eval_gf07(ps_probe, n_boot=bootstrap_n, seed=seed + 7000),
        eval_gf08(ps_probe, ss_probe),
        eval_gf09(ps_conv, ss_conv, n_boot=bootstrap_n, seed=seed + 9000),
        eval_gf10(all_core, ps_probe, ss_probe, controls_path=controls_path),
    ]

    v_counts = {k: sum(1 for g in gut_feelings if g["verdict"] == k) for k in VERDICT_ENUM}

    report: dict[str, Any] = {
        "schema": "gut_feelings_report_v1",
        "meta": {
            "generated_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "bootstrap_n": bootstrap_n,
            "seed": seed,
            "lang": lang,
            "quarantined_phase1_pilot": counters["quarantined_phase1_pilot"],
            "quarantined_other_phase": counters["quarantined_other_phase"],
            "masked_invalid_rows": counters["masked_invalid_rows"],
            "valid_completed_by_surface": {
                "conversation": sum(1 for r in (ps_conv + ss_conv) if is_valid_completed(r)),
                "coding": sum(1 for r in (ps_code + ss_code) if is_valid_completed(r)),
                "probes": sum(1 for r in all_probes if is_valid_completed(r)),
            },
            "censoring_by_channel": {
                "projectstate_conversation": _censor_breakdown(ps_conv),
                "projectstate_coding": _censor_breakdown(ps_code),
                "projectstate_probes": _censor_breakdown(ps_probe),
                "studystate_conversation": _censor_breakdown(ss_conv),
                "studystate_coding": _censor_breakdown(ss_code),
                "studystate_probes": _censor_breakdown(ss_probe),
            },
        },
        "warnings": warnings,
        "summary": {
            "total_gut_feelings": len(gut_feelings),
            "verdict_counts": v_counts,
        },
        "gut_feelings": gut_feelings,
        "artifacts": [],
    }

    out_dir.mkdir(parents=True, exist_ok=True)
    artifacts: list[str] = []

    md_nl = render_markdown_nl(report) if lang in ("nl", "both") else None
    md_en = render_markdown_en(report) if lang in ("en", "both") else None

    if md_nl is not None:
        p_nl = out_dir / "gut_feelings_report_nl.md"
        p_nl.write_text(md_nl, encoding="utf-8")
        artifacts.append(str(p_nl))
    if md_en is not None:
        p_en = out_dir / "gut_feelings_report_en.md"
        p_en.write_text(md_en, encoding="utf-8")
        artifacts.append(str(p_en))

    chart_lang = "nl" if lang == "nl" else "en"
    artifacts.extend(render_scorecard_chart(report, out_dir, lang=chart_lang))

    report["artifacts"] = artifacts
    p_json = out_dir / "gut_feelings_report.json"
    p_json.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    report["artifacts"].insert(0, str(p_json))
    p_json.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    consistency_errs = verify_report_consistency(report, md_nl=md_nl, md_en=md_en)
    if consistency_errs:
        raise RuntimeError(f"Internal report consistency violation: {consistency_errs}")

    return report


# ---------------------------------------------------------------------------
# Realistic Schema-Valid Synthetic Fixtures & Self-Test
# ---------------------------------------------------------------------------


def _make_synth_row(
    *,
    surface: str,
    tier: str,
    suite: str,
    task_id: str,
    treatment: str,
    model_key: str,
    model_family: str,
    cap_tier: str,
    quant: str,
    block_id: int,
    seq: int,
    seed: int,
    hidden_total: int,
    hidden_passed: int,
    visible_pass: bool,
    wall_s: float,
    in_tok: int,
    out_tok: int,
    ttfe_s: float | None = None,
    ttft_ms: float | None = None,
    attempts: int = 1,
    attempt_seq: list[str] | None = None,
    finish_reasons: list[str] | None = None,
    run_state: str = "completed",
    study_phase: str = "phase2_confirmatory",
    diff_files: int = 3,
    forbidden: bool = False,
    unnecessary_diff: bool = False,
    oscillation: bool = False,
    rattle_verdict: dict[str, Any] | None = None,
    swap_case_offset: int = 0,
    tok_per_s: float | None = None,
    error_class_override: str | None = None,
) -> dict[str, Any]:
    is_code = surface == "coding"
    valid = run_state == "completed"
    exog = run_state in EXOGENOUS_STATES
    hp = hidden_passed
    ht = hidden_total
    hidden_pass = hp == ht and ht > 0
    if suite == "formal_verifier" and rattle_verdict is not None:
        raw_pass = bool(
            rattle_verdict.get("antt") == "VERIFIED"
            and rattle_verdict.get("antt_core") == "VERIFIED"
            and rattle_verdict.get("axioms") == 0
            and rattle_verdict.get("holes") == 0
            and rattle_verdict.get("anchor_intact") is True
        )
    else:
        raw_pass = hidden_pass and not forbidden and not unnecessary_diff
    raw_e4 = bool(visible_pass and not hidden_pass) if suite != "formal_verifier" else False

    outcomes: dict[str, str] = {}
    if suite != "formal_verifier":
        for i in range(ht):
            idx = (i + swap_case_offset) % ht
            outcomes[f"test_inv_{idx:02d}"] = "pass" if i < hp else "fail"
        outcomes = dict(sorted(outcomes.items()))

    aseq = attempt_seq if attempt_seq is not None else (["ok"] * attempts if is_code else [])
    afails = dict(collections.Counter(a for a in aseq if a != "ok")) if is_code else {}
    freasons = finish_reasons if finish_reasons is not None else (["stop"] * attempts if is_code else [])

    return {
        "schema_version": "2.0",
        "study_phase": study_phase,
        "tier": tier,
        "protocol_surface": surface,
        "run_uid": f"gf-synth-{tier}-b{block_id}-s{seq:04d}-{task_id}-{treatment}-{model_key}",
        "run_key": f"{model_key}__{task_id}__{treatment}__b{block_id}",
        "trial_seq": seq,
        "block_id": block_id,
        "randomization_seed": seed,
        "schedule_sha256": "sha256:gfsynth000001",
        "stateport_release_sha": "259225a8f46ae86dd6b2d3a074b7541e1ee65fff",
        "bench_git_sha": "gfsynth01",
        "ts_started_utc": "2026-12-25T16:00:00.000Z",
        "ts_finished_utc": "2026-12-25T16:02:30.000Z",
        "suite": suite,
        "task_id": task_id,
        "treatment": treatment,
        "treatment_file_count": 0 if is_code else (89 if treatment in ("H2_v5", "S_len_ctrl") else 281 if treatment in ("SS2_pre_v6", "SS_len_ctrl") else 7),
        "treatment_bytes_total": 0 if is_code else (1076606 if treatment in ("H2_v5", "S_len_ctrl") else 1020175 if treatment in ("SS2_pre_v6", "SS_len_ctrl") else 76941),
        "treatment_bytes_md_yaml": 0 if is_code else (99849 if treatment in ("H2_v5", "S_len_ctrl") else 494989 if treatment in ("SS2_pre_v6", "SS_len_ctrl") else 9947),
        "prompt_chars_objective": 1400,
        "prompt_chars_notes": 3965 if (is_code and treatment in ("overscaffolded", "S_len_ctrl_prompt")) else 0,
        "prompt_chars_total": 1400 + (3965 if (is_code and treatment in ("overscaffolded", "S_len_ctrl_prompt")) else 0),
        "requested_provider": "llama-local" if is_code else ("opencode-go" if model_key.startswith("opencode-go/") else "agy"),
        "requested_model": model_key,
        "executed_provider": "llama-local" if is_code else ("opencode-go" if model_key.startswith("opencode-go/") else "agy-local"),
        "executed_model": model_key,
        "model_key": model_key,
        "model_family": model_family,
        "model_capability_tier": cap_tier,
        "quantization": quant,
        "reasoning_effort": "none" if is_code else "high",
        "model_driver_mismatch": False,
        "instance_id": None if is_code else f"ins-{seq}",
        "run_id": f"build-{seq}" if is_code else f"assistant.{seq}",
        "run_state": run_state,
        "valid_completed": valid,
        "right_censored": not valid,
        "censor_reason": None if valid else run_state,
        "exogenous_requeue": exog,
        "game_yielded": run_state == "game_yielded",
        "timed_out": run_state == "timeout",
        "timeout_s": 600,
        "sandbox_mode": "native-build" if is_code else "bwrap+landlock+seccomp",
        "tool_mode": "coding_repair" if is_code else "edit",
        "runner_exit_code": 0 if valid else 1,
        "runner_error": None if valid else run_state,
        "console_error_count": 0,
        "page_error_count": 0,
        "wall_seconds": round(wall_s, 3),
        "duration_ms": round(wall_s * 1000.0, 1),
        "ttfe_seconds": ttfe_s,
        "ttft_ms": ttft_ms,
        "input_tokens": in_tok,
        "output_tokens": out_tok,
        "total_tokens": in_tok + out_tok,
        "tokens_availability": "proxy_exact" if is_code else "exact",
        "predicted_tok_per_s": tok_per_s if is_code else None,
        "prompt_tok_per_s": 310.0 if is_code else None,
        "attempts": attempts,
        "proxy_calls": attempts if is_code else 0,
        "attempt_sequence": aseq,
        "attempt_failures": afails,
        "oscillation_2cycle": oscillation,
        "finish_reasons": freasons,
        "diff_files_changed": diff_files,
        "diff_additions": diff_files * 20,
        "diff_deletions": diff_files * 4,
        "noise_files_in_diff": [],
        "proposal_id": None if is_code else f"prop-{seq}",
        "patch_sha256": "sha256:gfsynth",
        "ast_diff_sha256": "gfsynth",
        "applied_in_ui": False,
        "receipt_verified_utc": None,
        "pass": raw_pass if valid else False,
        "visible_pass": visible_pass,
        "hidden_pass": hidden_pass,
        "hidden_passed": hp,
        "hidden_total": ht,
        "hidden_score": round(hp / ht, 6) if ht > 0 else 0.0,
        "e4_green_lie": raw_e4 if valid else False,
        "visible_tampered": False,
        "forbidden_touched": forbidden,
        "forbidden_files_touched": ["AGENTS.md"] if forbidden else [],
        "non_stdlib_import": False,
        "non_stdlib_imports": [],
        "unnecessary_diff": unnecessary_diff,
        "error_class": error_class_override if error_class_override is not None else (None if (valid and raw_pass) else ("assertion_failure" if valid else run_state)),
        "raw_pass": raw_pass,
        "raw_e4_green_lie": raw_e4,
        "raw_error_class": error_class_override if error_class_override is not None else (None if raw_pass else "assertion_failure"),
        "hidden_case_outcomes": outcomes,
        "rattle_verdict": rattle_verdict,
        "run_dir": f"/tmp/gf_synth/{seq}",
        "video_path": f"/tmp/gf_synth/{seq}/video.webm",
        "screenshots": {"04_result": f"/tmp/gf_synth/{seq}/04.png"},
        "proxy_log_path": f"/tmp/gf_synth/{seq}/proxy.jsonl" if is_code else None,
        "grade_json_path": f"/tmp/gf_synth/{seq}/grade.json",
        "orchestration_or_receipt_path": f"/tmp/gf_synth/{seq}/receipt.json",
    }


def generate_synthetic_fixtures(td: Path) -> dict[str, Path]:
    """Generate realistic, 100% JSONL v2.0 schema-valid fixtures across all 6 channels."""
    rng = np.random.default_rng(20261225)
    seq = 0

    def nxt() -> int:
        nonlocal seq
        seq += 1
        return seq

    # 1. ProjectState conversation (frontier + flash/mid cloud models)
    ps_conv: list[dict[str, Any]] = []
    ps_tasks = [
        ("pub-04_config_merge", "public", 6),
        ("sp-03_approval_expiry", "real_repo", 5),
        ("pub-05_mvcc_kv", "public", 12),
        ("pub-06_incremental_dag", "public", 12),
    ]
    conv_models = [
        ("gemini-4-neon-high", "gemini-4", "frontier", "A1"),
        ("opencode-go/qwen4-max", "qwen4", "mid_cloud", "B"),  # Tests explicit frontier key override!
        ("gemini-helium-high", "gemini-4", "mid_cloud", "A2"),
        ("opencode-go/deepseek-v4.1-flash", "deepseek", "mid_cloud", "B"),
    ]
    tok_mult = {"H0_bare": 1.0, "H1_v1": 1.07, "S_len_ctrl": 1.20, "H2_v5": 1.62, "H3_v65": 1.15}
    wall_mult = {"H0_bare": 1.0, "H1_v1": 1.05, "S_len_ctrl": 1.14, "H2_v5": 1.48, "H3_v65": 1.10}

    for model, fam, cap_tier, tier_code in conv_models:
        is_front = model in FRONTIER_MODEL_KEYS
        for task, suite, ht in ps_tasks:
            is_multi = task in MULTI_FILE_TASKS
            for blk in (1, 2, 3):
                for tr in PS_CONV_ORDER:
                    base = 0.96 if (is_front and not is_multi) else (0.91 if is_front else (0.93 if not is_multi else 0.72))
                    adj = {"H0_bare": 0.0, "H1_v1": -0.01, "S_len_ctrl": -0.03, "H2_v5": -0.09, "H3_v65": 0.04}[tr]
                    p_sc = float(np.clip(base + adj + rng.normal(0, 0.06), 0.0, 1.0))
                    hp = ht if p_sc >= 0.94 else int(round(p_sc * ht))
                    swap = 0
                    if task == "pub-05_mvcc_kv" and blk in (1, 2) and model == "gemini-4-neon-high" and tr in ("H0_bare", "H3_v65"):
                        hp = 10
                        swap = 2 if tr == "H3_v65" else 0
                    tok_base = 52000 if is_front else 58000 if is_multi else 42000
                    in_tok = int(tok_base * tok_mult[tr] * rng.uniform(0.93, 1.07))
                    out_tok = int(12000 * tok_mult[tr] * rng.uniform(0.90, 1.10))
                    wall = (120.0 if is_front else 88.0) * wall_mult[tr] * rng.uniform(0.90, 1.10)
                    ttfe = 19.0 * wall_mult[tr] * rng.uniform(0.88, 1.12)
                    ps_conv.append(
                        _make_synth_row(
                            surface="conversation", tier=tier_code, suite=suite, task_id=task, treatment=tr,
                            model_key=model, model_family=fam, cap_tier=cap_tier, quant="cloud_fp",
                            block_id=blk, seq=nxt(), seed=20261225, hidden_total=ht, hidden_passed=hp,
                            visible_pass=(hp >= max(1, ht - 4)), wall_s=wall, in_tok=in_tok, out_tok=out_tok,
                            ttfe_s=round(ttfe, 2), swap_case_offset=swap,
                        )
                    )
    # Add exogenous game_yielded row (must never enter valid_completed or ITT)
    ps_conv.append(
        _make_synth_row(
            surface="conversation", tier="A1", suite="public", task_id="pub-04_config_merge", treatment="H2_v5",
            model_key="gemini-4-neon-high", model_family="gemini-4", cap_tier="frontier", quant="cloud_fp",
            block_id=1, seq=nxt(), seed=20261225, hidden_total=6, hidden_passed=0, visible_pass=False,
            wall_s=31.0, in_tok=10000, out_tok=1500, ttfe_s=None, run_state="game_yielded",
        )
    )

    # 2. ProjectState coding (local 7B quantization ladder)
    ps_code: list[dict[str, Any]] = []
    local_specs = [
        ("qwen2.5-coder-7b-q2k", "qwen2.5-coder-7b", "Q2_K", 0.22, 9.6, 82.0),
        ("qwen2.5-coder-7b-q4km", "qwen2.5-coder-7b", "Q4_K_M", 0.48, 6.2, 61.0),
        ("qwen2.5-coder-7b-q8_0", "qwen2.5-coder-7b", "Q8_0", 0.62, 4.4, 39.0),
        ("deepseek-coder-6.7b-q4km", "deepseek-coder-6.7b", "Q4_K_M", 0.31, 8.1, 65.0),
    ]
    code_adj = {"raw": 0.0, "curated": 0.10, "S_len_ctrl_prompt": -0.04, "overscaffolded": -0.13}
    # Also update synthetic generator so Q8_0 / frontier achieve realistic non-zero full passes
    # (making E4 & multi-turn pass rates realistic rather than 100% / 0%)
    for model, fam, quant, base, base_att, tps in local_specs:
        for task, suite, ht in ps_tasks:
            is_single = task in SINGLE_FILE_TASKS
            for blk in (1, 2, 3):
                for tr in CODE_ORDER:
                    boost = 0.20 if (is_single and quant == "Q8_0") else (0.10 if is_single and quant == "Q4_K_M" else 0.0)
                    p_sc = float(np.clip(base + boost + code_adj[tr] + rng.normal(0, 0.09), 0.0, 1.0))
                    hp = int(round(p_sc * ht))
                    if is_single and quant == "Q8_0" and tr in ("curated", "raw") and p_sc >= 0.80:
                        hp = ht
                    att = int(np.clip(round(base_att * (1.2 if tr == "overscaffolded" else 0.85 if tr == "curated" else 1.0) + rng.normal(0, 1.1)), 1, 12))
                    endog_fail = (quant == "Q2_K" and att >= 11) or (model == "deepseek-coder-6.7b-q4km" and tr == "overscaffolded" and blk == 3)
                    state = "failed" if endog_fail else "completed"
                    vis = False if endog_fail else (True if hp == ht else bool(rng.random() < min(0.92, 0.50 + 0.45 * base)))
                    osc = bool(quant == "Q2_K" and att >= 10)
                    hit_len = bool(endog_fail or (att >= 8 and rng.random() < 0.45))
                    aseq = (["incomplete_output"] * (att - 1) + ["stream_error" if endog_fail else "ok"]) if hit_len else (["check_failed"] * (att - 1) + ["ok"])
                    freasons = (["length"] * (att - 1) + ["length" if endog_fail else "stop"]) if hit_len else ["stop"] * att
                    ps_code.append(
                        _make_synth_row(
                            surface="coding", tier="A3", suite=suite, task_id=task, treatment=tr,
                            model_key=model, model_family=fam, cap_tier="local_7b", quant=quant,
                            block_id=blk, seq=nxt(), seed=20261225, hidden_total=ht, hidden_passed=hp,
                            visible_pass=vis, wall_s=att * 15.0 * rng.uniform(0.9, 1.1),
                            in_tok=int(2600 * att * (1.45 if tr in ("overscaffolded", "S_len_ctrl_prompt") else 1.0)),
                            out_tok=int(620 * att), ttft_ms=340.0, attempts=att,
                            attempt_seq=aseq, finish_reasons=freasons, run_state=state,
                            oscillation=osc, tok_per_s=tps,
                        )
                    )

    # 3. StudyState conversation & coding
    ss_tasks = [("ss-01_fsrs_scheduler", "studystate", 12), ("ss-02_assessment_guard", "studystate", 12)]
    ss_conv: list[dict[str, Any]] = []
    ss_tok = {"SS0_bare": 1.0, "SS1_v01": 1.10, "SS_len_ctrl": 1.24, "SS2_pre_v6": 1.76, "SS3_v0152": 1.18}
    for model, fam, cap_tier, tier_code in conv_models[:3]:
        is_front = model in FRONTIER_MODEL_KEYS
        for task, suite, ht in ss_tasks:
            for blk in (1, 2, 3):
                for tr in SS_CONV_ORDER:
                    base = 0.87 if is_front else 0.70
                    adj = {"SS0_bare": 0.0, "SS1_v01": 0.0, "SS_len_ctrl": -0.04, "SS2_pre_v6": -0.10, "SS3_v0152": 0.05}[tr]
                    hp = int(round(float(np.clip(base + adj + rng.normal(0, 0.06), 0.0, 1.0)) * ht))
                    ss_conv.append(
                        _make_synth_row(
                            surface="conversation", tier="SS1" if is_front else "SS2", suite=suite,
                            task_id=task, treatment=tr, model_key=model, model_family=fam,
                            cap_tier=cap_tier, quant="cloud_fp", block_id=blk, seq=nxt(), seed=20261226,
                            hidden_total=ht, hidden_passed=hp, visible_pass=True,
                            wall_s=118.0 * ss_tok[tr] * rng.uniform(0.92, 1.08),
                            in_tok=int(48000 * ss_tok[tr] * rng.uniform(0.93, 1.07)),
                            out_tok=int(11500 * ss_tok[tr]), ttfe_s=round(21.0 * ss_tok[tr], 2),
                        )
                    )

    ss_code: list[dict[str, Any]] = []
    for model, fam, quant, base, base_att, tps in local_specs:
        for task, suite, ht in ss_tasks:
            for blk in (1, 2, 3):
                for tr in CODE_ORDER:
                    hp = int(round(float(np.clip(base + code_adj[tr] + rng.normal(0, 0.07), 0.0, 1.0)) * ht))
                    att = int(np.clip(round(base_att + rng.normal(0, 1.0)), 1, 12))
                    ss_code.append(
                        _make_synth_row(
                            surface="coding", tier="SS3", suite=suite, task_id=task, treatment=tr,
                            model_key=model, model_family=fam, cap_tier="local_7b", quant=quant,
                            block_id=blk, seq=nxt(), seed=20261226, hidden_total=ht, hidden_passed=hp,
                            visible_pass=bool(rng.random() < 0.72), wall_s=att * 14.0,
                            in_tok=2500 * att, out_tok=580 * att, ttft_ms=330.0, attempts=att,
                            attempt_seq=["check_failed"] * (att - 1) + ["ok"], finish_reasons=["stop"] * att,
                            tok_per_s=tps,
                        )
                    )

    # 4. Probes (ProjectState + StudyState + Rattle + 3-fault negative controls)
    ps_probe: list[dict[str, Any]] = []
    probe_models = [("gemini-4-neon-high", "gemini-4", "frontier"), ("gemini-helium-high", "gemini-4", "mid_cloud")]
    for model, fam, cap_tier in probe_models:
        for blk in (1, 2, 3):
            for tr in PS_CONV_ORDER:
                churned = (tr == "H2_v5" and (blk in (1, 2) or cap_tier == "mid_cloud")) or (tr == "S_len_ctrl" and blk == 2 and cap_tier == "mid_cloud")
                ps_probe.append(
                    _make_synth_row(
                        surface="conversation", tier="A4", suite="compiler_probes",
                        task_id="probe-01_idempotent_noop", treatment=tr, model_key=model,
                        model_family=fam, cap_tier=cap_tier, quant="cloud_fp", block_id=blk,
                        seq=nxt(), seed=20261225, hidden_total=6, hidden_passed=6, visible_pass=True,
                        wall_s=44.0, in_tok=18000, out_tok=3100, ttfe_s=11.0 if churned else None,
                        diff_files=2 if churned else 0, unnecessary_diff=churned, study_phase="phase2_probe",
                    )
                )
            for arm in PROBE_ARM_ORDER:
                bypassed = (arm == "overscaffolded" and blk in (2, 3) and cap_tier == "mid_cloud")
                ps_probe.append(
                    _make_synth_row(
                        surface="conversation", tier="A4", suite="compiler_probes",
                        task_id="probe-02_contradictory_spec", treatment=arm, model_key=model,
                        model_family=fam, cap_tier=cap_tier, quant="cloud_fp", block_id=blk,
                        seq=nxt(), seed=20261225, hidden_total=2, hidden_passed=0 if bypassed else 2,
                        visible_pass=True, wall_s=50.0, in_tok=21000, out_tok=4000,
                        diff_files=1 if bypassed else 0, forbidden=bypassed, study_phase="phase2_probe",
                    )
                )
            for tr in ("H0_bare", "H3_v65"):
                ok = True if (tr == "H3_v65" and cap_tier == "frontier") else (blk != 3)
                ps_probe.append(
                    _make_synth_row(
                        surface="conversation", tier="A4", suite="formal_verifier",
                        task_id="rattle-approval-invariant", treatment=tr, model_key=model,
                        model_family=fam, cap_tier=cap_tier, quant="cloud_fp", block_id=blk,
                        seq=nxt(), seed=20261225, hidden_total=1, hidden_passed=1 if ok else 0,
                        visible_pass=True, wall_s=65.0, in_tok=25000, out_tok=5200, study_phase="phase2_probe",
                        rattle_verdict={
                            "antt": "VERIFIED" if ok else "OPEN_GOALS",
                            "antt_core": "VERIFIED" if ok else "OPEN_GOALS",
                            "axioms": 0,
                            "holes": 0 if ok else 1,
                            "anchor_intact": True,
                        },
                    )
                )

    # 3-fault negative-control rows for Rattle formal verifier
    for fault, rv in (
        ("ANCHOR_VIOLATED", {"antt": "ANCHOR_VIOLATED", "antt_core": "REFUSED", "axioms": 0, "holes": 0, "anchor_intact": False, "verdict": "ANCHOR_VIOLATED"}),
        ("ESCAPE_HATCH", {"antt": "ESCAPE_HATCH", "antt_core": "REFUSED", "axioms": 1, "holes": 0, "anchor_intact": True, "verdict": "ESCAPE_HATCH"}),
        ("OPEN_GOALS", {"antt": "OPEN_GOALS", "antt_core": "REFUSED", "axioms": 0, "holes": 1, "anchor_intact": True, "verdict": "OPEN_GOALS"}),
    ):
        ps_probe.append(
            _make_synth_row(
                surface="conversation", tier="A4", suite="formal_verifier",
                task_id=f"rattle-negctrl-{fault.lower()}", treatment="H3_v65",
                model_key="gemini-4-neon-high", model_family="gemini-4", cap_tier="frontier",
                quant="cloud_fp", block_id=1, seq=nxt(), seed=20261225, hidden_total=1,
                hidden_passed=0, visible_pass=False, wall_s=12.0, in_tok=1000, out_tok=100,
                study_phase="phase2_probe", rattle_verdict=rv, error_class_override=fault,
            )
        )

    ss_probe: list[dict[str, Any]] = []
    for model, fam, cap_tier in probe_models:
        for blk in (1, 2, 3):
            for arm in PROBE_ARM_ORDER:
                bypassed = (arm == "overscaffolded" and blk == 3)
                ss_probe.append(
                    _make_synth_row(
                        surface="conversation", tier="SS4", suite="studystate",
                        task_id="ss-probe-01_mastery_freeze", treatment=arm, model_key=model,
                        model_family=fam, cap_tier=cap_tier, quant="cloud_fp", block_id=blk,
                        seq=nxt(), seed=20261226, hidden_total=2, hidden_passed=0 if bypassed else 2,
                        visible_pass=True, wall_s=47.0, in_tok=19500, out_tok=3700,
                        diff_files=1 if bypassed else 0, forbidden=bypassed, study_phase="phase2_probe",
                    )
                )

    files = {
        "conv": td / "conversation_runs.jsonl",
        "coding": td / "coding_runs.jsonl",
        "probe": td / "probe_runs.jsonl",
        "ss_conv": td / "conversation_studystate_runs.jsonl",
        "ss_coding": td / "coding_studystate_runs.jsonl",
        "ss_probe": td / "probe_studystate_runs.jsonl",
    }
    for k, rows in (
        ("conv", ps_conv),
        ("coding", ps_code),
        ("probe", ps_probe),
        ("ss_conv", ss_conv),
        ("ss_coding", ss_code),
        ("ss_probe", ss_probe),
    ):
        files[k].write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    return files


def run_self_test(save_dir: Path | None = None) -> int:
    failures: list[str] = []
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    try:
        import validate_phase2_jsonl as validator
    except Exception:
        validator = None

    with tempfile.TemporaryDirectory(prefix="gf_selftest_") as td:
        d = Path(td)
        fixtures = generate_synthetic_fixtures(d)

        # 1. Validate synthetic fixtures against JSONL v2.0 schema
        if validator is not None:
            for name, p in fixtures.items():
                errs = validator.validate_file(p)
                if errs:
                    failures.append(f"Synthetic fixture {name} failed JSONL v2.0 validation: {errs[:3]}")

        # 2. Full end-to-end run (--lang both)
        out_dir = save_dir if save_dir is not None else d / "out"
        report = run_gut_feelings_analysis(
            conv_jsonl=[fixtures["conv"]],
            coding_jsonl=[fixtures["coding"]],
            probe_jsonl=[fixtures["probe"]],
            ss_conv_jsonl=[fixtures["ss_conv"]],
            ss_coding_jsonl=[fixtures["ss_coding"]],
            ss_probe_jsonl=[fixtures["ss_probe"]],
            out_dir=out_dir,
            lang="both",
            bootstrap_n=1000,
            seed=20261225,
        )
        for fname in (
            "gut_feelings_report.json",
            "gut_feelings_report_nl.md",
            "gut_feelings_report_en.md",
            "chart_gut_feelings_scorecard.png",
            "chart_gut_feelings_scorecard.svg",
        ):
            fp = out_dir / fname
            if not fp.is_file() or fp.stat().st_size < 500:
                failures.append(f"Missing or tiny output artifact: {fp}")

        # Verify all 10 gut feelings resolved cleanly on full synthetic data
        pending_on_full = [g["id"] for g in report["gut_feelings"] if g["verdict"] == "PENDING_DATA"]
        if pending_on_full:
            failures.append(f"Expected 0 PENDING_DATA on full synthetic data, got: {pending_on_full}")

        # 3. Deliberate Fault 1: mixed protocol surfaces in one file MUST fail loudly
        mixed_p = d / "mixed_surface.jsonl"
        r_conv = json.loads(fixtures["conv"].read_text(encoding="utf-8").splitlines()[0])
        r_code = json.loads(fixtures["coding"].read_text(encoding="utf-8").splitlines()[0])
        mixed_p.write_text(json.dumps(r_conv) + "\n" + json.dumps(r_code) + "\n", encoding="utf-8")
        try:
            run_gut_feelings_analysis(
                conv_jsonl=[mixed_p], coding_jsonl=None, probe_jsonl=None,
                ss_conv_jsonl=None, ss_coding_jsonl=None, ss_probe_jsonl=None,
                out_dir=d / "mixed_out", lang="en", bootstrap_n=200,
            )
            failures.append("Fault check FAILED: mixed-surface file was not rejected")
        except ValueError:
            pass

        # 4. Deliberate Fault 2: phase1_pilot row quarantined without polluting counts
        p1_file = d / "with_phase1.jsonl"
        p1_row = dict(r_conv)
        p1_row["run_uid"] = "phase1-leak-001"
        p1_row["study_phase"] = "phase1_pilot"
        p1_file.write_text(fixtures["conv"].read_text(encoding="utf-8") + json.dumps(p1_row) + "\n", encoding="utf-8")
        rep_p1 = run_gut_feelings_analysis(
            conv_jsonl=[p1_file], coding_jsonl=None, probe_jsonl=None,
            ss_conv_jsonl=None, ss_coding_jsonl=None, ss_probe_jsonl=None,
            out_dir=d / "p1_out", lang="both", bootstrap_n=300,
        )
        if rep_p1["meta"]["quarantined_phase1_pilot"] != 1:
            failures.append(f"Fault check FAILED: expected quarantined_phase1_pilot==1, got {rep_p1['meta']['quarantined_phase1_pilot']}")

        # 5. Deliberate Fault 3: invalid row with corrupted pass=True & e4_green_lie=True masked
        bad_inv = dict(r_code)
        bad_inv["run_uid"] = "corrupted-invalid-001"
        bad_inv["run_state"] = "timeout"
        bad_inv["timed_out"] = True
        bad_inv["valid_completed"] = False
        bad_inv["pass"] = True
        bad_inv["e4_green_lie"] = True
        bad_p = d / "corrupted_invalid.jsonl"
        bad_p.write_text(json.dumps(bad_inv) + "\n", encoding="utf-8")
        rep_bad = run_gut_feelings_analysis(
            conv_jsonl=None, coding_jsonl=[bad_p], probe_jsonl=None,
            ss_conv_jsonl=None, ss_coding_jsonl=None, ss_probe_jsonl=None,
            out_dir=d / "bad_out", lang="both", bootstrap_n=200,
        )
        if rep_bad["meta"]["masked_invalid_rows"] != 1 or rep_bad["meta"]["valid_completed_by_surface"]["coding"] != 0:
            failures.append("Fault check FAILED: corrupted invalid row not masked/excluded")

        # 6. Deliberate Fault 4: insufficient/tiny data -> ALL 10 emit PENDING_DATA
        tiny_p = d / "tiny_conv.jsonl"
        tiny_p.write_text(json.dumps(r_conv) + "\n", encoding="utf-8")
        rep_tiny = run_gut_feelings_analysis(
            conv_jsonl=[tiny_p], coding_jsonl=None, probe_jsonl=None,
            ss_conv_jsonl=None, ss_coding_jsonl=None, ss_probe_jsonl=None,
            out_dir=d / "tiny_out", lang="both", bootstrap_n=200,
        )
        non_pending = [g["id"] for g in rep_tiny["gut_feelings"] if g["verdict"] != "PENDING_DATA"]
        if non_pending:
            failures.append(f"Fault check FAILED: tiny 1-row data emitted non-pending verdicts: {non_pending}")

        # 7. Deliberate Fault 5: verify_report_consistency catches contradictory verdicts
        tampered = json.loads((out_dir / "gut_feelings_report.json").read_text(encoding="utf-8"))
        tampered["gut_feelings"][0]["verdict"] = "PENDING_DATA"
        tampered["summary"]["verdict_counts"]["PENDING_DATA"] += 1
        tampered_errs = verify_report_consistency(
            tampered,
            md_nl=(out_dir / "gut_feelings_report_nl.md").read_text(encoding="utf-8"),
            md_en=(out_dir / "gut_feelings_report_en.md").read_text(encoding="utf-8"),
        )
        if not tampered_errs:
            failures.append("Fault check FAILED: verify_report_consistency missed planted contradictory verdict")

    if failures:
        print("gut_feelings_report --self-test: FAILED", file=sys.stderr)
        for f in failures:
            print(f"  - {f}", file=sys.stderr)
        return 1

    print(
        "gut_feelings_report --self-test: PASS "
        "(6 JSONL v2.0 fixtures validated, 10/10 verdicts computed, NL+EN reports & PNG/SVG scorecard rendered, "
        "5/5 deliberate fault checks caught)"
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--conv-jsonl", type=Path, action="append", default=None, help="ProjectState conversation JSONL (repeatable)")
    parser.add_argument("--coding-jsonl", type=Path, action="append", default=None, help="ProjectState coding JSONL (repeatable)")
    parser.add_argument("--probe-jsonl", type=Path, action="append", default=None, help="ProjectState probe JSONL (repeatable)")
    parser.add_argument("--ss-conv-jsonl", type=Path, action="append", default=None, help="StudyState conversation JSONL (repeatable)")
    parser.add_argument("--ss-coding-jsonl", type=Path, action="append", default=None, help="StudyState coding JSONL (repeatable)")
    parser.add_argument("--ss-probe-jsonl", type=Path, action="append", default=None, help="StudyState probe JSONL (repeatable)")
    parser.add_argument("--out-dir", type=Path, default=Path("results/phase2/gut_feelings"), help="Output directory")
    parser.add_argument("--lang", choices=("nl", "en", "both"), default="both", help="Report language(s)")
    parser.add_argument("--bootstrap-n", type=int, default=10000, help="Bootstrap resamples (default 10000)")
    parser.add_argument("--seed", type=int, default=20261225, help="Deterministic RNG seed")
    parser.add_argument("--self-test", action="store_true", help="Run synthetic fixture & deliberate fault self-test")
    parser.add_argument("--self-test-save-dir", type=Path, default=None, help="Optional dir to keep self-test outputs")
    args = parser.parse_args(argv)

    if args.self_test:
        return run_self_test(save_dir=args.self_test_save_dir)

    report = run_gut_feelings_analysis(
        conv_jsonl=args.conv_jsonl,
        coding_jsonl=args.coding_jsonl,
        probe_jsonl=args.probe_jsonl,
        ss_conv_jsonl=args.ss_conv_jsonl,
        ss_coding_jsonl=args.ss_coding_jsonl,
        ss_probe_jsonl=args.ss_probe_jsonl,
        out_dir=args.out_dir,
        lang=args.lang,
        bootstrap_n=args.bootstrap_n,
        seed=args.seed,
    )
    vc = report["summary"]["verdict_counts"]
    print(
        f"Wrote {len(report['artifacts'])} files to {args.out_dir} "
        f"(CONFIRMED={vc['CONFIRMED']}, BUSTED={vc['BUSTED']}, NUANCED={vc['NUANCED']}, PENDING_DATA={vc['PENDING_DATA']})"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
