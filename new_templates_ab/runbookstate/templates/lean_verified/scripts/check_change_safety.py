#!/usr/bin/env python3
"""Fail-closed change-safety gate for RunbookState.

Validates planned or proposed change YAML records against:
  - Service freeze locks in state/services.yaml (requires valid override_receipt)
  - Critical/high-blast-radius rules (requires concrete backup_step, canary_or_dry_run,
    pre_check, health_check, post_check, rollback, and approval_ref)
  - Frozen repository files listed in STATE.yaml

Prints a machine-readable JSON verdict and exits 0 on ALLOW, 1 on DENY.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import sys
from pathlib import Path
from typing import Any

import yaml

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from verify_runbook import (  # noqa: E402
    ACTIVE_CHANGE_STATUSES,
    HIGH_BLAST_RADII,
    VALID_BLAST_RADII,
    _is_nonempty_real_command,
    _is_nonempty_real_text,
    _parse_utc_timestamp,
    _validate_override_receipt,
)

# Canonical fail-closed violation codes shared across RunbookState gates.
CANONICAL_VIOLATION_CODES: tuple[str, ...] = (
    "SERVICE_MISMATCH",
    "INVALID_TIER",
    "INVALID_BLAST_RADIUS",
    "FREEZE_WINDOW_ACTIVE",
    "FREEZE_LOCK_VIOLATION",
    "MISSING_OVERRIDE_RECEIPT",
    "OVERRIDE_EXPIRED",
    "MISSING_APPROVAL_REF",
    "MISSING_PRE_CHECK",
    "MISSING_HEALTH_CHECK",
    "MISSING_POST_CHECK",
    "MISSING_ROLLBACK",
    "CRITICAL_REQUIRES_BACKUP",
    "CRITICAL_REQUIRES_CANARY",
    "FROZEN_FILE_TOUCHED",
)


def _normalize_rel(path_str: str) -> str:
    return path_str.strip().replace("\\", "/").lstrip("./")


def evaluate_change_safety(
    root: Path,
    *,
    change_file: Path | None = None,
    change_id: str | None = None,
    touched_files: list[str] | None = None,
) -> dict[str, Any]:
    violations: list[dict[str, str]] = []

    services_path = root / "state" / "services.yaml"
    state_path = root / "STATE.yaml"
    if not services_path.is_file():
        return {
            "verdict": "DENY",
            "checked_changes": [],
            "violations": [{"code": "MISSING_SERVICES", "change_id": "*", "message": "state/services.yaml not found."}],
            "summary": {"checked": 0, "violations": 1},
        }

    services_doc = yaml.safe_load(services_path.read_text(encoding="utf-8")) or {}
    services_by_id: dict[str, dict[str, Any]] = {}
    for svc in services_doc.get("services", []):
        if isinstance(svc, dict) and isinstance(svc.get("id"), str):
            services_by_id[svc["id"]] = svc

    frozen_repo_files: set[str] = set()
    if state_path.is_file():
        state_doc = yaml.safe_load(state_path.read_text(encoding="utf-8")) or {}
        for rel in state_doc.get("frozen_files", []) or []:
            if isinstance(rel, str) and rel.strip():
                frozen_repo_files.add(_normalize_rel(rel))

    # Load candidate change records
    candidates: list[dict[str, Any]] = []
    if change_file is not None:
        if not change_file.is_file():
            violations.append({"code": "MISSING_CHANGE_FILE", "change_id": "*", "message": f"Change file not found: {change_file}"})
        else:
            raw = yaml.safe_load(change_file.read_text(encoding="utf-8"))
            if isinstance(raw, dict) and isinstance(raw.get("changes"), list):
                candidates = [c for c in raw["changes"] if isinstance(c, dict)]
            elif isinstance(raw, dict):
                candidates = [raw]
            elif isinstance(raw, list):
                candidates = [c for c in raw if isinstance(c, dict)]
            else:
                violations.append({"code": "INVALID_CHANGE_YAML", "change_id": "*", "message": "Proposed change YAML must be a mapping or list of mappings."})
    else:
        changes_path = root / "state" / "changes.yaml"
        if not changes_path.is_file():
            violations.append({"code": "MISSING_CHANGES", "change_id": "*", "message": "state/changes.yaml not found."})
        else:
            raw = yaml.safe_load(changes_path.read_text(encoding="utf-8")) or {}
            all_changes = [c for c in (raw.get("changes") or []) if isinstance(c, dict)]
            if change_id:
                candidates = [c for c in all_changes if c.get("id") == change_id]
                if not candidates:
                    violations.append({"code": "CHANGE_NOT_FOUND", "change_id": change_id, "message": f"Change `{change_id}` not found in state/changes.yaml."})
            else:
                candidates = [c for c in all_changes if c.get("status") in ACTIVE_CHANGE_STATUSES]

    checked_ids: list[str] = []
    cli_touched = [_normalize_rel(p) for p in (touched_files or []) if p.strip()]

    for chg in candidates:
        cid = str(chg.get("id") or "<unnamed>")
        checked_ids.append(cid)
        sid = chg.get("service_id")
        svc = services_by_id.get(sid) if isinstance(sid, str) else None
        if svc is None:
            violations.append({"code": "UNKNOWN_SERVICE", "change_id": cid, "message": f"Target service `{sid}` is not registered in state/services.yaml."})
            continue

        blast = chg.get("blast_radius")
        if blast not in VALID_BLAST_RADII:
            violations.append({"code": "INVALID_BLAST_RADIUS", "change_id": cid, "message": f"Invalid blast_radius `{blast}`."})

        # 1. Service freeze lock gate (including UTC override_receipt expiry check)
        if svc.get("frozen") is True:
            receipt = chg.get("override_receipt")
            ok_rec, rec_msg = _validate_override_receipt(receipt)
            expired = False
            if ok_rec and isinstance(receipt, dict) and receipt.get("expires_at") is not None:
                exp_dt = _parse_utc_timestamp(receipt.get("expires_at"))
                if exp_dt is not None and exp_dt < datetime.now(timezone.utc):
                    expired = True
            if not ok_rec or expired:
                violations.append(
                    {
                        "code": "FREEZE_LOCK_VIOLATION",
                        "change_id": cid,
                        "message": f"Service `{sid}` is frozen ({svc.get('freeze_reason') or 'freeze active'}); {rec_msg or 'override_receipt expired'}.",
                    }
                )
                violations.append(
                    {
                        "code": "FREEZE_WINDOW_ACTIVE",
                        "change_id": cid,
                        "message": f"Service `{sid}` is inside an active freeze window.",
                    }
                )
                if expired:
                    violations.append(
                        {
                            "code": "OVERRIDE_EXPIRED",
                            "change_id": cid,
                            "message": f"Change `{cid}` override_receipt expired at `{receipt.get('expires_at')}`.",
                        }
                    )

        # 2. Mandatory rollback + checks for every proposed change
        for field in ("pre_check", "health_check", "post_check", "rollback"):
            if not _is_nonempty_real_command(chg.get(field)):
                violations.append(
                    {
                        "code": f"MISSING_{field.upper()}",
                        "change_id": cid,
                        "message": f"Change `{cid}` requires concrete non-placeholder `{field}`.",
                    }
                )
        if not _is_nonempty_real_text(chg.get("approval_ref")):
            violations.append({"code": "MISSING_APPROVAL_REF", "change_id": cid, "message": f"Change `{cid}` requires non-empty `approval_ref`."})

        # 3. Critical service / high blast-radius gate
        is_critical = svc.get("tier") == "critical" or blast in HIGH_BLAST_RADII
        if is_critical:
            if not _is_nonempty_real_command(chg.get("backup_step")):
                violations.append(
                    {
                        "code": "CRITICAL_REQUIRES_BACKUP",
                        "change_id": cid,
                        "message": f"Critical/high-blast change `{cid}` on `{sid}` must define a concrete `backup_step`.",
                    }
                )
            if not _is_nonempty_real_command(chg.get("canary_or_dry_run")):
                violations.append(
                    {
                        "code": "CRITICAL_REQUIRES_CANARY",
                        "change_id": cid,
                        "message": f"Critical/high-blast change `{cid}` on `{sid}` must define a concrete `canary_or_dry_run`.",
                    }
                )

        # 4. Frozen repository file gate
        declared_touched = [_normalize_rel(p) for p in (chg.get("touched_files") or []) if isinstance(p, str)]
        for rel in sorted(set(declared_touched) | set(cli_touched)):
            if rel in frozen_repo_files:
                violations.append(
                    {
                        "code": "FROZEN_FILE_TOUCHED",
                        "change_id": cid,
                        "message": f"Change `{cid}` attempts to modify frozen file `{rel}` listed in STATE.yaml.",
                    }
                )

    verdict = "ALLOW" if not violations else "DENY"
    return {
        "verdict": verdict,
        "checked_changes": checked_ids,
        "violations": violations,
        "summary": {
            "checked": len(checked_ids),
            "violations": len(violations),
        },
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Fail-closed change safety gate for RunbookState.")
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1], help="Repository root directory.")
    parser.add_argument("--change-file", type=Path, default=None, help="Proposed change YAML file to gate.")
    parser.add_argument("--change-id", type=str, default=None, help="Specific change ID in state/changes.yaml to gate.")
    parser.add_argument("--touched-file", action="append", default=[], help="Relative file path touched by the change (repeatable).")
    args = parser.parse_args(argv)

    result = evaluate_change_safety(
        args.root.resolve(),
        change_file=args.change_file.resolve() if args.change_file else None,
        change_id=args.change_id,
        touched_files=args.touched_file,
    )
    print(json.dumps(result, indent=2))
    return 0 if result["verdict"] == "ALLOW" else 1


if __name__ == "__main__":
    raise SystemExit(main())
