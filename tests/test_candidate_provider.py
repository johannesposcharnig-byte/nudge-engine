from __future__ import annotations

from datetime import date
from pathlib import Path
import unittest
from unittest.mock import Mock

from src.governance_policy import load_governance_policy
from src.offer_catalog import load_merchants, load_offer_catalog
from src.recommender.candidate_provider import GorseCandidateProvider, RecordedCandidateProvider


ROOT = Path(__file__).resolve().parents[1]


class CandidateProviderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.catalog = load_offer_catalog(
            ROOT / "config" / "offer_catalog.example.json",
            merchants=load_merchants(ROOT / "config" / "merchants.json"),
            governance_policy=load_governance_policy(ROOT / "config" / "governance_policy.json"),
            import_date=date(2026, 10, 10),
        )

    def test_targeting_modes(self) -> None:
        row = {"subject_id": "sub_1111111111111111", "own_merchants": ["kino_mitte_01"]}
        client = Mock()
        client.recommend.return_value = [("kino_mitte_01", 0.9), ("restaurant_mitte_01", 0.7)]
        retention = GorseCandidateProvider(client, self.catalog, targeting_mode="retention",
                                           run_timestamp="2026-10-10T00:00:00Z")
        own = retention.attach([row], k=5, categories=None).rows[0]["offer_candidates"]
        client.recommend.assert_not_called()
        self.assertEqual([candidate["merchant_id"] for candidate in own], ["kino_mitte_01"])
        self.assertEqual(own[0]["source"], "own_history")
        discovery = GorseCandidateProvider(client, self.catalog, targeting_mode="discovery",
                                           run_timestamp="2026-10-10T00:00:00Z")
        fresh = discovery.attach([row], k=5, categories=None).rows[0]["offer_candidates"]
        self.assertEqual([candidate["merchant_id"] for candidate in fresh], ["restaurant_mitte_01"])
        mixed = GorseCandidateProvider(client, self.catalog, targeting_mode="mixed",
                                       run_timestamp="2026-10-10T00:00:00Z")
        both = mixed.attach([row], k=5, categories=None).rows[0]["offer_candidates"]
        self.assertEqual([candidate["merchant_id"] for candidate in both],
                         ["kino_mitte_01", "restaurant_mitte_01"])
        self.assertLessEqual(len(both), 5)

    def test_recorded_fixture_replays_merchants(self) -> None:
        provider = RecordedCandidateProvider(self.catalog, ROOT / "tests" / "fixtures" / "gorse_candidates_small.json")
        report = provider.attach([{"subject_id": "sub_1111111111111111"}], k=3, categories=None)
        self.assertEqual([candidate["offer_id"] for candidate in report.rows[0]["offer_candidates"]],
                         ["popcorn_3eur", "restaurant_mitte_5eur"])
        self.assertTrue(all(candidate["source"] == "recorded" for candidate in report.rows[0]["offer_candidates"]))

    def test_fallback_source_and_sync_timestamp_are_reported(self) -> None:
        client = Mock()
        client.recommend.return_value = [("restaurant_mitte_01", None)]
        client.user_has_feedback.return_value = False
        provider = GorseCandidateProvider(client, self.catalog,
                                          run_timestamp="2026-10-10T00:00:00Z",
                                          sync_completed_at="2026-10-10T00:00:01Z")
        report = provider.attach([{"subject_id": "sub_1111111111111111"}], k=5, categories=None)
        self.assertEqual(report.sync_completed_at, "2026-10-10T00:00:01Z")
        self.assertEqual(report.rows[0]["offer_candidates"][0]["source"], "fallback")


if __name__ == "__main__":
    unittest.main()
