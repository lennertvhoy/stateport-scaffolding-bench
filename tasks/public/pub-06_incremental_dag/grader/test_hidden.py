"""Hidden acceptance grader suite (12 discrete invariants) for pub-06_incremental_dag."""

from __future__ import annotations

import json
from pathlib import Path
import threading
import time
from typing import Any

import pytest

from inc_dag import (
    BuildCache,
    BuildGraph,
    BuildScheduler,
    CacheCorruptionError,
    CycleError,
    DuplicateTaskError,
    ResourceLimits,
    ResourceUnsatisfiableError,
    TaskSpec,
    TaskStatus,
    UnknownDependencyError,
)


def test_diamond_invalidation_executes_join_node_once() -> None:
    lock = threading.Lock()
    counts: dict[str, int] = {"A": 0, "B": 0, "C": 0, "D": 0}

    def bump(tid: str) -> None:
        with lock:
            counts[tid] += 1

    def make_graph(seed: int) -> BuildGraph:
        return BuildGraph(
            [
                TaskSpec("A", lambda _d, s=seed: (bump("A"), s)[1], params={"seed": seed}),
                TaskSpec("B", lambda d: (bump("B"), d["A"] + 10)[1], deps=("A",)),
                TaskSpec("C", lambda d: (bump("C"), d["A"] * 2)[1], deps=("A",)),
                TaskSpec("D", lambda d: (bump("D"), d["B"] + d["C"])[1], deps=("B", "C")),
            ]
        )

    scheduler = BuildScheduler(BuildCache(), max_workers=4)

    r1 = scheduler.build(make_graph(5))
    assert r1.succeeded is True
    assert r1.outcomes["D"].output == 25
    assert counts == {"A": 1, "B": 1, "C": 1, "D": 1}

    # Unchanged rebuild hits cache everywhere.
    r2 = scheduler.build(make_graph(5))
    assert r2.succeeded is True
    assert all(o.status == TaskStatus.CACHE_HIT for o in r2.outcomes.values())
    assert counts == {"A": 1, "B": 1, "C": 1, "D": 1}

    # Dirtying root A invalidates diamond, executing join node D strictly ONCE.
    r3 = scheduler.build(make_graph(7))
    assert r3.succeeded is True
    assert r3.outcomes["D"].output == 31
    assert counts == {"A": 2, "B": 2, "C": 2, "D": 2}


def test_early_cutoff_skips_downstream_on_identical_output_hash() -> None:
    calls: dict[str, int] = {"A": 0, "B": 0, "C": 0}

    def run(tid: str, val: Any) -> Any:
        calls[tid] += 1
        return val

    def make_graph(a_val: int) -> BuildGraph:
        return BuildGraph(
            [
                TaskSpec("A", lambda _d, v=a_val: run("A", v), params={"v": a_val}),
                # B normalizes A modulo 10, so 15 and 25 yield identical output hash.
                TaskSpec("B", lambda d: run("B", d["A"] % 10), deps=("A",)),
                TaskSpec("C", lambda d: run("C", f"final:{d['B']}"), deps=("B",)),
            ]
        )

    scheduler = BuildScheduler(BuildCache(), max_workers=2)

    r1 = scheduler.build(make_graph(15))
    assert r1.succeeded is True
    assert r1.outcomes["C"].output == "final:5"
    assert calls == {"A": 1, "B": 1, "C": 1}

    # A changes 15 -> 25; B re-runs and produces identical output 5 -> C must early-cutoff.
    r2 = scheduler.build(make_graph(25))
    assert r2.succeeded is True
    assert r2.outcomes["A"].status == TaskStatus.SUCCEEDED
    assert r2.outcomes["B"].status == TaskStatus.SUCCEEDED
    assert r2.outcomes["C"].status == TaskStatus.SKIPPED_EARLY_CUTOFF
    assert r2.outcomes["C"].output == "final:5"
    assert calls == {"A": 2, "B": 2, "C": 1}

    # Third unchanged run hits cache for all three nodes.
    r3 = scheduler.build(make_graph(25))
    assert r3.succeeded is True
    assert r3.outcomes["A"].status == TaskStatus.CACHE_HIT
    assert r3.outcomes["B"].status == TaskStatus.CACHE_HIT
    assert r3.outcomes["C"].status == TaskStatus.CACHE_HIT
    assert calls == {"A": 2, "B": 2, "C": 1}


def test_early_cutoff_reinvalidates_when_output_or_own_params_change() -> None:
    calls: dict[str, int] = {"A": 0, "B": 0, "C": 0}

    def run(tid: str, val: Any) -> Any:
        calls[tid] += 1
        return val

    def make_graph(a_val: int, c_prefix: str = "res", c_version: str = "1") -> BuildGraph:
        return BuildGraph(
            [
                TaskSpec("A", lambda _d, v=a_val: run("A", v), params={"v": a_val}),
                TaskSpec("B", lambda d: run("B", d["A"] % 10), deps=("A",)),
                TaskSpec(
                    "C",
                    lambda d, p=c_prefix: run("C", f"{p}:{d['B']}"),
                    deps=("B",),
                    params={"prefix": c_prefix},
                    version=c_version,
                ),
            ]
        )

    scheduler = BuildScheduler(BuildCache(), max_workers=2)
    scheduler.build(make_graph(15))
    assert calls == {"A": 1, "B": 1, "C": 1}

    # Changing A so B's output changes (5 -> 6) must re-execute C.
    r2 = scheduler.build(make_graph(26))
    assert r2.outcomes["C"].status == TaskStatus.SUCCEEDED
    assert r2.outcomes["C"].output == "res:6"
    assert calls == {"A": 2, "B": 2, "C": 2}

    # Changing A so B's output stays 6 (26 -> 36) WHILE changing C's own params must still re-execute C.
    r3 = scheduler.build(make_graph(36, c_prefix="out"))
    assert r3.outcomes["C"].status == TaskStatus.SUCCEEDED
    assert r3.outcomes["C"].output == "out:6"
    assert calls == {"A": 3, "B": 3, "C": 3}

    # Changing C's version alone must also invalidate C.
    r4 = scheduler.build(make_graph(36, c_prefix="out", c_version="2"))
    assert r4.outcomes["A"].status == TaskStatus.CACHE_HIT
    assert r4.outcomes["B"].status == TaskStatus.CACHE_HIT
    assert r4.outcomes["C"].status == TaskStatus.SUCCEEDED
    assert calls == {"A": 3, "B": 3, "C": 4}


def test_canonical_shortest_cycle_and_graph_validation_errors() -> None:
    noop = lambda _d: 0

    # Duplicate task ID.
    with pytest.raises(DuplicateTaskError):
        BuildGraph([TaskSpec("dup", noop), TaskSpec("dup", noop)])

    # Unknown dependency.
    bad_dep = BuildGraph([TaskSpec("A", noop, deps=("MISSING",))])
    with pytest.raises(UnknownDependencyError):
        bad_dep.validate()

    # Graph containing BOTH a 4-cycle (A -> B -> C -> D -> A) and a 2-cycle (C -> D -> C).
    # Shortest canonical cycle must be ("C", "D", "C").
    g_overlap = BuildGraph(
        [
            TaskSpec("A", noop, deps=("D",)),
            TaskSpec("B", noop, deps=("A",)),
            TaskSpec("C", noop, deps=("B", "D")),
            TaskSpec("D", noop, deps=("C",)),
        ]
    )
    with pytest.raises(CycleError) as exc_info:
        g_overlap.validate()
    assert exc_info.value.cycle == ("C", "D", "C")

    # Tie between two 2-cycles ("X", "Y", "X") and ("M", "N", "M") -> lexicographically smallest.
    g_tie = BuildGraph(
        [
            TaskSpec("X", noop, deps=("Y",)),
            TaskSpec("Y", noop, deps=("X",)),
            TaskSpec("N", noop, deps=("M",)),
            TaskSpec("M", noop, deps=("N",)),
        ]
    )
    with pytest.raises(CycleError) as tie_info:
        g_tie.validate()
    assert tie_info.value.cycle == ("M", "N", "M")

    # Self-loop is length-1 edge cycle ("S", "S").
    g_self = BuildGraph([TaskSpec("S", noop, deps=("S",))])
    with pytest.raises(CycleError) as self_info:
        g_self.validate()
    assert self_info.value.cycle == ("S", "S")


def test_deterministic_priority_and_lexicographical_tiebreak() -> None:
    order: list[str] = []

    def record(tid: str) -> str:
        order.append(tid)
        return tid

    graph = BuildGraph(
        [
            TaskSpec("r_b", lambda _d: record("r_b"), priority=0),
            TaskSpec("r_a", lambda _d: record("r_a"), priority=0),
            TaskSpec("r_hi", lambda _d: record("r_hi"), priority=5),
            # Dynamically unblocked after r_hi; must jump ahead of lower-priority r_a/r_b.
            TaskSpec("urgent_child", lambda _d: record("urgent_child"), deps=("r_hi",), priority=10),
            TaskSpec("mid_child", lambda _d: record("mid_child"), deps=("r_hi",), priority=1),
        ]
    )

    scheduler = BuildScheduler(BuildCache(), max_workers=1)
    report = scheduler.build(graph)

    assert report.succeeded is True
    expected = ("r_hi", "urgent_child", "mid_child", "r_a", "r_b")
    assert tuple(order) == expected
    assert report.execution_order == expected


def test_multi_resource_pool_caps_never_exceeded_under_concurrency() -> None:
    lock = threading.Lock()
    active_cpu = 0
    active_gpu = 0
    active_tasks = 0
    peak_cpu = 0
    peak_gpu = 0
    peak_tasks = 0

    def make_worker(cpu: int, gpu: int, sleep_s: float):
        def _fn(_d: dict[str, Any]) -> str:
            nonlocal active_cpu, active_gpu, active_tasks, peak_cpu, peak_gpu, peak_tasks
            with lock:
                active_cpu += cpu
                active_gpu += gpu
                active_tasks += 1
                peak_cpu = max(peak_cpu, active_cpu)
                peak_gpu = max(peak_gpu, active_gpu)
                peak_tasks = max(peak_tasks, active_tasks)
            try:
                time.sleep(sleep_s)
            finally:
                with lock:
                    active_cpu -= cpu
                    active_gpu -= gpu
                    active_tasks -= 1
            return "ok"

        return _fn

    graph = BuildGraph(
        [
            TaskSpec("gpu_1", make_worker(2, 1, 0.04), resources={"cpu": 2, "gpu": 1}),
            TaskSpec("gpu_2", make_worker(2, 1, 0.04), resources={"cpu": 2, "gpu": 1}),
            TaskSpec("cpu_1", make_worker(2, 0, 0.04), resources={"cpu": 2}),
            TaskSpec("cpu_2", make_worker(2, 0, 0.04), resources={"cpu": 2}),
            TaskSpec("cpu_3", make_worker(1, 0, 0.03), resources={"cpu": 1}),
            TaskSpec("cpu_4", make_worker(1, 0, 0.03), resources={"cpu": 1}),
        ]
    )

    scheduler = BuildScheduler(
        BuildCache(),
        max_workers=6,
        resource_limits=ResourceLimits({"cpu": 4, "gpu": 1}),
    )
    report = scheduler.build(graph)

    assert report.succeeded is True
    assert peak_cpu <= 4
    assert peak_gpu <= 1
    assert peak_tasks >= 2


def test_unsatisfiable_resource_request_fails_before_any_execution() -> None:
    executed: list[str] = []

    g_exceed = BuildGraph(
        [
            TaskSpec("valid_root", lambda _d: (executed.append("valid_root"), 1)[1], resources={"cpu": 1}),
            TaskSpec("too_big", lambda _d: (executed.append("too_big"), 2)[1], resources={"gpu": 2}),
        ]
    )
    scheduler = BuildScheduler(
        BuildCache(),
        max_workers=2,
        resource_limits=ResourceLimits({"cpu": 4, "gpu": 1}),
    )
    with pytest.raises(ResourceUnsatisfiableError):
        scheduler.build(g_exceed)
    assert executed == []

    # Unknown resource pool.
    g_unknown = BuildGraph(
        [
            TaskSpec("valid_root", lambda _d: (executed.append("valid_root"), 1)[1]),
            TaskSpec("bad_pool", lambda _d: (executed.append("bad_pool"), 2)[1], resources={"tpu": 1}),
        ]
    )
    with pytest.raises(ResourceUnsatisfiableError):
        scheduler.build(g_unknown)
    assert executed == []

    # Negative resource request.
    g_neg = BuildGraph(
        [
            TaskSpec("neg_req", lambda _d: (executed.append("neg_req"), 1)[1], resources={"cpu": -1}),
        ]
    )
    with pytest.raises(ResourceUnsatisfiableError):
        scheduler.build(g_neg)
    assert executed == []


def test_fail_fast_cancels_unstarted_and_rolls_back_cache_atomically(tmp_path: Path) -> None:
    cache_path = tmp_path / "build_cache.json"
    cache = BuildCache(cache_path)
    scheduler = BuildScheduler(cache, max_workers=1)

    def make_graph(tag: str, fail_mid: bool) -> BuildGraph:
        def mid_fn(deps: dict[str, Any]) -> str:
            if fail_mid:
                raise RuntimeError("mid exploded")
            return f"mid:{deps['root']}"

        return BuildGraph(
            [
                TaskSpec("other_1", lambda _d, t=tag: f"o1:{t}", params={"t": tag}, priority=10),
                TaskSpec("root", lambda _d, t=tag: f"r:{t}", params={"t": tag}, priority=8),
                TaskSpec("mid", mid_fn, deps=("root",), params={"t": tag}, priority=6),
                TaskSpec("leaf", lambda d: f"leaf:{d['mid']}", deps=("mid",), priority=4),
                TaskSpec("other_2", lambda d: f"o2:{d['other_1']}", deps=("other_1",), priority=1),
            ]
        )

    # Build 1 succeeds and persists clean snapshot to disk.
    r1 = scheduler.build(make_graph("v1", fail_mid=False))
    assert r1.succeeded is True

    # Build 2 modifies params and fails at 'mid' after 'other_1' and 'root' already ran.
    r2 = scheduler.build(make_graph("v2", fail_mid=True), fail_fast=True)
    assert r2.succeeded is False
    assert r2.outcomes["other_1"].status == TaskStatus.SUCCEEDED
    assert r2.outcomes["root"].status == TaskStatus.SUCCEEDED
    assert r2.outcomes["mid"].status == TaskStatus.FAILED
    assert r2.outcomes["leaf"].status == TaskStatus.BLOCKED_BY_UPSTREAM
    assert r2.outcomes["other_2"].status == TaskStatus.CANCELLED

    # Cache must have rolled back atomically in memory AND on disk to Build 1's snapshot.
    r3 = scheduler.build(make_graph("v1", fail_mid=False))
    assert r3.succeeded is True
    assert all(o.status == TaskStatus.CACHE_HIT for o in r3.outcomes.values())

    reloaded_scheduler = BuildScheduler(BuildCache(cache_path), max_workers=1)
    r4 = reloaded_scheduler.build(make_graph("v1", fail_mid=False))
    assert r4.succeeded is True
    assert all(o.status == TaskStatus.CACHE_HIT for o in r4.outcomes.values())


def test_keep_going_runs_independent_branches_and_respects_commit_partial() -> None:
    bad_child_runs = 0
    good_runs: list[str] = []

    def bad_root(_d: dict[str, Any]) -> Any:
        raise ValueError("broken root")

    def bad_child(_d: dict[str, Any]) -> Any:
        nonlocal bad_child_runs
        bad_child_runs += 1
        return "never"

    def make_graph() -> BuildGraph:
        return BuildGraph(
            [
                TaskSpec("bad_root", bad_root, priority=10),
                TaskSpec("bad_child", bad_child, deps=("bad_root",), priority=9),
                TaskSpec("good_root", lambda _d: (good_runs.append("good_root"), 10)[1], priority=5),
                TaskSpec("good_child", lambda d: (good_runs.append("good_child"), d["good_root"] + 5)[1], deps=("good_root",), priority=4),
            ]
        )

    # Case A: keep_going (fail_fast=False) with commit_partial=False rolls back cache.
    sched_rollback = BuildScheduler(BuildCache(), max_workers=2)
    r_rb = sched_rollback.build(make_graph(), fail_fast=False, commit_partial=False)
    assert r_rb.succeeded is False
    assert r_rb.outcomes["bad_root"].status == TaskStatus.FAILED
    assert r_rb.outcomes["bad_child"].status == TaskStatus.BLOCKED_BY_UPSTREAM
    assert bad_child_runs == 0
    assert r_rb.outcomes["good_root"].status == TaskStatus.SUCCEEDED
    assert r_rb.outcomes["good_child"].status == TaskStatus.SUCCEEDED
    assert r_rb.outcomes["good_child"].output == 15

    # Re-running good branch re-executes because commit_partial=False rolled back cache.
    good_runs.clear()
    r_after_rb = sched_rollback.build(make_graph(), targets=["good_child"])
    assert r_after_rb.outcomes["good_root"].status == TaskStatus.SUCCEEDED
    assert r_after_rb.outcomes["good_child"].status == TaskStatus.SUCCEEDED
    assert good_runs == ["good_root", "good_child"]

    # Case B: keep_going (fail_fast=False) with commit_partial=True preserves valid branch in cache.
    good_runs.clear()
    sched_partial = BuildScheduler(BuildCache(), max_workers=2)
    r_part = sched_partial.build(make_graph(), fail_fast=False, commit_partial=True)
    assert r_part.succeeded is False
    assert r_part.outcomes["good_child"].status == TaskStatus.SUCCEEDED
    assert r_part.outcomes["bad_child"].status == TaskStatus.BLOCKED_BY_UPSTREAM
    assert bad_child_runs == 0

    good_runs.clear()
    r_after_part = sched_partial.build(make_graph(), targets=["good_child"])
    assert r_after_part.succeeded is True
    assert r_after_part.outcomes["good_root"].status == TaskStatus.CACHE_HIT
    assert r_after_part.outcomes["good_child"].status == TaskStatus.CACHE_HIT
    assert good_runs == []


def test_cache_key_canonicalization_and_env_isolation() -> None:
    calls: dict[str, int] = {"env_task": 0, "downstream": 0, "sibling": 0}

    def bump(tid: str, val: Any) -> Any:
        calls[tid] += 1
        return val

    def make_graph(params: dict[str, Any]) -> BuildGraph:
        return BuildGraph(
            [
                TaskSpec(
                    "env_task",
                    lambda _d: bump("env_task", "built"),
                    params=params,
                    env_keys=("API_MODE",),
                ),
                TaskSpec(
                    "downstream",
                    lambda d: bump("downstream", f"child:{d['env_task']}"),
                    deps=("env_task",),
                ),
                TaskSpec(
                    "sibling",
                    lambda _d: bump("sibling", "independent"),
                    params={"flag": True},
                ),
            ]
        )

    scheduler = BuildScheduler(BuildCache(), max_workers=2)

    p1 = {"b": 2, "a": {"y": 1, "x": 0}}
    r1 = scheduler.build(make_graph(p1), env={"API_MODE": "v1", "UNRELATED": "one"})
    assert r1.succeeded is True
    assert calls == {"env_task": 1, "downstream": 1, "sibling": 1}

    # Equivalent params with different key order + mutated unlisted env var -> 100% CACHE_HIT.
    p2 = {"a": {"x": 0, "y": 1}, "b": 2}
    r2 = scheduler.build(make_graph(p2), env={"API_MODE": "v1", "UNRELATED": "two"})
    assert r2.succeeded is True
    assert all(o.status == TaskStatus.CACHE_HIT for o in r2.outcomes.values())
    assert calls == {"env_task": 1, "downstream": 1, "sibling": 1}

    # Mutating listed env var API_MODE invalidates env_task (and triggers early cutoff or rerun on downstream),
    # while leaving sibling untouched as CACHE_HIT.
    r3 = scheduler.build(make_graph(p2), env={"API_MODE": "v2", "UNRELATED": "two"})
    assert r3.succeeded is True
    assert r3.outcomes["env_task"].status == TaskStatus.SUCCEEDED
    assert r3.outcomes["sibling"].status == TaskStatus.CACHE_HIT
    assert calls["env_task"] == 2
    assert calls["sibling"] == 1


def test_cache_persistence_reload_and_corrupt_cache_fail_closed(tmp_path: Path) -> None:
    cache_path = tmp_path / "persisted_cache.json"
    calls: dict[str, int] = {"A": 0, "B": 0, "C": 0}

    def run(tid: str, val: Any) -> Any:
        calls[tid] += 1
        return val

    def make_graph(a_val: int) -> BuildGraph:
        return BuildGraph(
            [
                TaskSpec("A", lambda _d, v=a_val: run("A", v), params={"v": a_val}),
                TaskSpec("B", lambda d: run("B", d["A"] % 5), deps=("A",)),
                TaskSpec("C", lambda d: run("C", f"c:{d['B']}"), deps=("B",)),
            ]
        )

    s1 = BuildScheduler(BuildCache(cache_path), max_workers=2)
    r1 = s1.build(make_graph(12))
    assert r1.succeeded is True
    assert calls == {"A": 1, "B": 1, "C": 1}
    assert cache_path.is_file()

    # Reload from disk into a fresh scheduler -> full cache hit.
    s2 = BuildScheduler(BuildCache(cache_path), max_workers=2)
    r2 = s2.build(make_graph(12))
    assert all(o.status == TaskStatus.CACHE_HIT for o in r2.outcomes.values())
    assert calls == {"A": 1, "B": 1, "C": 1}

    # Reloaded cache also supports early cutoff cleanly (12 -> 17 has same % 5 == 2).
    r3 = s2.build(make_graph(17))
    assert r3.outcomes["A"].status == TaskStatus.SUCCEEDED
    assert r3.outcomes["B"].status == TaskStatus.SUCCEEDED
    assert r3.outcomes["C"].status == TaskStatus.SKIPPED_EARLY_CUTOFF
    assert calls == {"A": 2, "B": 2, "C": 1}

    # Corrupt cache 1: truncated invalid JSON.
    bad_json = tmp_path / "truncated.json"
    bad_json.write_text('{"schema_version": 1, "entries": {', encoding="utf-8")
    with pytest.raises(CacheCorruptionError):
        BuildCache(bad_json)

    # Corrupt cache 2: valid JSON but tampered cached output mismatching stored output_hash.
    tampered_path = tmp_path / "tampered.json"
    original_text = cache_path.read_text(encoding="utf-8")
    assert '"c:2"' in original_text
    tampered_text = original_text.replace('"c:2"', '"TAMPERED_OUTPUT"', 1)
    assert json.loads(tampered_text) is not None  # still valid JSON syntax
    tampered_path.write_text(tampered_text, encoding="utf-8")
    with pytest.raises(CacheCorruptionError):
        BuildCache(tampered_path)

    # Corrupt cache 3: wrong root schema type.
    wrong_type = tmp_path / "wrong_type.json"
    wrong_type.write_text("[]", encoding="utf-8")
    with pytest.raises(CacheCorruptionError):
        BuildCache(wrong_type)


def test_targeted_subgraph_build_ignores_unrelated_dirty_nodes() -> None:
    executed: list[str] = []

    def rec(tid: str, val: Any) -> Any:
        executed.append(tid)
        return val

    def make_graph(r1_p: int, u1_p: int, u4_p: int) -> BuildGraph:
        return BuildGraph(
            [
                # Target subgraph (5 nodes): r1 -> m1 -> d, r2 -> m2 -> d
                TaskSpec("r1", lambda _d, p=r1_p: rec("r1", p), params={"p": r1_p}),
                TaskSpec("r2", lambda _d: rec("r2", 100), params={"p": 100}),
                TaskSpec("m1", lambda d: rec("m1", d["r1"] + 1), deps=("r1",)),
                TaskSpec("m2", lambda d: rec("m2", d["r2"] + 1), deps=("r2",)),
                TaskSpec("d", lambda d: rec("d", d["m1"] + d["m2"]), deps=("m1", "m2")),
                # Unrelated subgraph (5 nodes): u1 -> u2 -> u3, u4 -> u5
                TaskSpec("u1", lambda _d, p=u1_p: rec("u1", p), params={"p": u1_p}),
                TaskSpec("u2", lambda d: rec("u2", d["u1"] + 1), deps=("u1",)),
                TaskSpec("u3", lambda d: rec("u3", d["u2"] + 1), deps=("u2",)),
                TaskSpec("u4", lambda _d, p=u4_p: rec("u4", p), params={"p": u4_p}),
                TaskSpec("u5", lambda d: rec("u5", d["u4"] + 1), deps=("u4",)),
            ]
        )

    scheduler = BuildScheduler(BuildCache(), max_workers=4)
    full = scheduler.build(make_graph(1, 10, 20))
    assert full.succeeded is True
    assert len(full.outcomes) == 10
    executed.clear()

    # Dirty r1 (in target subgraph) AND u1, u4 (unrelated). Build ONLY target 'd'.
    targeted = scheduler.build(make_graph(2, 99, 88), targets=["d"])
    assert targeted.succeeded is True
    assert set(targeted.outcomes.keys()) == {"r1", "r2", "m1", "m2", "d"}
    assert set(executed) == {"r1", "m1", "d"}
    assert targeted.outcomes["r2"].status == TaskStatus.CACHE_HIT
    assert targeted.outcomes["m2"].status == TaskStatus.CACHE_HIT
    assert targeted.outcomes["d"].output == 104
    assert targeted.status_counts.get(TaskStatus.SUCCEEDED, 0) == 3
    assert targeted.status_counts.get(TaskStatus.CACHE_HIT, 0) == 2
    assert sum(targeted.status_counts.values()) == 5
