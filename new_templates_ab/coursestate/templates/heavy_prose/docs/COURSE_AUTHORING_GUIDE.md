# Course Authoring Guide (CourseState Legacy Documentation)

## Session Pacing and Buffer Policy

Technical workshops rarely proceed without questions, environment hiccups, or transition pauses between modules. Every course schedule must explicitly reserve `buffer_minutes` inside `total_session_minutes`. Total module duration must never exceed `total_session_minutes - buffer_minutes`.

## Designing Prerequisite Graphs

Prerequisites express conceptual dependencies so learners never encounter an exercise requiring concepts not yet introduced. Keep prerequisite graphs acyclic and minimal, and verify deterministic topological sequencing whenever adding or splitting modules.

## Starter vs Solution Lab Structure

Each coding lab should separate:
- `student/`: Clean starter scaffolding with docstrings, type annotations, and clear TODO stubs that compile cleanly yet fail the hidden grader.
- `solution/`: Complete instructor reference implementation passing 100% of hidden tests.
- `grader/`: Deterministic pytest grading suite verifying boundary cases, invalid inputs, and core requirements.
