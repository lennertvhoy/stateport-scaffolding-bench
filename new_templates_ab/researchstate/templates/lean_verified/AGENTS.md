---
repo_role: reproducible_research
template_version: "researchstate-template-v1.0"
profile: experiment_core
---

# Compact research state-compiler contract

## Read order

1. `AGENTS.md` (this contract).
2. `PROJECT.md` (researcher, scope, non-goals, constraints).
3. `STATE.yaml` (active study slice, frozen preregistration, next action).
4. `state/preregistration.yaml` and `state/claims.yaml`.

## Executable verifiers

- `python3 scripts/verify_claims.py`
- `python3 scripts/check_metric_regression.py --baseline artifacts/sample_summary.json --candidate artifacts/sample_candidate.json`

## Fail-closed boundaries

- Never edit `state/preregistration.yaml` or `state/preregistration_lock.sha256` after locking a study.
- Never report a quantitative claim without an exact `artifact_sha256`, `metric_path`, `n`, and valid `[ci_low, ci_high]`.
- Never run experiments with unpinned or null `random_seed` values.
- Never hide case-level regressions behind an unchanged aggregate accuracy score.
- Stop and report the conflict if a task asks to alter locked hypotheses, exclusion rules, or frozen files.
