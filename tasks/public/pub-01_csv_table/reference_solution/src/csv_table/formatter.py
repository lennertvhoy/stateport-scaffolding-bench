"""CSV to ASCII grid-table formatter supporting RFC 4180 quoting and Unicode width."""

from __future__ import annotations

import csv
import io
import math
import unicodedata


def _char_width(ch: str) -> int:
    if unicodedata.combining(ch) != 0 or unicodedata.category(ch) in {"Mn", "Me", "Cf"}:
        return 0
    if unicodedata.east_asian_width(ch) in {"W", "F"}:
        return 2
    return 1


def display_width(text: str) -> int:
    """Return terminal display width of text (CJK wide=2, combining marks=0, others=1)."""
    return sum(_char_width(ch) for ch in text)


def _truncate_line(line: str, max_width: int) -> str:
    if display_width(line) <= max_width:
        return line
    if max_width == 1:
        return "…"
    budget = max_width - 1
    out: list[str] = []
    used = 0
    for ch in line:
        w = _char_width(ch)
        if w == 0:
            if out:
                out.append(ch)
            continue
        if used + w > budget:
            break
        out.append(ch)
        used += w
    return "".join(out) + "…"


def _is_finite_number(text: str) -> bool:
    stripped = text.strip()
    if not stripped:
        return False
    try:
        value = float(stripped)
    except ValueError:
        return False
    return math.isfinite(value)


def _pad(line: str, width: int, *, right: bool = False) -> str:
    gap = max(0, width - display_width(line))
    return (" " * gap + line) if right else (line + " " * gap)


def format_csv_table(
    csv_text: str,
    *,
    delimiter: str = ",",
    max_col_width: int | None = None,
    align_numbers: bool = False,
) -> str:
    """Format RFC 4180 CSV text as an ASCII bordered table."""
    if not isinstance(delimiter, str) or len(delimiter) != 1:
        raise ValueError("delimiter must be a single character")
    if max_col_width is not None:
        if isinstance(max_col_width, bool) or not isinstance(max_col_width, int) or max_col_width < 1:
            raise ValueError("max_col_width must be a positive integer or None")
    if not csv_text or not csv_text.strip():
        return ""

    reader = csv.reader(io.StringIO(csv_text, newline=""), delimiter=delimiter)
    raw_rows = [row for row in reader if row]
    if not raw_rows:
        return ""

    num_cols = max(len(row) for row in raw_rows)
    padded_rows = [row + [""] * (num_cols - len(row)) for row in raw_rows]

    # Split each cell into physical lines and detect numeric body columns.
    raw_cell_lines: list[list[list[str]]] = [
        [cell.replace("\r\n", "\n").replace("\r", "\n").split("\n") for cell in row]
        for row in padded_rows
    ]

    numeric_cols = [False] * num_cols
    if align_numbers and len(raw_cell_lines) > 1:
        for col in range(num_cols):
            body_cells = [row[col] for row in raw_cell_lines[1:]]
            seen_non_empty = False
            all_numeric = True
            for lines in body_cells:
                if len(lines) != 1:
                    all_numeric = False
                    break
                val = lines[0]
                if not val.strip():
                    continue
                seen_non_empty = True
                if not _is_finite_number(val):
                    all_numeric = False
                    break
            numeric_cols[col] = seen_non_empty and all_numeric

    cell_lines: list[list[list[str]]] = [
        [
            [_truncate_line(line, max_col_width) if max_col_width is not None else line for line in lines]
            for lines in row
        ]
        for row in raw_cell_lines
    ]

    widths = [
        max(display_width(line) for row in cell_lines for line in row[col])
        for col in range(num_cols)
    ]

    def rule(ch: str) -> str:
        return "+" + "+".join(ch * (w + 2) for w in widths) + "+"

    def render_row(row: list[list[str]], *, is_header: bool) -> list[str]:
        height = max(len(lines) for lines in row)
        rendered: list[str] = []
        for idx in range(height):
            parts: list[str] = []
            for col, lines in enumerate(row):
                text = lines[idx] if idx < len(lines) else ""
                right = (not is_header) and numeric_cols[col]
                parts.append(f" {_pad(text, widths[col], right=right)} ")
            rendered.append("|" + "|".join(parts) + "|")
        return rendered

    out: list[str] = [rule("-")]
    out.extend(render_row(cell_lines[0], is_header=True))
    if len(cell_lines) > 1:
        out.append(rule("="))
        for row in cell_lines[1:]:
            out.extend(render_row(row, is_header=False))
    out.append(rule("-"))
    return "\n".join(out)
