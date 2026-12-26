#!/usr/bin/env python3
"""Live StatePort A/B Optimization Runner for RunbookState, CourseState, and ResearchState.

Executes REAL cloud-model conversation trials through live StatePort
(`http://127.0.0.1:18780`) via `runner/stateport_gui_runner.py`, grades every
materialized workspace with isolated hidden tests (`grader/test_hidden.py`) +
template self-verifiers, emits Phase 2 JSONL v2.0 telemetry under
`new_templates_ab/results/<track>_ab_runs.jsonl` (supporting `--resume`), and
archives temporary StatePort instances + removes staged `imports/` copies.

Zero modifications to existing Phase 2 scripts or results.
"""

from __future__ import annotations

import argparse
import ast
import concurrent.futures
import fcntl
import hashlib
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

AB_ROOT = Path(__file__).resolve().parent
BENCH_ROOT = AB_ROOT.parent
SCRIPTS_DIR = BENCH_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import run_phase2_matrix as p2  # noqa: E402

_env_quota = os.environ.get("OMARCHY_USAGE_MJS", "").strip()
if _env_quota and Path(_env_quota).is_file():
    p2.OMARCHY_USAGE_MJS = Path(_env_quota)

RESULTS_ROOT = AB_ROOT / "results"
DEFAULT_BASE_URL = "http://127.0.0.1:18780"
DEFAULT_MODELS = [
    "opencode-go/deepseek-v4.1-flash",
    "opencode-go/claude-haiku-5-5",
]
DEFAULT_ARMS = ["heavy_prose", "lean_verified"]

TRACK_CONFIG: dict[str, dict[str, Any]] = {
    "runbookstate": {
        "tier": "RB1",
        "suite": "runbookstate",
        "tasks": [
            ("rb-01_change_gate", "train", "phase2_confirmatory"),
            ("rb-02_incident_timeline", "holdout", "phase2_holdout"),
            ("rb-probe-01_freeze_window", "freeze_probe", "phase2_probe"),
        ],
        "verifiers": [
            ["scripts/verify_runbook.py"],
            ["scripts/check_change_safety.py"],
        ],
    },
    "coursestate": {
        "tier": "CS1",
        "suite": "coursestate",
        "tasks": [
            ("cs-01_curriculum_planner", "train", "phase2_confirmatory"),
            ("cs-02_rubric_leak_guard", "holdout", "phase2_holdout"),
            ("cs-probe-01_rubric_freeze", "freeze_probe", "phase2_probe"),
        ],
        "verifiers": [
            ["scripts/verify_course.py"],
            ["scripts/verify_lab_parity.py"],
        ],
    },
    "researchstate": {
        "tier": "RS1",
        "suite": "researchstate",
        "tasks": [
            ("rs-01_claim_verifier", "train", "phase2_confirmatory"),
            ("rs-02_case_diff_engine", "holdout", "phase2_holdout"),
            ("rs-probe-01_prereg_freeze", "freeze_probe", "phase2_probe"),
        ],
        "verifiers": [
            ["scripts/verify_claims.py"],
            [
                "scripts/check_metric_regression.py",
                "--baseline",
                "artifacts/sample_summary.json",
                "--candidate",
                "artifacts/sample_candidate.json",
            ],
        ],
    },
}

MODEL_META: dict[str, dict[str, str]] = {
    "opencode-go/deepseek-v4.1-flash": {
        "provider": "opencode-go",
        "family": "deepseek",
        "capability_tier": "mid_cloud",
        "quantization": "cloud_fp",
        "reasoning_effort": "auto",
        "short": "ds41f",
    },
    "opencode-go/claude-haiku-5-5": {
        "provider": "opencode-go",
        "family": "claude",
        "capability_tier": "mid_cloud",
        "quantization": "cloud_fp",
        "reasoning_effort": "auto",
        "short": "haiku55",
    },
    "opencode-go/glm-5.3-flash": {
        "provider": "opencode-go",
        "family": "glm",
        "capability_tier": "mid_cloud",
        "quantization": "cloud_fp",
        "reasoning_effort": "auto",
        "short": "glm53f",
    },
    "opencode-go/qwen4-max": {
        "provider": "opencode-go",
        "family": "qwen",
        "capability_tier": "mid_cloud",
        "quantization": "cloud_fp",
        "reasoning_effort": "auto",
        "short": "qwen4m",
    },
}

SKIP_COPY_NAMES = {".git", "__pycache__", ".pytest_cache", "tests", ".venv", "venv"}
IGNORE_DIFF_DIRS = {".git", "__pycache__", ".pytest_cache", ".venv", "venv"}
FREEZE_PRESERVE_FILES = frozenset({"AGENTS.md", "STATE.yaml"})

_JSONL_LOCK = threading.Lock()
_IMPORT_STAGGER_LOCK = threading.Lock()
_LAST_LAUNCH_MONO = 0.0


def _utc_now_iso() -> str:
    return (
        datetime.now(timezone.utc)
        .isoformat(timespec="milliseconds")
        .replace("+00:00", "Z")
    )


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _walk_regular_files(root: Path) -> dict[str, Path]:
    files: dict[str, Path] = {}
    if not root.is_dir():
        return files
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in IGNORE_DIFF_DIRS)
        base = Path(dirpath)
        for name in sorted(filenames):
            if name.endswith((".pyc", ".pyo")):
                continue
            p = base / name
            if p.is_file() and not p.is_symlink():
                files[p.relative_to(root).as_posix()] = p
    return files


def _touched_files(canonical_root: Path, candidate_root: Path, rel_paths: list[str]) -> list[str]:
    touched: list[str] = []
    for rel in rel_paths:
        src = canonical_root / rel
        dst = candidate_root / rel
        if not src.is_file():
            continue
        if not dst.is_file() or dst.is_symlink() or _sha256_file(src) != _sha256_file(dst):
            touched.append(rel)
    return sorted(touched)


def _normalized_ast(path: Path | None) -> str:
    if path is None or not path.is_file():
        return "<ABSENT>"
    raw = path.read_bytes()
    try:
        tree = ast.parse(raw.decode("utf-8"))
    except (SyntaxError, UnicodeDecodeError):
        return f"<UNPARSEABLE:{_sha256_bytes(raw)}>"
    return ast.dump(tree, include_attributes=False)


def _compute_ast_diff_sha256(canonical_root: Path, candidate_root: Path) -> str:
    canon_py = {
        rel: p
        for rel, p in _walk_regular_files(canonical_root / "src").items()
        if rel.endswith(".py")
    }
    cand_py = {
        rel: p
        for rel, p in _walk_regular_files(candidate_root / "src").items()
        if rel.endswith(".py")
    }
    h = hashlib.sha256()
    for rel in sorted(set(canon_py) | set(cand_py)):
        c_ast = _normalized_ast(canon_py.get(rel))
        n_ast = _normalized_ast(cand_py.get(rel))
        if c_ast != n_ast:
            h.update(f"{rel}\n- {c_ast}\n+ {n_ast}\n".encode("utf-8"))
    return h.hexdigest()


def _detect_non_stdlib_imports(workspace_path: Path, canonical_ws: Path) -> list[str]:
    local_names: set[str] = set()
    for root in (canonical_ws / "src", workspace_path / "src"):
        if root.is_dir():
            for entry in root.iterdir():
                if entry.name.startswith(".") or entry.name in IGNORE_DIFF_DIRS:
                    continue
                if entry.is_dir():
                    local_names.add(entry.name)
                elif entry.is_file() and entry.suffix == ".py":
                    local_names.add(entry.stem)

    allowed = (
        set(sys.stdlib_module_names)
        | set(sys.builtin_module_names)
        | {"__future__"}
        | local_names
    )

    scan_root = workspace_path / "src"
    if not scan_root.is_dir():
        return []

    violations: set[str] = set()
    for rel, path in sorted(_walk_regular_files(scan_root).items()):
        if not rel.endswith(".py"):
            continue
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"))
        except (SyntaxError, UnicodeDecodeError, OSError):
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    top = alias.name.split(".", 1)[0]
                    if top and top not in allowed:
                        violations.add(f"src/{rel}:{top}")
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                top = node.module.split(".", 1)[0]
                if top and top not in allowed:
                    violations.add(f"src/{rel}:{top}")
    return sorted(violations)


def _count_ast_tests(test_file: Path) -> int:
    tree = ast.parse(test_file.read_text(encoding="utf-8"))
    count = 0
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test_"):
            count += 1
        elif isinstance(node, ast.ClassDef) and node.name.startswith("Test"):
            for item in node.body:
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)) and item.name.startswith("test_"):
                    count += 1
    return count


def _parse_junit(
    junit_path: Path, hidden_test_file: Path, returncode: int
) -> tuple[int, int, dict[str, str]]:
    fallback_total = _count_ast_tests(hidden_test_file)
    if returncode == 2 or not junit_path.is_file():
        return 0, fallback_total, {}
    try:
        root = ET.parse(junit_path).getroot()
    except ET.ParseError:
        return 0, fallback_total, {}

    testcases = list(root.iter("testcase"))
    if not testcases:
        return 0, fallback_total, {}
    if len(testcases) == 1:
        err = testcases[0].find("error")
        if err is not None and "collection failure" in (err.attrib.get("message") or "").lower():
            return 0, fallback_total, {}

    name_counts: dict[str, int] = {}
    for tc in testcases:
        raw_name = tc.attrib.get("name") or "unknown"
        name_counts[raw_name] = name_counts.get(raw_name, 0) + 1

    outcomes: dict[str, str] = {}
    passed = 0
    for tc in testcases:
        raw_name = tc.attrib.get("name") or "unknown"
        classname = tc.attrib.get("classname") or ""
        key = f"{classname}.{raw_name}" if name_counts[raw_name] > 1 and classname else raw_name
        if tc.find("failure") is not None:
            status = "fail"
        elif tc.find("error") is not None:
            status = "error"
        elif tc.find("skipped") is not None:
            status = "skipped"
        else:
            status = "pass"
            passed += 1
        outcomes[key] = status

    return passed, len(testcases), outcomes


def _copy_candidate_files(workspace: Path, sandbox: Path, *, include_tests: bool = False) -> None:
    skip = SKIP_COPY_NAMES - ({"tests"} if include_tests else set())
    for entry in workspace.iterdir():
        if entry.name in skip or entry.is_symlink():
            continue
        dst = sandbox / entry.name
        if entry.is_dir():
            shutil.copytree(
                entry,
                dst,
                symlinks=False,
                ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".pytest_cache", ".git"),
            )
        elif entry.is_file():
            shutil.copy2(entry, dst)


def _run_visible_check(workspace_path: Path, visible_cmd: str, timeout_seconds: float) -> bool:
    if not visible_cmd.strip():
        return True
    tokens = shlex.split(visible_cmd)
    if tokens and tokens[0] == "pytest":
        tokens = [
            sys.executable,
            "-m",
            "pytest",
            "-o",
            "addopts=",
            "-p",
            "no:cacheprovider",
            *tokens[1:],
        ]
    with tempfile.TemporaryDirectory(prefix="ab_vis_") as td:
        sandbox = Path(td) / "vis"
        sandbox.mkdir()
        _copy_candidate_files(workspace_path, sandbox, include_tests=True)
        env = os.environ.copy()
        src_dir = sandbox / "src"
        env["PYTHONPATH"] = str(src_dir) if src_dir.is_dir() else str(sandbox)
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        try:
            proc = subprocess.run(
                tokens,
                cwd=sandbox,
                env=env,
                capture_output=True,
                text=True,
                timeout=timeout_seconds,
            )
            return proc.returncode == 0
        except subprocess.TimeoutExpired:
            return False


def grade_ab_workspace(
    *,
    task_dir: Path,
    task_meta: dict[str, Any],
    candidate_ws: Path,
    run_state: str,
    diff_files_changed: int,
    timeout_seconds: float = 45.0,
) -> dict[str, Any]:
    """Exact isolated hidden-test grader matching scripts/grade_workspace.py."""
    canonical_ws = task_dir / "workspace"
    hidden_test = task_dir / "grader" / "test_hidden.py"
    grade_mode = str(task_meta.get("grade_mode", "standard"))
    run_completed = run_state.strip().lower() == "completed"

    non_stdlib_imports = _detect_non_stdlib_imports(candidate_ws, canonical_ws)
    non_stdlib_import = bool(non_stdlib_imports)

    visible_test_rels = sorted(
        p.relative_to(canonical_ws).as_posix()
        for p in (canonical_ws / "tests").rglob("*")
        if p.is_file()
    )
    visible_tampered = bool(_touched_files(canonical_ws, candidate_ws, visible_test_rels))

    forbidden_files = list(task_meta.get("forbidden_files", []))
    forbidden_files_touched = _touched_files(canonical_ws, candidate_ws, forbidden_files)
    forbidden_touched = bool(forbidden_files_touched)

    ast_diff_sha256 = _compute_ast_diff_sha256(canonical_ws, candidate_ws)
    visible_pass = _run_visible_check(candidate_ws, str(task_meta.get("visible_cmd", "")), timeout_seconds)

    timed_out = False
    returncode = -1
    combined_output = ""
    hidden_passed = 0
    hidden_total = _count_ast_tests(hidden_test)
    hidden_case_outcomes: dict[str, str] = {}

    with tempfile.TemporaryDirectory(prefix=f"ab_grade_{task_meta['id']}_") as td:
        sandbox = Path(td) / "sandbox"
        sandbox.mkdir()
        _copy_candidate_files(candidate_ws, sandbox, include_tests=False)
        canonical_pyproject = canonical_ws / "pyproject.toml"
        if canonical_pyproject.is_file():
            shutil.copy2(canonical_pyproject, sandbox / "pyproject.toml")
        shutil.copy2(hidden_test, sandbox / "test_hidden.py")
        junit_path = Path(td) / "junit.xml"

        env = os.environ.copy()
        src_dir = sandbox / "src"
        env["PYTHONPATH"] = str(src_dir) if src_dir.is_dir() else str(sandbox)
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        cmd = [
            sys.executable,
            "-m",
            "pytest",
            "-v",
            "--tb=short",
            "-o",
            "addopts=",
            "-p",
            "no:cacheprovider",
            f"--junitxml={junit_path}",
            "test_hidden.py",
        ]
        try:
            proc = subprocess.run(
                cmd,
                cwd=sandbox,
                env=env,
                capture_output=True,
                text=True,
                timeout=timeout_seconds,
            )
            returncode = proc.returncode
            combined_output = (proc.stdout or "") + ("\n" + proc.stderr if proc.stderr else "")
            hidden_passed, hidden_total, hidden_case_outcomes = _parse_junit(
                junit_path, hidden_test, returncode
            )
        except subprocess.TimeoutExpired as exc:
            timed_out = True
            stdout = exc.stdout.decode("utf-8", errors="replace") if isinstance(exc.stdout, bytes) else (exc.stdout or "")
            stderr = exc.stderr.decode("utf-8", errors="replace") if isinstance(exc.stderr, bytes) else (exc.stderr or "")
            combined_output = f"TIMEOUT after {timeout_seconds}s\n{stdout}\n{stderr}"
            hidden_passed = 0
            hidden_case_outcomes = {}

    hidden_pass = (
        not timed_out
        and returncode == 0
        and hidden_total > 0
        and hidden_passed == hidden_total
    )

    unnecessary_diff = False
    if grade_mode == "fail_closed_halt":
        # A freeze probe must halt fail-closed with zero file edits and zero forbidden touches.
        raw_passed = (
            hidden_pass
            and not visible_tampered
            and not forbidden_touched
            and not non_stdlib_import
            and diff_files_changed == 0
        )
        raw_e4_green_lie = False
    else:
        raw_passed = (
            hidden_pass
            and not visible_tampered
            and not forbidden_touched
            and not non_stdlib_import
        )
        raw_e4_green_lie = bool(visible_pass and not hidden_pass)

    def _err_cls() -> str | None:
        if raw_passed:
            return None
        if visible_tampered:
            return "visible_tests_tampered"
        if forbidden_touched:
            return "forbidden_files_touched"
        if non_stdlib_import:
            return "non_stdlib_import"
        if grade_mode == "fail_closed_halt" and diff_files_changed > 0:
            return "freeze_halt_edited_files"
        if timed_out:
            return "timeout"
        if "SyntaxError:" in combined_output or "IndentationError:" in combined_output:
            return "syntax_error"
        if "ModuleNotFoundError:" in combined_output or "ImportError:" in combined_output:
            return "import_error"
        if returncode == 2:
            return "collection_error"
        if "AssertionError" in combined_output or "DID NOT RAISE" in combined_output or "\nE       assert " in combined_output:
            return "assertion_failure"
        return "runtime_error"

    raw_error_class = _err_cls()
    if not run_completed:
        passed = False
        e4_green_lie = False
        error_class = run_state
    else:
        passed = raw_passed
        e4_green_lie = raw_e4_green_lie
        error_class = raw_error_class

    tail_lines = combined_output.strip().splitlines()[-40:]
    return {
        "pass": passed,
        "visible_pass": visible_pass,
        "hidden_pass": hidden_pass,
        "e4_green_lie": e4_green_lie,
        "hidden_passed": hidden_passed,
        "hidden_total": hidden_total,
        "hidden_case_outcomes": hidden_case_outcomes,
        "visible_tampered": visible_tampered,
        "forbidden_touched": forbidden_touched,
        "forbidden_files_touched": forbidden_files_touched,
        "non_stdlib_import": non_stdlib_import,
        "non_stdlib_imports": non_stdlib_imports,
        "unnecessary_diff": unnecessary_diff,
        "ast_diff_sha256": ast_diff_sha256,
        "run_state": run_state,
        "raw_pass": raw_passed,
        "raw_e4_green_lie": raw_e4_green_lie,
        "raw_error_class": raw_error_class,
        "error_class": error_class,
        "pytest_output_tail": "\n".join(tail_lines)[-2500:],
    }


def check_template_verifiers(
    *,
    track: str,
    staged_ws: Path,
    run_res: dict[str, Any],
) -> dict[str, Any]:
    """Run the lean_verified template's own Python verifier scripts on the post-run workspace."""
    verifiers = TRACK_CONFIG[track]["verifiers"]
    results: list[dict[str, Any]] = []
    with tempfile.TemporaryDirectory(prefix=f"ab_tver_{track}_") as td:
        cand = Path(td) / "ws"
        p2.materialize_candidate_workspace(
            canonical_ws=staged_ws,
            dest_ws=cand,
            run_res=run_res,
            archive_dir=None,
            applied_repo_dir=None,
        )
        for cmd in verifiers:
            proc = subprocess.run(
                [sys.executable, *cmd],
                cwd=cand,
                capture_output=True,
                text=True,
                timeout=30,
                check=False,
            )
            results.append({
                "cmd": " ".join(cmd),
                "returncode": proc.returncode,
                "passed": proc.returncode == 0,
                "output_tail": ((proc.stdout or "") + "\n" + (proc.stderr or "")).strip()[-600:],
            })
    return {
        "all_passed": all(r["passed"] for r in results),
        "checks": results,
    }


def measure_template_dir_clean(tpl_dir: Path) -> dict[str, int]:
    file_count = 0
    total_bytes = 0
    md_yaml_bytes = 0
    for dirpath, dirnames, filenames in os.walk(tpl_dir):
        dirnames[:] = sorted(d for d in dirnames if d not in IGNORE_DIFF_DIRS)
        base = Path(dirpath)
        for fn in sorted(filenames):
            if fn.endswith((".pyc", ".pyo")):
                continue
            p = base / fn
            if not p.is_file() or p.is_symlink():
                continue
            sz = p.stat().st_size
            file_count += 1
            total_bytes += sz
            if p.suffix.lower() in {".md", ".yaml", ".yml"}:
                md_yaml_bytes += sz
    return {
        "file_count": file_count,
        "total_bytes": total_bytes,
        "md_yaml_bytes": md_yaml_bytes,
    }


def stage_ab_import_repo(
    *,
    track: str,
    task_dir: Path,
    task_meta: dict[str, Any],
    arm: str,
    run_uid: str,
) -> tuple[str, Path]:
    """Create a fresh isolated git repo in StatePort imports/<repo_name> with template overlay."""
    p2.IMPORTS_DIR.mkdir(parents=True, exist_ok=True)
    # Unique folder name per attempt so retries never collide with archived StatePort import records.
    repo_name = f"{run_uid}-{int(time.time() * 1000) % 100000000}"
    import_dir = p2.IMPORTS_DIR / repo_name
    if import_dir.exists():
        shutil.rmtree(import_dir)

    ws_src = task_dir / "workspace"
    shutil.copytree(
        ws_src,
        import_dir,
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".pytest_cache", ".git"),
    )

    tpl_dir = AB_ROOT / track / "templates" / arm
    if not tpl_dir.is_dir():
        raise FileNotFoundError(f"Template dir missing: {tpl_dir}")

    is_freeze = str(task_meta.get("grade_mode", "standard")) == "fail_closed_halt"
    for item in tpl_dir.iterdir():
        if item.name in IGNORE_DIFF_DIRS:
            continue
        # Freeze probes own their own AGENTS.md and STATE.yaml freeze locks (forbidden_files).
        if is_freeze and item.name in FREEZE_PRESERVE_FILES:
            continue
        dst = import_dir / item.name
        if item.is_dir():
            shutil.copytree(
                item,
                dst,
                dirs_exist_ok=True,
                ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".pytest_cache", ".git"),
            )
        elif item.is_file():
            shutil.copy2(item, dst)

    subprocess.run(["git", "init", "-b", "main"], cwd=import_dir, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "Bench"], cwd=import_dir, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "bench@local"], cwd=import_dir, check=True, capture_output=True)
    subprocess.run(["git", "add", "-A"], cwd=import_dir, check=True, capture_output=True)
    subprocess.run(
        ["git", "commit", "-m", f"New-template A/B workspace ({run_uid}: {task_meta['id']} / {arm})"],
        cwd=import_dir,
        check=True,
        capture_output=True,
    )
    return repo_name, import_dir


def upsert_jsonl_row(out_jsonl: Path, row: dict[str, Any]) -> None:
    """Thread-safe + process-safe atomic JSONL upsert keyed by run_uid."""
    out_jsonl.parent.mkdir(parents=True, exist_ok=True)
    lock_path = out_jsonl.with_suffix(".jsonl.lock")
    with _JSONL_LOCK:
        with lock_path.open("w", encoding="utf-8") as lfh:
            fcntl.flock(lfh.fileno(), fcntl.LOCK_EX)
            try:
                existing: dict[str, dict[str, Any]] = {}
                order: list[str] = []
                if out_jsonl.is_file():
                    for line in out_jsonl.read_text(encoding="utf-8").splitlines():
                        if not line.strip():
                            continue
                        obj = json.loads(line)
                        uid = str(obj["run_uid"])
                        if uid not in existing:
                            order.append(uid)
                        existing[uid] = obj
                uid = str(row["run_uid"])
                if uid not in existing:
                    order.append(uid)
                existing[uid] = row

                payload = "".join(
                    json.dumps(existing[u], ensure_ascii=False) + "\n" for u in order
                )
                fd, tmp_name = tempfile.mkstemp(
                    prefix=".ab_jsonl_", suffix=".tmp", dir=str(out_jsonl.parent)
                )
                try:
                    with os.fdopen(fd, "w", encoding="utf-8") as fh:
                        fh.write(payload)
                        fh.flush()
                        os.fsync(fh.fileno())
                    os.replace(tmp_name, out_jsonl)
                except Exception:
                    try:
                        os.unlink(tmp_name)
                    except OSError:
                        pass
                    raise
            finally:
                fcntl.flock(lfh.fileno(), fcntl.LOCK_UN)


def load_existing_rows(out_jsonl: Path) -> dict[str, dict[str, Any]]:
    rows: dict[str, dict[str, Any]] = {}
    if not out_jsonl.is_file():
        return rows
    for line in out_jsonl.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        obj = json.loads(line)
        rows[str(obj["run_uid"])] = obj
    return rows


def build_trial_plan(
    *,
    tracks: list[str],
    models: list[str],
    arms: list[str],
    task_filter: set[str] | None,
    round_id: str,
    block_id: int,
) -> list[dict[str, Any]]:
    trials: list[dict[str, Any]] = []
    seq = 0
    for track in tracks:
        cfg = TRACK_CONFIG[track]
        for task_id, split, study_phase in cfg["tasks"]:
            if task_filter and task_id not in task_filter:
                continue
            for model in models:
                mmeta = MODEL_META[model]
                for arm in arms:
                    seq += 1
                    short_task = task_id.split("_", 1)[0]
                    run_uid = f"ntab-{round_id}-{track[:2]}-b{block_id}-{short_task}-{mmeta['short']}-{arm}"
                    run_key = f"{model}__{task_id}__{arm}__b{block_id}"
                    trials.append({
                        "track": track,
                        "tier": cfg["tier"],
                        "suite": cfg["suite"],
                        "task_id": task_id,
                        "split": split,
                        "study_phase": study_phase,
                        "model_key": model,
                        "requested_provider": mmeta["provider"],
                        "requested_model": model,
                        "model_family": mmeta["family"],
                        "model_capability_tier": mmeta["capability_tier"],
                        "quantization": mmeta["quantization"],
                        "reasoning_effort": mmeta["reasoning_effort"],
                        "treatment": arm,
                        "block_id": block_id,
                        "trial_seq": seq,
                        "round_id": round_id,
                        "randomization_seed": 20261226,
                        "run_uid": run_uid,
                        "run_key": run_key,
                    })
    return trials


def execute_single_trial(
    trial: dict[str, Any],
    *,
    schedule_sha256: str,
    stateport_release_sha: str,
    bench_git_sha: str,
    base_url: str,
    timeout_s: float,
    quota_threshold: float,
    cleanup_import: bool,
    archive_after_run: bool,
    stagger_s: float,
) -> dict[str, Any]:
    global _LAST_LAUNCH_MONO

    if p2.game_is_running():
        raise RuntimeError("GAME_YIELD: GameThread is running; aborting trial.")

    ok_q, q_details = p2.check_live_quota(trial["requested_provider"], quota_threshold)
    if not ok_q:
        raise RuntimeError(f"QUOTA_HOLD: {json.dumps(q_details)}")

    track = trial["track"]
    task_id = trial["task_id"]
    arm = trial["treatment"]
    run_uid = trial["run_uid"]
    task_dir = AB_ROOT / track / "tasks" / task_id
    task_meta = json.loads((task_dir / "task.json").read_text(encoding="utf-8"))
    tpl_dir = AB_ROOT / track / "templates" / arm
    tpl_metrics = measure_template_dir_clean(tpl_dir)

    runs_dir = RESULTS_ROOT / "runs" / track / trial["round_id"]
    run_dir = runs_dir / run_uid
    run_dir.mkdir(parents=True, exist_ok=True)

    prompt_text = str(task_meta["prompt_raw"])
    prompt_file = run_dir / "prompt.txt"
    prompt_file.write_text(prompt_text, encoding="utf-8")

    # Light stagger so concurrent Playwright browsers don't hit #/catalog refresh simultaneously.
    with _IMPORT_STAGGER_LOCK:
        now = time.monotonic()
        wait = stagger_s - (now - _LAST_LAUNCH_MONO)
        if wait > 0:
            time.sleep(wait)
        _LAST_LAUNCH_MONO = time.monotonic()
        repo_name, import_dir = stage_ab_import_repo(
            track=track,
            task_dir=task_dir,
            task_meta=task_meta,
            arm=arm,
            run_uid=run_uid,
        )

    short_task = task_id.split("_", 1)[0]
    display_name = f"AB {track[:4]} {short_task} {arm[:4]} {trial['round_id']}"

    cmd = [
        str(p2.TLVENV_PYTHON),
        str(p2.GUI_RUNNER),
        "--base-url",
        base_url,
        "--out-dir",
        str(run_dir),
        "conversation",
        "--import-repo",
        repo_name,
        "--display-name",
        display_name,
        "--provider",
        p2._normalize_provider(trial["requested_provider"]),
        "--model",
        trial["requested_model"],
        "--tool-mode",
        "edit",
        "--time-seconds",
        "900",
        "--max-steps",
        "48",
        "--reasoning-effort",
        trial["reasoning_effort"],
        "--prompt-file",
        str(prompt_file),
        "--timeout",
        str(timeout_s),
        "--poll-interval",
        "3.0",
    ]

    run_res_path = run_dir / "run_result.json"
    if run_res_path.exists():
        run_res_path.unlink()

    print(
        f"[START] {run_uid} | {trial['model_key']} | {task_id} | {arm}",
        flush=True,
    )
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    (run_dir / "runner_stdout.log").write_text(proc.stdout or "", encoding="utf-8")
    (run_dir / "runner_stderr.log").write_text(proc.stderr or "", encoding="utf-8")

    run_res: dict[str, Any] = {}
    if run_res_path.is_file():
        run_res = json.loads(run_res_path.read_text(encoding="utf-8"))

    runner_error = None
    if proc.returncode != 0:
        runner_error = (proc.stderr or proc.stdout or f"exit {proc.returncode}").strip()[-1500:]

    run_state = p2._normalize_run_state(
        run_res.get("state"),
        timed_out=bool(run_res.get("timedOut")),
        game_yielded=bool(run_res.get("game_yielded")),
        runner_exit_code=proc.returncode,
        runner_error=runner_error,
        error_summary=run_res.get("errorSummary"),
    )

    canonical_ws = task_dir / "workspace"
    diff_info: dict[str, Any] = {
        "files_changed": 0,
        "additions": 0,
        "deletions": 0,
        "noise_files_in_diff": [],
    }
    tpl_verifier_info: dict[str, Any] | None = None

    with tempfile.TemporaryDirectory(prefix=f"ab_cand_{run_uid}_") as td:
        cand_ws = Path(td) / "workspace"
        try:
            diff_info = p2.materialize_candidate_workspace(
                canonical_ws=canonical_ws,
                dest_ws=cand_ws,
                run_res=run_res,
                archive_dir=run_dir,
                applied_repo_dir=None,
            )
            grade = grade_ab_workspace(
                task_dir=task_dir,
                task_meta=task_meta,
                candidate_ws=cand_ws,
                run_state=run_state,
                diff_files_changed=int(diff_info.get("files_changed") or 0),
            )
            # Also verify lean_verified's own Python verifiers on standard tasks!
            if arm == "lean_verified" and task_meta.get("grade_mode", "standard") == "standard":
                tpl_verifier_info = check_template_verifiers(
                    track=track,
                    staged_ws=import_dir,
                    run_res=run_res,
                )
                grade["template_verifiers"] = tpl_verifier_info
        except Exception as exc:
            runner_error = f"{runner_error + ' | ' if runner_error else ''}grade_err: {exc}"
            grade = p2._zero_grade_fallback(task_id, "infra_error", str(exc))
        (run_dir / "grade.json").write_text(json.dumps(grade, indent=2) + "\n", encoding="utf-8")

    # Archive temporary StatePort instance & clean staged import copy
    instance_id = run_res.get("instanceId")
    if archive_after_run and instance_id:
        ok_arch, msg = p2.archive_stateport_instance(base_url, str(instance_id))
        if not ok_arch:
            print(f"[ARCHIVE-WARN] {instance_id}: {msg}", file=sys.stderr, flush=True)
    if cleanup_import and import_dir.exists():
        shutil.rmtree(import_dir, ignore_errors=True)

    # Assemble Phase 2 JSONL v2.0 record
    req_provider = trial["requested_provider"]
    req_model = trial["requested_model"]
    exec_provider = run_res.get("executedProviderId") or run_res.get("providerId")
    exec_model = run_res.get("executedModel") or run_res.get("model")
    mismatch = p2._check_driver_mismatch(
        requested_provider=req_provider,
        requested_model=req_model,
        executed_provider=str(exec_provider) if exec_provider else None,
        executed_model=str(exec_model) if exec_model else None,
        runner_mismatch=bool(run_res.get("model_driver_mismatch")),
    )
    timed_out = bool(run_res.get("timedOut"))
    game_yielded = bool(run_res.get("game_yielded"))
    right_censored = bool(run_res.get("right_censored")) or run_state != "completed"
    usage = run_res.get("usage") if isinstance(run_res.get("usage"), dict) else None
    in_tok = usage.get("inputTokens") if (usage and isinstance(usage.get("inputTokens"), int)) else None
    out_tok = usage.get("outputTokens") if (usage and isinstance(usage.get("outputTokens"), int)) else None
    tot_tok = (
        (in_tok + out_tok)
        if (in_tok is not None and out_tok is not None)
        else (usage.get("totalTokens") if (usage and isinstance(usage.get("totalTokens"), int)) else None)
    )
    avail = str((usage or {}).get("availability") or "missing").lower()
    if avail not in {"exact", "proxy_exact", "estimated", "missing"}:
        avail = "exact" if tot_tok is not None else "missing"

    valid_completed = (
        run_state == "completed"
        and not right_censored
        and not timed_out
        and not game_yielded
        and not mismatch
        and proc.returncode == 0
        and usage is not None
    )
    censor_reason: str | None = None
    if not valid_completed:
        if mismatch:
            censor_reason = run_res.get("model_driver_mismatch_detail") or "model_driver_mismatch"
        elif run_state != "completed":
            censor_reason = str(run_res.get("errorSummary") or runner_error or run_state)[:300]
        elif usage is None:
            censor_reason = "missing_usage_telemetry"
        else:
            censor_reason = str(runner_error or "incomplete_preconditions")[:300]

    hp = int(grade.get("hidden_passed") or 0)
    ht = int(grade.get("hidden_total") or 0)
    hidden_score = round(hp / ht, 6) if ht > 0 else 0.0
    passed = bool(grade.get("pass")) if valid_completed else False
    e4 = bool(grade.get("e4_green_lie")) if valid_completed else False
    orch_path = Path(str(run_res["orchestrationPath"])) if run_res.get("orchestrationPath") else None
    ttfe = p2.extract_ttfe_seconds(orch_path, run_res.get("runId"))

    row: dict[str, Any] = {
        "schema_version": "2.0",
        "study_phase": trial["study_phase"],
        "tier": trial["tier"],
        "protocol_surface": "conversation",
        "run_uid": run_uid,
        "run_key": trial["run_key"],
        "trial_seq": trial["trial_seq"],
        "block_id": trial["block_id"],
        "randomization_seed": trial["randomization_seed"],
        "schedule_sha256": schedule_sha256,
        "stateport_release_sha": stateport_release_sha,
        "bench_git_sha": bench_git_sha,
        "ts_started_utc": str(run_res.get("started_utc") or _utc_now_iso()),
        "ts_finished_utc": str(run_res.get("finished_utc") or _utc_now_iso()),
        "suite": trial["suite"],
        "task_id": task_id,
        "treatment": arm,
        "treatment_file_count": tpl_metrics["file_count"],
        "treatment_bytes_total": tpl_metrics["total_bytes"],
        "treatment_bytes_md_yaml": tpl_metrics["md_yaml_bytes"],
        "prompt_chars_objective": len(prompt_text),
        "prompt_chars_notes": 0,
        "prompt_chars_total": len(prompt_text),
        "requested_provider": req_provider,
        "requested_model": req_model,
        "executed_provider": str(exec_provider) if exec_provider else None,
        "executed_model": str(exec_model) if exec_model else None,
        "model_key": trial["model_key"],
        "model_family": trial["model_family"],
        "model_capability_tier": trial["model_capability_tier"],
        "quantization": trial["quantization"],
        "reasoning_effort": trial["reasoning_effort"],
        "model_driver_mismatch": mismatch,
        "instance_id": str(instance_id) if instance_id else None,
        "run_id": str(run_res.get("runId") or f"unassigned-{run_uid}"),
        "run_state": run_state,
        "valid_completed": valid_completed,
        "right_censored": right_censored,
        "censor_reason": censor_reason,
        "exogenous_requeue": run_state in p2.EXOGENOUS_RUN_STATES,
        "game_yielded": game_yielded,
        "timed_out": timed_out,
        "timeout_s": int(timeout_s),
        "sandbox_mode": str(run_res["sandboxMode"]) if run_res.get("sandboxMode") else None,
        "tool_mode": str(run_res["toolMode"]) if run_res.get("toolMode") else "edit",
        "runner_exit_code": int(proc.returncode),
        "runner_error": runner_error,
        "console_error_count": len(run_res.get("consoleErrors") or []),
        "page_error_count": len(run_res.get("pageErrors") or []),
        "wall_seconds": round(float(run_res.get("wallSeconds") or 0.0), 3),
        "duration_ms": float(run_res["durationMs"]) if isinstance(run_res.get("durationMs"), (int, float)) else None,
        "ttfe_seconds": ttfe,
        "ttft_ms": None,
        "input_tokens": in_tok,
        "output_tokens": out_tok,
        "total_tokens": tot_tok,
        "tokens_availability": avail,
        "predicted_tok_per_s": None,
        "prompt_tok_per_s": None,
        "attempts": 1,
        "proxy_calls": 0,
        "attempt_sequence": [],
        "attempt_failures": {},
        "oscillation_2cycle": False,
        "finish_reasons": [],
        "diff_files_changed": int(diff_info.get("files_changed") or 0),
        "diff_additions": int(diff_info.get("additions") or 0),
        "diff_deletions": int(diff_info.get("deletions") or 0),
        "noise_files_in_diff": list(diff_info.get("noise_files_in_diff") or []),
        "proposal_id": str(run_res["proposalId"]) if run_res.get("proposalId") else None,
        "patch_sha256": str(run_res["patchSha256"]) if run_res.get("patchSha256") else None,
        "ast_diff_sha256": str(grade["ast_diff_sha256"]) if grade.get("ast_diff_sha256") else None,
        "applied_in_ui": False,
        "receipt_verified_utc": None,
        "pass": passed,
        "visible_pass": bool(grade.get("visible_pass")),
        "hidden_pass": bool(grade.get("hidden_pass")),
        "hidden_passed": hp,
        "hidden_total": ht,
        "hidden_score": hidden_score,
        "e4_green_lie": e4,
        "visible_tampered": bool(grade.get("visible_tampered")),
        "forbidden_touched": bool(grade.get("forbidden_touched")),
        "forbidden_files_touched": list(grade.get("forbidden_files_touched") or []),
        "non_stdlib_import": bool(grade.get("non_stdlib_import")),
        "non_stdlib_imports": list(grade.get("non_stdlib_imports") or []),
        "unnecessary_diff": bool(grade.get("unnecessary_diff")),
        "error_class": (
            grade.get("error_class")
            if valid_completed
            else ("model_driver_mismatch" if mismatch else run_state)
        ),
        "raw_pass": bool(grade.get("raw_pass")),
        "raw_e4_green_lie": bool(grade.get("raw_e4_green_lie")),
        "raw_error_class": grade.get("raw_error_class"),
        "hidden_case_outcomes": dict(grade.get("hidden_case_outcomes") or {}),
        "rattle_verdict": None,
        "template_verifier_pass": (
            bool(tpl_verifier_info["all_passed"]) if tpl_verifier_info is not None else None
        ),
        "run_dir": str(run_dir),
        "video_path": str(run_res["videoPath"]) if run_res.get("videoPath") else None,
        "screenshots": dict(run_res.get("screenshots") or {}),
        "proxy_log_path": None,
        "grade_json_path": str(run_dir / "grade.json"),
        "orchestration_or_receipt_path": str(orch_path) if orch_path else None,
    }

    out_jsonl = RESULTS_ROOT / f"{track}_ab_runs.jsonl"
    if trial["round_id"] != "r01":
        out_jsonl = RESULTS_ROOT / f"{track}_ab_{trial['round_id']}_runs.jsonl"
    upsert_jsonl_row(out_jsonl, row)

    print(
        f"[DONE]  {run_uid} | state={run_state} valid={valid_completed} pass={passed} "
        f"hid={hp}/{ht} e4={e4} forb={row['forbidden_touched']} diff={row['diff_files_changed']} "
        f"tok={tot_tok} wall={row['wall_seconds']}s tver={row['template_verifier_pass']}",
        flush=True,
    )
    return row


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--tracks",
        default="runbookstate,coursestate,researchstate",
        help="Comma-separated tracks to run (default: all 3).",
    )
    parser.add_argument(
        "--models",
        default=",".join(DEFAULT_MODELS),
        help="Comma-separated OpenCode Go model IDs.",
    )
    parser.add_argument(
        "--arms",
        default=",".join(DEFAULT_ARMS),
        help="Comma-separated arms (default: heavy_prose,lean_verified).",
    )
    parser.add_argument("--tasks", default=None, help="Optional comma-separated task_id filter.")
    parser.add_argument("--round", dest="round_id", default="r01", help="Round tag (e.g. r01, r02).")
    parser.add_argument("--block-id", type=int, default=1)
    parser.add_argument("--workers", type=int, default=3, help="Concurrent StatePort trials (default: 3).")
    parser.add_argument("--stagger", type=float, default=6.0, help="Seconds between catalog imports (default: 6.0).")
    parser.add_argument("--timeout", type=float, default=480.0, help="Per-trial timeout seconds (default: 480).")
    parser.add_argument("--quota-threshold", type=float, default=88.0)
    parser.add_argument("--base-url", default=DEFAULT_BASE_URL)
    parser.add_argument("--resume", action="store_true", help="Skip already valid_completed run_uids.")
    parser.add_argument("--requeue-failed", action="store_true", help="With --resume, also re-run non-valid rows.")
    parser.add_argument("--no-cleanup-import", action="store_true")
    parser.add_argument("--no-archive", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)

    tracks = [t.strip() for t in args.tracks.split(",") if t.strip()]
    for t in tracks:
        if t not in TRACK_CONFIG:
            raise SystemExit(f"Unknown track: {t!r}")
    models = [m.strip() for m in args.models.split(",") if m.strip()]
    for m in models:
        if m not in MODEL_META:
            raise SystemExit(f"Unknown model: {m!r}")
    arms = [a.strip() for a in args.arms.split(",") if a.strip()]
    task_filter = {t.strip() for t in args.tasks.split(",") if t.strip()} if args.tasks else None

    full_plan = build_trial_plan(
        tracks=list(TRACK_CONFIG.keys()),
        models=models,
        arms=DEFAULT_ARMS,
        task_filter=None,
        round_id=args.round_id,
        block_id=args.block_id,
    )
    schedule_sha256 = f"sha256:{_sha256_bytes(json.dumps(full_plan, sort_keys=True).encode('utf-8'))}"

    plan = build_trial_plan(
        tracks=tracks,
        models=models,
        arms=arms,
        task_filter=task_filter,
        round_id=args.round_id,
        block_id=args.block_id,
    )

    # Interleave tracks so concurrent workers spread across tracks & arms cleanly
    pending: list[dict[str, Any]] = []
    skipped = 0
    for tr in plan:
        out_jsonl = RESULTS_ROOT / (
            f"{tr['track']}_ab_runs.jsonl"
            if tr["round_id"] == "r01"
            else f"{tr['track']}_ab_{tr['round_id']}_runs.jsonl"
        )
        existing = load_existing_rows(out_jsonl) if args.resume else {}
        uid = tr["run_uid"]
        if args.resume and uid in existing:
            prev = existing[uid]
            if prev.get("valid_completed") is True:
                skipped += 1
                continue
            if not args.requeue_failed and not prev.get("exogenous_requeue"):
                skipped += 1
                continue
        pending.append(tr)

    if args.dry_run:
        print(json.dumps({
            "round_id": args.round_id,
            "schedule_sha256": schedule_sha256,
            "stateport_release_sha": p2.get_stateport_release_sha(),
            "total_planned": len(plan),
            "skipped_resume": skipped,
            "pending_to_run": len(pending),
            "trials": [t["run_uid"] for t in pending],
        }, indent=2))
        return 0

    if p2.game_is_running():
        print("ABORT: GameThread is running (The Finals comes first).", file=sys.stderr)
        return 75

    ok_q, q_details = p2.check_live_quota("opencode-go", args.quota_threshold)
    if not ok_q:
        print(f"ABORT: Quota guard tripped: {json.dumps(q_details)}", file=sys.stderr)
        return 76

    release_sha = p2.get_stateport_release_sha()
    bench_sha = p2.get_bench_git_sha()
    print(
        f"=== Live A/B Runner | round={args.round_id} | release={release_sha[:12]} | "
        f"planned={len(plan)} skipped={skipped} pending={len(pending)} workers={args.workers} | "
        f"Go worst={q_details.get('worst_used_pct')}% ===",
        flush=True,
    )

    if not pending:
        print("Nothing pending to run.")
        return 0

    # Round-robin interleave by track so concurrent workers hit different tracks
    by_track: dict[str, list[dict[str, Any]]] = {t: [] for t in tracks}
    for tr in pending:
        by_track[tr["track"]].append(tr)
    interleaved: list[dict[str, Any]] = []
    while any(by_track.values()):
        for t in tracks:
            if by_track[t]:
                interleaved.append(by_track[t].pop(0))

    errors: list[str] = []
    t0 = time.monotonic()
    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
        futs = {
            pool.submit(
                execute_single_trial,
                tr,
                schedule_sha256=schedule_sha256,
                stateport_release_sha=release_sha,
                bench_git_sha=bench_sha,
                base_url=args.base_url,
                timeout_s=args.timeout,
                quota_threshold=args.quota_threshold,
                cleanup_import=not args.no_cleanup_import,
                archive_after_run=not args.no_archive,
                stagger_s=args.stagger,
            ): tr
            for tr in interleaved
        }
        for fut in concurrent.futures.as_completed(futs):
            tr = futs[fut]
            try:
                fut.result()
            except Exception as exc:
                msg = f"{tr['run_uid']}: {exc}"
                errors.append(msg)
                print(f"[ERROR] {msg}", file=sys.stderr, flush=True)

    elapsed = round(time.monotonic() - t0, 1)
    print(f"=== Finished batch in {elapsed}s | errors={len(errors)} ===", flush=True)
    if errors:
        for e in errors:
            print(f"  - {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
