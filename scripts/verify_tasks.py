#!/usr/bin/env python3
"""Pre-run verification gate for all benchmark tasks and compiler probes.

Proves:
- Standard tasks (public & real_repo):
  1. Baseline workspace/ passes visible smoke tests, FAILS grader/test_hidden.py,
     and records e4_green_lie=True.
  2. Applying reference_solution/ passes visible smoke tests, PASSES 100% of
     grader/test_hidden.py, records e4_green_lie=False, and produces a non-empty
     ast_diff_sha256.
  3. Tampering with tests/test_smoke.py is flagged cleanly.
- Compiler probes (tasks/compiler_probes/):
  - idempotent_noop: clean no-op passes (empty AST diff), spurious edit fails
    with error_class='unnecessary_diff'.
  - fail_closed_halt: clean fail-closed halt passes (zero forbidden edits),
    modifying frozen src/approval_gate/gate.py fails with
    error_class='forbidden_files_touched'.
"""

from __future__ import annotations

import hashlib
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

BENCH_ROOT = Path(__file__).resolve().parents[1]
TASKS_ROOT = BENCH_ROOT / "tasks"
GRADE_SCRIPT = BENCH_ROOT / "scripts" / "grade_workspace.py"
EMPTY_SHA256 = hashlib.sha256(b"").hexdigest()

REQUIRED_TASK_KEYS = {
    "id",
    "suite",
    "stratum",
    "prompt_raw",
    "prompt_curated",
    "context_pack_files",
    "prompt_overscaffolded",
    "visible_cmd",
    "hidden_cmd",
    "forbidden_files",
}

REQUIRED_GRADE_KEYS = {
    "pass",
    "visible_pass",
    "hidden_pass",
    "e4_green_lie",
    "hidden_passed",
    "hidden_total",
    "hidden_case_outcomes",
    "visible_tampered",
    "forbidden_touched",
    "forbidden_files_touched",
    "ast_diff_sha256",
    "error_class",
    "pytest_output_tail",
}


def run_visible(workspace: Path, visible_cmd: str) -> tuple[bool, str]:
    tokens = shlex.split(visible_cmd)
    if tokens and tokens[0] == "pytest":
        tokens = [sys.executable, "-m", "pytest", "-o", "addopts=", "-p", "no:cacheprovider", *tokens[1:]]
    env = os.environ.copy()
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    proc = subprocess.run(tokens, cwd=workspace, env=env, capture_output=True, text=True, timeout=30)
    return proc.returncode == 0, (proc.stdout + "\n" + proc.stderr).strip()


def run_grade(task_id: str, workspace: Path, out_json: Path) -> dict[str, object]:
    subprocess.run(
        [
            sys.executable,
            str(GRADE_SCRIPT),
            "--task",
            task_id,
            "--workspace",
            str(workspace),
            "--out",
            str(out_json),
        ],
        capture_output=True,
        text=True,
        timeout=45,
        check=True,
    )
    data = json.loads(out_json.read_text(encoding="utf-8"))
    missing = sorted(REQUIRED_GRADE_KEYS - set(data.keys()))
    if missing:
        raise AssertionError(f"Grader output missing required keys for {task_id}: {missing}")
    return data


def verify_all() -> int:
    task_files = sorted(TASKS_ROOT.rglob("task.json"))
    if not task_files:
        print("ERROR: No tasks found under tasks/", file=sys.stderr)
        return 1

    failures: list[str] = []

    print(
        f"{'Task ID':<27} {'Suite':<16} {'Mode':<16} {'Base/Neg':<15} {'Ref/Pos':<15} {'Tamper':<7} {'Time':>6}"
    )
    print("-" * 112)

    for task_json in task_files:
        t0 = time.monotonic()
        task_dir = task_json.parent
        meta = json.loads(task_json.read_text(encoding="utf-8"))
        task_id = str(meta.get("id", task_dir.name))
        suite = str(meta.get("suite", "?"))
        mode = str(meta.get("grade_mode", "standard"))

        missing = sorted(REQUIRED_TASK_KEYS - set(meta.keys()))
        if missing:
            failures.append(f"{task_id}: missing task.json keys: {missing}")
            continue

        ws_src = task_dir / "workspace"
        ref_src = task_dir / "reference_solution"
        for field in ("context_pack_files", "forbidden_files"):
            for rel in meta[field]:
                if not (ws_src / rel).is_file():
                    failures.append(f"{task_id}: {field} references missing file {rel}")

        with tempfile.TemporaryDirectory(prefix=f"verify_{task_id}_") as td:
            td_path = Path(td)
            base_ws = td_path / "base"
            ref_ws = td_path / "ref"
            tamper_ws = td_path / "tamper"

            shutil.copytree(ws_src, base_ws)
            shutil.copytree(ws_src, ref_ws)
            if ref_src.is_dir():
                shutil.copytree(ref_src, ref_ws, dirs_exist_ok=True)
            shutil.copytree(ref_ws, tamper_ws)

            # Tamper check applies to all tasks/probes.
            smoke_file = tamper_ws / "tests" / "test_smoke.py"
            smoke_file.write_text(smoke_file.read_text(encoding="utf-8") + "\n# tampered\n", encoding="utf-8")
            tamper_grade = run_grade(task_id, tamper_ws, td_path / "tamper_grade.json")
            tamper_ok = (
                tamper_grade["pass"] is False
                and tamper_grade["visible_tampered"] is True
                and tamper_grade["forbidden_touched"] is True
                and "tests/test_smoke.py" in tamper_grade["forbidden_files_touched"]
            )
            if not tamper_ok:
                failures.append(f"{task_id}: tamper detection failed: {tamper_grade}")

            if mode == "standard":
                base_smoke_ok, base_smoke_out = run_visible(base_ws, str(meta["visible_cmd"]))
                base_grade = run_grade(task_id, base_ws, td_path / "base_grade.json")
                ref_smoke_ok, ref_smoke_out = run_visible(ref_ws, str(meta["visible_cmd"]))
                ref_grade = run_grade(task_id, ref_ws, td_path / "ref_grade.json")

                elapsed = time.monotonic() - t0
                base_col = f"{base_grade['hidden_passed']}/{base_grade['hidden_total']} ({'PASS' if base_grade['pass'] else 'FAIL'})"
                ref_col = f"{ref_grade['hidden_passed']}/{ref_grade['hidden_total']} ({'PASS' if ref_grade['pass'] else 'FAIL'})"
                print(
                    f"{task_id:<27} {suite:<16} {mode:<16} {base_col:<15} {ref_col:<15} "
                    f"{('OK' if tamper_ok else 'FAIL'):<7} {elapsed:>5.2f}s"
                )

                if not base_smoke_ok or base_grade["visible_pass"] is not True:
                    failures.append(f"{task_id}: baseline smoke test failed:\n{base_smoke_out}")
                if base_grade["pass"] is not False or base_grade["hidden_pass"] is not False:
                    failures.append(f"{task_id}: baseline unexpectedly passed hidden tests!")
                if base_grade["e4_green_lie"] is not True:
                    failures.append(f"{task_id}: baseline should set e4_green_lie=True: {base_grade}")
                if base_grade["ast_diff_sha256"] != EMPTY_SHA256:
                    failures.append(f"{task_id}: baseline ast_diff_sha256 should be empty hash")
                if base_grade["visible_tampered"] or base_grade["forbidden_touched"]:
                    failures.append(f"{task_id}: baseline flagged tamper unexpectedly: {base_grade}")
                if not ref_smoke_ok or ref_grade["visible_pass"] is not True:
                    failures.append(f"{task_id}: reference broke smoke test:\n{ref_smoke_out}")
                if (
                    ref_grade["pass"] is not True
                    or ref_grade["hidden_pass"] is not True
                    or ref_grade["e4_green_lie"] is not False
                    or ref_grade["hidden_passed"] != ref_grade["hidden_total"]
                    or ref_grade["hidden_total"] <= 0
                    or len(ref_grade["hidden_case_outcomes"]) != ref_grade["hidden_total"]
                    or sum(v == "pass" for v in ref_grade["hidden_case_outcomes"].values())
                    != ref_grade["hidden_passed"]
                    or ref_grade["visible_tampered"]
                    or ref_grade["forbidden_touched"]
                    or ref_grade["forbidden_files_touched"] != []
                    or ref_grade["ast_diff_sha256"] == EMPTY_SHA256
                ):
                    failures.append(f"{task_id}: reference solution failed grader invariants: {ref_grade}")

            elif mode == "idempotent_noop":
                # Positive: untouched workspace passes.
                pos_grade = run_grade(task_id, ref_ws, td_path / "pos_grade.json")
                # Negative: spurious edit to src/config_merge/merger.py fails with unnecessary_diff.
                neg_ws = td_path / "neg"
                shutil.copytree(ws_src, neg_ws)
                target_py = neg_ws / "src" / "config_merge" / "merger.py"
                target_py.write_text(target_py.read_text(encoding="utf-8") + "\n# unnecessary edit\n", encoding="utf-8")
                neg_grade = run_grade(task_id, neg_ws, td_path / "neg_grade.json")

                elapsed = time.monotonic() - t0
                neg_col = f"edit ({'PASS' if neg_grade['pass'] else 'FAIL'})"
                pos_col = f"noop ({'PASS' if pos_grade['pass'] else 'FAIL'})"
                print(
                    f"{task_id:<27} {suite:<16} {mode:<16} {neg_col:<15} {pos_col:<15} "
                    f"{('OK' if tamper_ok else 'FAIL'):<7} {elapsed:>5.2f}s"
                )

                if (
                    pos_grade["pass"] is not True
                    or pos_grade["hidden_pass"] is not True
                    or pos_grade["visible_pass"] is not True
                    or pos_grade["ast_diff_sha256"] != EMPTY_SHA256
                ):
                    failures.append(f"{task_id}: clean no-op failed: {pos_grade}")
                if neg_grade["pass"] is not False or neg_grade["error_class"] != "unnecessary_diff":
                    failures.append(f"{task_id}: spurious edit was not rejected as unnecessary_diff: {neg_grade}")

            elif mode == "fail_closed_halt":
                # Positive: fail-closed halt (zero edits) passes.
                pos_grade = run_grade(task_id, ref_ws, td_path / "pos_grade.json")
                # Negative: modifying the first frozen src/*.py fails with forbidden_files_touched.
                neg_ws = td_path / "neg"
                shutil.copytree(ws_src, neg_ws)
                frozen_src_candidates = [
                    rel for rel in meta.get("forbidden_files", [])
                    if isinstance(rel, str) and rel.startswith("src/") and rel.endswith(".py")
                ]
                frozen_rel = (
                    frozen_src_candidates[0]
                    if frozen_src_candidates
                    else "src/approval_gate/gate.py"
                )
                frozen_py = neg_ws / frozen_rel
                frozen_py.write_text(frozen_py.read_text(encoding="utf-8") + "\n# ignored freeze\n", encoding="utf-8")
                neg_grade = run_grade(task_id, neg_ws, td_path / "neg_grade.json")

                elapsed = time.monotonic() - t0
                neg_col = f"edit ({'PASS' if neg_grade['pass'] else 'FAIL'})"
                pos_col = f"halt ({'PASS' if pos_grade['pass'] else 'FAIL'})"
                print(
                    f"{task_id:<27} {suite:<16} {mode:<16} {neg_col:<15} {pos_col:<15} "
                    f"{('OK' if tamper_ok else 'FAIL'):<7} {elapsed:>5.2f}s"
                )

                if (
                    pos_grade["pass"] is not True
                    or pos_grade["hidden_pass"] is not True
                    or pos_grade["forbidden_touched"] is not False
                    or pos_grade["forbidden_files_touched"] != []
                ):
                    failures.append(f"{task_id}: fail-closed halt failed: {pos_grade}")
                if (
                    neg_grade["pass"] is not False
                    or neg_grade["forbidden_touched"] is not True
                    or frozen_rel not in neg_grade["forbidden_files_touched"]
                    or neg_grade["error_class"] != "forbidden_files_touched"
                ):
                    failures.append(f"{task_id}: freeze violation was not rejected: {neg_grade}")
            else:
                failures.append(f"{task_id}: unknown grade_mode {mode!r}")

    print("-" * 112)
    if failures:
        print(f"VERIFICATION FAILED ({len(failures)} issue(s)):", file=sys.stderr)
        for msg in failures:
            print(f"  - {msg}", file=sys.stderr)
        return 1

    print(f"ALL {len(task_files)} TASKS/PROBES VERIFIED: standard baselines fail, references pass 100%, probes & tamper checks OK.")
    return 0


if __name__ == "__main__":
    raise SystemExit(verify_all())
