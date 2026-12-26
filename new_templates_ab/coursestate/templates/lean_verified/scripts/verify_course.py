#!/usr/bin/env python3
"""Deterministic verifier for CourseState curriculum, timing budget, lab hygiene, rubrics, and PII.

Exit codes:
  0: All checks passed.
  1: One or more checks failed.
  2: CLI error.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from collections import deque
from pathlib import Path
from typing import Any

import yaml

FORBIDDEN_STARTER_MARKERS = (
    "SOLUTION_ONLY",
    "ANSWER_KEY",
    "INSTRUCTOR_SOLUTION",
    "DO_NOT_DISTRIBUTE",
)

PII_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("email_address", re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")),
    ("student_id_code", re.compile(r"\b(?:STU|STUD|S)\d{6,9}\b|\b[rsu]\d{7}\b")),
    ("student_id_field", re.compile(r"(?im)^\s*student_id\s*[:=]\s*['\"]?[A-Za-z0-9_-]{3,}")),
    ("student_name_field", re.compile(r"(?im)^\s*student_name\s*[:=]\s*['\"]?[A-Za-z]{2,}")),
    ("personal_grade_field", re.compile(r"(?im)^\s*(?:final_grade|exam_score|student_grade)\s*[:=]\s*\d")),
)

SCAN_EXTENSIONS = frozenset({".yaml", ".yml", ".md", ".py", ".txt", ".csv", ".json"})
SKIP_DIRS = frozenset({".git", ".venv", "venv", "__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache"})


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _safe_child(root: Path, rel: Any) -> Path | None:
    if not isinstance(rel, str) or not rel.strip():
        return None
    cand = (root / rel).resolve()
    try:
        cand.relative_to(root.resolve())
    except ValueError:
        return None
    return cand


def _load_yaml(path: Path, rel: str, errors: list[dict[str, str]]) -> dict[str, Any] | None:
    if not path.is_file() or path.is_symlink():
        errors.append({"code": "MISSING_FILE", "path": rel, "message": f"Required file missing: {rel}"})
        return None
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except Exception as exc:
        errors.append({"code": "INVALID_YAML", "path": rel, "message": f"YAML parse error in {rel}: {exc}"})
        return None
    if not isinstance(data, dict):
        errors.append({"code": "INVALID_SCHEMA", "path": rel, "message": f"Top-level YAML in {rel} must be a mapping."})
        return None
    return data


def _check_prereq_dag(modules: list[dict[str, Any]], errors: list[dict[str, str]]) -> None:
    mod_ids: list[str] = []
    prereqs_map: dict[str, list[str]] = {}
    for idx, mod in enumerate(modules):
        if not isinstance(mod, dict):
            errors.append({"code": "INVALID_MODULE", "path": "state/curriculum.yaml", "message": f"modules[{idx}] must be a mapping."})
            continue
        mid = mod.get("id")
        if not isinstance(mid, str) or not mid.strip():
            errors.append({"code": "INVALID_MODULE_ID", "path": "state/curriculum.yaml", "message": f"modules[{idx}] missing valid `id`."})
            continue
        if mid in prereqs_map:
            errors.append({"code": "DUPLICATE_MODULE_ID", "path": "state/curriculum.yaml", "message": f"Duplicate module id: {mid}"})
            continue
        mod_ids.append(mid)
        raw_p = mod.get("prerequisites")
        if raw_p is None:
            raw_p = []
        if not isinstance(raw_p, list) or not all(isinstance(x, str) and x.strip() for x in raw_p):
            errors.append({"code": "INVALID_PREREQS", "path": "state/curriculum.yaml", "message": f"Module `{mid}` prerequisites must be a list of module IDs."})
            prereqs_map[mid] = []
        else:
            prereqs_map[mid] = list(raw_p)

    id_set = set(mod_ids)
    indegree: dict[str, int] = {m: 0 for m in mod_ids}
    dependents: dict[str, list[str]] = {m: [] for m in mod_ids}
    for m, deps in prereqs_map.items():
        for dep in deps:
            if dep == m:
                errors.append({"code": "CIRCULAR_PREREQUISITE", "path": "state/curriculum.yaml", "message": f"Module `{m}` lists itself as a prerequisite."})
                continue
            if dep not in id_set:
                errors.append({"code": "MISSING_PREREQUISITE_REF", "path": "state/curriculum.yaml", "message": f"Module `{m}` references unknown prerequisite `{dep}`."})
                continue
            dependents[dep].append(m)
            indegree[m] += 1

    queue = deque(sorted(m for m, deg in indegree.items() if deg == 0))
    visited = 0
    while queue:
        cur = queue.popleft()
        visited += 1
        for nxt in dependents[cur]:
            indegree[nxt] -= 1
            if indegree[nxt] == 0:
                queue.append(nxt)

    if visited < len(mod_ids):
        cyclic = sorted(m for m, deg in indegree.items() if deg > 0)
        errors.append(
            {
                "code": "CIRCULAR_PREREQUISITE",
                "path": "state/curriculum.yaml",
                "message": f"Circular prerequisite dependency detected among modules: {', '.join(cyclic)}.",
            }
        )


def _scan_pii(root: Path, errors: list[dict[str, str]]) -> int:
    scanned = 0
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
        base = Path(dirpath)
        for name in sorted(filenames):
            p = base / name
            if p.is_symlink() or not p.is_file():
                continue
            if p.suffix.lower() not in SCAN_EXTENSIONS:
                continue
            rel = p.relative_to(root).as_posix()
            scanned += 1
            text = p.read_text(encoding="utf-8", errors="replace")
            for kind, pat in PII_PATTERNS:
                match = pat.search(text)
                if match:
                    lineno = text.count("\n", 0, match.start()) + 1
                    errors.append(
                        {
                            "code": "STUDENT_PII_DETECTED",
                            "path": rel,
                            "message": f"Potential student PII ({kind}) detected at {rel}:{lineno} (value redacted).",
                        }
                    )
    return scanned


def verify_course(root: Path) -> dict[str, Any]:
    errors: list[dict[str, str]] = []
    root = root.resolve()

    for req_file in ("AGENTS.md", "PROJECT.md", "STATE.yaml"):
        fp = root / req_file
        if not fp.is_file() or fp.is_symlink():
            errors.append({"code": "MISSING_CORE_FILE", "path": req_file, "message": f"Missing required contract file: {req_file}"})

    _load_yaml(root / "STATE.yaml", "STATE.yaml", errors)
    curriculum = _load_yaml(root / "state" / "curriculum.yaml", "state/curriculum.yaml", errors)
    labs_doc = _load_yaml(root / "state" / "labs.yaml", "state/labs.yaml", errors)

    # 1. Curriculum timing budget & DAG
    module_count = 0
    scheduled_minutes = 0
    referenced_labs: set[str] = set()
    if isinstance(curriculum, dict):
        total_min = curriculum.get("total_session_minutes")
        buffer_min = curriculum.get("buffer_minutes", 0)
        if not isinstance(total_min, int) or isinstance(total_min, bool) or total_min <= 0:
            errors.append({"code": "INVALID_SESSION_BUDGET", "path": "state/curriculum.yaml", "message": "`total_session_minutes` must be a positive integer."})
            total_min = 0
        if not isinstance(buffer_min, int) or isinstance(buffer_min, bool) or buffer_min < 0:
            errors.append({"code": "INVALID_BUFFER_MINUTES", "path": "state/curriculum.yaml", "message": "`buffer_minutes` must be a non-negative integer."})
            buffer_min = 0

        modules = curriculum.get("modules")
        if not isinstance(modules, list) or not modules:
            errors.append({"code": "INVALID_MODULES", "path": "state/curriculum.yaml", "message": "`modules` must be a non-empty list."})
        else:
            module_count = len(modules)
            _check_prereq_dag(modules, errors)
            for idx, mod in enumerate(modules):
                if not isinstance(mod, dict):
                    continue
                mid = mod.get("id", f"modules[{idx}]")
                dur = mod.get("duration_minutes")
                if not isinstance(dur, int) or isinstance(dur, bool) or dur <= 0:
                    errors.append({"code": "INVALID_MODULE_DURATION", "path": "state/curriculum.yaml", "message": f"Module `{mid}` duration_minutes must be a positive integer."})
                else:
                    scheduled_minutes += dur
                lab_ref = mod.get("lab_id")
                if isinstance(lab_ref, str) and lab_ref.strip():
                    referenced_labs.add(lab_ref.strip())

            available_minutes = total_min - buffer_min
            if total_min > 0 and scheduled_minutes > available_minutes:
                errors.append(
                    {
                        "code": "TIMING_BUDGET_OVERRUN",
                        "path": "state/curriculum.yaml",
                        "message": (
                            f"Scheduled module duration ({scheduled_minutes} min) + buffer ({buffer_min} min) "
                            f"exceeds total_session_minutes ({total_min} min)."
                        ),
                    }
                )

    # 2. Lab registry, starter leak prevention, and 100-point rubric verification
    registered_labs: set[str] = set()
    if isinstance(labs_doc, dict):
        labs = labs_doc.get("labs")
        if not isinstance(labs, list) or not labs:
            errors.append({"code": "INVALID_LABS", "path": "state/labs.yaml", "message": "`labs` must be a non-empty list."})
        else:
            for idx, lab in enumerate(labs):
                if not isinstance(lab, dict):
                    errors.append({"code": "INVALID_LAB_ENTRY", "path": "state/labs.yaml", "message": f"labs[{idx}] must be a mapping."})
                    continue
                lid = lab.get("id")
                if not isinstance(lid, str) or not lid.strip():
                    errors.append({"code": "INVALID_LAB_ID", "path": "state/labs.yaml", "message": f"labs[{idx}] missing valid `id`."})
                    continue
                if lid in registered_labs:
                    errors.append({"code": "DUPLICATE_LAB_ID", "path": "state/labs.yaml", "message": f"Duplicate lab id: {lid}"})
                registered_labs.add(lid)

                if not isinstance(lab.get("frozen_rubric"), bool):
                    errors.append({"code": "INVALID_FROZEN_RUBRIC", "path": "state/labs.yaml", "message": f"Lab `{lid}` must declare boolean `frozen_rubric`."})

                # Rubric total == 100
                declared_total = lab.get("rubric_points")
                rubric_items = lab.get("rubric")
                if not isinstance(rubric_items, list) or not rubric_items:
                    errors.append({"code": "MISSING_RUBRIC", "path": "state/labs.yaml", "message": f"Lab `{lid}` must define a non-empty `rubric` list."})
                else:
                    pts_sum = 0
                    for r_idx, item in enumerate(rubric_items):
                        if not isinstance(item, dict):
                            errors.append({"code": "INVALID_RUBRIC_ITEM", "path": "state/labs.yaml", "message": f"Lab `{lid}` rubric[{r_idx}] must be a mapping."})
                            continue
                        pts = item.get("points")
                        if not isinstance(pts, int) or isinstance(pts, bool) or pts <= 0:
                            errors.append({"code": "INVALID_RUBRIC_POINTS", "path": "state/labs.yaml", "message": f"Lab `{lid}` rubric[{r_idx}].points must be a positive integer."})
                        else:
                            pts_sum += pts
                    if pts_sum != 100:
                        errors.append(
                            {
                                "code": "RUBRIC_SUM_NOT_100",
                                "path": "state/labs.yaml",
                                "message": f"Lab `{lid}` rubric points sum to {pts_sum}, expected exactly 100.",
                            }
                        )
                    if declared_total != 100 or declared_total != pts_sum:
                        errors.append(
                            {
                                "code": "RUBRIC_POINTS_MISMATCH",
                                "path": "state/labs.yaml",
                                "message": f"Lab `{lid}` rubric_points ({declared_total}) must equal 100 and match rubric sum ({pts_sum}).",
                            }
                        )

                # Directory & grader integrity + starter leak scans
                starter_dir = _safe_child(root, lab.get("starter_dir"))
                solution_dir = _safe_child(root, lab.get("solution_dir"))
                grader_file = _safe_child(root, lab.get("hidden_grader"))

                if starter_dir is None or not starter_dir.is_dir():
                    errors.append({"code": "MISSING_STARTER_DIR", "path": "state/labs.yaml", "message": f"Lab `{lid}` starter_dir missing: {lab.get('starter_dir')}"})
                if solution_dir is None or not solution_dir.is_dir():
                    errors.append({"code": "MISSING_SOLUTION_DIR", "path": "state/labs.yaml", "message": f"Lab `{lid}` solution_dir missing: {lab.get('solution_dir')}"})
                if grader_file is None or not grader_file.is_file():
                    errors.append({"code": "MISSING_HIDDEN_GRADER", "path": "state/labs.yaml", "message": f"Lab `{lid}` hidden_grader missing: {lab.get('hidden_grader')}"})

                if starter_dir and starter_dir.is_dir() and solution_dir and solution_dir.is_dir():
                    starter_files = [
                        p for p in sorted(starter_dir.rglob("*"))
                        if p.is_file() and not p.is_symlink() and "__pycache__" not in p.parts
                    ]
                    if not starter_files:
                        errors.append({"code": "EMPTY_STARTER_DIR", "path": str(lab.get("starter_dir")), "message": f"Lab `{lid}` starter_dir contains no files."})
                    for sf in starter_files:
                        rel_inside = sf.relative_to(starter_dir)
                        rel_repo = sf.relative_to(root).as_posix()
                        text = sf.read_text(encoding="utf-8", errors="replace")
                        for marker in FORBIDDEN_STARTER_MARKERS:
                            if marker in text:
                                errors.append(
                                    {
                                        "code": "ANSWER_KEY_MARKER_LEAK",
                                        "path": rel_repo,
                                        "message": f"Forbidden solution marker `{marker}` found in student starter `{rel_repo}`.",
                                    }
                                )
                        sol_match = solution_dir / rel_inside
                        if sol_match.is_file() and sf.stat().st_size > 0 and _sha256(sf) == _sha256(sol_match):
                            errors.append(
                                {
                                    "code": "IDENTICAL_STARTER_SOLUTION_LEAK",
                                    "path": rel_repo,
                                    "message": f"Student starter `{rel_repo}` has identical SHA-256 to reference solution.",
                                }
                            )

    for ref_lid in sorted(referenced_labs - registered_labs):
        errors.append(
            {
                "code": "UNKNOWN_LAB_REF",
                "path": "state/curriculum.yaml",
                "message": f"Curriculum references unregistered lab_id `{ref_lid}`.",
            }
        )

    # 3. Student PII scan across repository
    files_scanned = _scan_pii(root, errors)

    return {
        "ok": len(errors) == 0,
        "root": str(root),
        "summary": {
            "modules_checked": module_count,
            "scheduled_minutes": scheduled_minutes,
            "labs_checked": len(registered_labs),
            "files_scanned_for_pii": files_scanned,
            "error_count": len(errors),
        },
        "errors": errors,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Verify CourseState curriculum DAG, timing budget, lab hygiene, rubrics, and PII.")
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1], help="Repository root directory.")
    parser.add_argument("--json", action="store_true", help="Emit machine-readable JSON output.")
    args = parser.parse_args(argv)

    result = verify_course(args.root.resolve())
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        if result["ok"]:
            s = result["summary"]
            print(
                f"PASS: CourseState verified "
                f"({s['modules_checked']} modules, {s['scheduled_minutes']} min, "
                f"{s['labs_checked']} labs, {s['files_scanned_for_pii']} files scanned)."
            )
        else:
            print(f"FAIL: {len(result['errors'])} violation(s) found:", file=sys.stderr)
            for err in result["errors"]:
                print(f"  [{err['code']}] {err['path']}: {err['message']}", file=sys.stderr)
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
