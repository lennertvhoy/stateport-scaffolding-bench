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
- English technical paper (HTML / Markdown / PDF): [lennertvhoy.github.io/StatePort-Site/papers/stateport-empirical-benchmark-v1.0.html](https://lennertvhoy.github.io/StatePort-Site/papers/stateport-empirical-benchmark-v1.0.html)
- Flemish/Dutch empirical essay: [lennertvhoy.github.io/harness-benchmark/](https://lennertvhoy.github.io/harness-benchmark/)

## Repository Layout

- `templates/` and `templates_studystate/`: Materialized historical eras of `ProjectState_Template` (`H0_bare`, `H1_v1`, `H2_v5`, `H3_v65`, byte-matched neutral control `S_len_ctrl`) and `StudyState_Template` (`SS0_bare`, `SS1_v01`, `SS2_pre_v6`, `SS3_v0152`, `SS_len_ctrl`).
- `templates_ab/`: Live Round 1 mutated templates promoted by `scripts/template_ab_optimizer.py`.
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
