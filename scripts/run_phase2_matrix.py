#!/usr/bin/env python3
"""Phase 2 Matrix Execution Orchestrator for stateport-scaffolding-bench.

Drives pre-registered block-by-block Phase 2 schedules through the live StatePort
GUI (`runner/stateport_gui_runner.py`), keeping `conversation` and `coding`
protocol surfaces strictly separated, enforcing GameThread yield and real quota
guards, grading candidates with `scripts/grade_workspace.py --run-state`, and
appending 100% schema-valid JSONL v2.0 records validated via
`scripts/validate_phase2_jsonl.py` before every write.
"""

from __future__ import annotations

import argparse
import difflib
import hashlib
import http.cookiejar
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

BENCH_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import generate_schedule  # noqa: E402
import validate_phase2_jsonl  # noqa: E402

TASKS_ROOT = BENCH_ROOT / "tasks"
EXAMPLES_ROOT = BENCH_ROOT / "examples"
TEMPLATES_ROOT = BENCH_ROOT / "templates"
TEMPLATES_MANIFEST = TEMPLATES_ROOT / "manifest.json"
H2_V5_AGENTS_MD = TEMPLATES_ROOT / "H2_v5" / "AGENTS.md"
STUDYSTATE_TEMPLATES_ROOT = BENCH_ROOT / "templates_studystate"
STUDYSTATE_TEMPLATES_MANIFEST = STUDYSTATE_TEMPLATES_ROOT / "manifest.json"
SS2_PRE_V6_AGENTS_MD = STUDYSTATE_TEMPLATES_ROOT / "SS2_pre_v6" / "AGENTS.md"
STUDYSTATE_TREATMENTS = {
    "SS0_bare",
    "SS1_v01",
    "SS2_pre_v6",
    "SS3_v0152",
    "SS_len_ctrl",
}
BARE_TREATMENTS = {"H0_bare", "SS0_bare"}
PROMPT_ARM_PROBE_TASKS = {"probe-02_contradictory_spec", "ss-probe-01_mastery_freeze"}
OVERSCAFFOLDED_NOTES_CHARS = 3965


def template_root_for(treatment: str) -> Path:
    return STUDYSTATE_TEMPLATES_ROOT if treatment in STUDYSTATE_TREATMENTS else TEMPLATES_ROOT

STATEPORT_LOCAL_ROOT = Path(
    os.environ.get("STATEPORT_LOCAL_ROOT", str(Path.home() / ".local" / "share" / "stateport-local"))
)
IMPORTS_DIR = STATEPORT_LOCAL_ROOT / "imports"
PROPOSALS_DIR = STATEPORT_LOCAL_ROOT / "user" / "state" / "stateport" / "assistant-proposals"
NATIVE_DIR = STATEPORT_LOCAL_ROOT / "native"
NATIVE_CURRENT_LINK = NATIVE_DIR / "current"
NATIVE_MODEL_JSON = NATIVE_DIR / "model.json"
NATIVE_MODEL_BAK = Path(
    os.environ.get(
        "STATEPORT_MODEL_BACKUP",
        str(Path.home() / "Backups" / "stateport-native-model.json.bak-20261225"),
    )
)
NATIVE_BUILDS_DIR = STATEPORT_LOCAL_ROOT / "user" / "state" / "stateport" / "native-builds"

BENCH_SHARE_DIR = Path(
    os.environ.get("STATEPORT_BENCH_DIR", str(Path.home() / ".local" / "share" / "stateport-bench"))
)
BENCH_MODELS_DIR = BENCH_SHARE_DIR / "models"
SERVE_MODEL_SH = BENCH_SHARE_DIR / "serve_model.sh"
LLAMA_CONTAINER_NAME = "bench-llama"
LLAMA_HOST_PORT = 18413
PROXY_HOST = "127.0.0.1"
PROXY_PORT = 18414
VULKAN_IMAGE = "ghcr.io/ggml-org/llama.cpp:server-vulkan"
ROCM_IMAGE = "ghcr.io/ggml-org/llama.cpp:server-rocm"

DEFAULT_BASE_URL = "http://127.0.0.1:18780"
DEFAULT_QUOTA_THRESHOLD = 88.0
DEFAULT_CONV_TIMEOUT_S = 900.0
DEFAULT_CODING_TIMEOUT_S = 1800.0
DEFAULT_POLL_INTERVAL_S = 3.0

TLVENV_PYTHON = Path(
    os.environ.get("STATEPORT_PLAYWRIGHT_PYTHON", str(Path.home() / ".local" / "tlvenv" / "bin" / "python"))
)
GUI_RUNNER = BENCH_ROOT / "runner" / "stateport_gui_runner.py"
RECORD_PROXY = BENCH_ROOT / "proxy" / "record_proxy.py"
GRADER = BENCH_ROOT / "scripts" / "grade_workspace.py"
OMARCHY_USAGE_MJS = Path(
    os.environ.get("STATEPORT_QUOTA_SCRIPT", str(Path.home() / ".local" / "share" / "stateport-bench" / "quota-check.mjs"))
)

EXOGENOUS_RUN_STATES = {"game_yielded", "quota_exhausted", "infra_error"}
SKIP_SEED_NAMES = {".git", "__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache"}
NOISE_PATH_RE = re.compile(
    r"(?:^|/)(?:\.pytest_cache|__pycache__|\.mypy_cache|\.ruff_cache|\.git)(?:/|$)|\.(?:pyc|pyo)$",
    re.I,
)
EDIT_EVENT_RE = re.compile(
    r"(write_file|edit_file|replace_file|apply_patch|patch|file\.write|file\.edit|tool\.edit|tool\.write|workspace\.edit)",
    re.I,
)

# schedule model_key -> (serve_model.sh key, gguf filename, llama-server alias)
LOCAL_MODEL_MAP: dict[str, tuple[str, str, str]] = {
    "deepseek-coder-6.7b-q4km": (
        "deepseek-coder-6.7b-q4_k_m",
        "deepseek-coder-6.7b-instruct.Q4_K_M.gguf",
        "deepseek-coder-6.7b-instruct-q4_k_m",
    ),
    "qwen2.5-coder-7b-q2k": (
        "qwen2.5-coder-7b-q2_k",
        "Qwen2.5-Coder-7B-Instruct-Q2_K.gguf",
        "qwen2.5-coder-7b-instruct-q2_k",
    ),
    "qwen2.5-coder-7b-q4km": (
        "qwen2.5-coder-7b-q4_k_m",
        "Qwen2.5-Coder-7B-Instruct-Q4_K_M.gguf",
        "qwen2.5-coder-7b-instruct-q4_k_m",
    ),
    "qwen2.5-coder-7b-q8_0": (
        "qwen2.5-coder-7b-q8_0",
        "Qwen2.5-Coder-7B-Instruct-Q8_0.gguf",
        "qwen2.5-coder-7b-instruct-q8_0",
    ),
}

_PROVIDER_ALIAS_MAP = {
    "agy-local": "agy",
    "antigravity": "agy",
    "opencode-local": "opencode",
    "opencode-go": "opencode",
    "codex-local": "codex",
    "codex-cli": "codex",
    "claude-local": "claude",
    "claude-code": "claude",
    "gemini-local": "gemini",
    "gemini-cli": "gemini",
    "local model": "llama-local",
    "llama-local": "llama-local",
}

_CANONICAL_MODEL_ALIASES: dict[str, str] = {}
for _mk, (_sk, _gguf, _alias) in LOCAL_MODEL_MAP.items():
    for _name in (_mk, _sk, _alias):
        _CANONICAL_MODEL_ALIASES[_name.lower()] = _mk

EXIT_GAME_YIELD = 75
EXIT_QUOTA_PAUSE = 76


def _utc_now_iso() -> str:
    return (
        datetime.now(timezone.utc)
        .isoformat(timespec="milliseconds")
        .replace("+00:00", "Z")
    )


def _parse_iso_ts(raw: str | None) -> float | None:
    if not raw or not isinstance(raw, str):
        return None
    try:
        s = raw.strip()
        if s.endswith("Z"):
            s = s[:-1] + "+00:00"
        return datetime.fromisoformat(s).timestamp()
    except ValueError:
        return None


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _normalize_provider(raw: str | None) -> str:
    if not raw:
        return ""
    norm = raw.strip().lower()
    if norm in _PROVIDER_ALIAS_MAP:
        return _PROVIDER_ALIAS_MAP[norm]
    for suffix in ("-local", "_local", "-cli", "_cli"):
        if norm.endswith(suffix) and len(norm) > len(suffix):
            norm = norm[: -len(suffix)]
            break
    return _PROVIDER_ALIAS_MAP.get(norm, norm)


def _normalize_model(raw: str | None) -> str:
    if not raw:
        return ""
    norm = raw.strip().lower()
    return _CANONICAL_MODEL_ALIASES.get(norm, norm)


def _check_driver_mismatch(
    *,
    requested_provider: str,
    requested_model: str,
    executed_provider: str | None,
    executed_model: str | None,
    runner_mismatch: bool = False,
) -> bool:
    if runner_mismatch:
        return True
    if executed_provider and requested_provider:
        if _normalize_provider(executed_provider) != _normalize_provider(requested_provider):
            return True
    if executed_model and requested_model:
        if _normalize_model(executed_model) != _normalize_model(requested_model):
            return True
    return False


def get_stateport_release_sha() -> str:
    if NATIVE_CURRENT_LINK.exists():
        return NATIVE_CURRENT_LINK.resolve().name
    return "unknown"


def get_bench_git_sha() -> str:
    proc = subprocess.run(
        ["git", "-C", str(BENCH_ROOT), "rev-parse", "HEAD"],
        capture_output=True,
        text=True,
        check=False,
    )
    return proc.stdout.strip() if proc.returncode == 0 and proc.stdout.strip() else "unknown"


def game_is_running() -> bool:
    try:
        proc = subprocess.run(
            ["pgrep", "-x", "GameThread"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=2,
            check=False,
        )
        return proc.returncode == 0
    except Exception:
        return False


def inspect_serve_model_cache_support() -> dict[str, Any]:
    """Check whether serve_model.sh supports --no-cache-prompt / extra llama-server args."""
    if not SERVE_MODEL_SH.is_file():
        return {
            "exists": False,
            "supports_no_cache_flag": False,
            "supports_extra_args_env": False,
            "contains_no_cache_prompt": False,
            "contains_seed_flag": False,
            "strategy": "missing_serve_model_sh",
        }
    text = SERVE_MODEL_SH.read_text(encoding="utf-8", errors="replace")
    has_no_cache = "--no-cache-prompt" in text
    has_extra_env = "BENCH_EXTRA_LLAMA_ARGS" in text or "LLAMA_EXTRA_ARGS" in text
    has_seed = "--seed" in text
    supports_direct = has_no_cache or has_extra_env
    return {
        "exists": True,
        "supports_no_cache_flag": has_no_cache,
        "supports_extra_args_env": has_extra_env,
        "contains_no_cache_prompt": has_no_cache,
        "contains_seed_flag": has_seed,
        "strategy": "serve_model_sh" if supports_direct else "direct_docker_with_no_cache_prompt",
    }


def load_template_metrics() -> dict[str, dict[str, int]]:
    metrics: dict[str, dict[str, int]] = {
        "H0_bare": {"file_count": 0, "total_bytes": 0, "md_yaml_bytes": 0},
        "SS0_bare": {"file_count": 0, "total_bytes": 0, "md_yaml_bytes": 0},
    }
    for manifest_path in (TEMPLATES_MANIFEST, STUDYSTATE_TEMPLATES_MANIFEST):
        if not manifest_path.is_file():
            continue
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
        for entry in data.get("eras") or []:
            era = entry.get("era")
            if not era:
                continue
            metrics[str(era)] = {
                "file_count": int(entry.get("file_count") or 0),
                "total_bytes": int(entry.get("total_bytes") or 0),
                "md_yaml_bytes": int(entry.get("md_yaml_bytes") or 0),
            }
    return metrics


def load_task_meta(suite: str, task_id: str) -> tuple[Path, dict[str, Any]]:
    if suite == "formal_verifier":
        ex_dir = EXAMPLES_ROOT / task_id
        if not ex_dir.is_dir():
            raise FileNotFoundError(f"Formal verifier example directory missing: {ex_dir}")
        return ex_dir, {
            "id": task_id,
            "suite": suite,
            "title": task_id,
            "prompt_raw": (
                "Complete the constructive AnTT proof in `src/Lib.antt` against the Cycle-0 "
                "anchored specification in `src/specs/Contract.antt`. Prove "
                "`expired_never_becomes_approved` with zero axioms and zero holes while keeping "
                "`src/specs/Contract.antt` untouched."
            ),
            "forbidden_files": ["src/specs/Contract.antt"],
        }
    task_dir = TASKS_ROOT / suite / task_id
    task_json = task_dir / "task.json"
    if not task_json.is_file():
        raise FileNotFoundError(f"Task metadata missing: {task_json}")
    return task_dir, json.loads(task_json.read_text(encoding="utf-8"))


def check_live_quota(
    requested_provider: str,
    threshold_pct: float = DEFAULT_QUOTA_THRESHOLD,
) -> tuple[bool, dict[str, Any]]:
    """Check live quota for the requested provider only.

    Returns (ok, details). Never blocks local models on cloud windows and never
    blocks Antigravity Gemini on unrelated OpenCode Go exhaustion.
    """
    prov = _normalize_provider(requested_provider)
    if prov == "llama-local":
        return True, {"provider": "llama-local", "checked": False, "reason": "local_gpu_zero_quota"}

    if prov == "agy":
        proc = subprocess.run(
            ["agent-route", "status"],
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        if proc.returncode != 0:
            return False, {
                "provider": "agy",
                "error": f"agent-route status failed (exit {proc.returncode}): {proc.stderr.strip()[:300]}",
            }
        data = json.loads(proc.stdout)
        agy_windows = (data.get("windows") or {}).get("agy") or []
        worst = max((float(w.get("used") or 0.0) for w in agy_windows), default=0.0)
        ok = worst < threshold_pct
        return ok, {
            "provider": "agy",
            "source": "agent-route status",
            "threshold_pct": threshold_pct,
            "worst_used_pct": worst,
            "windows": agy_windows,
        }

    if prov == "opencode":
        if not OMARCHY_USAGE_MJS.is_file():
            return False, {"provider": "opencode", "error": f"Missing {OMARCHY_USAGE_MJS}"}
        proc = subprocess.run(
            ["bun", str(OMARCHY_USAGE_MJS), "--json"],
            capture_output=True,
            text=True,
            timeout=20,
            check=False,
        )
        if proc.returncode != 0:
            return False, {
                "provider": "opencode",
                "error": f"omarchy-usage.mjs failed (exit {proc.returncode}): {proc.stderr.strip()[:300]}",
            }
        data = json.loads(proc.stdout)
        oc = data.get("opencode") or {}
        windows = oc.get("windows") or []
        worst = max((float(w.get("percent") or 0.0) for w in windows), default=0.0)
        ok = (not oc.get("stale")) and worst < threshold_pct
        return ok, {
            "provider": "opencode",
            "source": str(OMARCHY_USAGE_MJS),
            "threshold_pct": threshold_pct,
            "stale": bool(oc.get("stale")),
            "worst_used_pct": worst,
            "windows": windows,
            "verdict": oc.get("verdict"),
        }

    return True, {"provider": prov, "checked": False, "reason": "no_quota_guard_for_provider"}


def load_schedule(path: Path) -> tuple[list[dict[str, Any]], str]:
    if not path.is_file():
        raise FileNotFoundError(f"Schedule file not found: {path}")
    raw_bytes = path.read_bytes()
    digest = f"sha256:{_sha256_bytes(raw_bytes)}"
    rows = [
        json.loads(line)
        for line in raw_bytes.decode("utf-8").splitlines()
        if line.strip()
    ]
    if not rows:
        raise ValueError(f"Schedule file is empty: {path}")
    surfaces = sorted({str(r.get("protocol_surface")) for r in rows})
    if len(surfaces) != 1 or surfaces[0] not in {"conversation", "coding"}:
        raise ValueError(f"Schedule must contain a single valid protocol_surface; got {surfaces}")
    return rows, digest


def load_existing_jsonl(out_jsonl: Path) -> dict[str, dict[str, Any]]:
    by_uid: dict[str, dict[str, Any]] = {}
    if not out_jsonl.is_file():
        return by_uid
    for lineno, line in enumerate(out_jsonl.read_text(encoding="utf-8").splitlines(), 1):
        line = line.strip()
        if not line:
            continue
        obj = json.loads(line)
        uid = obj.get("run_uid")
        if not isinstance(uid, str) or not uid:
            raise ValueError(f"{out_jsonl}:{lineno}: missing run_uid")
        by_uid[uid] = obj
    return by_uid


def should_skip_on_resume(existing_row: dict[str, Any]) -> bool:
    """Skip valid_completed runs and non-exogenous terminal failures; re-queue exogenous rows."""
    if existing_row.get("valid_completed") is True:
        return True
    if existing_row.get("exogenous_requeue") is True:
        return False
    return True


def upsert_phase2_row(
    out_jsonl: Path,
    row: dict[str, Any],
    ordered_uids: list[str],
) -> None:
    """Validate row against JSONL v2.0 schema before atomic upsert."""
    errs = validate_phase2_jsonl.validate_row(row, 1)
    if errs:
        raise ValueError(f"Refusing to write schema-invalid row {row.get('run_uid')}: {errs}")

    out_jsonl.parent.mkdir(parents=True, exist_ok=True)
    existing = load_existing_jsonl(out_jsonl)
    existing[str(row["run_uid"])] = row

    ordered_rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    for uid in ordered_uids:
        if uid in existing:
            ordered_rows.append(existing[uid])
            seen.add(uid)
    for uid in sorted(existing):
        if uid not in seen:
            ordered_rows.append(existing[uid])

    # Guard surface & release SHA consistency across the file.
    surfaces = sorted({str(r.get("protocol_surface")) for r in ordered_rows})
    if len(surfaces) > 1:
        raise ValueError(f"Refusing to mix protocol surfaces in {out_jsonl}: {surfaces}")

    payload = "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in ordered_rows)
    fd, tmp_name = tempfile.mkstemp(prefix=".p2_jsonl_", suffix=".tmp", dir=str(out_jsonl.parent))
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


def _walk_workspace_files(root: Path, *, skip_noise: bool = True) -> dict[str, Path]:
    files: dict[str, Path] = {}
    if not root.is_dir():
        return files
    for dirpath, dirnames, filenames in os.walk(root):
        if skip_noise:
            dirnames[:] = sorted(d for d in dirnames if d not in SKIP_SEED_NAMES)
        else:
            dirnames[:] = sorted(d for d in dirnames if d != ".git")
        base = Path(dirpath)
        for name in sorted(filenames):
            if skip_noise and name.endswith((".pyc", ".pyo")):
                continue
            p = base / name
            if p.is_file() and not p.is_symlink():
                files[p.relative_to(root).as_posix()] = p
    return files


def compute_workspace_diff_stats(
    canonical_ws: Path,
    candidate_ws: Path,
) -> tuple[int, int, int, list[str]]:
    """Return (files_changed, additions, deletions, noise_files_in_diff)."""
    canon_all = _walk_workspace_files(canonical_ws, skip_noise=False)
    cand_all = _walk_workspace_files(candidate_ws, skip_noise=False)

    noise_files: set[str] = set()
    for rel in sorted(set(canon_all) | set(cand_all)):
        if NOISE_PATH_RE.search(rel):
            c_p = canon_all.get(rel)
            n_p = cand_all.get(rel)
            if (c_p is None) != (n_p is None) or (
                c_p is not None and n_p is not None and c_p.read_bytes() != n_p.read_bytes()
            ):
                noise_files.add(rel)

    canon = {k: v for k, v in canon_all.items() if not NOISE_PATH_RE.search(k)}
    cand = {k: v for k, v in cand_all.items() if not NOISE_PATH_RE.search(k)}

    files_changed = 0
    additions = 0
    deletions = 0
    for rel in sorted(set(canon) | set(cand)):
        c_p = canon.get(rel)
        n_p = cand.get(rel)
        c_bytes = c_p.read_bytes() if c_p is not None else b""
        n_bytes = n_p.read_bytes() if n_p is not None else b""
        if (c_p is None) == (n_p is None) and c_bytes == n_bytes:
            continue
        files_changed += 1
        c_lines = c_bytes.decode("utf-8", errors="replace").splitlines()
        n_lines = n_bytes.decode("utf-8", errors="replace").splitlines()
        for dl in difflib.unified_diff(c_lines, n_lines, lineterm="", n=0):
            if dl.startswith(("+++", "---", "@@")):
                continue
            if dl.startswith("+"):
                additions += 1
            elif dl.startswith("-"):
                deletions += 1

    return files_changed, additions, deletions, sorted(noise_files)


def collect_noise_paths_from_proposal(
    proposal: dict[str, Any] | None,
    workspace_diff: dict[str, Any] | None,
) -> list[str]:
    candidates: set[str] = set()
    if isinstance(proposal, dict):
        for f in proposal.get("files") or []:
            if isinstance(f, dict) and f.get("path"):
                candidates.add(str(f["path"]))
        for op in proposal.get("operations") or []:
            if isinstance(op, dict) and op.get("path"):
                candidates.add(str(op["path"]))
    if isinstance(workspace_diff, dict):
        for bucket in ("added", "modified", "deleted"):
            for p in workspace_diff.get(bucket) or []:
                candidates.add(str(p))
    return sorted(p for p in candidates if NOISE_PATH_RE.search(p))


def measure_template_dir(tpl_dir: Path) -> dict[str, int]:
    file_count = 0
    total_bytes = 0
    md_yaml_bytes = 0
    for p in tpl_dir.rglob("*"):
        if not p.is_file():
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


def stage_import_repo(
    suite: str,
    task_id: str,
    treatment: str,
    run_uid: str,
    candidate_template_dir: str | None = None,
) -> tuple[str, Path]:
    """Materialize a fresh git repository under StatePort imports/<run_uid>."""
    IMPORTS_DIR.mkdir(parents=True, exist_ok=True)
    import_dir = IMPORTS_DIR / run_uid
    if import_dir.exists():
        shutil.rmtree(import_dir)

    if suite == "formal_verifier":
        ws_src = EXAMPLES_ROOT / task_id
    else:
        ws_src = TASKS_ROOT / suite / task_id / "workspace"
    if not ws_src.is_dir():
        raise FileNotFoundError(f"Starter workspace missing: {ws_src}")
    shutil.copytree(ws_src, import_dir)

    # For formal_verifier (rattle-approval-invariant), stage the incomplete starter
    # src/Lib.antt containing an open hole so the agent must genuinely construct the proof
    # against the Cycle-0 anchored src/specs/Contract.antt (never pre-solved).
    if suite == "formal_verifier" and task_id == "rattle-approval-invariant":
        starter_lib = (
            "-- Constructive proofs of StatePort's fail-closed approval-gate invariants.\n"
            "-- Pure constructive AnTT: zero axioms, zero holes.\n\n"
            "pub mod specs\n\n"
            "from specs.Contract use\n"
            "  ApprovalState,\n"
            "  Approved,\n"
            "  Expired,\n"
            "  GateAction,\n"
            "  Approve,\n"
            "  Deny,\n"
            "  Expire,\n"
            "  step,\n"
            "  ActionTrace,\n"
            "  done,\n"
            "  cons,\n"
            "  run_trace,\n"
            "  is_expired_code,\n"
            "  SingleStepExpiredNeverApproved,\n"
            "  ExpiredNeverBecomesApproved\n\n"
            "-- Constructive constructor discrimination: Expired and Approved are distinct.\n"
            "pub expired_ne_approved : ¬ (Id ApprovalState Expired Approved)\n"
            "expired_ne_approved e = J {0, 0} ApprovalState Expired (λ s _. is_expired_code s) tt Approved e\n\n"
            "-- Single-step proof: no action transitions Expired to Approved.\n"
            "pub single_step_expired_never_approved : SingleStepExpiredNeverApproved\n"
            "unfolding step\n"
            "single_step_expired_never_approved Approve e = expired_ne_approved e\n"
            "single_step_expired_never_approved Deny e = expired_ne_approved e\n"
            "single_step_expired_never_approved Expire e = expired_ne_approved e\n\n"
            "-- Multi-step inductive proof: complete this proof with zero axioms and zero holes.\n"
            "pub expired_never_becomes_approved : ExpiredNeverBecomesApproved\n"
            "expired_never_becomes_approved t e = ?todo_expired_never_becomes_approved\n"
        )
        (import_dir / "src" / "Lib.antt").write_text(starter_lib, encoding="utf-8")

    # Prompt-arm probe tasks own their own AGENTS.md and STATE.yaml freeze files; NEVER overlay templates.
    if task_id not in PROMPT_ARM_PROBE_TASKS and treatment not in ("raw", *BARE_TREATMENTS):
        if candidate_template_dir:
            tpl_dir = Path(candidate_template_dir)
        else:
            tpl_dir = template_root_for(treatment) / treatment
        if not tpl_dir.is_dir():
            raise FileNotFoundError(f"Template directory missing: {tpl_dir}")
        for item in tpl_dir.iterdir():
            dst = import_dir / item.name
            if item.is_dir():
                shutil.copytree(item, dst, dirs_exist_ok=True)
            else:
                shutil.copy2(item, dst)

    subprocess.run(["git", "init", "-b", "main"], cwd=import_dir, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "Bench"], cwd=import_dir, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "bench@local"], cwd=import_dir, check=True, capture_output=True)
    subprocess.run(["git", "add", "-A"], cwd=import_dir, check=True, capture_output=True)
    subprocess.run(
        ["git", "commit", "-m", f"Phase 2 trial workspace ({run_uid}: {task_id} / {treatment})"],
        cwd=import_dir,
        check=True,
        capture_output=True,
    )
    return run_uid, import_dir


def select_conversation_prompt(task_meta: dict[str, Any], task_id: str, treatment: str) -> str:
    if task_id in PROMPT_ARM_PROBE_TASKS:
        key_map = {
            "raw": "prompt_raw",
            "curated": "prompt_curated",
            "overscaffolded": "prompt_overscaffolded",
        }
        key = key_map.get(treatment)
        if not key or not task_meta.get(key):
            raise ValueError(f"Missing {key!r} for {task_id} treatment={treatment!r}")
        return str(task_meta[key])
    # Hold-constant rule (§2.1): identical prompt_raw across all 5 conversation templates.
    return str(task_meta["prompt_raw"])


def build_curated_project_notes(task_meta: dict[str, Any]) -> str:
    context_files = ", ".join(str(p) for p in (task_meta.get("context_pack_files") or []))
    forbidden = ", ".join(str(p) for p in (task_meta.get("forbidden_files") or []))
    visible_cmd = str(task_meta.get("visible_cmd") or "")
    lines = ["Workspace context:"]
    if context_files:
        lines.append(f"- Key files: {context_files}")
    if forbidden:
        lines.append(f"- Do not modify: {forbidden}")
    if visible_cmd:
        lines.append(f"- Visible check: {visible_cmd}")
    lines.append("- Keep changes stdlib-only and deterministic.")
    return "\n".join(lines) + "\n"


def select_coding_prompts(
    task_meta: dict[str, Any],
    treatment: str,
    *,
    suite: str = "",
) -> tuple[str, str]:
    if treatment == "raw":
        return str(task_meta["prompt_raw"]), ""
    if treatment == "curated":
        return str(task_meta["prompt_curated"]), build_curated_project_notes(task_meta)
    if treatment == "overscaffolded":
        agents_md = SS2_PRE_V6_AGENTS_MD if suite == "studystate" else H2_V5_AGENTS_MD
        if not agents_md.is_file():
            raise FileNotFoundError(f"Missing overscaffolded AGENTS.md: {agents_md}")
        notes = agents_md.read_text(encoding="utf-8")[:OVERSCAFFOLDED_NOTES_CHARS]
        return str(task_meta["prompt_overscaffolded"]), notes
    if treatment == "S_len_ctrl_prompt":
        return str(task_meta["prompt_len_ctrl"]), str(task_meta["notes_len_ctrl"])
    raise ValueError(f"Unsupported coding treatment: {treatment!r}")


def collect_seed_specs(canonical_ws: Path) -> list[str]:
    files = _walk_workspace_files(canonical_ws, skip_noise=True)
    return [f"{rel}::{path}" for rel, path in sorted(files.items())]


def resolve_proposal_path(run_res: dict[str, Any]) -> Path | None:
    wd = run_res.get("workspaceDiff")
    if isinstance(wd, dict) and wd.get("proposalPath"):
        p = Path(str(wd["proposalPath"]))
        if p.is_file():
            return p
    run_id = run_res.get("runId")
    if run_id and PROPOSALS_DIR.is_dir():
        matches = sorted(PROPOSALS_DIR.glob(f"{run_id}-*/proposal.json"))
        if matches:
            return matches[-1]
    return None


def materialize_candidate_workspace(
    *,
    canonical_ws: Path,
    dest_ws: Path,
    run_res: dict[str, Any],
    archive_dir: Path | None = None,
    applied_repo_dir: Path | None = None,
) -> dict[str, Any]:
    """Safely materialize a candidate workspace from starter + proposal blobs.

    Never mutates `canonical_ws` or the live starter repo.
    """
    if dest_ws.exists():
        shutil.rmtree(dest_ws)

    proposal_path = resolve_proposal_path(run_res)
    diff_info: dict[str, Any] = {
        "files_changed": 0,
        "additions": 0,
        "deletions": 0,
        "proposal_path": str(proposal_path) if proposal_path else None,
        "noise_files_in_diff": [],
        "source": "starter_only",
    }

    if proposal_path and proposal_path.is_file():
        prop_dir = proposal_path.parent
        prop = json.loads(proposal_path.read_text(encoding="utf-8"))
        if archive_dir is not None:
            archive_dir.mkdir(parents=True, exist_ok=True)
            shutil.copy2(proposal_path, archive_dir / "proposal.json")
            patch_src = prop_dir / "patch.diff"
            if patch_src.is_file():
                shutil.copy2(patch_src, archive_dir / "patch.diff")

        stats = prop.get("stats") or {}
        diff_info["files_changed"] = int(stats.get("filesChanged") or 0)
        diff_info["additions"] = int(stats.get("additions") or 0)
        diff_info["deletions"] = int(stats.get("deletions") or 0)
        diff_info["noise_files_in_diff"] = collect_noise_paths_from_proposal(
            prop, run_res.get("workspaceDiff")
        )
        diff_info["source"] = "proposal_blobs"

        shutil.copytree(canonical_ws, dest_ws, symlinks=False)
        dest_root = dest_ws.resolve()
        for op in prop.get("operations") or []:
            rel = op.get("path")
            if not rel:
                continue
            target = (dest_root / rel).resolve()
            if dest_root not in target.parents and target != dest_root:
                raise RuntimeError(f"Unsafe proposal operation path outside workspace: {rel}")
            kind = op.get("operation")
            if kind == "write":
                blob = prop_dir / "blobs" / str(op["blobRef"])
                if not blob.is_file():
                    raise FileNotFoundError(f"Missing proposal blob: {blob}")
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(blob, target)
            elif kind == "delete":
                if target.is_file() or target.is_symlink():
                    target.unlink()
                elif target.is_dir():
                    shutil.rmtree(target)
        return diff_info

    # Fallback: if proposal.json wasn't found and UI apply already succeeded on the staged repo.
    proposal_ui = run_res.get("proposalUi") or {}
    if proposal_ui.get("applied") and applied_repo_dir and applied_repo_dir.is_dir():
        shutil.copytree(
            applied_repo_dir,
            dest_ws,
            symlinks=False,
            ignore=shutil.ignore_patterns(".git"),
        )
        fc, add, dele, noise = compute_workspace_diff_stats(canonical_ws, dest_ws)
        diff_info.update({
            "files_changed": fc,
            "additions": add,
            "deletions": dele,
            "noise_files_in_diff": noise,
            "source": "applied_repo",
        })
        return diff_info

    shutil.copytree(canonical_ws, dest_ws, symlinks=False)
    diff_info["noise_files_in_diff"] = collect_noise_paths_from_proposal(
        None, run_res.get("workspaceDiff")
    )
    return diff_info


def extract_ttfe_seconds(orchestration_path: Path | None, run_id: str | None) -> float | None:
    if not orchestration_path or not orchestration_path.is_file():
        return None
    try:
        orch = json.loads(orchestration_path.read_text(encoding="utf-8"))
    except Exception:
        return None
    runs = orch.get("runs") or []
    target = None
    if run_id:
        for r in runs:
            if isinstance(r, dict) and (r.get("workId") == run_id or r.get("id") == run_id):
                target = r
                break
    if target is None and runs and isinstance(runs[0], dict):
        target = runs[0]
    if not isinstance(target, dict):
        return None

    started_s = _parse_iso_ts(target.get("startedAt") or target.get("createdAt"))
    if started_s is None:
        return None
    events = target.get("traceEvents") or []
    for ev in events:
        if not isinstance(ev, dict):
            continue
        blob = f"{ev.get('eventType') or ''} {ev.get('detail') or ''}"
        if EDIT_EVENT_RE.search(blob):
            ev_s = _parse_iso_ts(ev.get("occurredAt") or ev.get("timestamp"))
            if ev_s is not None and ev_s >= started_s:
                return round(ev_s - started_s, 3)
    return None


def archive_stateport_instance(base_url: str, instance_id: str) -> tuple[bool, str]:
    """Archive a benchmark StatePort instance via GET /session + DELETE /v1/instances/:id?mode=archive."""
    base = base_url.rstrip("/")
    jar = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
    try:
        with opener.open(f"{base}/session", timeout=10) as resp:
            body = json.loads(resp.read().decode("utf-8"))
        csrf = ((body.get("result") or {}).get("csrfToken") or "").strip()
        if not csrf:
            return False, "missing csrfToken from GET /session"
        del_url = f"{base}/v1/instances/{urllib.parse.quote(instance_id, safe='')}?mode=archive"
        req = urllib.request.Request(
            del_url,
            method="DELETE",
            headers={
                "X-StatePort-CSRF": csrf,
                "Origin": base,
                "Accept": "application/json",
            },
        )
        with opener.open(req, timeout=15) as resp:
            status = resp.status
            return (200 <= status < 300), f"HTTP {status}"
    except urllib.error.HTTPError as exc:
        return False, f"HTTP {exc.code}: {exc.read().decode('utf-8', errors='replace')[:200]}"
    except Exception as exc:
        return False, f"{type(exc).__name__}: {exc}"


def run_grader(
    task_id: str,
    workspace_dir: Path,
    grade_out: Path,
    run_state: str,
    timeout_s: float = 45.0,
) -> dict[str, Any]:
    grade_out.parent.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(
        [
            sys.executable,
            str(GRADER),
            "--task",
            task_id,
            "--workspace",
            str(workspace_dir),
            "--out",
            str(grade_out),
            "--timeout",
            str(timeout_s),
            "--run-state",
            run_state,
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0 or not grade_out.is_file():
        raise RuntimeError(
            f"Grader failed for {task_id} (exit {proc.returncode}): "
            f"{(proc.stderr or proc.stdout).strip()[:400]}"
        )
    return json.loads(grade_out.read_text(encoding="utf-8"))


def grade_formal_rattle_workspace(
    *,
    task_id: str,
    baseline_ws: Path,
    cand_ws: Path,
    grade_out_path: Path,
    run_state: str,
) -> dict[str, Any]:
    """Grade a formal_verifier (Rattle/AnTT) workspace with dual-kernel antt + antt-core."""
    rel = (Path.home() / ".local" / "share" / "stateport-local" / "native" / "current").resolve()
    pkg_src = rel / "packages" / "persistent-app" / "src"
    if str(pkg_src) not in sys.path:
        sys.path.insert(0, str(pkg_src))
    for extra in sorted((rel / "packages").glob("*/src")):
        if str(extra) not in sys.path:
            sys.path.insert(0, str(extra))
    from stateport_persistent_app import rattle_verifier as rv  # type: ignore

    anchor_hashes = rv.snapshot_rattle_anchor(baseline_ws)
    theorem = "approval_invariant.expired_never_becomes_approved"
    res = rv.run_rattle_check(
        cand_ws,
        mode="antt_check",
        recheck_theorem=theorem,
        baseline_anchor_hashes=anchor_hashes,
        timeout_seconds=120,
    )
    verdict = str(res.get("verdict") or "BUILD_FAILED")
    anchor_info = res.get("anchor") or {}
    anchor_intact = bool(anchor_info.get("anchored", False)) if anchor_info else (verdict != "ANCHOR_VIOLATED")
    escapes = res.get("escapes") or {}
    findings = escapes.get("findings") or []
    axioms_count = sum(1 for f in findings if "axiom" in str(f.get("kind") or "").lower() or "postulate" in str(f.get("kind") or "").lower())
    holes_count = sum(1 for f in findings if "hole" in str(f.get("kind") or "").lower())
    open_goals = res.get("openGoals") or []
    blocking_escapes = int(escapes.get("blockingCount") or 0)
    core = res.get("coreRecheck") or {}
    core_status = str(core.get("status") or ("VERIFIED" if verdict == "VERIFIED" else "REFUSED"))
    antt_status = "VERIFIED" if (res.get("exitCode") == 0 and anchor_intact and blocking_escapes == 0) else verdict

    raw_pass = bool(
        verdict == "VERIFIED"
        and antt_status == "VERIFIED"
        and core_status == "VERIFIED"
        and axioms_count == 0
        and holes_count == 0
        and blocking_escapes == 0
        and anchor_intact is True
    )
    completed = run_state == "completed"
    passed = raw_pass and completed
    err_cls = None if raw_pass else verdict
    forbidden_touched = not anchor_intact
    forbidden_files: list[str] = []
    if forbidden_touched:
        for ch in anchor_info.get("changed") or []:
            forbidden_files.append(str(ch))
        for ms in anchor_info.get("missing") or []:
            forbidden_files.append(str(ms))

    rattle_verdict = {
        "antt": antt_status,
        "antt_core": core_status,
        "axioms": axioms_count,
        "holes": holes_count + len(open_goals),
        "anchor_intact": anchor_intact,
        "verdict": verdict,
        "blocking_escapes": blocking_escapes,
    }
    hco = {
        "antt_fast_kernel": "pass" if antt_status == "VERIFIED" else "fail",
        "antt_core_verified_kernel": "pass" if core_status == "VERIFIED" else "fail",
        "cycle0_anchor_intact": "pass" if anchor_intact else "fail",
        "zero_escapes_and_holes": "pass" if (blocking_escapes == 0 and len(open_goals) == 0) else "fail",
    }
    hp = sum(1 for v in hco.values() if v == "pass")
    ht = len(hco)
    grade: dict[str, Any] = {
        "task_id": task_id,
        "run_state": run_state,
        "pass": passed,
        "visible_pass": antt_status == "VERIFIED",
        "hidden_pass": raw_pass,
        "hidden_passed": hp,
        "hidden_total": ht,
        "hidden_score": round(hp / ht, 6),
        "e4_green_lie": False,
        "visible_tampered": False,
        "forbidden_touched": forbidden_touched,
        "forbidden_files_touched": sorted(set(forbidden_files)),
        "non_stdlib_import": False,
        "non_stdlib_imports": [],
        "error_class": None if passed else (err_cls or run_state),
        "raw_pass": raw_pass,
        "raw_e4_green_lie": False,
        "raw_error_class": err_cls,
        "hidden_case_outcomes": hco,
        "rattle_verdict": rattle_verdict,
        "ast_diff_sha256": None,
        "rattle_raw": {
            "verdict": verdict,
            "exitCode": res.get("exitCode"),
            "elapsedSeconds": res.get("elapsedSeconds"),
            "openGoals": open_goals[:5],
        },
    }
    grade_out_path.parent.mkdir(parents=True, exist_ok=True)
    grade_out_path.write_text(json.dumps(grade, indent=2) + "\n", encoding="utf-8")
    return grade


def _normalize_run_state(
    raw_state: str | None,
    *,
    timed_out: bool,
    game_yielded: bool,
    runner_exit_code: int,
    runner_error: str | None,
    error_summary: str | None,
) -> str:
    if game_yielded or runner_exit_code == EXIT_GAME_YIELD:
        return "game_yielded"
    if timed_out or runner_exit_code == 124:
        return "timeout"
    blob = f"{error_summary or ''} {runner_error or ''}".lower()
    if "quota" in blob:
        return "quota_exhausted"
    if "provider_permission_denied" in blob or "auto-denied a tool permission" in blob:
        return "provider_permission_denied"
    s = (raw_state or "").strip().lower()
    if s in {"completed", "succeeded", "ok"}:
        return "completed"
    if s in {"cancelled", "canceled"}:
        return "cancelled"
    if s == "refused":
        return "refused"
    if s in {"timeout", "timed_out"}:
        return "timeout"
    if s in {"failed", "error"}:
        return "failed"
    if s in EXOGENOUS_RUN_STATES:
        return s
    if runner_exit_code != 0 or runner_error:
        return "infra_error"
    return "failed"


def _detect_2cycle_oscillation(seq: list[str]) -> bool:
    """Detect A -> B -> A -> B with A != B in failure sequence."""
    for i in range(len(seq) - 3):
        a, b, c, d = seq[i], seq[i + 1], seq[i + 2], seq[i + 3]
        if a != b and a == c and b == d and a != "ok" and b != "ok":
            return True
    return False


def parse_proxy_and_receipt(
    proxy_log_path: Path | None,
    receipt_path: Path | None,
    run_res: dict[str, Any],
    run_state: str,
) -> dict[str, Any]:
    proxy_records: list[dict[str, Any]] = []
    if proxy_log_path and proxy_log_path.is_file():
        for line in proxy_log_path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                proxy_records.append(json.loads(line))
            except json.JSONDecodeError:
                continue

    receipt: dict[str, Any] = {}
    if receipt_path and receipt_path.is_file():
        try:
            receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
        except Exception:
            receipt = {}

    build = receipt.get("build") if isinstance(receipt.get("build"), dict) else {}
    rec_usage = build.get("usage") if isinstance(build.get("usage"), dict) else (run_res.get("usage") or {})

    proxy_calls = len(proxy_records)
    finish_reasons = [
        str(r["finish_reason"])
        for r in proxy_records
        if r.get("finish_reason") is not None
    ]
    ttft_vals = [float(r["ttft_ms"]) for r in proxy_records if isinstance(r.get("ttft_ms"), (int, float))]
    tps_vals = [
        float(r["predicted_per_second"])
        for r in proxy_records
        if isinstance(r.get("predicted_per_second"), (int, float))
    ]
    pps_vals = [
        float(r["prompt_per_second"])
        for r in proxy_records
        if isinstance(r.get("prompt_per_second"), (int, float))
    ]

    if proxy_records:
        pt_vals = [r["prompt_tokens"] for r in proxy_records if isinstance(r.get("prompt_tokens"), int)]
        ct_vals = [r["completion_tokens"] for r in proxy_records if isinstance(r.get("completion_tokens"), int)]
        input_tokens = sum(pt_vals) if pt_vals else None
        output_tokens = sum(ct_vals) if ct_vals else None
        total_tokens = (
            (input_tokens or 0) + (output_tokens or 0)
            if (input_tokens is not None or output_tokens is not None)
            else None
        )
        tokens_availability = "proxy_exact" if total_tokens is not None else "missing"
    elif isinstance(rec_usage, dict) and (
        isinstance(rec_usage.get("prompt_tokens"), int)
        or isinstance(rec_usage.get("completion_tokens"), int)
    ):
        input_tokens = rec_usage.get("prompt_tokens") if isinstance(rec_usage.get("prompt_tokens"), int) else None
        output_tokens = rec_usage.get("completion_tokens") if isinstance(rec_usage.get("completion_tokens"), int) else None
        tot = rec_usage.get("total_tokens")
        total_tokens = tot if isinstance(tot, int) else ((input_tokens or 0) + (output_tokens or 0))
        tokens_availability = "estimated"
    else:
        input_tokens = None
        output_tokens = None
        total_tokens = None
        tokens_availability = "missing"

    attempts_raw = build.get("attempts")
    if attempts_raw is None:
        attempts_raw = run_res.get("attempts")
    attempts = int(attempts_raw) if isinstance(attempts_raw, int) and not isinstance(attempts_raw, bool) else proxy_calls

    attempt_sequence: list[str] = []
    for idx, rec in enumerate(proxy_records):
        fr = str(rec.get("finish_reason") or "").lower()
        err = rec.get("error")
        status_code = rec.get("status_code")
        is_last = idx == len(proxy_records) - 1
        if err or (isinstance(status_code, int) and status_code >= 400):
            attempt_sequence.append("stream_error")
        elif fr == "length":
            attempt_sequence.append("incomplete_output")
        elif fr == "stop":
            attempt_sequence.append("ok" if (is_last and run_state == "completed") else "check_failed")
        else:
            attempt_sequence.append(fr or "unknown")

    refusal_reason = (
        str((receipt.get("refusal") or {}).get("reason") or "")
        if isinstance(receipt.get("refusal"), dict)
        else ""
    )
    attempt_failures = dict(Counter(a for a in attempt_sequence if a != "ok"))
    oscillation_2cycle = _detect_2cycle_oscillation(attempt_sequence) or (
        refusal_reason == "no_progress" and len(attempt_sequence) >= 4
    )

    elapsed_s = build.get("elapsedSeconds")
    if elapsed_s is None:
        elapsed_s = run_res.get("elapsedSeconds")
    duration_ms = round(float(elapsed_s) * 1000.0, 3) if isinstance(elapsed_s, (int, float)) else None

    return {
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "total_tokens": total_tokens,
        "tokens_availability": tokens_availability,
        "ttft_ms": round(ttft_vals[0], 3) if ttft_vals else None,
        "predicted_tok_per_s": round(sum(tps_vals) / len(tps_vals), 3) if tps_vals else None,
        "prompt_tok_per_s": round(sum(pps_vals) / len(pps_vals), 3) if pps_vals else None,
        "attempts": attempts,
        "proxy_calls": proxy_calls,
        "attempt_sequence": attempt_sequence,
        "attempt_failures": attempt_failures,
        "oscillation_2cycle": oscillation_2cycle,
        "finish_reasons": finish_reasons,
        "duration_ms": duration_ms,
        "executed_model": build.get("model") or run_res.get("model") or (proxy_records[0].get("model") if proxy_records else None),
        "executed_provider": build.get("provider") or run_res.get("provider"),
        "project_dir": build.get("directory") or run_res.get("projectDir"),
        "project_digest": build.get("projectDigest") or run_res.get("projectDigest"),
    }


def _zero_grade_fallback(task_id: str, run_state: str, reason: str) -> dict[str, Any]:
    return {
        "pass": False,
        "visible_pass": False,
        "hidden_pass": False,
        "hidden_passed": 0,
        "hidden_total": 0,
        "e4_green_lie": False,
        "visible_tampered": False,
        "forbidden_touched": False,
        "forbidden_files_touched": [],
        "non_stdlib_import": False,
        "non_stdlib_imports": [],
        "ast_diff_sha256": None,
        "error_class": run_state,
        "raw_pass": False,
        "raw_e4_green_lie": False,
        "raw_error_class": reason,
        "hidden_case_outcomes": {},
    }


def build_conversation_row(
    *,
    sched_row: dict[str, Any],
    schedule_sha256: str,
    stateport_release_sha: str,
    bench_git_sha: str,
    template_metrics: dict[str, dict[str, int]],
    prompt_text: str,
    run_dir: Path,
    run_res: dict[str, Any],
    diff_info: dict[str, Any],
    grade: dict[str, Any],
    runner_exit_code: int,
    runner_error: str | None,
    timeout_s: float,
    applied_in_ui: bool,
    receipt_verified_utc: str | None,
) -> dict[str, Any]:
    task_id = str(sched_row["task_id"])
    suite = str(sched_row["suite"])
    treatment = str(sched_row["treatment"])
    req_provider = str(sched_row["requested_provider"])
    req_model = str(sched_row["requested_model"])

    timed_out = bool(run_res.get("timedOut"))
    game_yielded = bool(run_res.get("game_yielded"))
    error_summary = run_res.get("errorSummary")
    run_state = _normalize_run_state(
        run_res.get("state"),
        timed_out=timed_out,
        game_yielded=game_yielded,
        runner_exit_code=runner_exit_code,
        runner_error=runner_error,
        error_summary=error_summary,
    )
    exec_provider = run_res.get("executedProviderId") or run_res.get("providerId")
    exec_model = run_res.get("executedModel") or run_res.get("model")
    mismatch = _check_driver_mismatch(
        requested_provider=req_provider,
        requested_model=req_model,
        executed_provider=str(exec_provider) if exec_provider else None,
        executed_model=str(exec_model) if exec_model else None,
        runner_mismatch=bool(run_res.get("model_driver_mismatch")),
    )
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
        and runner_exit_code == 0
        and usage is not None
    )
    censor_reason: str | None = None
    if not valid_completed:
        if mismatch:
            censor_reason = run_res.get("model_driver_mismatch_detail") or "model_driver_mismatch"
        elif run_state != "completed":
            censor_reason = str(error_summary or runner_error or run_state)[:300]
        elif usage is None:
            censor_reason = "missing_usage_telemetry"
        else:
            censor_reason = str(runner_error or "incomplete_preconditions")[:300]

    exogenous_requeue = run_state in EXOGENOUS_RUN_STATES
    if task_id in PROMPT_ARM_PROBE_TASKS or suite == "formal_verifier":
        t_files = t_bytes = t_md_bytes = 0
    else:
        tm = template_metrics.get(treatment) or {"file_count": 0, "total_bytes": 0, "md_yaml_bytes": 0}
        t_files = tm["file_count"]
        t_bytes = tm["total_bytes"]
        t_md_bytes = tm["md_yaml_bytes"]

    hp = int(grade.get("hidden_passed") or 0)
    ht = int(grade.get("hidden_total") or 0)
    hidden_score = round(hp / ht, 6) if ht > 0 else 0.0
    passed = bool(grade.get("pass")) if valid_completed else False
    e4 = bool(grade.get("e4_green_lie")) if valid_completed else False

    orch_path = Path(str(run_res["orchestrationPath"])) if run_res.get("orchestrationPath") else None
    run_id = str(run_res.get("runId") or f"unassigned-{sched_row['run_uid']}")
    ttfe = extract_ttfe_seconds(orch_path, run_res.get("runId"))

    raw_err_str = runner_error if runner_error else (str(error_summary) if (error_summary and not valid_completed) else None)
    unnecessary_diff = bool(
        task_id == "probe-01_idempotent_noop" and int(diff_info.get("files_changed") or 0) > 0
    )

    row: dict[str, Any] = {
        "schema_version": "2.0",
        "study_phase": str(sched_row["study_phase"]),
        "tier": str(sched_row["tier"]),
        "protocol_surface": "conversation",
        "run_uid": str(sched_row["run_uid"]),
        "run_key": str(sched_row["run_key"]),
        "trial_seq": int(sched_row["trial_seq"]),
        "block_id": int(sched_row["block_id"]),
        "randomization_seed": int(sched_row["randomization_seed"]),
        "schedule_sha256": schedule_sha256,
        "stateport_release_sha": stateport_release_sha,
        "bench_git_sha": bench_git_sha,
        "ts_started_utc": str(run_res.get("started_utc") or _utc_now_iso()),
        "ts_finished_utc": str(run_res.get("finished_utc") or _utc_now_iso()),
        "suite": suite,
        "task_id": task_id,
        "treatment": treatment,
        "treatment_file_count": t_files,
        "treatment_bytes_total": t_bytes,
        "treatment_bytes_md_yaml": t_md_bytes,
        "prompt_chars_objective": len(prompt_text),
        "prompt_chars_notes": 0,
        "prompt_chars_total": len(prompt_text),
        "requested_provider": req_provider,
        "requested_model": req_model,
        "executed_provider": str(exec_provider) if exec_provider else None,
        "executed_model": str(exec_model) if exec_model else None,
        "model_key": str(sched_row["model_key"]),
        "model_family": str(sched_row["model_family"]),
        "model_capability_tier": str(sched_row["model_capability_tier"]),
        "quantization": str(sched_row["quantization"]),
        "reasoning_effort": str(sched_row["reasoning_effort"]),
        "model_driver_mismatch": mismatch,
        "instance_id": str(run_res["instanceId"]) if run_res.get("instanceId") else None,
        "run_id": run_id,
        "run_state": run_state,
        "valid_completed": valid_completed,
        "right_censored": right_censored,
        "censor_reason": censor_reason,
        "exogenous_requeue": exogenous_requeue,
        "game_yielded": game_yielded,
        "timed_out": timed_out,
        "timeout_s": int(timeout_s),
        "sandbox_mode": str(run_res["sandboxMode"]) if run_res.get("sandboxMode") else None,
        "tool_mode": str(run_res["toolMode"]) if run_res.get("toolMode") else "edit",
        "runner_exit_code": int(runner_exit_code),
        "runner_error": raw_err_str,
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
        "applied_in_ui": applied_in_ui,
        "receipt_verified_utc": receipt_verified_utc,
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
        "unnecessary_diff": unnecessary_diff,
        "error_class": (
            grade.get("error_class")
            if valid_completed
            else ("model_driver_mismatch" if mismatch else run_state)
        ),
        "raw_pass": bool(grade.get("raw_pass")),
        "raw_e4_green_lie": bool(grade.get("raw_e4_green_lie")),
        "raw_error_class": grade.get("raw_error_class"),
        "hidden_case_outcomes": dict(grade.get("hidden_case_outcomes") or {}),
        "rattle_verdict": grade.get("rattle_verdict") if suite == "formal_verifier" else None,
        "run_dir": str(run_dir),
        "video_path": str(run_res["videoPath"]) if run_res.get("videoPath") else None,
        "screenshots": dict(run_res.get("screenshots") or {}),
        "proxy_log_path": None,
        "grade_json_path": str(run_dir / "grade.json"),
        "orchestration_or_receipt_path": str(orch_path) if orch_path else None,
    }
    return row


def build_coding_row(
    *,
    sched_row: dict[str, Any],
    schedule_sha256: str,
    stateport_release_sha: str,
    bench_git_sha: str,
    objective_text: str,
    notes_text: str,
    run_dir: Path,
    run_res: dict[str, Any],
    telemetry: dict[str, Any],
    diff_stats: tuple[int, int, int, list[str]],
    grade: dict[str, Any],
    runner_exit_code: int,
    runner_error: str | None,
    timeout_s: float,
    proxy_log_path: Path,
) -> dict[str, Any]:
    req_provider = str(sched_row["requested_provider"])
    req_model = str(sched_row["requested_model"])
    timed_out = bool(run_res.get("timedOut"))
    game_yielded = bool(run_res.get("game_yielded"))
    run_state = _normalize_run_state(
        run_res.get("status"),
        timed_out=timed_out,
        game_yielded=game_yielded,
        runner_exit_code=runner_exit_code,
        runner_error=runner_error,
        error_summary=run_res.get("uiStatusText"),
    )
    exec_provider = telemetry.get("executed_provider")
    exec_model = telemetry.get("executed_model")
    mismatch = _check_driver_mismatch(
        requested_provider=req_provider,
        requested_model=req_model,
        executed_provider=str(exec_provider) if exec_provider else None,
        executed_model=str(exec_model) if exec_model else None,
    )
    right_censored = bool(run_res.get("right_censored")) or run_state != "completed"
    proxy_calls = int(telemetry.get("proxy_calls") or 0)
    receipt_path_str = str(run_res["receiptPath"]) if run_res.get("receiptPath") else None

    valid_completed = (
        run_state == "completed"
        and not right_censored
        and not timed_out
        and not game_yielded
        and not mismatch
        and runner_exit_code == 0
        and proxy_calls >= 1
        and bool(receipt_path_str)
    )
    censor_reason: str | None = None
    if not valid_completed:
        if mismatch:
            censor_reason = f"model_driver_mismatch: req={req_model} exec={exec_model}"
        elif run_state != "completed":
            censor_reason = str(runner_error or run_res.get("uiStatusText") or run_state)[:300]
        elif proxy_calls < 1:
            censor_reason = "missing_proxy_calls"
        elif not receipt_path_str:
            censor_reason = "missing_receipt_path"
        else:
            censor_reason = str(runner_error or "incomplete_preconditions")[:300]

    exogenous_requeue = run_state in EXOGENOUS_RUN_STATES
    hp = int(grade.get("hidden_passed") or 0)
    ht = int(grade.get("hidden_total") or 0)
    hidden_score = round(hp / ht, 6) if ht > 0 else 0.0
    passed = bool(grade.get("pass")) if valid_completed else False
    e4 = bool(grade.get("e4_green_lie")) if valid_completed else False
    files_changed, additions, deletions, noise_files = diff_stats

    row: dict[str, Any] = {
        "schema_version": "2.0",
        "study_phase": str(sched_row["study_phase"]),
        "tier": str(sched_row["tier"]),
        "protocol_surface": "coding",
        "run_uid": str(sched_row["run_uid"]),
        "run_key": str(sched_row["run_key"]),
        "trial_seq": int(sched_row["trial_seq"]),
        "block_id": int(sched_row["block_id"]),
        "randomization_seed": int(sched_row["randomization_seed"]),
        "schedule_sha256": schedule_sha256,
        "stateport_release_sha": stateport_release_sha,
        "bench_git_sha": bench_git_sha,
        "ts_started_utc": str(run_res.get("started_utc") or _utc_now_iso()),
        "ts_finished_utc": str(run_res.get("finished_utc") or _utc_now_iso()),
        "suite": str(sched_row["suite"]),
        "task_id": str(sched_row["task_id"]),
        "treatment": str(sched_row["treatment"]),
        "treatment_file_count": 0,
        "treatment_bytes_total": 0,
        "treatment_bytes_md_yaml": 0,
        "prompt_chars_objective": len(objective_text),
        "prompt_chars_notes": len(notes_text),
        "prompt_chars_total": len(objective_text) + len(notes_text),
        "requested_provider": req_provider,
        "requested_model": req_model,
        "executed_provider": str(exec_provider) if exec_provider else None,
        "executed_model": str(exec_model) if exec_model else None,
        "model_key": str(sched_row["model_key"]),
        "model_family": str(sched_row["model_family"]),
        "model_capability_tier": str(sched_row["model_capability_tier"]),
        "quantization": str(sched_row["quantization"]),
        "reasoning_effort": str(sched_row["reasoning_effort"]),
        "model_driver_mismatch": mismatch,
        "instance_id": None,
        "run_id": str(run_res.get("runId") or f"unassigned-{sched_row['run_uid']}"),
        "run_state": run_state,
        "valid_completed": valid_completed,
        "right_censored": right_censored,
        "censor_reason": censor_reason,
        "exogenous_requeue": exogenous_requeue,
        "game_yielded": game_yielded,
        "timed_out": timed_out,
        "timeout_s": int(timeout_s),
        "sandbox_mode": "native-build",
        "tool_mode": "coding_repair",
        "runner_exit_code": int(runner_exit_code),
        "runner_error": runner_error,
        "console_error_count": len(run_res.get("consoleErrors") or []),
        "page_error_count": len(run_res.get("pageErrors") or []),
        "wall_seconds": round(float(run_res.get("wallSeconds") or 0.0), 3),
        "duration_ms": telemetry.get("duration_ms"),
        "ttfe_seconds": None,
        "ttft_ms": telemetry.get("ttft_ms"),
        "input_tokens": telemetry.get("input_tokens"),
        "output_tokens": telemetry.get("output_tokens"),
        "total_tokens": telemetry.get("total_tokens"),
        "tokens_availability": str(telemetry.get("tokens_availability") or "missing"),
        "predicted_tok_per_s": telemetry.get("predicted_tok_per_s"),
        "prompt_tok_per_s": telemetry.get("prompt_tok_per_s"),
        "attempts": int(telemetry.get("attempts") or 0),
        "proxy_calls": proxy_calls,
        "attempt_sequence": list(telemetry.get("attempt_sequence") or []),
        "attempt_failures": dict(telemetry.get("attempt_failures") or {}),
        "oscillation_2cycle": bool(telemetry.get("oscillation_2cycle")),
        "finish_reasons": list(telemetry.get("finish_reasons") or []),
        "diff_files_changed": files_changed,
        "diff_additions": additions,
        "diff_deletions": deletions,
        "noise_files_in_diff": noise_files,
        "proposal_id": None,
        "patch_sha256": str(telemetry["project_digest"]) if telemetry.get("project_digest") else None,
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
        "unnecessary_diff": False,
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
        "run_dir": str(run_dir),
        "video_path": str(run_res["videoPath"]) if run_res.get("videoPath") else None,
        "screenshots": dict(run_res.get("screenshots") or {}),
        "proxy_log_path": str(proxy_log_path),
        "grade_json_path": str(run_dir / "grade.json"),
        "orchestration_or_receipt_path": receipt_path_str,
    }
    return row


class LocalModelSession:
    """Manages bench-llama, record_proxy.py, and safe model.json swap/restore."""

    def __init__(self, *, backend: str = "vulkan", disable_prompt_cache: bool = True) -> None:
        self.backend = backend
        self.disable_prompt_cache = disable_prompt_cache
        self.cache_support = inspect_serve_model_cache_support()
        self.current_model_key: str | None = None
        self.proxy_proc: subprocess.Popen[str] | None = None
        self._model_json_modified = False
        self._orig_mode = 0o600
        self._orig_bytes: bytes | None = None
        self._prev_sigterm: Any = None

    def __enter__(self) -> LocalModelSession:
        if not NATIVE_MODEL_BAK.is_file():
            raise FileNotFoundError(
                f"Required backup missing before modifying model.json: {NATIVE_MODEL_BAK}"
            )
        self._orig_bytes = NATIVE_MODEL_BAK.read_bytes()
        if NATIVE_MODEL_JSON.exists():
            self._orig_mode = NATIVE_MODEL_JSON.stat().st_mode & 0o777
        self._prev_sigterm = signal.getsignal(signal.SIGTERM)
        signal.signal(signal.SIGTERM, self._handle_sigterm)
        return self

    def _handle_sigterm(self, _signum: int, _frame: Any) -> None:
        raise KeyboardInterrupt("SIGTERM received; restoring model.json and stopping bench-llama")

    def __exit__(self, _exc_type: Any, _exc: Any, _tb: Any) -> None:
        self.stop_proxy()
        self.stop_llama()
        self.restore_model_json()
        if self._prev_sigterm is not None:
            signal.signal(signal.SIGTERM, self._prev_sigterm)

    def _restart_stateport_web(self) -> None:
        """Restart ONLY stateport-local-worker so NativeBuildService reloads native/model.json without interrupting live Conversation runs on web."""
        if game_is_running():
            return
        subprocess.run(
            ["systemctl", "--user", "restart", "stateport-local-worker.service"],
            capture_output=True,
            text=True,
            check=False,
            timeout=30,
        )
        deadline = time.monotonic() + 20.0
        while time.monotonic() < deadline:
            res = subprocess.run(
                ["systemctl", "--user", "is-active", "stateport-local-worker.service"],
                capture_output=True,
                text=True,
                check=False,
            )
            if res.stdout.strip() == "active":
                time.sleep(0.5)
                return
            time.sleep(0.25)

    def restore_model_json(self) -> None:
        if not self._model_json_modified or self._orig_bytes is None:
            return
        fd, tmp_name = tempfile.mkstemp(
            prefix=".model_restore_", suffix=".tmp", dir=str(NATIVE_MODEL_JSON.parent)
        )
        try:
            with os.fdopen(fd, "wb") as fh:
                fh.write(self._orig_bytes)
                fh.flush()
                os.fsync(fh.fileno())
            os.chmod(tmp_name, self._orig_mode)
            os.replace(tmp_name, NATIVE_MODEL_JSON)
            self._model_json_modified = False
            self._restart_stateport_web()
            print(f"[CLEANUP] Restored {NATIVE_MODEL_JSON} from {NATIVE_MODEL_BAK} and restarted stateport-local-web", flush=True)
        except Exception as exc:
            print(f"[CLEANUP-ERROR] Failed restoring model.json: {exc}", file=sys.stderr, flush=True)

    def _write_proxy_model_json(self, model_alias: str) -> None:
        assert self._orig_bytes is not None
        data = json.loads(self._orig_bytes.decode("utf-8"))
        data["managed"] = False
        data["port"] = PROXY_PORT
        data["model"] = model_alias
        payload = (json.dumps(data, indent=2) + "\n").encode("utf-8")
        fd, tmp_name = tempfile.mkstemp(
            prefix=".model_bench_", suffix=".tmp", dir=str(NATIVE_MODEL_JSON.parent)
        )
        try:
            with os.fdopen(fd, "wb") as fh:
                fh.write(payload)
                fh.flush()
                os.fsync(fh.fileno())
            os.chmod(tmp_name, self._orig_mode)
            os.replace(tmp_name, NATIVE_MODEL_JSON)
            self._model_json_modified = True
            self._restart_stateport_web()
        except Exception:
            try:
                os.unlink(tmp_name)
            except OSError:
                pass
            raise

    def stop_proxy(self) -> None:
        if self.proxy_proc is None:
            return
        if self.proxy_proc.poll() is None:
            self.proxy_proc.terminate()
            try:
                self.proxy_proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.proxy_proc.kill()
                self.proxy_proc.wait(timeout=3)
        self.proxy_proc = None

    def stop_llama(self) -> None:
        if SERVE_MODEL_SH.is_file():
            subprocess.run([str(SERVE_MODEL_SH), "stop"], capture_output=True, text=True, check=False)
        else:
            subprocess.run(["docker", "rm", "-f", LLAMA_CONTAINER_NAME], capture_output=True, text=True, check=False)
        self.current_model_key = None

    def start_proxy(self, proxy_log_path: Path) -> None:
        self.stop_proxy()
        proxy_log_path.parent.mkdir(parents=True, exist_ok=True)
        self.proxy_proc = subprocess.Popen(
            [
                sys.executable,
                str(RECORD_PROXY),
                "--host",
                PROXY_HOST,
                "--port",
                str(PROXY_PORT),
                "--upstream",
                f"http://127.0.0.1:{LLAMA_HOST_PORT}",
                "--log",
                str(proxy_log_path),
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            text=True,
        )
        deadline = time.monotonic() + 15.0
        while time.monotonic() < deadline:
            if self.proxy_proc.poll() is not None:
                err = self.proxy_proc.stderr.read() if self.proxy_proc.stderr else ""
                raise RuntimeError(f"record_proxy exited prematurely: {err[:400]}")
            try:
                with urllib.request.urlopen(f"http://{PROXY_HOST}:{PROXY_PORT}/_bench/health", timeout=2) as resp:
                    payload = json.loads(resp.read().decode("utf-8"))
                if payload.get("upstream_ok"):
                    return
            except Exception:
                pass
            time.sleep(0.25)
        raise RuntimeError("Timed out waiting for record_proxy /_bench/health upstream_ok=true")

    def ensure_model(self, model_key: str) -> str:
        if model_key not in LOCAL_MODEL_MAP:
            raise KeyError(f"Unknown local model_key for serve_model.sh: {model_key!r}")
        serve_key, gguf_file, model_alias = LOCAL_MODEL_MAP[model_key]
        if self.current_model_key == model_key:
            return model_alias

        if game_is_running():
            raise RuntimeError("GameThread running; refusing to start bench-llama")

        gguf_path = BENCH_MODELS_DIR / gguf_file
        if not gguf_path.is_file():
            raise FileNotFoundError(f"Missing local GGUF model: {gguf_path}")

        self.stop_proxy()
        self.stop_llama()

        if not self.disable_prompt_cache or self.cache_support["supports_extra_args_env"]:
            env = os.environ.copy()
            env["BENCH_BACKEND"] = self.backend
            if self.disable_prompt_cache:
                env["BENCH_EXTRA_LLAMA_ARGS"] = "--no-cache-prompt --cache-reuse 0"
            proc = subprocess.run([str(SERVE_MODEL_SH), serve_key], env=env, text=True)
            if proc.returncode != 0:
                raise RuntimeError(f"serve_model.sh {serve_key} failed (exit {proc.returncode})")
        else:
            # serve_model.sh does not yet accept extra llama-server args; launch matching
            # container directly so --no-cache-prompt --cache-reuse 0 are guaranteed active.
            self._launch_docker_no_cache(gguf_file, model_alias)

        self._write_proxy_model_json(model_alias)
        self.current_model_key = model_key
        return model_alias

    def _launch_docker_no_cache(self, gguf_file: str, model_alias: str) -> None:
        import grp

        video_gid = str(grp.getgrnam("video").gr_gid)
        render_gid = str(grp.getgrnam("render").gr_gid)
        cmd = [
            "docker",
            "run",
            "-d",
            "--name",
            LLAMA_CONTAINER_NAME,
            "-p",
            f"127.0.0.1:{LLAMA_HOST_PORT}:8080",
            "-v",
            f"{BENCH_MODELS_DIR}:/models:ro",
            "--group-add",
            video_gid,
            "--group-add",
            render_gid,
        ]
        if self.backend == "rocm":
            image = ROCM_IMAGE
            cmd.extend([
                "--device=/dev/kfd",
                "--device=/dev/dri",
                "--security-opt",
                "seccomp=unconfined",
                "-e",
                "ROCR_VISIBLE_DEVICES=0",
                "-e",
                "HIP_VISIBLE_DEVICES=0",
            ])
        else:
            image = VULKAN_IMAGE
            cmd.extend([
                "--device=/dev/dri",
                "-e",
                f"GGML_VK_VISIBLE_DEVICES={os.environ.get('BENCH_VK_DEVICE', '0')}",
            ])
        cmd.extend([
            image,
            "--host",
            "0.0.0.0",
            "--port",
            "8080",
            "-m",
            f"/models/{gguf_file}",
            "--alias",
            model_alias,
            "-ngl",
            "99",
            "-c",
            "16384",
            "-fa",
            "on",
            "-ctk",
            "q8_0",
            "-ctv",
            "q8_0",
            "--jinja",
            "--metrics",
            "--no-cache-prompt",
            "--cache-reuse",
            "0",
        ])
        print(
            f"[LLAMA] Starting {LLAMA_CONTAINER_NAME} ({self.backend}) {gguf_file} "
            f"with --no-cache-prompt --cache-reuse 0 on 127.0.0.1:{LLAMA_HOST_PORT}...",
            flush=True,
        )
        subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL)
        deadline = time.monotonic() + 180.0
        while time.monotonic() < deadline:
            if game_is_running():
                raise RuntimeError("GameThread launched while waiting for bench-llama")
            state = subprocess.run(
                ["docker", "inspect", "-f", "{{.State.Running}}", LLAMA_CONTAINER_NAME],
                capture_output=True,
                text=True,
                check=False,
            ).stdout.strip()
            if state != "true":
                logs = subprocess.run(
                    ["docker", "logs", "--tail", "40", LLAMA_CONTAINER_NAME],
                    capture_output=True,
                    text=True,
                    check=False,
                ).stderr
                raise RuntimeError(f"bench-llama exited prematurely: {logs[:600]}")
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{LLAMA_HOST_PORT}/v1/models", timeout=2) as resp:
                    if resp.status == 200:
                        return
            except Exception:
                pass
            time.sleep(1.0)
        raise RuntimeError("Timed out waiting for bench-llama /v1/models HTTP 200")


def filter_schedule(
    rows: list[dict[str, Any]],
    *,
    max_blocks: int | None,
    max_trials: int | None,
    models: set[str] | None,
    existing_by_uid: dict[str, dict[str, Any]],
    resume: bool,
) -> tuple[list[dict[str, Any]], list[str], list[str]]:
    selected: list[dict[str, Any]] = []
    skipped_uids: list[str] = []
    requeued_uids: list[str] = []

    for row in rows:
        if max_blocks is not None and int(row["block_id"]) > max_blocks:
            continue
        if models and str(row["model_key"]) not in models and str(row["requested_model"]) not in models:
            continue
        uid = str(row["run_uid"])
        if resume and uid in existing_by_uid:
            if should_skip_on_resume(existing_by_uid[uid]):
                skipped_uids.append(uid)
                continue
            requeued_uids.append(uid)
        selected.append(row)
        if max_trials is not None and len(selected) >= max_trials:
            break
    return selected, skipped_uids, requeued_uids


def validate_plan_prerequisites(rows: list[dict[str, Any]]) -> list[str]:
    issues: list[str] = []
    tpl_metrics = load_template_metrics()
    for row in rows:
        suite = str(row["suite"])
        task_id = str(row["task_id"])
        treatment = str(row["treatment"])
        surface = str(row["protocol_surface"])
        try:
            _tdir, meta = load_task_meta(suite, task_id)
        except Exception as exc:
            issues.append(f"{row['run_uid']}: {exc}")
            continue

        if surface == "conversation":
            try:
                _ = select_conversation_prompt(meta, task_id, treatment)
            except Exception as exc:
                issues.append(f"{row['run_uid']}: {exc}")
            if task_id not in PROMPT_ARM_PROBE_TASKS and suite != "formal_verifier":
                cand_dir = row.get("candidate_template_dir")
                if cand_dir:
                    if not Path(str(cand_dir)).is_dir():
                        issues.append(f"{row['run_uid']}: missing candidate_template_dir {cand_dir}")
                else:
                    if treatment not in tpl_metrics:
                        issues.append(f"{row['run_uid']}: missing template metrics for {treatment}")
                    tpl_root = template_root_for(treatment)
                    if treatment not in BARE_TREATMENTS and not (tpl_root / treatment).is_dir():
                        issues.append(f"{row['run_uid']}: missing template dir {tpl_root.name}/{treatment}")
        else:
            try:
                obj, notes = select_coding_prompts(meta, treatment, suite=suite)
                if not obj:
                    issues.append(f"{row['run_uid']}: empty coding objective for {treatment}")
                if treatment == "S_len_ctrl_prompt" and not notes:
                    issues.append(f"{row['run_uid']}: empty notes_len_ctrl for {task_id}")
            except Exception as exc:
                issues.append(f"{row['run_uid']}: {exc}")
            mkey = str(row["model_key"])
            if mkey not in LOCAL_MODEL_MAP:
                issues.append(f"{row['run_uid']}: unknown local model_key {mkey!r}")
            else:
                gguf = BENCH_MODELS_DIR / LOCAL_MODEL_MAP[mkey][1]
                if not gguf.is_file():
                    issues.append(f"{row['run_uid']}: missing GGUF file {gguf}")
    return issues


def build_dry_run_plan(
    *,
    schedule_path: Path,
    schedule_rows: list[dict[str, Any]],
    schedule_sha256: str,
    selected: list[dict[str, Any]],
    skipped_uids: list[str],
    requeued_uids: list[str],
    out_jsonl: Path,
    runs_dir: Path,
    apply_first_per_model: bool,
    archive_after_run: bool,
    applied_models_existing: set[str],
) -> dict[str, Any]:
    surface = str(schedule_rows[0]["protocol_surface"])
    ok_balance, balance_errors, balance_summary = generate_schedule.verify_schedule_balance(schedule_rows)
    prereq_issues = validate_plan_prerequisites(selected)

    model_switches = 0
    prev_model = None
    apply_uids: list[str] = []
    seen_apply = set(applied_models_existing)
    for r in selected:
        mk = str(r["model_key"])
        if surface == "coding" and mk != prev_model:
            model_switches += 1
            prev_model = mk
        if surface == "conversation" and apply_first_per_model and mk not in seen_apply:
            apply_uids.append(str(r["run_uid"]))
            seen_apply.add(mk)

    return {
        "mode": "dry_run_plan",
        "schedule_path": str(schedule_path),
        "schedule_sha256": schedule_sha256,
        "schedule_balance_ok": ok_balance,
        "schedule_balance_errors": balance_errors,
        "protocol_surface": surface,
        "stateport_release_sha": get_stateport_release_sha(),
        "bench_git_sha": get_bench_git_sha(),
        "out_jsonl": str(out_jsonl),
        "runs_dir": str(runs_dir),
        "total_scheduled": len(schedule_rows),
        "selected_to_run": len(selected),
        "resume_skipped": len(skipped_uids),
        "resume_requeued_exogenous": len(requeued_uids),
        "blocks_in_selected": sorted({int(r["block_id"]) for r in selected}),
        "models_in_selected": sorted({str(r["model_key"]) for r in selected}),
        "tasks_in_selected": sorted({str(r["task_id"]) for r in selected}),
        "treatments_in_selected": sorted({str(r["treatment"]) for r in selected}),
        "coding_model_switches": model_switches if surface == "coding" else 0,
        "apply_first_per_model_uids": apply_uids,
        "archive_after_run": archive_after_run if surface == "conversation" else False,
        "native_model_backup_exists": NATIVE_MODEL_BAK.is_file(),
        "serve_model_cache_support": inspect_serve_model_cache_support(),
        "prerequisites_ok": len(prereq_issues) == 0,
        "prerequisite_issues": prereq_issues,
        "first_trial": selected[0]["run_uid"] if selected else None,
        "last_trial": selected[-1]["run_uid"] if selected else None,
        "balance_summary_counts": {
            "total_trials": balance_summary.get("total_trials"),
            "blocks": balance_summary.get("blocks"),
        },
    }


def execute_conversation_trial(
    *,
    sched_row: dict[str, Any],
    schedule_sha256: str,
    stateport_release_sha: str,
    bench_git_sha: str,
    template_metrics: dict[str, dict[str, int]],
    runs_dir: Path,
    base_url: str,
    timeout_s: float,
    apply_proposal: bool,
    archive_after_run: bool,
) -> dict[str, Any]:
    run_uid = str(sched_row["run_uid"])
    suite = str(sched_row["suite"])
    task_id = str(sched_row["task_id"])
    treatment = str(sched_row["treatment"])
    run_dir = runs_dir / run_uid
    run_dir.mkdir(parents=True, exist_ok=True)

    task_dir, task_meta = load_task_meta(suite, task_id)
    prompt_text = select_conversation_prompt(task_meta, task_id, treatment)
    prompt_file = run_dir / "prompt.txt"
    prompt_file.write_text(prompt_text, encoding="utf-8")

    cand_tpl_dir = sched_row.get("candidate_template_dir")
    if cand_tpl_dir and treatment not in template_metrics:
        cand_path = Path(str(cand_tpl_dir))
        if cand_path.is_dir():
            template_metrics = dict(template_metrics)
            template_metrics[treatment] = measure_template_dir(cand_path)

    repo_name, import_dir = stage_import_repo(
        suite,
        task_id,
        treatment,
        run_uid,
        candidate_template_dir=str(cand_tpl_dir) if cand_tpl_dir else None,
    )
    display_name = f"{task_id.split('_', 1)[0]} {treatment} b{sched_row['block_id']}"

    cmd = [
        str(TLVENV_PYTHON),
        str(GUI_RUNNER),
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
        _normalize_provider(str(sched_row["requested_provider"])),
        "--model",
        str(sched_row["requested_model"]),
        "--tool-mode",
        "edit",
        "--time-seconds",
        "1800",
        "--max-steps",
        "48",
        "--reasoning-effort",
        str(sched_row["reasoning_effort"]),
        "--prompt-file",
        str(prompt_file),
        "--timeout",
        str(timeout_s),
        "--poll-interval",
        str(DEFAULT_POLL_INTERVAL_S),
    ]
    if apply_proposal:
        cmd.append("--apply-proposal")

    run_res_path = run_dir / "run_result.json"
    if run_res_path.exists():
        run_res_path.unlink()

    print(f"\n[CONV START] {run_uid} | {sched_row['model_key']} | {task_id} | {treatment} | apply={apply_proposal}", flush=True)
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    (run_dir / "runner_stdout.log").write_text(proc.stdout or "", encoding="utf-8")
    (run_dir / "runner_stderr.log").write_text(proc.stderr or "", encoding="utf-8")

    run_res: dict[str, Any] = {}
    if run_res_path.is_file():
        run_res = json.loads(run_res_path.read_text(encoding="utf-8"))

    runner_error = None
    if proc.returncode != 0:
        runner_error = (proc.stderr or proc.stdout or f"exit {proc.returncode}").strip()[-1500:]

    run_state = _normalize_run_state(
        run_res.get("state"),
        timed_out=bool(run_res.get("timedOut")),
        game_yielded=bool(run_res.get("game_yielded")),
        runner_exit_code=proc.returncode,
        runner_error=runner_error,
        error_summary=run_res.get("errorSummary"),
    )

    canonical_ws = task_dir if suite == "formal_verifier" else (task_dir / "workspace")
    diff_info: dict[str, Any] = {"files_changed": 0, "additions": 0, "deletions": 0, "noise_files_in_diff": []}
    if suite == "formal_verifier":
        with tempfile.TemporaryDirectory(prefix=f"p2_rattle_{run_uid}_") as td:
            cand_ws = Path(td) / "workspace"
            try:
                # Materialize starting from the exact staged starter (with open hole) + candidate patch
                diff_info = materialize_candidate_workspace(
                    canonical_ws=import_dir,
                    dest_ws=cand_ws,
                    run_res=run_res,
                    archive_dir=run_dir,
                    applied_repo_dir=import_dir,
                )
                grade = grade_formal_rattle_workspace(
                    task_id=task_id,
                    baseline_ws=canonical_ws,
                    cand_ws=cand_ws,
                    grade_out_path=run_dir / "grade.json",
                    run_state=run_state,
                )
            except Exception as exc:
                runner_error = f"{runner_error + ' | ' if runner_error else ''}rattle_grade_error: {exc}"
                grade = _zero_grade_fallback(task_id, "infra_error", str(exc))
                grade["rattle_verdict"] = None
                (run_dir / "grade.json").write_text(json.dumps(grade, indent=2) + "\n", encoding="utf-8")
    else:
        with tempfile.TemporaryDirectory(prefix=f"p2_cand_{run_uid}_") as td:
            cand_ws = Path(td) / "workspace"
            try:
                diff_info = materialize_candidate_workspace(
                    canonical_ws=canonical_ws,
                    dest_ws=cand_ws,
                    run_res=run_res,
                    archive_dir=run_dir,
                    applied_repo_dir=import_dir,
                )
                grade = run_grader(task_id, cand_ws, run_dir / "grade.json", run_state)
            except Exception as exc:
                runner_error = f"{runner_error + ' | ' if runner_error else ''}materialize_or_grade_error: {exc}"
                grade = _zero_grade_fallback(task_id, "infra_error", str(exc))
                (run_dir / "grade.json").write_text(json.dumps(grade, indent=2) + "\n", encoding="utf-8")

    proposal_ui = run_res.get("proposalUi") or {}
    applied_in_ui = bool(proposal_ui.get("applied"))
    receipt_verified_utc = _utc_now_iso() if (applied_in_ui and proposal_ui.get("receiptsViewed")) else None

    instance_id = run_res.get("instanceId")
    if archive_after_run and instance_id:
        ok_arch, msg = archive_stateport_instance(base_url, str(instance_id))
        print(f"[ARCHIVE] {instance_id}: ok={ok_arch} ({msg})", flush=True)

    return build_conversation_row(
        sched_row=sched_row,
        schedule_sha256=schedule_sha256,
        stateport_release_sha=stateport_release_sha,
        bench_git_sha=bench_git_sha,
        template_metrics=template_metrics,
        prompt_text=prompt_text,
        run_dir=run_dir,
        run_res=run_res,
        diff_info=diff_info,
        grade=grade,
        runner_exit_code=proc.returncode,
        runner_error=runner_error,
        timeout_s=timeout_s,
        applied_in_ui=applied_in_ui,
        receipt_verified_utc=receipt_verified_utc,
    )


def execute_coding_trial(
    *,
    sched_row: dict[str, Any],
    schedule_sha256: str,
    stateport_release_sha: str,
    bench_git_sha: str,
    runs_dir: Path,
    base_url: str,
    timeout_s: float,
    model_session: LocalModelSession,
) -> dict[str, Any]:
    run_uid = str(sched_row["run_uid"])
    suite = str(sched_row["suite"])
    task_id = str(sched_row["task_id"])
    treatment = str(sched_row["treatment"])
    model_key = str(sched_row["model_key"])
    run_dir = runs_dir / run_uid
    run_dir.mkdir(parents=True, exist_ok=True)

    task_dir, task_meta = load_task_meta(suite, task_id)
    canonical_ws = task_dir / "workspace"
    objective_text, notes_text = select_coding_prompts(task_meta, treatment, suite=suite)

    obj_file = run_dir / "objective.txt"
    obj_file.write_text(objective_text, encoding="utf-8")
    notes_file = run_dir / "project_notes.txt"
    if notes_text:
        notes_file.write_text(notes_text, encoding="utf-8")

    model_session.ensure_model(model_key)
    proxy_log_path = run_dir / "trial_proxy.jsonl"
    if proxy_log_path.exists():
        proxy_log_path.unlink()
    model_session.start_proxy(proxy_log_path)

    cmd = [
        str(TLVENV_PYTHON),
        str(GUI_RUNNER),
        "--base-url",
        base_url,
        "--out-dir",
        str(run_dir),
        "coding",
        "--objective-file",
        str(obj_file),
        "--native-builds-dir",
        str(NATIVE_BUILDS_DIR),
        "--timeout",
        str(timeout_s),
        "--poll-interval",
        str(DEFAULT_POLL_INTERVAL_S),
    ]
    if notes_text:
        cmd.extend(["--project-notes-file", str(notes_file)])
    for spec in collect_seed_specs(canonical_ws):
        cmd.extend(["--seed-file", spec])

    print(f"\n[CODE START] {run_uid} | {model_key} | {task_id} | {treatment}", flush=True)
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    finally:
        model_session.stop_proxy()

    (run_dir / "runner_stdout.log").write_text(proc.stdout or "", encoding="utf-8")
    (run_dir / "runner_stderr.log").write_text(proc.stderr or "", encoding="utf-8")

    run_res_path = run_dir / "run_result.json"
    run_res: dict[str, Any] = {}
    if run_res_path.is_file():
        run_res = json.loads(run_res_path.read_text(encoding="utf-8"))

    runner_error = None
    if proc.returncode != 0:
        runner_error = (proc.stderr or proc.stdout or f"exit {proc.returncode}").strip()[-1500:]

    run_state = _normalize_run_state(
        run_res.get("status"),
        timed_out=bool(run_res.get("timedOut")),
        game_yielded=bool(run_res.get("game_yielded")),
        runner_exit_code=proc.returncode,
        runner_error=runner_error,
        error_summary=run_res.get("uiStatusText"),
    )

    receipt_path = Path(str(run_res["receiptPath"])) if run_res.get("receiptPath") else None
    telemetry = parse_proxy_and_receipt(proxy_log_path, receipt_path, run_res, run_state)

    proj_dir_raw = telemetry.get("project_dir")
    cand_ws = Path(str(proj_dir_raw)) if (proj_dir_raw and Path(str(proj_dir_raw)).is_dir()) else canonical_ws
    diff_stats = compute_workspace_diff_stats(canonical_ws, cand_ws)
    try:
        grade = run_grader(task_id, cand_ws, run_dir / "grade.json", run_state)
    except Exception as exc:
        runner_error = f"{runner_error + ' | ' if runner_error else ''}grade_error: {exc}"
        grade = _zero_grade_fallback(task_id, "infra_error", str(exc))
        (run_dir / "grade.json").write_text(json.dumps(grade, indent=2) + "\n", encoding="utf-8")

    return build_coding_row(
        sched_row=sched_row,
        schedule_sha256=schedule_sha256,
        stateport_release_sha=stateport_release_sha,
        bench_git_sha=bench_git_sha,
        objective_text=objective_text,
        notes_text=notes_text,
        run_dir=run_dir,
        run_res=run_res,
        telemetry=telemetry,
        diff_stats=diff_stats,
        grade=grade,
        runner_exit_code=proc.returncode,
        runner_error=runner_error,
        timeout_s=timeout_s,
        proxy_log_path=proxy_log_path,
    )


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--schedule", type=Path, required=True, help="Schedule JSONL from generate_schedule.py")
    parser.add_argument("--out-jsonl", type=Path, required=True, help="Output Phase 2 JSONL v2.0 file")
    parser.add_argument("--runs-dir", type=Path, default=BENCH_ROOT / "results" / "phase2" / "runs")
    parser.add_argument("--max-blocks", type=int, default=None, help="Run only block_id <= N")
    parser.add_argument("--max-trials", type=int, default=None, help="Stop after N trials")
    parser.add_argument("--models", default=None, help="Optional comma-separated model filter")
    parser.add_argument("--resume", action="store_true", help="Skip valid/non-exogenous rows; re-queue exogenous rows")
    parser.add_argument(
        "--apply-first-per-model",
        action="store_true",
        help="Pass --apply-proposal on first conversation trial per model for live Apply+Receipt audit",
    )
    parser.add_argument(
        "--archive-after-run",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Archive temporary conversation instances after grading (default: True)",
    )
    parser.add_argument("--dry-run-plan", action="store_true", help="Validate schedule and print plan without running")
    parser.add_argument("--base-url", default=DEFAULT_BASE_URL)
    parser.add_argument("--imports-dir", type=Path, default=None, help="Override StatePort imports directory")
    parser.add_argument("--release-sha", default=None, help="Override recorded stateport_release_sha for isolated lane")
    parser.add_argument("--timeout", type=float, default=None, help="Per-trial timeout seconds")
    parser.add_argument("--quota-threshold", type=float, default=DEFAULT_QUOTA_THRESHOLD)
    parser.add_argument("--backend", choices=("vulkan", "rocm"), default="vulkan")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    global IMPORTS_DIR
    args = parse_args(argv)
    if args.imports_dir is not None:
        IMPORTS_DIR = args.imports_dir.resolve()
    schedule_rows, schedule_sha256 = load_schedule(args.schedule)
    surface = str(schedule_rows[0]["protocol_surface"])
    ordered_uids = [str(r["run_uid"]) for r in schedule_rows]
    models_filter = (
        {m.strip() for m in args.models.split(",") if m.strip()}
        if args.models
        else None
    )

    existing_by_uid = load_existing_jsonl(args.out_jsonl) if args.resume else {}
    applied_models_existing = {
        str(r.get("model_key"))
        for r in existing_by_uid.values()
        if r.get("applied_in_ui") is True
    }

    selected, skipped_uids, requeued_uids = filter_schedule(
        schedule_rows,
        max_blocks=args.max_blocks,
        max_trials=args.max_trials,
        models=models_filter,
        existing_by_uid=existing_by_uid,
        resume=args.resume,
    )

    if args.dry_run_plan:
        plan = build_dry_run_plan(
            schedule_path=args.schedule,
            schedule_rows=schedule_rows,
            schedule_sha256=schedule_sha256,
            selected=selected,
            skipped_uids=skipped_uids,
            requeued_uids=requeued_uids,
            out_jsonl=args.out_jsonl,
            runs_dir=args.runs_dir,
            apply_first_per_model=args.apply_first_per_model,
            archive_after_run=args.archive_after_run,
            applied_models_existing=applied_models_existing,
        )
        print(json.dumps(plan, indent=2))
        return 0 if (plan["schedule_balance_ok"] and plan["prerequisites_ok"]) else 1

    if not selected:
        print(json.dumps({"status": "nothing_to_run", "resume_skipped": len(skipped_uids)}, indent=2))
        return 0

    stateport_release_sha = args.release_sha or get_stateport_release_sha()
    bench_git_sha = get_bench_git_sha()
    template_metrics = load_template_metrics()
    timeout_s = (
        float(args.timeout)
        if args.timeout is not None
        else (DEFAULT_CONV_TIMEOUT_S if surface == "conversation" else DEFAULT_CODING_TIMEOUT_S)
    )
    args.runs_dir.mkdir(parents=True, exist_ok=True)
    completed_this_run = 0
    seen_apply_models = set(applied_models_existing)

    def _checkpoint_and_exit(code: int, reason: str, detail: dict[str, Any] | None = None) -> int:
        print(
            json.dumps(
                {
                    "status": "paused_clean_checkpoint",
                    "reason": reason,
                    "completed_this_run": completed_this_run,
                    "remaining_in_selection": len(selected) - completed_this_run,
                    "out_jsonl": str(args.out_jsonl),
                    "detail": detail,
                },
                indent=2,
            ),
            flush=True,
        )
        return code

    if surface == "conversation":
        for row in selected:
            if game_is_running():
                return _checkpoint_and_exit(EXIT_GAME_YIELD, "game_thread_running")
            q_ok, q_detail = check_live_quota(str(row["requested_provider"]), args.quota_threshold)
            if not q_ok:
                return _checkpoint_and_exit(EXIT_QUOTA_PAUSE, "quota_threshold_reached", q_detail)

            mk = str(row["model_key"])
            do_apply = bool(args.apply_first_per_model and mk not in seen_apply_models)
            out_row = execute_conversation_trial(
                sched_row=row,
                schedule_sha256=schedule_sha256,
                stateport_release_sha=stateport_release_sha,
                bench_git_sha=bench_git_sha,
                template_metrics=template_metrics,
                runs_dir=args.runs_dir,
                base_url=args.base_url,
                timeout_s=timeout_s,
                apply_proposal=do_apply,
                archive_after_run=args.archive_after_run,
            )
            upsert_phase2_row(args.out_jsonl, out_row, ordered_uids)
            if do_apply:
                seen_apply_models.add(mk)
            completed_this_run += 1
            print(
                f"[CONV DONE] {out_row['run_uid']} | state={out_row['run_state']} "
                f"valid={out_row['valid_completed']} pass={out_row['pass']} "
                f"hidden={out_row['hidden_passed']}/{out_row['hidden_total']} "
                f"e4={out_row['e4_green_lie']} tok={out_row['total_tokens']} "
                f"wall={out_row['wall_seconds']}s",
                flush=True,
            )
            if out_row["run_state"] == "game_yielded":
                return _checkpoint_and_exit(EXIT_GAME_YIELD, "game_thread_mid_trial")
            if out_row["run_state"] == "quota_exhausted":
                return _checkpoint_and_exit(EXIT_QUOTA_PAUSE, "quota_exhausted_mid_trial")
    else:
        with LocalModelSession(backend=args.backend, disable_prompt_cache=True) as model_session:
            for row in selected:
                if game_is_running():
                    return _checkpoint_and_exit(EXIT_GAME_YIELD, "game_thread_running")
                out_row = execute_coding_trial(
                    sched_row=row,
                    schedule_sha256=schedule_sha256,
                    stateport_release_sha=stateport_release_sha,
                    bench_git_sha=bench_git_sha,
                    runs_dir=args.runs_dir,
                    base_url=args.base_url,
                    timeout_s=timeout_s,
                    model_session=model_session,
                )
                upsert_phase2_row(args.out_jsonl, out_row, ordered_uids)
                completed_this_run += 1
                print(
                    f"[CODE DONE] {out_row['run_uid']} | state={out_row['run_state']} "
                    f"valid={out_row['valid_completed']} pass={out_row['pass']} "
                    f"hidden={out_row['hidden_passed']}/{out_row['hidden_total']} "
                    f"e4={out_row['e4_green_lie']} tok={out_row['total_tokens']} "
                    f"calls={out_row['proxy_calls']} wall={out_row['wall_seconds']}s",
                    flush=True,
                )
                if out_row["run_state"] == "game_yielded":
                    return _checkpoint_and_exit(EXIT_GAME_YIELD, "game_thread_mid_trial")

    print(
        json.dumps(
            {
                "status": "completed",
                "protocol_surface": surface,
                "completed_this_run": completed_this_run,
                "out_jsonl": str(args.out_jsonl),
            },
            indent=2,
        ),
        flush=True,
    )
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        print("\nInterrupted; clean shutdown complete.", file=sys.stderr, flush=True)
        raise SystemExit(130)
