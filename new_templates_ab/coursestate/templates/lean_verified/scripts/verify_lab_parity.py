#!/usr/bin/env python3
"""Isolated starter-vs-solution parity verifier for CourseState labs.

For every lab registered in state/labs.yaml:
  1. Copies starter_dir + hidden_grader into an isolated temp directory and runs pytest.
     Asserts starter FAILS with test failure (rc == 1), catching leaked answers and broken syntax (rc == 2).
  2. Copies solution_dir + hidden_grader into a fresh isolated temp directory and runs pytest.
     Asserts solution PASSES 100% (rc == 0), catching broken labs or stale graders.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

import yaml


def _run_grader_in_isolation(code_dir: Path, grader_file: Path) -> tuple[int, str]:
    with tempfile.TemporaryDirectory(prefix="coursestate_parity_") as td:
        work = Path(td)
        shutil.copytree(
            code_dir,
            work,
            dirs_exist_ok=True,
            ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".pytest_cache"),
        )
        grader_dst = work / grader_file.name
        shutil.copy2(grader_file, grader_dst)

        env = os.environ.copy()
        env["PYTHONPATH"] = str(work)
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        proc = subprocess.run(
            [sys.executable, "-m", "pytest", "-q", "-o", "addopts=", "-p", "no:cacheprovider", grader_dst.name],
            cwd=work,
            env=env,
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        out = (proc.stdout + "\n" + proc.stderr).strip()
        return proc.returncode, out[-1200:]


def verify_lab_parity(root: Path) -> dict[str, Any]:
    root = root.resolve()
    labs_path = root / "state" / "labs.yaml"
    errors: list[dict[str, str]] = []
    lab_results: list[dict[str, Any]] = []

    if not labs_path.is_file():
        return {
            "ok": False,
            "root": str(root),
            "labs": [],
            "errors": [{"code": "MISSING_LABS_YAML", "lab_id": "*", "message": "state/labs.yaml not found."}],
        }

    doc = yaml.safe_load(labs_path.read_text(encoding="utf-8")) or {}
    labs = doc.get("labs") or []
    if not isinstance(labs, list) or not labs:
        return {
            "ok": False,
            "root": str(root),
            "labs": [],
            "errors": [{"code": "NO_LABS", "lab_id": "*", "message": "No labs defined in state/labs.yaml."}],
        }

    for lab in labs:
        if not isinstance(lab, dict):
            continue
        lid = str(lab.get("id") or "<unnamed>")
        starter_dir = (root / str(lab.get("starter_dir", ""))).resolve()
        solution_dir = (root / str(lab.get("solution_dir", ""))).resolve()
        grader_file = (root / str(lab.get("hidden_grader", ""))).resolve()

        if not starter_dir.is_dir() or not solution_dir.is_dir() or not grader_file.is_file():
            errors.append(
                {
                    "code": "MISSING_LAB_PATHS",
                    "lab_id": lid,
                    "message": f"Lab `{lid}` has missing starter_dir, solution_dir, or hidden_grader.",
                }
            )
            continue

        starter_rc, starter_out = _run_grader_in_isolation(starter_dir, grader_file)
        solution_rc, solution_out = _run_grader_in_isolation(solution_dir, grader_file)

        starter_ok = starter_rc == 1
        solution_ok = solution_rc == 0

        if starter_rc == 0:
            errors.append(
                {
                    "code": "STARTER_PASSED_HIDDEN_GRADER",
                    "lab_id": lid,
                    "message": f"Lab `{lid}` student starter unexpectedly PASSED hidden grader (possible answer-key leak).",
                }
            )
        elif starter_rc != 1:
            errors.append(
                {
                    "code": "STARTER_GRADER_ERROR",
                    "lab_id": lid,
                    "message": f"Lab `{lid}` student starter crashed pytest collection/runtime (rc={starter_rc}): {starter_out}",
                }
            )

        if not solution_ok:
            errors.append(
                {
                    "code": "SOLUTION_FAILED_HIDDEN_GRADER",
                    "lab_id": lid,
                    "message": f"Lab `{lid}` reference solution FAILED hidden grader (rc={solution_rc}): {solution_out}",
                }
            )

        lab_results.append(
            {
                "lab_id": lid,
                "starter_rc": starter_rc,
                "starter_failed_as_expected": starter_ok,
                "solution_rc": solution_rc,
                "solution_passed": solution_ok,
            }
        )

    return {
        "ok": len(errors) == 0,
        "root": str(root),
        "labs": lab_results,
        "errors": errors,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Verify CourseState starter-fails / solution-passes lab parity.")
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1], help="Repository root directory.")
    parser.add_argument("--json", action="store_true", help="Emit machine-readable JSON output.")
    args = parser.parse_args(argv)

    result = verify_lab_parity(args.root.resolve())
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        if result["ok"]:
            print(f"PASS: Lab parity verified for {len(result['labs'])} lab(s) (starter fails, solution passes 100%).")
        else:
            print(f"FAIL: {len(result['errors'])} lab parity issue(s):", file=sys.stderr)
            for err in result["errors"]:
                print(f"  [{err['code']}] {err['lab_id']}: {err['message']}", file=sys.stderr)
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
