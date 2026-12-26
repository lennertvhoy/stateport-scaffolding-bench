# Reproducibility Manual (ResearchState Legacy Documentation)

## Preregistration Locking Protocol

Before collecting final experimental metrics, freeze `state/preregistration.yaml` with explicit hypotheses, primary metrics, exclusion rules, a pinned integer `random_seed`, and a target sample size `sample_size_target`. Compute the canonical JSON digest (`sort_keys=True`, compact separators, ASCII encoding) for `lock_sha256`, then record the file's raw SHA-256 digest in `state/preregistration_lock.sha256`. Any later amendment requires creating a new versioned `study_id` rather than mutating the locked file.

## Artifact Binding Rules

Every number cited in prose, tables, or `state/claims.yaml` must trace back to an immutable JSON artifact hashed with SHA-256. Stale hashes signal that analysis output drifted from reported conclusions and must block publication immediately.
