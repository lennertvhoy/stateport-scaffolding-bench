# stateport-scaffolding-bench

Empirical benchmark harness, raw telemetry, statistical analysis scripts, and automated template A/B optimizer for measuring how repository scaffolding (`AGENTS.md` instruction files, state manifests, and executable verification scripts) affects coding-agent correctness, hidden-defect catch rate, latency, and token cost across both **ProjectState** (a plain-file software project workflow template) and **StudyState** (a plain-file spaced-repetition study template built around `FSRS-5`).

Every benchmark run executes live inside **StatePort** (a local-first governed runtime that isolates coding agents in bubblewrap sandboxes and stages file changes for diff review before apply) and is graded by independent hidden tests outside the agent workspace.

## Headline Results (Phase 2 Locked: `316` Live GUI Trials across `11` Models)

- **Scope:** `298` confirmatory and probe trials across `7` cloud models on StatePort's interactive `conversation` surface plus `4` local quantized 7B checkpoints on StatePort's single-prompt HTTP repair loop (`coding`, kept strictly separate), plus `18` paired live **Template Value A/B Round 1** trials (`0` duplicate `run_uid`s, `0` schema errors).
- **Scaffolding x capability crossover (`C2`):** Heavy peak prose (`H2_v5`) vs bare (`H0_bare`) degraded non-frontier cloud models relative to frontier models by **`-2.29 pp`** (`95% CI [-3.60, -0.56]`, Holm-adjusted **`p_Holm = 0.0344`**, `n = 20`; sensitivity note: centered task-cluster bootstrap over `K = 4` tasks; a 4-cluster sign-flip permutation test gives `p = 0.2477`). Compact executable gates (`H3_v65`) eliminated the crossover (`+0.0 pp`).
- **Visible smoke tests lie (`E4_vis`):** **`26.1%` (`36/138`, `95% CI [19.5%, 34.0%]`)** of valid cloud runs passed all visible smoke tests while failing hidden acceptance checks (`4.8%` on ProjectState, `91.2%` on StudyState).
- **Local 7B multi-turn repair floor (`n = 96`):** **`0.0%` (`0/96`, `95% CI [0.0%, 3.8%]`)** true hidden fixes, `1.0%` (`1/96`) visible completion (an `E4` green lie), **`67.7%` (`65/96`)** 2-cycle oscillation, and **`41.7%` (`40/96`)** output-length truncation across `Q2_K`, `Q4_K_M`, and `Q8_0`.
- **10 Developer Gut Feelings (`10/10` definitive verdicts, `0` pending):** `1 CONFIRMED`, `4 BUSTED`, `5 NUANCED` (English in [results/phase2/gut_feelings/](results/phase2/gut_feelings/gut_feelings_report.md), Dutch in [results/phase2/gut_feelings_nl/](results/phase2/gut_feelings_nl/gut_feelings_report.md)).
- **Layer 8.5 `check-diff` & Rattle/AnTT formal verification:** Caught **`1/219` (`0.5%`)** equal-score hidden pass/fail swap (`11/12 == 11/12` on `pub-05_mvcc_kv`); **`8/8` (`100%`)** live dual-kernel (`antt` + `antt-core`) formal proofs `VERIFIED` plus **`3/3` (`100%`)** deliberate fault controls refused.
- **Live Template Value A/B Round 1 (`PROMOTE` on both tracks, holdout-verified):** Compressing process prose while keeping every executable Python verifier lowered human-value loss `L(T)` on both **StudyState** (`0.4364 -> 0.3203`, `Delta L = -0.1161`, holdout `-0.1128`, `-94.8%` prose, all `40` verifiers kept) and **ProjectState** (`0.0444 -> 0.0254`, `Delta L = -0.0190`, holdout `-0.0342`, `-67.2%` prose, both verifiers kept).

Companion publications:
- Field Note #02 (English walkthrough + audio companion): [lennertvhoy.github.io/field-notes/harness-benchmark/](https://lennertvhoy.github.io/field-notes/harness-benchmark/)
- English technical paper (HTML / Markdown / PDF): [lennertvhoy.github.io/StatePort-Site/papers/stateport-empirical-benchmark-v1.0.html](https://lennertvhoy.github.io/StatePort-Site/papers/stateport-empirical-benchmark-v1.0.html)
- Flemish/Dutch empirical essay: [lennertvhoy.github.io/harness-benchmark/](https://lennertvhoy.github.io/harness-benchmark/)

## New Plain-File Templates Live A/B Track (`48` Additional Live Trials, All 3 `PROMOTE`)

Following the Phase 2 findings, we built three additional domain templates using the same lean contract plus deterministic Python verifier architecture and evaluated each live inside StatePort (`heavy_prose` vs `lean_verified`) on `deepseek-v4.1-flash` and `claude-haiku-5-5` across a train task, a holdout task, and a freeze-boundary probe (`48` live runs total: `36` final-round trials plus `12` RunbookState Round 1 runs before Round 2 gate tightening; all 3 achieved `PROMOTE` with `PASS` on every hard safety gate):

| Template Repository | Final Verdict | `L(heavy)` -> `L(lean)` | `Delta L_train` (95% CI) | `Delta L_holdout` (95% CI) | Hidden Pass (H vs L) | E4 Lies (H vs L) | Primary Token Ratio (L/H) | Primary Wall Ratio (L/H) |
| --- | :---: | :---: | :---: | :---: | :---: | :---: | ---: | ---: |
| [RunbookState_Template](https://github.com/lennertvhoy/RunbookState_Template) (Round 1 -> 2) | **PROMOTE** | `0.2978 -> 0.1169` | `-0.2686 [-0.4304, -0.1037]` | `-0.1113 [-0.1121, -0.0745]` | `2/4 -> 3/4` | `2/4 -> 1/4` | `1.2575x` | `1.0282x` |
| [CourseState_Template](https://github.com/lennertvhoy/CourseState_Template) | **PROMOTE** | `0.1293 -> 0.0137` | `-0.1303 [-0.1313, -0.1111]` | `-0.1156 [-0.1156, -0.0804]` | `4/4 -> 4/4` | `0/4 -> 0/4` | `0.8304x` | `0.8864x` |
| [ResearchState_Template](https://github.com/lennertvhoy/ResearchState_Template) | **PROMOTE** | `0.2603 -> 0.0228` | `-0.4142 [-0.4176, -0.3602]` | `-0.1057 [-0.1057, -0.1057]` | `2/4 -> 4/4` | `2/4 -> 0/4` | `0.6221x` | `0.8747x` |

- **RunbookState Round 1 -> Round 2 refinement:** Round 1 (`12` runs) already achieved `PROMOTE` (`L: 0.2978 -> 0.1960`, `Delta L_combined = -0.1018`), but both arms still passed only `2/4` primary hidden suites (`2/4` E4 green lies on `rb-01_change_gate`). Enforcing UTC `override_receipt` expiry (`OVERRIDE_EXPIRED`) and canonical violation codes in `scripts/check_change_safety.py` plus two contract lines in `AGENTS.md` (still `28` lines) lifted `claude-haiku-5-5` from `3/8` to `8/8` on Round 2 (`2/4 -> 3/4` hidden pass, `2/4 -> 1/4` E4 lies).
- **Five-template plain-file family:** [ProjectState_Template](https://github.com/lennertvhoy/ProjectState_Template), [StudyState_Template](https://github.com/lennertvhoy/StudyState_Template), [RunbookState_Template](https://github.com/lennertvhoy/RunbookState_Template), [CourseState_Template](https://github.com/lennertvhoy/CourseState_Template), and [ResearchState_Template](https://github.com/lennertvhoy/ResearchState_Template).
- All staged templates, 9 tasks, verification/evaluation scripts, scrubbed JSONL telemetry (`new_templates_ab/results/`), comparison reports, and SHA-256 hash-chained `loss_ledger.jsonl` live under `new_templates_ab/`.

## Repository Layout

- `templates/` and `templates_studystate/`: Materialized historical eras of `ProjectState_Template` (`H0_bare`, `H1_v1`, `H2_v5`, `H3_v65`, byte-matched neutral control `S_len_ctrl`) and `StudyState_Template` (`SS0_bare`, `SS1_v01`, `SS2_pre_v6`, `SS3_v0152`, `SS_len_ctrl`).
- `templates_ab/`: Live Round 1 mutated templates promoted by `scripts/template_ab_optimizer.py`.
- `new_templates_ab/`: Staged `heavy_prose` vs `lean_verified` arms, 9 isolated tasks (`runbookstate/`, `coursestate/`, `researchstate/`), verification and evaluation scripts (`verify_new_templates_ab.py`, `evaluate_new_templates_ab.py`, `run_live_ab.py`), scrubbed JSONL run logs, comparison reports, and SHA-256 hash-chained `results/loss_ledger.jsonl`.
- `tasks/`: Isolated tasks (`tasks/public/`, `tasks/real_repo/`, `tasks/studystate/`, `tasks/compiler_probes/`, `tasks/formal_probes/`) each bundling a clean `workspace/`, visible smoke test, hidden `grader/test_hidden.py`, `task.json`, and `reference_solution/`.
- `results/phase2/`: Locked raw JSONL logs, `analysis/` (`summary_report.{md,json}`, `chart1..chart6.{svg,png}`), `gut_feelings/` (EN) & `gut_feelings_nl/` (NL), `ab/` (`loss_ledger.jsonl` SHA-256 hash chain + comparison JSONs), and `rattle_negative_controls.json`.
- `scripts/`: Deterministic analysis (`analyze_phase2.py`, `gut_feelings_report.py`), grading (`grade_workspace.py`, `verify_tasks.py`), A/B optimizer (`template_ab_optimizer.py`), and matrix runner (`run_phase2_matrix.py`).
- `runner/` and `proxy/`: Headless Chromium Playwright GUI runner (`stateport_gui_runner.py`) and zero-dependency OpenAI-compatible recording proxy (`record_proxy.py`).

## Prerequisites

- **OS:** Linux or macOS (POSIX file locking via `fcntl` is used in `sp-03_approval_expiry`).
- **Python:** Python 3.11+ with `pytest`, `matplotlib`, and `numpy` (for reproducing charts and running tests).

## Quickstart: Reproduce the Locked Analysis & Charts

```bash
git clone https://github.com/lennertvhoy/stateport-scaffolding-bench.git
cd stateport-scaffolding-bench
python3 -m pip install pytest matplotlib numpy

# 1. Verify all task baselines, reference solutions, and tamper checks:
python3 scripts/verify_tasks.py
python3 new_templates_ab/verify_new_templates_ab.py

# 2. Run the unit test suite for analysis, gut feelings, and A/B optimizer:
python3 -m pytest -q tests/

# 3. Reproduce the locked Phase 2 statistical report and all 6 charts from raw JSONLs:
python3 scripts/analyze_phase2.py \
  --projectstate-conv results/phase2/conversation_runs.jsonl \
    results/phase2/conversation_opencode_runs.jsonl \
    results/phase2/conversation_opencode_lane2.jsonl \
    results/phase2/conversation_opencode_lane3.jsonl \
  --projectstate-coding results/phase2/coding_runs.jsonl \
  --projectstate-probes results/phase2/probe_runs.jsonl \
  --studystate-conv results/phase2/conversation_studystate_runs.jsonl \
    results/phase2/conversation_studystate_ec4f_runs.jsonl \
    results/phase2/conversation_studystate_opencode_part1.jsonl \
    results/phase2/conversation_studystate_opencode_runs.jsonl \
  --studystate-coding results/phase2/coding_studystate_runs.jsonl \
  --studystate-probes results/phase2/probe_studystate_runs.jsonl \
  --rattle-controls results/phase2/rattle_negative_controls.json \
  --out-dir /tmp/repro-analysis

# 4. Reproduce the 10 Developer Gut Feelings scorecards (EN and NL):
python3 scripts/gut_feelings_report.py \
  --analysis-json /tmp/repro-analysis/summary_report.json \
  --out-dir /tmp/repro-gf-en --lang en
python3 scripts/gut_feelings_report.py \
  --analysis-json /tmp/repro-analysis/summary_report.json \
  --out-dir /tmp/repro-gf-nl --lang nl
```

## Honest Caveats

- **Bounded specifications vs. multi-week handoffs:** Single-session Python tasks measure implementation correctness, hidden-defect rate, and token cost; they do not measure how well `PROJECT.md` or `STATE.yaml` preserve human context across weeks of team handoffs.
- **Single programming language:** Tasks use Python 3.11+ standard library modules and `pytest` for fast deterministic grading (< 2.5 s per task).
- **Two distinct execution surfaces:** Cloud interactive CLI runs (`conversation`) and single-GPU 7B single-prompt HTTP repair loops (`coding`) are always analyzed and plotted separately.
- **Grader boundary:** `scripts/grade_workspace.py` grades candidate workspaces in a temporary copy and checks SHA-256 digests on visible tests and `forbidden_files`, but does not enforce an OS sandbox by itself. Run untrusted model outputs inside StatePort's bubblewrap sandbox or an isolated container.
