"""Shared immutable types and exception hierarchy for mvcc_kv."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


class MVCCError(Exception):
    """Base exception for all MVCC store errors."""


class ConflictError(MVCCError):
    """Raised on commit when a write-write or serializable read-write conflict occurs."""


class TransactionClosedError(MVCCError):
    """Raised when an operation is attempted on a committed or rolled-back transaction."""


class SavepointError(MVCCError):
    """Raised when creating, rolling back to, or releasing an invalid savepoint."""


class CorruptWalError(MVCCError):
    """Raised when the write-ahead log fails CRC or structural integrity checks."""


@dataclass(frozen=True)
class VersionEntry:
    """Single immutable version entry in a key's MVCC version chain."""

    commit_ts: int
    value: Any = None
    deleted: bool = False


@dataclass(frozen=True)
class WalFrame:
    """Single committed transaction frame persisted to the write-ahead log."""

    commit_ts: int
    writes: dict[str, Any]
    deletes: tuple[str, ...] = ()


@dataclass(frozen=True)
class CompactionStats:
    """Summary counters returned by MVCCStore.compact()."""

    versions_removed: int
    tombstones_removed: int
    versions_retained: int
    horizon_ts: int | None
