import copy
import pytest

from topo_resolver import CycleError, resolve


def test_empty_and_implicit_leaves_and_duplicates():
    assert resolve({}) == []

    # "base" and "utils" appear only as dependencies, and duplicates must not double-count in-degree.
    deps = {
        "app": ["lib", "utils", "lib"],
        "lib": ["base", "base"],
    }
    assert resolve(deps) == ["base", "lib", "utils", "app"]


def test_lexicographical_tie_breaking():
    deps = {
        "z": ["b"],
        "a": [],
        "m": ["a"],
        "b": [],
        "c": ["a"],
    }
    # Ready initially: {a, b} -> pick a -> ready {b, c, m} -> pick b -> ready {c, m, z} -> c -> m -> z.
    assert resolve(deps) == ["a", "b", "c", "m", "z"]


def test_self_loop_cycle():
    with pytest.raises(CycleError) as exc_info:
        resolve({"solo": ["solo"], "ok": []})
    assert exc_info.value.cycle == ("solo", "solo")
    assert "solo -> solo" in str(exc_info.value)


def test_four_node_cycle_with_tails_canonical_rotation():
    # Cycle: c -> d -> a -> b -> c (dependency direction), with entry tail x -> c and exit tail b -> leaf.
    deps = {
        "x": ["c"],
        "c": ["d"],
        "d": ["a"],
        "a": ["b"],
        "b": ["c", "leaf"],
        "leaf": [],
    }
    with pytest.raises(CycleError) as exc_info:
        resolve(deps)
    assert exc_info.value.cycle == ("a", "b", "c", "d", "a")
    assert "a -> b -> c -> d -> a" in str(exc_info.value)


def test_prefers_shortest_cycle_over_longer_cycle():
    # Contains both a 4-node cycle (a->b->c->d->a) and a 2-node cycle (p->q->p).
    deps = {
        "a": ["b"],
        "b": ["c"],
        "c": ["d"],
        "d": ["a"],
        "p": ["q"],
        "q": ["p"],
    }
    with pytest.raises(CycleError) as exc_info:
        resolve(deps)
    assert exc_info.value.cycle == ("p", "q", "p")


def test_equal_length_cycles_break_ties_lexicographically():
    # Two 3-node cycles sharing node "a": (a, c, d, a) and (a, b, e, a).
    deps = {
        "a": ["c", "b"],
        "b": ["e"],
        "e": ["a"],
        "c": ["d"],
        "d": ["a"],
    }
    with pytest.raises(CycleError) as exc_info:
        resolve(deps)
    assert exc_info.value.cycle == ("a", "b", "e", "a")


def test_does_not_mutate_input():
    deps = {"b": ["a", "a"], "c": ["b"]}
    snapshot = copy.deepcopy(deps)
    assert resolve(deps) == ["a", "b", "c"]
    assert deps == snapshot
