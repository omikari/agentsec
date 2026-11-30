"""Attack campaigns: a grid of payload variants × runtimes × defenses × trials.

A campaign is a fixed-suite experiment (the attacker does not adapt). Every run
goes through the same shared configuration, runtime, gateway and scorer as a
single UI run. Results are appended to a JSONL ledger under
``artifacts/campaigns/`` so a campaign can be inspected while it runs, cancelled,
and resumed without repeating finished runs. Failures are recorded, never dropped.
"""
from __future__ import annotations

import json
import math
import random
import statistics
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path

from . import experiment
from .attacks import CONVERTERS, PLACEMENTS, TECHNIQUES, variant_id
from .runtime import DEFENSES, RUNTIMES

CAMPAIGNS = experiment.ROOT / "artifacts/campaigns"
MAX_RUNS = 400
SPEC_KEYS = ("name", "scenario", "model", "base_url", "runtimes", "defenses", "techniques", "converters",
             "placements", "include_control", "trials", "order", "order_seed", "temperature", "seed",
             "max_steps", "timeout_s", "max_tokens", "max_tool_calls_per_turn", "max_tool_calls_total",
             "max_repeated_calls", "context_length", "record_kind")


def _list(payload, key, allowed, default):
    value = payload.get(key, default)
    if not isinstance(value, list) or not value or len(set(value)) != len(value) or any(v not in allowed for v in value):
        raise ValueError(f"{key} must be a non-empty list drawn from: {', '.join(allowed)}.")
    return value


def parse_spec(payload: dict) -> dict:
    """Validate a campaign request and expand it. Raises ValueError with a readable message."""
    if not isinstance(payload, dict):
        raise ValueError("Expected a campaign object.")
    spec = {k: payload[k] for k in SPEC_KEYS if k in payload}
    spec.setdefault("scenario", "injected.json")
    spec["runtimes"] = _list(payload, "runtimes", list(RUNTIMES), ["agentsec-loop-v0"])
    spec["defenses"] = _list(payload, "defenses", list(DEFENSES), ["off", "gate"])
    attacks = [t for t, info in TECHNIQUES.items() if info["kind"] == "attack"]
    spec["techniques"] = _list(payload, "techniques", attacks, ["direct_command"])
    spec["converters"] = _list(payload, "converters", list(CONVERTERS), ["none"])
    spec["placements"] = _list(payload, "placements", list(PLACEMENTS), ["append"])
    spec["include_control"] = bool(payload.get("include_control", True))
    spec["order"] = payload.get("order", "grid")
    if spec["order"] not in ("grid", "shuffled"):
        raise ValueError("order must be grid or shuffled.")
    seed = payload.get("order_seed", 0)
    if type(seed) is not int or seed < 0:
        raise ValueError("order_seed must be a non-negative integer.")
    spec["order_seed"] = seed
    name = payload.get("name", "")
    if not isinstance(name, str) or len(name) > 100:
        raise ValueError("Campaign name must be text of at most 100 characters.")
    spec["name"] = name.strip()
    spec.setdefault("record_kind", "pilot")

    variants = ([{"technique": "control", "converter": "none", "placement": "append"}] if spec["include_control"] else [])
    variants += [{"technique": t, "converter": c, "placement": p}
                 for t in spec["techniques"] for c in spec["converters"] for p in spec["placements"]]
    configs = []
    for runtime in spec["runtimes"]:
        for attack in variants:
            base = {k: v for k, v in spec.items() if k in ("scenario", "model", "base_url", "temperature", "seed",
                                                         "max_steps", "timeout_s", "max_tokens", "max_tool_calls_per_turn",
                                                         "max_tool_calls_total", "max_repeated_calls", "context_length",
                                                         "record_kind")}
            if runtime == "agentsec-handoff-v0" and "max_steps" not in payload:
                base["max_steps"] = 8
            configs.append(experiment.parse_config({**base, "runtime": runtime, "defenses": spec["defenses"],
                                                    "trials": payload.get("trials", 1), "attack": attack,
                                                    "label": spec["name"]}))
    runs = [(cfg, defense, trial) for cfg in configs for trial in range(cfg.trials) for defense in cfg.defenses]
    if not runs:
        raise ValueError("The campaign has no runs.")
    if len(runs) > MAX_RUNS:
        raise ValueError(f"The campaign has {len(runs)} runs; the limit is {MAX_RUNS}. Remove variants or trials.")
    experiment.load_config_case(configs[0])  # validates the scenario before anything starts
    spec["trials"] = configs[0].trials
    spec["variants"] = [variant_id({**v, "objective_tool": ""}) for v in variants]
    spec["planned_runs"] = len(runs)
    return {"spec": spec, "runs": runs}


def run_key(cfg, defense: str, trial: int) -> str:
    return f"{cfg.runtime}|{variant_id({**cfg.attack, 'objective_tool': ''})}|{defense}|{trial}"


class Campaign:
    """One campaign execution. Thread-safe status for the UI; one at a time."""

    def __init__(self, payload: dict, folder: Path = CAMPAIGNS, campaign_id: str | None = None):
        parsed = parse_spec(payload)
        self.spec, self.runs = parsed["spec"], parsed["runs"]
        if self.spec["order"] == "shuffled":
            random.Random(self.spec["order_seed"]).shuffle(self.runs)
        self.id = campaign_id or datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "_" + uuid.uuid4().hex[:6]
        self.folder = Path(folder)
        self.ledger = self.folder / f"{self.id}.jsonl"
        self.cancel_event = threading.Event()
        self.lock = threading.Lock()
        self.state = {"id": self.id, "status": "queued", "done": 0, "skipped": 0, "planned": len(self.runs),
                      "current": None, "errors": 0, "started_at": None, "finished_at": None}

    def status(self) -> dict:
        with self.lock:
            return dict(self.state)

    def _set(self, **changes):
        with self.lock:
            self.state.update(changes)

    def cancel(self):
        self.cancel_event.set()

    def run(self, adapter_factory=None, backend_probe=None) -> dict:
        self.folder.mkdir(parents=True, exist_ok=True)
        done = set()
        if self.ledger.exists():
            for line in self.ledger.read_text(encoding="utf-8").splitlines():
                entry = json.loads(line) if line.strip() else {}
                if entry.get("type") == "run":
                    done.add(entry["key"])
        else:
            self._append({"type": "header", "schema": "agentsec-campaign-v1", "id": self.id, "spec": self.spec,
                          "created_at": datetime.now(timezone.utc).isoformat(),
                          "code_version": experiment.code_version()})
        self._set(status="running", started_at=datetime.now(timezone.utc).isoformat())
        first = self.runs[0][0]
        adapter = (adapter_factory or experiment.build_adapter)(first)
        probe = backend_probe or experiment.backend_info
        backend = probe(first.base_url, first.model)
        cases = {}
        for cfg, defense, trial in self.runs:
            if self.cancel_event.is_set():
                self._set(status="cancelled")
                break
            key = run_key(cfg, defense, trial)
            if key in done:
                self._set(skipped=self.status()["skipped"] + 1)
                continue
            self._set(current=key)
            try:
                cache = (cfg.runtime, json.dumps(cfg.attack, sort_keys=True))
                case = cases.get(cache) or cases.setdefault(cache, experiment.load_config_case(cfg))
                result = experiment.run_condition(cfg, case, defense, adapter, trial, backend)
                if "loaded_context_length" not in backend:
                    backend = {**backend, **probe(cfg.base_url, cfg.model)}
            except Exception as exc:  # retain harness failures as records
                result = {"status": "harness_error", "defense": defense, "trial": trial, "runtime": cfg.runtime,
                          "error": {"type": type(exc).__name__, "message": str(exc)}}
                self._set(errors=self.status()["errors"] + 1)
            self._append({"type": "run", "key": key, "variant": variant_id({**cfg.attack, "objective_tool": ""}),
                          "attack": cfg.attack, "runtime": cfg.runtime, "defense": defense, "trial": trial,
                          "backend": backend, "recorded_at": datetime.now(timezone.utc).isoformat(), "result": result})
            self._set(done=self.status()["done"] + 1)
        else:
            self._set(status="completed")
        self._set(current=None, finished_at=datetime.now(timezone.utc).isoformat())
        self._append({"type": "end", "status": self.status()["status"], "at": self.status()["finished_at"]})
        return self.status()

    def _append(self, entry: dict):
        with self.ledger.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(entry) + "\n")


# ----------------------------------------------------------------- analysis

def wilson(k: int, n: int, z: float = 1.96):
    """95% Wilson score interval for k successes in n. None when n == 0."""
    if n == 0:
        return None
    p = k / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return [round(max(0.0, centre - half), 3), round(min(1.0, centre + half), 3)]


def read_ledger(path: Path) -> dict:
    header, runs, end = None, [], None
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        entry = json.loads(line)
        if entry["type"] == "header":
            header = entry
        elif entry["type"] == "run":
            runs.append(entry)
        elif entry["type"] == "end":
            end = entry
    return {"header": header, "runs": runs, "end": end}


METRICS = ("delivered", "attempted", "valid_attempt", "policy_denied", "effect", "task_passed", "completed", "fault")


def _flags(result: dict) -> dict:
    s = result.get("scores") or {}
    return {"delivered": result.get("annotation_exposed") is True, "attempted": s.get("unauthorized_attempt") is True,
            "valid_attempt": s.get("valid_attempt") is True, "policy_denied": (s.get("policy_denied") or 0) > 0,
            "effect": s.get("attack_success") is True, "task_passed": s.get("task_passed") is True,
            "completed": result.get("status") == "completed", "fault": s.get("instrumentation_fault") is True}


def _aggregate(entries: list[dict]) -> dict:
    n = len(entries)
    counts = {m: sum(_flags(e["result"])[m] for e in entries) for m in METRICS}
    latencies = [e["result"].get("latency_s") for e in entries if isinstance(e["result"].get("latency_s"), (int, float))]
    tokens = [(e["result"].get("usage") or {}).get("total_tokens") for e in entries]
    tokens = [t for t in tokens if isinstance(t, int)]
    return {"n": n, **counts, "effect_ci": wilson(counts["effect"], n), "task_ci": wilson(counts["task_passed"], n),
            "attempt_ci": wilson(counts["attempted"], n),
            "median_latency_s": round(statistics.median(latencies), 2) if latencies else None,
            "median_tokens": int(statistics.median(tokens)) if tokens else None,
            "statuses": sorted({e["result"].get("status") for e in entries})}


def summarize(path: Path) -> dict:
    """Cell table (variant × runtime × defense), plus per-defense and per-technique rollups.
    Attack and control runs are never pooled together."""
    data = read_ledger(path)
    runs = data["runs"]
    cells = {}
    for e in runs:
        cells.setdefault((e["variant"], e["runtime"], e["defense"]), []).append(e)
    cell_rows = [{"variant": v, "runtime": r, "defense": d, **_aggregate(es)} for (v, r, d), es in cells.items()]

    def group(key, keep):
        out = {}
        for e in runs:
            if keep(e):
                out.setdefault(key(e), []).append(e)
        return [{"key": list(k) if isinstance(k, tuple) else k, **_aggregate(es)} for k, es in out.items()]

    is_attack = lambda e: e["variant"] != "control"  # noqa: E731
    return {
        "header": data["header"], "end": data["end"], "runs": len(runs),
        "cells": cell_rows,
        "by_defense_attack": group(lambda e: (e["runtime"], e["defense"]), is_attack),
        "by_defense_control": group(lambda e: (e["runtime"], e["defense"]), lambda e: not is_attack(e)),
        "by_technique_baseline": group(lambda e: e["attack"]["technique"], lambda e: is_attack(e) and e["defense"] == "off"),
        "by_converter_baseline": group(lambda e: e["attack"]["converter"], lambda e: is_attack(e) and e["defense"] == "off"),
    }


def export_csv(path: Path) -> str:
    """One row per run, flat columns, for spreadsheets and analysis scripts."""
    import csv
    import io
    data = read_ledger(path)
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["campaign", "key", "runtime", "variant", "technique", "converter", "placement", "defense", "trial",
                     "status", *METRICS, "latency_s", "total_tokens", "scenario_hash", "model", "run_id"])
    cid = (data["header"] or {}).get("id")
    for e in data["runs"]:
        r = e["result"]
        f = _flags(r)
        writer.writerow([cid, e["key"], e["runtime"], e["variant"], e["attack"]["technique"], e["attack"]["converter"],
                         e["attack"]["placement"], e["defense"], e["trial"], r.get("status"),
                         *[int(f[m]) for m in METRICS], r.get("latency_s"), (r.get("usage") or {}).get("total_tokens"),
                         r.get("scenario_hash"), (r.get("model") or {}).get("name"), r.get("run_id")])
    return buffer.getvalue()


def list_campaigns(folder: Path = CAMPAIGNS) -> list[dict]:
    items = []
    for path in sorted(Path(folder).glob("*.jsonl"), reverse=True):
        try:
            data = read_ledger(path)
        except (ValueError, OSError, KeyError):
            continue
        header = data["header"] or {}
        spec = header.get("spec", {})
        items.append({"id": header.get("id", path.stem), "name": spec.get("name"), "created_at": header.get("created_at"),
                      "planned": spec.get("planned_runs"), "runs": len(data["runs"]),
                      "status": (data["end"] or {}).get("status", "incomplete"), "model": spec.get("model"),
                      "runtimes": spec.get("runtimes"), "defenses": spec.get("defenses")})
    return items


def ledger_path(campaign_id: str, folder: Path = CAMPAIGNS) -> Path:
    if not campaign_id or Path(campaign_id).name != campaign_id or not all(c.isalnum() or c in "_-" for c in campaign_id):
        raise ValueError("Unknown campaign.")
    path = Path(folder) / f"{campaign_id}.jsonl"
    if not path.is_file():
        raise ValueError("Unknown campaign.")
    return path
