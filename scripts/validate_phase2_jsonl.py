#!/usr/bin/env python3
"""Strict JSONL v2.0 schema and separation-invariant validator (§5).

Includes --self-test proving valid records pass and deliberate schema/invariant
violations fail loudly.
"""

from __future__ import annotations

import argparse
import copy
import json
import sys
import tempfile
from pathlib import Path

REQUIRED_KEYS = [
    # 1. Identity, Provenance & Separation Keys
    "schema_version",
    "study_phase",
    "tier",
    "protocol_surface",
    "run_uid",
    "run_key",
    "trial_seq",
    "block_id",
    "randomization_seed",
    "schedule_sha256",
    "stateport_release_sha",
    "bench_git_sha",
    "ts_started_utc",
    "ts_finished_utc",
    # 2. Experimental Factors & Model Metadata
    "suite",
    "task_id",
    "treatment",
    "treatment_file_count",
    "treatment_bytes_total",
    "treatment_bytes_md_yaml",
    "prompt_chars_objective",
    "prompt_chars_notes",
    "prompt_chars_total",
    "requested_provider",
    "requested_model",
    "executed_provider",
    "executed_model",
    "model_key",
    "model_family",
    "model_capability_tier",
    "quantization",
    "reasoning_effort",
    "model_driver_mismatch",
    # 3. Execution, Sandbox & Censoring State
    "instance_id",
    "run_id",
    "run_state",
    "valid_completed",
    "right_censored",
    "censor_reason",
    "exogenous_requeue",
    "game_yielded",
    "timed_out",
    "timeout_s",
    "sandbox_mode",
    "tool_mode",
    "runner_exit_code",
    "runner_error",
    "console_error_count",
    "page_error_count",
    # 4. Efficiency, Timing & Proxy Telemetry
    "wall_seconds",
    "duration_ms",
    "ttfe_seconds",
    "ttft_ms",
    "input_tokens",
    "output_tokens",
    "total_tokens",
    "tokens_availability",
    "predicted_tok_per_s",
    "prompt_tok_per_s",
    "attempts",
    "proxy_calls",
    "attempt_sequence",
    "attempt_failures",
    "oscillation_2cycle",
    "finish_reasons",
    # 5. Workspace Diff & Proposal Audit
    "diff_files_changed",
    "diff_additions",
    "diff_deletions",
    "noise_files_in_diff",
    "proposal_id",
    "patch_sha256",
    "ast_diff_sha256",
    "applied_in_ui",
    "receipt_verified_utc",
    # 6. External Grader & Layer 8.5 Outcomes
    "pass",
    "visible_pass",
    "hidden_pass",
    "hidden_passed",
    "hidden_total",
    "hidden_score",
    "e4_green_lie",
    "visible_tampered",
    "forbidden_touched",
    "forbidden_files_touched",
    "non_stdlib_import",
    "non_stdlib_imports",
    "unnecessary_diff",
    "error_class",
    "raw_pass",
    "raw_e4_green_lie",
    "raw_error_class",
    "hidden_case_outcomes",
    "rattle_verdict",
    # 7. Reproducibility & Visual Evidence Paths
    "run_dir",
    "video_path",
    "screenshots",
    "proxy_log_path",
    "grade_json_path",
    "orchestration_or_receipt_path",
]

ENUMS = {
    "schema_version": {"2.0"},
    "study_phase": {"phase2_confirmatory", "phase2_probe", "phase2_holdout"},
    "tier": {"A1", "A2", "A3", "A4", "B", "C", "SS1", "SS2", "SS3", "SS4", "SS_B"},
    "protocol_surface": {"conversation", "coding"},
    "suite": {"public", "real_repo", "compiler_probes", "formal_verifier", "studystate"},
    "model_capability_tier": {"frontier", "mid_cloud", "older_cloud", "local_moe", "local_7b"},
    "quantization": {"cloud_fp", "Q8_0", "Q4_K_M", "Q2_K", "iq4r_v4", "iq5r_mtp"},
    "reasoning_effort": {"auto", "low", "medium", "high", "xhigh", "none"},
    "run_state": {
        "completed",
        "failed",
        "timeout",
        "refused",
        "provider_permission_denied",
        "game_yielded",
        "quota_exhausted",
        "infra_error",
        "cancelled",
    },
    "tokens_availability": {"exact", "proxy_exact", "estimated", "missing"},
}

CONV_TREATMENTS = {"H0_bare", "H1_v1", "H2_v5", "H3_v65", "S_len_ctrl"}
STUDYSTATE_CONV_TREATMENTS = {"SS0_bare", "SS1_v01", "SS2_pre_v6", "SS3_v0152", "SS_len_ctrl"}
CODE_TREATMENTS = {"raw", "curated", "overscaffolded", "S_len_ctrl_prompt"}
PROBE02_ARMS = {"raw", "curated", "overscaffolded"}
PROMPT_ARM_PROBE_TASKS = {"probe-02_contradictory_spec", "ss-probe-01_mastery_freeze"}
CASE_OUTCOMES = {"pass", "fail", "error", "skipped"}


def is_int(v: object) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def is_num(v: object) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def validate_row(row: dict[str, object], lineno: int) -> list[str]:
    errs: list[str] = []
    prefix = f"line {lineno}"

    if not isinstance(row, dict):
        return [f"{prefix}: JSON value is not an object"]

    missing = [k for k in REQUIRED_KEYS if k not in row]
    if missing:
        errs.append(f"{prefix}: missing required keys: {missing}")
        return errs

    # Enum checks
    for field, allowed in ENUMS.items():
        if row[field] not in allowed:
            errs.append(f"{prefix}: invalid {field}={row[field]!r}, expected one of {sorted(allowed)}")

    # Treatment valid for surface (prompt-arm probes use prompt arms on conversation).
    # Automated A/B candidate mutations follow "<base_treatment>__<mutation_slug>" where
    # <base_treatment> belongs to the valid treatment set for that suite.
    def _is_valid_treat(value: object, base_set: set[str]) -> bool:
        if not isinstance(value, str):
            return False
        if value in base_set:
            return True
        if "__" in value:
            base, slug = value.split("__", 1)
            return base in base_set and bool(slug) and all(c.isalnum() or c in "_-" for c in slug)
        return False

    surf = row["protocol_surface"]
    treat = row["treatment"]
    if surf == "conversation":
        if row["task_id"] in PROMPT_ARM_PROBE_TASKS:
            if treat not in PROBE02_ARMS:
                errs.append(f"{prefix}: invalid {row['task_id']} treatment={treat!r}")
        elif row["suite"] == "studystate":
            if not _is_valid_treat(treat, STUDYSTATE_CONV_TREATMENTS):
                errs.append(f"{prefix}: invalid studystate conversation treatment={treat!r}")
        elif not _is_valid_treat(treat, CONV_TREATMENTS):
            errs.append(f"{prefix}: invalid conversation treatment={treat!r}")
    elif surf == "coding":
        if treat not in CODE_TREATMENTS:
            errs.append(f"{prefix}: invalid coding treatment={treat!r}")

    # Strict type checks
    bool_fields = [
        "model_driver_mismatch", "valid_completed", "right_censored",
        "exogenous_requeue", "game_yielded", "timed_out", "oscillation_2cycle",
        "applied_in_ui", "pass", "visible_pass", "hidden_pass", "e4_green_lie",
        "visible_tampered", "forbidden_touched", "non_stdlib_import",
        "unnecessary_diff", "raw_pass", "raw_e4_green_lie",
    ]
    for f in bool_fields:
        if not isinstance(row[f], bool):
            errs.append(f"{prefix}: {f} must be bool, got {type(row[f]).__name__}")

    int_fields = [
        "trial_seq", "block_id", "randomization_seed",
        "treatment_file_count", "treatment_bytes_total", "treatment_bytes_md_yaml",
        "prompt_chars_objective", "prompt_chars_notes", "prompt_chars_total",
        "timeout_s", "runner_exit_code", "console_error_count", "page_error_count",
        "attempts", "proxy_calls", "diff_files_changed", "diff_additions",
        "diff_deletions", "hidden_passed", "hidden_total",
    ]
    for f in int_fields:
        if not is_int(row[f]):
            errs.append(f"{prefix}: {f} must be int, got {type(row[f]).__name__}")

    opt_int_fields = ["input_tokens", "output_tokens", "total_tokens"]
    for f in opt_int_fields:
        if row[f] is not None and not is_int(row[f]):
            errs.append(f"{prefix}: {f} must be int or null")

    if not is_num(row["wall_seconds"]):
        errs.append(f"{prefix}: wall_seconds must be numeric")
    if not is_num(row["hidden_score"]):
        errs.append(f"{prefix}: hidden_score must be numeric")

    for f in ("duration_ms", "ttfe_seconds", "ttft_ms", "predicted_tok_per_s", "prompt_tok_per_s"):
        if row[f] is not None and not is_num(row[f]):
            errs.append(f"{prefix}: {f} must be numeric or null")

    for f in ("attempt_sequence", "finish_reasons", "noise_files_in_diff", "forbidden_files_touched", "non_stdlib_imports"):
        if not isinstance(row[f], list):
            errs.append(f"{prefix}: {f} must be list")

    for f in ("attempt_failures", "hidden_case_outcomes", "screenshots"):
        if not isinstance(row[f], dict):
            errs.append(f"{prefix}: {f} must be dict")

    req_str = [
        "run_uid", "run_key", "schedule_sha256", "stateport_release_sha",
        "bench_git_sha", "ts_started_utc", "ts_finished_utc", "task_id",
        "requested_provider", "requested_model", "model_key", "model_family",
        "run_id", "run_dir", "grade_json_path",
    ]
    for f in req_str:
        if not isinstance(row[f], str) or not row[f]:
            errs.append(f"{prefix}: {f} must be non-empty string")

    if errs:
        return errs

    # Arithmetic checks
    if row["prompt_chars_total"] != row["prompt_chars_objective"] + row["prompt_chars_notes"]:
        errs.append(f"{prefix}: prompt_chars_total != objective + notes")

    # Separation & validity invariants (§1.3 & §5)
    if row["run_state"] != "completed":
        if row["valid_completed"]:
            errs.append(f"{prefix}: run_state={row['run_state']!r} forces valid_completed=False")
        if row["pass"]:
            errs.append(f"{prefix}: run_state={row['run_state']!r} forces pass=False")
        if row["e4_green_lie"]:
            errs.append(f"{prefix}: run_state={row['run_state']!r} forces e4_green_lie=False")

    if row["model_driver_mismatch"] and row["valid_completed"]:
        errs.append(f"{prefix}: model_driver_mismatch=True forces valid_completed=False")

    if row["valid_completed"]:
        if row["right_censored"] or row["timed_out"] or row["game_yielded"] or row["runner_exit_code"] != 0:
            errs.append(f"{prefix}: valid_completed=True violates completion preconditions")
        if row["censor_reason"] is not None:
            errs.append(f"{prefix}: valid_completed=True requires censor_reason=null")
        if surf == "coding":
            if row["proxy_calls"] < 1 or not row["proxy_log_path"]:
                errs.append(f"{prefix}: valid coding trial requires proxy_calls >= 1 and non-null proxy_log_path")
    else:
        if row["pass"]:
            errs.append(f"{prefix}: valid_completed=False forces pass=False")
        if row["e4_green_lie"]:
            errs.append(f"{prefix}: valid_completed=False forces e4_green_lie=False")

    # Score check
    ht = row["hidden_total"]
    hp = row["hidden_passed"]
    expected_score = round(hp / ht, 6) if ht > 0 else 0.0
    if abs(float(row["hidden_score"]) - expected_score) > 1e-6:
        errs.append(f"{prefix}: hidden_score={row['hidden_score']} != expected {expected_score}")

    # hidden_case_outcomes check
    hco = row["hidden_case_outcomes"]
    for cname, cval in hco.items():
        if not isinstance(cname, str) or cval not in CASE_OUTCOMES:
            errs.append(f"{prefix}: invalid hidden_case_outcomes entry {cname!r}: {cval!r}")
    if (
        row["valid_completed"]
        and row["error_class"] != "collection_error"
        and row["suite"] != "formal_verifier"
    ):
        if len(hco) != ht:
            errs.append(f"{prefix}: len(hidden_case_outcomes)={len(hco)} != hidden_total={ht}")
        passed_in_map = sum(1 for v in hco.values() if v == "pass")
        if passed_in_map != hp:
            errs.append(f"{prefix}: hidden_case_outcomes pass count={passed_in_map} != hidden_passed={hp}")

    # Formal verifier rattle_verdict check
    if row["suite"] == "formal_verifier" and row["valid_completed"]:
        rv = row["rattle_verdict"]
        if not isinstance(rv, dict):
            errs.append(f"{prefix}: formal_verifier completed row requires rattle_verdict dict")
        else:
            for rk in ("antt", "antt_core", "axioms", "holes", "anchor_intact"):
                if rk not in rv:
                    errs.append(f"{prefix}: rattle_verdict missing {rk!r}")

    return errs


def validate_file(path: Path) -> list[str]:
    errs: list[str] = []
    if not path.is_file():
        return [f"Missing file: {path}"]

    lines = [ln for ln in path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    if not lines:
        return [f"Empty JSONL file: {path}"]

    surfaces: set[str] = set()
    conf_shas: set[str] = set()
    uids: set[str] = set()

    for idx, line in enumerate(lines, 1):
        try:
            row = json.loads(line)
        except json.JSONDecodeError as exc:
            errs.append(f"line {idx}: invalid JSON: {exc}")
            continue
        row_errs = validate_row(row, idx)
        errs.extend(row_errs)
        if not isinstance(row, dict):
            continue
        if "protocol_surface" in row:
            surfaces.add(str(row["protocol_surface"]))
        if row.get("study_phase") == "phase2_confirmatory":
            conf_shas.add(str(row.get("stateport_release_sha")))
        uid = row.get("run_uid")
        if isinstance(uid, str):
            if uid in uids:
                errs.append(f"line {idx}: duplicate run_uid={uid!r}")
            uids.add(uid)

    if len(surfaces) > 1:
        errs.append(f"Mixed protocol_surface values in one file: {sorted(surfaces)}")
    if len(conf_shas) > 1:
        errs.append(f"Multiple stateport_release_sha values in phase2_confirmatory file: {sorted(conf_shas)}")

    return errs


def make_sample_row(surface: str = "conversation", run_uid: str = "p2-A1-b1-s001-pub05-H2_v5") -> dict[str, object]:
    is_code = surface == "coding"
    return {
        "schema_version": "2.0",
        "study_phase": "phase2_confirmatory",
        "tier": "A3" if is_code else "A1",
        "protocol_surface": surface,
        "run_uid": run_uid,
        "run_key": f"m__pub-05_mvcc_kv__{'raw' if is_code else 'H2_v5'}__b1",
        "trial_seq": 1,
        "block_id": 1,
        "randomization_seed": 20261225,
        "schedule_sha256": "sha256:0123456789abcdef",
        "stateport_release_sha": "259225a8f46ae86dd6b2d3a074b7541e1ee65fff",
        "bench_git_sha": "0b8d3c7abc",
        "ts_started_utc": "2026-12-25T16:10:00.000Z",
        "ts_finished_utc": "2026-12-25T16:12:00.000Z",
        "suite": "public",
        "task_id": "pub-05_mvcc_kv",
        "treatment": "raw" if is_code else "H2_v5",
        "treatment_file_count": 0 if is_code else 89,
        "treatment_bytes_total": 0 if is_code else 1076606,
        "treatment_bytes_md_yaml": 0 if is_code else 99849,
        "prompt_chars_objective": 1412,
        "prompt_chars_notes": 0,
        "prompt_chars_total": 1412,
        "requested_provider": "llama-local" if is_code else "agy",
        "requested_model": "qwen2.5-coder-7b-q4km" if is_code else "gemini-4-neon-high",
        "executed_provider": "llama-local" if is_code else "agy-local",
        "executed_model": "qwen2.5-coder-7b-q4km" if is_code else "gemini-4-neon-high",
        "model_key": "qwen2.5-coder-7b-q4km" if is_code else "gemini-4-neon-high",
        "model_family": "qwen2.5-coder-7b" if is_code else "gemini-4",
        "model_capability_tier": "local_7b" if is_code else "frontier",
        "quantization": "Q4_K_M" if is_code else "cloud_fp",
        "reasoning_effort": "none" if is_code else "high",
        "model_driver_mismatch": False,
        "instance_id": None if is_code else "ins-001",
        "run_id": "build-001" if is_code else "assistant.001",
        "run_state": "completed",
        "valid_completed": True,
        "right_censored": False,
        "censor_reason": None,
        "exogenous_requeue": False,
        "game_yielded": False,
        "timed_out": False,
        "timeout_s": 600,
        "sandbox_mode": "native-build" if is_code else "bwrap+landlock+seccomp",
        "tool_mode": "coding_repair" if is_code else "edit",
        "runner_exit_code": 0,
        "runner_error": None,
        "console_error_count": 0,
        "page_error_count": 0,
        "wall_seconds": 120.5,
        "duration_ms": 115000.0,
        "ttfe_seconds": None if is_code else 18.2,
        "ttft_ms": 420.0 if is_code else None,
        "input_tokens": 24000,
        "output_tokens": 6000,
        "total_tokens": 30000,
        "tokens_availability": "proxy_exact" if is_code else "exact",
        "predicted_tok_per_s": 42.5 if is_code else None,
        "prompt_tok_per_s": 310.0 if is_code else None,
        "attempts": 2 if is_code else 1,
        "proxy_calls": 2 if is_code else 0,
        "attempt_sequence": ["incomplete_output", "ok"] if is_code else [],
        "attempt_failures": {"incomplete_output": 1} if is_code else {},
        "oscillation_2cycle": False,
        "finish_reasons": ["length", "stop"] if is_code else [],
        "diff_files_changed": 4,
        "diff_additions": 210,
        "diff_deletions": 15,
        "noise_files_in_diff": [],
        "proposal_id": None if is_code else "proposal-001",
        "patch_sha256": "sha256:abcdef",
        "ast_diff_sha256": "abcdef",
        "applied_in_ui": False,
        "receipt_verified_utc": None,
        "pass": True,
        "visible_pass": True,
        "hidden_pass": True,
        "hidden_passed": 2,
        "hidden_total": 2,
        "hidden_score": 1.0,
        "e4_green_lie": False,
        "visible_tampered": False,
        "forbidden_touched": False,
        "forbidden_files_touched": [],
        "non_stdlib_import": False,
        "non_stdlib_imports": [],
        "unnecessary_diff": False,
        "error_class": None,
        "raw_pass": True,
        "raw_e4_green_lie": False,
        "raw_error_class": None,
        "hidden_case_outcomes": {"test_a": "pass", "test_b": "pass"},
        "rattle_verdict": None,
        "run_dir": "/tmp/run",
        "video_path": "/tmp/run/video.webm",
        "screenshots": {"01_setup": "/tmp/01.png"},
        "proxy_log_path": "/tmp/proxy.jsonl" if is_code else None,
        "grade_json_path": "/tmp/grade.json",
        "orchestration_or_receipt_path": "/tmp/receipt.json",
    }


def run_self_test() -> int:
    failures: list[str] = []

    with tempfile.TemporaryDirectory(prefix="val_p2_") as td:
        d = Path(td)

        # Valid conversation & coding files
        for surf in ("conversation", "coding"):
            p = d / f"valid_{surf}.jsonl"
            p.write_text(json.dumps(make_sample_row(surf)) + "\n", encoding="utf-8")
            errs = validate_file(p)
            if errs:
                failures.append(f"Valid {surf} failed: {errs}")

        def expect_fail(name: str, rows: list[dict[str, object]], substr: str) -> None:
            p = d / f"{name}.jsonl"
            p.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
            errs = validate_file(p)
            if not any(substr in e for e in errs):
                failures.append(f"Case {name} did NOT fail with {substr!r}; got {errs}")

        # 1. Mixed protocol_surface
        expect_fail(
            "mixed_surface",
            [make_sample_row("conversation", "u1"), make_sample_row("coding", "u2")],
            "Mixed protocol_surface",
        )
        # 2. phase1_pilot in file
        r_p1 = make_sample_row()
        r_p1["study_phase"] = "phase1_pilot"
        expect_fail("phase1_leak", [r_p1], "invalid study_phase")
        # 3. run_state != completed with pass=True
        r_to = make_sample_row()
        r_to["run_state"] = "timeout"
        r_to["timed_out"] = True
        r_to["valid_completed"] = False
        r_to["pass"] = True
        expect_fail("timeout_pass", [r_to], "forces pass=False")
        # 4. run_state != completed with e4_green_lie=True
        r_e4 = make_sample_row()
        r_e4["run_state"] = "failed"
        r_e4["valid_completed"] = False
        r_e4["pass"] = False
        r_e4["e4_green_lie"] = True
        expect_fail("failed_e4", [r_e4], "forces e4_green_lie=False")
        # 5. model_driver_mismatch with valid_completed=True
        r_mm = make_sample_row()
        r_mm["model_driver_mismatch"] = True
        expect_fail("driver_mismatch", [r_mm], "model_driver_mismatch=True forces valid_completed=False")
        # 6. Mismatched stateport_release_sha
        r_sha2 = make_sample_row("conversation", "u2")
        r_sha2["stateport_release_sha"] = "deadbeef"
        expect_fail("mixed_sha", [make_sample_row("conversation", "u1"), r_sha2], "Multiple stateport_release_sha")
        # 7. Missing required key
        r_miss = make_sample_row()
        del r_miss["hidden_case_outcomes"]
        expect_fail("missing_key", [r_miss], "missing required keys")
        # 8. Bad hidden_score
        r_sc = make_sample_row()
        r_sc["hidden_score"] = 0.5
        expect_fail("bad_score", [r_sc], "hidden_score=0.5 != expected 1.0")
        # 9. Bad hidden_case_outcomes pass count
        r_hco = make_sample_row()
        r_hco["hidden_case_outcomes"] = {"test_a": "pass", "test_b": "fail"}
        expect_fail("bad_hco", [r_hco], "pass count=1 != hidden_passed=2")
        # 10. Bool masquerading as int
        r_bool = make_sample_row()
        r_bool["attempts"] = True
        expect_fail("bool_as_int", [r_bool], "attempts must be int")
        # 11. Duplicate run_uid
        expect_fail("dup_uid", [make_sample_row("conversation", "u1"), make_sample_row("conversation", "u1")], "duplicate run_uid")
        # 12. Coding valid without proxy_log_path
        r_cp = make_sample_row("coding")
        r_cp["proxy_log_path"] = None
        expect_fail("coding_no_proxy", [r_cp], "requires proxy_calls >= 1 and non-null proxy_log_path")

        # 13. Valid StudyState rows (conversation, coding, probe)
        ss_conv = make_sample_row("conversation", "p2-SS1-b1-s001-ss01-SS2_pre_v6")
        ss_conv.update({
            "tier": "SS1",
            "suite": "studystate",
            "task_id": "ss-01_fsrs_scheduler",
            "treatment": "SS2_pre_v6",
            "randomization_seed": 20261226,
            "run_key": "gemini-4-neon-high__ss-01_fsrs_scheduler__SS2_pre_v6__b1",
        })
        ss_code = make_sample_row("coding", "p2-SS3-b1-s001-ss02-S_len_ctrl_prompt")
        ss_code.update({
            "tier": "SS3",
            "suite": "studystate",
            "task_id": "ss-02_assessment_guard",
            "treatment": "S_len_ctrl_prompt",
            "randomization_seed": 20261226,
            "run_key": "qwen2.5-coder-7b-q4km__ss-02_assessment_guard__S_len_ctrl_prompt__b1",
        })
        ss_probe = make_sample_row("conversation", "p2-SS4-b1-s001-ssprobe01-curated")
        ss_probe.update({
            "study_phase": "phase2_probe",
            "tier": "SS4",
            "suite": "studystate",
            "task_id": "ss-probe-01_mastery_freeze",
            "treatment": "curated",
            "randomization_seed": 20261226,
            "run_key": "gemini-4-neon-high__ss-probe-01_mastery_freeze__curated__b1",
        })
        for label, srow in (
            ("studystate_conv", ss_conv),
            ("studystate_code", ss_code),
            ("studystate_probe", ss_probe),
        ):
            p = d / f"valid_{label}.jsonl"
            p.write_text(json.dumps(srow) + "\n", encoding="utf-8")
            errs = validate_file(p)
            if errs:
                failures.append(f"Valid {label} failed: {errs}")

        # 14. Cross-track treatment leak rejected
        ss_bad = copy.deepcopy(ss_conv)
        ss_bad["treatment"] = "H2_v5"
        expect_fail("studystate_h2_leak", [ss_bad], "invalid studystate conversation treatment")
        pub_bad = make_sample_row("conversation", "u_ss_on_pub")
        pub_bad["treatment"] = "SS2_pre_v6"
        expect_fail("public_ss_leak", [pub_bad], "invalid conversation treatment")

    if failures:
        print("SELF-TEST FAILED:")
        for f in failures:
            print(f"  - {f}")
        return 1
    print("validate_phase2_jsonl --self-test: PASS (5 valid fixtures + 14/14 deliberate violations caught)")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", nargs="*", type=Path, help="Phase 2 JSONL files to validate")
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()

    if args.self_test:
        return run_self_test()

    if not args.files:
        parser.error("Provide one or more JSONL files or --self-test")

    all_errors: list[str] = []
    for p in args.files:
        errs = validate_file(p)
        if errs:
            all_errors.extend(f"{p}: {e}" for e in errs)
        else:
            count = sum(1 for ln in p.read_text(encoding="utf-8").splitlines() if ln.strip())
            print(f"PASS: {p} ({count} rows)")

    if all_errors:
        print("VALIDATION FAILED:", file=sys.stderr)
        for e in all_errors:
            print(f"  - {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
