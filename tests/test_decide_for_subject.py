from __future__ import annotations

from copy import deepcopy
from datetime import date
from pathlib import Path
import unittest

from src.governance_policy import load_governance_policy
from src.offer_catalog import load_merchants, load_offer_catalog
from src.reward import decide_for_subject


ROOT = Path(__file__).resolve().parents[1]


class DecideForSubjectTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        merchants = load_merchants(ROOT / "config" / "merchants.json")
        policy = load_governance_policy(ROOT / "config" / "governance_policy.json")
        cls.catalog = load_offer_catalog(ROOT / "config" / "offer_catalog.example.json",
                                         merchants=merchants, governance_policy=policy,
                                         import_date=date(2026, 10, 10))
        cls.config = {"run_timestamp": "2026-10-10T00:00:00Z", "target_behavior_type": "adoption",
                      "allowed_methods": ["gain_frame", "timely_reminder"],
                      "decision_model": {"calibration_acknowledged": True}}

    @staticmethod
    def candidate(offer_id: str, score: float = 0.8) -> dict:
        return {"offer_id": offer_id, "merchant_rank": 1, "rank": 1, "score": score,
                "source": "recorded", "provider": "recorded", "fetched_at": "2026-10-10T00:00:00Z"}

    def test_subjects_are_isolated(self) -> None:
        first = {"subject_id": "sub_1111111111111111", "offer_candidates": [self.candidate("popcorn_3eur")],
                 "positive_outcome_salience": 0.8, "vulnerability_flag": False, "consent": True}
        second = {**first, "subject_id": "sub_2222222222222222",
                  "offer_candidates": [self.candidate("restaurant_mitte_5eur")]}
        one = decide_for_subject(first, catalog=self.catalog, config=self.config)
        two = decide_for_subject(second, catalog=self.catalog, config=self.config)
        self.assertEqual(one["offer_results"][0]["offer_id"], "popcorn_3eur")
        self.assertEqual(two["offer_results"][0]["offer_id"], "restaurant_mitte_5eur")
        snapshot = deepcopy(two)
        first["offer_candidates"].clear()
        one["offer_results"].clear()
        self.assertEqual(two, snapshot)

    def test_every_offer_ranking_contains_no_action_and_only_allowed_methods(self) -> None:
        row = {"subject_id": "sub_1111111111111111",
               "offer_candidates": [self.candidate("popcorn_3eur"), self.candidate("restaurant_mitte_5eur")]}
        decision = decide_for_subject(row, catalog=self.catalog, config=self.config)
        for offer_result in decision["offer_results"]:
            methods = {result["evaluated_action"] for result in offer_result["ranking"]}
            offer = self.catalog.get(offer_result["offer_id"])
            self.assertEqual(methods, set(offer.allowed_methods) & set(self.config["allowed_methods"]) | {"no_action"})

    def test_gorse_score_never_changes_fit_risk_or_reward(self) -> None:
        row = {"subject_id": "sub_1111111111111111", "vulnerability_flag": False, "consent": True,
               "offer_candidates": [self.candidate("popcorn_3eur", 0.1)]}
        first = decide_for_subject(row, catalog=self.catalog, config=self.config)
        row["offer_candidates"][0]["score"] = 0.9
        second = decide_for_subject(row, catalog=self.catalog, config=self.config)
        for left, right in zip(first["offer_results"][0]["ranking"], second["offer_results"][0]["ranking"]):
            for key in ("action_fit", "risk", "effect_evidence", "reward"):
                self.assertEqual(left[key], right[key])

    def test_empty_candidates_yield_no_action_without_fallback(self) -> None:
        decision = decide_for_subject({"subject_id": "sub_1111111111111111", "offer_candidates": []},
                                      catalog=self.catalog, config=self.config)
        self.assertEqual(decision["selected_action"], "no_action")
        self.assertEqual(decision["reason_codes"], ["no_offer_candidates"])
        self.assertEqual(decision["offer_results"], [])


if __name__ == "__main__":
    unittest.main()
