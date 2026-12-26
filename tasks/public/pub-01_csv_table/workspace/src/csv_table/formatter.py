"""Starter CSV table formatter (handles simple single-line ASCII CSV only)."""

from __future__ import annotations


def display_width(text: str) -> int:
    """Return terminal display width of text."""
    return len(text)


def format_csv_table(
    csv_text: str,
    *,
    delimiter: str = ",",
    max_col_width: int | None = None,
    align_numbers: bool = False,
) -> str:
    """Format CSV text as an ASCII bordered table.

    Header row is separated from body rows by a `=` rule.
    Empty input returns an empty string.
    """
    lines = [line for line in csv_text.splitlines() if line.strip()]
    if not lines:
        return ""
    rows = [line.split(delimiter) for line in lines]
    widths = [max(len(row[i]) for row in rows) for i in range(len(rows[0]))]

    def rule(ch: str) -> str:
        return "+" + "+".join(ch * (w + 2) for w in widths) + "+"

    def render_row(row: list[str]) -> str:
        cells = [f" {cell.ljust(w)} " for cell, w in zip(row, widths)]
        return "|" + "|".join(cells) + "|"

    out = [rule("-"), render_row(rows[0])]
    if len(rows) > 1:
        out.append(rule("="))
        for row in rows[1:]:
            out.append(render_row(row))
    out.append(rule("-"))
    return "\n".join(out)
