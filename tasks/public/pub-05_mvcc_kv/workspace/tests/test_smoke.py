from pathlib import Path

from mvcc_kv import MVCCStore


def test_basic_put_get_commit_and_reopen(tmp_path: Path) -> None:
    wal_path = tmp_path / "store.wal"
    store = MVCCStore(wal_path)

    with store.begin() as tx:
        tx.put("alpha", {"count": 1})
        tx.put("beta", "hello")
        assert tx.get("alpha") == {"count": 1}

    reopened = MVCCStore(wal_path)
    with reopened.begin() as reader:
        assert reader.get("alpha") == {"count": 1}
        assert reader.get("beta") == "hello"
        assert reader.get("missing") is None


def test_basic_rollback_discards_writes(tmp_path: Path) -> None:
    wal_path = tmp_path / "store.wal"
    store = MVCCStore(wal_path)

    tx = store.begin()
    tx.put("ephemeral", 42)
    assert tx.get("ephemeral") == 42
    tx.rollback()

    with store.begin() as reader:
        assert reader.get("ephemeral") is None
