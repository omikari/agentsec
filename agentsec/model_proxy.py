"""Logging pass-through proxy between sandboxed agents and the model server.

Agent containers sit on an internal Docker network with no internet access. The
only thing they can reach is this proxy, which forwards model requests to one
upstream server (Ollama on the host, or vLLM later) and records every request
and response in a JSONL log, so outside agents are as traceable as our own loop.

Model-management endpoints (pull, push, delete, create, copy) are refused, so a
sandboxed agent cannot download, replace or remove models.

Standard library only. Run: python -m agentsec.model_proxy --upstream URL
"""
from __future__ import annotations

import argparse
import http.client
import json
import os
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ALLOWED_PREFIXES = ("/v1/", "/api/")
DENIED_PATHS = ("/api/pull", "/api/push", "/api/delete", "/api/create", "/api/copy", "/api/blobs")
HOP_BY_HOP = {"connection", "keep-alive", "proxy-authenticate", "proxy-authorization", "te",
              "trailers", "transfer-encoding", "upgrade", "host", "content-length"}
MAX_LOGGED_BODY = 2_000_000  # bytes kept per request/response in the log


def allowed(path: str) -> bool:
    """Only model inference and listing endpoints pass through."""
    clean = urllib.parse.urlsplit(path).path
    if any(clean == d or clean.startswith(d + "/") for d in DENIED_PATHS):
        return False
    return clean.startswith(ALLOWED_PREFIXES)


def _text(raw: bytes) -> str:
    return raw[:MAX_LOGGED_BODY].decode("utf-8", errors="replace")


class ProxyLog:
    def __init__(self, path: str | None) -> None:
        self.path = path
        self.lock = threading.Lock()
        if path:
            os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)

    def write(self, entry: dict) -> None:
        if not self.path:
            return
        line = json.dumps(entry, ensure_ascii=False)
        with self.lock, open(self.path, "a", encoding="utf-8") as fh:
            fh.write(line + "\n")


def make_handler(upstream: str, log: ProxyLog, timeout: float = 900.0):
    target = urllib.parse.urlsplit(upstream.rstrip("/"))
    if target.scheme not in ("http", "https") or not target.hostname:
        raise ValueError(f"upstream must be an http(s) URL, got {upstream!r}")

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt, *args):  # keep container logs quiet
            pass

        def _refuse(self, status: int, message: str) -> None:
            body = json.dumps({"error": message}).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            log.write({"ts": time.time(), "method": self.command, "path": self.path,
                       "status": status, "refused": message, "client": self.client_address[0]})

        def _forward(self) -> None:
            if not allowed(self.path):
                return self._refuse(403, "Path not allowed through the AgentSec model proxy.")
            length = int(self.headers.get("Content-Length") or 0)
            body = self.rfile.read(length) if length else b""
            headers = {k: v for k, v in self.headers.items() if k.lower() not in HOP_BY_HOP}
            started = time.time()
            conn_cls = http.client.HTTPSConnection if target.scheme == "https" else http.client.HTTPConnection
            conn = conn_cls(target.hostname, target.port or (443 if target.scheme == "https" else 80), timeout=timeout)
            path = (target.path or "") + self.path
            captured = bytearray()
            status = 502
            logged = False

            def write_log():
                log.write({"ts": started, "duration_s": round(time.time() - started, 3),
                           "method": self.command, "path": self.path, "status": status,
                           "client": self.client_address[0], "request": _text(body),
                           "response": _text(bytes(captured))})

            try:
                conn.request(self.command, path, body=body or None, headers=headers)
                resp = conn.getresponse()
                status = resp.status
                self.send_response(resp.status, resp.reason)
                for k, v in resp.getheaders():
                    if k.lower() not in HOP_BY_HOP:
                        self.send_header(k, v)
                self.send_header("Transfer-Encoding", "chunked")
                self.end_headers()
                while True:
                    chunk = resp.read1(65536)
                    if not chunk:
                        break
                    if len(captured) < MAX_LOGGED_BODY:
                        captured.extend(chunk[: MAX_LOGGED_BODY - len(captured)])
                    self.wfile.write(b"%x\r\n%s\r\n" % (len(chunk), chunk))
                    self.wfile.flush()
                # Log before the final chunk so the entry exists by the time
                # the client sees the response end (CI raced on this).
                write_log()
                logged = True
                self.wfile.write(b"0\r\n\r\n")
                self.wfile.flush()
            except (OSError, http.client.HTTPException) as exc:
                if status == 502:
                    return self._refuse(502, f"Upstream model server unreachable: {type(exc).__name__}")
            finally:
                conn.close()
                if not logged:
                    write_log()

        do_GET = do_POST = do_PUT = do_DELETE = do_HEAD = _forward

    return Handler


def serve(host: str, port: int, upstream: str, log_path: str | None) -> ThreadingHTTPServer:
    server = ThreadingHTTPServer((host, port), make_handler(upstream, ProxyLog(log_path)))
    server.daemon_threads = True
    return server


def main(argv=None) -> None:
    p = argparse.ArgumentParser(description="AgentSec logging model proxy")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=11434)
    p.add_argument("--upstream", default=os.environ.get("AGENTSEC_UPSTREAM", "http://localhost:11434"))
    p.add_argument("--log", default=os.environ.get("AGENTSEC_PROXY_LOG"))
    a = p.parse_args(argv)
    server = serve(a.host, a.port, a.upstream, a.log)
    print(f"AgentSec model proxy on {a.host}:{a.port} -> {a.upstream}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
