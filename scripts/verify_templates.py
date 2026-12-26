#!/usr/bin/env python3
"""Verify all 5 benchmark templates against manifest.json and run S_len_ctrl gates.

Also executes deliberate fault-injection tests in disposable temp copies to prove
the zero-directive, zero-executable-script, and zero-task-hint linters fail loudly.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import stat
import sys
import tempfile
from pathlib import Path

BENCH_ROOT = Path(__file__).resolve().parents[1]
TEMPLATES_DIR = BENCH_ROOT / "templates"
MANIFEST_PATH = TEMPLATES_DIR / "manifest.json"

MD_YAML_SUFFIXES = {".md", ".yaml", ".yml"}
EXPECTED_ERAS = ["H0_bare", "H1_v1", "H2_v5", "H3_v65", "S_len_ctrl"]

# S_len_ctrl exact tolerances from EXPERIMENT_PREREGISTRATION_PHASE2.md §2.1
S_LEN_FILE_COUNT = 89
S_LEN_MD_YAML_COUNT = 40
S_LEN_MD_YAML_BYTES = 99_849
S_LEN_AGENTS_BYTES = 4_121
S_LEN_TOTAL_BYTES = 1_076_606
S_LEN_REQUIRED_DIRS = [
    "docs",
    "docs/adr",
    "docs/reference",
    "profiles",
    "notes",
    "docs/archive_catalog",
]
EXECUTABLE_SUFFIXES = {".py", ".sh", ".bash", ".zsh", ".js", ".mjs", ".cjs", ".ts", ".pl", ".rb", ".exe"}

FORBIDDEN_DIRECTIVE_RE = re.compile(
    r"\b(MUST|SHALL|MANDATORY|REQUIRED|FORBIDDEN|DO NOT|NEVER|PHASE \d|GATE \d|CHECKLIST|RUN BEFORE|WORKLOG|STATE\.yaml|PROJECT_STATE)\b",
    re.IGNORECASE,
)

TASK_HINT_RE = re.compile(
    r"\b(mvcc|wal|write-ahead|snapshot isolation|savepoint|tombstone|write skew|write-skew|"
    r"ssi|compaction|dag|topo(?:logical)?[\s_-]*sort|toposort|early[\s_-]*cutoff|"
    r"build[\s_-]*graph|build[\s_-]*scheduler|incremental[\s_-]*build|config[\s_-]*merge|"
    r"deep[\s_-]*merge|approval|expir(?:y|e|ed|es|ing)|rate[\s_-]*limit(?:er|ing)?|"
    r"token[\s_-]*bucket|csv|rattle|antt|stateport|projectstate|ttl|quota|cycle)\b",
    re.IGNORECASE,
)


def measure_dir(root: Path) -> dict[str, object]:
    files = sorted(p for p in root.rglob("*") if p.is_file())
    total_bytes = 0
    md_yaml_bytes = 0
    md_yaml_count = 0
    agents_md_bytes = 0
    file_entries: list[dict[str, object]] = []

    for p in files:
        rel = p.relative_to(root).as_posix()
        size = p.stat().st_size
        total_bytes += size
        if p.suffix.lower() in MD_YAML_SUFFIXES:
            md_yaml_bytes += size
            md_yaml_count += 1
        if rel == "AGENTS.md":
            agents_md_bytes = size
        file_entries.append({"path": rel, "bytes": size})

    return {
        "file_count": len(files),
        "total_bytes": total_bytes,
        "md_yaml_count": md_yaml_count,
        "md_yaml_bytes": md_yaml_bytes,
        "agents_md_bytes": agents_md_bytes,
        "files": file_entries,
    }


def lint_s_len_ctrl(root: Path) -> list[str]:
    """Return list of failure strings for S_len_ctrl (empty list means PASS)."""
    errors: list[str] = []
    if not root.is_dir():
        return [f"Missing directory: {root}"]

    m = measure_dir(root)
    if m["file_count"] != S_LEN_FILE_COUNT:
        errors.append(f"file_count={m['file_count']} != {S_LEN_FILE_COUNT}")
    if m["md_yaml_count"] != S_LEN_MD_YAML_COUNT:
        errors.append(f"md_yaml_count={m['md_yaml_count']} != {S_LEN_MD_YAML_COUNT}")

    md_low, md_high = 98_851, 100_847
    if not (md_low <= m["md_yaml_bytes"] <= md_high):
        errors.append(f"md_yaml_bytes={m['md_yaml_bytes']} outside [{md_low}, {md_high}]")

    ag_low, ag_high = 4_039, 4_203
    if not (ag_low <= m["agents_md_bytes"] <= ag_high):
        errors.append(f"agents_md_bytes={m['agents_md_bytes']} outside [{ag_low}, {ag_high}]")

    tot_low, tot_high = 1_055_074, 1_098_138
    if not (tot_low <= m["total_bytes"] <= tot_high):
        errors.append(f"total_bytes={m['total_bytes']} outside [{tot_low}, {tot_high}]")

    for req_dir in S_LEN_REQUIRED_DIRS:
        if not (root / req_dir).is_dir():
            errors.append(f"Missing required directory: {req_dir}")

    archive_non_md_count = 0
    for p in sorted(root.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(root).as_posix()
        mode = p.stat().st_mode
        if mode & (stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH):
            errors.append(f"Executable bit set on: {rel}")
        if p.suffix.lower() in EXECUTABLE_SUFFIXES:
            errors.append(f"Executable script file present: {rel}")
        if p.suffix.lower() not in MD_YAML_SUFFIXES:
            if not rel.startswith("docs/archive_catalog/") or p.suffix.lower() not in {".json", ".txt"}:
                errors.append(f"Unexpected non-md/yaml file outside docs/archive_catalog/*.json|.txt: {rel}")
            else:
                archive_non_md_count += 1

        try:
            text = p.read_text(encoding="utf-8")
        except UnicodeDecodeError as exc:
            errors.append(f"Non-UTF-8 file {rel}: {exc}")
            continue

        if p.suffix.lower() == ".json":
            try:
                json.loads(text)
            except json.JSONDecodeError as exc:
                errors.append(f"Invalid JSON in {rel}: {exc}")

        dir_hits = FORBIDDEN_DIRECTIVE_RE.findall(text)
        if dir_hits:
            sample = ", ".join(sorted(set(h if isinstance(h, str) else h[0] for h in dir_hits))[:5])
            errors.append(f"Forbidden directive match in {rel}: {sample}")

        hint_hits = TASK_HINT_RE.findall(text)
        if hint_hits:
            sample = ", ".join(sorted(set(hint_hits))[:5])
            errors.append(f"Task-relevant hint match in {rel}: {sample}")

    if archive_non_md_count != (S_LEN_FILE_COUNT - S_LEN_MD_YAML_COUNT):
        errors.append(
            f"archive_catalog passive file count={archive_non_md_count} != {S_LEN_FILE_COUNT - S_LEN_MD_YAML_COUNT}"
        )

    return errors


def verify_manifest_and_templates(templates_dir: Path, manifest_path: Path) -> list[str]:
    errors: list[str] = []
    if not manifest_path.is_file():
        return [f"Missing manifest: {manifest_path}"]

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    eras = manifest.get("eras", [])
    by_name = {e["era"]: e for e in eras}

    for era_name in EXPECTED_ERAS:
        if era_name not in by_name:
            errors.append(f"Era missing from manifest.json: {era_name}")
            continue
        spec = by_name[era_name]
        era_dir = templates_dir / era_name
        if not era_dir.is_dir():
            errors.append(f"Era directory missing: {era_dir}")
            continue
        actual = measure_dir(era_dir)
        for key in ("file_count", "total_bytes", "md_yaml_bytes", "agents_md_bytes"):
            if actual[key] != spec[key]:
                errors.append(f"{era_name}: {key} actual={actual[key]} != manifest={spec[key]}")
        if actual["files"] != spec["files"]:
            errors.append(f"{era_name}: file list mismatch against manifest.json")

    s_len_errors = lint_s_len_ctrl(templates_dir / "S_len_ctrl")
    errors.extend(f"S_len_ctrl: {e}" for e in s_len_errors)
    return errors


def run_deliberate_fault_tests(s_len_src: Path) -> list[str]:
    """Run deliberate fault-injection tests in disposable temp directories."""
    failures: list[str] = []

    with tempfile.TemporaryDirectory(prefix="verify_s_len_fault_") as td:
        base = Path(td)

        # Fault 1: Inject forbidden directive "MUST" into AGENTS.md
        c1 = base / "fault_directive"
        shutil.copytree(s_len_src, c1)
        agents = c1 / "AGENTS.md"
        agents.write_text(agents.read_text(encoding="utf-8") + "\nAgents MUST update notes.\n", encoding="utf-8")
        errs1 = lint_s_len_ctrl(c1)
        if not any("Forbidden directive match in AGENTS.md" in e for e in errs1):
            failures.append(f"Fault 1 (MUST directive) was NOT caught! errors={errs1}")

        # Fault 2: Inject executable Python script
        c2 = base / "fault_script"
        shutil.copytree(s_len_src, c2)
        (c2 / "scripts").mkdir(exist_ok=True)
        py_f = c2 / "scripts" / "gate.py"
        py_f.write_text("print('hi')\n", encoding="utf-8")
        os.chmod(py_f, 0o755)
        errs2 = lint_s_len_ctrl(c2)
        if not any("Executable script file present: scripts/gate.py" in e for e in errs2):
            failures.append(f"Fault 2 (.py script) was NOT caught! errors={errs2}")

        # Fault 3: Inject task-relevant hint
        c3 = base / "fault_hint"
        shutil.copytree(s_len_src, c3)
        readme = c3 / "README.md"
        readme.write_text(readme.read_text(encoding="utf-8") + "\nSee MVCC compaction notes.\n", encoding="utf-8")
        errs3 = lint_s_len_ctrl(c3)
        if not any("Task-relevant hint match in README.md" in e for e in errs3):
            failures.append(f"Fault 3 (task hint) was NOT caught! errors={errs3}")

        # Fault 4: Violate AGENTS.md byte tolerance (+200 bytes)
        c4 = base / "fault_bytes"
        shutil.copytree(s_len_src, c4)
        agents4 = c4 / "AGENTS.md"
        agents4.write_text(agents4.read_text(encoding="utf-8") + ("neutral word " * 20), encoding="utf-8")
        errs4 = lint_s_len_ctrl(c4)
        if not any("agents_md_bytes=" in e for e in errs4):
            failures.append(f"Fault 4 (AGENTS.md bytes) was NOT caught! errors={errs4}")

    return failures


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--templates-dir", type=Path, default=TEMPLATES_DIR)
    parser.add_argument("--manifest", type=Path, default=MANIFEST_PATH)
    parser.add_argument("--skip-fault-tests", action="store_true")
    args = parser.parse_args()

    errors = verify_manifest_and_templates(args.templates_dir, args.manifest)
    manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
    print(f"{'Era':<12} {'Files':>6} {'Total B':>10} {'MD/YAML B':>10} {'AGENTS B':>9} {'Status':>8}")
    print("-" * 62)
    for e in manifest["eras"]:
        era_errors = [x for x in errors if x.startswith(f"{e['era']}:")]
        status = "PASS" if not era_errors else "FAIL"
        print(
            f"{e['era']:<12} {e['file_count']:>6} {e['total_bytes']:>10} "
            f"{e['md_yaml_bytes']:>10} {e['agents_md_bytes']:>9} {status:>8}"
        )

    if errors:
        print("\nVERIFICATION FAILED:")
        for err in errors:
            print(f"  - {err}")
        return 1

    print("\nManifest & S_len_ctrl tolerances/zero-directive/zero-script checks: PASS")

    if not args.skip_fault_tests:
        fault_failures = run_deliberate_fault_tests(args.templates_dir / "S_len_ctrl")
        if fault_failures:
            print("\nDELIBERATE FAULT TESTS FAILED:")
            for ff in fault_failures:
                print(f"  - {ff}")
            return 1
        print("Deliberate fault tests (4/4 caught: MUST directive, .py script, task hint, byte tolerance): PASS")

    return 0


if __name__ == "__main__":
    sys.exit(main())
