from __future__ import annotations

import unittest
from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.simulation import ab_mean_difference_ci, bootstrap_mean_difference_ci, simulate_ab_outcomes, student_t_ppf


class SimulationTests(unittest.TestCase):
    def test_welch_t_interval_matches_tables(self) -> None:
        small = ab_mean_difference_ci([1, 2, 3, 4, 5], [0, 1, 2, 3, 4])
        se = 1.0
        self.assertEqual(small.ci_method, "welch_t")
        self.assertAlmostEqual(small.degrees_of_freedom, 8.0)
        self.assertAlmostEqual((small.ci_upper - small.effect_estimate) / se, 2.306, delta=0.005)
        self.assertTrue(small.small_sample_warning)
        self.assertEqual(small.as_uncertainty()["degrees_of_freedom"], 8.0)
        self.assertTrue(small.as_uncertainty()["small_sample_warning"])

        large = ab_mean_difference_ci(list(range(200)), list(range(200)))
        large_se = ((200 * 201 / 12) * (2 / 200)) ** 0.5
        self.assertGreaterEqual((large.ci_upper - large.effect_estimate) / large_se, 1.96)
        self.assertLessEqual((large.ci_upper - large.effect_estimate) / large_se, 1.98)
        self.assertFalse(large.small_sample_warning)

        for df, expected in [(1, 12.706), (2, 4.303), (5, 2.571), (10, 2.228),
                             (18, 2.101), (30, 2.042), (100, 1.984)]:
            self.assertAlmostEqual(student_t_ppf(0.975, df), expected, delta=0.002)
        self.assertAlmostEqual(student_t_ppf(0.95, 10), 1.812, delta=0.002)
        self.assertAlmostEqual(student_t_ppf(0.995, 10), 3.169, delta=0.002)

    def test_ab_simulation_ci_contains_known_effect(self) -> None:
        treatment, control = simulate_ab_outcomes(sample_size=400, treatment_effect=0.5, seed=2)
        interval = ab_mean_difference_ci(treatment, control, confidence_level=0.95)

        self.assertLess(interval.ci_lower, 0.5)
        self.assertGreater(interval.ci_upper, 0.5)
        self.assertEqual(interval.confidence_level, 0.95)
        self.assertFalse(interval.contains_null)

    def test_bootstrap_ci_marks_exploratory_confidence_level(self) -> None:
        treatment, control = simulate_ab_outcomes(sample_size=80, treatment_effect=0.4, seed=3)
        interval = bootstrap_mean_difference_ci(treatment, control, confidence_level=0.90, iterations=200)

        self.assertEqual(interval.confidence_level, 0.90)
        self.assertEqual(interval.ci_method, "bootstrap")
        self.assertEqual(interval.sample_size, 80)
        self.assertIn("ci_lower", interval.as_uncertainty())


if __name__ == "__main__":
    unittest.main()
