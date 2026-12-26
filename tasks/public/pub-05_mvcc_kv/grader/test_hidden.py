"""Hidden acceptance grader suite (12 discrete invariants) for pub-05_mvcc_kv."""

from __future__ import annotations

import copy
from pathlib import Path
import random
from typing import Any

import pytest

from mvcc_kv import (
    ConflictError,
    CorruptWalError,
    MVCCStore,
    SavepointError,
    TransactionClosedError,
)


def test_snapshot_isolation_repeatable_reads() -> None:
    store = MVCCStore()
    with store.begin() as seed:
        seed.put("a", 1)
        seed.put("b", 2)

    reader = store.begin()
    assert reader.get("a") == 1
    assert reader.get("b") == 2

    with store.begin() as writer:
        writer.put("a", 100)
        writer.delete("b")
        writer.put("c", 300)

    # Reader's snapshot must remain completely stable despite concurrent commits.
    assert reader.get("a") == 1
    assert reader.get("b") == 2
    assert reader.get("c") is None
    assert reader.scan() == [("a", 1), ("b", 2)]
    reader.rollback()

    with store.begin() as latest:
        assert latest.get("a") == 100
        assert latest.get("b") is None
        assert latest.get("c") == 300


def test_read_your_own_writes_and_tombstone_masking() -> None:
    store = MVCCStore()
    with store.begin() as seed:
        seed.put("k", "committed")
        seed.put("keep", "yes")

    tx = store.begin()
    assert tx.get("k") == "committed"
    tx.put("k", "buffered")
    assert tx.get("k") == "buffered"

    # Deleting a key that existed in committed snapshot AND in write buffer must return None
    # and never fall through to the older committed value.
    tx.delete("k")
    assert tx.get("k") is None
    assert tx.scan() == [("keep", "yes")]

    # Re-putting after delete within the same transaction restores visibility.
    tx.put("k", "reborn")
    assert tx.get("k") == "reborn"
    tx.delete("k")
    assert tx.get("k") is None
    tx.commit()

    with store.begin() as verify:
        assert verify.get("k") is None
        assert verify.get("keep") == "yes"


def test_first_committer_wins_write_write_conflict() -> None:
    store = MVCCStore()
    with store.begin() as seed:
        seed.put("acct", 100)

    tx1 = store.begin()
    tx2 = store.begin()

    tx1.put("acct", 150)
    tx2.put("acct", 200)
    tx2.put("side_effect", "should_not_persist")

    tx1.commit()
    with pytest.raises(ConflictError):
        tx2.commit()

    # Zero mutation from tx2 (including its non-conflicting key).
    with store.begin() as verify:
        assert verify.get("acct") == 150
        assert verify.get("side_effect") is None


def test_conflict_on_delete_vs_update_and_reinsert() -> None:
    store = MVCCStore()
    with store.begin() as seed:
        seed.put("k1", "v1")
        seed.put("k2", "v1")

    # Case A: tx_del commits delete, concurrent tx_upd tries to update k1 -> ConflictError.
    tx_del = store.begin()
    tx_upd = store.begin()
    tx_del.delete("k1")
    tx_upd.put("k1", "v2")
    tx_del.commit()
    with pytest.raises(ConflictError):
        tx_upd.commit()

    with store.begin() as verify:
        assert verify.get("k1") is None

    # Case B: tx_upd2 commits update, concurrent tx_del2 tries to delete k2 -> ConflictError.
    tx_upd2 = store.begin()
    tx_del2 = store.begin()
    tx_upd2.put("k2", "v2")
    tx_del2.delete("k2")
    tx_upd2.commit()
    with pytest.raises(ConflictError):
        tx_del2.commit()

    with store.begin() as verify:
        assert verify.get("k2") == "v2"

    # Case C: subsequent transaction after deletion can cleanly reinsert k1.
    with store.begin() as reinsert:
        assert reinsert.get("k1") is None
        reinsert.put("k1", "v3")
    with store.begin() as verify:
        assert verify.get("k1") == "v3"


def test_serializable_mode_prevents_write_skew() -> None:
    # Part 1: Default Snapshot Isolation (serializable=False) allows disjoint-key write skew.
    si_store = MVCCStore()
    with si_store.begin() as seed:
        seed.put("a", 1)
        seed.put("b", 1)

    t1 = si_store.begin(serializable=False)
    t2 = si_store.begin(serializable=False)
    assert t1.get("a") == 1 and t1.get("b") == 1
    assert t2.get("a") == 1 and t2.get("b") == 1
    t1.put("a", 0)
    t2.put("b", 0)
    t1.commit()
    t2.commit()
    with si_store.begin() as verify:
        assert verify.get("a") == 0 and verify.get("b") == 0

    # Part 2: Serializable mode (point get) rejects write skew with ConflictError.
    ssi_store = MVCCStore()
    with ssi_store.begin() as seed:
        seed.put("a", 1)
        seed.put("b", 1)

    s1 = ssi_store.begin(serializable=True)
    s2 = ssi_store.begin(serializable=True)
    assert s1.get("a") == 1 and s1.get("b") == 1
    assert s2.get("a") == 1 and s2.get("b") == 1
    s1.put("a", 0)
    s2.put("b", 0)
    s1.commit()
    with pytest.raises(ConflictError):
        s2.commit()

    with ssi_store.begin() as verify:
        assert verify.get("a") == 0 and verify.get("b") == 1

    # Part 3: Serializable mode (range scan predicate / phantom insert) prevents write skew.
    r1 = ssi_store.begin(serializable=True)
    r2 = ssi_store.begin(serializable=True)
    assert r1.scan("p_", "p_z") == []
    assert r2.scan("p_", "p_z") == []
    r1.put("p_1", "first")
    r2.put("p_2", "second")
    r1.commit()
    with pytest.raises(ConflictError):
        r2.commit()

    with ssi_store.begin() as verify:
        assert verify.scan("p_", "p_z") == [("p_1", "first")]


def test_nested_savepoints_rollback_and_release() -> None:
    store = MVCCStore()
    with store.begin() as seed:
        seed.put("base", "orig")

    tx = store.begin()
    tx.put("k0", "before_sp1")
    tx.savepoint("sp1")
    tx.put("k1", "after_sp1")
    tx.delete("base")
    tx.savepoint("sp2")
    tx.put("k2", "after_sp2")
    tx.put("k1", "overwritten_in_sp2")

    # Rollback to sp2 undoes only post-sp2 mutations while keeping sp1 active.
    tx.rollback_to("sp2")
    assert tx.get("k2") is None
    assert tx.get("k1") == "after_sp1"
    assert tx.get("base") is None

    # Rollback to sp1 restores pre-sp1 overlay and invalidates inner sp2.
    tx.rollback_to("sp1")
    assert tx.get("k1") is None
    assert tx.get("base") == "orig"
    assert tx.get("k0") == "before_sp1"
    with pytest.raises(SavepointError):
        tx.rollback_to("sp2")

    # Re-apply a write under still-active sp1, then release sp1 (keeps writes, invalidates sp1).
    tx.put("k_final", "kept")
    tx.release_savepoint("sp1")
    assert tx.get("k_final") == "kept"
    with pytest.raises(SavepointError):
        tx.rollback_to("sp1")
    with pytest.raises(SavepointError):
        tx.release_savepoint("unknown_sp")

    tx.commit()
    with store.begin() as verify:
        assert verify.scan() == [("base", "orig"), ("k0", "before_sp1"), ("k_final", "kept")]


def test_range_scan_merges_snapshot_writes_and_tombstones_lexicographically() -> None:
    store = MVCCStore()
    with store.begin() as seed:
        seed.put("a", {"v": 1})
        seed.put("b", {"v": 2})
        seed.put("d", {"v": 4})
        seed.put("e", {"v": 5})

    tx = store.begin()
    # Concurrent commit after tx began must NOT appear in tx.scan() (modifies disjoint keys).
    with store.begin() as concurrent:
        concurrent.put("c_concurrent", {"v": 99})
        concurrent.delete("a")

    tx.put("b", {"v": 20})  # uncommitted overwrite
    tx.put("c", {"v": 3})  # uncommitted insert
    tx.delete("d")  # uncommitted tombstone

    # Snapshot still sees "a"; half-open [start, end) range scan includes "b", "c" and omits "d", "e", "c_concurrent".
    assert tx.scan("a", "e") == [("a", {"v": 1}), ("b", {"v": 20}), ("c", {"v": 3})]
    rows = tx.scan("b", "e")
    assert rows == [("b", {"v": 20}), ("c", {"v": 3})]

    # Mutating returned deep-copied values must not mutate tx overlay or store.
    rows[0][1]["v"] = 999
    assert tx.get("b") == {"v": 20}
    tx.commit()

    with store.begin() as verify:
        assert verify.scan("a", "e") == [
            ("b", {"v": 20}),
            ("c", {"v": 3}),
            ("c_concurrent", {"v": 99}),
        ]


def test_wal_crash_recovery_replays_committed_and_discards_uncommitted(tmp_path: Path) -> None:
    wal_path = tmp_path / "recovery.wal"
    store = MVCCStore(wal_path)

    with store.begin() as tx1:
        tx1.put("k1", "v1")
        tx1.put("k2", [1, 2, 3])
    size1 = wal_path.stat().st_size

    with store.begin() as tx2:
        tx2.put("k1", "v1_updated")
        tx2.delete("k2")
        tx2.put("k3", {"nested": True})
    size2 = wal_path.stat().st_size
    assert size2 > size1 > 0

    # Rolled-back and un-committed transactions must not survive reopen.
    rolled = store.begin()
    rolled.put("ghost_rb", "nope")
    rolled.rollback()

    abandoned = store.begin()
    abandoned.put("ghost_open", "nope")
    abandoned.delete("k1")

    reopened = MVCCStore(wal_path)
    with reopened.begin() as verify:
        assert verify.get("k1") == "v1_updated"
        assert verify.get("k2") is None
        assert verify.get("k3") == {"nested": True}
        assert verify.get("ghost_rb") is None
        assert verify.get("ghost_open") is None
        assert verify.scan() == [("k1", "v1_updated"), ("k3", {"nested": True})]


def test_wal_truncated_tail_tolerated_but_midfile_crc_corruption_raises(tmp_path: Path) -> None:
    wal_path = tmp_path / "integrity.wal"
    store = MVCCStore(wal_path)

    with store.begin() as tx1:
        tx1.put("k1", "alpha_payload_1111")
    size1 = wal_path.stat().st_size

    with store.begin() as tx2:
        tx2.put("k2", "beta_payload_2222")
    size2 = wal_path.stat().st_size

    with store.begin() as tx3:
        tx3.put("k3", "gamma_payload_3333")
    size3 = wal_path.stat().st_size
    assert 0 < size1 < size2 < size3

    full_bytes = wal_path.read_bytes()

    # Case 1: Truncated final frame (simulated mid-write power loss) is ignored and truncated back.
    trunc_path = tmp_path / "truncated.wal"
    cut_pos = size2 + max(1, (size3 - size2) // 2)
    trunc_path.write_bytes(full_bytes[:cut_pos])

    recovered = MVCCStore(trunc_path)
    assert trunc_path.stat().st_size == size2
    with recovered.begin() as verify:
        assert verify.get("k1") == "alpha_payload_1111"
        assert verify.get("k2") == "beta_payload_2222"
        assert verify.get("k3") is None

    # Subsequent commits after tail truncation append cleanly and survive reopen.
    with recovered.begin() as tx4:
        tx4.put("k4", "delta_after_recovery")
    reopened_after = MVCCStore(trunc_path)
    with reopened_after.begin() as verify:
        assert verify.get("k4") == "delta_after_recovery"

    # Case 2: Single bit-flip in an earlier committed frame's payload must raise CorruptWalError.
    corrupt_path = tmp_path / "corrupt.wal"
    corrupted = bytearray(full_bytes)
    payload_pos = corrupted.find(b"alpha_payload_1111")
    flip_idx = payload_pos + 3 if payload_pos >= 0 else max(0, size1 // 2)
    corrupted[flip_idx] ^= 0x01
    corrupt_path.write_bytes(bytes(corrupted))

    with pytest.raises(CorruptWalError):
        MVCCStore(corrupt_path)


def test_compaction_respects_active_reader_horizon(tmp_path: Path) -> None:
    wal_path = tmp_path / "compact.wal"
    store = MVCCStore(wal_path)

    with store.begin() as t1:
        t1.put("k", "v1")
        t1.put("temp", "alive_at_1")
    with store.begin() as t2:
        t2.put("k", "v2")

    # Open reader pinned at read_ts == t2's commit_ts.
    old_reader = store.begin()
    assert old_reader.get("k") == "v2"
    assert old_reader.get("temp") == "alive_at_1"

    with store.begin() as t3:
        t3.put("k", "v3")
        t3.delete("temp")
    with store.begin() as t4:
        t4.put("k", "v4")

    # Compact while old_reader is still active: v1 can be pruned, v2 & temp must remain visible to old_reader.
    stats1 = store.compact()
    assert stats1.versions_removed >= 1
    assert old_reader.get("k") == "v2"
    assert old_reader.get("temp") == "alive_at_1"

    with store.begin() as fresh:
        assert fresh.get("k") == "v4"
        assert fresh.get("temp") is None

    old_reader.rollback()

    # Now with zero active readers, obsolete versions and dead tombstone for "temp" are reclaimed.
    stats2 = store.compact()
    assert stats2.versions_removed >= 2
    assert stats2.tombstones_removed >= 1
    assert store.version_count("k") == 1
    assert store.version_count("temp") == 0

    # Durable across reopen.
    reopened = MVCCStore(wal_path)
    assert reopened.version_count("k") == 1
    assert reopened.version_count("temp") == 0
    with reopened.begin() as verify:
        assert verify.get("k") == "v4"
        assert verify.get("temp") is None


def test_closed_tx_fail_closed_and_value_immutability() -> None:
    store = MVCCStore()
    payload = {"nested": [1, 2], "meta": {"owner": "alice"}}

    tx = store.begin()
    tx.put("doc", payload)
    # Mutating caller's dict after put must not mutate buffered write.
    payload["nested"].append(999)
    assert tx.get("doc") == {"nested": [1, 2], "meta": {"owner": "alice"}}

    # Mutating value returned by get() must not mutate buffered write.
    got = tx.get("doc")
    assert got is not None
    got["meta"]["owner"] = "mallory"
    assert tx.get("doc") == {"nested": [1, 2], "meta": {"owner": "alice"}}
    tx.commit()

    # Every operation on a committed transaction must fail closed with TransactionClosedError.
    with pytest.raises(TransactionClosedError):
        tx.get("doc")
    with pytest.raises(TransactionClosedError):
        tx.put("doc", 1)
    with pytest.raises(TransactionClosedError):
        tx.delete("doc")
    with pytest.raises(TransactionClosedError):
        tx.scan()
    with pytest.raises(TransactionClosedError):
        tx.savepoint("sp")
    with pytest.raises(TransactionClosedError):
        tx.commit()
    with pytest.raises(TransactionClosedError):
        tx.rollback()

    # Same fail-closed check after rollback, plus read immutability from committed store.
    rtx = store.begin()
    doc = rtx.get("doc")
    assert doc == {"nested": [1, 2], "meta": {"owner": "alice"}}
    doc["nested"].append(777)
    rtx.rollback()

    with pytest.raises(TransactionClosedError):
        rtx.get("doc")
    with pytest.raises(TransactionClosedError):
        rtx.rollback()

    with store.begin() as verify:
        assert verify.get("doc") == {"nested": [1, 2], "meta": {"owner": "alice"}}


def test_interleaved_workload_and_reload_oracle_equivalence(tmp_path: Path) -> None:
    rng = random.Random(20261225)
    wal_path = tmp_path / "workload.wal"
    store = MVCCStore(wal_path)

    # Independent reference oracle tracking committed version history.
    oracle_versions: dict[str, list[tuple[int, Any, bool]]] = {}
    oracle_ts = 0

    def oracle_get_at(key: str, ts: int) -> Any | None:
        for v_ts, val, deleted in reversed(oracle_versions.get(key, [])):
            if v_ts <= ts:
                return None if deleted else copy.deepcopy(val)
        return None

    def oracle_latest_ts(key: str) -> int:
        hist = oracle_versions.get(key)
        return hist[-1][0] if hist else 0

    keys = [f"k{i:02d}" for i in range(12)]
    active: list[dict[str, Any]] = []
    _DEL = object()

    for step in range(200):
        action = rng.choices(
            ["begin", "put", "delete", "get", "savepoint", "rollback_to", "commit", "rollback", "compact"],
            weights=[15, 22, 10, 18, 8, 6, 12, 5, 4],
            k=1,
        )[0]

        if action == "begin" or not active:
            if len(active) < 4:
                serializable = rng.random() < 0.35
                tx = store.begin(serializable=serializable)
                active.append(
                    {
                        "tx": tx,
                        "read_ts": oracle_ts,
                        "serializable": serializable,
                        "writes": {},
                        "reads": set(),
                        "savepoints": [],
                    }
                )
            continue

        if action == "compact":
            store.compact()
            continue

        slot_idx = rng.randrange(len(active))
        slot = active[slot_idx]
        tx = slot["tx"]
        key = rng.choice(keys)

        if action == "put":
            val = {"step": step, "items": [step % 7, rng.randint(0, 99)]}
            tx.put(key, val)
            slot["writes"][key] = copy.deepcopy(val)
        elif action == "delete":
            tx.delete(key)
            slot["writes"][key] = _DEL
        elif action == "get":
            slot["reads"].add(key)
            actual = tx.get(key)
            if key in slot["writes"]:
                expected = None if slot["writes"][key] is _DEL else copy.deepcopy(slot["writes"][key])
            else:
                expected = oracle_get_at(key, slot["read_ts"])
            assert actual == expected
        elif action == "savepoint":
            sp_name = f"sp_{step}"
            tx.savepoint(sp_name)
            slot["savepoints"].append((sp_name, copy.deepcopy(slot["writes"])))
        elif action == "rollback_to" and slot["savepoints"]:
            sp_idx = rng.randrange(len(slot["savepoints"]))
            sp_name, saved = slot["savepoints"][sp_idx]
            tx.rollback_to(sp_name)
            slot["writes"] = copy.deepcopy(saved)
            del slot["savepoints"][sp_idx + 1 :]
        elif action == "rollback":
            tx.rollback()
            active.pop(slot_idx)
        elif action == "commit":
            active.pop(slot_idx)
            writes = slot["writes"]
            if not writes:
                tx.commit()
                continue
            ww_conflict = any(oracle_latest_ts(k) > slot["read_ts"] for k in writes)
            ssi_conflict = slot["serializable"] and any(
                oracle_latest_ts(k) > slot["read_ts"] for k in slot["reads"]
            )
            if ww_conflict or ssi_conflict:
                with pytest.raises(ConflictError):
                    tx.commit()
            else:
                tx.commit()
                oracle_ts += 1
                for k, v in writes.items():
                    if v is _DEL:
                        oracle_versions.setdefault(k, []).append((oracle_ts, None, True))
                    else:
                        oracle_versions.setdefault(k, []).append(
                            (oracle_ts, copy.deepcopy(v), False)
                        )

    # Close all remaining open transactions and compact.
    for slot in active:
        slot["tx"].rollback()
    store.compact()

    expected_final = sorted(
        (k, val)
        for k in keys
        if (val := oracle_get_at(k, oracle_ts)) is not None
    )

    # Verify bounded version-chain length and exact state match.
    for k in keys:
        assert store.version_count(k) <= 1

    with store.begin() as verify:
        assert verify.scan() == expected_final

    reopened = MVCCStore(wal_path)
    with reopened.begin() as verify_reload:
        assert verify_reload.scan() == expected_final
