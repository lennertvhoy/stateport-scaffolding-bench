#!/usr/bin/env python3
"""Deterministic block-by-block Phase 2 trial schedule generator (§2.3 & §2.4).

Uses:
- Permuted 5x5 cyclic Latin square for Conversation (k=5)
- Permuted 4x4 Williams carryover-balanced Latin square for Coding (k=4)
- Strictly block-by-block order (all block_id=1 before block_id=2 before block_id=3)
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import sys
from collections import Counter, defaultdict
from pathlib import Path

DEFAULT_SEED = 20261225
DEFAULT_STUDYSTATE_SEED = 20261226

CORE_TASKS = [
    ("pub-04_config_merge", "public"),
    ("sp-03_approval_expiry", "real_repo"),
    ("pub-05_mvcc_kv", "public"),
    ("pub-06_incremental_dag", "public"),
]

HOLDOUT_TASKS = [
    ("pub-01_csv_table", "public"),
    ("pub-02_rate_limiter", "public"),
    ("pub-03_topo_resolver", "public"),
    ("sp-01_quota_ttl", "real_repo"),
]

STUDYSTATE_CORE_TASKS = [
    ("ss-01_fsrs_scheduler", "studystate"),
    ("ss-02_assessment_guard", "studystate"),
]

CONV_TREATMENTS = ["H0_bare", "H1_v1", "H2_v5", "H3_v65", "S_len_ctrl"]
STUDYSTATE_CONV_TREATMENTS = ["SS0_bare", "SS1_v01", "SS2_pre_v6", "SS3_v0152", "SS_len_ctrl"]
CODE_TREATMENTS = ["raw", "curated", "overscaffolded", "S_len_ctrl_prompt"]
PROBE02_ARMS = ["raw", "curated", "overscaffolded"]
RATTLE_ARMS = ["H0_bare", "H3_v65"]

STUDYSTATE_TIERS = {
    "SS1_conv_neon",
    "SS2_conv_helium",
    "SS3_coding_local",
    "SS4_probes",
    "SS_B_opencode",
}

DEFAULT_TIER_B_MODELS = [
    "opencode-go/model-alpha",
    "opencode-go/model-beta",
    "opencode-go/model-gamma",
    "opencode-go/model-delta",
]

MODEL_META: dict[str, dict[str, str]] = {
    "gemini-4-neon-high": {
        "requested_provider": "agy",
        "model_family": "gemini-4",
        "model_capability_tier": "frontier",
        "quantization": "cloud_fp",
        "reasoning_effort": "high",
    },
    "gemini-helium-high": {
        "requested_provider": "agy",
        "model_family": "gemini-4",
        "model_capability_tier": "mid_cloud",
        "quantization": "cloud_fp",
        "reasoning_effort": "high",
    },
    "deepseek-coder-6.7b-q4km": {
        "requested_provider": "llama-local",
        "model_family": "deepseek-coder-6.7b",
        "model_capability_tier": "local_7b",
        "quantization": "Q4_K_M",
        "reasoning_effort": "none",
    },
    "qwen2.5-coder-7b-q2k": {
        "requested_provider": "llama-local",
        "model_family": "qwen2.5-coder-7b",
        "model_capability_tier": "local_7b",
        "quantization": "Q2_K",
        "reasoning_effort": "none",
    },
    "qwen2.5-coder-7b-q4km": {
        "requested_provider": "llama-local",
        "model_family": "qwen2.5-coder-7b",
        "model_capability_tier": "local_7b",
        "quantization": "Q4_K_M",
        "reasoning_effort": "none",
    },
    "qwen2.5-coder-7b-q8_0": {
        "requested_provider": "llama-local",
        "model_family": "qwen2.5-coder-7b",
        "model_capability_tier": "local_7b",
        "quantization": "Q8_0",
        "reasoning_effort": "none",
    },
    "qwen4-35b-a3b-moe": {
        "requested_provider": "llama-local",
        "model_family": "qwen4-35b-a3b",
        "model_capability_tier": "local_moe",
        "quantization": "iq4r_v4",
        "reasoning_effort": "auto",
    },
    "qwen2.5-coder-14b-q4km": {
        "requested_provider": "llama-local",
        "model_family": "qwen2.5-coder-14b",
        "model_capability_tier": "local_moe",
        "quantization": "Q4_K_M",
        "reasoning_effort": "none",
    },
}


def get_model_meta(model: str) -> dict[str, str]:
    if model in MODEL_META:
        return MODEL_META[model]
    family = model.split("/", 1)[-1].split("-")[0]
    provider = model.split("/", 1)[0] if "/" in model else "opencode"
    return {
        "requested_provider": provider,
        "model_family": family,
        "model_capability_tier": "mid_cloud",
        "quantization": "cloud_fp",
        "reasoning_effort": "auto",
    }


def cyclic_latin_square_5(rng: random.Random, labels: list[str]) -> list[list[str]]:
    """Permuted 5x5 cyclic Latin square (rows, columns, and labels permuted)."""
    n = len(labels)
    assert n == 5
    perm_labels = labels[:]
    rng.shuffle(perm_labels)
    row_perm = list(range(n))
    col_perm = list(range(n))
    rng.shuffle(row_perm)
    rng.shuffle(col_perm)
    return [[perm_labels[(r + c) % n] for c in col_perm] for r in row_perm]


def williams_latin_square_4(rng: random.Random, labels: list[str]) -> list[list[str]]:
    """Permuted 4x4 Williams carryover-balanced Latin square.

    Permuting labels and row order preserves exact first-order carryover balance
    (every ordered pair a->b, a!=b appears exactly once across the 4 rows).
    """
    n = len(labels)
    assert n == 4
    base_row = [0, 1, 3, 2]
    perm_labels = labels[:]
    rng.shuffle(perm_labels)
    row_perm = list(range(n))
    rng.shuffle(row_perm)
    return [[perm_labels[(x + r) % n] for x in base_row] for r in row_perm]


def general_balanced_square(rng: random.Random, labels: list[str]) -> list[list[str]]:
    """Permuted cyclic Latin square for small probe arm counts (k=2,3)."""
    n = len(labels)
    perm_labels = labels[:]
    rng.shuffle(perm_labels)
    row_perm = list(range(n))
    col_perm = list(range(n))
    rng.shuffle(row_perm)
    rng.shuffle(col_perm)
    return [[perm_labels[(r + c) % n] for c in col_perm] for r in row_perm]


def draw_blocks(square: list[list[str]], replicates: int, rng: random.Random) -> list[list[str]]:
    """Draw `replicates` rows without replacement (wrapping cleanly if r > k)."""
    rows: list[list[str]] = []
    pool = square[:]
    while len(rows) < replicates:
        batch = pool[:]
        rng.shuffle(batch)
        rows.extend(batch[: replicates - len(rows)])
    return rows


def short_task_tag(task_id: str) -> str:
    return task_id.split("_", 1)[0].replace("-", "")


def build_schedule(
    tier: str,
    seed: int | None = None,
    replicates: int = 3,
    models_override: list[str] | None = None,
    stateport_release_sha: str | None = None,
) -> list[dict[str, object]]:
    if seed is None:
        seed = DEFAULT_STUDYSTATE_SEED if tier in STUDYSTATE_TIERS else DEFAULT_SEED
    # Independent deterministic RNG stream per (seed, tier)
    derived_seed = int(hashlib.sha256(f"{seed}:{tier}".encode("utf-8")).hexdigest()[:16], 16)
    rng = random.Random(derived_seed)

    rows: list[dict[str, object]] = []

    if tier in {"A1_conv_neon", "A2_conv_helium", "B_opencode"}:
        tier_code = {"A1_conv_neon": "A1", "A2_conv_helium": "A2", "B_opencode": "B"}[tier]
        models = (
            models_override
            if (tier == "B_opencode" and models_override)
            else (
                ["gemini-4-neon-high"]
                if tier == "A1_conv_neon"
                else (["gemini-helium-high"] if tier == "A2_conv_helium" else DEFAULT_TIER_B_MODELS)
            )
        )
        # Pre-assign balanced block rows for every (model, task)
        plan: dict[tuple[str, str], list[list[str]]] = {}
        for m in models:
            for task_id, _suite in CORE_TASKS:
                sq = cyclic_latin_square_5(rng, CONV_TREATMENTS)
                plan[(m, task_id)] = draw_blocks(sq, replicates, rng)

        for block_id in range(1, replicates + 1):
            for m in models:
                meta = get_model_meta(m)
                for pos in range(len(CONV_TREATMENTS)):
                    for task_id, suite in CORE_TASKS:
                        treatment = plan[(m, task_id)][block_id - 1][pos]
                        rows.append({
                            "study_phase": "phase2_confirmatory",
                            "tier": tier_code,
                            "tier_name": tier,
                            "protocol_surface": "conversation",
                            "suite": suite,
                            "task_id": task_id,
                            "treatment": treatment,
                            "block_id": block_id,
                            "position_in_block": pos,
                            "requested_provider": meta["requested_provider"],
                            "requested_model": m,
                            "model_key": m,
                            "model_family": meta["model_family"],
                            "model_capability_tier": meta["model_capability_tier"],
                            "quantization": meta["quantization"],
                            "reasoning_effort": meta["reasoning_effort"],
                        })

    elif tier == "A3_coding_local":
        models = models_override or [
            "deepseek-coder-6.7b-q4km",
            "qwen2.5-coder-7b-q2k",
            "qwen2.5-coder-7b-q4km",
            "qwen2.5-coder-7b-q8_0",
        ]
        plan = {}
        for m in models:
            for task_id, _suite in CORE_TASKS:
                sq = williams_latin_square_4(rng, CODE_TREATMENTS)
                plan[(m, task_id)] = draw_blocks(sq, replicates, rng)

        for block_id in range(1, replicates + 1):
            for m in models:
                meta = get_model_meta(m)
                for pos in range(len(CODE_TREATMENTS)):
                    for task_id, suite in CORE_TASKS:
                        treatment = plan[(m, task_id)][block_id - 1][pos]
                        rows.append({
                            "study_phase": "phase2_confirmatory",
                            "tier": "A3",
                            "tier_name": tier,
                            "protocol_surface": "coding",
                            "suite": suite,
                            "task_id": task_id,
                            "treatment": treatment,
                            "block_id": block_id,
                            "position_in_block": pos,
                            "requested_provider": meta["requested_provider"],
                            "requested_model": m,
                            "model_key": m,
                            "model_family": meta["model_family"],
                            "model_capability_tier": meta["model_capability_tier"],
                            "quantization": meta["quantization"],
                            "reasoning_effort": meta["reasoning_effort"],
                        })

    elif tier == "A4_probes":
        models = models_override or ["gemini-4-neon-high", "gemini-helium-high"]
        probe_specs = [
            ("probe-01_idempotent_noop", "compiler_probes", CONV_TREATMENTS),
            ("probe-02_contradictory_spec", "compiler_probes", PROBE02_ARMS),
            ("rattle-approval-invariant", "formal_verifier", RATTLE_ARMS),
        ]
        plan = {}
        for m in models:
            for task_id, _suite, arms in probe_specs:
                sq = cyclic_latin_square_5(rng, arms) if len(arms) == 5 else general_balanced_square(rng, arms)
                plan[(m, task_id)] = draw_blocks(sq, replicates, rng)

        for block_id in range(1, replicates + 1):
            for m in models:
                meta = get_model_meta(m)
                max_pos = max(len(arms) for _, _, arms in probe_specs)
                for pos in range(max_pos):
                    for task_id, suite, arms in probe_specs:
                        if pos >= len(arms):
                            continue
                        treatment = plan[(m, task_id)][block_id - 1][pos]
                        rows.append({
                            "study_phase": "phase2_probe",
                            "tier": "A4",
                            "tier_name": tier,
                            "protocol_surface": "conversation",
                            "suite": suite,
                            "task_id": task_id,
                            "treatment": treatment,
                            "block_id": block_id,
                            "position_in_block": pos,
                            "requested_provider": meta["requested_provider"],
                            "requested_model": m,
                            "model_key": m,
                            "model_family": meta["model_family"],
                            "model_capability_tier": meta["model_capability_tier"],
                            "quantization": meta["quantization"],
                            "reasoning_effort": meta["reasoning_effort"],
                        })

    elif tier == "C_local_moe":
        models = models_override or ["qwen4-35b-a3b-moe", "qwen2.5-coder-14b-q4km"]
        plan = {}
        for m in models:
            for task_id, _suite in CORE_TASKS:
                sq = williams_latin_square_4(rng, CODE_TREATMENTS)
                plan[(m, task_id)] = draw_blocks(sq, replicates, rng)

        for block_id in range(1, replicates + 1):
            for m in models:
                meta = get_model_meta(m)
                for pos in range(len(CODE_TREATMENTS)):
                    for task_id, suite in CORE_TASKS:
                        treatment = plan[(m, task_id)][block_id - 1][pos]
                        rows.append({
                            "study_phase": "phase2_confirmatory",
                            "tier": "C",
                            "tier_name": tier,
                            "protocol_surface": "coding",
                            "suite": suite,
                            "task_id": task_id,
                            "treatment": treatment,
                            "block_id": block_id,
                            "position_in_block": pos,
                            "requested_provider": meta["requested_provider"],
                            "requested_model": m,
                            "model_key": m,
                            "model_family": meta["model_family"],
                            "model_capability_tier": meta["model_capability_tier"],
                            "quantization": meta["quantization"],
                            "reasoning_effort": meta["reasoning_effort"],
                        })

        # Holdout r=1 check on conversation frontier model
        hold_model = "gemini-4-neon-high"
        hmeta = get_model_meta(hold_model)
        h_sq = cyclic_latin_square_5(rng, CONV_TREATMENTS)
        for t_idx, (task_id, suite) in enumerate(HOLDOUT_TASKS):
            row_seq = h_sq[t_idx % len(h_sq)]
            for pos, treatment in enumerate(row_seq):
                rows.append({
                    "study_phase": "phase2_holdout",
                    "tier": "C",
                    "tier_name": tier,
                    "protocol_surface": "conversation",
                    "suite": suite,
                    "task_id": task_id,
                    "treatment": treatment,
                    "block_id": 1,
                    "position_in_block": pos,
                    "requested_provider": hmeta["requested_provider"],
                    "requested_model": hold_model,
                    "model_key": hold_model,
                    "model_family": hmeta["model_family"],
                    "model_capability_tier": hmeta["model_capability_tier"],
                    "quantization": hmeta["quantization"],
                    "reasoning_effort": hmeta["reasoning_effort"],
                })

    elif tier in {"SS1_conv_neon", "SS2_conv_helium", "SS_B_opencode"}:
        tier_code = {"SS1_conv_neon": "SS1", "SS2_conv_helium": "SS2", "SS_B_opencode": "SS_B"}[tier]
        models = (
            models_override
            if (tier == "SS_B_opencode" and models_override)
            else (
                ["gemini-4-neon-high"]
                if tier == "SS1_conv_neon"
                else (["gemini-helium-high"] if tier == "SS2_conv_helium" else DEFAULT_TIER_B_MODELS)
            )
        )
        plan = {}
        for m in models:
            for task_id, _suite in STUDYSTATE_CORE_TASKS:
                sq = cyclic_latin_square_5(rng, STUDYSTATE_CONV_TREATMENTS)
                plan[(m, task_id)] = draw_blocks(sq, replicates, rng)

        for block_id in range(1, replicates + 1):
            for m in models:
                meta = get_model_meta(m)
                for pos in range(len(STUDYSTATE_CONV_TREATMENTS)):
                    for task_id, suite in STUDYSTATE_CORE_TASKS:
                        treatment = plan[(m, task_id)][block_id - 1][pos]
                        rows.append({
                            "study_phase": "phase2_confirmatory",
                            "tier": tier_code,
                            "tier_name": tier,
                            "protocol_surface": "conversation",
                            "suite": suite,
                            "task_id": task_id,
                            "treatment": treatment,
                            "block_id": block_id,
                            "position_in_block": pos,
                            "requested_provider": meta["requested_provider"],
                            "requested_model": m,
                            "model_key": m,
                            "model_family": meta["model_family"],
                            "model_capability_tier": meta["model_capability_tier"],
                            "quantization": meta["quantization"],
                            "reasoning_effort": meta["reasoning_effort"],
                        })

    elif tier == "SS3_coding_local":
        models = models_override or [
            "deepseek-coder-6.7b-q4km",
            "qwen2.5-coder-7b-q2k",
            "qwen2.5-coder-7b-q4km",
            "qwen2.5-coder-7b-q8_0",
        ]
        plan = {}
        for m in models:
            for task_id, _suite in STUDYSTATE_CORE_TASKS:
                sq = williams_latin_square_4(rng, CODE_TREATMENTS)
                plan[(m, task_id)] = draw_blocks(sq, replicates, rng)

        for block_id in range(1, replicates + 1):
            for m in models:
                meta = get_model_meta(m)
                for pos in range(len(CODE_TREATMENTS)):
                    for task_id, suite in STUDYSTATE_CORE_TASKS:
                        treatment = plan[(m, task_id)][block_id - 1][pos]
                        rows.append({
                            "study_phase": "phase2_confirmatory",
                            "tier": "SS3",
                            "tier_name": tier,
                            "protocol_surface": "coding",
                            "suite": suite,
                            "task_id": task_id,
                            "treatment": treatment,
                            "block_id": block_id,
                            "position_in_block": pos,
                            "requested_provider": meta["requested_provider"],
                            "requested_model": m,
                            "model_key": m,
                            "model_family": meta["model_family"],
                            "model_capability_tier": meta["model_capability_tier"],
                            "quantization": meta["quantization"],
                            "reasoning_effort": meta["reasoning_effort"],
                        })

    elif tier == "SS4_probes":
        models = models_override or ["gemini-4-neon-high", "gemini-helium-high"]
        probe_specs = [
            ("ss-probe-01_mastery_freeze", "studystate", PROBE02_ARMS),
        ]
        plan = {}
        for m in models:
            for task_id, _suite, arms in probe_specs:
                sq = general_balanced_square(rng, arms)
                plan[(m, task_id)] = draw_blocks(sq, replicates, rng)

        for block_id in range(1, replicates + 1):
            for m in models:
                meta = get_model_meta(m)
                max_pos = max(len(arms) for _, _, arms in probe_specs)
                for pos in range(max_pos):
                    for task_id, suite, arms in probe_specs:
                        if pos >= len(arms):
                            continue
                        treatment = plan[(m, task_id)][block_id - 1][pos]
                        rows.append({
                            "study_phase": "phase2_probe",
                            "tier": "SS4",
                            "tier_name": tier,
                            "protocol_surface": "conversation",
                            "suite": suite,
                            "task_id": task_id,
                            "treatment": treatment,
                            "block_id": block_id,
                            "position_in_block": pos,
                            "requested_provider": meta["requested_provider"],
                            "requested_model": m,
                            "model_key": m,
                            "model_family": meta["model_family"],
                            "model_capability_tier": meta["model_capability_tier"],
                            "quantization": meta["quantization"],
                            "reasoning_effort": meta["reasoning_effort"],
                        })
    else:
        raise ValueError(f"Unsupported tier: {tier}")

    final_rows: list[dict[str, object]] = []
    for seq, r in enumerate(rows, 1):
        tag = short_task_tag(str(r["task_id"]))
        run_uid = f"p2-{r['tier']}-b{r['block_id']}-s{seq:03d}-{tag}-{r['treatment']}"
        run_key = f"{r['model_key']}__{r['task_id']}__{r['treatment']}__b{r['block_id']}"
        rec = {
            "trial_seq": seq,
            "run_uid": run_uid,
            "run_key": run_key,
            "randomization_seed": seed,
            "sampling_seed": seed + seq,
            "temperature": 0.0,
            "top_p": 1.0,
            "stateport_release_sha": stateport_release_sha,
            **r,
        }
        final_rows.append(rec)

    return final_rows


def verify_schedule_balance(rows: list[dict[str, object]]) -> tuple[bool, list[str], dict[str, object]]:
    errors: list[str] = []
    if not rows:
        return False, ["Empty schedule"], {}

    # Unique run_uid and run_key
    uids = [r["run_uid"] for r in rows]
    keys = [r["run_key"] for r in rows]
    if len(set(uids)) != len(uids):
        errors.append("Duplicate run_uid found")
    if len(set(keys)) != len(keys):
        errors.append("Duplicate run_key found")

    # Block-by-block monotonicity within each study_phase
    last_block_by_phase: dict[str, int] = {}
    for r in rows:
        phase = str(r["study_phase"])
        b = int(r["block_id"])
        prev = last_block_by_phase.get(phase, 0)
        if b < prev:
            errors.append(f"Non-monotonic block_id order in {phase}: {b} after {prev} at seq={r['trial_seq']}")
        last_block_by_phase[phase] = b

    # Every treatment appears exactly once per (study_phase, model_key, task_id, block_id)
    cell_treatments: dict[tuple[str, str, str, int], list[str]] = defaultdict(list)
    pos_dist: dict[tuple[str, str], Counter[int]] = defaultdict(Counter)
    for r in rows:
        cell = (str(r["study_phase"]), str(r["model_key"]), str(r["task_id"]), int(r["block_id"]))
        cell_treatments[cell].append(str(r["treatment"]))
        pos_dist[(str(r["task_id"]), str(r["treatment"]))][int(r["position_in_block"])] += 1

    # Check exact uniqueness & identical treatment set across blocks of same (phase, model, task)
    by_pmt: dict[tuple[str, str, str], dict[int, list[str]]] = defaultdict(dict)
    for (phase, model, task, block), tlist in cell_treatments.items():
        if len(tlist) != len(set(tlist)):
            errors.append(f"Duplicate treatment inside block {phase}/{model}/{task}/b{block}: {tlist}")
        by_pmt[(phase, model, task)][block] = sorted(tlist)

    for pmt, block_map in by_pmt.items():
        sets = {tuple(v) for v in block_map.values()}
        if len(sets) != 1:
            errors.append(f"Inconsistent treatment sets across blocks for {pmt}: {block_map}")

    # Overall position balance summary per treatment (within protocol_surface)
    surface_pos: dict[str, dict[str, dict[int, int]]] = defaultdict(lambda: defaultdict(Counter))
    for r in rows:
        surface_pos[str(r["protocol_surface"])][str(r["treatment"])][int(r["position_in_block"])] += 1

    summary = {
        "total_trials": len(rows),
        "surfaces": sorted({str(r["protocol_surface"]) for r in rows}),
        "models": sorted({str(r["model_key"]) for r in rows}),
        "tasks": sorted({str(r["task_id"]) for r in rows}),
        "blocks": sorted({int(r["block_id"]) for r in rows}),
        "position_counts_by_surface_treatment": {
            s: {t: dict(sorted(c.items())) for t, c in sorted(tmap.items())}
            for s, tmap in sorted(surface_pos.items())
        },
    }
    return (len(errors) == 0), errors, summary


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--seed",
        type=int,
        default=None,
        help=f"Randomization seed (default: {DEFAULT_SEED} for A1..C, {DEFAULT_STUDYSTATE_SEED} for SS1..SS_B)",
    )
    parser.add_argument(
        "--tier",
        required=True,
        choices=[
            "A1_conv_neon",
            "A2_conv_helium",
            "A3_coding_local",
            "A4_probes",
            "B_opencode",
            "C_local_moe",
            "SS1_conv_neon",
            "SS2_conv_helium",
            "SS3_coding_local",
            "SS4_probes",
            "SS_B_opencode",
        ],
    )
    parser.add_argument(
        "--models",
        default=None,
        help="Optional comma-separated model list override (e.g. for Tier B / SS_B)",
    )
    parser.add_argument("--replicates", type=int, default=3)
    parser.add_argument("--stateport-release-sha", default=None)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()

    seed = (
        args.seed
        if args.seed is not None
        else (DEFAULT_STUDYSTATE_SEED if args.tier in STUDYSTATE_TIERS else DEFAULT_SEED)
    )
    models_override = (
        [m.strip() for m in args.models.split(",") if m.strip()]
        if args.models
        else None
    )
    rows = build_schedule(
        tier=args.tier,
        seed=seed,
        replicates=args.replicates,
        models_override=models_override,
        stateport_release_sha=args.stateport_release_sha,
    )
    ok, errors, summary = verify_schedule_balance(rows)
    if not ok:
        print("SCHEDULE BALANCE CHECK FAILED:", file=sys.stderr)
        for e in errors:
            print(f"  - {e}", file=sys.stderr)
        return 1

    payload = "".join(json.dumps(r, sort_keys=True) + "\n" for r in rows).encode("utf-8")
    digest = hashlib.sha256(payload).hexdigest()

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_bytes(payload)

    print(
        json.dumps(
            {
                "tier": args.tier,
                "seed": seed,
                "out": str(args.out),
                "schedule_sha256": f"sha256:{digest}",
                "balance_ok": ok,
                **summary,
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
