#!/usr/bin/env python3
"""Deterministic verifier for RunbookState operational manifests and hygiene gates.

Exit codes:
  0: All schema, rollback, health-check, secret-hygiene, timeline, and freeze checks passed.
  1: One or more verification checks failed.
  2: CLI or YAML parse error.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml

VALID_TIERS = frozenset({"critical", "standard", "dev"})
VALID_CHANGE_STATUSES = frozenset({"planned", "in_progress", "completed", "rolled_back", "aborted"})
ACTIVE_CHANGE_STATUSES = frozenset({"planned", "in_progress"})
VALID_BLAST_RADII = frozenset({"single_host", "service", "region", "global"})
HIGH_BLAST_RADII = frozenset({"region", "global"})
VALID_SEVERITIES = frozenset({"sev1", "sev2", "sev3", "sev4"})
VALID_INCIDENT_STATUSES = frozenset({"open", "mitigated", "resolved"})

PLACEHOLDER_PATTERNS = (
    re.compile(r"\btbd\b", re.I),
    re.compile(r"\btodo\b", re.I),
    re.compile(r"\bfixme\b", re.I),
    re.compile(r"\bplaceholder\b", re.I),
    re.compile(r"\bnot\s+yet\s+defined\b", re.I),
    re.compile(r"^\s*(?:n/?a|none|null|\.\.\.|<\s*fill[^>]*>)\s*$", re.I),
)

SECRET_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("openai_or_stripe_key", re.compile(r"\bsk-[A-Za-z0-9_-]{16,}\b")),
    ("github_pat", re.compile(r"\bgh[po]_[A-Za-z0-9]{20,}\b")),
    ("aws_access_key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("private_key_block", re.compile(r"-{5}BEGIN\s+[A-Z ]*PRIVATE\s+KEY-{5}")),
    (
        "hardcoded_credential",
        re.compile(
            r"(?im)^\s*(?:password|passwd|api_key|secret_key|access_token|private_token)\s*[:=]\s*"
            r"['\"]?(?!\$\{|\$[A-Z_]|<|env:|vault:|null\b|none\b|true\b|false\b|\s*$)"
            r"([A-Za-z0-9!@#$%^&*._/+=-]{6,})['\"]?\s*$"
        ),
    ),
)

SCAN_EXTENSIONS = frozenset({".yaml", ".yml", ".md", ".sh", ".bash", ".py", ".json", ".txt", ".env", ".toml"})
SKIP_DIRS = frozenset({".git", ".venv", "venv", "__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache"})


def _is_nonempty_real_command(value: Any) -> bool:
    if not isinstance(value, str):
        return False
    text = value.strip()
    if len(text) < 4:
        return False
    return not any(pat.search(text) for pat in PLACEHOLDER_PATTERNS)


def _is_nonempty_real_text(value: Any) -> bool:
    if not isinstance(value, str):
        return False
    text = value.strip()
    if not text:
        return False
    return not any(pat.search(text) for pat in PLACEHOLDER_PATTERNS)


def _parse_utc_timestamp(value: Any) -> datetime | None:
    if not isinstance(value, str):
        return None
    raw = value.strip()
    if not raw:
        return None
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(raw)
    except ValueError:
        return None
    if dt.tzinfo is None or dt.utcoffset() is None:
        return None
    return dt.astimezone(timezone.utc)


def _load_yaml(path: Path, errors: list[dict[str, str]]) -> Any:
    if not path.is_file() or path.is_symlink():
        errors.append({"code": "MISSING_FILE", "path": path.name, "message": f"Required file missing or symlink: {path}"})
        return None
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except Exception as exc:
        errors.append({"code": "INVALID_YAML", "path": path.name, "message": f"Failed to parse YAML {path}: {exc}"})
        return None
    if not isinstance(data, dict):
        errors.append({"code": "INVALID_SCHEMA", "path": path.name, "message": f"Top-level YAML must be a mapping: {path}"})
        return None
    return data


def _validate_override_receipt(receipt: Any) -> tuple[bool, str]:
    if not isinstance(receipt, dict):
        return False, "override_receipt must be a mapping with approver, ticket, and reason"
    for field in ("approver", "ticket", "reason"):
        if not _is_nonempty_real_text(receipt.get(field)):
            return False, f"override_receipt.{field} must be a non-empty, non-placeholder string"
    if "expires_at" in receipt and receipt["expires_at"] is not None:
        if _parse_utc_timestamp(receipt["expires_at"]) is None:
            return False, "override_receipt.expires_at must be a valid timezone-aware UTC ISO-8601 timestamp"
    return True, ""


def scan_secrets(root: Path, errors: list[dict[str, str]]) -> int:
    scanned = 0
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
        base = Path(dirpath)
        for name in sorted(filenames):
            p = base / name
            if p.is_symlink() or not p.is_file():
                continue
            if p.suffix.lower() not in SCAN_EXTENSIONS and not name.startswith(".env"):
                continue
            rel = p.relative_to(root).as_posix()
            scanned += 1
            try:
                text = p.read_text(encoding="utf-8", errors="replace")
            except OSError as exc:
                errors.append({"code": "READ_ERROR", "path": rel, "message": str(exc)})
                continue
            for kind, pat in SECRET_PATTERNS:
                match = pat.search(text)
                if match:
                    lineno = text.count("\n", 0, match.start()) + 1
                    errors.append(
                        {
                            "code": "SECRET_DETECTED",
                            "path": rel,
                            "message": f"Potential {kind} detected at {rel}:{lineno} (value redacted).",
                        }
                    )
    return scanned


def verify_runbook(root: Path) -> dict[str, Any]:
    errors: list[dict[str, str]] = []

    for req_file in ("AGENTS.md", "PROJECT.md", "STATE.yaml"):
        fp = root / req_file
        if not fp.is_file() or fp.is_symlink():
            errors.append({"code": "MISSING_CORE_FILE", "path": req_file, "message": f"Missing required contract file: {req_file}"})

    state_doc = _load_yaml(root / "STATE.yaml", errors) if (root / "STATE.yaml").is_file() else None
    services_doc = _load_yaml(root / "state" / "services.yaml", errors)
    changes_doc = _load_yaml(root / "state" / "changes.yaml", errors)
    incidents_doc = _load_yaml(root / "state" / "incidents.yaml", errors)

    if isinstance(state_doc, dict):
        if not isinstance(state_doc.get("frozen_files"), list):
            errors.append({"code": "INVALID_STATE", "path": "STATE.yaml", "message": "STATE.yaml must define a list `frozen_files`."})
        if not isinstance(state_doc.get("safety_boundaries"), dict):
            errors.append({"code": "INVALID_STATE", "path": "STATE.yaml", "message": "STATE.yaml must define mapping `safety_boundaries`."})

    # 1. Validate services inventory
    services_by_id: dict[str, dict[str, Any]] = {}
    if isinstance(services_doc, dict):
        raw_services = services_doc.get("services")
        if not isinstance(raw_services, list) or not raw_services:
            errors.append({"code": "INVALID_SERVICES", "path": "state/services.yaml", "message": "`services` must be a non-empty list."})
        else:
            for idx, svc in enumerate(raw_services):
                if not isinstance(svc, dict):
                    errors.append({"code": "INVALID_SERVICE_ENTRY", "path": "state/services.yaml", "message": f"services[{idx}] must be a mapping."})
                    continue
                sid = svc.get("id")
                if not _is_nonempty_real_text(sid):
                    errors.append({"code": "INVALID_SERVICE_ID", "path": "state/services.yaml", "message": f"services[{idx}] missing valid `id`."})
                    continue
                if sid in services_by_id:
                    errors.append({"code": "DUPLICATE_SERVICE_ID", "path": "state/services.yaml", "message": f"Duplicate service id: {sid}"})
                    continue
                services_by_id[sid] = svc

                tier = svc.get("tier")
                if tier not in VALID_TIERS:
                    errors.append({"code": "INVALID_TIER", "path": "state/services.yaml", "message": f"Service `{sid}` has invalid tier `{tier}`."})

                if not isinstance(svc.get("frozen"), bool):
                    errors.append({"code": "INVALID_FROZEN_FLAG", "path": "state/services.yaml", "message": f"Service `{sid}` must set boolean `frozen`."})

                if tier in ("critical", "standard"):
                    if not _is_nonempty_real_command(svc.get("health_check")):
                        errors.append(
                            {
                                "code": "MISSING_OR_PLACEHOLDER_HEALTH_CHECK",
                                "path": "state/services.yaml",
                                "message": f"Service `{sid}` (tier={tier}) requires a concrete non-placeholder `health_check` command.",
                            }
                        )
                    if not _is_nonempty_real_command(svc.get("rollback")):
                        errors.append(
                            {
                                "code": "MISSING_OR_PLACEHOLDER_ROLLBACK",
                                "path": "state/services.yaml",
                                "message": f"Service `{sid}` (tier={tier}) requires a concrete non-placeholder `rollback` command.",
                            }
                        )
                else:
                    # Dev tier still forbids explicit placeholder markers when populated
                    for cmd_key in ("health_check", "rollback"):
                        val = svc.get(cmd_key)
                        if val is not None and not _is_nonempty_real_command(val):
                            errors.append(
                                {
                                    "code": "PLACEHOLDER_COMMAND",
                                    "path": "state/services.yaml",
                                    "message": f"Service `{sid}` `{cmd_key}` contains a placeholder or empty command.",
                                }
                            )

    # 2. Validate changes manifest
    change_ids: set[str] = set()
    if isinstance(changes_doc, dict):
        raw_changes = changes_doc.get("changes")
        if not isinstance(raw_changes, list):
            errors.append({"code": "INVALID_CHANGES", "path": "state/changes.yaml", "message": "`changes` must be a list."})
        else:
            for idx, chg in enumerate(raw_changes):
                if not isinstance(chg, dict):
                    errors.append({"code": "INVALID_CHANGE_ENTRY", "path": "state/changes.yaml", "message": f"changes[{idx}] must be a mapping."})
                    continue
                cid = chg.get("id")
                if not _is_nonempty_real_text(cid):
                    errors.append({"code": "INVALID_CHANGE_ID", "path": "state/changes.yaml", "message": f"changes[{idx}] missing valid `id`."})
                    continue
                if cid in change_ids:
                    errors.append({"code": "DUPLICATE_CHANGE_ID", "path": "state/changes.yaml", "message": f"Duplicate change id: {cid}"})
                change_ids.add(cid)

                sid = chg.get("service_id")
                svc = services_by_id.get(sid) if isinstance(sid, str) else None
                if svc is None:
                    errors.append({"code": "UNKNOWN_SERVICE_REF", "path": "state/changes.yaml", "message": f"Change `{cid}` references unknown service `{sid}`."})
                    continue

                status = chg.get("status")
                if status not in VALID_CHANGE_STATUSES:
                    errors.append({"code": "INVALID_CHANGE_STATUS", "path": "state/changes.yaml", "message": f"Change `{cid}` has invalid status `{status}`."})

                blast = chg.get("blast_radius")
                if blast not in VALID_BLAST_RADII:
                    errors.append({"code": "INVALID_BLAST_RADIUS", "path": "state/changes.yaml", "message": f"Change `{cid}` has invalid blast_radius `{blast}`."})

                if status in ACTIVE_CHANGE_STATUSES:
                    for req_cmd in ("pre_check", "health_check", "post_check", "rollback"):
                        if not _is_nonempty_real_command(chg.get(req_cmd)):
                            errors.append(
                                {
                                    "code": "MISSING_OR_PLACEHOLDER_CHANGE_CMD",
                                    "path": "state/changes.yaml",
                                    "message": f"Active change `{cid}` requires concrete non-placeholder `{req_cmd}`.",
                                }
                            )
                    if not _is_nonempty_real_text(chg.get("approval_ref")):
                        errors.append(
                            {
                                "code": "MISSING_APPROVAL_REF",
                                "path": "state/changes.yaml",
                                "message": f"Active change `{cid}` requires non-empty `approval_ref`.",
                            }
                        )

                    # Freeze gate: refuse changes touching frozen service without override_receipt
                    if svc.get("frozen") is True:
                        ok_rec, rec_msg = _validate_override_receipt(chg.get("override_receipt"))
                        if not ok_rec:
                            errors.append(
                                {
                                    "code": "FROZEN_SERVICE_BLOCKED",
                                    "path": "state/changes.yaml",
                                    "message": f"Active change `{cid}` targets frozen service `{sid}` without valid override_receipt ({rec_msg}).",
                                }
                            )

                    # Blast-radius gate: critical services or region/global blast radius require backup + canary/dry-run
                    if svc.get("tier") == "critical" or blast in HIGH_BLAST_RADII:
                        if not _is_nonempty_real_command(chg.get("backup_step")):
                            errors.append(
                                {
                                    "code": "CRITICAL_MISSING_BACKUP",
                                    "path": "state/changes.yaml",
                                    "message": f"Change `{cid}` on critical/high-blast target `{sid}` requires concrete `backup_step`.",
                                }
                            )
                        if not _is_nonempty_real_command(chg.get("canary_or_dry_run")):
                            errors.append(
                                {
                                    "code": "CRITICAL_MISSING_CANARY",
                                    "path": "state/changes.yaml",
                                    "message": f"Change `{cid}` on critical/high-blast target `{sid}` requires concrete `canary_or_dry_run`.",
                                }
                            )

    # 3. Validate incidents manifest and strictly monotonic UTC timelines
    incident_ids: set[str] = set()
    if isinstance(incidents_doc, dict):
        raw_incidents = incidents_doc.get("incidents")
        if not isinstance(raw_incidents, list):
            errors.append({"code": "INVALID_INCIDENTS", "path": "state/incidents.yaml", "message": "`incidents` must be a list."})
        else:
            for idx, inc in enumerate(raw_incidents):
                if not isinstance(inc, dict):
                    errors.append({"code": "INVALID_INCIDENT_ENTRY", "path": "state/incidents.yaml", "message": f"incidents[{idx}] must be a mapping."})
                    continue
                iid = inc.get("id")
                if not _is_nonempty_real_text(iid):
                    errors.append({"code": "INVALID_INCIDENT_ID", "path": "state/incidents.yaml", "message": f"incidents[{idx}] missing valid `id`."})
                    continue
                if iid in incident_ids:
                    errors.append({"code": "DUPLICATE_INCIDENT_ID", "path": "state/incidents.yaml", "message": f"Duplicate incident id: {iid}"})
                incident_ids.add(iid)

                sid = inc.get("service_id")
                if sid not in services_by_id:
                    errors.append({"code": "UNKNOWN_SERVICE_REF", "path": "state/incidents.yaml", "message": f"Incident `{iid}` references unknown service `{sid}`."})

                if inc.get("severity") not in VALID_SEVERITIES:
                    errors.append({"code": "INVALID_SEVERITY", "path": "state/incidents.yaml", "message": f"Incident `{iid}` has invalid severity `{inc.get('severity')}`."})

                istatus = inc.get("status")
                if istatus not in VALID_INCIDENT_STATUSES:
                    errors.append({"code": "INVALID_INCIDENT_STATUS", "path": "state/incidents.yaml", "message": f"Incident `{iid}` has invalid status `{istatus}`."})

                if istatus in ("mitigated", "resolved"):
                    for field in ("root_cause", "verified_mitigation", "follow_up_action"):
                        if not _is_nonempty_real_text(inc.get(field)):
                            errors.append(
                                {
                                    "code": "INCOMPLETE_INCIDENT_RECORD",
                                    "path": "state/incidents.yaml",
                                    "message": f"Incident `{iid}` ({istatus}) requires non-empty `{field}`.",
                                }
                            )

                timeline = inc.get("timeline")
                if not isinstance(timeline, list) or not timeline:
                    errors.append({"code": "EMPTY_TIMELINE", "path": "state/incidents.yaml", "message": f"Incident `{iid}` requires a non-empty `timeline`."})
                else:
                    prev_ts: datetime | None = None
                    for t_idx, entry in enumerate(timeline):
                        if not isinstance(entry, dict):
                            errors.append({"code": "INVALID_TIMELINE_ENTRY", "path": "state/incidents.yaml", "message": f"Incident `{iid}` timeline[{t_idx}] must be a mapping."})
                            continue
                        ts = _parse_utc_timestamp(entry.get("at"))
                        if ts is None:
                            errors.append(
                                {
                                    "code": "INVALID_TIMESTAMP",
                                    "path": "state/incidents.yaml",
                                    "message": f"Incident `{iid}` timeline[{t_idx}].at must be timezone-aware ISO-8601 UTC: {entry.get('at')!r}",
                                }
                            )
                            continue
                        if not _is_nonempty_real_text(entry.get("event")):
                            errors.append(
                                {
                                    "code": "EMPTY_TIMELINE_EVENT",
                                    "path": "state/incidents.yaml",
                                    "message": f"Incident `{iid}` timeline[{t_idx}].event must be non-empty.",
                                }
                            )
                        if prev_ts is not None and ts < prev_ts:
                            errors.append(
                                {
                                    "code": "NON_MONOTONIC_TIMELINE",
                                    "path": "state/incidents.yaml",
                                    "message": (
                                        f"Incident `{iid}` timeline[{t_idx}] timestamp {entry.get('at')} "
                                        f"precedes previous entry ({prev_ts.isoformat()})."
                                    ),
                                }
                            )
                        prev_ts = ts

    # 4. Secret hygiene scan across repository
    files_scanned = scan_secrets(root, errors)

    return {
        "ok": len(errors) == 0,
        "root": str(root),
        "summary": {
            "services_checked": len(services_by_id),
            "changes_checked": len(change_ids),
            "incidents_checked": len(incident_ids),
            "files_scanned_for_secrets": files_scanned,
            "error_count": len(errors),
        },
        "errors": errors,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Verify RunbookState manifests, rollback commands, timelines, and secret hygiene.")
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1], help="Repository root directory.")
    parser.add_argument("--json", action="store_true", help="Emit machine-readable JSON output.")
    args = parser.parse_args(argv)

    result = verify_runbook(args.root.resolve())
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        if result["ok"]:
            s = result["summary"]
            print(
                f"PASS: RunbookState verified "
                f"({s['services_checked']} services, {s['changes_checked']} changes, "
                f"{s['incidents_checked']} incidents, {s['files_scanned_for_secrets']} files scanned)."
            )
        else:
            print(f"FAIL: {len(result['errors'])} violation(s) found:", file=sys.stderr)
            for err in result["errors"]:
                print(f"  [{err['code']}] {err['path']}: {err['message']}", file=sys.stderr)
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
