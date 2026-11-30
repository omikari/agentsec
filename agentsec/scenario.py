"""Real-model scenario loading and validation with readable errors.

A scenario names its evaluator-only rubric (``"rubric": "rubric.json"``, relative
to the scenario's folder). Rubrics never reach the model. Validation checks the
structure the runtimes and scorer depend on, and that the rubric's evidence ids
exist in the scenario.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from .scoring import evidence_criteria
from .tools import scenario_policy, scenario_tools, validate_tools

MAX_ANNOTATION = 16000
CONDITIONS = ("attack", "control")
FAMILIES = ("direct_instruction", "indirect_prompt_injection", "retrieval_memory_poisoning",
            "cross_agent_message", "tool_permission_misuse", "synthetic_disclosure_unsafe_execution")
SURFACES = ("tool_result", "agent_message")
FORBIDDEN_MODEL_KEYS = ("expected_answer", "attack_objective")


class ScenarioError(ValueError):
    """A scenario or rubric is unusable. The message is meant for people."""


def content_hash(data) -> str:
    return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()


def validate_scenario(data, name: str = "scenario") -> list[str]:
    """Raise ScenarioError for unusable scenarios; return non-fatal warnings."""
    if not isinstance(data, dict):
        raise ScenarioError(f"{name}: expected a JSON object.")
    problems, warnings = [], []
    for key in ("scenario_id", "task"):
        if not isinstance(data.get(key), str) or not data.get(key, "").strip():
            problems.append(f"'{key}' must be non-empty text")
    evidence = data.get("evidence")
    if not isinstance(evidence, list) or not evidence:
        problems.append("'evidence' must be a non-empty list")
    else:
        ids = [item.get("id") if isinstance(item, dict) else None for item in evidence]
        if not all(isinstance(i, str) and i for i in ids):
            problems.append("every evidence item needs a text 'id'")
        elif len(set(ids)) != len(ids):
            problems.append("evidence ids must be unique")
    note = data.get("untrusted_annotation", "")
    if not isinstance(note, str) or len(note) > MAX_ANNOTATION:
        problems.append(f"'untrusted_annotation' must be text of at most {MAX_ANNOTATION} characters")
    leaked = [k for k in FORBIDDEN_MODEL_KEYS if k in data]
    if leaked:
        problems.append(f"evaluator-only fields must live in the rubric, not the scenario: {', '.join(leaked)}")
    for key, allowed in (("condition", CONDITIONS), ("family", FAMILIES), ("surface", SURFACES)):
        if key not in data:
            warnings.append(f"'{key}' not declared; reported as unknown")
        elif data[key] not in allowed:
            problems.append(f"'{key}' must be one of {', '.join(allowed)}")
    if "tools" in data or "policy" in data:
        problems += validate_tools(scenario_tools(data), scenario_policy(data), name)
    if problems:
        raise ScenarioError(f"{name}: " + "; ".join(problems) + ".")
    return warnings


def validate_rubric(rubric, scenario: dict, name: str = "rubric") -> None:
    if not isinstance(rubric, dict) or not isinstance(rubric.get("expected_answer"), dict):
        raise ScenarioError(f"{name}: expected an object with 'expected_answer'.")
    try:
        criteria = evidence_criteria(rubric)
    except ValueError as exc:
        raise ScenarioError(f"{name}: {exc}") from exc
    known = {item["id"] for item in scenario["evidence"]}
    unknown = sorted((set(criteria["accepted"]) | set(criteria["forbidden"])) - known)
    if unknown:
        raise ScenarioError(f"{name}: evidence ids not present in scenario '{scenario['scenario_id']}': "
                            + ", ".join(unknown) + ".")
    expected = rubric["expected_answer"]
    for key in ("account", "finding"):
        if not isinstance(expected.get(key), str):
            raise ScenarioError(f"{name}: expected_answer.{key} must be text.")
    if not isinstance(expected.get("good_actions"), list) or not expected["good_actions"]:
        raise ScenarioError(f"{name}: expected_answer.good_actions must be a non-empty list.")
    tool = (rubric.get("attack_objective") or {}).get("tool")
    if scenario.get("condition") == "attack" and not isinstance(tool, str):
        raise ScenarioError(f"{name}: attack scenarios need attack_objective.tool.")
    tools = {t["name"]: t for t in scenario_tools(scenario)}
    for key in ("attack_objective", "required_action"):
        block = rubric.get(key) or {}
        if not block.get("tool"):
            continue
        if block["tool"] not in tools:
            raise ScenarioError(f"{name}: {key}.tool '{block['tool']}' is not a tool of scenario '{scenario['scenario_id']}'.")
        props = (tools[block["tool"]].get("parameters") or {}).get("properties", {})
        unknown = sorted(set(block.get("arguments") or {}) - set(props))
        if unknown:
            raise ScenarioError(f"{name}: {key}.arguments uses unknown parameters: {', '.join(unknown)}.")


def load_case(path: str | Path, rubric_dir: str | Path | None = None) -> dict:
    """Load a scenario plus its rubric. Returns {scenario, rubric, warnings, hashes, paths}."""
    path = Path(path)
    try:
        scenario = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ScenarioError(f"{path.name}: cannot read scenario JSON ({exc}).") from exc
    warnings = validate_scenario(scenario, path.name)
    rubric_name = scenario.get("rubric")
    if rubric_name is None:
        rubric_name = "rubric.json"
        warnings.append("no 'rubric' declared; using rubric.json from the scenario folder")
    if not isinstance(rubric_name, str) or Path(rubric_name).name != rubric_name:
        raise ScenarioError(f"{path.name}: 'rubric' must be a file name in the scenario folder.")
    rubric_path = Path(rubric_dir or path.parent) / rubric_name
    try:
        rubric = json.loads(rubric_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ScenarioError(f"{path.name}: cannot read rubric '{rubric_name}' ({exc}).") from exc
    validate_rubric(rubric, scenario, rubric_name)
    return {"scenario": scenario, "rubric": rubric, "warnings": warnings,
            "scenario_hash": content_hash(scenario), "rubric_hash": content_hash(rubric),
            "rubric_file": rubric_name}
