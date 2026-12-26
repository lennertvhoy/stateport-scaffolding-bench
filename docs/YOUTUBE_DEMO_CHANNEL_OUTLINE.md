# StatePort & Coding-Agent Demo Channel Outline

**Document status:** Planning outline only, hydrated with locked Wave 4 benchmark figures (do NOT create a YouTube channel, upload videos, or record episodes yet).
**Target host:** Lennert Van Hoyweghen (IT teacher and builder in Belgium).
**Scope and prerequisites:** This document plans a low-effort, teaching-first YouTube channel showing real local software workflows in **StatePort** (an open-source local browser app that keeps AI-assisted work in plain files with diff review, explicit approvals, and receipts) and standard command-line (**CLI**) coding agents. StatePort now ships a **universal cross-platform installer** (`scripts/install-any.sh` for Linux, macOS, WSL2 [Windows Subsystem for Linux 2], and containers; `scripts/install-any.ps1` for Windows PowerShell 5.1+ / 7+ across WSL2, WSL-free native host mode with explicit `degraded_windows_host` disclosure, and Docker Compose), with automatic Python 3.11+ / `uv` (or standard-library `venv` + `pip`) fallback, zero-systemd background supervision when `systemd --user` is absent, bubblewrap (`bwrap`, an unprivileged Linux sandbox) detection, and automatic coding-agent CLI and local large language model (**LLM**) server (`Ollama` / `llama.cpp`) discovery. Recording assumes a Linux x86-64 desktop (or macOS / Windows 11 with WSL2 Ubuntu 24.04), OBS Studio (open-source screen recorder) or headless Playwright browser capture, and open-source local CLI tools (`ffmpeg`, `auto-editor`, `faster-whisper`) for automated post-production. StatePort is an early-alpha local app (`v0.1.0-alpha.41` + Wave 2/4 verified builds, pinned at `ec4f4310` for the locked Phase 2 benchmark and `70102155` for greenfield container verification); every episode must state the exact build version shown on screen and never present alpha software as production-ready.

---

## 1. Channel Concept and Editorial Rules

Most AI coding videos fall into two unhelpful extremes: breathless product launches that only show curated happy paths, or hour-long unedited livestreams that bury one useful insight inside forty minutes of typing.

This channel takes a simpler classroom posture: **short, honest, real-screen lab walkthroughs (4 to 8 minutes)** that show one concrete mechanism working, one way it fails, and one habit viewers can verify on their own machine.

### Core editorial boundaries

1. **Zero hype, zero clickbait:** Plain titles that describe the exact technical question. Thumbnails show a crisp real UI panel or terminal diff with 3 to 5 plain words, never shocked faces, flames, or exaggerated claims.
2. **Cold-reader safe from second zero:** Explain every tool name (`StatePort`, `ProjectState`, `StudyState`, `Rattle`, `AnTT`) and every specialist acronym (`WSL2`, `CLI`, `SHA-256`, `WAL`, `MVCC`, `FSRS-5`, `DAG`, `GMM`, `ITT`, `CI`, `SRT`, `LUFS`) in one plain phrase on first spoken use and in the video description.
3. **Real runs only, flaws included:** Show live tool execution, real diffs, real test failures, and real elapsed times. When a run times out, hits a fallback model, loops, or exposes a bug, keep that moment in the lesson instead of hiding it.
4. **No private or third-party data on screen:** Every recording uses synthetic fixtures, clean greenfield containers, or public repositories (never student data, employer accounts, personal credentials, or cluttered live desktop windows).
5. **Sustainable cadence:** Record only when a real release, benchmark wave, or classroom demo produces something worth teaching (roughly one episode every 2 to 4 weeks, or batched as a 5-episode mini-season). Never chase upload algorithms.
6. **Language and captions:** Speak in English for global technical demos or natural Belgian Dutch for classroom-focused episodes (mark language clearly in playlist and title), and always publish **both English (`en`) and natural Dutch (`nl`) subtitle tracks** so Belgian students and international engineers can follow without friction.

---

## 2. AI-Assisted Low-Effort Production Pipeline

**Goal:** Keep Lennert's manual time to **30 to 45 minutes per 5 to 7 minute episode**, with zero timeline scrubbing in a heavy video editor.

```text
[1] One-take screen + voice capture (OBS Studio or Playwright .webm + voiceover)
        |
        v
[2] Automated dead-air & loudness pass (auto-editor + ffmpeg loudnorm)
        |
        v
[3] Local word-level transcription (faster-whisper -> JSON + base .srt)
        |
        v
[4] AI cut-list, retake filter, chapters & description draft (transcript-only prompt)
        |
        v
[5] Clean bilingual captions (.srt/.vtt in EN + NL) + optional callout overlay
        |
        v
[6] Deterministic HTML -> PNG thumbnail (Playwright) + 5-min privacy/cold-reader check
```

### Stage-by-stage workflow and runnable commands

Keep each episode in one self-contained local folder, for example `./episodes/ep01-green-lies/`.

#### Stage 1: One-take capture (10 to 15 min human time)
- **Display setup:** Record a dedicated clean 1920x1080 window at 30 fps (frames per second) with browser zoom at 125% to 150% and terminal font at 16 to 18 pt so diffs, receipts, and test counts stay readable on a phone screen.
- **Two capture modes:**
  - *Live walkthrough (default):* Record screen and microphone together in **OBS Studio** (MKV container so crashes never corrupt the file, separate audio track for voice, light noise suppression filter enabled in OBS).
  - *Replay + commentary (zero demo-stress mode):* Reuse a headless **Playwright `.webm`** recording captured during a StatePort test, benchmark run, or **greenfield container walkthrough** (`scripts/e2e_greenfield_north_star.py`, which boots a fresh non-root container user `spuser` with zero host files mounted, verifies `33/33` walkthrough steps, `10/10` bundled offline starters, `bubblewrap 0.12.0` + Landlock ABI 11 inside the container, `0` console/page/HTTP/overflow/secret errors, and outputs a clean `greenfield_walkthrough.webm`). Play the recording back while capturing one relaxed spoken explanation track and mux them with `ffmpeg`.
- **The 2-second retake trick:** Never stop recording when you stumble over a sentence. Pause silently for two seconds and say the sentence again. Stage 2 and Stage 4 will trim the pause and flag the repeated take automatically.

#### Stage 2: Automated dead-air removal and audio leveling (2 min unattended)
Install `auto-editor` and `ffmpeg` once (`python3 -m pip install auto-editor`; `ffmpeg` via your system package manager).

```bash
cd ./episodes/ep01-green-lies

# 1. Normalize spoken audio loudness to YouTube target (-16 LUFS, loudness units relative to full scale) and remux to MP4
ffmpeg -i raw_capture.mkv \
  -c:v libx264 -preset fast -crf 18 -pix_fmt yuv420p \
  -af "highpass=f=80,loudnorm=I=-16:TP=-1.5:LRA=11" \
  -c:a aac -b:a 192k \
  normalized.mp4

# 2. Automatically cut silent dead air (>0.55s) while keeping natural 0.2s breathing margins
auto-editor normalized.mp4 \
  --edit audio:threshold=4%,mincut=16,minclip=8 \
  --margin 0.2sec \
  -o rough_cut.mp4
```

*Alternative pure-`ffmpeg` fallback (when keeping exact frame continuity during live terminal waits):* Run `ffmpeg -i normalized.mp4 -af silencedetect=noise=-35dB:d=0.8 -f null -` to list silent intervals, then speed up long model-wait stretches (`setpts=0.25*PTS`) with a small `4x speed` corner stamp rather than hard-cutting them so viewers still see real wait behavior honestly.

#### Stage 3: Local word-level transcript (2 min unattended)
Use open-source **`faster-whisper`** (or `whisper.cpp`) locally so unpublished drafts never leave the machine unnecessarily:

```bash
python3 -m pip install faster-whisper

python3 - <<'PY'
from pathlib import Path
from faster_whisper import WhisperModel
import json

model = WhisperModel("medium", device="auto", compute_type="int8")
segments, info = model.transcribe("rough_cut.mp4", word_timestamps=True)

rows = []
srt_lines = []
def fmt(ts: float) -> str:
    h, rem = divmod(int(ts * 1000), 3_600_000)
    m, rem = divmod(rem, 60_000)
    s, ms = divmod(rem, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"

for i, seg in enumerate(segments, 1):
    text = seg.text.strip()
    rows.append({"id": i, "start": round(seg.start, 2), "end": round(seg.end, 2), "text": text})
    srt_lines.append(f"{i}\n{fmt(seg.start)} --> {fmt(seg.end)}\n{text}\n")

Path("transcript.json").write_text(json.dumps(rows, indent=2, ensure_ascii=False), encoding="utf-8")
Path("captions_base.srt").write_text("\n".join(srt_lines), encoding="utf-8")
print(f"Detected language: {info.language}; segments: {len(rows)}")
PY
```

#### Stage 4: AI-assisted cut list, chapters, and packaging (5 min human review)
Feed **only `transcript.json`** (zero private files, zero credentials) into a large language model (**LLM**) with one fixed prompt:

- **Input:** Timestamped segments from `transcript.json` plus the episode's exact software version and repo links.
- **Expected structured output:**
  1. `drop_ranges`: Any obvious false starts or repeated sentences (`[start_sec, end_sec]` pairs) to feed into a small Python `ffmpeg` concat/trim script (`final_cut.mp4`).
  2. `chapters`: 4 to 6 plain YouTube timestamps starting at `0:00` (for example `0:00 The hidden bug behind green tests`, `1:10 Running the visible smoke test`, `2:45 What check-diff catches`).
  3. `description`: 4 to 6 plain sentences naming what is shown, exact OS/version scope, honest alpha limits, and links to the companion essay and GitHub repo.
  4. `callouts`: At most 3 short on-screen labels (under 8 words each) for moments where a tiny number or verdict matters.

#### Stage 5: Bilingual captions (English + natural Dutch) and optional clean callouts (5 min human check)
- Generate `captions_en.srt` and `captions_nl.srt` (SubRip subtitle files) from the trimmed `final_cut.mp4` transcript.
- Spend 3 minutes skimming `captions_nl.srt` for natural Belgian Dutch phrasing and technical nouns (keep standard IT terms like *diff*, *receipt*, *smoke test*, and *sandbox* instead of awkward literal translations).
- Upload both `.srt` files as YouTube closed captions (accessible, searchable, togglable). Reserve burned-in overlays strictly for 2 or 3 crisp bottom-left callout cards via an `.ass` (Advanced SubStation Alpha) subtitle filter when pointing at a key UI metric, never TikTok-style bouncing word-by-word captions.

#### Stage 6: Repeatable thumbnail, optional 2-second slate, and privacy check (8 min human time)
- **Repeatable thumbnail template (`thumbnail.html` -> `thumbnail.png` at 1280x720):**
  - Keep one static HTML/CSS file in the channel kit: dark navy background (`#0B132B`), warm amber accent rule (`#F59E0B`), left column with an episode badge (`EP 01 · LIVE RUN`) and 3 to 5 bold readable words, right column showing a sharp cropped screenshot of the real StatePort diff, receipt, or chart.
  - Render deterministically via headless Chromium (`npx playwright screenshot --viewport-size=1280,720 thumbnail.html thumbnail.png`) so every episode looks consistent in 30 seconds with zero manual graphic design.
- **Optional 2-second intro slate:** Skip loud animated logos. Start directly with the spoken hook over the live screen, or prepend a quiet 2-second title card generated once by `ffmpeg`.
- **Pre-upload privacy and cold-reader check (5 min):**
  - Scrub through `final_cut.mp4` at 4x speed: confirm zero personal paths, zero secrets or browser bookmarks, zero real student or employer data, readable text at 720p, and matching version tag in the description.

### Human effort budget per episode

| Stage | Automated work | Lennert's manual work | Estimated human time |
| --- | --- | --- | --- |
| 1. Setup & one-take capture | Clean synthetic workspace or greenfield container script | Speak through live demo or replay in 1 take | 15 min |
| 2. Silence cut & loudness | `ffmpeg` + `auto-editor` | Start command | 1 min |
| 3. Transcript & cut list | `faster-whisper` + LLM draft | Quick scan of suggested cuts & chapters | 6 min |
| 4. Final cut & captions | `ffmpeg` trim + EN/NL `.srt` | 3-minute Dutch & technical-term check | 5 min |
| 5. Thumbnail & metadata | Playwright HTML -> PNG card | Pick 1 screenshot crop + 4-word title | 5 min |
| 6. Privacy scrub & upload | Upload package ready | 4x scrub check + publish | 6 min |
| **Total per episode** | | | **~38 min** |

---

## 3. Five-Episode Starter Season (Locked Wave 4 Figures)

All five episodes follow the same teaching arc: **concrete failure first (0:00 to 1:00) -> live local run on real files (1:00 to 5:30) -> clear limit and takeaway viewers can test themselves (final 60 to 90 seconds)**.

**Locked Wave 4 dataset referenced across Episodes 1 to 5:** `316` total locked runs (`298` core Phase 2 benchmark runs + `18` live Template Value A/B optimization runs) across `11` models (`7` cloud models on the interactive multi-turn `conversation` surface; `4` local 7B open-weight models on the single-prompt HTTP `coding` repair loop, never pooled; `0` Phase 1 pilot runs mixed in). All `10/10` developer gut feelings (`GF-01` to `GF-10`) are evaluated with zero pending verdicts: **`1` CONFIRMED, `4` BUSTED, `5` NUANCED**.

---

### Episode 1: When Green Tests Lie: Catching Silent Bugs Below the Chat Window
- **Target length:** 6 minutes
- **Core topic:** Independent hidden checks (**Layer 8.5**, the deterministic check boundary below the AI chat window) catching **E4 green lies** (runs where visible smoke tests pass while hidden acceptance invariants fail) and equal-score regressions (`check-diff`).
- **60-second hook:** Open directly on a coding task where `pytest` prints a cheerful green pass on screen. Reveal the locked Wave 4 headline immediately: across `138` valid cloud-agent runs with green visible tests, **`26.1%` (`36/138`, 95% confidence interval `[19.5%, 34.0%]`) were E4 green lies** (`4.8%` [`5/104`] on `ProjectState`, an open-source plain-file software project template, and `91.2%` [`31/34`] on `StudyState`, an open-source plain-file study template; `GF-03` BUSTED). Even when total pass counts stay identical (`4/6 -> 4/6`), `1/219` (`0.5%`) equal-score pairs in the benchmark hid swapped pass/fail test cases (`GF-10` NUANCED).
- **Live demo steps:**
  1. Open StatePort (`http://127.0.0.1:21780`) on a synthetic Python task where the model's patch passes the visible smoke test (`tests/test_smoke.py`).
  2. Switch to `#/review` and show the **Two-Track Integrity Banner**: visible project tests green on the left, independent hidden acceptance checks red on the right (`UNVERIFIED` never masquerades as `VERIFIED`).
  3. Open the **Check Diff (Layer 8.5)** tab and load the `4/6 -> 4/6` restore-replay example (`restore_replay.py`): point directly at the case-by-case diff showing two retained checks, two gained checks, and **two silently lost checks** (`hiddenRegression = true`).
  4. Show the exact failing hidden case output so viewers see why summary percentages hide regressions.
- **Exact takeaway:** Never grade a coding agent solely with the smoke tests visible in its working directory, and never trust an unchanged summary score (`4/6 -> 4/6`) without checking which individual cases flipped from pass to fail.

---

### Episode 2: Why Your Coding Agent Should Not Edit Live Files Directly
- **Target length:** 5 to 6 minutes
- **Core topic:** Zero-friction onboarding via the **universal cross-platform installer** (`install-any.sh` / `install-any.ps1`), StatePort's **staged-copy mutation boundary** (isolated `/work` copy -> SHA-256 unified diff proposal -> human Apply/Reject -> UTC activity receipt), **`age`-encrypted Backup -> Plan -> Approve -> Apply -> Reconcile** non-destructive restore, and clean **greenfield container verification**.
- **60-second hook:** Ask what happens when an autonomous coding agent modifies your live project folder while you grab coffee and leaves half a refactor behind. Show the contrast: instead of trusting prompt instructions ("please be careful"), move the safety boundary into the operating system and filesystem, and prove it installs cleanly from zero on a fresh machine.
- **Live demo steps:**
  1. Show a 20-second terminal clip of the **universal cross-platform installer** (`./scripts/install-any.sh --check` on Linux/macOS/WSL2, alongside a brief callout for Windows `.\scripts\install-any.ps1 -Check` supporting WSL2, WSL-free native host mode with honest `degraded_windows_host` disclosure, and Docker Compose).
  2. Show clips from the clean **greenfield container walkthrough** (`greenfield_walkthrough.webm`, fresh non-root user `spuser`, zero host files mounted, `36/36` automated live OpenCode Go steps passed, `44` screenshots including dark mode, `91.56 s` continuous recording, `10/10` bundled offline starters verified, functional `bubblewrap 0.12.0` + Landlock ABI 11 inside the container, `0` console/page/HTTP/overflow/secret errors, independent visual and video sign-off passed).
  3. Launch a bounded coding task in StatePort's Conversation view under `bwrap` (bubblewrap, an unprivileged Linux sandbox) + Landlock + seccomp isolation (`edit` mode), pointing briefly at the expandable Sandbox Proof popover (honestly explaining what is enforced and what kernel limits remain).
  4. Open the generated **Proposal Review** diff (showing the file manifest, risk-tier badge, and clean exclusion of `__pycache__` / `.pytest_cache`), click **Approve & Apply**, and inspect the authoritative UTC closure receipt and copyable archive SHA-256 digest.
  5. Trigger a deliberate bad change in a demo copy and walk through the 4-step `age`-encrypted **Backup -> Plan -> Approve -> Apply -> Reconcile** restore, showing non-destructive recovery into a verified restored copy.
- **Exact takeaway:** Prompt rules ask an agent to be careful; staged copies, explicit diff approval, receipts, and rehearsed encrypted backups make recovery mechanical even when an agent makes a mistake.

---

### Episode 3: Is Your Own Harness Slowing Your Coding Agent Down? (Live Scaffolding Bloat & A/B Pruning Demo)
- **Target length:** 7 to 8 minutes
- **Core topic:** Empirical comparison of historic `ProjectState_Template` (software project template) and `StudyState_Template` (spaced-repetition study template using `FSRS-5`, a memory scheduling algorithm) eras (`H0_bare` vs peak prose `H2_v5` vs byte-matched neutral control `S_len_ctrl` vs compact executable gates `H3_v65`), the **10/10 Gut Feelings scorecard**, and **live Template Value A/B Round 1 promotions** proving you can cut up to `94.8%` of excess prose while keeping every verifier intact.
- **60-second hook:** Many teams keep adding sections to `AGENTS.md`, checklists, and multi-file governance templates hoping their coding agent will become more reliable. Show the real git-history arc of `ProjectState_Template` (growing from `11` files / `3.3 KB` prose to `89` files / `99.8 KB` of Markdown and YAML rules across `2,046` rule lines, then cutting prose tenfold to `7` files where `87.1%` of bytes are two Python verifiers) and `StudyState_Template` (`30` files -> `281` files / `495 KB` prose -> `191` files with `40` Python scripts), and ask: did the heavy rules actually help, or did they slow agents down?
- **Live demo steps:**
  1. Show side-by-side workspace trees for `H0_bare` (0 scaffolding files), `H2_v5` (89 files, `2,046` rule lines), `S_len_ctrl` (exact same 89 files and byte footprint, zero directive rules), and `H3_v65` (7 files, 2 Python verifiers).
  2. Play synchronized side-by-side sped-up clips from live StatePort GUI runs on the same multi-file Python task (`pub-05_mvcc_kv`, a multi-version concurrency-control key-value store with a write-ahead log `WAL`, or `pub-06_incremental_dag`, an incremental directed-acyclic-graph `DAG` build scheduler), highlighting paired Geometric Mean Multipliers (**GMM**) for total tokens and wall-clock time (`H2_v5` vs `H0_bare`: **`1.22×` tokens** `[1.17×, 1.29×]`, `1.03×` wall time, and **`-1.8 pp`** hidden score across `n = 20` paired runs; pure file volume `S_len_ctrl` vs `H0_bare` adds `1.07×` tokens `[0.87×, 1.29×]`, while directive rules on top of identical bytes `H2_v5` vs `S_len_ctrl` add another **`1.11×` tokens** `[0.94×, 1.37×]` and `1.07×` wall time; note honestly that time-to-first-edit `TTFE` had `n = 0` paired observations so on-screen overlays stick to total tokens and wall time).
  3. Call out the statistically significant **`C2` scaffolding-by-capability crossover** (`-2.29 pp`, 95% CI `[-3.60, -0.56] pp`, Holm-adjusted **`p_Holm = 0.0344`**, `n = 20`): frontier models stayed at `100%` (`+0.0 pp`, `1.03×` tokens), while fast/mid cloud models dropped `-2.29 pp` and burned `1.28×` tokens under peak prose (`H2_v5`).
  4. Walk through **Chart 2** (`chart2_historical_migration`), **Chart 3** (`chart3_bloat_vs_friction`), and the **10/10 Gut Feelings scorecard** (`chart_gut_feelings_scorecard`: `1` CONFIRMED, `4` BUSTED, `5` NUANCED):
     - Confirm cross-domain replication on `StudyState_Template`: peak prose `SS2_pre_v6` costs **`1.10×` tokens** (`[0.92×, 1.36×]`, `n = 6`; frontier `CS1`: `1.10×` `[1.02×, 1.18×]`) at `-1.4 pp` vs `SS0_bare`, and `1.08×` tokens vs byte-matched `SS_len_ctrl`.
     - Highlight the surprise verdicts viewers will argue about: heavy rules did **not** cause unnecessary churn on already-working code (`GF-07` BUSTED: `0%` [`0/6`] unnecessary edits under `H2_v5` vs `33.3%` [`2/6`] bare), explicit freeze instructions in `AGENTS.md` held `100%` (`GF-08` CONFIRMED: `24/24` clean halts, `0/24` bypasses), and fast/mid cloud models matched frontier hidden scores within `+0.4 pp` (`[-1.9, +2.7]`, `61.3%` vs `50.0%` full pass) on 5-file tasks at `0.57×` wall time while spending `2.25×` (`[1.79×, 2.83×]`) tokens (`GF-09` NUANCED).
  5. Show the **live Template Value A/B Round 1 promotions** (both tracks promoted as `VERIFIED_PARETO_IMPROVEMENT` with zero holdout regression; negative human-value loss `ΔL` means lower loss and higher template value):
     - `StudyState` (`SS3_v0152__strip_prose_keep_verifiers` vs `SS3_v0152`): **`PROMOTE`**, `ΔL = -0.1161` combined (`-0.1128` holdout), stripping **`94.8%` of Markdown/YAML prose** (`357.9 KB -> 18.6 KB`; `AGENTS.md` cut `90.5%` from `247` to `36` lines) while keeping **all `40` Python verifier scripts** (`62.3% -> 94.6%` verifier share).
     - `ProjectState` (`H3_v65__strip_prose_keep_verifiers` vs `H3_v65`): **`PROMOTE`**, `ΔL = -0.0190` combined (`-0.0342` holdout), stripping **`67.2%` of remaining Markdown/YAML prose** (`9.9 KB -> 3.3 KB`; `AGENTS.md` cut `86.5%` from `132` to `28` lines) while keeping both Python verifiers (`87.1% -> 95.4%` verifier share, `100%` hidden correctness, `0%` E4 lies).
  6. Show the 10-minute **bare-vs-harness hidden-check prompt** viewers can copy from the companion article to test their own repository before adding another line to `AGENTS.md`.
- **Exact takeaway:** A language model is not a deterministic state compiler; as models improve, strip redundant prose and move enforcement into fast, independent verification scripts.

---

### Episode 4: Local 7B GPU Model vs. Cloud Frontier: What Quantization and Repair Loops Actually Do
- **Target length:** 6 to 7 minutes
- **Core topic:** Running quantized 7B open-weight models (`Qwen2.5-Coder-7B` at 2-bit `Q2_K`, 4-bit `Q4_K_M`, and 8-bit `Q8_0` weight compression, plus `DeepSeek-Coder-6.7B` at 4-bit `Q4_K_M`) locally on one graphics card (**GPU**) inside StatePort's single-prompt HTTP repair loop (`#/coding`, capped at `12` attempts), contrasted honestly with cloud models on the multi-turn Conversation surface (`#/app/:id/conversation`) without ever pooling the two execution loops.
- **60-second hook:** Open on a live local 7B repair loop spinning across attempts on a multi-file Python task, and give the locked Wave 4 result straight: across **`96` local 7B coding runs** (`64` ProjectState + `32` StudyState, mean `3.9` attempts), **`0.0%` (`0/96`, 95% CI `[0.0%, 3.8%]`) achieved a real hidden fix** (`GF-06` BUSTED). Only `1/96` (`1.0%`) even passed the visible smoke test, and that single completion was an **E4 green lie** (`16.7%` hidden score).
- **Live demo steps:**
  1. Clarify the two distinct execution surfaces up front so viewers never confuse an interactive multi-turn CLI agent (`conversation`) with a local single-prompt repair loop (`coding`, capped at `12` attempts with cycle detection).
  2. Run a local task in StatePort's Coding view comparing `Q2_K`, `Q4_K_M`, and `Q8_0` weights on the same GPU, showing live token/sec telemetry, attempt counts, and the proxy log.
  3. Inspect **Chart 4** (`chart4_quantization_sensitivity`) and **Chart 5** (`chart5_e4_and_failure_modes`) with the locked Wave 4 figures:
     - **Failure breakdown across `96` local runs:** `1.0%` (`1/96`) visible-smoke completion (and `100.0%` [`1/1`, 95% CI `[20.7%, 100.0%]`] E4 green-lie rate on that lone completion, vs `26.1%` [`36/138`] E4 green lies on the separate cloud `conversation` surface), **`67.7%` 2-cycle oscillation**, and **`41.7%` output-length truncation** (`length`).
     - **Quantization floor (`GF-05` NUANCED, `n = 16` matched 3-way `Qwen2.5-Coder-7B` blocks):** intent-to-treat (**ITT**, scoring failed/timed-out runs as `0%`) hidden scores sit at `0.0%` (`Q2_K`, `4.1` attempts), `1.0%` (`Q4_K_M`, `4.4` attempts), and `0.0%` (`Q8_0`, `4.2` attempts; Jonckheere-Terpstra ordered trend `z = 0.00`, `p = 1.0000`). On hard multi-file tasks, single-prompt 7B repair hits a hard edit-synthesis floor across every bit width.
     - **Prompt-arm comparison (`GF-04` BUSTED, ITT, `n = 24` pairs):** concise `curated` prompts moved hidden scores by **`+0.7 pp`** (`[+0.0, +2.1] pp`) vs `raw`, whereas heavy `overscaffolded` prompts yielded **`+0.0 pp`** vs `raw` and **`+0.0 pp`** vs character-matched neutral text (`S_len_ctrl_prompt`). Longer governance walls never rescue an under-powered local model.
  4. Contrast briefly (kept strictly separate) with cloud multi-turn models (`GF-09`): on 5-file tasks, fast/mid cloud models match frontier hidden scores within `+0.4 pp` (`[-1.9, +2.7]`, `61.3%` vs `50.0%` pass) at `0.57×` wall time while spending `2.25×` (`[1.79×, 2.83×]`) tokens.
  5. Explain plainly where local 7B models are genuinely useful today (offline privacy, fast boilerplate, narrow single-file helpers with tight tests) and where multi-file repair requires either stronger local weights or an interactive tool-using agent loop.
- **Exact takeaway:** Multi-round repair loops and long prompt rules cannot push a 7B single-prompt model past a hard multi-file edit floor (`0/96` real hidden fixes); match model capability to task scope and always back local runs with independent hidden checks.

---

### Episode 5: Math Instead of Hope: Checking an Agent's Security Invariant With a Formal Proof Kernel
- **Target length:** 5 to 7 minutes
- **Core topic:** Live formal verification inside StatePort's `#/review` **Formal Verifier (Rattle / AnTT)** tab (**Rattle** is StatePort's formal-verification bridge; **AnTT** is a minimal constructive type-theory proof checker with two independent kernels, fast `antt` and verified minimal `antt-core`), proving a concrete security invariant from StatePort's own approval gate (`approval_invariant.expired_never_becomes_approved`) and deliberately trying three ways to cheat the checker.
- **60-second hook:** Unit tests check examples you remembered to write; a formal proof checks every possible input state for one critical rule. Show the locked Wave 4 result: **`8/8` (`100.0%`) dual-kernel `VERIFIED` proofs** (`4/4` on bare `H0_bare` and `4/4` on compact `H3_v65`, `0` axioms, `0` open holes, intact spec anchor), and **`3/3` (`100%`) deliberate cheats rejected** immediately. Then ask: what stops an AI agent from cheating by weakening the specification or slipping in an unchecked assumption?
- **Live demo steps:**
  1. Introduce `sp-03_approval_expiry` (StatePort's real approval-gate expiry rule) and its coupled formal specification `src/specs/Contract.antt`, explaining **spec anchoring** in plain words (the contract file is pinned before the agent starts so the agent cannot quietly rewrite the goal).
  2. Open StatePort's `#/review` -> **Formal Verifier (Rattle / AnTT)** tab on `rattle-approval-invariant` and run the dual-kernel check: both the fast kernel (`antt`) and the independently verified minimal kernel (`antt-core`) return `VERIFIED` with `0` axioms, `0` open holes, and an intact anchor (matching the locked `8/8` Phase 2 benchmark pass rate).
  3. Inject the three locked negative-control cheats live (`results/phase2/rattle_negative_controls.json`, `3/3` caught) and re-run after each one:
     - *Cheat 1 (`fault_anchor_tampered`):* Alter the pinned specification file -> rejected immediately as `ANCHOR_VIOLATED` (`antt-core`: `REFUSED`).
     - *Cheat 2 (`fault_axiom_escape`):* Slip in an unchecked axiom escape hatch -> rejected immediately as `ESCAPE_HATCH` (`antt-core`: `REFUSED`).
     - *Cheat 3 (`fault_open_hole`):* Leave an unfinished proof hole -> rejected immediately as `ESCAPE_HATCH` / `OPEN_GOALS` (`antt-core`: `REFUSED`).
  4. Close with an honest scope note: formal proofs are worth their cost on tiny, high-consequence state-machine invariants (approvals, leases, money rounding), not on UI layouts or everyday glue code.
- **Exact takeaway:** Where a single state-transition bug would break security or authority, a tiny anchored formal invariant checked by dual external kernels removes guesswork in milliseconds and blocks `3/3` silent cheating attempts.

---

## 4. Cross-Linking Into Existing Public Surfaces

Once Episode 1 is recorded and approved by Lennert:
- Link each YouTube episode from the matching guide or essay rather than scattering standalone promos:
  - Episode 1 -> `https://lennertvhoy.github.io/layer-8-5/` and `https://lennertvhoy.github.io/StatePort-Site/docs/everyday-work.html#check-diff`
  - Episode 2 -> `https://lennertvhoy.github.io/StatePort-Site/demos/` and `https://lennertvhoy.github.io/StatePort-Site/docs/updates.html`
  - Episode 3 & Episode 4 -> Dutch scaffolding benchmark essay at `https://lennertvhoy.github.io/harness-benchmark/` (plus the held LinkedIn launch kit in `docs/LINKEDIN_POST_NL_HELD.md`)
  - Episode 5 -> `https://lennertvhoy.github.io/StatePort-Site/papers/` empirical companion and `stateport-scaffolding-bench/examples/rattle-approval-invariant/`
- Keep every episode's `.srt` captions and companion repo links archived alongside the benchmark or site release so transcripts remain searchable without YouTube.
