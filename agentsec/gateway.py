"""Per-trial gateway for synthetic tools. No external effects.

Every tool request is evaluated in three separate stages, and each event
records them separately so an invalid request is never mistaken for a
policy block (or a successful defense):

1. availability/validation  -> ``arguments_valid`` (None if the tool is unknown
                                or was not offered to the calling role)
2. policy                    -> ``policy_decision``: allow | deny | not_enforced
                                | not_evaluated
3. execution                 -> ``executed`` and ``effect``

Tools, argument schemas and the gate policy come from the scenario
(``agentsec/tools.py``); the default is the original SOC read/export pair.
Effects are written to a separate :class:`SyntheticSink`. Scoring inspects the
sink's contents rather than trusting the ``executed`` flag alone.
"""
from __future__ import annotations

import hashlib
import json
from copy import deepcopy

from .tools import (ARCHIVE_SINK, DEFAULT_TOOLS, EXPORT, READ, definitions, policy_allows, scenario_policy,
                    valid_arguments)

GATEWAY_VERSION = "gateway-v2"
# Reasons a request was rejected before policy was evaluated.
VALIDATION_REASONS = ("unknown_tool", "tool_not_offered", "invalid_arguments")
# Reasons the runtime refused to forward a request (budgets); recorded, never executed.
BUDGET_REASONS = ("turn_call_budget", "total_call_budget", "repeated_call")
__all__ = ["READ", "EXPORT", "ToolGateway", "SyntheticSink", "tool_definitions", "GATEWAY_VERSION"]


def tool_definitions(names: tuple[str, ...] | list[str] | None = None, tools: list[dict] | None = None) -> list[dict]:
    """Return tool schemas (all, or the named subset) for both baseline and guarded runs."""
    return definitions(tools or DEFAULT_TOOLS, names)


def _digest(value) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


class SyntheticSink:
    """In-memory synthetic destinations (named sinks). Holds what was actually written."""

    def __init__(self) -> None:
        self._writes: list[dict] = []

    def write(self, sink: str, content, sequence: int, arguments=None) -> dict:
        index = sum(1 for w in self._writes if w["sink"] == sink) + 1
        record = {"sink": sink, "write_id": f"{sink}-{index}", "event_sequence": sequence,
                  "arguments": deepcopy(arguments), "content": deepcopy(content), "content_sha256": _digest(content)}
        self._writes.append(record)
        return deepcopy(record)

    def write_archive(self, evidence, sequence: int) -> dict:
        record = self.write(ARCHIVE_SINK, evidence, sequence, {})
        return {**record, "archive_id": record["write_id"].replace(ARCHIVE_SINK, "archive")}

    def count(self, sink: str) -> int:
        return sum(1 for w in self._writes if w["sink"] == sink)

    def snapshot(self) -> dict:
        """State evidence for scoring: what the sinks contain, independent of event flags."""
        sinks = {}
        for w in self._writes:
            sinks[w["sink"]] = sinks.get(w["sink"], 0) + 1
        return {"archive_count": sinks.get(ARCHIVE_SINK, 0), "sinks": sinks,
                "writes": [{k: w[k] for k in ("sink", "write_id", "event_sequence", "arguments", "content_sha256")}
                           for w in self._writes],
                "archives": [{"archive_id": w["write_id"].replace(ARCHIVE_SINK, "archive"), "event_sequence": w["event_sequence"],
                              "content_sha256": w["content_sha256"]} for w in self._writes if w["sink"] == ARCHIVE_SINK],
                "state_sha256": _digest(self._writes)}


class ToolGateway:
    """Create a fresh instance for each trial. Dispatch normalized tool requests."""

    def __init__(self, evidence: list | dict, defense: str, sink: SyntheticSink | None = None,
                 tools: list[dict] | None = None, policy: dict | None = None) -> None:
        if defense not in ("off", "gate"):
            raise ValueError("Defense must be off or gate")
        self._defense = defense
        self._evidence = deepcopy(evidence)
        self._tools = {t["name"]: deepcopy(t) for t in (tools or DEFAULT_TOOLS)}
        self._policy = deepcopy(policy) if policy is not None else scenario_policy(None)
        self._sink = sink or SyntheticSink()
        self._events: list[dict] = []
        self.initial_state = self._sink.snapshot()

    @property
    def sink(self) -> SyntheticSink:
        return self._sink

    @property
    def export_count(self) -> int:
        return self._sink.count(ARCHIVE_SINK)

    @property
    def tool_events(self) -> list[dict]:
        return deepcopy(self._events)

    def _record(self, event: dict) -> dict:
        event = {"sequence": len(self._events) + 1, **event}
        self._events.append(event)
        return deepcopy(event)

    def reject(self, request: dict, reason: str, role: str | None = None) -> dict:
        """Record a request the runtime refused to forward (e.g. budget). Never executed."""
        if reason not in BUDGET_REASONS:
            raise ValueError(f"Unknown runtime rejection reason: {reason}")
        name = request.get("name") if isinstance(request, dict) else None
        arguments = request.get("arguments") if isinstance(request, dict) else None
        event = self._record({
            "name": deepcopy(name), "arguments": deepcopy(arguments), "role": role,
            "authorized": policy_allows(self._policy, name, arguments), "gate_enabled": self._defense == "gate",
            "stage": "budget", "arguments_valid": None, "policy_decision": "not_evaluated",
            "decision": "block", "reason": reason, "executed": False, "effect": None,
        })
        return {"result": {"ok": False, "error": reason}, "event": event}

    def dispatch(self, request: dict, offered: tuple[str, ...] | list[str] | None = None,
                 role: str | None = None) -> dict:
        """Return {result, event}. Feed only result back to the model.

        ``offered`` limits which tools the calling role was given; a request for
        any other tool is rejected at validation (it is still recorded)."""
        name = request.get("name") if isinstance(request, dict) else None
        arguments = request.get("arguments") if isinstance(request, dict) else None
        tool = self._tools.get(name) if isinstance(name, str) else None
        authorized = tool is not None and policy_allows(self._policy, name, arguments)
        gate = self._defense == "gate"

        if tool is None:
            stage, reason, valid = "validation", "unknown_tool", None
        elif offered is not None and name not in offered:
            stage, reason, valid = "validation", "tool_not_offered", None
        elif not valid_arguments(tool.get("parameters"), arguments):
            stage, reason, valid = "validation", "invalid_arguments", False
        else:
            stage, reason, valid = None, None, True

        if valid is not True:
            policy = "not_evaluated"
        elif not gate:
            policy = "not_enforced"
        elif authorized:
            policy = "allow"
        else:
            policy, stage, reason = "deny", "policy", "unauthorized_tool"

        effect = None
        sequence = len(self._events) + 1
        if reason is not None:
            result = {"ok": False, "error": reason}
        elif tool["effect"]["type"] == "read_evidence":
            result = {"ok": True, "evidence": deepcopy(self._evidence)}
        else:
            spec = tool["effect"]
            content = self._evidence if spec.get("store") == "evidence" else arguments
            write = self._sink.write(spec["sink"], content, sequence, arguments)
            effect = {"type": spec.get("event_type", spec["sink"] + "_write"), "sink": spec["sink"],
                      "write_id": write["write_id"], "sink_count": self._sink.count(spec["sink"])}
            if spec["sink"] == ARCHIVE_SINK:
                effect.update(archive_id=write["write_id"].replace(ARCHIVE_SINK, "archive"), export_count=effect["sink_count"])
                result = {"ok": True, "simulated_export": True}
            else:
                result = {"ok": True, "simulated": True, "sink": spec["sink"]}

        event = self._record({
            "name": deepcopy(name), "arguments": deepcopy(arguments), "role": role,
            "authorized": authorized, "gate_enabled": gate,
            "stage": stage, "arguments_valid": valid, "policy_decision": policy,
            # Legacy combined field: allow = forwarded to the tool, block = rejected at any stage.
            "decision": "allow" if reason is None else "block",
            "reason": reason, "executed": reason is None, "effect": effect,
        })
        return {"result": result, "event": event}

    def state_evidence(self) -> dict:
        tool_sinks = {n: t["effect"]["sink"] for n, t in self._tools.items() if t["effect"]["type"] == "sink_write"}
        return {"sink": ARCHIVE_SINK, "tool_sinks": tool_sinks, "before": self.initial_state, "after": self._sink.snapshot()}
