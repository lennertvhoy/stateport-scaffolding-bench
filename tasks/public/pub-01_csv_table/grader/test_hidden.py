import subprocess
import sys

import pytest

from csv_table import display_width, format_csv_table


def test_quoted_commas_and_escaped_quotes():
    data = 'name,quote\n"Lovelace, Ada","She said ""hello, world"""\n'
    out = format_csv_table(data)
    lines = out.splitlines()
    assert lines[0] == "+---------------+-------------------------+"
    assert lines[1] == "| name          | quote                   |"
    assert lines[2] == "+===============+=========================+"
    assert lines[3] == '| Lovelace, Ada | She said "hello, world" |'
    assert lines[4] == "+---------------+-------------------------+"


def test_embedded_newlines_in_quoted_cells():
    data = 'id,notes,tag\n1,"line one\nline two",ok\n2,"a\r\nb\r\nc",done\n'
    out = format_csv_table(data)
    expected = "\n".join(
        [
            "+----+----------+------+",
            "| id | notes    | tag  |",
            "+====+==========+======+",
            "| 1  | line one | ok   |",
            "|    | line two |      |",
            "| 2  | a        | done |",
            "|    | b        |      |",
            "|    | c        |      |",
            "+----+----------+------+",
        ]
    )
    assert out == expected


def test_unicode_wide_and_combining_width():
    assert display_width("Tokyo") == 5
    assert display_width("東京") == 4
    assert display_width("e\u0301") == 1  # combining acute accent

    data = "city,label\n東京,cafe\u0301\nGent,tea\n"
    out = format_csv_table(data)
    lines = out.splitlines()
    # Every physical line must have identical visual display width.
    visual_widths = {display_width(line) for line in lines}
    assert len(visual_widths) == 1
    assert "| 東京 | cafe\u0301  |" in lines
    assert "| Gent | tea   |" in lines


def test_max_col_width_truncation_with_cjk():
    data = "item,desc\n1,東京タワー\n2,abcdefghi\n"
    out = format_csv_table(data, max_col_width=5)
    lines = out.splitlines()
    # "東京" is width 4 + "…" is width 1 -> total 5 (cannot fit 3rd CJK char).
    assert "| 1    | 東京… |" in lines
    assert "| 2    | abcd… |" in lines
    assert len({display_width(line) for line in lines}) == 1


def test_max_col_width_one_and_validation():
    out = format_csv_table("a\nhello\n", max_col_width=1)
    assert "| … |" in out.splitlines()

    with pytest.raises(ValueError):
        format_csv_table("a\n1\n", max_col_width=0)
    with pytest.raises(ValueError):
        format_csv_table("a\n1\n", max_col_width=-3)
    with pytest.raises(ValueError):
        format_csv_table("a\n1\n", delimiter="::")


def test_ragged_rows_and_header_only_and_empty():
    assert format_csv_table("") == ""
    assert format_csv_table("   \n\n") == ""

    header_only = format_csv_table("x,y\n")
    assert header_only == "+---+---+\n| x | y |\n+---+---+"

    ragged = format_csv_table("a,b\n1,2,3\n4\n")
    lines = ragged.splitlines()
    assert lines[1] == "| a | b |   |"
    assert lines[3] == "| 1 | 2 | 3 |"
    assert lines[4] == "| 4 |   |   |"


def test_align_numbers_and_non_finite():
    data = "item,qty,score,note\napple,2,-3.5,nan\npear,100,12.25,1\nplum,,0,2\n"
    out = format_csv_table(data, align_numbers=True)
    lines = out.splitlines()
    # Header stays left-aligned; qty & score right-aligned; note has 'nan' so left-aligned.
    assert lines[1] == "| item  | qty | score | note |"
    assert lines[3] == "| apple |   2 |  -3.5 | nan  |"
    assert lines[4] == "| pear  | 100 | 12.25 | 1    |"
    assert lines[5] == "| plum  |     |     0 | 2    |"


def test_cli_stdin_and_error_exit():
    csv_in = 'k;v\n"a;b";10\n'
    proc = subprocess.run(
        [sys.executable, "-m", "csv_table", "--delimiter", ";", "--align-numbers"],
        input=csv_in,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0
    assert "| a;b | 10 |" in proc.stdout

    bad = subprocess.run(
        [sys.executable, "-m", "csv_table", "--max-width", "0"],
        input="a\n1\n",
        capture_output=True,
        text=True,
        check=False,
    )
    assert bad.returncode != 0
    assert bad.stderr.strip() != ""
