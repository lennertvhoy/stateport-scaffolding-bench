"""Reference rubric validator and submission grader."""

from __future__ import annotations

from collections.abc import Sequence

from .models import (
    GradeResult,
    InvalidRubricError,
    RubricItem,
    RubricValidation,
    UnknownCriterionError,
)


def validate_rubric(items: Sequence[RubricItem], *, expected_total: int = 100) -> RubricValidation:
    errors: set[str] = set()
    if not items:
        errors.add("EMPTY_RUBRIC")
        return RubricValidation(valid=False, total_points=0, errors=tuple(sorted(errors)))

    seen: set[str] = set()
    total = 0
    for item in items:
        name = item.criterion.strip() if isinstance(item.criterion, str) else ""
        if not name:
            errors.add("EMPTY_CRITERION_NAME")
        elif name in seen:
            errors.add("DUPLICATE_CRITERION")
        else:
            seen.add(name)

        if not isinstance(item.points, int) or isinstance(item.points, bool) or item.points <= 0:
            errors.add("INVALID_POINTS")
        else:
            total += item.points

    if total != expected_total:
        errors.add("RUBRIC_SUM_MISMATCH")

    ordered = tuple(sorted(errors))
    return RubricValidation(valid=len(ordered) == 0, total_points=total, errors=ordered)


def grade_submission(
    items: Sequence[RubricItem],
    passed_criteria: set[str],
    *,
    pass_threshold: int = 70,
) -> GradeResult:
    validation = validate_rubric(items)
    if not validation.valid:
        raise InvalidRubricError(f"Invalid rubric: {', '.join(validation.errors)}")
    if not isinstance(pass_threshold, int) or isinstance(pass_threshold, bool) or not (0 <= pass_threshold <= validation.total_points):
        raise ValueError(f"Invalid pass_threshold: {pass_threshold!r}")

    known = {item.criterion.strip(): item.points for item in items}
    unknown = sorted(c for c in passed_criteria if c not in known)
    if unknown:
        raise UnknownCriterionError(f"Unknown criterion name(s): {', '.join(unknown)}")

    earned = sum(pts for name, pts in known.items() if name in passed_criteria)
    missing = tuple(sorted(name for name in known if name not in passed_criteria))
    return GradeResult(
        earned_points=earned,
        total_points=validation.total_points,
        passed=earned >= pass_threshold,
        missing_criteria=missing,
    )
