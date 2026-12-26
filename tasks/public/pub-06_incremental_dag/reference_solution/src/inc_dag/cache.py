"""Content-addressed BuildCache with canonical hashing, atomic persistence, and rollback."""

from __future__ import annotations

from collections.abc import Mapping
import copy
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import tempfile
import threading
from typing import Any

from inc_dag.models import CacheCorruptionError, TaskSpec


def canonical_json(value: Any) -> str:
    """Serialize a JSON-compatible value deterministically regardless of dict insertion order."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def content_hash(value: Any) -> str:
    """Compute SHA-256 digest of a value's canonical JSON representation."""
    return hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()


def compute_input_hash(
    spec: TaskSpec,
    dep_output_hashes: Mapping[str, str],
    env: Mapping[str, str],
) -> str:
    """Compute canonical SHA-256 input fingerprint for a task invocation."""
    payload = {
        "task_id": spec.task_id,
        "version": spec.version,
        "params": spec.params,
        "env": {k: env.get(k) for k in sorted(set(spec.env_keys))},
        "dep_hashes": {d: dep_output_hashes[d] for d in sorted(set(spec.deps))},
    }
    return content_hash(payload)


@dataclass(frozen=True)
class CacheEntry:
    """Stored provenance and output digest for a cached task execution."""

    input_hash: str
    output: Any
    output_hash: str


def _fsync_dir(directory: Path) -> None:
    try:
        fd = os.open(str(directory), os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(fd)
    except OSError:
        pass
    finally:
        os.close(fd)


class BuildCache:
    """Thread-safe content-addressed cache with atomic JSON persistence and fail-closed reload."""

    _SCHEMA_VERSION = 1

    def __init__(self, path: Path | str | None = None) -> None:
        self._path = Path(path) if path is not None else None
        self._lock = threading.RLock()
        self._entries: dict[str, CacheEntry] = {}
        if self._path is not None and self._path.exists():
            self._load()

    def _load(self) -> None:
        assert self._path is not None
        try:
            raw_text = self._path.read_text(encoding="utf-8")
            parsed = json.loads(raw_text)
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise CacheCorruptionError(f"failed to parse cache file {self._path}: {exc}") from exc

        if not isinstance(parsed, dict):
            raise CacheCorruptionError("cache root must be a JSON object")
        if parsed.get("schema_version") != self._SCHEMA_VERSION:
            raise CacheCorruptionError(
                f"unsupported or missing cache schema_version: {parsed.get('schema_version')!r}"
            )
        entries_raw = parsed.get("entries")
        if not isinstance(entries_raw, dict):
            raise CacheCorruptionError("cache 'entries' field must be a JSON object")

        loaded: dict[str, CacheEntry] = {}
        for tid, item in entries_raw.items():
            if not isinstance(tid, str) or not isinstance(item, dict):
                raise CacheCorruptionError(f"malformed cache entry for {tid!r}")
            input_hash = item.get("input_hash")
            output_hash = item.get("output_hash")
            if "output" not in item:
                raise CacheCorruptionError(f"missing 'output' in cache entry {tid!r}")
            output = item["output"]
            if (
                not isinstance(input_hash, str)
                or len(input_hash) != 64
                or not isinstance(output_hash, str)
                or len(output_hash) != 64
            ):
                raise CacheCorruptionError(f"invalid hash metadata in cache entry {tid!r}")
            try:
                recomputed = content_hash(output)
            except (TypeError, ValueError) as exc:
                raise CacheCorruptionError(
                    f"unhashable cached output for {tid!r}: {exc}"
                ) from exc
            if recomputed != output_hash:
                raise CacheCorruptionError(
                    f"output digest mismatch for {tid!r}: expected {output_hash}, got {recomputed}"
                )
            loaded[tid] = CacheEntry(
                input_hash=input_hash,
                output=copy.deepcopy(output),
                output_hash=output_hash,
            )

        self._entries = loaded

    def get(self, task_id: str) -> CacheEntry | None:
        with self._lock:
            entry = self._entries.get(task_id)
            if entry is None:
                return None
            return CacheEntry(
                input_hash=entry.input_hash,
                output=copy.deepcopy(entry.output),
                output_hash=entry.output_hash,
            )

    def snapshot(self) -> dict[str, CacheEntry]:
        with self._lock:
            return {
                tid: CacheEntry(
                    input_hash=e.input_hash,
                    output=copy.deepcopy(e.output),
                    output_hash=e.output_hash,
                )
                for tid, e in self._entries.items()
            }

    def commit_entries(self, entries: Mapping[str, CacheEntry]) -> None:
        with self._lock:
            self._entries = {
                tid: CacheEntry(
                    input_hash=e.input_hash,
                    output=copy.deepcopy(e.output),
                    output_hash=e.output_hash,
                )
                for tid, e in entries.items()
            }
            self.save()

    def save(self) -> None:
        with self._lock:
            if self._path is None:
                return
            self._path.parent.mkdir(parents=True, exist_ok=True)
            doc = {
                "schema_version": self._SCHEMA_VERSION,
                "entries": {
                    tid: {
                        "input_hash": e.input_hash,
                        "output": e.output,
                        "output_hash": e.output_hash,
                    }
                    for tid, e in sorted(self._entries.items())
                },
            }
            serialized = canonical_json(doc).encode("utf-8")
            fd, tmp_name = tempfile.mkstemp(prefix=".cache_tmp_", dir=str(self._path.parent))
            tmp_path = Path(tmp_name)
            try:
                with os.fdopen(fd, "wb") as fh:
                    fh.write(serialized)
                    fh.flush()
                    os.fsync(fh.fileno())
                os.replace(tmp_path, self._path)
                _fsync_dir(self._path.parent)
            except Exception:
                if tmp_path.exists():
                    tmp_path.unlink(missing_ok=True)
                raise
