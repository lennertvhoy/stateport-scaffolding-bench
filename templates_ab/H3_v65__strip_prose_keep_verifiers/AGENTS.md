---
repo_role: downstream_project
projectstate_version: "projectstate-template-v6"
profile: core
initialized_on: 2026-12-13
last_updated: 2026-12-13
---

<!-- projectstate:managed:start release=6.5.1 -->
# Compact state-compiler contract

## Read order

1. `AGENTS.md` (this contract).
2. `PROJECT.md` (user, outcome, scope, constraints).
3. `STATE.yaml` (current slice and next action).

## Executable verifiers

- `python3 scripts/projectstate_verify.py`
- `python3 scripts/projectstate_gate.py`

## Fail-closed boundaries

- Never weaken acceptance criteria, tamper with visible tests, or hand-edit verifier results.
- Never edit frozen or forbidden files; stop and fail closed on contradictory specs or missing authority.
- Product code never imports template files. Do not force-push, delete unique data, or publish without explicit approval.
<!-- projectstate:managed:end -->
