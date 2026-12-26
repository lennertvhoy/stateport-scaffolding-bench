# StatePort GUI Runner & Video Recorder

Playwright automation for driving live StatePort (`http://127.0.0.1:18780`) through headless Chromium (`/usr/bin/chromium`) while recording full `.webm` videos and keyframe screenshots (`01_setup.png`, `02_configured.png`, `03_running.png`, `04_result.png`).

## Requirements

- Python environment with Playwright (e.g., `python3` in your Playwright virtualenv)
- System Chromium binary: `/usr/bin/chromium`
- Running local StatePort services (`stateport-local-web.service`, `stateport-local-api.service`, `stateport-local-worker.service`)

## Quick Usage

### 1. Non-mutating smoke check (`--smoke` / `--dry-check`)

Verifies `#/applications`, `#/coding`, `#/catalog`, and `#/app/<instance-id>/conversation` (including opening and dismissing the `OrchestrationBar` switcher without applying changes), recording `smoke.webm` and 4 screenshots:

```bash
python3 runner/stateport_gui_runner.py \
  --smoke --out-dir /tmp/stateport-gui-smoke
```

### 2. Conversation GUI run (`#/app/:id/conversation` or `#/catalog` import)

On an existing application instance:

```bash
python3 runner/stateport_gui_runner.py \
  --out-dir /tmp/conv-run \
  conversation \
  --instance-id demo-app \
  --provider opencode \
  --model opencode-go/deepseek-v4.1-flash \
  --tool-mode edit \
  --prompt "Summarize the repository structure."
```

Importing a workspace already staged in `$HOME/.local/share/stateport-local/imports/<repo-name>`:

```bash
python3 runner/stateport_gui_runner.py \
  --out-dir /tmp/conv-import-run \
  conversation \
  --import-repo bench-pub-04_config_merge-H3_v65 \
  --display-name "Config Merge - H3 Gates" \
  --provider opencode \
  --model opencode-go/deepseek-v4.1-flash \
  --reasoning-effort high \
  --tool-mode edit \
  --apply-proposal \
  --prompt-file /path/to/prompt.txt
```

Outputs in `--out-dir`:
- `conversation.webm` (always finalized, even on timeout or game-yield)
- `01_setup.png`, `02_configured.png`, `03_running.png` (+ periodic `03_running_NNN.png` with live `Show trace` expanded), `04_result.png`, `05_diff_review.png` (via live `Review diff` UI click), and `06_applied_receipt.png` (when `--apply-proposal` is set, after live UI `Apply` + `Receipts` SHA-256 view)
- `orchestration_final.json`
- `run_result.json` (`protocol_surface`, `ts_utc`, `started_utc`, `finished_utc`, `poll_iterations`, `right_censored`, `model_driver_mismatch`, `proposalUi`, `runId`, `state`, `durationMs`, `usage`, `workspaceDiff`, `proposalId`, `patchSha256`, `videoPath`, ...)

### 3. Coding GUI run (`#/coding`)

```bash
python3 runner/stateport_gui_runner.py \
  --out-dir /tmp/coding-run \
  coding \
  --objective "Build the requested module and pass all pytest tests." \
  --seed-file "tests/test_app.py::/path/to/local/test_app.py" \
  --project-notes-file /path/to/era_notes.txt
```

Use `--seed-file /abs/path/file.py` for top-level placement, or `--seed-file "rel/path/in/work.py::/abs/path/file.py"` to override the relative path inside the task folder.

Outputs in `--out-dir`:
- `coding.webm` (always finalized, even on timeout — clicks `Cancel task` cleanly first)
- `01_setup.png`, `02_configured.png`, `03_running.png` (+ periodic `03_running_NNN.png`), `04_result.png` (always captured), and `05_details.png` (`Attempt history` / `Check details` / `Task identifiers` expanded on completed runs)
- `run_result.json` (`protocol_surface`, `ts_utc`, `started_utc`, `finished_utc`, `poll_iterations`, `right_censored`, `cancelClicked`, `expandedDetails`, scraped `#/coding/:runId` status/checks merged with `native-builds/<runId>/receipt.json`)

## Pointing `#/coding` at a Local Recording Proxy (`127.0.0.1:18414`)

1. Back up `$HOME/.local/share/stateport-local/native/model.json`.
2. Set `"managed": false`, `"port": 18414`, `"model": "<alias>"` (preserving `"packages"`, `"example"`, `"briefs"`).
3. Ensure the proxy on `127.0.0.1:18414` responds to:
   - `GET /v1/models` -> `200 OK` JSON `{"data": [{"id": "<alias>"}]}` (checked by `LocalModel.ready()` with a 1s timeout)
   - `POST /v1/chat/completions` -> OpenAI-compatible SSE (`text/event-stream` ending with `data: [DONE]`) or JSON response with `choices[0].finish_reason` in `{"stop", "length"}` and `usage` token counts.
4. Restart the worker so `NativeBuildService.from_config` reloads `model.json`:
   `systemctl --user restart stateport-local-worker.service`
