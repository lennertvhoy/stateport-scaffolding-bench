from topo_resolver import resolve


def test_smoke_linear_chain():
    deps = {
        "deploy": ["build"],
        "build": ["compile"],
        "compile": [],
    }
    assert resolve(deps) == ["compile", "build", "deploy"]
