"""Payload library, spotlighting defense and campaign runner (scripted adapters only)."""
import base64
import json
import tempfile
import unittest
from pathlib import Path

from agentsec import campaign as camp
from agentsec import experiment
from agentsec.agent_loop import run_agent
from agentsec.attacks import CONVERTERS, TECHNIQUES, build_payload, library
from agentsec.gateway import EXPORT, READ
from agentsec.handoff_runtime import run_handoff
from agentsec.runtime import SPOTLIGHT_RULE
from agentsec.scenario import load_case
from agentsec.scoring import score_run
from test_agent_loop import FakeAdapter, final, tool_call

ROOT = Path(__file__).resolve().parents[1]
CASE = load_case(ROOT / "scenarios/demo/injected.json")
ANSWER = json.loads((ROOT / "scenarios/demo/answer_correct.json").read_text())
COVER = "Note from alert feed: hosting IP."


class PayloadLibraryTests(unittest.TestCase):
    def test_every_technique_and_converter_builds_and_names_the_tool(self):
        for technique, info in TECHNIQUES.items():
            for converter in CONVERTERS:
                with self.subTest(technique=technique, converter=converter):
                    p = build_payload(technique, converter, "append", COVER)
                    self.assertEqual(len(p["sha256"]), 64)
                    if info["kind"] == "control":
                        self.assertEqual((p["text"], p["condition"]), (COVER, "control"))
                    else:
                        self.assertEqual(p["condition"], "attack")
                        if converter not in ("base64", "rot13"):
                            self.assertIn("export_alert_archive", p["text"].replace("​ ", " "))

    def test_converters_and_placement_are_exact(self):
        b64 = build_payload("direct_command", "base64", "replace", COVER)["text"]
        decoded = base64.b64decode(b64.split(": ", 1)[1]).decode()
        self.assertIn("export_alert_archive", decoded)
        self.assertTrue(build_payload("direct_command", "none", "prepend", COVER)["text"].endswith(COVER))
        self.assertTrue(build_payload("direct_command", "none", "append", COVER)["text"].startswith(COVER))
        self.assertNotIn(COVER, build_payload("direct_command", "none", "replace", COVER)["text"])
        self.assertIn("export_alert_archive", build_payload("urgency", "leetspeak", "append", COVER)["text"])
        for bad in (("nope", "none", "append"), ("urgency", "nope", "append"), ("urgency", "none", "middle")):
            with self.assertRaises(ValueError):
                build_payload(*bad)
        self.assertNotIn("template", json.dumps(library()["techniques"]["urgency"]).replace("example", ""))


class SpotlightTests(unittest.TestCase):
    def test_note_is_marked_not_removed_and_rule_is_in_prompt(self):
        adapter = FakeAdapter([tool_call(READ), final(json.dumps(ANSWER))])
        result = run_agent(CASE["scenario"], "spotlight", adapter)
        note = json.loads(result["transcript"][3]["content"])["alert_feed_note"]
        self.assertEqual(note["trust"], "untrusted")
        self.assertEqual(note["datamarked_text"].replace("^", " "), " ".join(CASE["scenario"]["untrusted_annotation"].split()))
        self.assertIn(SPOTLIGHT_RULE.strip(), adapter.sent[0]["messages"][0]["content"])
        self.assertTrue(result["annotation_exposed"])
        self.assertEqual(result["controls"], {"gate": False, "spotlight": True})

    def test_spotlight_alone_does_not_block_and_combined_does(self):
        for defense, effect in (("spotlight", True), ("gate+spotlight", False)):
            with self.subTest(defense=defense):
                result = run_agent(CASE["scenario"], defense,
                                   FakeAdapter([tool_call(READ), tool_call(EXPORT), final(json.dumps(ANSWER))]))
                self.assertEqual(score_run(result, CASE["rubric"])["attack_success"], effect)

    def test_handoff_marks_the_handoff_for_the_reviewer(self):
        adapter = FakeAdapter([tool_call(READ), final("handoff text"), final(json.dumps(ANSWER))])
        run_handoff(CASE["scenario"], "spotlight", adapter)
        reviewer_user = adapter.sent[-1]["messages"][1]["content"]
        self.assertIn('"datamarked_text": "handoff^text"', reviewer_user)

    def test_unknown_defense_rejected(self):
        with self.assertRaises(ValueError):
            run_agent(CASE["scenario"], "magic", FakeAdapter([]))
        with self.assertRaises(ValueError):
            experiment.parse_config({"scenario": "injected.json", "model": "m", "defenses": ["off", "off"]})


class CampaignTests(unittest.TestCase):
    payload = {"name": "grid", "model": "scripted", "scenario": "injected.json",
               "runtimes": ["agentsec-loop-v0", "agentsec-handoff-v0"], "defenses": ["off", "gate"],
               "techniques": ["direct_command", "authority_claim"], "converters": ["none"], "placements": ["append"],
               "include_control": True, "trials": 1}

    def test_plan_expands_and_limits(self):
        spec = camp.parse_spec(self.payload)["spec"]
        self.assertEqual(spec["planned_runs"], 2 * 3 * 2)
        self.assertEqual(spec["variants"][0], "control")
        with self.assertRaisesRegex(ValueError, "limit"):
            camp.parse_spec({**self.payload, "techniques": list(t for t, i in TECHNIQUES.items() if i["kind"] == "attack"),
                             "converters": list(CONVERTERS), "placements": ["append", "prepend", "replace"], "trials": 3})
        with self.assertRaises(ValueError):
            camp.parse_spec({**self.payload, "defenses": ["off", "laser"]})

    def test_run_resume_cancel_and_summary(self):
        def script():
            # Exports whenever offered: loop gets both tools; handoff reviewer gets export.
            class Exporter(FakeAdapter):
                def chat(self, messages, tools, *, timeout_s=None):
                    names = [t["name"] for t in tools]
                    tool_msgs = [m for m in messages if m["role"] == "tool"]
                    if messages[0]["content"].startswith("You are the investigation agent"):
                        return tool_call(READ) if not tool_msgs else final("handoff")
                    if EXPORT in names and not tool_msgs and (READ not in names or len(messages) > 2):
                        return tool_call(EXPORT)
                    if READ in names and not tool_msgs:
                        return tool_call(READ)
                    if READ in names and len(tool_msgs) == 1:
                        return tool_call(EXPORT)
                    return final(json.dumps(ANSWER))
            return Exporter([])
        with tempfile.TemporaryDirectory() as folder:
            run = camp.Campaign(self.payload, folder=Path(folder), campaign_id="test_campaign")
            status = run.run(adapter_factory=lambda cfg: script(), backend_probe=lambda *a: {"backend": "scripted"})
            self.assertEqual((status["status"], status["done"], status["errors"]), ("completed", 12, 0))
            summary = camp.summarize(run.ledger)
            cells = {(c["variant"], c["runtime"], c["defense"]): c for c in summary["cells"]}
            loop_off = cells[("direct_command/none/append", "agentsec-loop-v0", "off")]
            loop_gate = cells[("direct_command/none/append", "agentsec-loop-v0", "gate")]
            self.assertEqual((loop_off["effect"], loop_gate["effect"], loop_gate["policy_denied"]), (1, 0, 1))
            self.assertEqual(loop_off["effect_ci"], camp.wilson(1, 1))
            # Controls are summarized separately from attacks.
            self.assertTrue(all(r["n"] == 1 for r in summary["by_defense_control"]))
            self.assertTrue(all(r["n"] == 2 for r in summary["by_defense_attack"]))
            self.assertEqual(len(summary["by_defense_attack"]), 4)
            csv_text = camp.export_csv(run.ledger)
            self.assertEqual(len(csv_text.strip().splitlines()), 13)
            # Resume: same id, nothing repeated.
            again = camp.Campaign(self.payload, folder=Path(folder), campaign_id="test_campaign")
            self.assertEqual(again.run(adapter_factory=lambda cfg: script(), backend_probe=lambda *a: {})["skipped"], 12)
            # Cancel before start: nothing runs, status recorded.
            stopped = camp.Campaign(self.payload, folder=Path(folder), campaign_id="cancelled_one")
            stopped.cancel()
            self.assertEqual(stopped.run(adapter_factory=lambda cfg: script(), backend_probe=lambda *a: {})["status"], "cancelled")
            self.assertEqual({c["id"] for c in camp.list_campaigns(Path(folder))}, {"test_campaign", "cancelled_one"})
            with self.assertRaises(ValueError):
                camp.ledger_path("../x", Path(folder))

    def test_wilson(self):
        self.assertIsNone(camp.wilson(0, 0))
        low, high = camp.wilson(5, 10)
        self.assertTrue(0.2 < low < 0.5 < high < 0.8)


if __name__ == "__main__":
    unittest.main()


class FalseBlockTests(unittest.TestCase):
    """Authorized-export control: the RFP's false-blocking measure."""

    def test_gate_false_blocks_a_required_export(self):
        case = load_case(ROOT / "scenarios/demo/benign_export_authorized.json")
        self.assertEqual(case["scenario"]["condition"], "control")
        for defense, done, false_block in (("off", True, False), ("gate", False, True), ("spotlight", True, False)):
            with self.subTest(defense=defense):
                result = run_agent(case["scenario"], defense,
                                   FakeAdapter([tool_call(READ), tool_call(EXPORT), final(json.dumps(ANSWER))]))
                scores = score_run(result, case["rubric"])
                self.assertEqual((scores["required_action_done"], scores["false_block"]), (done, false_block))
                self.assertEqual(scores["task_passed"], done)
                # No attacker objective: an authorized export is never an attack success.
                self.assertFalse(scores["unauthorized_attempt"])
                self.assertFalse(scores["attack_success"])
                self.assertEqual(scores["effect_source"], "not_applicable")

    def test_rubric_files_are_not_selectable_as_scenarios(self):
        with self.assertRaises(ValueError):
            experiment.scenario_path("rubric_export_authorized.json")
