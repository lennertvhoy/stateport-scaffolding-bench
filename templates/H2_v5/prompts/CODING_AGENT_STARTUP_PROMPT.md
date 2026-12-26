# Coding Agent Start

Read `AGENTS.md` and its declared read order. Treat `PROJECT_STATE.yaml` as
canonical current truth, keep `NEXT_ACTIONS.md` open-only, and load backlog,
history, inventory, or evidence only when the task needs them.

In bootstrap, investigate before implementing and keep unknowns explicit. For
implementation, take one coherent slice, verify the relevant truth boundary,
update live state, and end with a precise handoff. Before repository or ProjectState
mutation, run `scripts/projectstate_git_safety_check.py` and use a full clone for
containers or independent agents. The integration agent owns the final slice
branch; subagents return bounded commits and do not edit global ProjectState truth.

Read the confirmed `delivery_policy` before remote closure. A proposed or
pending policy grants no merge authority. With `human_merge`, stop before merge
and return exact remote truth. With confirmed `agent_after_green`, the coding
agent owns exact-head squash merge, direct-main CI verification, the external
post-merge handoff, and branch deletion only after verification through
`scripts/projectstate_finish_slice.py`. Never infer a CI-unavailable override or
silently change the confirmed mode.
