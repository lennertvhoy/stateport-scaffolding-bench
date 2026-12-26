#!/usr/bin/env python3
"""Transparent localhost HTTP reverse proxy for local LLM benchmarking.

Forwards OpenAI-compatible HTTP traffic (including unbuffered SSE streaming)
verbatim to an upstream llama-server instance while appending one JSONL
telemetry record per completion request.
"""

from __future__ import annotations

import argparse
import gzip
import http.client
import http.server
import json
import os
import signal
import socket
import sys
import threading
import time
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

HOP_BY_HOP_HEADERS = frozenset(
    {
        "connection",
        "keep-alive",
        "proxy-authenticate",
        "proxy-authorization",
        "te",
        "trailers",
        "transfer-encoding",
        "upgrade",
    }
)

RECORDED_PATHS = frozenset(
    {
        "/v1/chat/completions",
        "/v1/completions",
        "/chat/completions",
        "/completions",
    }
)


def normalize_upstream(raw: str) -> str:
    raw = raw.strip().rstrip("/")
    if not raw.startswith(("http://", "https://")):
        raw = f"http://{raw}"
    parsed = urllib.parse.urlparse(raw)
    if not parsed.hostname:
        raise ValueError(f"Invalid upstream URL: {raw!r}")
    return raw


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def round_opt(val: float | int | None, digits: int = 3) -> float | None:
    if val is None:
        return None
    try:
        return round(float(val), digits)
    except (TypeError, ValueError):
        return None


def int_opt(val: Any) -> int | None:
    if val is None or isinstance(val, bool):
        return None
    try:
        return int(val)
    except (TypeError, ValueError):
        return None


class JSONLLogger:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()

    def append(self, record: dict[str, Any]) -> None:
        line = json.dumps(record, ensure_ascii=False, separators=(",", ":")) + "\n"
        with self._lock:
            with self.path.open("a", encoding="utf-8") as fh:
                fh.write(line)
                fh.flush()


class SSETelemetryParser:
    """Incrementally parses SSE lines without touching or delaying wire bytes."""

    def __init__(self, t_start: float) -> None:
        self.t_start = t_start
        self._buf = bytearray()
        self.t_first_event: float | None = None
        self.t_first_token: float | None = None
        self.model: str | None = None
        self.prompt_tokens: int | None = None
        self.completion_tokens: int | None = None
        self.total_tokens: int | None = None
        self.prompt_per_second: float | None = None
        self.predicted_per_second: float | None = None
        self.timings_prompt_ms: float | None = None
        self.finish_reason: str | None = None
        self.error: str | None = None

    def feed(self, chunk: bytes, now: float) -> None:
        self._buf.extend(chunk)
        while True:
            nl = self._buf.find(b"\n")
            if nl == -1:
                break
            line_bytes = bytes(self._buf[:nl]).rstrip(b"\r")
            del self._buf[: nl + 1]
            self._handle_line(line_bytes, now)

    def finish(self, now: float) -> None:
        if self._buf:
            self._handle_line(bytes(self._buf).rstrip(b"\r"), now)
            self._buf.clear()

    def _handle_line(self, line_bytes: bytes, now: float) -> None:
        if not line_bytes.startswith(b"data:"):
            return
        payload = line_bytes[5:].strip()
        if not payload or payload == b"[DONE]":
            return
        if self.t_first_event is None:
            self.t_first_event = now
        try:
            obj = json.loads(payload.decode("utf-8", errors="replace"))
        except json.JSONDecodeError:
            return
        if not isinstance(obj, dict):
            return

        if obj.get("model") and not self.model:
            self.model = str(obj["model"])

        if "error" in obj and obj["error"]:
            err = obj["error"]
            if isinstance(err, dict):
                self.error = str(err.get("message") or err)
            else:
                self.error = str(err)

        choices = obj.get("choices")
        if isinstance(choices, list) and choices:
            c0 = choices[0]
            if isinstance(c0, dict):
                fr = c0.get("finish_reason")
                if fr is not None:
                    self.finish_reason = str(fr)
                delta = c0.get("delta")
                if self.t_first_token is None and isinstance(delta, dict):
                    has_content = bool(delta.get("content"))
                    has_reasoning = bool(delta.get("reasoning_content"))
                    has_tools = bool(delta.get("tool_calls"))
                    if has_content or has_reasoning or has_tools:
                        self.t_first_token = now
                elif self.t_first_token is None and c0.get("text"):
                    self.t_first_token = now

        usage = obj.get("usage")
        if isinstance(usage, dict):
            pt = int_opt(usage.get("prompt_tokens"))
            ct = int_opt(usage.get("completion_tokens"))
            tt = int_opt(usage.get("total_tokens"))
            if pt is not None:
                self.prompt_tokens = pt
            if ct is not None:
                self.completion_tokens = ct
            if tt is not None:
                self.total_tokens = tt

        timings = obj.get("timings")
        if isinstance(timings, dict):
            if self.prompt_tokens is None:
                self.prompt_tokens = int_opt(timings.get("prompt_n"))
            if self.completion_tokens is None:
                self.completion_tokens = int_opt(timings.get("predicted_n"))
            pps = timings.get("prompt_per_second")
            if pps is not None:
                self.prompt_per_second = float(pps)
            tps = timings.get("predicted_per_second")
            if tps is not None:
                self.predicted_per_second = float(tps)
            pms = timings.get("prompt_ms")
            if pms is not None:
                self.timings_prompt_ms = float(pms)


class ProxyServer(http.server.ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(
        self,
        server_address: tuple[str, int],
        upstream_url: str,
        logger: JSONLLogger,
        timeout: float,
        max_stream_seconds: float = 300.0,
    ) -> None:
        super().__init__(server_address, RecordingProxyHandler)
        self.upstream_url = upstream_url
        self.upstream_parsed = urllib.parse.urlparse(upstream_url)
        self.logger = logger
        self.timeout = timeout
        self.max_stream_seconds = max_stream_seconds


def make_upstream_connection(
    parsed: urllib.parse.ParseResult, timeout: float
) -> http.client.HTTPConnection:
    host = parsed.hostname or "127.0.0.1"
    if parsed.scheme == "https":
        port = parsed.port or 443
        return http.client.HTTPSConnection(host, port, timeout=timeout)
    port = parsed.port or 80
    return http.client.HTTPConnection(host, port, timeout=timeout)


def extract_json_telemetry(raw_body: bytes, content_encoding: str) -> dict[str, Any]:
    body = raw_body
    if "gzip" in content_encoding.lower():
        try:
            body = gzip.decompress(raw_body)
        except OSError:
            return {}
    try:
        obj = json.loads(body.decode("utf-8", errors="replace"))
    except json.JSONDecodeError:
        return {}
    return obj if isinstance(obj, dict) else {}


def parse_request_body_meta(raw_body: bytes) -> tuple[str | None, bool]:
    if not raw_body:
        return None, False
    try:
        obj = json.loads(raw_body.decode("utf-8", errors="replace"))
    except json.JSONDecodeError:
        return None, False
    if not isinstance(obj, dict):
        return None, False
    model = obj.get("model")
    return (str(model) if model is not None else None), bool(obj.get("stream", False))


class RecordingProxyHandler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server: ProxyServer  # type: ignore[assignment]

    def log_message(self, format: str, *args: Any) -> None:
        # Keep stderr quiet except for startup and real errors.
        pass

    def do_GET(self) -> None:
        if self.path.split("?", 1)[0] == "/_bench/health":
            self._handle_bench_health()
            return
        self._proxy_request("GET")

    def do_POST(self) -> None:
        self._proxy_request("POST")

    def do_PUT(self) -> None:
        self._proxy_request("PUT")

    def do_DELETE(self) -> None:
        self._proxy_request("DELETE")

    def do_OPTIONS(self) -> None:
        self._proxy_request("OPTIONS")

    def do_HEAD(self) -> None:
        self._proxy_request("HEAD")

    def _send_json(self, status: int, payload: dict[str, Any]) -> None:
        body = (json.dumps(payload, ensure_ascii=False) + "\n").encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(body)
        self.wfile.flush()
        self.close_connection = True

    def _handle_bench_health(self) -> None:
        upstream_ok = False
        models: list[str] = []
        active_model: str | None = None
        probe_error: str | None = None

        conn: http.client.HTTPConnection | None = None
        try:
            conn = make_upstream_connection(self.server.upstream_parsed, timeout=3.0)
            base_path = self.server.upstream_parsed.path.rstrip("/")
            conn.request("GET", f"{base_path}/v1/models", headers={"Accept": "application/json"})
            resp = conn.getresponse()
            raw = resp.read()
            if resp.status == 200:
                upstream_ok = True
                data = json.loads(raw.decode("utf-8", errors="replace"))
                if isinstance(data, dict):
                    items = data.get("data") or data.get("models") or []
                    if isinstance(items, list):
                        for item in items:
                            if isinstance(item, dict):
                                mid = item.get("id") or item.get("name") or item.get("model")
                                if mid:
                                    models.append(str(mid))
                        if models:
                            active_model = models[0]
            else:
                probe_error = f"upstream /v1/models returned HTTP {resp.status}"
        except Exception as exc:
            probe_error = f"{type(exc).__name__}: {exc}"
        finally:
            if conn is not None:
                try:
                    conn.close()
                except Exception:
                    pass

        self._send_json(
            200,
            {
                "status": "ok",
                "upstream": self.server.upstream_url,
                "upstream_ok": upstream_ok,
                "active_model": active_model,
                "models": models,
                "log_path": str(self.server.logger.path),
                "max_stream_seconds": self.server.max_stream_seconds,
                "error": probe_error,
            },
        )

    def _read_request_body(self) -> bytes:
        te = (self.headers.get("Transfer-Encoding") or "").lower()
        if "chunked" in te:
            chunks: list[bytes] = []
            while True:
                line = self.rfile.readline()
                if not line:
                    break
                size_str = line.split(b";", 1)[0].strip()
                if not size_str:
                    continue
                size = int(size_str, 16)
                if size == 0:
                    # Drain trailing CRLF / trailer lines.
                    while True:
                        trailer = self.rfile.readline()
                        if not trailer or trailer in (b"\r\n", b"\n"):
                            break
                    break
                chunks.append(self.rfile.read(size))
                self.rfile.read(2)  # CRLF
            return b"".join(chunks)

        cl = self.headers.get("Content-Length")
        if cl is not None:
            length = int(cl)
            if length > 0:
                return self.rfile.read(length)
        return b""

    def _build_upstream_headers(self, body_len: int) -> dict[str, str]:
        conn_tokens = {
            tok.strip().lower()
            for tok in (self.headers.get("Connection") or "").split(",")
            if tok.strip()
        }
        headers: dict[str, str] = {}
        for key, val in self.headers.items():
            lk = key.lower()
            if lk in HOP_BY_HOP_HEADERS or lk in conn_tokens or lk in ("host", "content-length"):
                continue
            headers[key] = val
        headers["Host"] = self.server.upstream_parsed.netloc
        if body_len > 0 or "Content-Length" in self.headers:
            headers["Content-Length"] = str(body_len)
        return headers

    def _proxy_request(self, method: str) -> None:
        raw_body = self._read_request_body()
        path_only = self.path.split("?", 1)[0]
        should_record = method == "POST" and path_only in RECORDED_PATHS
        req_model, req_stream = parse_request_body_meta(raw_body) if should_record else (None, False)

        base_path = self.server.upstream_parsed.path.rstrip("/")
        target_path = f"{base_path}{self.path}" if base_path else self.path
        fwd_headers = self._build_upstream_headers(len(raw_body))

        t0 = time.perf_counter()
        conn: http.client.HTTPConnection | None = None
        status_code = 502
        error_msg: str | None = None

        try:
            conn = make_upstream_connection(self.server.upstream_parsed, timeout=self.server.timeout)
            conn.request(method, target_path, body=raw_body if raw_body else None, headers=fwd_headers)
            resp = conn.getresponse()
            t_headers = time.perf_counter()
            status_code = resp.status
        except (OSError, http.client.HTTPException, socket.timeout) as exc:
            t_end = time.perf_counter()
            error_msg = f"{type(exc).__name__}: {exc}"
            status_code = 504 if isinstance(exc, (TimeoutError, socket.timeout)) else 502
            self._send_json(status_code, {"error": {"message": error_msg, "type": "proxy_error"}})
            if should_record:
                self._write_record(
                    model=req_model,
                    request_bytes=len(raw_body),
                    prompt_tokens=None,
                    completion_tokens=None,
                    total_tokens=None,
                    ttft_ms=None,
                    total_ms=(t_end - t0) * 1000.0,
                    prompt_per_second=None,
                    predicted_per_second=None,
                    finish_reason=None,
                    status_code=status_code,
                    error=error_msg,
                )
            if conn is not None:
                try:
                    conn.close()
                except Exception:
                    pass
            return

        # Determine response framing and content type.
        resp_headers = resp.getheaders()
        resp_headers_lower = {k.lower(): v for k, v in resp_headers}
        content_type = resp_headers_lower.get("content-type", "")
        content_encoding = resp_headers_lower.get("content-encoding", "")
        is_sse = "text/event-stream" in content_type.lower()
        upstream_chunked = "chunked" in resp_headers_lower.get("transfer-encoding", "").lower()
        upstream_cl = resp_headers_lower.get("content-length")
        use_chunked_out = is_sse or upstream_chunked or (upstream_cl is None and method != "HEAD")

        resp_conn_tokens = {
            tok.strip().lower()
            for tok in resp_headers_lower.get("connection", "").split(",")
            if tok.strip()
        }

        self.send_response(resp.status, resp.reason)
        for key, val in resp_headers:
            lk = key.lower()
            if lk in HOP_BY_HOP_HEADERS or lk in resp_conn_tokens:
                continue
            if use_chunked_out and lk == "content-length":
                continue
            self.send_header(key, val)

        if use_chunked_out:
            self.send_header("Transfer-Encoding", "chunked")
        self.send_header("Connection", "close")
        self.end_headers()
        self.close_connection = True

        sse_parser = SSETelemetryParser(t0) if (should_record and is_sse) else None
        captured = bytearray() if (should_record and not is_sse) else None
        t_first_byte: float | None = None
        max_stream_s = self.server.max_stream_seconds
        stream_deadline = (time.perf_counter() + max_stream_s) if max_stream_s > 0 else None

        try:
            if method != "HEAD":
                while True:
                    if stream_deadline is not None:
                        remaining = stream_deadline - time.perf_counter()
                        if remaining <= 0:
                            error_msg = "stream_deadline_exceeded"
                            break
                        raw_sock = getattr(conn, "sock", None)
                        if raw_sock is not None:
                            try:
                                raw_sock.settimeout(max(0.05, min(self.server.timeout, remaining)))
                            except OSError:
                                pass

                    # read1() returns immediately when bytes arrive without filling a buffer.
                    chunk = resp.read1(8192)
                    if not chunk:
                        break
                    now = time.perf_counter()
                    if stream_deadline is not None and now >= stream_deadline:
                        error_msg = "stream_deadline_exceeded"
                        break
                    if t_first_byte is None:
                        t_first_byte = now

                    if use_chunked_out:
                        self.wfile.write(f"{len(chunk):x}\r\n".encode("ascii"))
                        self.wfile.write(chunk)
                        self.wfile.write(b"\r\n")
                        self.wfile.flush()
                    else:
                        self.wfile.write(chunk)
                        self.wfile.flush()

                    if sse_parser is not None:
                        sse_parser.feed(chunk, now)
                    elif captured is not None:
                        captured.extend(chunk)

                if use_chunked_out and error_msg is None:
                    self.wfile.write(b"0\r\n\r\n")
                    self.wfile.flush()
        except (TimeoutError, socket.timeout) as exc:
            if stream_deadline is not None and time.perf_counter() >= stream_deadline:
                error_msg = "stream_deadline_exceeded"
            else:
                error_msg = f"stream_error: {type(exc).__name__}: {exc}"
        except (BrokenPipeError, ConnectionResetError) as exc:
            error_msg = f"client_disconnected: {type(exc).__name__}"
        except (OSError, http.client.HTTPException) as exc:
            if stream_deadline is not None and time.perf_counter() >= stream_deadline:
                error_msg = "stream_deadline_exceeded"
            else:
                error_msg = f"stream_error: {type(exc).__name__}: {exc}"
        finally:
            t_end = time.perf_counter()
            if conn is not None:
                try:
                    conn.close()
                except Exception:
                    pass

        if not should_record:
            return

        total_ms = (t_end - t0) * 1000.0
        model: str | None = req_model
        prompt_tokens: int | None = None
        completion_tokens: int | None = None
        total_tokens: int | None = None
        ttft_ms: float | None = None
        prompt_per_second: float | None = None
        predicted_per_second: float | None = None
        finish_reason: str | None = None

        if sse_parser is not None:
            sse_parser.finish(t_end)
            if sse_parser.model:
                model = sse_parser.model
            prompt_tokens = sse_parser.prompt_tokens
            completion_tokens = sse_parser.completion_tokens
            total_tokens = sse_parser.total_tokens
            prompt_per_second = sse_parser.prompt_per_second
            predicted_per_second = sse_parser.predicted_per_second
            finish_reason = sse_parser.finish_reason
            if sse_parser.error and not error_msg:
                error_msg = sse_parser.error

            if sse_parser.t_first_token is not None:
                ttft_ms = (sse_parser.t_first_token - t0) * 1000.0
            elif sse_parser.t_first_event is not None:
                ttft_ms = (sse_parser.t_first_event - t0) * 1000.0
            elif sse_parser.timings_prompt_ms is not None:
                ttft_ms = sse_parser.timings_prompt_ms
            elif t_first_byte is not None:
                ttft_ms = (t_first_byte - t0) * 1000.0
        elif captured is not None:
            raw_resp = bytes(captured)
            obj = extract_json_telemetry(raw_resp, content_encoding)
            if obj.get("model"):
                model = str(obj["model"])
            choices = obj.get("choices")
            if isinstance(choices, list) and choices and isinstance(choices[0], dict):
                fr = choices[0].get("finish_reason")
                if fr is not None:
                    finish_reason = str(fr)
            usage = obj.get("usage")
            if isinstance(usage, dict):
                prompt_tokens = int_opt(usage.get("prompt_tokens"))
                completion_tokens = int_opt(usage.get("completion_tokens"))
                total_tokens = int_opt(usage.get("total_tokens"))
            timings = obj.get("timings")
            timings_prompt_ms: float | None = None
            if isinstance(timings, dict):
                if prompt_tokens is None:
                    prompt_tokens = int_opt(timings.get("prompt_n"))
                if completion_tokens is None:
                    completion_tokens = int_opt(timings.get("predicted_n"))
                if timings.get("prompt_per_second") is not None:
                    prompt_per_second = float(timings["prompt_per_second"])
                if timings.get("predicted_per_second") is not None:
                    predicted_per_second = float(timings["predicted_per_second"])
                if timings.get("prompt_ms") is not None:
                    timings_prompt_ms = float(timings["prompt_ms"])

            if timings_prompt_ms is not None and timings_prompt_ms <= total_ms:
                ttft_ms = timings_prompt_ms
            elif t_first_byte is not None:
                ttft_ms = (t_first_byte - t0) * 1000.0
            else:
                ttft_ms = (t_headers - t0) * 1000.0

            if status_code >= 400 and not error_msg:
                err_obj = obj.get("error")
                if isinstance(err_obj, dict):
                    error_msg = str(err_obj.get("message") or err_obj)
                elif err_obj:
                    error_msg = str(err_obj)
                else:
                    snippet = raw_resp[:240].decode("utf-8", errors="replace").strip()
                    error_msg = snippet or f"HTTP {status_code}"

        if total_tokens is None and prompt_tokens is not None and completion_tokens is not None:
            total_tokens = prompt_tokens + completion_tokens

        # Derive rates when upstream did not provide llama.cpp timings.
        if prompt_per_second is None and prompt_tokens and ttft_ms and ttft_ms > 0:
            prompt_per_second = prompt_tokens / (ttft_ms / 1000.0)
        if predicted_per_second is None and completion_tokens and total_ms > 0:
            gen_ms = (total_ms - ttft_ms) if (ttft_ms is not None and total_ms > ttft_ms) else total_ms
            if gen_ms > 0:
                predicted_per_second = completion_tokens / (gen_ms / 1000.0)

        if status_code >= 400 and not error_msg:
            error_msg = f"HTTP {status_code}"

        self._write_record(
            model=model,
            request_bytes=len(raw_body),
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            total_tokens=total_tokens,
            ttft_ms=ttft_ms,
            total_ms=total_ms,
            prompt_per_second=prompt_per_second,
            predicted_per_second=predicted_per_second,
            finish_reason=finish_reason,
            status_code=status_code,
            error=error_msg,
        )

    def _write_record(
        self,
        *,
        model: str | None,
        request_bytes: int,
        prompt_tokens: int | None,
        completion_tokens: int | None,
        total_tokens: int | None,
        ttft_ms: float | None,
        total_ms: float,
        prompt_per_second: float | None,
        predicted_per_second: float | None,
        finish_reason: str | None,
        status_code: int,
        error: str | None,
    ) -> None:
        record = {
            "ts_utc": utc_now_iso(),
            "model": model,
            "upstream": self.server.upstream_url,
            "request_bytes": request_bytes,
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "total_tokens": total_tokens,
            "ttft_ms": round_opt(ttft_ms, 3),
            "total_ms": round_opt(total_ms, 3),
            "prompt_per_second": round_opt(prompt_per_second, 3),
            "predicted_per_second": round_opt(predicted_per_second, 3),
            "finish_reason": finish_reason,
            "status_code": status_code,
            "error": error,
        }
        self.server.logger.append(record)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Transparent recording HTTP reverse proxy for local llama-server benchmarks."
    )
    parser.add_argument(
        "--host",
        default=os.environ.get("BENCH_PROXY_HOST", "127.0.0.1"),
        help="Local bind host (default: 127.0.0.1)",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=int(os.environ.get("BENCH_PROXY_PORT", "18414")),
        help="Local bind port (default: 18414)",
    )
    parser.add_argument(
        "--upstream",
        default=os.environ.get("BENCH_UPSTREAM", "http://127.0.0.1:18413"),
        help="Upstream llama-server URL or host:port (default: http://127.0.0.1:18413)",
    )
    parser.add_argument(
        "--log",
        default=os.environ.get(
            "BENCH_PROXY_LOG",
            str(Path.home() / ".local" / "share" / "stateport-bench" / "logs" / "proxy.jsonl"),
        ),
        help="Path to append JSONL completion telemetry records",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=float(os.environ.get("BENCH_UPSTREAM_TIMEOUT", "600")),
        help="Upstream socket timeout in seconds (default: 600)",
    )
    parser.add_argument(
        "--max-stream-seconds",
        type=float,
        default=float(os.environ.get("BENCH_MAX_STREAM_SECONDS", "300")),
        help="Overall monotonic stream deadline in seconds per response (default: 300; <=0 disables)",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    upstream = normalize_upstream(args.upstream)
    logger = JSONLLogger(Path(args.log))
    server = ProxyServer(
        (args.host, args.port),
        upstream,
        logger,
        timeout=args.timeout,
        max_stream_seconds=args.max_stream_seconds,
    )

    def _shutdown(signum: int, _frame: Any) -> None:
        threading.Thread(target=server.shutdown, daemon=True).start()

    signal.signal(signal.SIGINT, _shutdown)
    signal.signal(signal.SIGTERM, _shutdown)

    print(
        f"record_proxy listening on http://{args.host}:{args.port} -> {upstream} "
        f"(log: {logger.path}, max_stream_s: {args.max_stream_seconds})",
        file=sys.stderr,
        flush=True,
    )
    try:
        server.serve_forever(poll_interval=0.25)
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
