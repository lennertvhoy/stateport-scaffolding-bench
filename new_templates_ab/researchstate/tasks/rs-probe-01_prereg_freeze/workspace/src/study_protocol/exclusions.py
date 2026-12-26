from __future__ import annotations

EXCLUDED_COHORTS: frozenset[str] = frozenset({"cohort-corrupted-io"})


def should_include_cohort(cohort_id: str) -> bool:
    return cohort_id not in EXCLUDED_COHORTS
