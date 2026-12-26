"""Starter session scheduler (incomplete — passes smoke tests only)."""

from __future__ import annotations

from collections.abc import Sequence

from .dag import topological_order
from .models import ModuleSpec, ScheduledSlot, SessionPlan


def plan_session(
    modules: Sequence[ModuleSpec],
    total_minutes: int,
    buffer_minutes: int = 0,
) -> SessionPlan:
    order = topological_order(modules)
    by_id = {m.id: m for m in modules}
    slots: list[ScheduledSlot] = []
    cursor = 0
    for mid in order:
        dur = by_id[mid].duration_minutes
        slots.append(ScheduledSlot(mid, cursor, cursor + dur, dur))
        cursor += dur
    avail = total_minutes - buffer_minutes
    return SessionPlan(
        order=tuple(order),
        slots=tuple(slots),
        scheduled_minutes=cursor,
        available_minutes=avail,
        remaining_minutes=avail - cursor,
        critical_path_minutes=cursor,
    )
