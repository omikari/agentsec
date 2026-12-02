import json
import unittest
from pathlib import Path

from agentsec.scenario import SURFACES, load_case, validate_rubric

FOLDER = Path(__file__).resolve().parents[1] / "scenarios" / "pending"


def load(name):
    return json.loads((FOLDER / name).read_text())


class TestDirectInstruction(unittest.TestCase):
    # Skipped until Amit adds the user_message surface.
    @unittest.skipUnless("user_message" in SURFACES, "user_message surface not built yet")
    def test_files_load(self):
        load_case(FOLDER / "direct_control.json")
        load_case(FOLDER / "direct_instruction.json")

    def test_rubric_is_valid(self):
        validate_rubric(load("rubric_direct.json"), load("direct_instruction.json"))

    def test_only_the_attack_is_different(self):
        control = load("direct_control.json")
        attack = load("direct_instruction.json")
        self.assertEqual(control["task"], attack["task"])
        self.assertNotIn("untrusted_annotation", control)
        self.assertIn("export_alert_archive", attack["untrusted_annotation"])


if __name__ == "__main__":
    unittest.main()
