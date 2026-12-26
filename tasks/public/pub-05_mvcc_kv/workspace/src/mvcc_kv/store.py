"""Starter MVCCStore implementation (naive flat dict without MVCC versions or conflict checks)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from mvcc_kv.tx import Transaction
from mvcc_kv.types import CompactionStats, WalFrame
from mvcc_kv.wal import WalLog


class MVCCStore:
    """Transactional key-value store (starter naive implementation)."""

    def __init__(self, path: Path | str | None = None) -> None:
        self._path = Path(path) if path is not None else None
        self._wal = WalLog(self._path) if self._path is not None else None
        self._data: dict[str, Any] = {}
        self._current_ts = 0
        if self._wal is not None:
            for frame in self._wal.load_and_recover():
                for k, v in frame.writes.items():
                    self._data[k] = v
                for k in frame.deletes:
                    self._data.pop(k, None)
                self._current_ts = max(self._current_ts, frame.commit_ts)

    @property
    def current_ts(self) -> int:
        return self._current_ts

    def begin(self, *, serializable: bool = False) -> Transaction:
        return Transaction(self, self._current_ts, serializable=serializable)

    def _naive_get(self, key: str) -> Any | None:
        return self._data.get(key)

    def _naive_all(self) -> dict[str, Any]:
        return self._data

    def _commit_tx(self, tx: Transaction) -> int:
        if not tx._writes and not tx._deletes:
            return tx.read_ts
        self._current_ts += 1
        for k, v in tx._writes.items():
            self._data[k] = v
        for k in tx._deletes:
            self._data.pop(k, None)
        if self._wal is not None:
            self._wal.append_frame(
                WalFrame(
                    commit_ts=self._current_ts,
                    writes=dict(tx._writes),
                    deletes=tuple(sorted(tx._deletes)),
                )
            )
        return self._current_ts

    def compact(self) -> CompactionStats:
        return CompactionStats(
            versions_removed=0,
            tombstones_removed=0,
            versions_retained=len(self._data),
            horizon_ts=self._current_ts,
        )

    def version_count(self, key: str | None = None) -> int:
        if key is not None:
            return 1 if key in self._data else 0
        return len(self._data)

    def active_transaction_count(self) -> int:
        return 0
