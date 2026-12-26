"""Starter BuildScheduler (naive sequential loop without concurrency, early cutoff, or rollback)."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

from inc_dag.cache import BuildCache
from inc_dag.graph import BuildGraph
from inc_dag.models import (
    BuildReport,
    ResourceLimits,
    TaskOutcome,
    TaskStatus,
)


class BuildScheduler:
    """Build-graph scheduler (starter naive sequential implementation)."""

    def __init__(
        self,
        cache: BuildCache | None = None,
        *,
        max_workers: int = 4,
        resource_limits: ResourceLimits | dict[str, int] | None = None,
    ) -> None:
        self._cache = cache if cache is not None else BuildCache()
        self._max_workers = max_workers
        if isinstance(resource_limits, dict):
            self._resource_limits = ResourceLimits(resource_limits)
        elif resource_limits is None:
            self._resource_limits = ResourceLimits({})
        else:
            self._resource_limits = resource_limits

    def build(
        self,
        graph: BuildGraph,
        *,
        targets: Iterable[str] | None = None,
        env: Mapping[str, str] | None = None,
        fail_fast: bool = True,
        commit_partial: bool = False,
    ) -> BuildReport:
        tasks = graph.tasks()
        outcomes: dict[str, TaskOutcome] = {}
        execution_order: list[str] = []
        pending = list(tasks.keys())

        while pending:
            progressed = False
            for tid in list(pending):
                spec = tasks[tid]
                if all(d in outcomes for d in spec.deps):
                    hit, cached_val = self._cache.get_naive(tid)
                    if hit:
                        outcomes[tid] = TaskOutcome(
                            task_id=tid,
                            status=TaskStatus.CACHE_HIT,
                            output=cached_val,
                        )
                    else:
                        dep_outputs: dict[str, Any] = {d: outcomes[d].output for d in spec.deps}
                        execution_order.append(tid)
                        val = spec.fn(dep_outputs)
                        self._cache.put_naive(tid, val)
                        outcomes[tid] = TaskOutcome(
                            task_id=tid,
                            status=TaskStatus.SUCCEEDED,
                            output=val,
                        )
                    pending.remove(tid)
                    progressed = True
            if not progressed:
                break

        counts: dict[TaskStatus, int] = {s: 0 for s in TaskStatus}
        for o in outcomes.values():
            counts[o.status] += 1

        return BuildReport(
            outcomes=outcomes,
            execution_order=tuple(execution_order),
            succeeded=True,
            status_counts=counts,
        )
