"""Data models for incident timeline auditing and secret hygiene."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class TimelineEntry:
    at: str
    event: str
    kind: str = "update"  # e.g. alert, triage, mitigated, resolved, update


@dataclass(frozen=True)
class TimelineReport:
    valid: bool
    errors: tuple[str, ...]
    duration_seconds: int | None
    mttr_seconds: int | None


@dataclass(frozen=True)
class SecretFinding:
    source: str
    line_number: int
    kind: str
    redacted_preview: str
