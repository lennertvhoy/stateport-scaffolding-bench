#!/usr/bin/env python3
"""Playwright GUI runner + WebM video recorder for live StatePort benchmarks.

Drives two StatePort surfaces end-to-end through headless Chromium while
recording full WebM videos and keyframe PNG screenshots — keeping the two
protocol surfaces (`#/app/:id/conversation` vs `#/coding`) strictly separate:

1. ``run_conversation_gui`` (`protocol_surface="conversation"`):
   - Optionally imports a local Git workspace from StatePort's ``imports/``
     directory via ``#/catalog`` -> "Import a repository" with a clean human-
     readable ``--display-name``.
   - Opens ``#/app/<instanceId>/conversation``, configures provider/model/
     toolMode/explicit reasoningEffort/isolation/budgets via the
     ``OrchestrationBar`` switcher, submits a prompt through ``composer-input`` /
     ``composer-send``, expands ``Show trace`` live during execution, waits for
     completion while checking ``pgrep -x GameThread``, captures ``04_result.png``
     unconditionally, clicks ``Review diff`` to capture ``05_diff_review.png``,
     and (when ``--apply-proposal`` is set) clicks ``Apply`` in the UI and opens
     ``Receipts`` (with SHA-256 digests expanded) to capture
     ``06_applied_receipt.png``.

2. ``run_coding_gui`` (`protocol_surface="coding"`):
   - Opens ``#/coding``, fills ``Objective``, attaches optional seed text files
     (preserving custom relative paths if requested), fills ``Project notes``,
     clicks ``coding-start``, waits for completion on ``#/coding/<runId>`` while
     checking ``pgrep -x GameThread``, clicks ``Cancel task`` cleanly on timeout
     or game yield, always captures ``04_result.png`` before closing, expands
     ``Attempt history`` / ``Check details`` / ``Task identifiers`` on completed
     runs to capture ``05_details.png``, and merges
     ``native-builds/<runId>/receipt.json``.

3. ``run_smoke_check`` (``--smoke`` / ``--dry-check``):
   - Non-mutating verification across ``#/applications``, ``#/coding``,
     ``#/catalog``, and ``#/app/<instanceId>/conversation`` (including opening
     and dismissing the ``OrchestrationBar`` switcher without applying).
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import re
import shutil
import subprocess
import sys
import time
import urllib.parse
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Sequence

from playwright.sync_api import Page, TimeoutError as PlaywrightTimeoutError, sync_playwright

DEFAULT_BASE_URL = "http://127.0.0.1:18780"
DEFAULT_CHROMIUM = "/usr/bin/chromium"
DEFAULT_NATIVE_BUILDS_DIR = (
    Path.home() / ".local" / "share" / "stateport-local" / "user" / "state" / "stateport" / "native-builds"
)
DEFAULT_VIEWPORT = (1440, 960)
DEFAULT_FETCH_TIMEOUT_MS = 15000

CONVERSATION_TERMINAL_STATES = {
    "completed",
    "succeeded",
    "ok",
    "failed",
    "error",
    "timeout",
    "cancelled",
    "canceled",
}
CODING_TERMINAL_STATES = {"completed", "failed", "refused", "cancelled"}

_TASK_TITLE_MAP = {
    "pub-01_csv_table": "CSV Table",
    "pub-02_rate_limiter": "Rate Limiter",
    "pub-03_topo_resolver": "Topo Resolver",
    "pub-04_config_merge": "Config Merge",
    "pub-05_mvcc_kv": "MVCC Store",
    "pub-06_incremental_dag": "Incremental DAG",
    "sp-01_quota_ttl": "Quota TTL",
    "sp-03_approval_expiry": "Approval Expiry",
    "probe-01_idempotent_noop": "No-op Probe",
    "probe-02_contradictory_spec": "Freeze Probe",
    "rattle-approval-invariant": "Rattle Invariant",
    "ss-01_fsrs_scheduler": "FSRS Scheduler",
    "ss-02_assessment_guard": "Assessment Guard",
    "ss-probe-01_mastery_freeze": "Mastery Freeze Probe",
}

_ERA_LABEL_MAP = {
    "H0_bare": "Bare",
    "H1_v1": "H1 Prose",
    "H2_v5": "H2 Heavy",
    "H3_v65": "H3 Gates",
    "S_len_ctrl": "Length Control",
    "S_len_ctrl_prompt": "Length Control",
    "SS0_bare": "SS Bare",
    "SS1_v01": "SS1 v0.1 Prose",
    "SS2_pre_v6": "SS2 Pre-v6 Heavy",
    "SS3_v0152": "SS3 v0.15.2 Verifiers",
    "SS_len_ctrl": "SS Length Control",
    "raw": "Raw",
    "curated": "Curated",
    "overscaffolded": "Overscaffolded",
}


def _utc_now_iso() -> str:
    return (
        datetime.now(timezone.utc)
        .isoformat(timespec="milliseconds")
        .replace("+00:00", "Z")
    )


def _is_game_running() -> bool:
    """Return True while The Finals (GameThread) is running so we yield cleanly."""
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


def _resolve_reasoning_effort(model: str, explicit_effort: str | None) -> str:
    """Always resolve an explicit reasoning effort (defaulting *-high -> 'high')."""
    if explicit_effort:
        return explicit_effort.strip().lower()
    lowered = model.strip().lower()
    for suffix, effort in (
        ("-xhigh", "xhigh"),
        ("-high", "high"),
        ("-medium", "medium"),
        ("-low", "low"),
        ("-max", "max"),
    ):
        if lowered.endswith(suffix):
            return effort
    return "auto"


def _format_default_display_name(repo_name: str) -> str:
    """Turn e.g. 'bench-pub-04_config_merge-H3_v65' into 'Config Merge — H3 Gates'."""
    stem = repo_name.strip()
    if stem.startswith("bench-"):
        stem = stem[len("bench-") :]
    matched_task: str | None = None
    remainder = stem
    for task_key, title in _TASK_TITLE_MAP.items():
        if stem == task_key:
            return title
        if stem.startswith(task_key + "-"):
            matched_task = title
            remainder = stem[len(task_key) + 1 :]
            break
    if matched_task is not None:
        era_label = _ERA_LABEL_MAP.get(remainder, remainder.replace("_", " ").strip())
        if matched_task.endswith("Probe") and era_label.lower() == "raw":
            return matched_task
        return f"{matched_task} — {era_label}" if era_label else matched_task
    cleaned = re.sub(r"[_-]+", " ", stem).strip()
    return cleaned[:48] if cleaned else repo_name


_PROVIDER_ALIAS_MAP = {
    "agy-local": "agy",
    "antigravity": "agy",
    "opencode-local": "opencode",
    "codex-local": "codex",
    "codex-cli": "codex",
    "claude-local": "claude",
    "claude-code": "claude",
    "gemini-local": "gemini",
    "gemini-cli": "gemini",
    "pi-local": "pi",
}

_NOISE_PATCH_PATH_RE = re.compile(
    r"(?:^|/)(?:\.pytest_cache|__pycache__|\.mypy_cache|\.ruff_cache|\.git)(?:/|$)|\.(?:pyc|pyo)$",
    re.I,
)


def _normalize_provider_id(raw: str) -> str:
    """Normalize local CLI provider aliases (e.g. 'agy-local' -> 'agy', 'opencode-local' -> 'opencode')."""
    norm = raw.strip().lower()
    if norm in _PROVIDER_ALIAS_MAP:
        return _PROVIDER_ALIAS_MAP[norm]
    for suffix in ("-local", "_local", "-cli", "_cli"):
        if norm.endswith(suffix) and len(norm) > len(suffix):
            norm = norm[: -len(suffix)]
            break
    return _PROVIDER_ALIAS_MAP.get(norm, norm)


def _check_model_driver_mismatch(
    *,
    requested_provider: str,
    requested_model: str,
    executed_provider: Any,
    executed_model: Any,
) -> tuple[bool, str | None]:
    """Assert executed provider/model matches requested (trace-wrong-model-driver)."""
    req_p = (requested_provider or "").strip()
    req_m = (requested_model or "").strip()
    exec_p = str(executed_provider).strip() if executed_provider not in (None, "") else ""
    exec_m = str(executed_model).strip() if executed_model not in (None, "") else ""

    reasons: list[str] = []
    if exec_p and req_p and _normalize_provider_id(exec_p) != _normalize_provider_id(req_p):
        reasons.append(f"provider requested={req_p!r} executed={exec_p!r}")
    if exec_m and req_m and exec_m != req_m:
        reasons.append(f"model requested={req_m!r} executed={exec_m!r}")
    if reasons:
        return True, "; ".join(reasons)
    return False, None


@dataclass(frozen=True)
class SeedFileSpec:
    """Seed file to attach on #/coding, with an optional relative target path."""

    local_path: Path
    target_path: str | None = None


def _parse_seed_specs(
    seed_files: Sequence[str | Path | tuple[str, str | Path] | SeedFileSpec] | None,
) -> list[SeedFileSpec]:
    specs: list[SeedFileSpec] = []
    if not seed_files:
        return specs
    for item in seed_files:
        if isinstance(item, SeedFileSpec):
            p = item.local_path.resolve()
            if not p.is_file():
                raise FileNotFoundError(f"Seed file not found: {p}")
            specs.append(SeedFileSpec(local_path=p, target_path=item.target_path))
        elif isinstance(item, tuple):
            target_path, local_raw = item
            p = Path(local_raw).resolve()
            if not p.is_file():
                raise FileNotFoundError(f"Seed file not found: {p}")
            specs.append(SeedFileSpec(local_path=p, target_path=str(target_path)))
        else:
            raw = str(item)
            if "::" in raw:
                target_path, local_raw = raw.split("::", 1)
                p = Path(local_raw).resolve()
                if not p.is_file():
                    raise FileNotFoundError(f"Seed file not found: {p}")
                specs.append(SeedFileSpec(local_path=p, target_path=target_path))
            else:
                p = Path(raw).resolve()
                if not p.is_file():
                    raise FileNotFoundError(f"Seed file not found: {p}")
                specs.append(SeedFileSpec(local_path=p, target_path=None))
    return specs


def _fetch_json(
    page: Page,
    path: str,
    *,
    timeout_ms: int = DEFAULT_FETCH_TIMEOUT_MS,
) -> dict[str, Any]:
    """Fetch JSON via page.evaluate with AbortSignal.timeout (trace-streaming-deadline-bypass)."""
    return page.evaluate(
        """async ([url, timeoutMs]) => {
            try {
                const r = await fetch(url, {
                    credentials: 'same-origin',
                    headers: { Accept: 'application/json' },
                    signal: AbortSignal.timeout(timeoutMs),
                });
                let body = null;
                try {
                    body = await r.json();
                } catch (_err) {
                    body = await r.text();
                }
                return { status: r.status, ok: r.ok, body, error: null };
            } catch (err) {
                return { status: 0, ok: false, body: null, error: String(err) };
            }
        }""",
        [path, timeout_ms],
    )


def _unwrap_result(payload: Any) -> Any:
    if isinstance(payload, dict) and "result" in payload and isinstance(payload["result"], dict):
        return payload["result"]
    return payload


def _normalize_orchestration_runs(orch: dict[str, Any]) -> list[dict[str, Any]]:
    raw_runs = orch.get("runs")
    if not isinstance(raw_runs, list):
        return []
    active_provider = (
        orch.get("activeProvider") if isinstance(orch.get("activeProvider"), dict) else {}
    )
    fallback_sandbox = (
        active_provider.get("sandboxMode")
        or orch.get("sandboxMode")
        or active_provider.get("isolationMode")
    )
    out: list[dict[str, Any]] = []
    for item in raw_runs:
        if not isinstance(item, dict):
            continue
        wd = item.get("workspaceDiff") if isinstance(item.get("workspaceDiff"), dict) else None
        err = item.get("error") if isinstance(item.get("error"), dict) else None
        run_id = item.get("id") or item.get("workId") or ""
        out.append(
            {
                "id": run_id,
                "state": str(item.get("state") or "").lower(),
                "providerId": item.get("providerId"),
                "model": item.get("model"),
                "executedProviderId": item.get("executedProviderId"),
                "executedModel": item.get("executedModel"),
                "executedAdapterId": item.get("executedAdapterId"),
                "toolMode": item.get("toolMode"),
                "sandboxMode": item.get("sandboxMode")
                or fallback_sandbox
                or item.get("isolationMode"),
                "durationMs": item.get("durationMs"),
                "startedAt": item.get("startedAt") or item.get("createdAt"),
                "finishedAt": item.get("finishedAt") or item.get("updatedAt"),
                "attempts": item.get("attempts") or item.get("attemptCount"),
                "usage": item.get("usage"),
                "workspaceDiff": wd,
                "riskTier": item.get("riskTier") or (wd.get("riskTier") if wd else None),
                "proposalId": item.get("proposalId") or (wd.get("proposalId") if wd else None),
                "patchSha256": item.get("patchSha256") or (wd.get("patchSha256") if wd else None),
                "errorSummary": item.get("errorSummary")
                or (f"{err.get('code', 'error')}: {err.get('detail', '')}".strip() if err else None),
                "raw": item,
            }
        )
    return out


def _finalize_video(raw_video_path: str | None, dest_path: Path) -> str | None:
    if not raw_video_path:
        return None
    src = Path(raw_video_path)
    if not src.exists():
        return None
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    if src.resolve() != dest_path.resolve():
        shutil.move(str(src), str(dest_path))
    return str(dest_path)


def _capture_shot(page: Page, path: Path, *, full_page: bool = False) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    page.screenshot(path=str(path), full_page=full_page)
    return str(path)


def _safe_capture_shot(
    page: Page,
    path: Path,
    *,
    full_page: bool = False,
) -> str | None:
    try:
        if page.is_closed():
            return None
        return _capture_shot(page, path, full_page=full_page)
    except Exception:
        return None


def _expand_live_trace(page: Page) -> bool:
    """Expand LiveTraceStrip ('Show trace') if visible and collapsed so video shows live events."""
    try:
        toggle = page.locator('[data-testid="live-trace-toggle"]').first
        if toggle.count() == 0 or not toggle.is_visible():
            toggle = page.get_by_role("button", name=re.compile(r"Show trace", re.I)).first
            if toggle.count() == 0 or not toggle.is_visible():
                return False
        expanded = toggle.get_attribute("aria-expanded")
        if expanded == "true":
            return True
        toggle.click(timeout=3000)
        return True
    except Exception:
        return False


def _expand_orchestration_runs_drawer(page: Page) -> bool:
    """Expand OrchestrationBar Runs drawer so risk badge / diff summary is visible."""
    try:
        toggle = page.locator('[data-testid="orchestration-runs-toggle"]').first
        if toggle.count() == 0 or not toggle.is_visible():
            return False
        if toggle.get_attribute("aria-expanded") != "true":
            toggle.click(timeout=5000)
            page.locator('[data-testid="orchestration-runs-drawer"]').wait_for(
                state="visible", timeout=5000
            )
            page.wait_for_timeout(300)
        return True
    except Exception:
        return False


def _collapse_noise_patch_files(proposal_review: Any) -> None:
    """Collapse cache/noise diff sections (.pytest_cache, __pycache__) so source diffs lead."""
    try:
        patch_files = proposal_review.locator('[data-testid="patch-file"]')
        count = patch_files.count()
        for idx in range(count):
            section = patch_files.nth(idx)
            data_path = section.get_attribute("data-path") or ""
            toggle = section.locator('[data-testid="patch-file-toggle"]').first
            if toggle.count() == 0 or not toggle.is_visible():
                continue
            is_expanded = toggle.get_attribute("aria-expanded") == "true"
            if _NOISE_PATCH_PATH_RE.search(data_path):
                if is_expanded:
                    toggle.click(timeout=3000)
            elif data_path.startswith("src/") and not is_expanded:
                toggle.click(timeout=3000)
    except Exception:
        pass


def _capture_diff_review_shot(page: Page, proposal_review: Any, dest: Path) -> str:
    """Capture a crisp 1440x960 viewport shot showing proposal header, source diff, and sticky Apply/Reject."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    _collapse_noise_patch_files(proposal_review)

    # Keep the outer shell framed cleanly (ProposalReview already starts at the top of its pane).
    page.wait_for_timeout(500)

    # Always capture the real browser viewport (never proposal_review.screenshot() on an overflow
    # container, which clips below the fold to solid white).
    shot_path = _capture_shot(page, dest)

    # Also ensure Apply/Reject buttons are visible in video (sticky bar already keeps them on screen;
    # if a legacy layout places them below the fold, pan briefly on video so viewers see them).
    try:
        controls = proposal_review.locator('[data-testid="proposal-controls"]').first
        if controls.count() > 0 and controls.is_visible():
            in_view = bool(
                page.evaluate(
                    """ctrlEl => {
                        const c = ctrlEl.getBoundingClientRect();
                        return c.top >= 0 && c.bottom <= window.innerHeight + 4;
                    }""",
                    controls.element_handle(),
                )
            )
            if not in_view:
                controls.evaluate("el => el.scrollIntoView({ block: 'end', inline: 'nearest' })")
                page.wait_for_timeout(400)
                _capture_shot(page, dest.with_name(dest.stem + "_controls.png"))
    except Exception:
        pass
    return shot_path


def _review_and_maybe_apply_proposal(
    page: Page,
    *,
    base_url: str,
    instance_id: str,
    proposal_id: str | None,
    apply_proposal: bool,
    out_path: Path,
    screenshots: dict[str, str],
) -> dict[str, Any]:
    """Click 'Review diff' in UI, capture 05_diff_review.png, and optionally Apply + view Receipts."""
    info: dict[str, Any] = {
        "diffReviewed": False,
        "applyRequested": apply_proposal,
        "applied": False,
        "applyStatus": None,
        "applyError": None,
        "appliedCommit": None,
        "appliedReceiptHref": None,
        "receiptsViewed": False,
    }

    _expand_orchestration_runs_drawer(page)

    # 1. Click the real 'Review diff' / 'Approval required' / 'Proposal' risk badge in OrchestrationBar.
    clicked_review = False
    risk_badge = page.locator('[data-testid="orchestration-run-risk-badge"]').first
    if risk_badge.count() > 0 and risk_badge.is_visible():
        risk_badge.click()
        clicked_review = True
    else:
        review_link = page.get_by_role(
            "link", name=re.compile(r"Review diff|Approval required|Proposal", re.I)
        ).first
        if review_link.count() > 0 and review_link.is_visible():
            review_link.click()
            clicked_review = True
        elif proposal_id:
            runs_tab = page.locator('nav[aria-label="Application"] a', has_text=re.compile(r"^Runs$", re.I)).first
            if runs_tab.count() > 0 and runs_tab.is_visible():
                runs_tab.click()
                clicked_review = True
            else:
                page.goto(
                    f"{base_url}/#/app/{urllib.parse.quote(instance_id, safe='')}/runs/{urllib.parse.quote(proposal_id, safe='')}",
                    wait_until="networkidle",
                    timeout=30000,
                )
                clicked_review = True

    if not clicked_review:
        return info

    # Wait for Runs page to finish loading.
    try:
        page.locator('[data-testid="runs-loading"]').wait_for(state="hidden", timeout=15000)
    except PlaywrightTimeoutError:
        pass
    try:
        page.locator('[data-testid="runs-stub"]').wait_for(state="visible", timeout=15000)
    except PlaywrightTimeoutError:
        return info

    # Select the specific proposal run in RunRail if ProposalReview is not already open.
    proposal_review = page.locator('[data-testid="proposal-review"]')
    if proposal_review.count() == 0 or not proposal_review.first.is_visible():
        try:
            page.locator('[data-testid="runs-history"]').wait_for(state="visible", timeout=12000)
        except PlaywrightTimeoutError:
            pass
        selected_run_btn = None
        if proposal_id:
            exact_btn = page.locator(f'[data-testid="runs-history-{proposal_id}"]').first
            if exact_btn.count() > 0 and exact_btn.is_visible():
                selected_run_btn = exact_btn
        if selected_run_btn is None:
            first_btn = page.locator('[data-testid="runs-history"] button').first
            if first_btn.count() > 0 and first_btn.is_visible():
                selected_run_btn = first_btn
        if selected_run_btn is not None:
            selected_run_btn.click()
            page.wait_for_timeout(400)

    # Wait for ProposalReview or RunWorkspace to render.
    try:
        proposal_review.first.wait_for(state="visible", timeout=15000)
    except PlaywrightTimeoutError:
        try:
            page.locator('[data-testid="run-workspace"]').wait_for(state="visible", timeout=8000)
        except PlaywrightTimeoutError:
            pass

    if proposal_review.count() > 0 and proposal_review.first.is_visible():
        screenshots["05_diff_review"] = _capture_diff_review_shot(
            page, proposal_review.first, out_path / "05_diff_review.png"
        )
        info["diffReviewed"] = True
        info["applyStatus"] = proposal_review.first.get_attribute("data-status")
    elif page.locator('[data-testid="run-workspace"]').count() > 0:
        page.wait_for_timeout(500)
        screenshots["05_diff_review"] = _capture_shot(page, out_path / "05_diff_review.png")
        info["diffReviewed"] = True

    if not apply_proposal:
        return info

    # 2. Actually click Apply in the UI to test StatePort's real approval + apply state transition.
    apply_btn = page.locator('[data-testid="proposal-apply"]').first
    if apply_btn.count() == 0 or not apply_btn.is_visible():
        apply_btn = page.locator('[data-testid="run-proposal-approve"], [data-testid="run-apply"]').first
    if apply_btn.count() > 0 and apply_btn.is_visible() and not apply_btn.is_disabled():
        try:
            apply_btn.scroll_into_view_if_needed(timeout=5000)
        except Exception:
            pass
        apply_btn.click()

        apply_deadline = time.monotonic() + 60.0
        while time.monotonic() < apply_deadline:
            applied_box = page.locator('[data-testid="proposal-applied"]').first
            if applied_box.count() > 0 and applied_box.is_visible():
                info["applied"] = True
                info["applyStatus"] = "applied"
                commit_el = page.locator('[data-testid="proposal-commit"]').first
                if commit_el.count() > 0 and commit_el.is_visible():
                    info["appliedCommit"] = " ".join(commit_el.inner_text().split())
                receipt_link = page.locator('[data-testid="proposal-receipt-link"]').first
                if receipt_link.count() > 0 and receipt_link.is_visible():
                    info["appliedReceiptHref"] = receipt_link.get_attribute("href")
                break

            err_box = page.locator('[data-testid="proposal-error"]').first
            if err_box.count() > 0 and err_box.is_visible():
                info["applyError"] = " ".join(err_box.inner_text().split())[:400]
                if proposal_review.count() > 0:
                    info["applyStatus"] = proposal_review.first.get_attribute("data-status")
                break

            # Handle two-step transition if status moved to state_change_approved.
            if proposal_review.count() > 0:
                status_attr = proposal_review.first.get_attribute("data-status")
                info["applyStatus"] = status_attr
                if status_attr == "applied":
                    info["applied"] = True
                    break
                if status_attr in ("apply_failed", "interrupted", "state_change_rejected"):
                    info["applyError"] = f"Proposal entered status {status_attr}"
                    break
                if status_attr == "state_change_approved":
                    resume_btn = page.locator('[data-testid="proposal-apply"]').first
                    if (
                        resume_btn.count() > 0
                        and resume_btn.is_visible()
                        and not resume_btn.is_disabled()
                    ):
                        resume_btn.click()

            page.wait_for_timeout(500)
        else:
            info["applyError"] = "Timed out waiting for Apply transition to settle."

        # Pause briefly on the Applied confirmation banner so viewers see commit + verdict on video.
        page.wait_for_timeout(800)

    # 3. Open Receipts tab / durable receipt detail so SHA-256 auditability is visible on video.
    opened_receipts = False
    receipt_link = page.locator('[data-testid="proposal-receipt-link"]').first
    if receipt_link.count() > 0 and receipt_link.is_visible():
        receipt_link.click()
        opened_receipts = True
    else:
        receipts_tab = page.locator(
            'nav[aria-label="Application"] a', has_text=re.compile(r"^Receipts$", re.I)
        ).first
        if receipts_tab.count() > 0 and receipts_tab.is_visible():
            receipts_tab.click()
            opened_receipts = True

    if opened_receipts:
        try:
            page.locator(
                '[data-testid="receipt-detail"], [data-testid="application-receipts-page"]'
            ).first.wait_for(state="visible", timeout=15000)
        except PlaywrightTimeoutError:
            pass
        page.wait_for_timeout(500)

        # If we landed on the Receipts list, click the latest receipt row to show its SHA-256 detail drawer.
        detail_el = page.locator('[data-testid="receipt-detail"]').first
        if detail_el.count() == 0 or not detail_el.is_visible():
            first_row = page.locator('[data-receipt-id]').first
            if first_row.count() > 0 and first_row.is_visible():
                first_row.click()
                try:
                    detail_el.wait_for(state="visible", timeout=10000)
                except PlaywrightTimeoutError:
                    pass

        # Expand "IDs, revisions, and digests" so SHA-256 digests and UTC timestamp are clearly visible.
        if detail_el.count() > 0 and detail_el.is_visible():
            digests_btn = detail_el.get_by_role(
                "button", name=re.compile(r"IDs, revisions, and digests", re.I)
            ).first
            if digests_btn.count() > 0:
                try:
                    digests_btn.scroll_into_view_if_needed(timeout=4000)
                    if digests_btn.get_attribute("aria-expanded") != "true":
                        digests_btn.click(timeout=4000)
                        page.locator('[data-testid="receipt-exact-record"]').first.wait_for(
                            state="visible", timeout=5000
                        )
                    page.locator('[data-testid="receipt-exact-record"]').first.scroll_into_view_if_needed(
                        timeout=4000
                    )
                    page.wait_for_timeout(400)
                except Exception:
                    pass
            info["receiptsViewed"] = True
        elif page.locator('[data-testid="application-receipts-page"]').count() > 0:
            info["receiptsViewed"] = True

        page.wait_for_timeout(600)
        screenshots["06_applied_receipt"] = _capture_shot(
            page, out_path / "06_applied_receipt.png"
        )
        page.wait_for_timeout(400)
    else:
        screenshots["06_applied_receipt"] = _capture_shot(
            page, out_path / "06_applied_receipt.png"
        )

    return info


def _cancel_coding_task_ui(page: Page) -> bool:
    """Click 'Cancel task' on #/coding/:runId cleanly on timeout or GameThread yield."""
    try:
        cancel_btn = page.get_by_role("button", name=re.compile(r"^Cancel task$", re.I)).first
        if cancel_btn.count() == 0 or not cancel_btn.is_visible() or cancel_btn.is_disabled():
            return False
        cancel_btn.click(timeout=5000)
        # Wait briefly for cancellation to be acknowledged cleanly before closing browser.
        deadline = time.monotonic() + 10.0
        while time.monotonic() < deadline:
            status_el = page.locator('[data-testid="coding-task-status"]').first
            if status_el.count() > 0 and "cancel" in status_el.inner_text().lower():
                break
            if cancel_btn.count() == 0 or not cancel_btn.is_visible():
                break
            page.wait_for_timeout(300)
        return True
    except Exception:
        return False


def _expand_coding_details_and_capture(
    page: Page,
    out_path: Path,
    screenshots: dict[str, str],
) -> list[str]:
    """Briefly expand Attempt history / Check details / Task identifiers and capture 05_details.png."""
    expanded: list[str] = []
    for label in ("Attempt history", "Check details", "Task identifiers"):
        try:
            summary = page.locator("details > summary", has_text=re.compile(label, re.I)).first
            if summary.count() > 0 and summary.is_visible():
                is_open = summary.evaluate("el => Boolean(el.parentElement && el.parentElement.open)")
                if not is_open:
                    summary.scroll_into_view_if_needed(timeout=3000)
                    summary.click(timeout=4000)
                    page.wait_for_timeout(250)
                expanded.append(label)
                continue
            btn = page.get_by_role("button", name=re.compile(label, re.I)).first
            if btn.count() > 0 and btn.is_visible():
                if btn.get_attribute("aria-expanded") != "true":
                    btn.scroll_into_view_if_needed(timeout=3000)
                    btn.click(timeout=4000)
                    page.wait_for_timeout(250)
                expanded.append(label)
        except Exception:
            continue

    if expanded:
        page.wait_for_timeout(600)
        shot = _safe_capture_shot(page, out_path / "05_details.png", full_page=True)
        if shot:
            screenshots["05_details"] = shot
    return expanded


def _import_repo_from_catalog(
    page: Page,
    *,
    base_url: str,
    repo_name: str,
    display_name: str | None,
    create_separate_copy: bool,
    out_dir: Path,
    screenshots: dict[str, str],
) -> str:
    """Import a repository already staged in StatePort's imports/ dir via #/catalog."""
    page.goto(f"{base_url}/#/catalog", wait_until="networkidle", timeout=30000)
    page.locator('[data-testid="catalog-stub"]').wait_for(state="visible", timeout=20000)

    page.locator('button[aria-label="More catalog actions"]').click()
    page.get_by_role("menuitem", name="Import a repository").click()
    page.locator('[data-testid="import-candidates"]').wait_for(state="visible", timeout=20000)

    candidate = page.locator(f'[data-testid="import-candidate-{repo_name}"]')
    if candidate.count() == 0:
        page.get_by_role("button", name="Refresh repositories").click()
        candidate.wait_for(state="visible", timeout=20000)

    screenshots["01_setup"] = _capture_shot(page, out_dir / "01_setup.png")
    candidate.click()
    page.locator('[data-testid="import-review"]').wait_for(state="visible", timeout=30000)

    existing = page.locator('[data-testid="import-existing-copy"]')
    if existing.count() > 0 and existing.is_visible():
        if create_separate_copy:
            sep_btn = page.locator('[data-testid="import-create-separate-copy"]')
            if sep_btn.count() > 0 and sep_btn.is_visible():
                sep_btn.click()
                page.locator('[data-testid="import-approval"]').wait_for(
                    state="visible", timeout=20000
                )
        else:
            open_existing = page.locator('[data-testid="import-open-existing"]').first
            if open_existing.count() > 0 and open_existing.is_visible():
                open_existing.click()
                page.wait_for_url(re.compile(r"#/app/[^/?#]+"), timeout=20000)
                match = re.search(r"#/app/([^/?#]+)", page.url)
                if not match:
                    raise RuntimeError(f"Could not extract instanceId from URL: {page.url}")
                return urllib.parse.unquote(match.group(1))

    resolved_name = display_name or _format_default_display_name(repo_name)
    if resolved_name:
        name_input = page.locator('[data-testid="import-name"]')
        if name_input.count() > 0:
            name_input.wait_for(state="visible", timeout=15000)
            name_input.fill(resolved_name)

    approval_label = page.locator('[data-testid="import-approval"]')
    approval_label.wait_for(state="visible", timeout=15000)
    checkbox = approval_label.locator('button[role="checkbox"], input[type="checkbox"]').first
    checkbox.click()

    register_btn = page.locator('[data-testid="import-register"]')
    register_btn.wait_for(state="visible", timeout=15000)
    register_btn.click()

    page.locator('[data-testid="import-done"]').wait_for(state="visible", timeout=60000)
    page.locator('[data-testid="import-open-application"]').click()
    page.wait_for_url(re.compile(r"#/app/[^/?#]+"), timeout=20000)
    match = re.search(r"#/app/([^/?#]+)", page.url)
    if not match:
        raise RuntimeError(f"Could not extract instanceId from URL after import: {page.url}")
    return urllib.parse.unquote(match.group(1))


def _configure_orchestration_switcher(
    page: Page,
    *,
    provider: str,
    model: str,
    tool_mode: str | None = "edit",
    reasoning_effort: str = "high",
    isolation_mode: str | None = None,
    time_seconds: int | None = None,
    max_steps: int | None = None,
) -> None:
    """Open OrchestrationBar model switcher popover, configure options, and apply."""
    trigger = page.locator('[data-testid="orchestration-agent-trigger"]')
    trigger.wait_for(state="visible", timeout=20000)
    trigger.click()

    popover = page.locator('[data-testid="orchestration-switcher-popover"]')
    popover.wait_for(state="visible", timeout=15000)

    harness_btn = popover.locator(f'[data-testid="switcher-harness-{provider}"]')
    harness_btn.wait_for(state="visible", timeout=15000)
    harness_btn.click()

    # Wait for live model list fetch ("Loading models…") to finish before selecting.
    loading_note = popover.get_by_text("Loading models…")
    if loading_note.count() > 0:
        try:
            loading_note.first.wait_for(state="hidden", timeout=5000)
        except PlaywrightTimeoutError:
            pass
    page.wait_for_timeout(200)
    select_el = popover.locator('[data-testid="switcher-model-select"]')
    input_el = popover.locator('[data-testid="switcher-model-input"]')

    if select_el.count() > 0 and select_el.is_visible():
        has_option = select_el.evaluate(
            "(el, target) => Array.from(el.options).some(o => o.value === target)",
            model,
        )
        if has_option:
            select_el.select_option(model)
        else:
            toggle = popover.locator('[data-testid="switcher-custom-model-toggle"]')
            if toggle.count() > 0 and toggle.is_visible():
                toggle.click()
            input_el.wait_for(state="visible", timeout=10000)
            input_el.fill(model)
    else:
        input_el.wait_for(state="visible", timeout=10000)
        input_el.fill(model)

    # Always explicitly set reasoning effort when visible so stale 'low' never persists beside '*-high' models.
    effort_btn = popover.locator(f'[data-testid="switcher-effort-{reasoning_effort}"]')
    if effort_btn.count() > 0 and effort_btn.is_visible():
        effort_btn.click()

    needs_sandbox = any(
        v is not None for v in (tool_mode, isolation_mode, time_seconds, max_steps)
    )
    if needs_sandbox:
        tool_select = popover.locator('[data-testid="switcher-tool-mode-select"]')
        if tool_select.count() == 0 or not tool_select.is_visible():
            popover.get_by_role("button", name=re.compile(r"Sandbox & budgets", re.I)).click()
            tool_select.wait_for(state="visible", timeout=10000)
        if isolation_mode is not None:
            popover.locator('[data-testid="switcher-isolation-select"]').select_option(
                isolation_mode
            )
        if tool_mode is not None:
            tool_select.select_option(tool_mode)
        if time_seconds is not None:
            popover.locator('[data-testid="switcher-time-input"]').fill(str(time_seconds))
        if max_steps is not None:
            popover.locator('[data-testid="switcher-steps-input"]').fill(str(max_steps))

    apply_btn = popover.locator('[data-testid="switcher-apply-button"]')
    apply_btn.wait_for(state="visible", timeout=10000)
    if apply_btn.is_disabled():
        raise RuntimeError(
            "OrchestrationBar Apply button is disabled; check provider/model validation or operator session."
        )
    apply_btn.click()
    popover.wait_for(state="hidden", timeout=20000)
    page.wait_for_timeout(500)


def run_conversation_gui(
    *,
    prompt: str,
    out_dir: str | Path,
    instance_id: str | None = None,
    import_repo_name: str | None = None,
    display_name: str | None = None,
    instance_name: str | None = None,
    create_separate_copy: bool = True,
    provider: str = "agy",
    model: str = "gemini-helium-high",
    tool_mode: str = "edit",
    reasoning_effort: str | None = None,
    isolation_mode: str | None = None,
    time_seconds: int | None = None,
    max_steps: int | None = None,
    apply_proposal: bool = False,
    base_url: str = DEFAULT_BASE_URL,
    timeout_s: float = 900.0,
    poll_interval_s: float = 3.0,
    screenshot_interval_s: float = 15.0,
    viewport: tuple[int, int] = DEFAULT_VIEWPORT,
    executable_path: str = DEFAULT_CHROMIUM,
) -> dict[str, Any]:
    """Run a StatePort conversation turn through the real web GUI with video."""
    if not instance_id and not import_repo_name:
        raise ValueError("Provide either instance_id or import_repo_name.")

    effective_display_name = display_name or instance_name
    if not effective_display_name and import_repo_name:
        effective_display_name = _format_default_display_name(import_repo_name)
    effective_effort = _resolve_reasoning_effort(model, reasoning_effort)

    out_path = Path(out_dir).resolve()
    video_tmp_dir = out_path / "_video_tmp"
    video_tmp_dir.mkdir(parents=True, exist_ok=True)
    screenshots: dict[str, str] = {}
    progress_shots: list[str] = []
    console_errors: list[str] = []
    page_errors: list[str] = []
    raw_video_path: str | None = None
    video_path: str | None = None

    started_utc = _utc_now_iso()
    started_wall = time.monotonic()

    latest_orch: dict[str, Any] = {}
    matched_run: dict[str, Any] | None = None
    poll_iterations = 0
    right_censored = False
    timed_out = False
    game_yielded = False
    trace_expanded_in_ui = False
    proposal_ui: dict[str, Any] = {
        "diffReviewed": False,
        "applyRequested": apply_proposal,
        "applied": False,
        "applyStatus": None,
        "applyError": None,
        "appliedCommit": None,
        "appliedReceiptHref": None,
        "receiptsViewed": False,
    }

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(executable_path=executable_path, headless=True)
            context = browser.new_context(
                viewport={"width": viewport[0], "height": viewport[1]},
                record_video_dir=str(video_tmp_dir),
                record_video_size={"width": viewport[0], "height": viewport[1]},
            )
            page = context.new_page()
            page.on(
                "console",
                lambda msg: console_errors.append(msg.text) if msg.type == "error" else None,
            )
            page.on("pageerror", lambda exc: page_errors.append(str(exc)))
            video = page.video

            try:
                if not instance_id:
                    assert import_repo_name is not None
                    instance_id = _import_repo_from_catalog(
                        page,
                        base_url=base_url,
                        repo_name=import_repo_name,
                        display_name=effective_display_name,
                        create_separate_copy=create_separate_copy,
                        out_dir=out_path,
                        screenshots=screenshots,
                    )

                conv_url = (
                    f"{base_url}/#/app/{urllib.parse.quote(instance_id, safe='')}/conversation"
                )
                page.goto(conv_url, wait_until="networkidle", timeout=30000)
                page.locator('[data-testid="orchestration-bar"]').wait_for(
                    state="visible", timeout=30000
                )
                page.locator('[data-testid="composer-input"]').wait_for(
                    state="visible", timeout=30000
                )

                if "01_setup" not in screenshots:
                    screenshots["01_setup"] = _capture_shot(page, out_path / "01_setup.png")

                orch_endpoint = (
                    f"/v1/instances/{urllib.parse.quote(instance_id, safe='')}"
                    "/conversation/orchestration"
                )
                before_resp = _fetch_json(page, orch_endpoint)
                before_orch = _unwrap_result(before_resp.get("body")) or {}
                before_runs = _normalize_orchestration_runs(before_orch)
                before_run_ids = {r["id"] for r in before_runs if r["id"]}
                latest_orch = before_orch

                _configure_orchestration_switcher(
                    page,
                    provider=provider,
                    model=model,
                    tool_mode=tool_mode,
                    reasoning_effort=effective_effort,
                    isolation_mode=isolation_mode,
                    time_seconds=time_seconds,
                    max_steps=max_steps,
                )

                composer_input = page.locator('[data-testid="composer-input"]')
                composer_input.fill(prompt)
                page.wait_for_timeout(400)
                screenshots["02_configured"] = _capture_shot(page, out_path / "02_configured.png")

                send_btn = page.locator('[data-testid="composer-send"]')
                send_btn.wait_for(state="visible", timeout=10000)
                send_btn.click()

                # Let streaming / live trace strip appear, expand 'Show trace', then capture 03_running.png.
                page.wait_for_timeout(1500)
                if _expand_live_trace(page):
                    trace_expanded_in_ui = True
                    page.wait_for_timeout(300)
                screenshots["03_running"] = _capture_shot(page, out_path / "03_running.png")

                deadline = time.monotonic() + timeout_s
                last_shot_t = time.monotonic()
                shot_idx = 0
                saw_activity = False

                while time.monotonic() < deadline:
                    if _is_game_running():
                        game_yielded = True
                        right_censored = True
                        break

                    poll_iterations += 1

                    # Keep LiveTraceStrip expanded so video shows real supervisor trace events.
                    if _expand_live_trace(page):
                        trace_expanded_in_ui = True

                    resp = _fetch_json(page, orch_endpoint)
                    if resp.get("ok"):
                        latest_orch = _unwrap_result(resp.get("body")) or {}
                        active_provider = latest_orch.get("activeProvider") or {}
                        active_state = str(
                            active_provider.get("activeWorkState")
                            or latest_orch.get("activeWorkState")
                            or "idle"
                        ).lower()
                        runs = _normalize_orchestration_runs(latest_orch)
                        new_runs = [r for r in runs if r["id"] and r["id"] not in before_run_ids]
                        if new_runs:
                            matched_run = new_runs[0]
                            saw_activity = True
                        elif active_state != "idle":
                            saw_activity = True

                        streaming_visible = (
                            page.locator('[data-testid="streaming-indicator"]').count() > 0
                            and page.locator('[data-testid="streaming-indicator"]').first.is_visible()
                        )
                        if streaming_visible:
                            saw_activity = True

                        if (
                            matched_run is not None
                            and matched_run["state"] in CONVERSATION_TERMINAL_STATES
                            and active_state == "idle"
                            and not streaming_visible
                        ):
                            break
                        if (
                            saw_activity
                            and matched_run is None
                            and active_state == "idle"
                            and not streaming_visible
                            and runs
                            and runs[0]["state"] in CONVERSATION_TERMINAL_STATES
                        ):
                            matched_run = runs[0]
                            break

                    if (time.monotonic() - last_shot_t) >= screenshot_interval_s:
                        shot_idx += 1
                        progress_shots.append(
                            _capture_shot(page, out_path / f"03_running_{shot_idx:03d}.png")
                        )
                        last_shot_t = time.monotonic()

                    page.wait_for_timeout(int(poll_interval_s * 1000))
                else:
                    timed_out = True
                    right_censored = True

                # Give UI a moment to settle and wait for right sidebar DetailsPanel to sync with terminal state.
                page.wait_for_timeout(800)
                sync_deadline = time.monotonic() + 5.0
                while time.monotonic() < sync_deadline:
                    details_runs = page.locator('[data-testid="orchestration-details-run"]')
                    if details_runs.count() == 0:
                        break
                    first_txt = details_runs.first.inner_text().lower()
                    if "running" not in first_txt and "queued" not in first_txt:
                        break
                    page.wait_for_timeout(300)
                _expand_orchestration_runs_drawer(page)
                screenshots["04_result"] = _capture_shot(page, out_path / "04_result.png")

                # Real UI Review diff -> Apply -> Receipts choreography (NO disk-blob bypass!).
                if not timed_out and not game_yielded:
                    run_info_now = matched_run or {}
                    proposal_id_now = run_info_now.get("proposalId")
                    wd_now = run_info_now.get("workspaceDiff")
                    has_changed_files = isinstance(wd_now, dict) and int(wd_now.get("changedCount") or 0) > 0
                    has_risk_badge = (
                        page.locator('[data-testid="orchestration-run-risk-badge"]').count() > 0
                    )
                    if proposal_id_now or has_changed_files or has_risk_badge:
                        proposal_ui = _review_and_maybe_apply_proposal(
                            page,
                            base_url=base_url,
                            instance_id=instance_id,
                            proposal_id=str(proposal_id_now) if proposal_id_now else None,
                            apply_proposal=apply_proposal,
                            out_path=out_path,
                            screenshots=screenshots,
                        )

                (out_path / "orchestration_final.json").write_text(
                    json.dumps(latest_orch, indent=2), encoding="utf-8"
                )
            finally:
                if "04_result" not in screenshots:
                    fallback_shot = _safe_capture_shot(page, out_path / "04_result.png")
                    if fallback_shot:
                        screenshots["04_result"] = fallback_shot
                try:
                    page.close()
                except Exception:
                    pass
                try:
                    context.close()
                except Exception:
                    pass
                if video is not None:
                    try:
                        raw_video_path = video.path()
                    except Exception:
                        raw_video_path = None
                try:
                    browser.close()
                except Exception:
                    pass
    finally:
        video_path = _finalize_video(raw_video_path, out_path / "conversation.webm")
        shutil.rmtree(video_tmp_dir, ignore_errors=True)

    finished_utc = _utc_now_iso()
    run_info = matched_run or {}
    active_provider_final = (
        latest_orch.get("activeProvider")
        if isinstance(latest_orch.get("activeProvider"), dict)
        else {}
    )
    resolved_sandbox_mode = (
        run_info.get("sandboxMode")
        or active_provider_final.get("sandboxMode")
        or latest_orch.get("sandboxMode")
        or (run_info.get("raw") or {}).get("isolationMode")
        or active_provider_final.get("isolationMode")
    )
    effective_state = run_info.get("state")
    if game_yielded:
        effective_state = "game_yielded"
    elif timed_out and effective_state not in CONVERSATION_TERMINAL_STATES:
        effective_state = "timeout"

    mismatch, mismatch_detail = _check_model_driver_mismatch(
        requested_provider=provider,
        requested_model=model,
        executed_provider=run_info.get("executedProviderId"),
        executed_model=run_info.get("executedModel"),
    )

    result: dict[str, Any] = {
        "mode": "conversation",
        "protocol_surface": "conversation",
        "ts_utc": finished_utc,
        "started_utc": started_utc,
        "finished_utc": finished_utc,
        "poll_iterations": poll_iterations,
        "right_censored": right_censored,
        "timedOut": timed_out,
        "game_yielded": game_yielded,
        "baseUrl": base_url,
        "instanceId": instance_id,
        "displayName": effective_display_name,
        "requested": {
            "provider": provider,
            "model": model,
            "toolMode": tool_mode,
            "reasoningEffort": effective_effort,
            "isolationMode": isolation_mode,
            "timeSeconds": time_seconds,
            "maxSteps": max_steps,
            "importRepoName": import_repo_name,
            "displayName": effective_display_name,
            "applyProposal": apply_proposal,
        },
        "runId": run_info.get("id"),
        "state": effective_state,
        "providerId": run_info.get("providerId"),
        "model": run_info.get("model"),
        "executedProviderId": run_info.get("executedProviderId"),
        "executedModel": run_info.get("executedModel"),
        "model_driver_mismatch": mismatch,
        "model_driver_mismatch_detail": mismatch_detail,
        "toolMode": run_info.get("toolMode") or active_provider_final.get("toolMode"),
        "sandboxMode": resolved_sandbox_mode,
        "durationMs": run_info.get("durationMs"),
        "wallSeconds": round(time.monotonic() - started_wall, 3),
        "usage": run_info.get("usage"),
        "workspaceDiff": run_info.get("workspaceDiff"),
        "riskTier": run_info.get("riskTier"),
        "proposalId": run_info.get("proposalId"),
        "patchSha256": run_info.get("patchSha256"),
        "errorSummary": run_info.get("errorSummary")
        or (
            f"Conversation run on {instance_id} did not finish within {timeout_s}s."
            if timed_out
            else ("Yielded cleanly because GameThread launched mid-run." if game_yielded else None)
        ),
        "traceExpandedInUi": trace_expanded_in_ui,
        "proposalUi": proposal_ui,
        "orchestrationPath": str(out_path / "orchestration_final.json"),
        "screenshots": screenshots,
        "progressScreenshots": progress_shots,
        "videoPath": video_path,
        "consoleErrors": console_errors,
        "pageErrors": page_errors,
    }
    (out_path / "run_result.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    return result


def run_coding_gui(
    *,
    objective: str,
    out_dir: str | Path,
    seed_files: Sequence[str | Path | tuple[str, str | Path] | SeedFileSpec] | None = None,
    project_notes: str | None = None,
    base_url: str = DEFAULT_BASE_URL,
    native_builds_dir: str | Path = DEFAULT_NATIVE_BUILDS_DIR,
    timeout_s: float = 1800.0,
    poll_interval_s: float = 3.0,
    screenshot_interval_s: float = 20.0,
    viewport: tuple[int, int] = DEFAULT_VIEWPORT,
    executable_path: str = DEFAULT_CHROMIUM,
) -> dict[str, Any]:
    """Run a StatePort #/coding task through the real web GUI with video."""
    specs = _parse_seed_specs(seed_files)
    out_path = Path(out_dir).resolve()
    video_tmp_dir = out_path / "_video_tmp"
    video_tmp_dir.mkdir(parents=True, exist_ok=True)
    screenshots: dict[str, str] = {}
    progress_shots: list[str] = []
    console_errors: list[str] = []
    page_errors: list[str] = []
    raw_video_path: str | None = None
    video_path: str | None = None

    started_utc = _utc_now_iso()
    started_wall = time.monotonic()

    run_id: str | None = None
    api_run: dict[str, Any] = {}
    ui_status_text: str | None = None
    ui_checks: list[str] = []
    poll_iterations = 0
    right_censored = False
    timed_out = False
    game_yielded = False
    cancel_clicked = False
    expanded_details: list[str] = []

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(executable_path=executable_path, headless=True)
            context = browser.new_context(
                viewport={"width": viewport[0], "height": viewport[1]},
                record_video_dir=str(video_tmp_dir),
                record_video_size={"width": viewport[0], "height": viewport[1]},
            )
            page = context.new_page()
            page.on(
                "console",
                lambda msg: console_errors.append(msg.text) if msg.type == "error" else None,
            )
            page.on("pageerror", lambda exc: page_errors.append(str(exc)))
            video = page.video

            try:
                page.goto(f"{base_url}/#/coding", wait_until="networkidle", timeout=30000)
                page.locator('[data-testid="coding-tasks-page"]').wait_for(
                    state="visible", timeout=30000
                )
                objective_box = page.locator("#task-objective")
                objective_box.wait_for(state="visible", timeout=20000)
                screenshots["01_setup"] = _capture_shot(page, out_path / "01_setup.png")

                objective_box.fill(objective)

                if specs:
                    file_input = page.locator('input[type="file"][aria-label="Choose text files"]')
                    file_input.set_input_files([str(s.local_path) for s in specs])
                    page.locator('input[aria-label="Path for file 1"]').wait_for(
                        state="visible", timeout=15000
                    )
                    for idx, spec in enumerate(specs, start=1):
                        if spec.target_path:
                            page.locator(f'input[aria-label="Path for file {idx}"]').fill(
                                spec.target_path
                            )

                if project_notes is not None:
                    notes_box = page.get_by_label(re.compile(r"^Project notes", re.I))
                    notes_box.wait_for(state="visible", timeout=15000)
                    notes_box.fill(project_notes)

                start_btn = page.locator('[data-testid="coding-start"]')
                start_btn.wait_for(state="visible", timeout=15000)
                page.wait_for_timeout(400)
                screenshots["02_configured"] = _capture_shot(
                    page, out_path / "02_configured.png", full_page=True
                )

                if start_btn.is_disabled():
                    status_resp = _fetch_json(page, "/v1/agent/status")
                    raise RuntimeError(
                        "coding-start button is disabled; check /v1/agent/status or form limits: "
                        f"{json.dumps(status_resp.get('body'))}"
                    )

                start_btn.click()
                page.wait_for_url(re.compile(r"#/coding/[^/?#]+"), timeout=30000)
                match = re.search(r"#/coding/([^/?#]+)", page.url)
                if not match:
                    raise RuntimeError(f"Could not extract coding runId from URL: {page.url}")
                run_id = urllib.parse.unquote(match.group(1))

                page.locator('[data-testid="coding-task-status"]').wait_for(
                    state="visible", timeout=20000
                )
                screenshots["03_running"] = _capture_shot(page, out_path / "03_running.png")

                run_endpoint = f"/v1/agent/runs/{urllib.parse.quote(run_id, safe='')}"
                deadline = time.monotonic() + timeout_s
                last_shot_t = time.monotonic()
                shot_idx = 0

                while time.monotonic() < deadline:
                    if _is_game_running():
                        game_yielded = True
                        right_censored = True
                        cancel_clicked = _cancel_coding_task_ui(page)
                        break

                    poll_iterations += 1
                    resp = _fetch_json(page, run_endpoint)
                    if resp.get("ok"):
                        body = _unwrap_result(resp.get("body")) or {}
                        api_run = body.get("run") if isinstance(body.get("run"), dict) else body
                        status_val = str(api_run.get("status") or "").lower()
                        if status_val in CODING_TERMINAL_STATES:
                            break

                    if (time.monotonic() - last_shot_t) >= screenshot_interval_s:
                        shot_idx += 1
                        progress_shots.append(
                            _capture_shot(page, out_path / f"03_running_{shot_idx:03d}.png")
                        )
                        last_shot_t = time.monotonic()

                    page.wait_for_timeout(int(poll_interval_s * 1000))
                else:
                    timed_out = True
                    right_censored = True
                    # Click Cancel task cleanly so we don't leave dirty Interrupted tasks or BrokenPipeError streams.
                    cancel_clicked = _cancel_coding_task_ui(page)

                # Wait for React UI poll to show terminal/cancelled state, then ALWAYS capture 04_result.png.
                page.wait_for_timeout(1500)
                screenshots["04_result"] = _capture_shot(
                    page, out_path / "04_result.png", full_page=True
                )

                status_el = page.locator('[data-testid="coding-task-status"]')
                if status_el.count() > 0:
                    ui_status_text = status_el.first.inner_text().strip()

                check_items = page.locator('section[aria-label="Build checks"] li')
                for i in range(check_items.count()):
                    ui_checks.append(" ".join(check_items.nth(i).inner_text().split()))

                # Briefly expand Attempt history / Check details / Task identifiers on completed runs -> 05_details.png.
                if not timed_out and not game_yielded:
                    expanded_details = _expand_coding_details_and_capture(
                        page, out_path, screenshots
                    )
            finally:
                if "04_result" not in screenshots:
                    fallback_shot = _safe_capture_shot(
                        page, out_path / "04_result.png", full_page=True
                    )
                    if fallback_shot:
                        screenshots["04_result"] = fallback_shot
                try:
                    page.close()
                except Exception:
                    pass
                try:
                    context.close()
                except Exception:
                    pass
                if video is not None:
                    try:
                        raw_video_path = video.path()
                    except Exception:
                        raw_video_path = None
                try:
                    browser.close()
                except Exception:
                    pass
    finally:
        video_path = _finalize_video(raw_video_path, out_path / "coding.webm")
        shutil.rmtree(video_tmp_dir, ignore_errors=True)

    finished_utc = _utc_now_iso()
    receipt_path = Path(native_builds_dir) / str(run_id) / "receipt.json"
    receipt: dict[str, Any] | None = None
    if run_id and receipt_path.is_file():
        try:
            receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
        except Exception:
            receipt = None

    source_record = receipt or api_run or {}
    build_meta = source_record.get("build") if isinstance(source_record.get("build"), dict) else {}

    effective_status = source_record.get("status") or api_run.get("status")
    if game_yielded:
        effective_status = "game_yielded"
    elif timed_out and str(effective_status or "").lower() not in CODING_TERMINAL_STATES:
        effective_status = "timeout"

    result: dict[str, Any] = {
        "mode": "coding",
        "protocol_surface": "coding",
        "ts_utc": finished_utc,
        "started_utc": started_utc,
        "finished_utc": finished_utc,
        "poll_iterations": poll_iterations,
        "right_censored": right_censored,
        "timedOut": timed_out,
        "game_yielded": game_yielded,
        "cancelClicked": cancel_clicked,
        "expandedDetails": expanded_details,
        "baseUrl": base_url,
        "runId": run_id,
        "status": effective_status,
        "uiStatusText": ui_status_text,
        "exitStatus": source_record.get("exitStatus"),
        "startedAt": source_record.get("startedAt"),
        "finishedAt": source_record.get("finishedAt"),
        "wallSeconds": round(time.monotonic() - started_wall, 3),
        "provider": build_meta.get("provider"),
        "model": build_meta.get("model"),
        "elapsedSeconds": build_meta.get("elapsedSeconds"),
        "attempts": build_meta.get("attempts"),
        "usage": build_meta.get("usage"),
        "verified": build_meta.get("verified"),
        "checks": build_meta.get("checks"),
        "uiChecks": ui_checks,
        "archiveDigest": build_meta.get("archiveDigest"),
        "projectDigest": build_meta.get("projectDigest"),
        "projectDir": build_meta.get("directory"),
        "receiptPath": str(receipt_path) if receipt_path.is_file() else None,
        "screenshots": screenshots,
        "progressScreenshots": progress_shots,
        "videoPath": video_path,
        "consoleErrors": console_errors,
        "pageErrors": page_errors,
    }
    (out_path / "run_result.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    return result


def run_smoke_check(
    *,
    out_dir: str | Path,
    instance_id: str = "study-lenny",
    base_url: str = DEFAULT_BASE_URL,
    viewport: tuple[int, int] = DEFAULT_VIEWPORT,
    executable_path: str = DEFAULT_CHROMIUM,
) -> dict[str, Any]:
    """Non-mutating smoke check of #/applications, #/coding, #/catalog, and conversation."""
    out_path = Path(out_dir).resolve()
    video_tmp_dir = out_path / "_video_tmp"
    video_tmp_dir.mkdir(parents=True, exist_ok=True)
    screenshots: dict[str, str] = {}
    checks: dict[str, Any] = {}
    console_errors: list[str] = []
    page_errors: list[str] = []
    raw_video_path: str | None = None
    video_path: str | None = None

    started_utc = _utc_now_iso()
    started_wall = time.monotonic()

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(executable_path=executable_path, headless=True)
            context = browser.new_context(
                viewport={"width": viewport[0], "height": viewport[1]},
                record_video_dir=str(video_tmp_dir),
                record_video_size={"width": viewport[0], "height": viewport[1]},
            )
            page = context.new_page()
            page.on(
                "console",
                lambda msg: console_errors.append(msg.text) if msg.type == "error" else None,
            )
            page.on("pageerror", lambda exc: page_errors.append(str(exc)))
            video = page.video

            try:
                # 1. #/applications
                page.goto(f"{base_url}/#/applications", wait_until="networkidle", timeout=30000)
                banner = page.locator('[data-testid="model-status-line"]')
                banner.wait_for(state="visible", timeout=20000)
                screenshots["01_applications"] = _capture_shot(
                    page, out_path / "01_applications.png"
                )
                provider_status = _unwrap_result(
                    _fetch_json(page, "/v1/provider/status").get("body")
                )
                models_view = _unwrap_result(_fetch_json(page, "/v1/models").get("body"))
                checks["applications"] = {
                    "modelStatusLineVisible": True,
                    "modelStatusLineText": " ".join(banner.inner_text().split()),
                    "providerConfigured": bool(
                        isinstance(provider_status, dict) and provider_status.get("configured")
                    ),
                    "providerSummary": (
                        f"{provider_status.get('providerId')} / {provider_status.get('model')}"
                        if isinstance(provider_status, dict)
                        else None
                    ),
                    "modelsRouteState": (
                        (models_view.get("status") or {}).get("state")
                        if isinstance(models_view, dict)
                        else None
                    ),
                }

                # 2. #/coding
                page.goto(f"{base_url}/#/coding", wait_until="networkidle", timeout=30000)
                page.locator('[data-testid="coding-tasks-page"]').wait_for(
                    state="visible", timeout=20000
                )
                objective_el = page.locator("#task-objective")
                objective_el.wait_for(state="visible", timeout=15000)
                start_btn = page.locator('[data-testid="coding-start"]')
                start_btn.wait_for(state="visible", timeout=15000)
                file_input_count = page.locator(
                    'input[type="file"][aria-label="Choose text files"]'
                ).count()
                notes_el = page.get_by_label(re.compile(r"^Project notes", re.I))
                notes_visible = notes_el.count() > 0 and notes_el.first.is_visible()
                agent_status = _unwrap_result(_fetch_json(page, "/v1/agent/status").get("body"))
                screenshots["02_coding"] = _capture_shot(page, out_path / "02_coding.png")
                checks["coding"] = {
                    "objectiveVisible": True,
                    "codingStartVisible": True,
                    "seedFileInputPresent": file_input_count > 0,
                    "projectNotesVisible": notes_visible,
                    "agentAvailable": bool(
                        isinstance(agent_status, dict) and agent_status.get("available")
                    ),
                    "nativeModel": (
                        (agent_status.get("native") or {}).get("model")
                        if isinstance(agent_status, dict)
                        else None
                    ),
                }

                # 3. #/catalog (verify import menu exists without importing anything)
                page.goto(f"{base_url}/#/catalog", wait_until="networkidle", timeout=30000)
                page.locator('[data-testid="catalog-stub"]').wait_for(
                    state="visible", timeout=20000
                )
                more_btn = page.locator('button[aria-label="More catalog actions"]')
                more_btn.wait_for(state="visible", timeout=15000)
                checks["catalog"] = {"moreActionsVisible": True}

                # 4. #/app/<instance_id>/conversation + OrchestrationBar popover
                conv_url = (
                    f"{base_url}/#/app/{urllib.parse.quote(instance_id, safe='')}/conversation"
                )
                page.goto(conv_url, wait_until="networkidle", timeout=30000)
                page.locator('[data-testid="orchestration-bar"]').wait_for(
                    state="visible", timeout=20000
                )
                page.locator('[data-testid="composer-input"]').wait_for(
                    state="visible", timeout=20000
                )
                page.locator('[data-testid="composer-send"]').wait_for(
                    state="visible", timeout=20000
                )
                screenshots["03_conversation"] = _capture_shot(
                    page, out_path / "03_conversation.png"
                )

                # Open OrchestrationBar switcher, verify controls, then press Escape (no mutation).
                page.locator('[data-testid="orchestration-agent-trigger"]').click()
                popover = page.locator('[data-testid="orchestration-switcher-popover"]')
                popover.wait_for(state="visible", timeout=15000)
                page.wait_for_timeout(250)
                agy_visible = popover.locator('[data-testid="switcher-harness-agy"]').is_visible()
                apply_visible = popover.locator('[data-testid="switcher-apply-button"]').is_visible()
                effort_high_visible = popover.locator(
                    '[data-testid="switcher-effort-high"]'
                ).is_visible()
                tool_select = popover.locator('[data-testid="switcher-tool-mode-select"]')
                if tool_select.count() == 0 or not tool_select.is_visible():
                    popover.get_by_role(
                        "button", name=re.compile(r"Sandbox & budgets", re.I)
                    ).click()
                    tool_select.wait_for(state="visible", timeout=10000)
                    page.wait_for_timeout(250)
                tool_mode_visible = tool_select.is_visible()
                screenshots["04_switcher_popover"] = _capture_shot(
                    page, out_path / "04_switcher_popover.png"
                )
                page.keyboard.press("Escape")
                popover.wait_for(state="hidden", timeout=10000)

                checks["conversation"] = {
                    "instanceId": instance_id,
                    "orchestrationBarVisible": True,
                    "composerInputVisible": True,
                    "composerSendVisible": True,
                    "switcherAgyHarnessVisible": agy_visible,
                    "switcherEffortHighVisible": effort_high_visible,
                    "switcherToolModeVisible": tool_mode_visible,
                    "switcherApplyVisible": apply_visible,
                    "mutated": False,
                }
            finally:
                try:
                    page.close()
                except Exception:
                    pass
                try:
                    context.close()
                except Exception:
                    pass
                if video is not None:
                    try:
                        raw_video_path = video.path()
                    except Exception:
                        raw_video_path = None
                try:
                    browser.close()
                except Exception:
                    pass
    finally:
        video_path = _finalize_video(raw_video_path, out_path / "smoke.webm")
        shutil.rmtree(video_tmp_dir, ignore_errors=True)

    finished_utc = _utc_now_iso()
    passed = (
        checks.get("applications", {}).get("modelStatusLineVisible") is True
        and checks.get("coding", {}).get("objectiveVisible") is True
        and checks.get("coding", {}).get("codingStartVisible") is True
        and checks.get("coding", {}).get("seedFileInputPresent") is True
        and checks.get("coding", {}).get("projectNotesVisible") is True
        and checks.get("catalog", {}).get("moreActionsVisible") is True
        and checks.get("conversation", {}).get("orchestrationBarVisible") is True
        and checks.get("conversation", {}).get("composerInputVisible") is True
        and checks.get("conversation", {}).get("composerSendVisible") is True
        and checks.get("conversation", {}).get("switcherAgyHarnessVisible") is True
        and checks.get("conversation", {}).get("switcherEffortHighVisible") is True
        and checks.get("conversation", {}).get("switcherToolModeVisible") is True
        and len(page_errors) == 0
        and len(console_errors) == 0
    )

    result: dict[str, Any] = {
        "mode": "smoke",
        "protocol_surface": "smoke",
        "ok": passed,
        "ts_utc": finished_utc,
        "started_utc": started_utc,
        "finished_utc": finished_utc,
        "poll_iterations": 0,
        "right_censored": False,
        "wallSeconds": round(time.monotonic() - started_wall, 3),
        "baseUrl": base_url,
        "checks": checks,
        "screenshots": screenshots,
        "videoPath": video_path,
        "consoleErrors": console_errors,
        "pageErrors": page_errors,
    }
    (out_path / "smoke_result.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    return result


def run_backup_restore_showcase(
    *,
    instance_id: str,
    destination_id: str,
    out_dir: str | Path,
    base_url: str = DEFAULT_BASE_URL,
    viewport: tuple[int, int] = DEFAULT_VIEWPORT,
    executable_path: str = DEFAULT_CHROMIUM,
) -> dict[str, Any]:
    """Record live GUI age-encrypted Backup -> Plan -> Approve -> Apply -> Reconcile showcase."""
    out_path = Path(out_dir).resolve()
    video_tmp_dir = out_path / "_video_tmp"
    video_tmp_dir.mkdir(parents=True, exist_ok=True)
    screenshots: dict[str, str] = {}
    console_errors: list[str] = []
    page_errors: list[str] = []
    raw_video_path: str | None = None
    video_path: str | None = None
    started_utc = _utc_now_iso()
    started_wall = time.monotonic()
    steps_ok: dict[str, bool] = {
        "overview_loaded": False,
        "backup_created": False,
        "restore_planned": False,
        "restore_approved": False,
        "restore_applied": False,
    }
    receipt_text: str | None = None

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(executable_path=executable_path, headless=True)
            context = browser.new_context(
                viewport={"width": viewport[0], "height": viewport[1]},
                record_video_dir=str(video_tmp_dir),
                record_video_size={"width": viewport[0], "height": viewport[1]},
            )
            page = context.new_page()
            page.on(
                "console",
                lambda msg: console_errors.append(msg.text) if msg.type == "error" else None,
            )
            page.on("pageerror", lambda exc: page_errors.append(str(exc)))
            video = page.video

            try:
                # 1. App Overview showing Backup chip & Recovery section
                overview_url = (
                    f"{base_url}/#/app/{urllib.parse.quote(instance_id, safe='')}"
                )
                page.goto(overview_url, wait_until="networkidle", timeout=30000)
                page.locator('[data-testid="app-overview-page"]').wait_for(
                    state="visible", timeout=20000
                )
                page.wait_for_timeout(500)
                screenshots["01_overview_backup_due"] = _capture_shot(
                    page, out_path / "01_overview_backup_due.png"
                )
                steps_ok["overview_loaded"] = True

                # 2. Click header Backup chip -> opens Settings?group=backup
                chip = page.locator('[data-testid="app-backup-health-chip"]').first
                if chip.count() > 0 and chip.is_visible():
                    chip.click()
                else:
                    page.goto(
                        f"{base_url}/#/app/{urllib.parse.quote(instance_id, safe='')}/settings?group=backup",
                        wait_until="networkidle",
                        timeout=30000,
                    )
                panel = page.locator('[data-testid="governed-restore-panel"]')
                panel.wait_for(state="visible", timeout=20000)
                page.wait_for_timeout(400)

                # 3. Click Back up now -> wait for verified backup
                backup_btn = page.locator('[data-testid="recovery-backup-action"]')
                backup_btn.wait_for(state="visible", timeout=15000)
                backup_btn.click()
                deadline = time.monotonic() + 60.0
                while time.monotonic() < deadline:
                    txt = backup_btn.inner_text().lower()
                    if "backing up" not in txt and not backup_btn.is_disabled():
                        break
                    page.wait_for_timeout(300)
                page.wait_for_timeout(800)
                screenshots["02_backup_verified"] = _capture_shot(
                    page, out_path / "02_backup_verified.png"
                )
                steps_ok["backup_created"] = True

                # 4. Fill destination instance ID and Plan restore
                dest_input = page.locator('[data-testid="restore-destination-id"]')
                dest_input.wait_for(state="visible", timeout=15000)
                dest_input.scroll_into_view_if_needed(timeout=5000)
                dest_input.fill(destination_id)
                page.wait_for_timeout(300)

                plan_btn = page.locator('[data-testid="restore-plan-action"]')
                plan_btn.wait_for(state="visible", timeout=15000)
                plan_btn.click()
                page.locator('[data-testid="restore-comparison"]').wait_for(
                    state="visible", timeout=30000
                )
                page.locator('[data-testid="restore-comparison"]').scroll_into_view_if_needed(
                    timeout=5000
                )
                page.wait_for_timeout(600)
                screenshots["03_restore_planned"] = _capture_shot(
                    page, out_path / "03_restore_planned.png"
                )
                steps_ok["restore_planned"] = True

                # 5. Approve exact plan
                approve_btn = page.locator('[data-testid="restore-approve-action"]')
                approve_btn.wait_for(state="visible", timeout=15000)
                approve_btn.scroll_into_view_if_needed(timeout=5000)
                approve_btn.click()
                apply_btn = page.locator('[data-testid="restore-apply-action"]')
                apply_btn.wait_for(state="visible", timeout=30000)
                deadline = time.monotonic() + 30.0
                while time.monotonic() < deadline and apply_btn.is_disabled():
                    page.wait_for_timeout(250)
                apply_btn.scroll_into_view_if_needed(timeout=5000)
                page.wait_for_timeout(500)
                screenshots["04_restore_approved"] = _capture_shot(
                    page, out_path / "04_restore_approved.png"
                )
                steps_ok["restore_approved"] = True

                # 6. Apply approved restore + confirm dialog -> wait for Restore validated
                apply_btn.click()
                confirm_btn = page.get_by_role("button", name=re.compile(r"Apply exact restore", re.I)).first
                confirm_btn.wait_for(state="visible", timeout=15000)
                page.wait_for_timeout(400)
                confirm_btn.click()

                deadline = time.monotonic() + 60.0
                while time.monotonic() < deadline:
                    if "restore validated" in apply_btn.inner_text().lower():
                        steps_ok["restore_applied"] = True
                        break
                    page.wait_for_timeout(300)
                page.wait_for_timeout(800)
                apply_btn.scroll_into_view_if_needed(timeout=5000)
                page.wait_for_timeout(400)
                screenshots["05_restore_reconciled"] = _capture_shot(
                    page, out_path / "05_restore_reconciled.png"
                )
                receipt_text = " ".join(panel.inner_text().split())[-600:]
            finally:
                try:
                    page.close()
                except Exception:
                    pass
                try:
                    context.close()
                except Exception:
                    pass
                if video is not None:
                    try:
                        raw_video_path = video.path()
                    except Exception:
                        raw_video_path = None
                try:
                    browser.close()
                except Exception:
                    pass
    finally:
        video_path = _finalize_video(raw_video_path, out_path / "backup_restore.webm")
        shutil.rmtree(video_tmp_dir, ignore_errors=True)

    finished_utc = _utc_now_iso()
    ok = all(steps_ok.values()) and len(page_errors) == 0 and len(console_errors) == 0
    result: dict[str, Any] = {
        "mode": "showcase-backup",
        "ok": ok,
        "ts_utc": finished_utc,
        "started_utc": started_utc,
        "finished_utc": finished_utc,
        "wallSeconds": round(time.monotonic() - started_wall, 3),
        "instanceId": instance_id,
        "destinationId": destination_id,
        "steps": steps_ok,
        "receiptTail": receipt_text,
        "screenshots": screenshots,
        "videoPath": video_path,
        "consoleErrors": console_errors,
        "pageErrors": page_errors,
    }
    (out_path / "backup_restore_result.json").write_text(
        json.dumps(result, indent=2), encoding="utf-8"
    )
    return result


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="StatePort Playwright GUI automation + WebM video recorder."
    )
    parser.add_argument("--base-url", default=DEFAULT_BASE_URL, help="StatePort web base URL.")
    parser.add_argument(
        "--chromium", default=DEFAULT_CHROMIUM, help="Path to Chromium executable."
    )
    parser.add_argument(
        "--out-dir",
        default="/tmp/stateport-gui-run",
        help="Directory for WebM video, keyframe screenshots, and JSON result.",
    )
    parser.add_argument(
        "--smoke",
        "--dry-check",
        dest="smoke",
        action="store_true",
        help="Run non-mutating smoke check across #/applications, #/coding, #/catalog, and conversation.",
    )
    parser.add_argument(
        "--smoke-instance",
        default="study-lenny",
        help="Existing StatePort instance ID for --smoke conversation check.",
    )

    sub = parser.add_subparsers(dest="command")

    conv = sub.add_parser("conversation", help="Run a prompt through #/app/:id/conversation.")
    conv.add_argument("--instance-id", default=None, help="Existing instance ID.")
    conv.add_argument(
        "--import-repo",
        default=None,
        help="Directory name already placed in StatePort's imports/ folder.",
    )
    conv.add_argument(
        "--display-name",
        default=None,
        help="Clean short human-readable display name when importing a repo (e.g. 'Config Merge — H3 Gates').",
    )
    conv.add_argument(
        "--instance-name",
        default=None,
        help="Alias for --display-name (backward compatibility).",
    )
    conv.add_argument(
        "--reuse-existing",
        action="store_true",
        help="If repo already imported, open existing copy instead of creating a separate copy.",
    )
    conv.add_argument("--provider", default="agy", help="Harness ID (e.g. agy, codex, opencode).")
    conv.add_argument(
        "--model", default="gemini-helium-high", help="Model ID (e.g. gemini-4-neon-high)."
    )
    conv.add_argument("--tool-mode", default="edit", choices=("none", "read", "edit"))
    conv.add_argument(
        "--reasoning-effort",
        default=None,
        choices=("auto", "low", "medium", "high", "xhigh", "max"),
        help="Explicit reasoning effort (default: inferred from model suffix, e.g. *-high -> high).",
    )
    conv.add_argument("--isolation-mode", default=None, choices=("auto", "bwrap", "host"))
    conv.add_argument("--time-seconds", type=int, default=None)
    conv.add_argument("--max-steps", type=int, default=None)
    conv.add_argument(
        "--apply-proposal",
        action="store_true",
        help="Click Apply in the UI after Review diff and open Receipts to capture 06_applied_receipt.png.",
    )
    conv.add_argument("--prompt", default=None, help="Prompt text.")
    conv.add_argument("--prompt-file", default=None, help="Read prompt text from file.")
    conv.add_argument("--timeout", type=float, default=900.0)
    conv.add_argument("--poll-interval", type=float, default=3.0)
    conv.add_argument("--out-dir", dest="sub_out_dir", default=None)

    coding = sub.add_parser("coding", help="Run a coding task through #/coding.")
    coding.add_argument("--objective", default=None, help="Objective text.")
    coding.add_argument("--objective-file", default=None, help="Read objective text from file.")
    coding.add_argument(
        "--seed-file",
        action="append",
        default=[],
        help="Seed file path, or 'target/rel/path::/abs/local/file' (repeatable).",
    )
    coding.add_argument("--project-notes", default=None, help="Optional project notes text.")
    coding.add_argument(
        "--project-notes-file", default=None, help="Read project notes from file."
    )
    coding.add_argument(
        "--native-builds-dir",
        default=str(DEFAULT_NATIVE_BUILDS_DIR),
        help="Path to StatePort native-builds directory for receipt.json lookup.",
    )
    coding.add_argument("--timeout", type=float, default=1800.0)
    coding.add_argument("--poll-interval", type=float, default=3.0)
    coding.add_argument("--out-dir", dest="sub_out_dir", default=None)

    backup = sub.add_parser(
        "showcase-backup",
        help="Record live GUI age-encrypted Backup -> Plan -> Approve -> Apply -> Reconcile showcase.",
    )
    backup.add_argument("--instance-id", required=True, help="Source StatePort instance ID.")
    backup.add_argument(
        "--destination-id",
        required=True,
        help="New destination instance ID to restore into (non-destructive).",
    )
    backup.add_argument("--out-dir", dest="sub_out_dir", default=None)

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    out_dir = getattr(args, "sub_out_dir", None) or args.out_dir

    if args.smoke:
        res = run_smoke_check(
            out_dir=out_dir,
            instance_id=args.smoke_instance,
            base_url=args.base_url,
            executable_path=args.chromium,
        )
        print(json.dumps(res, indent=2))
        return 0 if res["ok"] else 1

    if args.command == "conversation":
        prompt = args.prompt
        if args.prompt_file:
            prompt = Path(args.prompt_file).read_text(encoding="utf-8")
        if not prompt:
            parser.error("conversation requires --prompt or --prompt-file")
        res = run_conversation_gui(
            prompt=prompt,
            out_dir=out_dir,
            instance_id=args.instance_id,
            import_repo_name=args.import_repo,
            display_name=args.display_name,
            instance_name=args.instance_name,
            create_separate_copy=not args.reuse_existing,
            provider=args.provider,
            model=args.model,
            tool_mode=args.tool_mode,
            reasoning_effort=args.reasoning_effort,
            isolation_mode=args.isolation_mode,
            time_seconds=args.time_seconds,
            max_steps=args.max_steps,
            apply_proposal=args.apply_proposal,
            base_url=args.base_url,
            timeout_s=args.timeout,
            poll_interval_s=args.poll_interval,
            executable_path=args.chromium,
        )
        print(json.dumps(res, indent=2))
        if res.get("timedOut"):
            return 124
        if res.get("game_yielded"):
            return 75
        return 0

    if args.command == "coding":
        objective = args.objective
        if args.objective_file:
            objective = Path(args.objective_file).read_text(encoding="utf-8")
        if not objective:
            parser.error("coding requires --objective or --objective-file")
        notes = args.project_notes
        if args.project_notes_file:
            notes = Path(args.project_notes_file).read_text(encoding="utf-8")
        res = run_coding_gui(
            objective=objective,
            out_dir=out_dir,
            seed_files=args.seed_file,
            project_notes=notes,
            base_url=args.base_url,
            native_builds_dir=args.native_builds_dir,
            timeout_s=args.timeout,
            poll_interval_s=args.poll_interval,
            executable_path=args.chromium,
        )
        print(json.dumps(res, indent=2))
        if res.get("timedOut"):
            return 124
        if res.get("game_yielded"):
            return 75
        return 0

    if args.command == "showcase-backup":
        res = run_backup_restore_showcase(
            instance_id=args.instance_id,
            destination_id=args.destination_id,
            out_dir=out_dir,
            base_url=args.base_url,
            executable_path=args.chromium,
        )
        print(json.dumps(res, indent=2))
        return 0 if res.get("ok") else 1

    parser.print_help()
    return 2


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except PlaywrightTimeoutError as exc:
        print(json.dumps({"ok": False, "error": f"Playwright timeout: {exc}"}), file=sys.stderr)
        raise SystemExit(1)
