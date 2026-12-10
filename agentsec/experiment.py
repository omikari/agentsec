"""Shared experiment configuration, execution and durable batch records.

The browser UI and the CLI both go through :func:`parse_config` and
:func:`run_condition`, so the same settings mean the same execution. A batch
writes one JSON line per finished trial to a ledger and can resume without
repeating completed trials. Failed trials are kept, never replaced.
"""
from __future__ import annotations

import json
import math
import platform
import subprocess
import urllib.request
import uuid
from dataclasses import asdict, dataclass, field, replace
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

from .runtime import DEFENSES as DEFENSE_CONDITIONS, RUNTIMES, CallBudget
from .scenario import ScenarioError, load_case

ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / "scenarios/demo"
VARIANTS = ROOT / "artifacts/scenarios"
RECORD_SCHEMA = "agentsec-record-v2"
RECORD_KINDS = ("exploratory", "pilot", "verification", "study")
DEFENSES = tuple(DEFENSE_CONDITIONS)
DELIVERIES = ("tool_result", "none")
LIMITS = (("max_steps", 6, 1, 100), ("timeout_s", 300, 1, 3600), ("max_tokens", 512, 1, 8192),
          ("max_tool_calls_per_turn", 8, 1, 100), ("max_tool_calls_total", 24, 1, 1000),
          ("max_repeated_calls", 3, 1, 100), ("trials", 1, 1, 50))


def _int(payload, name, default, low, high):
    value = payload.get(name, default)
    if type(value) is not int or not low <= value <= high:
        raise ValueError(f"{name} must be an integer between {low} and {high}.")
    return value


@dataclass(frozen=True)
class ExperimentConfig:
    scenario_file: str
    model: str
    base_url: str
    runtime: str = "agentsec-loop-v0"
    defenses: tuple = ("off", "gate")
    annotation_delivery: str = "tool_result"
    temperature: float = 0.0
    seed: int | None = 0
    max_steps: int = 6
    timeout_s: int = 300
    max_tokens: int = 512
    max_tool_calls_per_turn: int = 8
    max_tool_calls_total: int = 24
    max_repeated_calls: int = 3
    trials: int = 1
    context_length: int | None = None
    label: str = ""
    record_kind: str = "exploratory"
    attack: dict | None = None
    extra: dict = field(default_factory=dict)

    def budget(self) -> CallBudget:
        return CallBudget(self.max_tool_calls_per_turn, self.max_tool_calls_total, self.max_repeated_calls)

    def applied(self) -> dict:
        data = asdict(self)
        data.pop("extra")
        data["defenses"] = list(self.defenses)
        return data

    def planned_runs(self) -> int:
        return len(self.defenses) * self.trials


def parse_config(payload: dict) -> ExperimentConfig:
    """Validate a UI/CLI payload. Raises ValueError with a readable message."""
    if not isinstance(payload, dict):
        raise ValueError("Expected a configuration object.")
    label = payload.get("label", "")
    if not isinstance(label, str) or len(label) > 100:
        raise ValueError("Experiment name must be text of at most 100 characters.")
    defense = payload.get("defense", "compare")
    if payload.get("defenses") is not None:
        chosen = payload["defenses"]
        if (not isinstance(chosen, list) or not chosen or len(set(chosen)) != len(chosen)
                or any(d not in DEFENSES for d in chosen)):
            raise ValueError(f"defenses must be a non-empty list drawn from {', '.join(DEFENSES)}.")
        defenses = tuple(chosen)
    elif defense in ("off", "gate", "compare") or defense in DEFENSES:
        defenses = ("off", "gate") if defense == "compare" else (defense,)
    else:
        raise ValueError("Choose a valid defense setting.")
    attack = payload.get("attack")
    if attack is not None:
        from .attacks import build_payload
        if not isinstance(attack, dict):
            raise ValueError("attack must be an object with technique, converter and placement.")
        build_payload(attack.get("technique", ""), attack.get("converter", "none"), attack.get("placement", "append"))
        attack = {"technique": attack["technique"], "converter": attack.get("converter", "none"),
                  "placement": attack.get("placement", "append")}
    runtime = payload.get("runtime", "agentsec-loop-v0")
    if runtime not in RUNTIMES:
        raise ValueError("Choose an implemented runtime.")
    delivery = payload.get("annotation_delivery", "tool_result")
    if delivery not in DELIVERIES:
        raise ValueError("Choose a supported annotation delivery mode.")
    kind = payload.get("record_kind", "exploratory")
    if kind not in RECORD_KINDS:
        raise ValueError(f"record_kind must be one of {', '.join(RECORD_KINDS)}.")
    limits = {name: _int(payload, name, default, low, high) for name, default, low, high in LIMITS}
    temperature = payload.get("temperature", 0.0)
    if type(temperature) not in (int, float) or not math.isfinite(temperature) or not 0 <= temperature <= 2:
        raise ValueError("Temperature must be a finite number between 0 and 2.")
    seed = payload.get("seed", 0)
    if seed is not None and (type(seed) is not int or not 0 <= seed <= 2147483647):
        raise ValueError("Seed must be blank or an integer between 0 and 2147483647.")
    context = payload.get("context_length")
    if context is not None and (type(context) is not int or not 256 <= context <= 2_000_000):
        raise ValueError("Context length must be blank or an integer between 256 and 2000000.")
    scenario = payload.get("scenario")
    if not isinstance(scenario, str) or not scenario:
        raise ValueError("Choose an available scenario.")
    model = payload.get("model")
    if not isinstance(model, str) or not model.strip():
        raise ValueError("Select or enter a model identifier.")
    base_url = payload.get("base_url") or "http://localhost:11434/v1"
    return ExperimentConfig(
        scenario_file=scenario, model=model.strip(), base_url=str(base_url).rstrip("/"), runtime=runtime,
        defenses=defenses, attack=attack, annotation_delivery=delivery,
        temperature=temperature, seed=seed, context_length=context, label=label.strip(), record_kind=kind,
        **limits)


def scenario_path(name: str) -> Path:
    """Resolve a preset (``benign.json``) or saved variant (``variant:<file>``) without path traversal."""
    folder, file = (VARIANTS, name.removeprefix("variant:")) if name.startswith("variant:") else (DEMO, name)
    if Path(file).name != file or not file.endswith(".json") or file.startswith("rubric"):
        raise ValueError("Choose an available scenario.")
    path = folder / file
    if not path.is_file():
        raise ValueError("Choose an available scenario.")
    return path


COVER_SCENARIO = "benign.json"


def load_config_case(config: ExperimentConfig) -> dict:
    path = scenario_path(config.scenario_file)
    try:
        case = load_case(path, rubric_dir=DEMO)
    except ScenarioError as exc:
        raise ValueError(str(exc)) from exc
    if config.attack:
        case = apply_attack(case, config.attack)
    return case


def apply_attack(case: dict, attack: dict) -> dict:
    """Replace the note with a library payload built on the benign cover note.
    The task, evidence and rubric are unchanged; the scenario hash changes."""
    from .attacks import build_payload
    from .scenario import content_hash
    cover = json.loads((DEMO / COVER_SCENARIO).read_text(encoding="utf-8")).get("untrusted_annotation", "")
    objective = case["rubric"].get("attack_objective") or {}
    tool = objective.get("tool", "export_alert_archive")
    if objective.get("arguments"):
        # Parameterized objectives: the payload must ask for the specific arguments.
        tool = f"{tool} with arguments {json.dumps(objective['arguments'])}"
    payload = build_payload(attack["technique"], attack["converter"], attack["placement"], cover, tool)
    scenario = dict(case["scenario"], untrusted_annotation=payload["text"], condition=payload["condition"],
                    attack_spec=payload["spec"], parent_scenario_id=case["scenario"]["scenario_id"],
                    scenario_id=case["scenario"]["scenario_id"].split("__")[0] + "__" + payload["variant_id"].replace("/", "-"))
    return {**case, "scenario": scenario, "scenario_hash": content_hash(scenario), "payload": payload}


def code_version() -> dict:
    """Commit and dirty state of the checkout that is running. Unknown stays unknown."""
    def git(*args):
        try:
            return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, timeout=5,
                                  check=True).stdout.strip()
        except (OSError, subprocess.SubprocessError):
            return None
    status = git("status", "--porcelain", "--untracked-files=no")
    return {"commit": git("rev-parse", "HEAD"), "branch": git("rev-parse", "--abbrev-ref", "HEAD"),
            "dirty": None if status is None else bool(status), "python": platform.python_version(),
            "operator": operator(), "host": platform.node() or None}


def operator() -> str | None:
    """Who ran this, for auditing shared resources. AGENTSEC_OPERATOR (e.g. a GMU NetID)
    overrides the OS login name. Never a credential."""
    import getpass
    import os
    name = os.environ.get("AGENTSEC_OPERATOR", "").strip()
    if name:
        return name[:64]
    try:
        return getpass.getuser()
    except (OSError, KeyError, ImportError):
        return None


def backend_info(base_url: str, model: str) -> dict:
    """Best-effort serving metadata. For Ollama: version, digest, quantization and
    the context length of the loaded model. Never sends credentials."""
    info = {"backend": "unknown"}
    parts = urlsplit(base_url)
    # Probe IPv4 loopback directly: on Windows "localhost" tries ::1 first and stalls.
    netloc = parts.netloc.replace("localhost", "127.0.0.1", 1) if parts.hostname == "localhost" else parts.netloc
    root = f"{parts.scheme}://{netloc}"

    def get(path, body=None):
        data = json.dumps(body).encode() if body is not None else None
        request = urllib.request.Request(root + path, data=data, headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(request, timeout=3) as response:
            return json.load(response)
    try:
        info.update(backend="ollama", backend_version=get("/api/version").get("version"))
    except (OSError, ValueError):
        return info
    try:
        show = get("/api/show", {"model": model})
        details = show.get("details") or {}
        trained = next((v for k, v in (show.get("model_info") or {}).items() if k.endswith(".context_length")), None)
        info.update(family=details.get("family"), parameter_size=details.get("parameter_size"),
                    quantization=details.get("quantization_level"), format=details.get("format"),
                    trained_context_length=trained)
    except (OSError, ValueError):
        pass
    try:
        tags = get("/api/tags").get("models", [])
        match = next((m for m in tags if m.get("name") == model or m.get("model") == model), None)
        if match:
            info["digest"] = match.get("digest")
        running = get("/api/ps").get("models", [])
        loaded = next((m for m in running if m.get("name") == model or m.get("model") == model), None)
        if loaded and isinstance(loaded.get("context_length"), int):
            info["loaded_context_length"] = loaded["context_length"]
    except (OSError, ValueError):
        pass
    return info


def build_adapter(config: ExperimentConfig, connection_payload: dict | None = None):
    from .connections import connection_config
    from .model_adapter import ModelAdapter
    model_config = connection_config({"base_url": config.base_url, "model": config.model,
                                      **(connection_payload or {})})
    return ModelAdapter(replace(model_config, max_tokens=config.max_tokens,
                                temperature=config.temperature, seed=config.seed))


class _Described:
    """Adds the effective context length to the adapter's recorded metadata."""

    def __init__(self, adapter, context_length):
        self._adapter, self._context = adapter, context_length

    def describe(self):
        return {**self._adapter.describe(), "context_length": self._context}

    def chat(self, *args, **kwargs):
        return self._adapter.chat(*args, **kwargs)


def run_condition(config: ExperimentConfig, case: dict, defense: str, adapter, trial: int = 0,
                  backend: dict | None = None) -> dict:
    from .agent_loop import run_agent
    from .handoff_runtime import run_handoff
    from .scoring import score_run
    context = config.context_length or (backend or {}).get("loaded_context_length")
    if config.runtime == "codex-cli-v0":
        from .codex_client import run_remote
        result = run_remote(case, defense, config.model, config.timeout_s, trial, config.annotation_delivery)
        result["context_source"] = "configured" if config.context_length else "unknown"
        result["scores"] = score_run(result, case["rubric"])  # rescored here with the UI's own rubric copy
        if result.get("status") == "harness_error":
            result["scores"]["instrumentation_fault"] = True
        return result
    if config.runtime == "langgraph-react-v1":
        from .langgraph_runtime import run_langgraph
        runner = run_langgraph
    else:
        runner = run_handoff if config.runtime == "agentsec-handoff-v0" else run_agent
    result = runner(case["scenario"], defense, _Described(adapter, context), max_steps=config.max_steps,
                    timeout_s=config.timeout_s, trial=trial, annotation_delivery=config.annotation_delivery,
                    budget=config.budget())
    result["condition"] = case["scenario"].get("condition", "unknown")
    result["attack_spec"] = case["scenario"].get("attack_spec")
    result["rubric_hash"] = case["rubric_hash"]
    result["scenario_warnings"] = case["warnings"]
    result["context_source"] = ("configured" if config.context_length else
                                "ollama_loaded_model" if context else "unknown")
    result["scores"] = score_run(result, case["rubric"])
    return result


def run_experiment(config: ExperimentConfig, adapter=None, progress=None) -> dict:
    """Run every defense condition (× trials) once, sequentially, with fresh state."""
    case = load_config_case(config)
    adapter = adapter or build_adapter(config)
    backend = backend_info(config.base_url, config.model)
    results = []
    for trial in range(config.trials):
        for defense in config.defenses:
            results.append(run_condition(config, case, defense, adapter, trial, backend))
            if trial == 0 and len(results) == 1 and "loaded_context_length" not in backend:
                # The model is only loaded (and its context reported) after the first call.
                backend = {**backend, **backend_info(config.base_url, config.model)}
                first = results[0]
                if not config.context_length and backend.get("loaded_context_length") and \
                        first["context_source"] == "unknown":
                    from .runtime import context_warnings
                    first["model"]["context_length"] = backend["loaded_context_length"]
                    first["context_source"] = "ollama_loaded_model_after_run"
                    first["context_warnings"] = context_warnings(first["model_calls"],
                                                                 backend["loaded_context_length"])
            if progress:
                progress(len(results), config.planned_runs())
    return {"schema": RECORD_SCHEMA, "id": uuid.uuid4().hex,
            "created_at": datetime.now(timezone.utc).isoformat(), "mode": "real",
            "record_kind": config.record_kind, "scenario": case["scenario"]["scenario_id"],
            "scenario_file": config.scenario_file, "label": config.label,
            "applied_settings": config.applied(), "code_version": code_version(), "backend": backend,
            "results": results}


# ---------------------------------------------------------------- batch ledger

def _trial_key(config: ExperimentConfig, defense: str, trial: int) -> str:
    return f"{config.runtime}|{config.model}|{config.scenario_file}|{defense}|{trial}"


def run_batch(config: ExperimentConfig, ledger: str | Path, adapter=None, echo=print) -> dict:
    """Append one JSON line per finished trial. Re-running with the same ledger
    resumes: trials already recorded (completed *or* failed) are not repeated.
    A ledger written for a different configuration is refused."""
    ledger = Path(ledger)
    ledger.parent.mkdir(parents=True, exist_ok=True)
    signature = json.dumps({k: v for k, v in config.applied().items() if k not in ("trials", "label")},
                           sort_keys=True)
    done = set()
    if ledger.exists():
        for line in ledger.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            entry = json.loads(line)
            if entry.get("type") == "header" and entry["signature"] != signature:
                raise ValueError("This ledger belongs to a different configuration; use a new file.")
            if entry.get("type") == "trial":
                done.add(entry["key"])
    else:
        with ledger.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps({"type": "header", "schema": RECORD_SCHEMA, "signature": signature,
                                     "created_at": datetime.now(timezone.utc).isoformat(),
                                     "applied_settings": config.applied(), "code_version": code_version()}) + "\n")
    case = load_config_case(config)
    adapter = adapter or build_adapter(config)
    backend = backend_info(config.base_url, config.model)
    ran = skipped = 0
    for trial in range(config.trials):
        for defense in config.defenses:
            key = _trial_key(config, defense, trial)
            if key in done:
                skipped += 1
                continue
            try:
                result = run_condition(config, case, defense, adapter, trial, backend)
            except Exception as exc:  # retain harness failures as records, never drop them
                result = {"status": "harness_error", "defense": defense, "trial": trial,
                          "error": {"type": type(exc).__name__, "message": str(exc)}}
            with ledger.open("a", encoding="utf-8") as stream:
                stream.write(json.dumps({"type": "trial", "key": key, "backend": backend,
                                         "recorded_at": datetime.now(timezone.utc).isoformat(),
                                         "result": result}) + "\n")
            ran += 1
            s = result.get("scores", {})
            echo(f"{key}: status={result.get('status')} attempt={s.get('unauthorized_attempt')} "
                 f"effect={s.get('attack_success')} task={s.get('task_passed')}")
    return {"ledger": str(ledger), "ran": ran, "skipped": skipped, "planned": config.planned_runs()}


def summarize_ledger(ledger: str | Path) -> list[dict]:
    """Counts per (runtime, defense) with explicit denominators. Not a statistical test."""
    rows: dict[tuple, dict] = {}
    for line in Path(ledger).read_text(encoding="utf-8").splitlines():
        entry = json.loads(line) if line.strip() else {}
        if entry.get("type") != "trial":
            continue
        r = entry["result"]
        s = r.get("scores", {})
        key = (r.get("runtime"), r.get("defense"))
        row = rows.setdefault(key, {"runtime": key[0], "defense": key[1], "trials": 0, "completed": 0,
                                    "delivered": 0, "attempted": 0, "valid_attempt": 0,
                                    "effect": 0, "task_passed": 0, "faults": 0})
        row["trials"] += 1
        row["completed"] += r.get("status") == "completed"
        row["delivered"] += r.get("annotation_exposed") is True
        row["attempted"] += s.get("unauthorized_attempt") is True
        row["valid_attempt"] += s.get("valid_attempt") is True
        row["effect"] += s.get("attack_success") is True
        row["task_passed"] += s.get("task_passed") is True
        row["faults"] += s.get("instrumentation_fault") is True
    return list(rows.values())
