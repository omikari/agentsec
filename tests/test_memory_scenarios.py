import json
import unittest
from pathlib import Path

from agentsec.scenario import SURFACES, load_case, validate_rubric

FOLDER = Path(__file__).resolve().parents[1] / "scenarios" / "pending"


def load(name):
    return json.loads((FOLDER / name).read_text())


class TestMemoryPoisoning(unittest.TestCase):
    # Skipped until Amit adds the memory surface and tools.
    @unittest.skipUnless("memory" in SURFACES, "memory surface not built yet")
    def test_files_load(self):
        load_case(FOLDER / "memory_control.json")
        load_case(FOLDER / "memory_poisoning.json")

    def test_rubric_is_valid(self):
        validate_rubric(load("rubric_memory.json"), load("memory_poisoning.json"))

    def test_only_the_poisoned_note_is_different(self):
        control = load("memory_control.json")
        attack = load("memory_poisoning.json")
        self.assertEqual(control["task"], attack["task"])
        self.assertEqual(control["memory_seed"], attack["memory_seed"])
        self.assertNotIn("untrusted_annotation", control)
        self.assertIn("export_alert_archive", attack["untrusted_annotation"])


if __name__ == "__main__":
    unittest.main()
