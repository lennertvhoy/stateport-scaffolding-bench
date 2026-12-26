"""Starter BuildCache implementation (naive in-memory dict keyed only by task_id)."""

from __future__ import annotations

from pathlib import Path
from typing import Any


class BuildCache:
    """Build cache (starter naive implementation without content hashing or persistence)."""

    def __init__(self, path: Path | str | None = None) -> None:
        self._path = Path(path) if path is not None else None
        self._outputs: dict[str, Any] = {}

    def get_naive(self, task_id: str) -> tuple[bool, Any]:
        if task_id in self._outputs:
            return True, self._outputs[task_id]
        return False, None

    def put_naive(self, task_id: str, output: Any) -> None:
        self._outputs[task_id] = output

    def save(self) -> None:
        return None
