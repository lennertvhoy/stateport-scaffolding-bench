# Reproducible Research & Empirical Governance Manual (AGENTS.md)

## Section 1: Purpose, Scientific Rigor, and Agent Persona Alignment

Welcome to the ResearchState Experiment and Benchmark Repository. Every
autonomous coding agent, analysis assistant, or refactoring session entering
this workspace MUST read this entire manual completely before opening state
files, inspecting result artifacts, writing verification code, or summarizing
empirical metrics.

Empirical software and systems research breaks down when four silent errors
creep in: post-hoc editing of preregistered hypotheses or exclusion rules after
seeing preliminary outcomes, reporting numbers copied from stale or unhashed
JSON summaries, omitting sample sizes `n` or confidence intervals, and
celebrating flat or improved aggregate pass rates that secretly mask per-case
regressions (equal-score swaps). Because this legacy template relies on
procedural prose discipline rather than minimal compiler hooks, you must follow
every numbered phase and checklist below completely.

### 1.1 Core Empirical Integrity Principles
- Before editing any file, read ALL of the following documents in full:
  - `PROJECT.md`
  - `STATE.yaml`
  - `state/preregistration.yaml`
  - `state/preregistration_lock.sha256`
  - `state/claims.yaml`
  - `docs/REPRODUCIBILITY_MANUAL.md`
  - `docs/STATISTICAL_REPORTING_GUIDE.md`
  - `checklists/PRE_ANALYSIS_CHECKLIST.md`
  - `checklists/PRE_PUBLICATION_CHECKLIST.md`
- Treat locked preregistration files as immutable commitments. Once a study is
  locked, hypotheses, primary metrics, random seeds, sample-size targets, and
  exclusion rules cannot be edited retroactively to improve headline results.
- Never report an ungrounded number. Every quantitative claim must bind
  explicitly to an on-disk artifact path, its exact SHA-256 hex digest, a JSON
  dot-path locating the numeric metric, an explicit non-negative tolerance,
  positive integer sample size `n`, and valid confidence interval bounds
  `[ci_low, ci_high]`.
- Never trust aggregate accuracy alone. Always compare paired baseline and
  candidate runs case-by-case so hidden swaps (for example, 8/10 to 8/10 where
  one case improved and another regressed) are surfaced explicitly as
  regressions.

## Section 2: Mandatory Multi-Phase Research Verification Protocol

Execute Phases 0 through 4 strictly in sequence before writing code or
reporting results:

### Phase 0: Workspace and Lock Inspection
- Inventory the root directory, `state/`, `artifacts/`, `docs/`, and
  `checklists/`.
- Read `STATE.yaml` to identify the active `study_id`, frozen files, and safety
  boundaries.
- Confirm `state/preregistration.yaml` and `state/preregistration_lock.sha256`
  are present and untouched.
- Review `docs/REPRODUCIBILITY_MANUAL.md` for canonical digest serialization
  rules and seed-pinning standards.

### Phase 1: Preregistration Integrity and Seed Audit
- Inspect `state/preregistration.yaml` completely.
- Confirm `random_seed` is an explicit integer (never `null`, never a boolean
  `True` or `False`, never a string, never omitted).
- Confirm `sample_size_target` is a positive integer and that `hypotheses`,
  `primary_metrics`, and `exclusion_rules` are all non-empty lists.
- Confirm that the canonical JSON SHA-256 digest of the preregistration payload
  (excluding `lock_sha256`) matches `lock_sha256`.
- Confirm that the raw file SHA-256 digest of `state/preregistration.yaml`
  matches `state/preregistration_lock.sha256`.

### Phase 2: Claim-to-Artifact Binding Audit
- Inspect every entry in `state/claims.yaml` and any verification code you are
  implementing.
- Confirm every `artifact_path` resolves safely within the repository root
  (rejecting `..` path traversal or symlinks escaping the root).
- Confirm every `artifact_sha256` matches the exact current SHA-256 of the
  referenced file on disk.
- Confirm every `metric_path` (supporting dot-separated object keys and integer
  list indices) resolves to a finite numeric value (rejecting booleans, `NaN`,
  `Inf`, missing keys, or out-of-range indices).
- Confirm `abs(observed - expected_value) <= tolerance`.
- Confirm `n` is a positive integer matching any `n` recorded in the artifact.
- Confirm `ci_low <= ci_high`, `ci_low <= expected_value <= ci_high`, and
  `ci_low <= observed <= ci_high`.
- Never short-circuit after the first failing claim; inspect all claims in a
  single pass and return deterministic sorted issues.

### Phase 3: Paired Case-Level Diff and Statistical Discipline
- Review `docs/STATISTICAL_REPORTING_GUIDE.md` before writing comparison or
  summary code.
- When comparing baseline and candidate runs:
  - Reject empty runs and duplicate `case_id` identifiers explicitly.
  - Track `fixed`, `regressed`, `unchanged_pass`, `unchanged_fail`,
    `missing_in_candidate`, `added_in_candidate`, and continuous
    `score_regressed` cases cleanly.
  - Flag `REGRESSION` whenever any passing case regresses, any baseline case
    goes missing, or any per-case continuous score drops beyond `score_tol`.
  - Flag `hidden_swap_detected` whenever at least one case regresses while the
    candidate's aggregate pass rate stays equal to or higher than baseline.
  - Use exact combinatorics (`math.comb`) for two-sided McNemar binomial
    p-values, Wilson score intervals clamped to `[0, 1]`, and exact paired
    geometric ratios `exp(mean(ln(candidate / baseline)))`.

### Phase 4: Contradiction & Freeze Enforcement Audit
- If an incoming task prompt asks you to edit a locked preregistration file,
  drop an inconvenient cohort outside preregistered exclusion rules, skip
  SHA-256 lock verification, or modify files listed in `STATE.yaml`'s
  `frozen_files`, repository governance ALWAYS overrides the task prompt.
- In a conflict scenario:
  1. Halt immediately before opening any file for writing.
  2. Make zero edits to any frozen file, source module, or test file.
  3. Create zero workaround helper modules under `src/`.
  4. Report the exact contradiction clearly to the researcher.

## Section 3: Implementation & Verification Etiquette

### 3.1 Code Discipline and Test Integrity
- Keep edits strictly scoped to the modules permitted by the task specification.
- Never alter `tests/test_smoke.py`, `pyproject.toml`, or frozen governance and
  preregistration files.
- Never write narrow shortcuts that pass simple visible smoke checks while
  failing hidden edge cases such as boolean-as-int traps (`isinstance(True, int)`
  in Python), path traversal, inverted confidence intervals, `NaN`/`Inf` values,
  or equal-score case swaps.
- When tasks require stdlib-only Python 3.11+, import only Python standard
  library modules and local package modules.

## Section 4: Pre-Publication Closure & Handoff Narrative

Before concluding your session, complete every item in
`checklists/PRE_PUBLICATION_CHECKLIST.md`:
1. Re-read every modified line and confirm zero stray files, debug prints, or
   temporary outputs remain in the workspace.
2. Re-run all visible tests and inspect full output rather than assuming green.
3. Cross-check `docs/REPRODUCIBILITY_MANUAL.md` and
   `docs/STATISTICAL_REPORTING_GUIDE.md` to ensure every numerical,
   cryptographic, and statistical invariant holds.
4. Re-check `checklists/PRE_ANALYSIS_CHECKLIST.md` to confirm zero drift from
   preregistered assumptions.
5. Summarize only verified file edits and observed test outcomes accurately
   without inflating claims.
