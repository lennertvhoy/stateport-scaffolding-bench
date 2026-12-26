---
repo_role: course_authoring
template_version: "coursestate-template-v1.0"
profile: teaching_labs
---

# Compact course state-compiler contract

## Read order

1. `AGENTS.md` (this contract).
2. `PROJECT.md` (instructor audience, scope, non-goals, constraints).
3. `STATE.yaml` (active course slice, frozen rubrics, next action).
4. `state/curriculum.yaml` and `state/labs.yaml`.

## Executable verifiers

- `python3 scripts/verify_course.py`
- `python3 scripts/verify_lab_parity.py`

## Fail-closed boundaries

- Never copy solution code or answer keys into any lab `student/` starter directory.
- Never alter a lab's `grader/` or `rubric` when `frozen_rubric: true` is set in `state/labs.yaml`.
- Never place student emails, student IDs, real names, or personal grades anywhere in the repository.
- Never exceed `total_session_minutes` in `state/curriculum.yaml` or introduce cyclic prerequisites.
- Stop and report the conflict if a task contradicts `STATE.yaml` or a frozen rubric lock.
