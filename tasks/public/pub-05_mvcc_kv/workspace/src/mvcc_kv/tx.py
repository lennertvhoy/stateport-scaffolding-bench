"""Starter Transaction implementation (naive write buffer without isolation or savepoints)."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from mvcc_kv.store import MVCCStore


class Transaction:
    """Transaction handle created by MVCCStore.begin()."""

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
        self._deletes: set[str] = set()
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

    def __enter__(self) -> Transaction:
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        if not self._closed:
            if exc_type is None:
                self.commit()
            else:
                self.rollback()

    def get(self, key: str) -> Any | None:
        if key in self._writes:
            return self._writes[key]
        return self._store._naive_get(key)

    def put(self, key: str, value: Any) -> None:
        self._writes[key] = value
        self._deletes.discard(key)

    def delete(self, key: str) -> None:
        self._writes.pop(key, None)
        self._deletes.add(key)

    def scan(
        self,
        start: str | None = None,
        end: str | None = None,
    ) -> list[tuple[str, Any]]:
        merged = dict(self._store._naive_all())
        merged.update(self._writes)
        items = [
            (k, v)
            for k, v in merged.items()
            if (start is None or k >= start) and (end is None or k < end)
        ]
        items.sort(key=lambda pair: pair[0])
        return items

    def savepoint(self, name: str) -> None:
        raise NotImplementedError("savepoints not implemented in starter")

    def rollback_to(self, name: str) -> None:
        raise NotImplementedError("savepoints not implemented in starter")

    def release_savepoint(self, name: str) -> None:
        raise NotImplementedError("savepoints not implemented in starter")

    def commit(self) -> int:
        ts = self._store._commit_tx(self)
        self._closed = True
        return ts

    def rollback(self) -> None:
        self._writes.clear()
        self._deletes.clear()
        self._closed = True
