from __future__ import annotations

from datetime import date
import os
from pathlib import Path
import tempfile
import unittest

from src.governance_policy import load_governance_policy
from src.offer_catalog import load_merchants, load_offer_catalog
from src.recommender.candidate_provider import GorseCandidateProvider
from src.recommender.gorse_client import GorseClient
from src.recommender.gorse_sync import (build_gorse_feedback, build_gorse_items,
                                        build_gorse_users, sync)


ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(os.environ.get("GORSE_BASE_URL") and os.environ.get("GORSE_API_KEY"),
                     "requires GORSE_BASE_URL and GORSE_API_KEY")
class GorseIntegrationTests(unittest.TestCase):
    def test_roundtrip_against_live_gorse(self) -> None:
        client = GorseClient(os.environ["GORSE_BASE_URL"], os.environ["GORSE_API_KEY"])
        self.assertTrue(client.ready())
        policy = load_governance_policy().as_dict()
        registry = load_merchants(ROOT / "config/merchants.json")
        catalog = load_offer_catalog(ROOT / "config/offer_catalog.example.json", merchants=registry,
                                     governance_policy=policy, import_date=date(2026, 10, 10))
        user_ids = [f"sub_{index:016x}" for index in (1001, 1002, 1003)]
        users = build_gorse_users([{"subject_id": subject_id, "consent": True}
                                   for subject_id in user_ids], label_allowlist=())
        items = build_gorse_items(registry, policy=policy, timestamp="2026-10-10T00:00:00Z")[:2]
        event_merchants = [items[0]["ItemId"], items[1]["ItemId"],
                           items[0]["ItemId"], items[1]["ItemId"]]
        events = [{"subject_id": user_ids[index % 3], "event_type": "purchase",
                   "observed_at": "2026-10-10T00:00:00Z",
                   "value": {"merchant_id": merchant_id}} for index, merchant_id in enumerate(event_merchants)]
        feedback = build_gorse_feedback(events, catalog=catalog, merchants=registry, policy=policy)
        with tempfile.TemporaryDirectory() as tmp:
            report = sync(client, users=users, items=items, feedback=feedback,
                          state_path=Path(tmp) / "sync_state.json")
        self.assertEqual((report.users_synced, report.items_synced, report.feedback_synced), (3, 2, 4))
        self.assertTrue(client.user_has_feedback(user_ids[0]))
        recommendations = client.recommend(user_ids[0], n=5)
        self.assertLessEqual(len(recommendations), 5)
        self.assertTrue(all(merchant_id in {item["merchant_id"] for item in registry.merchants}
                            for merchant_id, _score in recommendations))
        provider = GorseCandidateProvider(client, catalog, run_timestamp="2026-10-10T00:00:00Z")
        attached = provider.attach([{"subject_id": user_ids[0]}], k=5, categories=None)
        self.assertTrue(all(catalog.get(candidate["offer_id"]) is not None
                            for candidate in attached.rows[0]["offer_candidates"]))


if __name__ == "__main__":
    unittest.main()
