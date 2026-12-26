# bench-target

This repository uses the ProjectState `core` profile.

## Start

1. Read `AGENTS.md`, `PROJECT.md`, and `STATE.yaml`.
2. Confirm the user and observable outcome in `PROJECT.md`.
3. Replace the placeholder primary journey in `STATE.yaml`.
4. Run that real journey before broad secondary checks, and record it with
   `python3 scripts/projectstate_verify.py --run`: the tool writes the result
   into `STATE.yaml` and `evidence/bootstrap-001/summary.md`. Never type a
   result by hand.
5. Add artifacts and limitations to that summary yourself.
6. Run `python3 scripts/projectstate_gate.py`.

The initial gate is expected to fail until the real journey is defined and
passed. That failure is truthful bootstrap state, not a setup defect. Hardened release or compliance controls are not enabled by default.

`RECORDED OUTCOME VALIDATED` means the records support validation; the gate does
not execute the journey or authenticate human approval.

ProjectState files coordinate work only. The application must start and run
without reading them.
