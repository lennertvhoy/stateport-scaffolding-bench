"""Crash-safe length-prefixed JSON write-ahead log with CRC32 frame verification."""

from __future__ import annotations

import json
import os
from pathlib import Path
import struct
import tempfile
import zlib

from mvcc_kv.types import CorruptWalError, WalFrame

_HEADER_STRUCT = struct.Struct(">II")
_MAX_FRAME_BYTES = 16 * 1024 * 1024


def _encode_frame(frame: WalFrame) -> bytes:
    payload = json.dumps(
        {
            "commit_ts": frame.commit_ts,
            "writes": frame.writes,
            "deletes": list(frame.deletes),
        },
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
    ).encode("utf-8")
    crc = zlib.crc32(payload) & 0xFFFFFFFF
    return _HEADER_STRUCT.pack(len(payload), crc) + payload


def _decode_frame(payload: bytes, offset: int) -> WalFrame:
    try:
        obj = json.loads(payload.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise CorruptWalError(f"invalid JSON payload at offset {offset}: {exc}") from exc

    if not isinstance(obj, dict):
        raise CorruptWalError(f"WAL frame at offset {offset} must be a JSON object")

    commit_ts = obj.get("commit_ts")
    writes = obj.get("writes")
    deletes = obj.get("deletes")

    if isinstance(commit_ts, bool) or not isinstance(commit_ts, int) or commit_ts <= 0:
        raise CorruptWalError(f"invalid commit_ts at offset {offset}: {commit_ts!r}")
    if not isinstance(writes, dict) or not all(isinstance(k, str) for k in writes):
        raise CorruptWalError(f"invalid writes map at offset {offset}")
    if not isinstance(deletes, list) or not all(isinstance(k, str) for k in deletes):
        raise CorruptWalError(f"invalid deletes list at offset {offset}")

    return WalFrame(commit_ts=commit_ts, writes=writes, deletes=tuple(deletes))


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


class WalLog:
    """Append-only length-prefixed CRC32 WAL with crash recovery and atomic checkpointing."""

    def __init__(self, path: Path | str) -> None:
        self.path = Path(path)

    def append_frame(self, frame: WalFrame) -> None:
        """Append a single committed frame with fsync durability."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        encoded = _encode_frame(frame)
        with self.path.open("ab") as fh:
            fh.write(encoded)
            fh.flush()
            os.fsync(fh.fileno())

    def load_and_recover(self) -> list[WalFrame]:
        """Replay committed frames, truncating any partial final frame and failing on CRC errors."""
        if not self.path.exists():
            return []
        data = self.path.read_bytes()
        total_len = len(data)
        if total_len == 0:
            return []

        frames: list[WalFrame] = []
        offset = 0
        truncated = False
        last_commit_ts = 0

        while offset < total_len:
            remaining = total_len - offset
            if remaining < _HEADER_STRUCT.size:
                truncated = True
                break

            length, stored_crc = _HEADER_STRUCT.unpack_from(data, offset)
            if length == 0 or length > _MAX_FRAME_BYTES:
                raise CorruptWalError(f"invalid WAL frame length {length} at offset {offset}")

            frame_end = offset + _HEADER_STRUCT.size + length
            if frame_end > total_len:
                truncated = True
                break

            payload = data[offset + _HEADER_STRUCT.size : frame_end]
            actual_crc = zlib.crc32(payload) & 0xFFFFFFFF
            if actual_crc != stored_crc:
                raise CorruptWalError(
                    f"WAL CRC32 mismatch at offset {offset}: expected {stored_crc:#x}, got {actual_crc:#x}"
                )

            frame = _decode_frame(payload, offset)
            if frame.commit_ts <= last_commit_ts:
                raise CorruptWalError(
                    f"non-monotonic commit_ts {frame.commit_ts} after {last_commit_ts} at offset {offset}"
                )
            last_commit_ts = frame.commit_ts
            frames.append(frame)
            offset = frame_end

        if truncated:
            with self.path.open("r+b") as fh:
                fh.truncate(offset)
                fh.flush()
                os.fsync(fh.fileno())

        return frames

    def rewrite_checkpoint(self, frames: list[WalFrame]) -> None:
        """Atomically replace the WAL file with the given compacted frames."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(prefix=".wal_ckpt_", dir=str(self.path.parent))
        tmp_path = Path(tmp_name)
        try:
            with os.fdopen(fd, "wb") as fh:
                for frame in frames:
                    fh.write(_encode_frame(frame))
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(tmp_path, self.path)
            _fsync_dir(self.path.parent)
        except Exception:
            if tmp_path.exists():
                tmp_path.unlink(missing_ok=True)
            raise
