# ResearchState

## User

Engineers, benchmark authors, and technical researchers running reproducible experiments and empirical investigations alongside coding agents.

## Goal

Keep preregistered hypotheses, random seeds, quantitative claims, and case-level comparisons in plain files checked by deterministic Python verifiers before any conclusion is published.

## Scope

- Preregistration manifest with hypotheses, primary metrics, exclusion rules, pinned random seed, sample-size targets, and SHA-256 lock (`state/preregistration.yaml`, `state/preregistration_lock.sha256`).
- Quantitative claims ledger binding every reported number to an artifact SHA-256, JSON dot-path, tolerance, sample size `n`, and confidence interval (`state/claims.yaml`).
- Case-level regression detector flagging hidden equal-score swaps even when aggregate accuracy stays flat (`scripts/check_metric_regression.py`).
- Executable claim and lock verifier (`scripts/verify_claims.py`).

## Non-goals

- Running distributed GPU training jobs or replacing experiment tracking servers.
- Performing hypothesis testing or statistical inference beyond deterministic verification.

## Durable constraints

- All verification runs locally with Python 3.11+ and PyYAML only.
- Locked preregistration files are immutable once frozen; amendments require a new versioned study ID.
- Humans own study design, exclusion criteria, and statistical interpretation.
