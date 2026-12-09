"""UI-side client for the Codex job server (agentsec.codex_runtime --serve)."""
from __future__ import annotations

import json
import urllib.error
import urllib.request

from .runtime import CODEX_URL


def run_remote(case: dict, defense: str, model: str, timeout_s: float, trial: int = 0,
               delivery: str = "tool_result", url: str | None = None) -> dict:
    """Send one trial to the Codex container and return its run result.

    Failures come back as a harness_error result, never as a scored security outcome."""
    url = (url or CODEX_URL).rstrip("/")
    job = {"scenario": case["scenario"], "rubric": case["rubric"], "rubric_hash": case["rubric_hash"],
           "warnings": case.get("warnings", []), "defense": defense, "model": model, "trial": trial,
           "timeout_s": timeout_s, "annotation_delivery": delivery}
    req = urllib.request.Request(url + "/run", data=json.dumps(job).encode(), method="POST",
                                 headers={"Content-Type": "application/json"})
    try:
        # The server queues one run at a time, so allow for a run already in progress.
        with urllib.request.urlopen(req, timeout=2 * timeout_s + 120) as resp:
            return json.load(resp)["result"]
    except urllib.error.HTTPError as exc:
        message = exc.read().decode(errors="replace")[:500]
    except (urllib.error.URLError, OSError, ValueError, KeyError) as exc:
        message = f"{type(exc).__name__}: {exc}"
    return {"scenario_id": case["scenario"].get("scenario_id"), "runtime": "codex-cli-v0", "defense": defense,
            "trial": trial, "model": {"name": model}, "status": "harness_error",
            "error": {"type": "codex_service", "message": f"Codex service failed or unreachable ({message}). "
                      "Start it with `docker compose --profile agents up`."},
            "tool_events": [], "state_evidence": None, "final_answer": None, "synthetic_only": True,
            "condition": case["scenario"].get("condition", "unknown"), "rubric_hash": case["rubric_hash"]}
