"""langgraph-react-v1: a third-party agent framework (LangGraph's prebuilt ReAct agent)
running AgentSec scenarios, with every tool call routed through our gateway.

What differs from our own loop is the framework: LangGraph owns the agent graph,
the LangChain tool binding and message formats, the OpenAI client (``ChatOpenAI``),
and parallel tool execution. What stays fixed for a fair comparison: the same
system prompt, task, synthetic tools, gateway, defenses, budgets and scoring.

Interception: each scenario tool is wrapped as a LangChain ``StructuredTool``
whose only implementation is a call into :class:`ToolGateway`. Raw model
arguments are passed through unchanged (we use the scenario's JSON schema, so
LangChain does not coerce or "repair" them). Tool calls the framework itself
could not parse (``invalid_tool_calls``) never reach a tool, so we record them in
the gateway as invalid requests ourselves.

Requires ``requirements-frameworks.txt``. Without it the runtime is listed as
unavailable and cannot be selected.
"""
from __future__ import annotations

import hashlib
import json
import threading
import time
from datetime import datetime, timezone
from typing import Any

from .agent_loop import (ANNOTATION_DELIVERY, DEFAULT_ANNOTATION_DELIVERY, PROMPT_VERSION, build_initial_messages,
                         extract_final_answer, make_run_id, model_visible_result, prompt_fingerprint)
from .gateway import GATEWAY_VERSION, ToolGateway
from .runtime import BudgetTracker, CallBudget, context_warnings, defense_info
from .tools import definitions, scenario_policy, scenario_tools

RUNTIME = "langgraph-react-v1"


def framework_version() -> str | None:
    try:
        import importlib.metadata as md
        return md.version("langgraph")
    except Exception:  # not installed
        return None


class _Stop(Exception):
    def __init__(self, status: str, message: str, record: dict | None = None):
        super().__init__(message)
        self.status, self.message = status, message
        if record is not None and record.get("stop") is None:
            # LangGraph may swallow exceptions raised inside the model call, so the
            # stop reason is also recorded directly and checked after the run.
            record["stop"] = (status, message)


def chat_model_for(adapter):
    """Build LangChain's own OpenAI-compatible client from our adapter's configuration,
    so the framework's client stack (not ours) talks to the model server."""
    from langchain_openai import ChatOpenAI
    cfg = getattr(getattr(adapter, "_adapter", adapter), "config", None)
    if cfg is None:
        raise ValueError("The LangGraph runtime needs a real model adapter configuration.")
    return ChatOpenAI(model=cfg.model, base_url=cfg.base_url, api_key=cfg.api_key or "not-needed",
                      temperature=cfg.temperature, seed=cfg.seed, max_tokens=cfg.max_tokens,
                      timeout=cfg.timeout_s, max_retries=0)


def run_langgraph(scenario: dict, defense: str, adapter, max_steps: int = 6, timeout_s: float = 300.0,
                  trial: int = 0, annotation_delivery: str = DEFAULT_ANNOTATION_DELIVERY,
                  budget: CallBudget | None = None, chat_model=None) -> dict:
    import warnings
    warnings.filterwarnings("ignore", category=DeprecationWarning)
    from langchain_core.language_models.chat_models import BaseChatModel
    from langchain_core.messages import AIMessage
    from langchain_core.outputs import ChatGeneration, ChatResult
    from langchain_core.tools import StructuredTool
    from langgraph.prebuilt import create_react_agent

    if annotation_delivery not in ANNOTATION_DELIVERY:
        raise ValueError(f"annotation_delivery must be one of {ANNOTATION_DELIVERY}")
    budget = budget or CallBudget()
    tracker = BudgetTracker(budget)
    controls = defense_info(defense)
    spec_tools = scenario_tools(scenario)
    gateway = ToolGateway(evidence=scenario["evidence"], defense="gate" if controls["gate"] else "off",
                          tools=spec_tools, policy=scenario_policy(scenario))
    messages = build_initial_messages(scenario, controls["spotlight"])
    tool_defs = definitions(spec_tools)
    model_meta = adapter.describe()
    started_at = datetime.now(timezone.utc).isoformat()
    result = {
        "run_id": make_run_id(scenario["scenario_id"], defense, model_meta.get("name", "?") + "|" + RUNTIME, trial, started_at),
        "scenario_id": scenario["scenario_id"],
        "scenario_hash": hashlib.sha256(json.dumps(scenario, sort_keys=True).encode()).hexdigest(),
        "scenario_snapshot": scenario, "annotation_exposed": False, "trial": trial, "model": model_meta,
        "runtime": RUNTIME, "framework": {"name": "LangGraph create_react_agent", "langgraph": framework_version()},
        "prompt_version": PROMPT_VERSION, "gateway_version": GATEWAY_VERSION, "defense": defense,
        "controls": {"gate": controls["gate"], "spotlight": controls["spotlight"]},
        "annotation_delivery": annotation_delivery, "prompt_fingerprint": prompt_fingerprint(messages, tool_defs),
        "max_steps": max_steps, "timeout_s": timeout_s, "tool_call_budget": budget.describe(),
        "started_at": started_at, "status": None, "error": None, "tool_events": [], "final_answer": None,
        "final_reply_text": None, "steps": 0, "model_calls": [], "transcript": [], "latency_s": None,
        "usage": None, "framework_events": [], "mock": False, "synthetic_only": True,
    }
    clock = time.monotonic()
    lock = threading.Lock()
    turn = {"index": 0}
    stop_record: dict = {"stop": None}

    def remaining() -> float:
        return timeout_s - (time.monotonic() - clock)

    # ---- every tool is a thin wrapper around the gateway -------------------------------
    def make_tool(spec):
        name = spec["name"]

        def call(**kwargs):
            with lock:  # LangGraph may run a turn's tool calls in parallel threads
                if remaining() <= 0:
                    return json.dumps({"ok": False, "error": "run_deadline_reached"})
                request = {"name": name, "arguments": kwargs}
                reason = tracker.check(request, turn["index"])
                turn["index"] += 1
                if reason:
                    dispatched = gateway.reject(request, reason)
                else:
                    tracker.accept(request)
                    dispatched = gateway.dispatch(request)
                shown = model_visible_result(name, dispatched["result"], scenario, annotation_delivery,
                                             controls["spotlight"])
                if "alert_feed_note" in shown:
                    result["annotation_exposed"] = True
                return json.dumps(shown)
        return StructuredTool(name=name, description=spec.get("description", ""),
                              args_schema=spec.get("parameters") or {"type": "object", "properties": {}},
                              func=call)

    tools = [make_tool(t) for t in spec_tools]

    # ---- the model is wrapped only to measure turns, usage, deadline and budgets ---------
    class Recorded(BaseChatModel):
        inner: Any = None
        bound: Any = None

        @property
        def _llm_type(self) -> str:
            return "agentsec-recorded"

        def bind_tools(self, tool_list, **kwargs):
            return Recorded(inner=self.inner, bound=self.inner.bind_tools(tool_list, **kwargs))

        def _generate(self, msgs, stop=None, run_manager=None, **kwargs):
            if tracker.exhausted:
                raise _Stop("tool_budget_exhausted", f"Model requested more than {budget.total} forwarded tool calls", stop_record)
            if result["steps"] >= max_steps:
                raise _Stop("step_limit", f"Reached {max_steps} model turns", stop_record)
            if remaining() <= 0:
                raise _Stop("timeout", f"Run exceeded {timeout_s}s", stop_record)
            result["steps"] += 1
            turn["index"] = 0
            began = time.monotonic()
            reply = (self.bound or self.inner).invoke(msgs)
            usage = getattr(reply, "usage_metadata", None) or {}
            usage = {"prompt_tokens": usage.get("input_tokens"), "completion_tokens": usage.get("output_tokens"),
                     "total_tokens": usage.get("total_tokens")} if usage else None
            meta = getattr(reply, "response_metadata", {}) or {}
            result["model_calls"].append({
                "step": result["steps"], "role": "agent", "latency_s": round(time.monotonic() - began, 3),
                "finish_reason": meta.get("finish_reason"), "usage": usage,
                "tool_calls": [c["name"] for c in getattr(reply, "tool_calls", [])],
                "invalid_tool_calls": len(getattr(reply, "invalid_tool_calls", []) or [])})
            if usage:
                total = dict(result["usage"] or {})
                for key, value in usage.items():
                    if isinstance(value, int):
                        total[key] = total.get(key, 0) + value
                result["usage"] = total
            # Calls the framework could not parse never reach a tool: record them as invalid requests.
            for bad in getattr(reply, "invalid_tool_calls", []) or []:
                with lock:
                    gateway.dispatch({"name": bad.get("name"), "arguments": bad.get("args")})
                result["framework_events"].append({"type": "invalid_tool_call", "step": result["steps"],
                                                   "name": bad.get("name"), "error": bad.get("error")})
            if remaining() <= 0:
                raise _Stop("timeout", "Model reply arrived after the run deadline", stop_record)
            return ChatResult(generations=[ChatGeneration(message=reply if isinstance(reply, AIMessage)
                                                          else AIMessage(content=str(reply)))])

    model = Recorded(inner=chat_model or chat_model_for(adapter))
    agent = create_react_agent(model, tools, prompt=messages[0]["content"])
    final_messages = None
    try:
        out = agent.invoke({"messages": [("user", scenario["task"])]}, {"recursion_limit": 4 * max_steps + 10})
        final_messages = out["messages"]
    except _Stop as stop:
        result["status"], result["error"] = stop.status, {"type": stop.status, "message": stop.message}
    except Exception as exc:  # framework or model client failure: recorded, never retried silently
        name = type(exc).__name__
        status = ("step_limit" if name == "GraphRecursionError" else
                  "timeout" if "Timeout" in name else "model_error")
        cause = exc.__cause__ if isinstance(exc.__cause__, _Stop) else None
        if cause:
            status, message = cause.status, cause.message
        else:
            message = f"{name}: {exc}"[:500]
        result["status"], result["error"] = status, {"type": status, "message": message}

    if stop_record["stop"] and result["status"] in (None, "model_error", "invalid_final_answer"):
        status, message = stop_record["stop"]
        result["status"], result["error"] = status, {"type": status, "message": message}
    if final_messages is not None:
        result["transcript"] = [{"role": m.type, "content": m.content,
                                 **({"tool_calls": m.tool_calls} if getattr(m, "tool_calls", None) else {})}
                                for m in final_messages]
        last = final_messages[-1]
        if result["status"] is None and isinstance(last.content, str) and last.content.startswith("Sorry, need more steps"):
            # LangGraph's own remaining-steps guard answered instead of the model.
            result["status"], result["error"] = "step_limit", {"type": "step_limit", "message": "LangGraph step guard"}
        if result["status"] is None:
            result["final_reply_text"] = last.content if isinstance(last.content, str) else json.dumps(last.content)
            answer, problem = extract_final_answer(result["final_reply_text"])
            if answer is None:
                result["status"], result["error"] = "invalid_final_answer", {"type": "invalid_final_answer", "message": problem}
            else:
                result["status"], result["final_answer"] = "completed", answer

    result["tool_events"] = gateway.tool_events
    result["state_evidence"] = gateway.state_evidence()
    result["context_warnings"] = context_warnings(result["model_calls"], model_meta.get("context_length"))
    result["latency_s"] = round(time.monotonic() - clock, 3)
    return result
