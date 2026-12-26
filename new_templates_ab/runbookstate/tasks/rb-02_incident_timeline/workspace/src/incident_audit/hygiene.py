"""Starter secret-hygiene scanner (incomplete — passes smoke tests only)."""

from __future__ import annotations

import re

from .models import SecretFinding

_SIMPLE_SK = re.compile(r"\bsk-[A-Za-z0-9_-]{16,}\b")


def scan_text_for_secrets(text: str, *, source: str = "<input>") -> list[SecretFinding]:
    findings: list[SecretFinding] = []
    for idx, line in enumerate(text.splitlines(), 1):
        if _SIMPLE_SK.search(line):
            findings.append(SecretFinding(source=source, line_number=idx, kind="api_key", redacted_preview="[REDACTED:api_key]"))
    return findings


def redact_secrets(text: str) -> str:
    return _SIMPLE_SK.sub("[REDACTED:api_key]", text)
