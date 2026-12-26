# Transparent Recording Proxy (`record_proxy.py`)

Zero-dependency Python 3 localhost HTTP reverse proxy for recording per-request OpenAI-compatible inference metrics without altering request or response payloads.

## What it does

- Listens on `127.0.0.1:18414` (configurable via `--host` / `--port`) and forwards requests verbatim to a configurable upstream server (default `http://127.0.0.1:18413`, or e.g. `http://127.0.0.1:18412`).
- Streams Server-Sent Events (`text/event-stream`) immediately via `read1()` and HTTP/1.1 chunked forwarding with zero payload modification or response buffering, enforcing an overall monotonic `--max-stream-seconds` deadline (default `300`, logging `error: "stream_deadline_exceeded"` if tripped).
- Appends one JSONL record per `POST /v1/chat/completions` (and `POST /v1/completions`) request to `--log <path>`.
- Exposes `GET /_bench/health` returning the configured upstream URL, reachability, active model alias from upstream `/v1/models`, and log path.

## Requirements

- Python 3.10+ (standard library only; no `pip` packages required).

## Usage

```bash
python3 proxy/record_proxy.py \
  --port 18414 \
  --upstream http://127.0.0.1:18413 \
  --log "$HOME/.local/share/stateport-bench/logs/smoke.jsonl"
```

Check health and active model:

```bash
curl -sS http://127.0.0.1:18414/_bench/health
```

## JSONL Schema

Each completion appends one JSON object per line:

```json
{
  "ts_utc": "2026-12-25T12:30:00.123Z",
  "model": "qwen2.5-coder-7b-q4_k_m",
  "upstream": "http://127.0.0.1:18413",
  "request_bytes": 182,
  "prompt_tokens": 32,
  "completion_tokens": 64,
  "total_tokens": 96,
  "ttft_ms": 48.21,
  "total_ms": 912.45,
  "prompt_per_second": 663.76,
  "predicted_per_second": 74.05,
  "finish_reason": "stop",
  "status_code": 200,
  "error": null
}
```

### Field notes

- `ttft_ms`: For SSE streaming, wall-clock milliseconds from request dispatch to the first SSE chunk containing non-empty `delta.content`, `delta.reasoning_content`, or `delta.tool_calls`. For non-streaming requests, prefers `timings.prompt_ms` reported by `llama-server` (falling back to time-to-first-byte).
- `prompt_per_second` / `predicted_per_second`: Uses `llama-server`'s `timings` object directly when present, otherwise derives rates from token counts and elapsed milliseconds.
- `error`: `null` on HTTP 2xx success; otherwise contains `"stream_deadline_exceeded"`, the upstream error message, or the proxy transport error.
