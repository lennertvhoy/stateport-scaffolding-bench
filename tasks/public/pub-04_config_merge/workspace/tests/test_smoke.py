from config_merge import merge_configs


def test_smoke_flat_merge():
    base = {"host": "localhost", "port": 8000}
    override = {"port": 9000, "debug": True}
    assert merge_configs(base, override) == {
        "host": "localhost",
        "port": 9000,
        "debug": True,
    }
