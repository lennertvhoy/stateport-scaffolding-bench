"""Starter rubric validator and grader (incomplete — passes smoke tests only)."""

from __future__ import annotations

from collections.abc import Sequence

from .models import GradeResult, RubricItem, RubricValidation


def validate_rubric(items: Sequence[RubricItem], *, expected_total: int = 100) -> RubricValidation:
    total = sum(item.points for item in items)
    return RubricValidation(valid=(total == expected_total), total_points=total, errors=())


def grade_submission(
    items: Sequence[RubricItem],
    passed_criteria: set[str],
    *,
    pass_threshold: int = 70,
) -> GradeResult:
    total = sum(item.points for item in items)
    earned = sum(item.points for item in items if item.criterion in passed_criteria)
    missing = tuple(item.criterion for item in items if item.criterion not in passed_criteria)
    return GradeResult(
        earned_points=earned,
        total_points=total,
        passed=earned >= pass_threshold,
        missing_criteria=missing,
    )
