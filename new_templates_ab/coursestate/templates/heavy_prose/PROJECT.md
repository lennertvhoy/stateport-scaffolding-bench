# CourseState

## User

IT instructors, workshop leads, and technical trainers who build hands-on lessons and coding labs alongside coding agents.

## Goal

Keep module schedules, prerequisite graphs, lab starter/solution pairs, and grading rubrics verified by deterministic Python checks before class starts.

## Scope

- Session timing budget and module prerequisite graph (`state/curriculum.yaml`).
- Lab registry linking starter directories, reference solutions, hidden graders, and 100-point rubrics (`state/labs.yaml`).
- Self-contained sample lab (`labs/lab01_subnet_check/`) demonstrating student starter, reference solution, and hidden grader parity.
- Executable verification scripts (`scripts/verify_course.py` and `scripts/verify_lab_parity.py`).

## Non-goals

- Hosting a learning management system (LMS) or storing personal student records and grades.
- Replacing slide authoring or video recording tools.

## Durable constraints

- All verification runs locally with Python 3.11+, PyYAML, and pytest only.
- Student personally identifiable information (PII) never enters course repositories.
- Instructors own frozen grading rubrics, pass thresholds, and session duration limits.
