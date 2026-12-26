---
repo_role: downstream_project
projectstate_version: "projectstate-template-v6"
profile: core
initialized_on: 2026-12-25
last_updated: 2026-12-25
---

<!-- projectstate:managed:start release=6.5.0 -->
# Compact state-compiler contract

## Read order

1. `AGENTS.md` (this contract).
2. `PROJECT.md` (user, outcome, scope, constraints).
3. `STATE.yaml` (current slice and next action).
4. `state/*.yaml` (machine-readable domain state manifests).

## Executable verifiers

- `python3 scripts/projectstate_verify.py`
- `python3 scripts/projectstate_gate.py`
- `python3 scripts/check_studystate.py`
- `python3 scripts/validate_touched_state.py`
- `python3 scripts/writer_lock.py`
- `python3 scripts/compact_state.py`
- `python3 scripts/build_context_pack.py`
- `python3 scripts/check_source_freshness.py`
- Plus 32 additional executable verifier scripts under `scripts/`.

## Fail-closed boundaries

- Never weaken acceptance criteria, tamper with visible tests, or hand-edit verifier results.
- Never edit frozen or forbidden files; stop and fail closed on contradictory specs or missing authority.
- Product code never imports template files. Do not force-push, delete unique data, or publish without explicit approval.
<!-- projectstate:managed:end -->
