from inc_dag import BuildCache, BuildGraph, BuildScheduler, TaskSpec, TaskStatus


def test_linear_chain_runs_in_order() -> None:
    calls: list[str] = []
    graph = BuildGraph(
        [
            TaskSpec("A", lambda _deps: (calls.append("A"), 2)[1]),
            TaskSpec("B", lambda deps: (calls.append("B"), deps["A"] + 3)[1], deps=("A",)),
            TaskSpec("C", lambda deps: (calls.append("C"), deps["B"] * 4)[1], deps=("B",)),
        ]
    )

    scheduler = BuildScheduler(BuildCache())
    report = scheduler.build(graph)

    assert report.succeeded is True
    assert calls == ["A", "B", "C"]
    assert report.outcomes["C"].status == TaskStatus.SUCCEEDED
    assert report.outcomes["C"].output == 20


def test_second_build_hits_cache() -> None:
    calls: list[str] = []
    graph = BuildGraph(
        [
            TaskSpec("A", lambda _deps: (calls.append("A"), "hello")[1]),
            TaskSpec("B", lambda deps: (calls.append("B"), f"{deps['A']} world")[1], deps=("A",)),
        ]
    )

    scheduler = BuildScheduler(BuildCache())
    first = scheduler.build(graph)
    assert first.succeeded is True
    assert calls == ["A", "B"]

    calls.clear()
    second = scheduler.build(graph)
    assert second.succeeded is True
    assert calls == []
    assert second.outcomes["A"].status == TaskStatus.CACHE_HIT
    assert second.outcomes["B"].status == TaskStatus.CACHE_HIT
    assert second.outcomes["B"].output == "hello world"
