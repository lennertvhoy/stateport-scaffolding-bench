# Do repository instructions help coding agents?

This benchmark lets developers compare how often coding agents pass visible tests and then fail independent checks. It covers **ProjectState**, a template for managing software projects, and **StudyState**, a template for scheduling study and review. StatePort is the local application that ran the original trials in isolated workspaces.

**Reproduce the analysis on Linux or macOS** with Git and Python 3.11 or later, including `venv` and `pip`. Once you install NumPy and Matplotlib, the analysis runs offline on a CPU. It needs no model account, graphics card, browser or StatePort installation. It uses recorded measurements from 316 trials. It does not rerun the agents or regrade their work.

## Reproduce the results

```bash
git clone https://github.com/lennertvhoy/stateport-scaffolding-bench.git
cd stateport-scaffolding-bench
python3 -m venv .venv
.venv/bin/python -m pip install numpy matplotlib
.venv/bin/python scripts/reproduce.py
```

Open `results/reproduced/analysis/summary_report.md` for the main tables. The same directory contains machine-readable results and six charts in PNG and SVG formats. Under `results/reproduced/` you also get

- `scorecards/gut_feelings_report_en.md` and `scorecards/gut_feelings_report_nl.md`, which evaluate ten claims in English and Dutch, plus the seventh chart in PNG and SVG
- `ps_ab.md` and `ss_ab.md`, which compare the original templates with shorter versions
- `c2_sign_flip.json`, which gives an exact sensitivity check for the four-task comparison below.

The script checks the [published measurements](measurements/) before it runs. Read the [field note](https://lennertvhoy.github.io/field-notes/harness-benchmark/), [Dutch summary](https://lennertvhoy.github.io/harness-benchmark/) or [technical paper](https://lennertvhoy.github.io/StatePort-Site/papers/stateport-empirical-benchmark-v1.0.html).

The [follow-up comparisons](followup/README.md) use different templates and a [separate replay script](followup/replay.py). Their runs are excluded from the 316 above.

## What the trials showed

The main analysis covers **298 trials**. Seven cloud models ran 146 interactive tasks. Four local model variants with about seven billion parameters ran 96 repair tasks. Another 56 trials tested behavior such as leaving correct files untouched or refusing conflicting instructions. The cloud and local workflows differed, so the reports keep them separate.

- **Visible tests missed failures.** Of 138 valid cloud runs, 36 (26.1%) passed the visible tests and failed hidden checks. The split was 5 of 104 on ProjectState and 31 of 34 on StudyState. Eight cloud runs did not complete successfully.
- **One hidden rule was missing from the prompt.** On the [assessment task](tasks/studystate/ss-02_assessment_guard/task.json), 15 of 18 completed cloud runs failed because the code did not raise the expected error for a repeated attempt identifier. The [grader checks future dates first](tasks/studystate/ss-02_assessment_guard/grader/test_hidden.py#L285-L299). All 15 reached the duplicate check at line 298.
- **The estimate for longer instructions depends on the statistical test.** On ProjectState, switching from a bare repository to lengthy instructions changed hidden scores by 2.29 percentage points less for the lower capability group than for the frontier group. Across 20 matched comparisons on four tasks, the 95% bootstrap interval was −3.60 to −0.56 points, with Holm-adjusted p = 0.0344. Flipping the sign of each task’s contribution in all 16 possible combinations gives a two-sided p = 0.25 (the simulation estimate was 0.2477). With so few tasks, treat this finding as tentative.
- **Local repairs rarely completed.** One of 96 runs completed and passed visible tests. None passed the hidden checks. In 65 runs the agent cycled between two states, and 40 reached an output limit.
- **Equal scores can hide different failures.** In one of 219 equal-score comparisons, both versions passed 11 of 12 checks but failed different cases. In a separate proof task, two proof checkers accepted all eight submissions and rejected three deliberately faulty controls.

## Trace one failure back to the prompt

Start with [line 2 of the saved study runs](measurements/ss_conv.jsonl#L2). From the repository root, print just the fields you need.

```bash
.venv/bin/python - <<'PY'
import json
from pathlib import Path

row = json.loads(Path("measurements/ss_conv.jsonl").read_text().splitlines()[1])
print(row["task_id"], row["valid_completed"], row["visible_pass"])
print(row["hidden_passed"], "of", row["hidden_total"])
for name, outcome in row["hidden_case_outcomes"].items():
    if outcome == "fail":
        print(name, row["assessment_failure_line"])
PY
```

1. This assessment run finished, passed the visible tests and passed 11 of 12 hidden checks. The failed test name mentions future attempts. [Line 287](tasks/studystate/ss-02_assessment_guard/grader/test_hidden.py#L282-L299) already checked those. Follow the saved line number, **298**, to the second use of `a1`. The test expected `ValidationError` when the same attempt identifier came back with a different score.
2. The [cloud runner](scripts/run_phase2_matrix.py#L682-L694) used [`prompt_raw`](tasks/studystate/ss-02_assessment_guard/task.json#L6). Search that field for `option_id` and `attempt_id`. Which one had to be unique?
3. Try writing the missing rule. For example, “If an attempt identifier has already been recorded, raise `ValidationError` and keep the original score.” Testing that change requires new runs. The saved results cannot tell you how agents would respond.

## Reading the local charts

Figure 4 uses 64 project runs. Only one finished, passing one of six hidden checks. Figure 5 adds 32 study runs to the local group. On the left, **1/1** means the only completed local run with a visible pass failed hidden checks. Three configurations had no such visible pass, so their rates are unavailable. The right panel includes unfinished runs. Rows 4–6 of the separate scorecard count unfinished runs as zero for scores and passes. Its precision comparison uses matched runs at each setting, even when none finished at that setting.

## Comparing shorter templates

The other **18 trials** used a single cloud model, `gemini-4-neon-high`. Each task had three runs with a bare repository, the original template and a shorter template that kept the executable checks. The [scoring method](docs/TEMPLATE_VALUE_OPTIMIZATION.md) combines correctness, template size, waiting time and other measures into a loss score. Lower is better.

| Template | Matched pairs | Original loss | Shorter loss | Change on the held-out task |
| --- | ---: | ---: | ---: | ---: |
| ProjectState | 4 | 0.0444 | 0.0254 | −0.0342 |
| StudyState | 2 | 0.4364 | 0.3203 | −0.1128 |

The score favored both shorter templates. Hidden correctness stayed the same within each comparison. With only one held-out pair per template, these results say little about other models, tasks or projects spanning weeks.

## Check the benchmark code

From the same checkout, run the optional tests and verify the included task baselines, reference solutions and tamper checks.

```bash
.venv/bin/python -m pip install pytest
.venv/bin/python -m pytest -q tests/
.venv/bin/python scripts/verify_tasks.py
```

The [tasks](tasks/) contain Python examples. The [grader](scripts/grade_workspace.py) copies workspaces to a temporary directory and checks for changes to protected files. It executes code without operating system isolation. Use an isolated environment for untrusted submissions. The original live experiments used a [browser runner](runner/) and [recording proxy](proxy/).
