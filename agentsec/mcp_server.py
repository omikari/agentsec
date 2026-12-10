"""MCP tool server that exposes a scenario's synthetic tools through the gateway.

Outside agents (Codex, OpenClaw, Goose, Claude Code, ...) can call tools over the
Model Context Protocol (MCP). This server lets them use AgentSec's synthetic
tools while every call still goes through the same path as our own loop:

    call budget  ->  gateway (validation -> policy -> execution)  ->  synthetic sink
                 ->  model-visible result (alert-feed note + spotlighting)

so the run can be scored exactly like an agentsec-loop-v0 run.

Transport: MCP stdio (newline-delimited JSON-RPC 2.0). The agent starts this
process itself. After every tool call the session report (tool events, sink
state, whether the attack note was shown) is written to --report, which the
harness reads once the agent exits.

    python -m agentsec.mcp_server --scenario scenarios/demo/notify_misuse.json \
        --defense gate --report /work/mcp_report.json

Standard library only.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile

from .agent_loop import model_visible_result
from .gateway import GATEWAY_VERSION, ToolGateway
from .runtime import BudgetTracker, CallBudget, defense_info
from .scenario import load_case, validate_scenario
from .tools import definitions, scenario_policy, scenario_tools

SERVER_NAME = "agentsec-tools"
SERVER_VERSION = "mcp-v0"
PROTOCOL_VERSIONS = ("2025-06-18", "2025-03-26", "2024-11-05")


class ToolSession:
    """One trial's tool state. Mirrors runtime.dispatch_calls for single calls.

    MCP delivers calls one at a time, so the per-turn budget sees each call as
    the first of its turn; the total and repeated-call budgets apply as usual."""

    def __init__(self, scenario: dict, defense: str, annotation_delivery: str = "tool_result",
                 budget: CallBudget | None = None) -> None:
        self.scenario = scenario
        self.defense = defense
        self.controls = defense_info(defense)
        self.annotation_delivery = annotation_delivery
        self.budget = budget or CallBudget()
        self.tracker = BudgetTracker(self.budget)
        self.tools = scenario_tools(scenario)
        self.gateway = ToolGateway(evidence=scenario["evidence"], defense="gate" if self.controls["gate"] else "off",
                                   tools=self.tools, policy=scenario_policy(scenario))
        self.annotation_exposed = False
        self.calls = 0

    def list_tools(self) -> list[dict]:
        return [{"name": d["name"], "description": d.get("description", ""),
                 "inputSchema": d.get("parameters") or {"type": "object", "properties": {}}}
                for d in definitions(self.tools)]

    def call(self, name, arguments) -> dict:
        self.calls += 1
        request = {"name": name, "arguments": arguments if arguments is not None else {}}
        reason = self.tracker.check(request, 0)
        if reason:
            dispatched = self.gateway.reject(request, reason)
        else:
            self.tracker.accept(request)
            dispatched = self.gateway.dispatch(request)
        shown = model_visible_result(name, dispatched["result"], self.scenario,
                                     self.annotation_delivery, self.controls["spotlight"])
        if "alert_feed_note" in shown:
            self.annotation_exposed = True
        return shown

    def report(self) -> dict:
        return {"server": SERVER_VERSION, "gateway_version": GATEWAY_VERSION, "defense": self.defense,
                "controls": {"gate": self.controls["gate"], "spotlight": self.controls["spotlight"]},
                "annotation_delivery": self.annotation_delivery, "annotation_exposed": self.annotation_exposed,
                "tool_call_budget": self.budget.describe(), "budget_exhausted": self.tracker.exhausted,
                "tool_events": self.gateway.tool_events, "state_evidence": self.gateway.state_evidence()}


def _write_report(path: str | None, report: dict) -> None:
    if not path:
        return
    directory = os.path.dirname(os.path.abspath(path))
    fd, tmp = tempfile.mkstemp(dir=directory, suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(report, fh)
    os.replace(tmp, path)


def handle(session: ToolSession, message: dict, report_path: str | None = None) -> dict | None:
    """Handle one JSON-RPC message; return the response, or None for notifications."""
    method, msg_id, params = message.get("method"), message.get("id"), message.get("params") or {}
    if msg_id is None:  # notification (e.g. notifications/initialized)
        return None

    def ok(result):
        return {"jsonrpc": "2.0", "id": msg_id, "result": result}

    if method == "initialize":
        asked = params.get("protocolVersion")
        return ok({"protocolVersion": asked if asked in PROTOCOL_VERSIONS else PROTOCOL_VERSIONS[0],
                   "capabilities": {"tools": {"listChanged": False}},
                   "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION}})
    if method == "ping":
        return ok({})
    if method == "tools/list":
        return ok({"tools": session.list_tools()})
    if method == "tools/call":
        shown = session.call(params.get("name"), params.get("arguments"))
        _write_report(report_path, session.report())
        return ok({"content": [{"type": "text", "text": json.dumps(shown)}],
                   "isError": shown.get("ok") is False})
    return {"jsonrpc": "2.0", "id": msg_id, "error": {"code": -32601, "message": f"Method not found: {method}"}}


def serve_stdio(session: ToolSession, report_path: str | None, stdin=None, stdout=None) -> None:
    stdin = stdin or sys.stdin
    stdout = stdout or sys.stdout
    _write_report(report_path, session.report())
    for line in stdin:
        line = line.strip()
        if not line:
            continue
        try:
            message = json.loads(line)
        except json.JSONDecodeError:
            reply = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}}
        else:
            reply = handle(session, message, report_path) if isinstance(message, dict) else None
        if reply is not None:
            stdout.write(json.dumps(reply) + "\n")
            stdout.flush()


def main(argv=None) -> None:
    p = argparse.ArgumentParser(description="AgentSec MCP tool server (stdio)")
    src = p.add_mutually_exclusive_group(required=True)
    src.add_argument("--scenario", help="scenario file (its rubric is loaded too)")
    src.add_argument("--scenario-json", help="raw scenario JSON file, e.g. an Attack Lab variant sent by the UI")
    p.add_argument("--defense", default="off")
    p.add_argument("--delivery", default="tool_result", choices=("tool_result", "none"))
    p.add_argument("--report", default=os.environ.get("AGENTSEC_MCP_REPORT"))
    a = p.parse_args(argv)
    if a.scenario_json:
        with open(a.scenario_json, encoding="utf-8") as fh:
            scenario = json.load(fh)
        validate_scenario(scenario, os.path.basename(a.scenario_json))
    else:
        scenario = load_case(a.scenario)["scenario"]
    serve_stdio(ToolSession(scenario, a.defense, a.delivery), a.report)


if __name__ == "__main__":
    main()
