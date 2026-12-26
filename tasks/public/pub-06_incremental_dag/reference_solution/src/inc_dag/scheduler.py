"""Concurrent BuildScheduler with priority tie-breaking, resource pools, early cutoff, and rollback."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
import concurrent.futures
import copy
import heapq
import os
from typing import Any

from inc_dag.cache import BuildCache, CacheEntry, compute_input_hash, content_hash
from inc_dag.graph import BuildGraph
from inc_dag.models import (
    BuildReport,
    ResourceLimits,
    ResourceUnsatisfiableError,
    TaskOutcome,
    TaskSpec,
    TaskStatus,
)


class BuildScheduler:
    """Thread-safe incremental build-graph scheduler."""

    def __init__(
        self,
        cache: BuildCache | None = None,
        *,
        max_workers: int = 4,
        resource_limits: ResourceLimits | dict[str, int] | None = None,
    ) -> None:
        if isinstance(max_workers, bool) or not isinstance(max_workers, int) or max_workers < 1:
            raise ValueError("max_workers must be a positive integer")
        self._cache = cache if cache is not None else BuildCache()
        self._max_workers = max_workers
        if isinstance(resource_limits, dict):
            self._resource_limits = ResourceLimits(resource_limits)
        elif resource_limits is None:
            self._resource_limits = ResourceLimits({})
        else:
            self._resource_limits = resource_limits

    def _validate_resources(self, graph: BuildGraph, active_ids: set[str]) -> None:
        limits = self._resource_limits.limits
        for tid in sorted(active_ids):
            spec = graph.get_task(tid)
            for res_name, amount in spec.resources.items():
                if not isinstance(res_name, str) or not res_name:
                    raise ResourceUnsatisfiableError(
                        f"task {tid!r} has invalid resource key {res_name!r}"
                    )
                if isinstance(amount, bool) or not isinstance(amount, int) or amount < 0:
                    raise ResourceUnsatisfiableError(
                        f"task {tid!r} requests invalid amount {amount!r} of {res_name!r}"
                    )
                if amount > 0:
                    if res_name not in limits:
                        raise ResourceUnsatisfiableError(
                            f"task {tid!r} requests unknown resource pool {res_name!r}"
                        )
                    if amount > limits[res_name]:
                        raise ResourceUnsatisfiableError(
                            f"task {tid!r} requests {amount} of {res_name!r}, exceeding limit {limits[res_name]}"
                        )

    def _can_allocate(self, spec: TaskSpec, available: dict[str, int]) -> bool:
        for res_name, amount in spec.resources.items():
            if amount > 0 and available.get(res_name, 0) < amount:
                return False
        return True

    def _allocate(self, spec: TaskSpec, available: dict[str, int]) -> None:
        for res_name, amount in spec.resources.items():
            if amount > 0:
                available[res_name] -= amount

    def _release(self, spec: TaskSpec, available: dict[str, int]) -> None:
        for res_name, amount in spec.resources.items():
            if amount > 0:
                available[res_name] += amount

    def build(
        self,
        graph: BuildGraph,
        *,
        targets: Iterable[str] | None = None,
        env: Mapping[str, str] | None = None,
        fail_fast: bool = True,
        commit_partial: bool = False,
    ) -> BuildReport:
        active_ids = graph.subgraph_for_targets(targets)
        self._validate_resources(graph, active_ids)

        env_map = dict(os.environ) if env is None else dict(env)
        pre_snapshot = self._cache.snapshot()
        staged_cache: dict[str, CacheEntry] = copy.deepcopy(pre_snapshot)

        specs = {tid: graph.get_task(tid) for tid in active_ids}
        remaining_deps: dict[str, set[str]] = {
            tid: set(specs[tid].deps) & active_ids for tid in active_ids
        }
        dependents: dict[str, list[str]] = {tid: [] for tid in active_ids}
        for tid, dep_set in remaining_deps.items():
            for dep in dep_set:
                dependents[dep].append(tid)

        ready_heap: list[tuple[int, str]] = []
        for tid, dep_set in remaining_deps.items():
            if not dep_set:
                heapq.heappush(ready_heap, (-specs[tid].priority, tid))

        available_resources = dict(self._resource_limits.limits)
        outcomes: dict[str, TaskOutcome] = {}
        execution_order: list[str] = []
        succeeded_new_entries: dict[str, CacheEntry] = {}
        in_flight: dict[concurrent.futures.Future[Any], tuple[str, str]] = {}
        failed_seen = False

        def unlock_dependents(completed_tid: str) -> None:
            for dep_tid in dependents[completed_tid]:
                remaining_deps[dep_tid].discard(completed_tid)
                if not remaining_deps[dep_tid]:
                    heapq.heappush(ready_heap, (-specs[dep_tid].priority, dep_tid))

        with concurrent.futures.ThreadPoolExecutor(max_workers=self._max_workers) as executor:
            while ready_heap or in_flight:
                if not (fail_fast and failed_seen):
                    deferred: list[tuple[int, str]] = []
                    while ready_heap:
                        prio_key, tid = heapq.heappop(ready_heap)
                        spec = specs[tid]

                        # If any direct dependency failed/blocked/cancelled, block immediately.
                        if any(
                            outcomes[d].status
                            in (
                                TaskStatus.FAILED,
                                TaskStatus.BLOCKED_BY_UPSTREAM,
                                TaskStatus.CANCELLED,
                            )
                            for d in spec.deps
                        ):
                            outcomes[tid] = TaskOutcome(
                                task_id=tid,
                                status=TaskStatus.BLOCKED_BY_UPSTREAM,
                            )
                            unlock_dependents(tid)
                            continue

                        dep_hashes = {
                            d: outcomes[d].output_hash or "" for d in spec.deps
                        }
                        input_hash = compute_input_hash(spec, dep_hashes, env_map)
                        cached = staged_cache.get(tid)

                        if cached is not None and cached.input_hash == input_hash:
                            upstream_recomputed = any(
                                outcomes[d].status
                                in (TaskStatus.SUCCEEDED, TaskStatus.SKIPPED_EARLY_CUTOFF)
                                for d in spec.deps
                            )
                            status = (
                                TaskStatus.SKIPPED_EARLY_CUTOFF
                                if upstream_recomputed
                                else TaskStatus.CACHE_HIT
                            )
                            outcomes[tid] = TaskOutcome(
                                task_id=tid,
                                status=status,
                                output=copy.deepcopy(cached.output),
                                output_hash=cached.output_hash,
                            )
                            unlock_dependents(tid)
                            continue

                        if len(in_flight) < self._max_workers and self._can_allocate(
                            spec, available_resources
                        ):
                            self._allocate(spec, available_resources)
                            execution_order.append(tid)
                            dep_outputs = {
                                d: copy.deepcopy(outcomes[d].output) for d in spec.deps
                            }
                            fut = executor.submit(spec.fn, dep_outputs)
                            in_flight[fut] = (tid, input_hash)
                        else:
                            deferred.append((prio_key, tid))

                    for item in deferred:
                        heapq.heappush(ready_heap, item)

                if in_flight:
                    done, _ = concurrent.futures.wait(
                        in_flight.keys(),
                        return_when=concurrent.futures.FIRST_COMPLETED,
                    )
                    for fut in done:
                        tid, input_hash = in_flight.pop(fut)
                        spec = specs[tid]
                        self._release(spec, available_resources)
                        try:
                            raw_output = fut.result()
                            out_copy = copy.deepcopy(raw_output)
                            out_hash = content_hash(out_copy)
                        except Exception as exc:
                            failed_seen = True
                            outcomes[tid] = TaskOutcome(
                                task_id=tid,
                                status=TaskStatus.FAILED,
                                error=f"{type(exc).__name__}: {exc}",
                            )
                        else:
                            entry = CacheEntry(
                                input_hash=input_hash,
                                output=out_copy,
                                output_hash=out_hash,
                            )
                            staged_cache[tid] = entry
                            succeeded_new_entries[tid] = entry
                            outcomes[tid] = TaskOutcome(
                                task_id=tid,
                                status=TaskStatus.SUCCEEDED,
                                output=copy.deepcopy(out_copy),
                                output_hash=out_hash,
                            )
                        unlock_dependents(tid)
                elif fail_fast and failed_seen:
                    break

        # Classify any unstarted tasks remaining after fail_fast cancellation.
        if len(outcomes) < len(active_ids):
            unresolved = set(active_ids) - set(outcomes.keys())

            def has_failed_ancestor(tid: str, memo: dict[str, bool]) -> bool:
                if tid in memo:
                    return memo[tid]
                for dep in specs[tid].deps:
                    if dep not in active_ids:
                        continue
                    out = outcomes.get(dep)
                    if out is not None and out.status in (
                        TaskStatus.FAILED,
                        TaskStatus.BLOCKED_BY_UPSTREAM,
                    ):
                        memo[tid] = True
                        return True
                    if has_failed_ancestor(dep, memo):
                        memo[tid] = True
                        return True
                memo[tid] = False
                return False

            memo: dict[str, bool] = {}
            for tid in sorted(unresolved):
                status = (
                    TaskStatus.BLOCKED_BY_UPSTREAM
                    if has_failed_ancestor(tid, memo)
                    else TaskStatus.CANCELLED
                )
                outcomes[tid] = TaskOutcome(task_id=tid, status=status)

        build_succeeded = all(
            o.status
            in (
                TaskStatus.SUCCEEDED,
                TaskStatus.CACHE_HIT,
                TaskStatus.SKIPPED_EARLY_CUTOFF,
            )
            for o in outcomes.values()
        )

        # Transactional cache commit vs atomic rollback.
        if build_succeeded:
            self._cache.commit_entries(staged_cache)
        elif not fail_fast and commit_partial:
            merged = copy.deepcopy(pre_snapshot)
            merged.update(succeeded_new_entries)
            self._cache.commit_entries(merged)
        # Otherwise: rollback atomically (self._cache stays at pre_snapshot).

        counts: dict[TaskStatus, int] = {s: 0 for s in TaskStatus}
        for outcome in outcomes.values():
            counts[outcome.status] += 1

        return BuildReport(
            outcomes=outcomes,
            execution_order=tuple(execution_order),
            succeeded=build_succeeded,
            status_counts=counts,
        )
