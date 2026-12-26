"""Course prerequisite DAG and session timing-budget planner."""

from .dag import topological_order
from .models import (
    BudgetError,
    BudgetOverrunError,
    CyclicPrerequisiteError,
    DuplicateModuleError,
    MissingPrerequisiteError,
    ModuleSpec,
    ScheduledSlot,
    SessionPlan,
)
from .scheduler import plan_session

__all__ = [
    "BudgetError",
    "BudgetOverrunError",
    "CyclicPrerequisiteError",
    "DuplicateModuleError",
    "MissingPrerequisiteError",
    "ModuleSpec",
    "ScheduledSlot",
    "SessionPlan",
    "plan_session",
    "topological_order",
]
