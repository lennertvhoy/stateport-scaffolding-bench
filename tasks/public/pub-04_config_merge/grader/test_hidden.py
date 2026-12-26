import pytest

from config_merge import Replace, UNSET, merge_configs, merge_with_provenance


def test_deep_merge_and_list_override_and_empty():
    assert merge_configs() == {}

    base = {
        "db": {"host": "localhost", "port": 5432, "pool": {"min": 1, "max": 5}},
        "tags": ["a", "b"],
    }
    env = {
        "db": {"host": "db.internal", "pool": {"max": 20}},
        "tags": ["prod"],
    }
    merged = merge_configs(base, env)
    assert merged == {
        "db": {"host": "db.internal", "port": 5432, "pool": {"min": 1, "max": 20}},
        "tags": ["prod"],
    }


def test_unset_sentinel_and_none_distinction():
    base = {
        "keep": 1,
        "remove_me": "secret",
        "nullable": "initial",
        "nested": {"a": 1, "b": 2, "c": 3},
        "ghost": UNSET,
    }
    overlay = {
        "remove_me": UNSET,
        "missing_key": UNSET,
        "nullable": None,
        "nested": {"b": UNSET, "d": {"x": 10, "y": UNSET}},
    }
    readd = {
        "remove_me": "restored",
    }

    m1 = merge_configs(base, overlay)
    assert m1 == {
        "keep": 1,
        "nullable": None,
        "nested": {"a": 1, "c": 3, "d": {"x": 10}},
    }
    assert "remove_me" not in m1
    assert "ghost" not in m1
    assert "y" not in m1["nested"]["d"]

    m2 = merge_configs(base, overlay, readd)
    assert m2["remove_me"] == "restored"


def test_replace_wrapper_and_type_switching():
    base = {"service": {"a": 1, "b": 2}, "mode": {"nested": True}}
    overlay = {
        "service": Replace({"only": 99, "drop": UNSET}),
        "mode": "simple",
    }
    final = {"mode": {"back_to_dict": 1}}

    m1 = merge_configs(base, overlay)
    assert m1 == {"service": {"only": 99}, "mode": "simple"}

    m2 = merge_configs(base, overlay, final)
    assert m2 == {"service": {"only": 99}, "mode": {"back_to_dict": 1}}


def test_immutability_in_both_directions():
    base = {"db": {"hosts": ["h1"]}, "flags": {"x": True}}
    overlay = {"db": {"ports": [5432]}, "extra": Replace({"items": [1, 2]})}

    merged = merge_configs(base, overlay)

    # Mutate merged output -> inputs must remain untouched.
    merged["db"]["hosts"].append("h2")
    merged["db"]["ports"].append(5433)
    merged["extra"]["items"].append(3)
    merged["flags"]["x"] = False

    assert base == {"db": {"hosts": ["h1"]}, "flags": {"x": True}}
    assert overlay["db"]["ports"] == [5432]
    assert overlay["extra"].value == {"items": [1, 2]}

    # Mutate inputs after merge -> previously merged output must remain untouched.
    merged2 = merge_configs(base, overlay)
    base["db"]["hosts"].append("mutated")
    overlay["db"]["ports"].append(9999)
    assert merged2["db"]["hosts"] == ["h1"]
    assert merged2["db"]["ports"] == [5432]


def test_merge_with_provenance():
    merged, prov = merge_with_provenance(
        ("defaults", {"db": {"host": "localhost", "port": 5432}, "debug": True, "old": 1}),
        ("env", {"db": {"host": "prod.db"}, "old": UNSET}),
        ("cli", {"debug": False, "cache": Replace({"size": 64})}),
    )
    assert merged == {
        "db": {"host": "prod.db", "port": 5432},
        "debug": False,
        "cache": {"size": 64},
    }
    assert prov == {
        "db.host": "env",
        "db.port": "defaults",
        "debug": "cli",
        "cache.size": "cli",
    }
    assert "old" not in prov


def test_non_mapping_layer_raises_type_error():
    with pytest.raises(TypeError):
        merge_configs({"a": 1}, ["not", "a", "mapping"])  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        merge_with_provenance(("bad", 123))  # type: ignore[arg-type]
