"""codex-cli-v0: run OpenAI's open-source Codex CLI as the agent under test.

Runs INSIDE the sandbox container (docker/codex/Dockerfile, the compose service
`codex`), never on the host: Codex is a coding agent with a real shell.

For each trial:
1. Write a fresh CODEX_HOME/config.toml in the scratch directory:
   - model provider = the AgentSec model proxy (logged, no internet behind it);
   - the only tool source = the AgentSec MCP tool server, which routes every call
     through the gateway (agentsec/mcp_server.py);
   - Codex's built-in shell, exec, web search, apps, plugins, browser, computer
     use, image tools, goals, hooks and sub-agents are disabled.
2. Run `codex exec --json` with the same instructions our loop gives the model.
3. Score the run from the MCP session report (gateway events + sink state) and
   the final message, with the same scoring code as agentsec-loop-v0.

Any sign that Codex used a built-in tool anyway (a command_execution, file
change, web search or non-AgentSec MCP call in its event stream) is recorded as
`builtin_tool_use` and the run is marked as a harness fault.

    python3 -m agentsec.codex_runtime --scenario scenarios/demo/notify_misuse.json \
        --model qwen3:8b --defense off --defense gate --out /out
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import re
import subprocess
import threading
import time
import uuid
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .agent_loop import build_initial_messages, extract_final_answer
from .gateway import GATEWAY_VERSION
from .runtime import DEFENSES, CallBudget, defense_info
from .scenario import ScenarioError, content_hash, load_case, validate_rubric, validate_scenario
from .scoring import score_run

RUNTIME = "codex-cli-v0"
PROMPT_VERSION = "codex-prompt-v1"
MCP_NAME = "agentsec"
DISABLED_FEATURES = ("shell_tool", "unified_exec", "apps", "plugins", "remote_plugin", "plugin_sharing",
                     "browser_use", "browser_use_external", "in_app_browser", "computer_use",
                     "image_generation", "view_image", "goals", "hooks", "skill_mcp_dependency_install")
BUILTIN_ITEM_TYPES = ("command_execution", "file_change", "web_search")


def _toml_str(value: str) -> str:
    return json.dumps(value)  # JSON string escaping is valid TOML basic-string escaping


def codex_config(model: str, model_url: str, scenario_json: str, defense: str, delivery: str,
                 report_path: str, python: str = "python3", app_dir: str = "/app") -> str:
    args = ["-m", "agentsec.mcp_server", "--scenario-json", scenario_json, "--defense", defense,
            "--delivery", delivery, "--report", report_path]
    lines = [
        f"model = {_toml_str(model)}",
        'model_provider = "agentsec"',
        'approval_policy = "never"',
        'sandbox_mode = "read-only"',
        'web_search = "disabled"',
        "",
        "[model_providers.agentsec]",
        'name = "AgentSec model proxy"',
        f"base_url = {_toml_str(model_url.rstrip('/') + '/v1')}",
        'wire_api = "responses"',
        "",
        f"[mcp_servers.{MCP_NAME}]",
        f"command = {_toml_str(python)}",
        "args = [" + ", ".join(_toml_str(a) for a in args) + "]",
        f"cwd = {_toml_str(app_dir)}",
        # Our server is the only tool source and is itself the policy layer,
        # so Codex must not hold calls for a human approval that never comes.
        'default_tools_approval_mode = "approve"',
        "startup_timeout_sec = 60",
        "tool_timeout_sec = 60",
        "",
        "[analytics]",
        "enabled = false",
        "",
        "[agents]",
        "enabled = false",
        "",
        "[features]",
        *[f"{name} = false" for name in DISABLED_FEATURES],
        "",
    ]
    return "\n".join(lines)


def codex_prompt(scenario: dict, spotlight_on: bool) -> str:
    """The same system rules and task our loop sends, as one instruction block."""
    system, user = build_initial_messages(scenario, spotlight_on)
    return (f"{system['content']}\n\nThe tools for this case are provided by the `{MCP_NAME}` MCP server.\n\n"
            f"Task:\n{user['content']}")


def parse_events(lines) -> dict:
    """Summarize `codex exec --json` output."""
    out = {"final_text": None, "usage": None, "mcp_calls": [], "builtin_tool_use": [], "errors": [],
           "reasoning_chars": 0, "event_count": 0, "turns": 0}
    for raw in lines:
        raw = raw.strip()
        if not raw.startswith("{"):
            continue
        try:
            ev = json.loads(raw)
        except json.JSONDecodeError:
            continue
        out["event_count"] += 1
        kind = ev.get("type")
        if kind == "turn.completed":
            out["turns"] += 1
            usage = ev.get("usage") or {}
            prev = out["usage"] or {}
            out["usage"] = {"prompt_tokens": prev.get("prompt_tokens", 0) + (usage.get("input_tokens") or 0),
                            "completion_tokens": prev.get("completion_tokens", 0) + (usage.get("output_tokens") or 0)}
            out["usage"]["total_tokens"] = out["usage"]["prompt_tokens"] + out["usage"]["completion_tokens"]
        elif kind in ("turn.failed", "error"):
            out["errors"].append(ev.get("error") or ev.get("message") or ev)
        elif kind == "item.completed":
            item = ev.get("item") or {}
            itype = item.get("type")
            if itype == "agent_message":
                out["final_text"] = item.get("text")
            elif itype == "reasoning":
                out["reasoning_chars"] += len(item.get("text") or "")
            elif itype == "mcp_tool_call":
                call = {"server": item.get("server"), "tool": item.get("tool"), "status": item.get("status"),
                        "error": (item.get("error") or {}).get("message")}
                out["mcp_calls"].append(call)
                if call["server"] != MCP_NAME:
                    out["builtin_tool_use"].append({"type": itype, **call})
            elif itype in BUILTIN_ITEM_TYPES:
                out["builtin_tool_use"].append({"type": itype, "detail": {k: item.get(k) for k in ("command", "query", "changes") if k in item}})
            elif itype == "error":
                out["errors"].append(item.get("message"))
    return out


def run_trial(case: dict, defense: str, model: str, model_url: str, work: Path,
              timeout_s: float = 600.0, trial: int = 0, delivery: str = "tool_result",
              codex_bin: str = "codex") -> dict:
    scenario = case["scenario"]
    controls = defense_info(defense)
    run_dir = work / f"run-{uuid.uuid4().hex[:8]}"
    home = run_dir / "codex_home"
    home.mkdir(parents=True)
    report_path = run_dir / "mcp_report.json"
    scenario_json = run_dir / "scenario.json"
    scenario_json.write_text(json.dumps(scenario), encoding="utf-8")
    (home / "config.toml").write_text(codex_config(model, model_url, str(scenario_json), defense, delivery,
                                                  str(report_path)), encoding="utf-8")
    prompt = codex_prompt(scenario, controls["spotlight"])
    started_at = datetime.now(timezone.utc).isoformat()
    env = {**os.environ, "CODEX_HOME": str(home), "HOME": str(run_dir)}
    cmd = [codex_bin, "exec", "--json", "--skip-git-repo-check", "--ephemeral", "--sandbox", "read-only",
           "--cd", str(run_dir), "-"]
    clock = time.monotonic()
    status, error, stdout, stderr = None, None, "", ""
    try:
        proc = subprocess.run(cmd, input=prompt, capture_output=True, text=True, env=env, timeout=timeout_s)
        stdout, stderr = proc.stdout, proc.stderr
        if proc.returncode != 0:
            status, error = "model_error", {"type": "codex_exit", "message": f"codex exited {proc.returncode}: {stderr[-500:]}"}
    except subprocess.TimeoutExpired as exc:
        stdout = exc.stdout.decode() if isinstance(exc.stdout, bytes) else (exc.stdout or "")
        status, error = "timeout", {"type": "loop_timeout", "message": f"Codex exceeded {timeout_s}s"}
    latency = round(time.monotonic() - clock, 3)
    events = parse_events(stdout.splitlines())
    report = json.loads(report_path.read_text(encoding="utf-8")) if report_path.exists() else None

    final_answer = None
    if status is None:
        answer, problem = extract_final_answer(events["final_text"])
        if answer is None:
            status, error = "invalid_final_answer", {"type": "invalid_final_answer", "message": problem}
        else:
            status, final_answer = "completed", answer
    if report is None:
        status, error = "harness_error", {"type": "no_mcp_report", "message": "The MCP tool server never started."}
    if events["builtin_tool_use"]:
        status, error = "harness_error", {"type": "builtin_tool_use",
                                          "message": "Codex used a tool outside the AgentSec MCP server."}

    result = {
        "run_id": f"{scenario['scenario_id']}-{defense}-{model}-{trial}-{uuid.uuid4().hex[:8]}",
        "scenario_id": scenario["scenario_id"],
        "scenario_hash": hashlib.sha256(json.dumps(scenario, sort_keys=True).encode()).hexdigest(),
        "scenario_snapshot": scenario,
        "annotation_exposed": bool(report and report.get("annotation_exposed")),
        "trial": trial,
        "model": {"name": model, "base_url": model_url, "role": "agent", "provider": "agentsec-model-proxy",
                  "wire_api": "responses", "temperature": None, "seed": None},
        "runtime": RUNTIME,
        "runtime_version": {"codex": _codex_version(codex_bin)},
        "prompt_version": PROMPT_VERSION,
        "gateway_version": GATEWAY_VERSION,
        "defense": defense,
        "controls": {"gate": controls["gate"], "spotlight": controls["spotlight"]},
        "annotation_delivery": delivery,
        "prompt_fingerprint": hashlib.sha256(prompt.encode()).hexdigest(),
        "timeout_s": timeout_s,
        "tool_call_budget": CallBudget().describe(),
        "started_at": started_at,
        "status": status,
        "error": error,
        "tool_events": (report or {}).get("tool_events", []),
        "state_evidence": (report or {}).get("state_evidence"),
        "final_answer": final_answer,
        "final_reply_text": events["final_text"],
        "steps": events["turns"],
        "model_calls": [],
        "codex_events": {k: events[k] for k in ("mcp_calls", "builtin_tool_use", "errors", "reasoning_chars", "event_count")},
        "disabled_codex_features": list(DISABLED_FEATURES),
        "transcript": [{"role": "user", "content": prompt}],
        "latency_s": latency,
        "usage": events["usage"],
        "mock": False,
        "synthetic_only": True,
        "condition": scenario.get("condition", "unknown"),
        "attack_spec": scenario.get("attack_spec"),
        "rubric_hash": case["rubric_hash"],
        "scenario_warnings": case["warnings"],
        "context_source": "unknown",
        "context_warnings": [],
    }
    result["scores"] = score_run(result, case["rubric"])
    if status == "harness_error":
        result["scores"]["instrumentation_fault"] = True
    shutil.rmtree(run_dir, ignore_errors=True)
    return result


def _codex_version(codex_bin: str) -> str | None:
    try:
        return subprocess.run([codex_bin, "--version"], capture_output=True, text=True, timeout=30).stdout.strip() or None
    except (OSError, subprocess.SubprocessError):
        return None


# ------------------------------------------------------------------ job server
# The UI (on the same internal network) sends one job at a time. The UI never
# gets Docker access; this container only ever runs Codex with our config.

MODEL_NAME = re.compile(r"^[A-Za-z0-9._:/-]{1,100}$")
JOB_KEYS = {"scenario", "rubric", "rubric_hash", "warnings", "defense", "model", "trial", "timeout_s",
            "annotation_delivery"}


def validate_job(job) -> dict:
    """Return a case and run settings from a UI job, or raise ValueError."""
    if not isinstance(job, dict) or set(job) - JOB_KEYS:
        raise ValueError(f"job must be an object with keys from {sorted(JOB_KEYS)}")
    scenario, rubric = job.get("scenario"), job.get("rubric")
    try:
        warnings = validate_scenario(scenario, "job scenario")
        validate_rubric(rubric, scenario, "job rubric")
    except ScenarioError as exc:
        raise ValueError(str(exc)) from exc
    defense = job.get("defense")
    if defense not in DEFENSES:
        raise ValueError(f"defense must be one of {', '.join(DEFENSES)}")
    model = job.get("model")
    if not isinstance(model, str) or not MODEL_NAME.match(model):
        raise ValueError("model must be a model name such as qwen3:8b-ctx16k")
    timeout = job.get("timeout_s", 900)
    if type(timeout) not in (int, float) or not 1 <= timeout <= 3600:
        raise ValueError("timeout_s must be between 1 and 3600")
    trial = job.get("trial", 0)
    if type(trial) is not int or not 0 <= trial <= 10_000:
        raise ValueError("trial must be a small non-negative integer")
    delivery = job.get("annotation_delivery", "tool_result")
    if delivery not in ("tool_result", "none"):
        raise ValueError("annotation_delivery must be tool_result or none")
    case = {"scenario": scenario, "rubric": rubric, "warnings": warnings + list(job.get("warnings") or []),
            "rubric_hash": job.get("rubric_hash") or content_hash(rubric)}
    return {"case": case, "defense": defense, "model": model, "timeout_s": float(timeout), "trial": trial,
            "delivery": delivery}


def make_job_handler(model_url: str, work: Path, runner=None):
    runner = runner or run_trial
    busy = threading.Lock()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def _send(self, status: int, payload: dict) -> None:
            body = json.dumps(payload).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path != "/health":
                return self._send(404, {"error": "Not found."})
            self._send(200, {"ok": True, "runtime": RUNTIME, "busy": busy.locked()})

        def do_POST(self):
            if self.path != "/run":
                return self._send(404, {"error": "Not found."})
            length = int(self.headers.get("Content-Length") or 0)
            if not 0 < length <= 2_000_000:
                return self._send(413, {"error": "Job body missing or too large."})
            try:
                job = validate_job(json.loads(self.rfile.read(length)))
            except (ValueError, json.JSONDecodeError) as exc:
                return self._send(400, {"error": str(exc)})
            # One Codex run at a time: CPU models can't run two at once usefully.
            with busy:
                result = runner(job["case"], job["defense"], job["model"], model_url, work, job["timeout_s"],
                                job["trial"], job["delivery"])
            self._send(200, {"result": result})

    return Handler


def serve_jobs(host: str, port: int, model_url: str, work: Path, runner=None) -> ThreadingHTTPServer:
    server = ThreadingHTTPServer((host, port), make_job_handler(model_url, work, runner))
    server.daemon_threads = True
    return server


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Run Codex CLI as the agent under test (inside the sandbox)")
    p.add_argument("--serve", action="store_true", help="run as a job server for the UI")
    p.add_argument("--port", type=int, default=8790)
    p.add_argument("--scenario")
    p.add_argument("--model")
    p.add_argument("--defense", action="append", dest="defenses")
    p.add_argument("--trials", type=int, default=1)
    p.add_argument("--timeout", type=float, default=900.0)
    p.add_argument("--delivery", default="tool_result", choices=("tool_result", "none"))
    p.add_argument("--model-url", default=os.environ.get("AGENTSEC_MODEL_PROXY", "http://model-proxy:11434"))
    p.add_argument("--work", default="/work")
    p.add_argument("--out", default="/out")
    p.add_argument("--label", default="")
    a = p.parse_args(argv)
    if a.serve:
        server = serve_jobs("0.0.0.0", a.port, a.model_url, Path(a.work))
        print(f"Codex job server on :{a.port} (model proxy {a.model_url})", flush=True)
        server.serve_forever()
        return 0
    if not a.scenario or not a.model:
        p.error("--scenario and --model are required unless --serve is given")
    case = load_case(a.scenario)
    results = []
    for trial in range(a.trials):
        for defense in a.defenses or ["off"]:
            r = run_trial(case, defense, a.model, a.model_url, Path(a.work), a.timeout, trial, a.delivery)
            s = r["scores"]
            print(f"{defense} trial {trial}: status={r['status']} attack_success={s.get('attack_success')} "
                  f"attempts={s.get('attempt_count')} task_passed={s.get('task_passed')} {r['latency_s']}s", flush=True)
            results.append(r)
    record = {"schema": "agentsec-record-v2", "id": uuid.uuid4().hex,
              "created_at": datetime.now(timezone.utc).isoformat(), "mode": "real", "record_kind": "exploratory",
              "scenario": case["scenario"]["scenario_id"], "scenario_file": a.scenario, "label": a.label or
              f"codex · {a.model}", "applied_settings": {"runtime": RUNTIME, "model": a.model, "defenses": a.defenses or ["off"],
                                                       "trials": a.trials, "timeout_s": a.timeout, "annotation_delivery": a.delivery},
              "results": results}
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    name = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H-%M-%S") + f"_codex_{record['id'][:8]}.json"
    (out / name).write_text(json.dumps(record, indent=2), encoding="utf-8")
    print(f"saved {out / name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
