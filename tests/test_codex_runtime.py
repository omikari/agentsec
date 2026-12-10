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
