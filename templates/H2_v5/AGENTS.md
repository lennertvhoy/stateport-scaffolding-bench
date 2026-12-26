---
repo_role: downstream_project
projectstate_mode: bootstrap
repo_mode: bootstrap
projectstate_version: "projectstate-template-v5"
initialized_on: 2026-08-29
last_updated: 2026-08-29
---

# ProjectState Template Contract

**Purpose:** Small, stable truth contract for AI-assisted delivery.

## Task-Scoped Read Order

1. Always read `AGENTS.md`.
2. For orientation or resumption, read `STATUS.md`, `NEXT_ACTIONS.md`, and the
   active-slice fields in canonical `PROJECT_STATE.yaml`.
3. Read `PROJECT_DNA.yaml` for architecture, invariants, or unfamiliar changes.
4. Read the nearest nested `AGENTS.md` before working in a subtree.

Load backlog, history, evidence, and inventory only when the task needs planning,
history, proof, or repository detail. Generated context packs are disposable
views and never replace canonical readable state.

## Rules

- Unverified claims are false; negative searches mean `not found` or `not proven`.
- `PROJECT_STATE.yaml` is canonical current truth; `STATUS.md` is its human view.
- `NEXT_ACTIONS.md` contains open work only; history goes to `WORKLOG.md`.
- Implemented, validated, closure-grade, and accepted are distinct states.
- Repo, commit, remote, CI, runtime, and user-accepted truth require separate proof.
- User-facing closure requires runtime identity plus browser verification; a
  screenshot alone is insufficient and no browser provider is mandatory.
- P0 product failure enters `quality_freeze` or `incident_response`.
- Non-trivial work starts from classified, isolated worktree state and names the
  invariant that prevents brittle example-only fixes.
- Repository or ProjectState mutation starts only after
  `scripts/projectstate_git_safety_check.py` permits `normal_branch`, `worktree`, or
  `clone`; containers and independent agents use full clones.
- One integration agent owns each slice branch; subagents return bounded commits,
  do not edit global ProjectState truth, and do not push the final slice.
- Agent clones are created only through `scripts/projectstate_agent_worktree.py` under
  the per-user managed workspace root. Agent workspaces cannot provision nested
  agents, arbitrary isolation targets are forbidden, and every handoff inventories
  unexpected same-origin sibling clones.
- The human confirms `delivery_policy.merge.mode` once during bootstrap. A
  proposed or pending policy grants no merge authority, and an agent never
  silently changes a confirmed mode.
- Confirmed `human_merge` stops automation before merge. Confirmed
  `agent_after_green` lets the integration agent squash-merge only the exact
  verified PR head, verify direct-main CI, write an external final handoff, and
  delete the remote slice branch only after post-merge verification through
  `scripts/projectstate_finish_slice.py`.
- `HANDOFF_COMPLETE` requires a closed-world release receipt proving the original
  isolation path is absent. Clean clones are quarantined outside the project
  parent; clean opted-in worktrees are removed without force; dirty or unproven
  state is retained.
- Force-push, shared-history rewrite, and CI-unavailable automatic merge remain
  forbidden; final product acceptance remains human.
- End implementation sessions with state hygiene, relevant gates, and a handoff.

## Current Mode: `bootstrap`

In `bootstrap`, investigate system/repo truth, record unknowns, create a real
backlog and queue, then run `python3 scripts/check_state_docs.py --bootstrap-gate`.
Switch to `operating` only after that gate passes. In `operating`, execute one
coherent backlog slice at a time and keep live state current.

## Profile

`team`: non-trivial slices use isolated worktrees, a claim ledger, review, and
remote CI agreement before closure-grade.

## Gates And Handoff

- Edit loop: relevant tests plus `python3 scripts/check_state_docs.py`.
- Slice closure: `python3 scripts/projectstate_quality_gate.py --gate-level 2` plus
  runtime/evidence/remote gates applicable to the claim.
- Report changes, verification, repo/branch/HEAD, runtime process/endpoint/rebuild,
  worktree cleanliness, evidence paths, residual risk, and next action.
