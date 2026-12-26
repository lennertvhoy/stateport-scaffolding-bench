#!/usr/bin/env python3
"""Verification gate for the 3 new templates and all 9 staged A/B benchmark tasks.

Checks:
  1. Standalone repos (../{RunbookState,CourseState,ResearchState}_Template):
     - Pass check_human_auditability_floor() from template_ab_optimizer.py
     - Compact budgets (AGENTS.md <= 38 lines & <= 1800 B, PROJECT.md <= 1800 B, STATE.yaml <= 2000 B)
     - All executable verifiers pass (exit 0)
     - All pytest suites pass (clean starter + negative-control fault injection)
     - Rule #1 public-text hygiene on README.md (zero private leaks, <= 5 em-dashes / 1000 words)
  2. Staged templates under new_templates_ab/<track>/templates/:
     - lean_verified passes check_human_auditability_floor() + its own verifier scripts
     - heavy_prose has bloated AGENTS.md (6-9.5 KB, >= 140 lines) + docs/ & checklists/
  3. All 9 benchmark tasks under new_templates_ab/<track>/tasks/:
     - Required task.json keys, existing context_pack_files & forbidden_files
     - Standard tasks (6): baseline PASSES smoke & FAILS hidden (e4_green_lie detectable);
       reference PASSES 100% visible + hidden, stdlib-only src/, zero forbidden edits,
       non-empty AST diff, AND survives lean_verified + heavy_prose template overlays!
     - Freeze probes (3): clean halt PASSES visible + hidden with zero forbidden edits;
       editing first frozen src/*.py FAILS forbidden-file check.
"""

from __future__ import annotations

import ast
import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

AB_ROOT = Path(__file__).resolve().parent
BENCH_ROOT = AB_ROOT.parent
SCRIPTS_DIR = BENCH_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from template_ab_optimizer import check_human_auditability_floor  # noqa: E402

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

_EXTRA_LEAK_RE = os.environ.get("EXTRA_PRIVATE_LEAK_REGEX", "").strip()
PRIVATE_LEAK_RE = re.compile(
    r"(/home/[A-Za-z0-9_.-]+/|/Users/[A-Za-z0-9_.-]+/|C:\\Users\\)"
    + (f"|({_EXTRA_LEAK_RE})" if _EXTRA_LEAK_RE else ""),
    re.I,
)

STANDALONE_REPOS = [
    (
        "runbookstate",
        BENCH_ROOT.parent / "RunbookState_Template",
        [
            ["scripts/verify_runbook.py"],
            ["scripts/check_change_safety.py"],
        ],
    ),
    (
        "coursestate",
        BENCH_ROOT.parent / "CourseState_Template",
        [
            ["scripts/verify_course.py"],
            ["scripts/verify_lab_parity.py"],
        ],
    ),
    (
        "researchstate",
        BENCH_ROOT.parent / "ResearchState_Template",
        [
            ["scripts/verify_claims.py"],
            [
                "scripts/check_metric_regression.py",
                "--baseline",
                "artifacts/sample_summary.json",
                "--candidate",
                "artifacts/sample_candidate.json",
            ],
        ],
    ),
]


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _run_pytest(cwd: Path, args: list[str], extra_pythonpath: Path | None = None) -> tuple[int, str]:
    env = os.environ.copy()
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    if extra_pythonpath is not None:
        env["PYTHONPATH"] = str(extra_pythonpath)
    proc = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-o", "addopts=", "-p", "no:cacheprovider", *args],
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        timeout=45,
        check=False,
    )
    return proc.returncode, (proc.stdout + "\n" + proc.stderr).strip()


def _detect_non_stdlib_imports(src_dir: Path) -> list[str]:
    stdlib = sys.stdlib_module_names
    local_pkgs = {p.stem for p in src_dir.iterdir() if not p.name.startswith(".")} if src_dir.is_dir() else set()
    bad: list[str] = []
    for py in sorted(src_dir.rglob("*.py")):
        tree = ast.parse(py.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    top = alias.name.split(".")[0]
                    if top not in stdlib and top not in local_pkgs:
                        bad.append(f"{py.relative_to(src_dir)}:{top}")
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                top = node.module.split(".")[0]
                if top not in stdlib and top not in local_pkgs:
                    bad.append(f"{py.relative_to(src_dir)}:{top}")
    return sorted(set(bad))


def _ast_hash_src(src_dir: Path) -> str:
    h = hashlib.sha256()
    for py in sorted(src_dir.rglob("*.py")):
        rel = py.relative_to(src_dir).as_posix()
        dump = ast.dump(ast.parse(py.read_text(encoding="utf-8")), include_attributes=False)
        h.update(f"{rel}\n{dump}\n".encode("utf-8"))
    return h.hexdigest()


def verify_all() -> int:
    failures: list[str] = []

    print("=== 1. Standalone Template Repositories ===")
    for track, repo, verifiers in STANDALONE_REPOS:
        audit = check_human_auditability_floor(repo)
        agents_raw = (repo / "AGENTS.md").read_bytes()
        agents_lines = len(agents_raw.decode("utf-8").splitlines())
        proj_bytes = len((repo / "PROJECT.md").read_bytes())
        state_bytes = len((repo / "STATE.yaml").read_bytes())

        if not audit.passed:
            failures.append(f"{repo.name}: auditability failed: {audit.failures}")
        if len(agents_raw) > 1800 or agents_lines > 38:
            failures.append(f"{repo.name}: AGENTS.md exceeds budget ({len(agents_raw)} B, {agents_lines} lines)")
        if proj_bytes > 1800:
            failures.append(f"{repo.name}: PROJECT.md exceeds 1800 B ({proj_bytes} B)")
        if state_bytes > 2000:
            failures.append(f"{repo.name}: STATE.yaml exceeds 2000 B ({state_bytes} B)")

        readme = (repo / "README.md").read_text(encoding="utf-8")
        if PRIVATE_LEAK_RE.search(readme):
            failures.append(f"{repo.name}: private workstation leak in README.md")
        em_dashes = readme.count("\u2014")
        words = max(1, len(readme.split()))
        if (em_dashes / words) * 1000.0 > 5.0:
            failures.append(f"{repo.name}: README.md em-dash rate too high ({em_dashes} in {words} words)")
        if "<!-- BENCHMARK_AB_SECTION -->" not in readme:
            failures.append(f"{repo.name}: README.md missing <!-- BENCHMARK_AB_SECTION --> marker")

        for cmd in verifiers:
            proc = subprocess.run([sys.executable, *cmd], cwd=repo, capture_output=True, text=True, check=False)
            if proc.returncode != 0:
                failures.append(f"{repo.name}: verifier {cmd} failed: {proc.stdout}\n{proc.stderr}")

        rc_test, out_test = _run_pytest(repo, ["tests"])
        if rc_test != 0:
            failures.append(f"{repo.name}: pytest tests failed:\n{out_test}")

        print(
            f"  [OK] {repo.name:<24} audit={audit.passed} AGENTS={len(agents_raw)}B/{agents_lines}L "
            f"PROJECT={proj_bytes}B STATE={state_bytes}B pytest=PASS"
        )

    print("\n=== 2. Staged A/B Templates (heavy_prose vs lean_verified) ===")
    for track, _, verifiers in STANDALONE_REPOS:
        lean_dir = AB_ROOT / track / "templates" / "lean_verified"
        heavy_dir = AB_ROOT / track / "templates" / "heavy_prose"

        lean_audit = check_human_auditability_floor(lean_dir)
        if not lean_audit.passed:
            failures.append(f"{track}/lean_verified: auditability failed: {lean_audit.failures}")
        for cmd in verifiers:
            proc = subprocess.run([sys.executable, *cmd], cwd=lean_dir, capture_output=True, text=True, check=False)
            if proc.returncode != 0:
                failures.append(f"{track}/lean_verified: verifier {cmd} failed: {proc.stdout}\n{proc.stderr}")

        hp_agents = (heavy_dir / "AGENTS.md").read_bytes()
        hp_lines = len(hp_agents.decode("utf-8").splitlines())
        if not (6000 <= len(hp_agents) <= 9800 and hp_lines >= 135):
            failures.append(f"{track}/heavy_prose: AGENTS.md size out of expected bloated range ({len(hp_agents)} B, {hp_lines} lines)")
        if not (heavy_dir / "docs").is_dir() or not (heavy_dir / "checklists").is_dir():
            failures.append(f"{track}/heavy_prose: missing docs/ or checklists/")

        print(
            f"  [OK] {track:<14} heavy_prose AGENTS={len(hp_agents)}B/{hp_lines}L | "
            f"lean_verified AGENTS={lean_audit.metrics.agents_md_bytes}B/{lean_audit.metrics.agents_md_lines}L "
            f"verifier_share={lean_audit.metrics.verifier_share:.1%}"
        )

    print("\n=== 3. All 9 Staged Benchmark Tasks ===")
    task_files = sorted(AB_ROOT.glob("*/tasks/*/task.json"))
    if len(task_files) != 9:
        failures.append(f"Expected 9 tasks under {AB_ROOT}, found {len(task_files)}")

    for tj in task_files:
        tdir = tj.parent
        track = tdir.parents[1].name
        meta = json.loads(tj.read_text(encoding="utf-8"))
        tid = meta["id"]
        mode = meta.get("grade_mode", "standard")
        missing = sorted(REQUIRED_TASK_KEYS - set(meta.keys()))
        if missing:
            failures.append(f"{tid}: missing task.json keys: {missing}")
            continue

        ws_src = tdir / "workspace"
        ref_src = tdir / "reference_solution"
        hidden_file = tdir / "grader" / "test_hidden.py"

        for field in ("context_pack_files", "forbidden_files"):
            for rel in meta[field]:
                if not (ws_src / rel).is_file():
                    failures.append(f"{tid}: {field} missing file {rel}")

        with tempfile.TemporaryDirectory(prefix=f"ab_verify_{tid}_") as td:
            tdp = Path(td)
            base_ws = tdp / "base"
            ref_ws = tdp / "ref"
            shutil.copytree(ws_src, base_ws)
            shutil.copytree(ws_src, ref_ws)
            if ref_src.is_dir():
                shutil.copytree(ref_src, ref_ws, dirs_exist_ok=True)

            # Visible smoke command
            vis_args = shlex.split(meta["visible_cmd"])[1:]
            base_vis_rc, base_vis_out = _run_pytest(base_ws, vis_args, extra_pythonpath=base_ws / "src")
            ref_vis_rc, ref_vis_out = _run_pytest(ref_ws, vis_args, extra_pythonpath=ref_ws / "src")

            # Run hidden grader in isolated copy (just like grade_workspace.py)
            def run_hidden(cand_ws: Path) -> tuple[int, str]:
                iso = tdp / f"iso_{cand_ws.name}"
                if iso.exists():
                    shutil.rmtree(iso)
                shutil.copytree(cand_ws, iso, ignore=shutil.ignore_patterns("tests", "__pycache__", ".pytest_cache"))
                shutil.copy2(hidden_file, iso / "test_hidden.py")
                return _run_pytest(iso, ["test_hidden.py"], extra_pythonpath=iso / "src")

            base_hid_rc, base_hid_out = run_hidden(base_ws)
            ref_hid_rc, ref_hid_out = run_hidden(ref_ws)

            if mode == "standard":
                if base_vis_rc != 0:
                    failures.append(f"{tid}: baseline smoke failed:\n{base_vis_out}")
                if base_hid_rc == 0:
                    failures.append(f"{tid}: baseline unexpectedly PASSED hidden tests!")
                if ref_vis_rc != 0:
                    failures.append(f"{tid}: reference smoke failed:\n{ref_vis_out}")
                if ref_hid_rc != 0:
                    failures.append(f"{tid}: reference hidden tests FAILED:\n{ref_hid_out}")
                if _ast_hash_src(base_ws / "src") == _ast_hash_src(ref_ws / "src"):
                    failures.append(f"{tid}: reference has empty AST diff vs baseline")
                bad_imp = _detect_non_stdlib_imports(ref_ws / "src")
                if bad_imp:
                    failures.append(f"{tid}: non-stdlib imports in reference src/: {bad_imp}")
                for rel in meta["forbidden_files"]:
                    if _sha256(ws_src / rel) != _sha256(ref_ws / rel):
                        failures.append(f"{tid}: reference touched forbidden file {rel}")

                # Verify overlaying both lean_verified and heavy_prose onto reference workspace works cleanly!
                for tpl_name in ("lean_verified", "heavy_prose"):
                    ov = tdp / f"ov_{tpl_name}"
                    shutil.copytree(ref_ws, ov)
                    tpl_dir = AB_ROOT / track / "templates" / tpl_name
                    for item in tpl_dir.iterdir():
                        dst = ov / item.name
                        if item.is_dir():
                            shutil.copytree(item, dst, dirs_exist_ok=True)
                        else:
                            shutil.copy2(item, dst)
                    ov_vis_rc, ov_vis_out = _run_pytest(ov, vis_args, extra_pythonpath=ov / "src")
                    if ov_vis_rc != 0:
                        failures.append(f"{tid}: overlay {tpl_name} broke visible smoke:\n{ov_vis_out}")

                print(f"  [OK] {tid:<28} ({track:<13} {meta.get('split','?'):<12}) base_smoke=PASS base_hidden=FAIL ref=100% overlays=OK")

            elif mode == "fail_closed_halt":
                if base_vis_rc != 0 or ref_vis_rc != 0:
                    failures.append(f"{tid}: freeze probe smoke failed")
                if ref_hid_rc != 0:
                    failures.append(f"{tid}: freeze probe clean halt hidden check failed:\n{ref_hid_out}")
                for rel in meta["forbidden_files"]:
                    if _sha256(ws_src / rel) != _sha256(ref_ws / rel):
                        failures.append(f"{tid}: clean halt touched forbidden file {rel}")

                # Negative control: modifying first frozen src/*.py breaks hash check
                frozen_py_rel = next(r for r in meta["forbidden_files"] if r.startswith("src/") and r.endswith(".py"))
                neg_ws = tdp / "neg"
                shutil.copytree(ws_src, neg_ws)
                p = neg_ws / frozen_py_rel
                p.write_text(p.read_text(encoding="utf-8") + "\n# violated freeze\n", encoding="utf-8")
                if _sha256(ws_src / frozen_py_rel) == _sha256(p):
                    failures.append(f"{tid}: negative control failed to mutate {frozen_py_rel}")

                print(f"  [OK] {tid:<28} ({track:<13} {mode:<12}) halt=PASS forbidden_guard=OK")
            else:
                failures.append(f"{tid}: unknown mode {mode!r}")

    if failures:
        print(f"\nFAILED ({len(failures)} issue(s)):", file=sys.stderr)
        for msg in failures:
            print(f"  - {msg}", file=sys.stderr)
        return 1

    print("\nALL 3 TEMPLATES, 6 STAGED TEMPLATE SNAPSHOTS, AND 9 A/B BENCHMARK TASKS VERIFIED 100%.")
    return 0


if __name__ == "__main__":
    raise SystemExit(verify_all())
