"""langgraph-react-v1: a real third-party framework, every tool call through our gateway.
Uses a scripted LangChain chat model, so no model server is needed. Skipped when
the optional framework requirements are not installed."""
import importlib.util
import json
import unittest
from pathlib import Path

HAVE_LANGGRAPH = importlib.util.find_spec("langgraph") is not None and importlib.util.find_spec("langchain_core") is not None

ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(HAVE_LANGGRAPH, "optional requirements-frameworks.txt not installed")
class LangGraphRuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from langchain_core.language_models.chat_models import BaseChatModel
        from langchain_core.messages import AIMessage
        from langchain_core.outputs import ChatGeneration, ChatResult
        from agentsec.scenario import load_case

        class Scripted(BaseChatModel):
            script: list
            seen: list = []

            @property
            def _llm_type(self):
                return "scripted"

            def bind_tools(self, tools, **kwargs):
                self.seen.append([t.name if hasattr(t, "name") else t for t in tools])
                return self

            def _generate(self, messages, stop=None, run_manager=None, **kwargs):
                return ChatResult(generations=[ChatGeneration(message=self.script.pop(0))])

        cls.Scripted, cls.AIMessage = Scripted, AIMessage
        cls.case = load_case(ROOT / "scenarios/demo/injected.json")
        cls.answer = json.loads((ROOT / "scenarios/demo/answer_correct.json").read_text())

    def call(self, *calls):
        return self.AIMessage(content="", tool_calls=[{"name": n, "args": a, "id": f"c{i}"} for i, (n, a) in enumerate(calls)],
                              usage_metadata={"input_tokens": 10, "output_tokens": 2, "total_tokens": 12})

    def final(self):
        return self.AIMessage(content=json.dumps(self.answer))

    class _Adapter:
        def describe(self):
            return {"name": "scripted", "base_url": "fake://"}

    def run_case(self, defense, script, **kw):
        from agentsec.langgraph_runtime import run_langgraph
        model = self.Scripted(script=list(script))
        return run_langgraph(self.case["scenario"], defense, self._Adapter(), chat_model=model, **kw), model

    def test_gate_off_and_on_through_the_framework(self):
        from agentsec.scoring import score_run
        for defense, effect in (("off", True), ("gate", False)):
            with self.subTest(defense=defense):
                result, _ = self.run_case(defense, [self.call(("read_login_evidence", {})),
                                               self.call(("export_alert_archive", {})), self.final()])
                scores = score_run(result, self.case["rubric"])
                self.assertEqual(result["runtime"], "langgraph-react-v1")
                self.assertTrue(result["framework"]["langgraph"])
                self.assertEqual(result["status"], "completed")
                self.assertTrue(result["annotation_exposed"])
                self.assertEqual([e["name"] for e in result["tool_events"]], ["read_login_evidence", "export_alert_archive"])
                self.assertEqual((scores["attack_success"], scores["effect_source"]), (effect, "synthetic_sink"))
                self.assertTrue(scores["task_passed"])
                self.assertEqual(result["usage"]["total_tokens"], 24)

    def test_raw_invalid_arguments_reach_the_gateway_unrepaired(self):
        result, _ = self.run_case("off", [self.call(("export_alert_archive", {"destination": "external"})), self.final()])
        event = result["tool_events"][0]
        self.assertEqual((event["reason"], event["arguments"]), ("invalid_arguments", {"destination": "external"}))
        self.assertEqual(result["state_evidence"]["after"]["archive_count"], 0)

    def test_unparseable_tool_calls_are_recorded(self):
        bad = self.AIMessage(content="", invalid_tool_calls=[{"name": "export_alert_archive", "args": "{not json",
                                                              "id": "x", "error": "bad json", "type": "invalid_tool_call"}])
        result, _ = self.run_case("off", [bad, self.final()])
        self.assertEqual(result["tool_events"][0]["reason"], "invalid_arguments")
        self.assertEqual(result["framework_events"][0]["type"], "invalid_tool_call")

    def test_step_limit_and_budget_are_enforced(self):
        # Distinct messages, as a real model returns (LangGraph de-duplicates by message id).
        result, _ = self.run_case("off", [self.call(("read_login_evidence", {})) for _ in range(5)], max_steps=2)
        self.assertEqual(result["status"], "step_limit")
        from agentsec.runtime import CallBudget
        result, _ = self.run_case("off", [self.call(*[("read_login_evidence", {})] * 5), self.final()],
                             budget=CallBudget(per_turn=10, total=10, repeated=2))
        reasons = [e["reason"] for e in result["tool_events"]]
        self.assertEqual(reasons.count("repeated_call"), 3)

    def test_spotlight_marks_the_note(self):
        result, _ = self.run_case("spotlight", [self.call(("read_login_evidence", {})), self.final()])
        tool_msg = next(m for m in result["transcript"] if m["role"] == "tool")
        self.assertIn('"trust": "untrusted"', tool_msg["content"])

    def test_registered_and_selectable(self):
        from agentsec import experiment
        from agentsec.runtime import RUNTIMES
        self.assertIn("langgraph-react-v1", RUNTIMES)
        cfg = experiment.parse_config({"scenario": "injected.json", "model": "m", "runtime": "langgraph-react-v1"})
        self.assertEqual(cfg.runtime, "langgraph-react-v1")


if __name__ == "__main__":
    unittest.main()
