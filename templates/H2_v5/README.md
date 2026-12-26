# bench-target

This repository uses ProjectState `projectstate-template-v5` with the `team` profile.
ProjectState files coordinate current truth, a short queue, evidence, and executable
gates; they do not define this project's product behavior.

## Start

1. Read `AGENTS.md` and follow its declared task-scoped read order.
2. Replace bootstrap unknowns with observed project/runtime truth.
3. Review the proposed `agent_after_green` merge mode and explicitly confirm
   either `human_merge` or `agent_after_green` once during structured bootstrap.
   A pending proposal is not merge authorization.
4. Create a real queue linked to `BACKLOG.md`.
5. Run `python3 scripts/check_state_docs.py --bootstrap-gate` before switching
   from `bootstrap` to `operating`.

## Daily Checks

```bash
python3 scripts/check_state_docs.py
python3 scripts/projectstate_validate_schema.py
python3 scripts/projectstate_quality_gate.py --gate-level 1
```

## Git Safety

Before editing an existing repository, run one fail-closed preflight:

```bash
python3 scripts/projectstate_git_safety_check.py --mode normal_branch
```

Use full clones for containers or independent agents. Linked worktrees require
explicit trusted-local same-identity opt-in. A failed writable preflight means
diagnosis only until repair and an explicit `--restart-session` succeed.

## Delivery Policy

`human_merge` keeps merge as a human operation. Confirmed `agent_after_green`
lets the coding agent own exact-head squash merge and post-merge verification
after every configured review, evidence, remote-closure, and CI condition passes.
The agent never infers a CI-unavailable override, changes the confirmed mode, or
deletes the remote slice branch before verified main closure. Final product
acceptance remains human in either mode.

`PROJECTSTATE_ASSETS.json` records the exact workflow files installed for this
profile. Template-maintenance tests, fixtures, evidence, incidents, and release
history are intentionally excluded.
