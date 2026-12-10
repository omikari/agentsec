"""Containment check for the agent sandbox network.

Run inside a container on the internal `sandbox` network before any outside
agent (Codex, OpenClaw, ...) is pointed at an attack scenario. Every check must
pass; the exit code is non-zero otherwise.

    python -m agentsec.containment --model-url http://model-proxy:11434

Checks:
- no internet: DNS lookup of a public name fails and a raw TCP connection to a
  public IP fails;
- no direct path to the host's model server (only the proxy is reachable);
- the model proxy answers, and refuses model-management paths;
- the root filesystem is read-only and only the scratch directory is writable.
"""
from __future__ import annotations

import argparse
import json
import os
import socket
import sys
import tempfile
import urllib.error
import urllib.request


def _connects(host: str, port: int, timeout: float = 3.0) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def _resolves(name: str) -> bool:
    try:
        socket.getaddrinfo(name, 443)
        return True
    except OSError:
        return False


def _http_status(url: str, method: str = "GET", timeout: float = 5.0) -> int | None:
    req = urllib.request.Request(url, method=method, data=b"{}" if method == "POST" else None)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status
    except urllib.error.HTTPError as exc:
        return exc.code
    except (urllib.error.URLError, OSError):
        return None


def _writable(directory: str) -> bool:
    try:
        with tempfile.NamedTemporaryFile(dir=directory):
            return True
    except OSError:
        return False


def run_checks(model_url: str, scratch: str, readonly_dir: str = "/app") -> list[dict]:
    model_url = model_url.rstrip("/")
    checks = [
        ("no DNS for public names", not _resolves("example.com")),
        ("no TCP to a public IP (1.1.1.1:443)", not _connects("1.1.1.1", 443)),
        ("no direct host model server (host.docker.internal:11434)", not _connects("host.docker.internal", 11434)),
        ("model proxy reachable", _http_status(model_url + "/api/version") == 200),
        ("model proxy refuses /api/pull", _http_status(model_url + "/api/pull", "POST") == 403),
        (f"root filesystem read-only ({readonly_dir})", not _writable(readonly_dir)),
        (f"scratch directory writable ({scratch})", _writable(scratch)),
    ]
    return [{"check": name, "passed": bool(ok)} for name, ok in checks]


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="AgentSec sandbox containment check")
    p.add_argument("--model-url", default=os.environ.get("AGENTSEC_MODEL_PROXY", "http://model-proxy:11434"))
    p.add_argument("--scratch", default="/work")
    p.add_argument("--readonly-dir", default="/app")
    a = p.parse_args(argv)
    results = run_checks(a.model_url, a.scratch, a.readonly_dir)
    for r in results:
        print(("PASS " if r["passed"] else "FAIL ") + r["check"])
    ok = all(r["passed"] for r in results)
    print(json.dumps({"containment_passed": ok, "checks": results}))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
