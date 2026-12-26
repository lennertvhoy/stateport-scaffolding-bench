"""MVCC Transaction with snapshot isolation, read-your-own-writes, SSI tracking, and savepoints."""

from __future__ import annotations

import copy
from typing import TYPE_CHECKING, Any

from mvcc_kv.types import SavepointError, TransactionClosedError

if TYPE_CHECKING:
    from mvcc_kv.store import MVCCStore


class _TombstoneType:
    def __repr__(self) -> str:
        return "TOMBSTONE"

    def __copy__(self) -> _TombstoneType:
        return self

    def __deepcopy__(self, memo: dict[int, Any]) -> _TombstoneType:
        return self


_TOMBSTONE = _TombstoneType()


class Transaction:
    """Isolated MVCC transaction handle with nested savepoints and optional SSI."""

    def __init__(
        self,
        store: MVCCStore,
        read_ts: int,
        *,
        serializable: bool = False,
    ) -> None:
        self._store = store
        self._read_ts = read_ts
        self._serializable = serializable
        self._writes: dict[str, Any] = {}
        self._read_keys: set[str] = set()
        self._read_ranges: list[tuple[str | None, str | None]] = []
        self._savepoints: list[tuple[str, dict[str, Any]]] = []
        self._closed = False

    @property
    def read_ts(self) -> int:
        return self._read_ts

    @property
    def serializable(self) -> bool:
        return self._serializable

    @property
    def closed(self) -> bool:
        return self._closed

    def _ensure_open(self) -> None:
        if self._closed:
            raise TransactionClosedError("transaction is already closed")

    def __enter__(self) -> Transaction:
        self._ensure_open()
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        if not self._closed:
            if exc_type is None:
                self.commit()
            else:
                self.rollback()

    def get(self, key: str) -> Any | None:
        self._ensure_open()
        if not isinstance(key, str):
            raise TypeError(f"key must be str, got {type(key).__name__}")
        self._read_keys.add(key)
        if key in self._writes:
            buffered = self._writes[key]
            if buffered is _TOMBSTONE:
                return None
            return copy.deepcopy(buffered)
        return self._store._read_snapshot_key(key, self._read_ts)

    def put(self, key: str, value: Any) -> None:
        self._ensure_open()
        if not isinstance(key, str):
            raise TypeError(f"key must be str, got {type(key).__name__}")
        self._writes[key] = copy.deepcopy(value)

    def delete(self, key: str) -> None:
        self._ensure_open()
        if not isinstance(key, str):
            raise TypeError(f"key must be str, got {type(key).__name__}")
        self._writes[key] = _TOMBSTONE

    def scan(
        self,
        start: str | None = None,
        end: str | None = None,
    ) -> list[tuple[str, Any]]:
        self._ensure_open()
        self._read_ranges.append((start, end))
        snapshot = self._store._scan_snapshot(self._read_ts, start=start, end=end)
        for key, val in self._writes.items():
            if (start is not None and key < start) or (end is not None and key >= end):
                continue
            if val is _TOMBSTONE:
                snapshot.pop(key, None)
            else:
                snapshot[key] = copy.deepcopy(val)
        return [(k, snapshot[k]) for k in sorted(snapshot.keys())]

    def savepoint(self, name: str) -> None:
        self._ensure_open()
        if not isinstance(name, str) or not name:
            raise SavepointError("savepoint name must be a non-empty string")
        if any(sp_name == name for sp_name, _ in self._savepoints):
            raise SavepointError(f"savepoint {name!r} already exists")
        self._savepoints.append((name, copy.deepcopy(self._writes)))

    def rollback_to(self, name: str) -> None:
        self._ensure_open()
        idx = self._find_savepoint_index(name)
        _, saved_writes = self._savepoints[idx]
        self._writes = copy.deepcopy(saved_writes)
        # Keep `name` active, invalidate all inner savepoints created after it.
        del self._savepoints[idx + 1 :]

    def release_savepoint(self, name: str) -> None:
        self._ensure_open()
        idx = self._find_savepoint_index(name)
        # Keep current writes intact, remove `name` and any inner savepoints.
        del self._savepoints[idx:]

    def _find_savepoint_index(self, name: str) -> int:
        for idx in range(len(self._savepoints) - 1, -1, -1):
            if self._savepoints[idx][0] == name:
                return idx
        raise SavepointError(f"unknown savepoint {name!r}")

    def commit(self) -> int:
        self._ensure_open()
        return self._store._commit_tx(self)

    def rollback(self) -> None:
        self._ensure_open()
        self._writes.clear()
        self._savepoints.clear()
        self._store._unregister_tx(self)
        self._closed = True

    def _mark_closed(self) -> None:
        self._writes.clear()
        self._savepoints.clear()
        self._closed = True
