import json
from pathlib import Path
import unittest

from followup.replay import summarize


class ComparisonTests(unittest.TestCase):
    def test_published_comparisons(self):
        for name, count, ratio in (("CourseState", 4, 0.8304), ("RunbookState", 2, 1.2695)):
            rows = list(map(json.loads, Path(__file__).with_name(name + ".jsonl").read_text().splitlines()))
            self.assertEqual(summarize(name, rows), ([count, count], [2, 2], ratio))
            with self.assertRaisesRegex(ValueError, "duplicate"):
                summarize(name, rows[:-1] + [rows[0]])
            with self.assertRaisesRegex(ValueError, "Incomplete"):
                summarize(name, rows[:-1])
            with self.assertRaisesRegex(ValueError, "Invalid count"):
                summarize(name, [dict(rows[0], tokens=0)] + rows[1:])
