from __future__ import annotations

import sys
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.sensitivity_report import MAX_FLIP_RATE, _rows, run_sensitivity
from src.offline_learning import current_weights_snapshot
from src.reward import DecisionWeights


class SensitivityTests(unittest.TestCase):
    def test_parameter_perturbation_flip_rate(self) -> None:
        self.assertEqual(len(_rows()), 500)
        weights_before = current_weights_snapshot()
        results, flips = run_sensitivity()
        self.assertEqual(current_weights_snapshot(), weights_before)
        measured = [item for item in results if item["status"] == "measured"]
        unmeasurable = {item["parameter"] for item in results if item["status"] != "measured"}
        self.assertTrue(measured)
        self.assertEqual(unmeasurable, {
            "DecisionConstants.natural_progress_prior",
            "DecisionConstants.deadline_pressure_window_days",
        })
        self.assertTrue(all(item["flip_rate"] <= MAX_FLIP_RATE for item in measured))
        margin = DecisionWeights().no_action_margin
        self.assertTrue(all(item["reward_delta"] <= 2 * margin for item in flips))


if __name__ == "__main__":
    unittest.main()
