"""Reference secret-hygiene scanner and redactor."""

from __future__ import annotations

import re

from .models import SecretFinding

_TOKEN_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("api_key", re.compile(r"\bsk-[A-Za-z0-9_-]{16,}\b")),
    ("github_pat", re.compile(r"\bgh[po]_[A-Za-z0-9]{20,}\b")),
    ("aws_access_key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("private_key", re.compile(r"-{5}BEGIN\s+[A-Z ]*PRIVATE\s+KEY-{5}")),
)

_CRED_LINE_RE = re.compile(
    r"^(?P<prefix>\s*(?:password|passwd|api_key|secret_key|access_token|private_token)\s*[:=]\s*)"
    r"(?P<quote>['\"]?)"
    r"(?P<val>(?!\$\{|\$[A-Z_]|<|env:|vault:|null\b|none\b|true\b|false\b|\s*$)[A-Za-z0-9!@#$%^&*._/+=-]{6,})"
    r"(?P=quote)\s*$",
    re.I,
)


def scan_text_for_secrets(text: str, *, source: str = "<input>") -> list[SecretFinding]:
    findings: list[SecretFinding] = []
    for lineno, line in enumerate(text.splitlines(), 1):
        matched_line = False
        for kind, pat in _TOKEN_PATTERNS:
            if pat.search(line):
                matched_line = True
                findings.append(
                    SecretFinding(
                        source=source,
                        line_number=lineno,
                        kind=kind,
                        redacted_preview=f"[REDACTED:{kind}]",
                    )
                )
        if not matched_line:
            m = _CRED_LINE_RE.match(line)
            if m:
                findings.append(
                    SecretFinding(
                        source=source,
                        line_number=lineno,
                        kind="hardcoded_credential",
                        redacted_preview="[REDACTED:hardcoded_credential]",
                    )
                )
    findings.sort(key=lambda f: (f.line_number, f.kind, f.source))
    return findings


def redact_secrets(text: str) -> str:
    out_lines: list[str] = []
    for line in text.splitlines(keepends=True):
        ending = "\n" if line.endswith("\n") else ""
        body = line[:-1] if ending else line
        replaced = body
        token_hit = False
        for kind, pat in _TOKEN_PATTERNS:
            new_replaced, count = pat.subn(f"[REDACTED:{kind}]", replaced)
            if count > 0:
                token_hit = True
                replaced = new_replaced
        if not token_hit:
            m = _CRED_LINE_RE.match(replaced)
            if m:
                replaced = f"{m.group('prefix')}[REDACTED:hardcoded_credential]"
        out_lines.append(replaced + ending)
    return "".join(out_lines)
