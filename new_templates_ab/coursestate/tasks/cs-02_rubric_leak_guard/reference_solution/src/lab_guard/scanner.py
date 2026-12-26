"""Reference answer-key and student-PII leak auditor for coding labs."""

from __future__ import annotations

import ast
import hashlib
import re
from collections.abc import Mapping

from .models import LeakFinding

_FORBIDDEN_MARKERS = (
    "SOLUTION_ONLY",
    "ANSWER_KEY",
    "INSTRUCTOR_SOLUTION",
    "DO_NOT_DISTRIBUTE",
)

_PII_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("email_address", re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")),
    ("student_id", re.compile(r"\b(?:STU|STUD|S)\d{6,9}\b|\b[rsu]\d{7}\b")),
    ("student_name_field", re.compile(r"(?im)^\s*student_name\s*[:=]\s*['\"]?[A-Za-z]{2,}")),
    ("personal_grade_field", re.compile(r"(?im)^\s*(?:final_grade|exam_score|student_grade)\s*[:=]\s*\d")),
)


def _strip_docstrings_and_dump_ast(source: str) -> str | None:
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return None

    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            if (
                node.body
                and isinstance(node.body[0], ast.Expr)
                and isinstance(node.body[0].value, ast.Constant)
                and isinstance(node.body[0].value.value, str)
            ):
                node.body = node.body[1:]
    return ast.dump(tree, include_attributes=False)


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def audit_lab_files(
    starter_files: Mapping[str, str],
    solution_files: Mapping[str, str],
) -> list[LeakFinding]:
    findings: list[LeakFinding] = []

    for path, content in sorted(starter_files.items()):
        upper = content.upper()
        for marker in _FORBIDDEN_MARKERS:
            if marker in upper:
                findings.append(
                    LeakFinding(
                        scope="starter",
                        path=path,
                        kind="MARKER_LEAK",
                        detail=f"Forbidden solution marker `{marker}` found in starter file.",
                    )
                )

        if path in solution_files and content.strip():
            sol_content = solution_files[path]
            if _sha256_text(content) == _sha256_text(sol_content):
                findings.append(
                    LeakFinding(
                        scope="starter",
                        path=path,
                        kind="IDENTICAL_COPY_LEAK",
                        detail="Starter file matches reference solution byte-for-byte.",
                    )
                )
            elif path.endswith(".py"):
                st_ast = _strip_docstrings_and_dump_ast(content)
                so_ast = _strip_docstrings_and_dump_ast(sol_content)
                if st_ast is not None and so_ast is not None and st_ast == so_ast:
                    findings.append(
                        LeakFinding(
                            scope="starter",
                            path=path,
                            kind="AST_COPY_LEAK",
                            detail="Starter Python file is AST-identical to reference solution.",
                        )
                    )

    for scope, files_map in (("starter", starter_files), ("solution", solution_files)):
        for path, content in sorted(files_map.items()):
            for pii_kind, pat in _PII_PATTERNS:
                if pat.search(content):
                    findings.append(
                        LeakFinding(
                            scope=scope,
                            path=path,
                            kind="PII_LEAK",
                            detail=f"Redacted student PII detected ({pii_kind}).",
                        )
                    )

    findings.sort(key=lambda f: (f.scope, f.path, f.kind, f.detail))
    return findings
