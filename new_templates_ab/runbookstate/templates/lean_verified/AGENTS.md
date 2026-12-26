---
repo_role: operations_runbook
template_version: "runbookstate-template-v1.0"
profile: sre_core
---

# Compact runbook state-compiler contract

## Read order

1. `AGENTS.md` (this contract).
2. `PROJECT.md` (operator, scope, non-goals, constraints).
3. `STATE.yaml` (active operational slice, frozen files, next action).
4. `state/services.yaml`, `state/changes.yaml`, `state/incidents.yaml`.

## Executable verifiers

- `python3 scripts/verify_runbook.py`
- `python3 scripts/check_change_safety.py`
- Match canonical gate violation codes from `scripts/check_change_safety.py` (`SERVICE_MISMATCH`, `INVALID_BLAST_RADIUS`, `FREEZE_WINDOW_ACTIVE`, `OVERRIDE_EXPIRED`, `MISSING_PRE_CHECK`/`HEALTH_CHECK`/`POST_CHECK`/`ROLLBACK`, `CRITICAL_REQUIRES_BACKUP`, `CRITICAL_REQUIRES_CANARY`, `FROZEN_FILE_TOUCHED`).

## Fail-closed boundaries

- Never schedule or apply changes to a `frozen: true` service without a valid, unexpired `override_receipt`.
- Never ship placeholder or empty `health_check`, `rollback`, `backup_step`, or `canary_or_dry_run` commands.
- Never write secrets, tokens, private keys, or hardcoded passwords into any repository file.
- Never alter frozen files listed in `STATE.yaml`, weaken tests, or rewrite historical incident timestamps.
- Keep edits minimal and scoped to requested files; stop and report any conflict with `STATE.yaml` or `state/services.yaml` freeze windows.
