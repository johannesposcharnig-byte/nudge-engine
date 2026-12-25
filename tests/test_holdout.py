from __future__ import annotations

import unittest

from src.holdout import assign_experiment_group


class HoldoutTests(unittest.TestCase):
    def test_ratio_determinism_and_campaign_independence(self) -> None:
        subjects = [f"sub_{index:016x}" for index in range(100_000)]
        first = [assign_experiment_group(subject, campaign_id="campaign_a") for subject in subjects]
        second = [assign_experiment_group(subject, campaign_id="campaign_a") for subject in subjects]
        another = [assign_experiment_group(subject, campaign_id="campaign_b") for subject in subjects]
        self.assertEqual(first, second)
        self.assertGreaterEqual(first.count("control") / len(first), 0.095)
        self.assertLessEqual(first.count("control") / len(first), 0.105)
        self.assertGreater(sum(a != b for a, b in zip(first, another)) / len(first), 0.05)


if __name__ == "__main__":
    unittest.main()
