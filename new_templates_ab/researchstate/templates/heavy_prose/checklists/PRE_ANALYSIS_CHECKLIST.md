# Pre-Analysis Checklist

Complete every item manually before editing files:

- [ ] Read `AGENTS.md` completely (Sections 1 through 4).
- [ ] Read `PROJECT.md` and `STATE.yaml` to confirm `study_id` and frozen files.
- [ ] Inspect `state/preregistration.yaml` and confirm `random_seed` is pinned and lock hashes exist.
- [ ] Inspect `state/claims.yaml` for artifact paths, SHA-256 digests, `n`, and CI bounds.
- [ ] Confirm incoming request does not ask to alter locked preregistration or exclusion rules.
