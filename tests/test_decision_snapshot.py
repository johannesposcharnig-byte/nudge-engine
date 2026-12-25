from __future__ import annotations

import hashlib
import json
import sys
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.decision_snapshot import LEGACY_PATH, V3_PATH, current_decisions
from src.adaptation import generate_100_person_adaptation_sample
from src.reward import policy_decision_for_person


class DecisionSnapshotTests(unittest.TestCase):
    def test_hundred_person_snapshot_legacy(self) -> None:
        expected = json.loads(LEGACY_PATH.read_text(encoding="utf-8"))
        self.assertEqual(len(expected), 100)
        self.assertEqual(
            hashlib.sha256(LEGACY_PATH.read_bytes()).hexdigest(),
            "ae518bd040394e883336eab2941ceba43ae9cedccd57dd1ad824757adade23b8",
        )

    def test_hundred_person_snapshot_v3(self) -> None:
        expected = json.loads(V3_PATH.read_text(encoding="utf-8"))
        actual = current_decisions()
        self.assertEqual(len(actual), 100)
        self.assertEqual(actual, expected)

        without_behavior_type = []
        for person in generate_100_person_adaptation_sample(seed=41):
            context = {key: value for key, value in person.items() if key != "target_behavior_type"}
            without_behavior_type.append(policy_decision_for_person(context)["selected_action"])
        self.assertEqual(without_behavior_type.count("gain_frame"), 0)


if __name__ == "__main__":
    unittest.main()
