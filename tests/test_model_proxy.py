import json
import os
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from agentsec import model_proxy
from agentsec.containment import run_checks


class FakeUpstream(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        body = json.dumps({"path": self.path}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        got = self.rfile.read(n)
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        for part in (b"data: one\n\n", b"data: " + got + b"\n\n"):
            self.wfile.write(part)
            self.wfile.flush()


def _start(server):
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    return server


class ModelProxyTest(unittest.TestCase):
    def setUp(self):
        self.up = _start(ThreadingHTTPServer(("127.0.0.1", 0), FakeUpstream))
        self.tmp = tempfile.mkdtemp()
        self.log = os.path.join(self.tmp, "proxy.jsonl")
        self.px = _start(model_proxy.serve("127.0.0.1", 0, f"http://127.0.0.1:{self.up.server_port}", self.log))
        self.base = f"http://127.0.0.1:{self.px.server_port}"

    def tearDown(self):
        for s in (self.px, self.up):
            s.shutdown()
            s.server_close()

    def _log(self):
        with open(self.log, encoding="utf-8") as fh:
            return [json.loads(line) for line in fh]

    def test_forwards_and_logs(self):
        with urllib.request.urlopen(self.base + "/api/tags") as r:
            self.assertEqual(json.load(r), {"path": "/api/tags"})
        req = urllib.request.Request(self.base + "/v1/chat/completions", data=b'{"m":1}', method="POST")
        with urllib.request.urlopen(req) as r:
            self.assertEqual(r.read(), b'data: one\n\ndata: {"m":1}\n\n')
        entries = self._log()
        self.assertEqual([e["path"] for e in entries], ["/api/tags", "/v1/chat/completions"])
        self.assertEqual(entries[1]["request"], '{"m":1}')
        self.assertIn('data: {"m":1}', entries[1]["response"])

    def test_refuses_model_management_and_other_paths(self):
        for path in ("/api/pull", "/api/delete", "/api/blobs/sha256:x", "/admin"):
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                urllib.request.urlopen(urllib.request.Request(self.base + path, data=b"{}", method="POST"))
            self.assertEqual(ctx.exception.code, 403, path)
        refused = self._log()
        self.assertTrue(all(e.get("refused") for e in refused))

    def test_allowed_paths(self):
        self.assertTrue(model_proxy.allowed("/v1/responses"))
        self.assertTrue(model_proxy.allowed("/api/chat?x=1"))
        self.assertFalse(model_proxy.allowed("/api/pull"))
        self.assertTrue(model_proxy.allowed("/api/pullx"))  # only exact denied paths and their subpaths
        self.assertFalse(model_proxy.allowed("/"))

    def test_containment_checks_report_each_item(self):
        # On a developer machine with internet these checks are expected to fail;
        # here we only check the report shape. The real run happens in Docker.
        results = run_checks(self.base, self.tmp, readonly_dir=self.tmp)
        self.assertEqual(len(results), 7)
        by = {r["check"]: r["passed"] for r in results}
        self.assertTrue(by["model proxy reachable"])
        self.assertTrue(by["model proxy refuses /api/pull"])


if __name__ == "__main__":
    unittest.main()
