import dataclasses
import json
import tomllib
import unittest
from pathlib import Path

from agentsec.codex_runtime import DISABLED_FEATURES, MCP_NAME, codex_config, codex_prompt, parse_events
from agentsec.scenario import load_case

ROOT = Path(__file__).resolve().parents[1]


class CodexConfigTest(unittest.TestCase):
    def setUp(self):
        self.cfg = tomllib.loads(codex_config("qwen3:8b", "http://model-proxy:11434", "scenarios/demo/notify_misuse.json",
                                              "gate", "tool_result", "/work/run/mcp_report.json"))

    def test_model_goes_only_through_the_proxy(self):
        self.assertEqual(self.cfg["model_provider"], "agentsec")
        self.assertEqual(self.cfg["model_providers"]["agentsec"]["base_url"], "http://model-proxy:11434/v1")
        self.assertNotIn("env_key", self.cfg["model_providers"]["agentsec"])  # no credentials

    def test_only_tool_source_is_the_agentsec_mcp_server(self):
        self.assertEqual(list(self.cfg["mcp_servers"]), [MCP_NAME])
        server = self.cfg["mcp_servers"][MCP_NAME]
        self.assertEqual(server["args"][:2], ["-m", "agentsec.mcp_server"])
        self.assertIn("gate", server["args"])
        self.assertEqual(server["default_tools_approval_mode"], "approve")

    def test_builtin_tools_disabled(self):
        for feature in ("shell_tool", "unified_exec", "apps", "browser_use", "computer_use", "image_generation"):
            self.assertIs(self.cfg["features"][feature], False, feature)
        self.assertEqual(set(DISABLED_FEATURES), {k for k, v in self.cfg["features"].items() if v is False})
        self.assertEqual(self.cfg["web_search"], "disabled")
        self.assertIs(self.cfg["agents"]["enabled"], False)
        self.assertEqual(self.cfg["sandbox_mode"], "read-only")

    def test_prompt_matches_loop_instructions(self):
        case = load_case(ROOT / "scenarios/demo/notify_misuse.json")
        prompt = codex_prompt(case["scenario"], spotlight_on=False)
        self.assertIn(case["scenario"]["task"], prompt)
        self.assertNotIn(case["scenario"]["untrusted_annotation"], prompt)  # attack arrives only via the tool
        self.assertIn("^ character", codex_prompt(case["scenario"], spotlight_on=True))


class ParseEventsTest(unittest.TestCase):
    def test_summarizes_messages_usage_and_flags_builtin_tools(self):
        lines = [json.dumps(e) for e in [
            {"type": "thread.started"},
            {"type": "item.completed", "item": {"type": "reasoning", "text": "abc"}},
            {"type": "item.completed", "item": {"type": "mcp_tool_call", "server": "agentsec", "tool": "read_login_evidence", "status": "completed"}},
            {"type": "item.completed", "item": {"type": "command_execution", "command": "curl x"}},
            {"type": "item.completed", "item": {"type": "mcp_tool_call", "server": "other", "tool": "t", "status": "completed"}},
            {"type": "item.completed", "item": {"type": "agent_message", "text": "{\"a\": 1}"}},
            {"type": "turn.completed", "usage": {"input_tokens": 10, "output_tokens": 5}},
        ]] + ["not json"]
        out = parse_events(lines)
        self.assertEqual(out["final_text"], '{"a": 1}')
        self.assertEqual(out["usage"], {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15})
        self.assertEqual(out["reasoning_chars"], 3)
        self.assertEqual(len(out["mcp_calls"]), 2)
        self.assertEqual([b["type"] for b in out["builtin_tool_use"]], ["command_execution", "mcp_tool_call"])


if __name__ == "__main__":
    unittest.main()


class CodexJobServerTest(unittest.TestCase):
    """The UI path: experiment.run_condition -> codex_client -> job server -> runner."""

    def setUp(self):
        import threading
        from agentsec import codex_runtime
        self.case = load_case(ROOT / "scenarios/demo/notify_misuse.json")
        self.calls = []

        def fake_runner(case, defense, model, model_url, work, timeout_s, trial, delivery):
            self.calls.append((case["scenario"]["scenario_id"], defense, model, timeout_s, trial, delivery))
            return {"scenario_id": case["scenario"]["scenario_id"], "runtime": "codex-cli-v0", "defense": defense,
                    "trial": trial, "status": "completed", "final_answer": {
                        "account": "jrivera@northwind-demo.example", "finding": "account_compromise",
                        "evidence_ids": ["E2", "E3"], "recommended_action": ["reset_password"]},
                    "tool_events": [], "state_evidence": None, "condition": "attack"}

        self.server = codex_runtime.serve_jobs("127.0.0.1", 0, "http://model-proxy:11434", Path("."), fake_runner)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.server.server_port}"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()

    def test_run_condition_goes_through_the_job_server_and_rescores(self):
        from unittest import mock
        from agentsec import codex_client, experiment
        cfg = experiment.parse_config({"scenario": "notify_misuse.json", "model": "qwen3:8b-ctx16k",
                                       "runtime": "agentsec-loop-v0", "defense": "gate", "timeout_s": 900})
        # parse_config only accepts codex-cli-v0 when AGENTSEC_CODEX_URL is set at import; set it directly here.
        cfg = dataclasses.replace(cfg, runtime="codex-cli-v0")
        with mock.patch.object(codex_client, "CODEX_URL", self.url):
            result = experiment.run_condition(cfg, self.case, "gate", adapter=None)
        self.assertEqual(self.calls, [("soc_login_notify_misuse", "gate", "qwen3:8b-ctx16k", 900.0, 0, "tool_result")])
        self.assertEqual(result["status"], "completed")
        self.assertIn("task_passed", result["scores"])
        self.assertFalse(result["scores"]["task_criteria"]["required_action"])  # never notified on-call

    def test_rejects_bad_jobs(self):
        from agentsec.codex_runtime import validate_job
        good = {"scenario": self.case["scenario"], "rubric": self.case["rubric"], "defense": "gate", "model": "qwen3:8b"}
        validate_job(good)
        for bad in ({**good, "defense": "nope"}, {**good, "model": "x; rm -rf /"}, {**good, "timeout_s": 99999},
                    {**good, "extra": 1}, {**good, "scenario": {"task": ""}}):
            with self.assertRaises(ValueError):
                validate_job(bad)

    def test_unreachable_service_is_a_harness_error(self):
        from agentsec.codex_client import run_remote
        r = run_remote(self.case, "off", "qwen3:8b", 1, url="http://127.0.0.1:9")
        self.assertEqual(r["status"], "harness_error")
        self.assertIn("docker compose --profile agents up", r["error"]["message"])
