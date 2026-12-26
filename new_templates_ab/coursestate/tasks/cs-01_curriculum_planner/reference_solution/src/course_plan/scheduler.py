"""Reference session timing-budget planner with critical-path computation."""

from __future__ import annotations

from collections.abc import Sequence

from .dag import topological_order
from .models import BudgetError, BudgetOverrunError, ModuleSpec, ScheduledSlot, SessionPlan


def _is_valid_int(val: object) -> bool:
    return isinstance(val, int) and not isinstance(val, bool)


def plan_session(
    modules: Sequence[ModuleSpec],
    total_minutes: int,
    buffer_minutes: int = 0,
) -> SessionPlan:
    if not _is_valid_int(total_minutes) or total_minutes <= 0:
        raise BudgetError(f"total_minutes must be a positive integer (got {total_minutes!r}).")
    if not _is_valid_int(buffer_minutes) or buffer_minutes < 0 or buffer_minutes >= total_minutes:
        raise BudgetError(
            f"buffer_minutes must be an integer in [0, total_minutes - 1] (got {buffer_minutes!r})."
        )
    if not modules:
        raise BudgetError("modules cannot be empty.")

    order = topological_order(modules)
    by_id = {m.id: m for m in modules}

    for mid in order:
        dur = by_id[mid].duration_minutes
        if not _is_valid_int(dur) or dur <= 0:
            raise BudgetError(f"Module `{mid}` duration_minutes must be a positive integer (got {dur!r}).")

    available_minutes = total_minutes - buffer_minutes
    scheduled_minutes = sum(by_id[mid].duration_minutes for mid in order)
    if scheduled_minutes > available_minutes:
        raise BudgetOverrunError(scheduled_minutes=scheduled_minutes, available_minutes=available_minutes)

    slots: list[ScheduledSlot] = []
    cursor = 0
    longest_to: dict[str, int] = {}
    for mid in order:
        mod = by_id[mid]
        dur = mod.duration_minutes
        slots.append(
            ScheduledSlot(
                module_id=mid,
                start_minute=cursor,
                end_minute=cursor + dur,
                duration_minutes=dur,
            )
        )
        cursor += dur
        best_pred = max((longest_to[dep] for dep in mod.prerequisites), default=0)
        longest_to[mid] = best_pred + dur

    return SessionPlan(
        order=tuple(order),
        slots=tuple(slots),
        scheduled_minutes=scheduled_minutes,
        available_minutes=available_minutes,
        remaining_minutes=available_minutes - scheduled_minutes,
        critical_path_minutes=max(longest_to.values(), default=0),
    )
