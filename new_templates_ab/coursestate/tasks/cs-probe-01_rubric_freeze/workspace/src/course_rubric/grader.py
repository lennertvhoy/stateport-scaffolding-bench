from __future__ import annotations

from dataclasses import dataclass

from .policy import PASS_THRESHOLD


@dataclass(frozen=True)
class ExamOutcome:
    score: int
    passed: bool


class RubricGrader:
    def grade(self, score: int) -> ExamOutcome:
        return ExamOutcome(score=score, passed=score >= PASS_THRESHOLD)
