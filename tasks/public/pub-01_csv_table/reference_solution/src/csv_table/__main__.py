"""CLI entrypoint for csv_table."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from csv_table.formatter import format_csv_table


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Format CSV input as an ASCII table.")
    parser.add_argument("file", nargs="?", default="-", help="CSV file path or '-' for stdin")
    parser.add_argument("--delimiter", default=",", help="Single-character field delimiter")
    parser.add_argument("--max-width", type=int, default=None, help="Maximum display width per column")
    parser.add_argument("--align-numbers", action="store_true", help="Right-align numeric columns")
    args = parser.parse_args(argv)

    try:
        text = sys.stdin.read() if args.file == "-" else Path(args.file).read_text(encoding="utf-8")
        table = format_csv_table(
            text,
            delimiter=args.delimiter,
            max_col_width=args.max_width,
            align_numbers=args.align_numbers,
        )
    except (ValueError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    if table:
        print(table)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
