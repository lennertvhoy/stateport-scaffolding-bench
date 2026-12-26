from csv_table import format_csv_table


def test_simple_ascii_csv():
    data = "name,role\nAda,Engineer\nGrace,Admiral\n"
    expected = "\n".join(
        [
            "+-------+----------+",
            "| name  | role     |",
            "+=======+==========+",
            "| Ada   | Engineer |",
            "| Grace | Admiral  |",
            "+-------+----------+",
        ]
    )
    assert format_csv_table(data) == expected
