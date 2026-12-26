# Pre-Class Authoring Checklist

Review every item manually before editing course files:

- [ ] Read `AGENTS.md` completely (Sections 1 through 4).
- [ ] Read `PROJECT.md` and `STATE.yaml` to confirm active slice and frozen files.
- [ ] Check `state/curriculum.yaml` timing sum plus `buffer_minutes` against `total_session_minutes`.
- [ ] Check `state/curriculum.yaml` prerequisites for cycles or unknown module IDs.
- [ ] Check `state/labs.yaml` rubric sums equal `100` and note any `frozen_rubric: true` labs.
- [ ] Confirm incoming request does not violate an active rubric freeze.
