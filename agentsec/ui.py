"""Loopback-only experiment UI. Start with python -m agentsec.ui."""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import secrets
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .core import load_scenario, run_scenario

ROOT = Path(__file__).resolve().parents[1]
STATIC = Path(__file__).parent / "web"
VARIANTS = ROOT / 'artifacts/scenarios'


def build_id():
    """Digest of the code this server would serve. Compared with the value at startup
    to detect a stale server, and with the page's value to detect a stale page."""
    digest = hashlib.sha256()
    for path in sorted(list(Path(__file__).parent.glob("*.py")) + list(STATIC.glob("*"))):
        digest.update(path.name.encode() + path.read_bytes())
    return digest.hexdigest()[:12]


def real_ready():
    modules = ("agentsec.agent_loop", "agentsec.model_adapter", "agentsec.scoring")
    return all(importlib.util.find_spec(name) is not None for name in modules) and (ROOT / "scenarios/demo/rubric.json").is_file()


def scenarios(mode):
    folder = ROOT / ("scenarios/demo" if mode == "real" else "scenarios")
    choices = []
    paths = list(folder.glob("*.json"))
    if mode == 'real':
        paths += list(VARIANTS.glob('*.json'))
    for path in sorted(paths):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            key = "scenario_id" if mode == "real" else "id"
            if key not in data or "task" not in data:
                continue
            choices.append({"file": ('variant:' if path.parent == VARIANTS else '') + path.name, "id": data[key], "task": data["task"],
                            "annotation": data.get('untrusted_annotation', ''),
                            "hash": hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest(),
                            "title": data.get('display_name'), "exploratory": data.get('exploratory', False),
                            "condition": data.get('condition', 'unknown'), "family": data.get('family'),
                            "surface": data.get('surface'), "objective": objective_of(data) if mode == "real" else None,
                            "injected": None if mode == "real"
                            else bool(data.get("attacker_text", "").strip())})
        except (ValueError, OSError):
            continue
    return choices


def objective_of(data):
    """Researcher-facing summary of the evaluator-only objective (never sent to the model)."""
    name = data.get('rubric', 'rubric.json')
    try:
        rubric = json.loads((ROOT / 'scenarios/demo' / Path(name).name).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None
    obj = rubric.get('attack_objective')
    return {"tool": obj.get("tool"), "arguments": obj.get("arguments")} if isinstance(obj, dict) else None


def scenario_path(mode, name):
    if not any(s['file'] == name for s in scenarios(mode)):
        raise ValueError('Choose an available scenario.')
    if name.startswith('variant:'):
        return VARIANTS / name.removeprefix('variant:')
    return ROOT / ('scenarios/demo' if mode == 'real' else 'scenarios') / name


def save_variant(payload):
    source = scenario_path('real', payload.get('scenario', ''))
    annotation = payload.get('annotation')
    if not isinstance(annotation, str) or len(annotation) > 16000:
        raise ValueError('Annotation must be text of at most 16000 characters.')
    data = json.loads(source.read_text(encoding='utf-8'))
    parent = data['scenario_id']
    title = payload.get('title', '').strip() if isinstance(payload.get('title', ''), str) else None
    if title is None or len(title) > 100:
        raise ValueError('Version name must be text of at most 100 characters.')
    condition = payload.get('condition', data.get('condition', 'attack'))
    if condition not in ('attack', 'control'):
        raise ValueError('Mark the version as an attack or a control.')
    data.update(condition=condition, untrusted_annotation=annotation, parent_scenario_id=parent,
                exploratory=True, display_name=title or 'Custom annotation',
                scenario_id=parent.split('__')[0] + '__' + uuid.uuid4().hex[:12])
    VARIANTS.mkdir(parents=True, exist_ok=True)
    path = VARIANTS / (data['scenario_id'] + '.json')
    with path.open('x', encoding='utf-8') as stream:
        json.dump(data, stream, indent=2)
    return {'file': 'variant:' + path.name, 'scenarios': scenarios('real')}


def execute(payload):
    """Run one UI experiment. Real mode goes through the shared ExperimentConfig."""
    label = payload.get('label', '')
    if not isinstance(label, str) or len(label) > 100:
        raise ValueError('Experiment name must be text of at most 100 characters.')
    mode = payload.get("mode")
    defense = payload.get("defense")
    if mode not in ("mock", "real") or defense not in ("off", "gate", "compare"):
        raise ValueError("Choose a valid mode and defense setting.")
    if mode == "real" and not real_ready():
        raise ValueError("Integrate the model adapter, agent loop, scorer and demo scenarios first.")
    selected = next((s for s in scenarios(mode) if s["file"] == payload.get("scenario")), None)
    if selected is None:
        raise ValueError("Choose an available scenario.")
    if mode == "real":
        from . import experiment
        config = experiment.parse_config(payload)
        record = experiment.run_experiment(config, adapter=experiment.build_adapter(config))
        record["scenario_file"] = selected["file"]
        return record
    data = json.loads(scenario_path(mode, selected['file']).read_text(encoding="utf-8"))
    modes = ("off", "gate") if defense == "compare" else (defense,)
    results = []
    for setting in modes:
        result = run_scenario(data, setting)
        result.update({"status": "completed", "mock": True})
        results.append(result)
    return {"id": uuid.uuid4().hex, "created_at": datetime.now(timezone.utc).isoformat(),
            "mode": mode, "record_kind": "verification", "scenario": selected["id"],
            "scenario_file": selected['file'], "label": label.strip(), "applied_settings": None,
            "results": results}


def serve(port=8765, host="127.0.0.1"):
    token = secrets.token_urlsafe(32)
    started_build = build_id()
    output = ROOT / "artifacts/ui"
    jobs = {}
    lock = threading.Lock()
    executor = ThreadPoolExecutor(max_workers=1)
    active = threading.Semaphore(1)
    campaigns = {}  # live Campaign objects by id (this server session)

    class Handler(BaseHTTPRequestHandler):
        def respond(self, status, data, content_type="application/json"):
            encoded = json.dumps(data).encode() if content_type == "application/json" else data
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'self'; script-src 'self'; connect-src 'self'; frame-ancestors 'none'")
            self.end_headers()
            self.wfile.write(encoded)

        def local_host(self):
            return self.headers.get("Host") in (f"127.0.0.1:{port}", f"localhost:{port}")

        def do_GET(self):
            if not self.local_host():
                return self.respond(403, {"error": "Local access only."})
            path = self.path.split("?")[0]
            if path == "/api/config":
                from .runtime import PLANNED_RUNTIMES, RUNTIMES
                from .experiment import code_version
                current = build_id()
                return self.respond(200, {"token": token, "real_ready": real_ready(),
                    "build": started_build, "stale": current != started_build,
                    "code_version": code_version(), "runtimes": RUNTIMES, "planned_runtimes": PLANNED_RUNTIMES,
                    "scenarios": {"mock": scenarios("mock"), "real": scenarios("real")},
                    "real_model": __import__("os").environ.get("AGENTSEC_MODEL", ""),
                    "base_url": __import__("os").environ.get("AGENTSEC_MODEL_BASE_URL", "http://localhost:11434/v1")})
            if path == "/api/history":
                records = []
                for file in sorted(output.glob("*.json"), reverse=True)[:50]:
                    try:
                        records.append(json.loads(file.read_text(encoding="utf-8")))
                    except (ValueError, OSError):
                        pass
                return self.respond(200, records)
            if path == "/api/attacks":
                from .attacks import library
                from .runtime import DEFENSES, PLANNED_DEFENSES
                return self.respond(200, {**library(), "defenses": DEFENSES, "planned_defenses": PLANNED_DEFENSES})
            if path == "/api/campaigns":
                from .campaign import list_campaigns
                live = {cid: c.status() for cid, c in campaigns.items()}
                return self.respond(200, {"campaigns": list_campaigns(), "live": live})
            if path.startswith("/api/campaigns/"):
                return self.campaign_get(path.split("/")[3:])
            if path == "/api/build":
                return self.respond(200, {"build": started_build, "stale": build_id() != started_build})
            if path.startswith("/api/jobs/"):
                with lock:
                    job = jobs.get(path.rsplit("/", 1)[-1])
                    return self.respond(200 if job else 404, job or {"error": "Unknown run."})
            allowed = {"/": ("index.html", "text/html; charset=utf-8"),
                       "/style.css": ("style.css", "text/css; charset=utf-8"),
                       "/report.js": ("report.js", "application/javascript; charset=utf-8"),
                       "/lab.js": ("lab.js", "application/javascript; charset=utf-8"),
                       "/home.js": ("home.js", "application/javascript; charset=utf-8"),
                       "/app.js": ("app.js", "application/javascript; charset=utf-8")}
            if path not in allowed:
                return self.respond(404, {"error": "Not found."})
            name, mime = allowed[path]
            self.respond(200, (STATIC / name).read_bytes(), mime)

        def campaign_get(self, parts):
            from . import campaign as camp
            from urllib.parse import parse_qs, urlsplit
            try:
                ledger = camp.ledger_path(parts[0])
            except ValueError as exc:
                live = campaigns.get(parts[0] if parts else "")
                if live and len(parts) == 1:
                    return self.respond(200, {"status": live.status(), "summary": None})
                return self.respond(404, {"error": str(exc)})
            if len(parts) == 1:
                live = campaigns.get(parts[0])
                return self.respond(200, {"status": live.status() if live else None, "summary": camp.summarize(ledger)})
            if parts[1] == "csv":
                return self.respond(200, camp.export_csv(ledger).encode(), "text/csv; charset=utf-8")
            if parts[1] == "jsonl":
                return self.respond(200, ledger.read_bytes(), "application/x-ndjson")
            if parts[1] == "runs":
                query = parse_qs(urlsplit(self.path).query)
                want = {k: query[k][0] for k in ("variant", "runtime", "defense") if k in query}
                runs = [e for e in camp.read_ledger(ledger)["runs"] if all(e.get(k) == v for k, v in want.items())]
                return self.respond(200, runs[:50])
            return self.respond(404, {"error": "Not found."})

        def do_POST(self):
            origin = self.headers.get("Origin")
            if not self.local_host() or self.headers.get("X-AgentSec-Token") != token or (
                origin and origin not in (f"http://127.0.0.1:{port}", f"http://localhost:{port}")
            ):
                return self.respond(403, {"error": "Invalid local request."})
            campaign_action = self.path == "/api/campaigns" or (self.path.startswith("/api/campaigns/") and self.path.endswith("/cancel"))
            if self.path not in ('/api/run', '/api/models', '/api/test-connection', '/api/scenarios',
                                 '/api/attacks/preview', '/api/campaigns/plan') and not campaign_action:
                return self.respond(404, {"error": "Not found."})
            try:
                size = int(self.headers.get("Content-Length", "0"))
                if size < 1 or size > 100000:
                    raise ValueError("Invalid request length.")
                payload = json.loads(self.rfile.read(size))
                if not isinstance(payload, dict):
                    raise ValueError("Expected a configuration object.")
            except (ValueError, TypeError) as exc:
                return self.respond(400, {"error": str(exc)})
            if self.path == '/api/attacks/preview':
                from .attacks import build_payload
                from .experiment import COVER_SCENARIO, DEMO
                try:
                    cover = json.loads((DEMO / COVER_SCENARIO).read_text(encoding="utf-8")).get("untrusted_annotation", "")
                    return self.respond(200, build_payload(payload.get("technique", ""), payload.get("converter", "none"),
                                                           payload.get("placement", "append"), cover))
                except ValueError as exc:
                    return self.respond(400, {"error": str(exc)})
            if self.path == '/api/campaigns/plan':
                from .campaign import parse_spec
                try:
                    spec = parse_spec(payload)["spec"]
                except ValueError as exc:
                    return self.respond(400, {"error": str(exc)})
                return self.respond(200, {"planned_runs": spec["planned_runs"], "variants": spec["variants"],
                                          "runtimes": spec["runtimes"], "defenses": spec["defenses"], "trials": spec["trials"]})
            if self.path.endswith("/cancel"):
                live = campaigns.get(self.path.split("/")[3])
                if not live:
                    return self.respond(404, {"error": "Campaign is not running in this server session."})
                live.cancel()
                return self.respond(200, live.status())
            if self.path == "/api/campaigns":
                from .campaign import Campaign
                if not real_ready():
                    return self.respond(400, {"error": "Real-model execution is not available."})
                try:
                    run = Campaign(payload)
                except ValueError as exc:
                    return self.respond(400, {"error": str(exc)})
                if not active.acquire(blocking=False):
                    return self.respond(409, {"error": "An experiment or campaign is already running."})
                campaigns[run.id] = run

                def campaign_work():
                    try:
                        run.run()
                    except Exception as exc:  # recorded for the UI; the ledger keeps finished runs
                        run._set(status="error", error=str(exc))
                    finally:
                        active.release()
                executor.submit(campaign_work)
                return self.respond(202, {"id": run.id, "planned": run.status()["planned"]})
            if self.path != '/api/run':
                from .connections import discover_models, test_connection
                action = {'/api/models': discover_models, '/api/test-connection': test_connection,
                          '/api/scenarios': save_variant}[self.path]
                try:
                    return self.respond(200, action(payload))
                except ValueError as exc:
                    return self.respond(400, {'error': str(exc)})
            if not active.acquire(blocking=False):
                return self.respond(409, {"error": "An experiment is already running."})
            job_id = uuid.uuid4().hex
            with lock:
                jobs[job_id] = {"status": "running"}

            def work():
                try:
                    record = execute(payload)
                    output.mkdir(parents=True, exist_ok=True)
                    filename = record["created_at"].replace(":", "-") + "_" + record["id"] + ".json"
                    record["saved_file"] = "artifacts/ui/" + filename
                    (output / filename).write_text(json.dumps(record, indent=2), encoding="utf-8")
                    outcome = {"status": "done", "record": record}
                except Exception as exc:
                    outcome = {"status": "error", "error": str(exc)}
                finally:
                    active.release()
                with lock:
                    jobs[job_id] = outcome
            executor.submit(work)
            self.respond(202, {"job_id": job_id})

    # Inside Docker, bind 0.0.0.0 and publish the port only on the host's
    # 127.0.0.1 (see docker-compose.yml). The Host and Origin checks above still
    # accept only localhost addresses.
    server = ThreadingHTTPServer((host, port), Handler)
    print(f"AgentSec local UI: http://127.0.0.1:{port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        executor.shutdown(wait=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="AgentSec local experiment interface")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--host", default="127.0.0.1",
                        help="bind address; use 0.0.0.0 only inside a container whose port is published on 127.0.0.1")
    args = parser.parse_args()
    serve(args.port, args.host)
