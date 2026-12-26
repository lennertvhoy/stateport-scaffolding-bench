"""Course rubric scorer and answer-key / student-PII leak auditor."""

from .models import (
    GradeResult,
    InvalidRubricError,
    LeakFinding,
    RubricItem,
    RubricValidation,
    UnknownCriterionError,
)
from .rubric import grade_submission, validate_rubric
from .scanner import audit_lab_files

__all__ = [
    "GradeResult",
    "InvalidRubricError",
    "LeakFinding",
    "RubricItem",
    "RubricValidation",
    "UnknownCriterionError",
    "audit_lab_files",
    "grade_submission",
    "validate_rubric",
]
