"""MVCCStore with multi-version chains, conflict checking, SSI, WAL replay, and compaction."""

from __future__ import annotations

import copy
from pathlib import Path
import threading
from typing import Any

from mvcc_kv.tx import Transaction, _TOMBSTONE
from mvcc_kv.types import (
    CompactionStats,
    ConflictError,
    VersionEntry,
    WalFrame,
)
from mvcc_kv.wal import WalLog


class MVCCStore:
    """Transactional Snapshot-Isolation MVCC key-value store with crash-safe WAL."""

    def __init__(self, path: Path | str | None = None) -> None:
        self._path = Path(path) if path is not None else None
        self._wal = WalLog(self._path) if self._path is not None else None
        self._versions: dict[str, list[VersionEntry]] = {}
        self._current_ts: int = 0
        self._active_txs: dict[int, Transaction] = {}
        self._lock = threading.RLock()

        if self._wal is not None:
            for frame in self._wal.load_and_recover():
                self._apply_frame(frame)

    @property
    def current_ts(self) -> int:
        with self._lock:
            return self._current_ts

    def begin(self, *, serializable: bool = False) -> Transaction:
        with self._lock:
            tx = Transaction(self, self._current_ts, serializable=serializable)
            self._active_txs[id(tx)] = tx
            return tx

    def _unregister_tx(self, tx: Transaction) -> None:
        with self._lock:
            self._active_txs.pop(id(tx), None)

    def _apply_frame(self, frame: WalFrame) -> None:
        ts = frame.commit_ts
        for key, value in frame.writes.items():
            self._versions.setdefault(key, []).append(
                VersionEntry(commit_ts=ts, value=copy.deepcopy(value), deleted=False)
            )
        for key in frame.deletes:
            self._versions.setdefault(key, []).append(
                VersionEntry(commit_ts=ts, value=None, deleted=True)
            )
        if ts > self._current_ts:
            self._current_ts = ts

    def _visible_entry(self, versions: list[VersionEntry], read_ts: int) -> VersionEntry | None:
        for entry in reversed(versions):
            if entry.commit_ts <= read_ts:
                return entry
        return None

    def _read_snapshot_key(self, key: str, read_ts: int) -> Any | None:
        with self._lock:
            versions = self._versions.get(key)
            if not versions:
                return None
            entry = self._visible_entry(versions, read_ts)
            if entry is None or entry.deleted:
                return None
            return copy.deepcopy(entry.value)

    def _scan_snapshot(
        self,
        read_ts: int,
        *,
        start: str | None = None,
        end: str | None = None,
    ) -> dict[str, Any]:
        with self._lock:
            result: dict[str, Any] = {}
            for key, versions in self._versions.items():
                if (start is not None and key < start) or (end is not None and key >= end):
                    continue
                entry = self._visible_entry(versions, read_ts)
                if entry is not None and not entry.deleted:
                    result[key] = copy.deepcopy(entry.value)
            return result

    def _has_newer_version(self, key: str, read_ts: int) -> bool:
        versions = self._versions.get(key)
        return bool(versions and versions[-1].commit_ts > read_ts)

    def _commit_tx(self, tx: Transaction) -> int:
        with self._lock:
            if not tx._writes:
                self._active_txs.pop(id(tx), None)
                tx._mark_closed()
                return tx.read_ts

            # 1. First-committer-wins write-write conflict check (puts and deletes).
            for key in tx._writes:
                if self._has_newer_version(key, tx.read_ts):
                    self._active_txs.pop(id(tx), None)
                    tx._mark_closed()
                    raise ConflictError(f"write-write conflict on key {key!r}")

            # 2. Serializable Snapshot Isolation (read-set + range-predicate conflict check).
            if tx.serializable:
                for key in tx._read_keys:
                    if self._has_newer_version(key, tx.read_ts):
                        self._active_txs.pop(id(tx), None)
                        tx._mark_closed()
                        raise ConflictError(
                            f"serializable read-write conflict on key {key!r}"
                        )
                for start, end in tx._read_ranges:
                    for key, versions in self._versions.items():
                        if (start is not None and key < start) or (
                            end is not None and key >= end
                        ):
                            continue
                        if versions and versions[-1].commit_ts > tx.read_ts:
                            self._active_txs.pop(id(tx), None)
                            tx._mark_closed()
                            raise ConflictError(
                                f"serializable range-predicate conflict on key {key!r}"
                            )

            new_ts = self._current_ts + 1
            writes_map: dict[str, Any] = {}
            deletes_list: list[str] = []
            for key, raw_val in tx._writes.items():
                if raw_val is _TOMBSTONE:
                    deletes_list.append(key)
                else:
                    writes_map[key] = copy.deepcopy(raw_val)

            frame = WalFrame(
                commit_ts=new_ts,
                writes=writes_map,
                deletes=tuple(sorted(deletes_list)),
            )

            # Persist WAL frame BEFORE mutating in-memory version chains.
            if self._wal is not None:
                self._wal.append_frame(frame)

            self._apply_frame(frame)
            self._active_txs.pop(id(tx), None)
            tx._mark_closed()
            return new_ts

    def compact(self) -> CompactionStats:
        """Prune obsolete versions and dead tombstones older than the active-reader horizon."""
        with self._lock:
            if self._active_txs:
                horizon_ts = min(tx.read_ts for tx in self._active_txs.values())
            else:
                horizon_ts = self._current_ts

            versions_removed = 0
            tombstones_removed = 0
            versions_retained = 0
            new_versions: dict[str, list[VersionEntry]] = {}

            for key, versions in self._versions.items():
                floor_entry: VersionEntry | None = None
                newer: list[VersionEntry] = []
                for entry in versions:
                    if entry.commit_ts <= horizon_ts:
                        floor_entry = entry
                    else:
                        newer.append(entry)

                retained: list[VersionEntry] = []
                if floor_entry is not None and not floor_entry.deleted:
                    retained.append(floor_entry)
                retained.extend(newer)

                retained_ids = {id(e) for e in retained}
                for entry in versions:
                    if id(entry) not in retained_ids:
                        if entry.deleted:
                            tombstones_removed += 1
                        else:
                            versions_removed += 1

                if retained:
                    new_versions[key] = retained
                    versions_retained += len(retained)

            if self._wal is not None:
                frames_by_ts: dict[int, tuple[dict[str, Any], list[str]]] = {}
                for key, versions in new_versions.items():
                    for entry in versions:
                        writes_map, deletes_list = frames_by_ts.setdefault(
                            entry.commit_ts, ({}, [])
                        )
                        if entry.deleted:
                            deletes_list.append(key)
                        else:
                            writes_map[key] = copy.deepcopy(entry.value)

                checkpoint_frames = [
                    WalFrame(
                        commit_ts=ts,
                        writes=writes_map,
                        deletes=tuple(sorted(deletes_list)),
                    )
                    for ts, (writes_map, deletes_list) in sorted(frames_by_ts.items())
                ]
                self._wal.rewrite_checkpoint(checkpoint_frames)

            self._versions = new_versions
            return CompactionStats(
                versions_removed=versions_removed,
                tombstones_removed=tombstones_removed,
                versions_retained=versions_retained,
                horizon_ts=horizon_ts,
            )

    def version_count(self, key: str | None = None) -> int:
        with self._lock:
            if key is not None:
                return len(self._versions.get(key, ()))
            return sum(len(v) for v in self._versions.values())

    def active_transaction_count(self) -> int:
        with self._lock:
            return len(self._active_txs)
