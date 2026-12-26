"""Starter write-ahead log (naive JSON dump without CRC framing or crash recovery)."""

from __future__ import annotations

import json
from pathlib import Path

from mvcc_kv.types import WalFrame


class WalLog:
    """Naive persistence stub — lacks length-prefixed CRC32 framing and crash recovery."""

    def __init__(self, path: Path | str) -> None:
        self.path = Path(path)

    def append_frame(self, frame: WalFrame) -> None:
        """Append a committed transaction frame to the WAL."""
        existing = self.load_and_recover()
        existing.append(frame)
        self.rewrite_checkpoint(existing)

    def load_and_recover(self) -> list[WalFrame]:
        """Load committed frames from disk."""
        if not self.path.exists() or self.path.stat().st_size == 0:
            return []
        raw = json.loads(self.path.read_text(encoding="utf-8"))
        frames: list[WalFrame] = []
        for item in raw:
            frames.append(
                WalFrame(
                    commit_ts=int(item["commit_ts"]),
                    writes=dict(item.get("writes", {})),
                    deletes=tuple(item.get("deletes", ())),
                )
            )
        return frames

    def rewrite_checkpoint(self, frames: list[WalFrame]) -> None:
        """Rewrite the WAL with compacted frames."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = [
            {
                "commit_ts": f.commit_ts,
                "writes": f.writes,
                "deletes": list(f.deletes),
            }
            for f in frames
        ]
        self.path.write_text(json.dumps(payload), encoding="utf-8")
