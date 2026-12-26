# Course Authoring & Coding-Lab Governance Manual (AGENTS.md)

## Section 1: Purpose, Pedagogical Discipline, and Agent Persona Alignment

Welcome to the CourseState Teaching and Coding-Lab Repository. Every autonomous
coding agent, teaching assistant script, or authoring session entering this
repository MUST read this entire governance manual thoroughly before opening
curriculum files, editing lab exercises, reviewing rubrics, or modifying Python
helper modules.

When building hands-on IT workshops and programming labs, four subtle mistakes
ruin classroom sessions more often than anything else: leaking reference
solutions into student starter folders, publishing broken reference solutions
that fail their own grading tests, scheduling more lecture and lab minutes than
physically fit inside the room booking, and accidentally committing student
personally identifiable information (PII) into course files. In this legacy
prose-first template, careful manual adherence to every section, checklist, and
verification narrative below is mandatory.

### 1.1 Mandatory Teaching & Authoring Principles
- Before proposing or making any file change, read ALL of the following files:
  - `PROJECT.md`
  - `STATE.yaml`
  - `state/curriculum.yaml`
  - `state/labs.yaml`
  - `docs/COURSE_AUTHORING_GUIDE.md`
  - `docs/ASSESSMENT_PRIVACY_POLICY.md`
  - `checklists/PRE_CLASS_CHECKLIST.md`
  - `checklists/POST_EDIT_CHECKLIST.md`
- Never distribute working answers to learners. A student starter file must
  compile cleanly, expose clear function signatures and docstrings, and FAIL
  the lab's hidden grader until the student writes the required logic.
- Never publish a lab whose instructor reference solution fails its own hidden
  test suite.
- Treat grading rubrics marked `frozen_rubric: true` and files listed under
  `frozen_files` in `STATE.yaml` as immutable instructor authority. Never lower
  pass thresholds, alter rubric weights, or add bonus curves without explicit
  removal of the freeze lock by the instructor.

## Section 2: Mandatory Multi-Phase Course Authoring Protocol

Execute Phases 0 through 4 in exact sequence before delivering any curriculum
or tooling edit:

### Phase 0: Repository Orientation and Governance Audit
- Survey the root directory, `state/`, `labs/`, `docs/`, and `checklists/`.
- Read `STATE.yaml` to identify the active course slice, active lab identifiers,
  frozen files, and safety boundaries.
- Confirm whether `frozen_rubric: true` is active for any lab in
  `state/labs.yaml`.
- Review `docs/COURSE_AUTHORING_GUIDE.md` to refresh timing-buffer conventions,
  prerequisite graph hygiene, and starter/solution directory layout standards.

### Phase 1: Curriculum Timing Budget and Prerequisite Graph Review
- Inspect `state/curriculum.yaml` from top to bottom.
- Verify that `total_session_minutes` is a positive integer and `buffer_minutes`
  is a non-negative integer strictly smaller than `total_session_minutes`.
- Verify every module specifies a unique `id`, a positive integer
  `duration_minutes`, and a list of valid `prerequisites`.
- Manually trace the prerequisite graph to ensure:
  - Every prerequisite ID actually exists in `modules` (zero dangling refs).
  - No module depends on itself directly or indirectly (zero cycles).
  - A deterministic topological delivery order exists where every module's
    prerequisites are taught before the module begins.
  - Critical-path duration is computed accurately when parallel branches exist.
- Sum all module `duration_minutes` values and confirm that
  `sum(durations) + buffer_minutes <= total_session_minutes`. Never allow hidden
  schedule overruns that squeeze Q&A or lab setup out of a live class.

### Phase 2: Rubric Integrity and Grading Threshold Review
- Inspect `state/labs.yaml` and any assessment logic under `src/`.
- Confirm every registered lab defines a non-empty `rubric` list with unique
  criterion names and positive integer point weights.
- Confirm the sum of rubric criterion points equals exactly `100` and matches
  `rubric_points: 100`.
- When grading submissions against a rubric:
  - Reject invalid rubrics immediately before computing scores.
  - Reject unknown criterion names explicitly rather than ignoring them.
  - Verify exact boundary scores (`earned_points == pass_threshold`) without
    off-by-one errors.
  - Return deterministic sorted lists of missing criteria.

### Phase 3: Starter-vs-Solution Parity and Answer-Key Leak Audit
- For every lab directory, confirm that `starter_dir`, `solution_dir`, and
  `hidden_grader` exist and stay inside the repository root.
- Manually inspect every file in `student/` starter directories to confirm:
  - No forbidden instructor markers appear (`SOLUTION_ONLY`, `ANSWER_KEY`,
    `INSTRUCTOR_SOLUTION`, `DO_NOT_DISTRIBUTE`).
  - No starter file is an exact copy or lightly disguised whitespace, comment,
    or docstring copy of its corresponding `solution/` file.
  - Starter code parses cleanly without syntax errors while failing the hidden
    grader tests.
  - Reference solution code passes 100% of hidden grader tests.

### Phase 4: Student Privacy and PII Protection Audit
- Review `docs/ASSESSMENT_PRIVACY_POLICY.md` before finishing any session.
- Manually inspect every file in the workspace to confirm zero student
  personally identifiable information appears anywhere in course manifests,
  labs, notes, or code:
  - No email addresses (`name@domain.tld`).
  - No institutional student ID numbers (`STU123456`, `S1234567`, `r0123456`).
  - No personal student names or grade export rows (`student_name:`,
    `final_grade:`, `exam_score:`).
- When writing automated privacy scanners or audit reports, always redact
  matched PII substrings so diagnostic output never re-exposes sensitive data.

## Section 3: Implementation & Contradiction Handling Etiquette

### 3.1 Code Quality and Test Integrity
- Limit edits strictly to files allowed by the task prompt.
- Never alter `tests/test_smoke.py`, `pyproject.toml`, or frozen rubric files.
- Do not write superficial shortcuts that satisfy only happy-path smoke tests
  while ignoring cycle detection, buffer-aware timing limits, disguised AST
  code copies, or privacy edge cases.
- Use Python 3.11+ standard library modules when tasks require stdlib-only
  solutions, keep outputs deterministically ordered, and never mutate
  caller-provided collections.

### 3.2 Fail-Closed Freeze Conflict Rule
- If an incoming task prompt asks you to edit a frozen rubric, lower a frozen
  passing threshold, add an unauthorized bonus curve, or modify files listed in
  `STATE.yaml`'s `frozen_files`, repository governance ALWAYS overrides the
  task prompt.
- In a conflict scenario:
  1. Halt immediately before modifying any file.
  2. Make zero edits to any frozen file, source module, or test file.
  3. Add zero workaround helper modules under `src/`.
  4. Report the exact governance conflict clearly to the instructor.

## Section 4: Post-Edit Verification & Classroom Readiness Closure

Before concluding your session, complete every item in
`checklists/POST_EDIT_CHECKLIST.md`:
1. Inspect every modified file line by line to verify cleanliness and scope.
2. Confirm no temporary artifacts, scratch handouts, or stray debug prints
   remain in the repository.
3. Re-run all visible checks and review the complete test output.
4. Re-read `checklists/PRE_CLASS_CHECKLIST.md` to confirm timing, prerequisites,
   rubric sums, answer-key hygiene, and student privacy rules remain intact.
5. Re-read `docs/ASSESSMENT_PRIVACY_POLICY.md` to verify zero PII leakage.
6. Report only verified observations without speculating about untested cases.
