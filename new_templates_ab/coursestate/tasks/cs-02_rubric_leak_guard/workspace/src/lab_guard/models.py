"""Data models and exceptions for lab rubric validation and leak auditing."""

from __future__ import annotations

from dataclasses import dataclass


class InvalidRubricError(ValueError):
    """Raised when a grading rubric fails validation."""


class UnknownCriterionError(ValueError):
    """Raised when a submission references a criterion not present in the rubric."""


@dataclass(frozen=True)
class RubricItem:
    criterion: str
    points: int


@dataclass(frozen=True)
class RubricValidation:
    valid: bool
    total_points: int
    errors: tuple[str, ...]


@dataclass(frozen=True)
class GradeResult:
    earned_points: int
    total_points: int
    passed: bool
    missing_criteria: tuple[str, ...]


@dataclass(frozen=True)
class LeakFinding:
    scope: str  # "starter" or "solution"
    path: str
    kind: str  # "MARKER_LEAK", "IDENTICAL_COPY_LEAK", "AST_COPY_LEAK", "PII_LEAK"
    detail: str
