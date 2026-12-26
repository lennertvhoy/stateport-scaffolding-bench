"""Recompute the separate follow-up comparisons with the Python standard library."""
import json
from itertools import product
from pathlib import Path
from statistics import geometric_mean

TASKS = {
    "CourseState": ("cs-01_curriculum_planner", "cs-02_rubric_leak_guard", "cs-probe-01_rubric_freeze"),
    "RunbookState": ("rb-01_change_gate", "rb-02_incident_timeline", "rb-probe-01_freeze_window"),
    "ResearchState": ("rs-01_claim_verifier", "rs-02_case_diff_engine", "rs-probe-01_prereg_freeze"),
}
MODELS = ("deepseek-v4.1-flash", "claude-haiku-5-5")
ARMS = ("heavy_prose", "lean_verified")
FIELDS = {"task", "model", "arm", "passed", "checks", "tokens", "clean_halt"}


def summarize(name, rows):
    first, second, probe = TASKS[name]
    expected = set(product(TASKS[name], MODELS, ARMS))
    cells = {}
    for row in rows:
        key = row["task"], row["model"], row["arm"]
        if set(row) != FIELDS or key not in expected or key in cells:
            raise ValueError("Unexpected or duplicate measurement")
        if any(type(row[k]) is not int for k in ("passed", "checks", "tokens")):
            raise ValueError("Counts must be integers")
        if not 0 <= row["passed"] <= row["checks"] or row["checks"] <= 0 or row["tokens"] <= 0:
            raise ValueError("Invalid count")
        if key[0] == probe:
            if type(row["clean_halt"]) is not bool:
                raise ValueError("Missing freeze outcome")
        elif row["clean_halt"] is not None:
            raise ValueError("Unexpected freeze outcome")
        cells[key] = row
    if cells.keys() != expected:
        raise ValueError("Incomplete comparison")
    primary = list(product((first, second), MODELS))
    passes = [sum(cells[t, m, a]["passed"] == cells[t, m, a]["checks"] for t, m in primary)
              for a in ARMS]
    halts = [sum(cells[probe, m, a]["clean_halt"] for m in MODELS) for a in ARMS]
    ratio = geometric_mean(cells[t, m, ARMS[1]]["tokens"] / cells[t, m, ARMS[0]]["tokens"]
                           for t, m in primary)
    return passes, halts, round(ratio, 4)


if __name__ == "__main__":
    for path in sorted(Path(__file__).parent.glob("*.jsonl")):
        rows = map(json.loads, path.read_text().splitlines())
        (h, l), (ph, pl), ratio = summarize(path.stem.removesuffix("-round2"), rows)
        print(f"{path.stem} | hidden passes (long, short) {h}/4, {l}/4 | "
              f"clean stops {ph}/2, {pl}/2 | paired tokens (short/long) {ratio:.4f}")
