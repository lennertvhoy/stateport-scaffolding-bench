"""Data models and exceptions for course curriculum scheduling."""

from __future__ import annotations

from dataclasses import dataclass, field


class DuplicateModuleError(ValueError):
    """Raised when two modules share the same module ID."""


class MissingPrerequisiteError(ValueError):
    """Raised when a module references an unknown prerequisite ID."""


class CyclicPrerequisiteError(ValueError):
    """Raised when module prerequisites form a cycle."""

    def __init__(self, cycle_nodes: list[str] | tuple[str, ...]):
        self.cycle_nodes: tuple[str, ...] = tuple(sorted(set(cycle_nodes)))
        super().__init__(f"Circular prerequisites among modules: {', '.join(self.cycle_nodes)}")


class BudgetError(ValueError):
    """Raised on invalid total, buffer, or module duration values."""


class BudgetOverrunError(BudgetError):
    """Raised when scheduled modules exceed available session time."""

    def __init__(self, scheduled_minutes: int, available_minutes: int):
        self.scheduled_minutes = scheduled_minutes
        self.available_minutes = available_minutes
        self.overrun_minutes = scheduled_minutes - available_minutes
        super().__init__(
            f"Scheduled {scheduled_minutes} min exceeds available {available_minutes} min "
            f"(overrun={self.overrun_minutes} min)."
        )


@dataclass(frozen=True)
class ModuleSpec:
    id: str
    title: str
    duration_minutes: int
    prerequisites: tuple[str, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class ScheduledSlot:
    module_id: str
    start_minute: int
    end_minute: int
    duration_minutes: int


@dataclass(frozen=True)
class SessionPlan:
    order: tuple[str, ...]
    slots: tuple[ScheduledSlot, ...]
    scheduled_minutes: int
    available_minutes: int
    remaining_minutes: int
    critical_path_minutes: int
