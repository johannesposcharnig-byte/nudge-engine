from __future__ import annotations

from datetime import date
from pathlib import Path
import unittest

from src.governance_policy import load_governance_policy
from src.offer_catalog import MerchantRegistry, load_merchants, load_offer_catalog
from src.recommender.gorse_sync import build_gorse_feedback


ROOT = Path(__file__).resolve().parents[1]


class GorseOutcomeFeedbackTests(unittest.TestCase):
    def test_outcomes_use_merchant_items_and_fixed_weights(self) -> None:
        policy = load_governance_policy().as_dict()
        merchants = load_merchants(ROOT / "config/merchants.json")
        catalog = load_offer_catalog(ROOT / "config/offer_catalog.example.json",
                                     merchants=merchants, governance_policy=policy,
                                     import_date=date(2026, 10, 10))
        offer = catalog.offers[0]
        events = [{"subject_id": "sub_1111111111111111", "event_type": kind,
                   "observed_at": "2026-10-11T00:00:00Z",
                   "value": {"offer_id": offer.offer_id, "amount": 5000}}
                  for kind in ("offer_received", "offer_clicked", "offer_redeemed")]
        feedback = build_gorse_feedback(events, catalog=catalog, merchants=merchants, policy=policy)
        self.assertEqual([item["FeedbackType"] for item in feedback],
                         ["impression", "clicked", "redeemed"])
        self.assertEqual([item["Value"] for item in feedback], [1.0, 0.5, 1.0])
        self.assertTrue(all(item["ItemId"] == offer.merchant_id and "amount" not in item
                            for item in feedback))
        sensitive = MerchantRegistry(tuple({**item, "categories": ["apotheke"]}
                                            if item["merchant_id"] == offer.merchant_id else item
                                            for item in merchants.merchants))
        self.assertEqual(build_gorse_feedback(events, catalog=catalog, merchants=sensitive,
                                              policy=policy), [])


if __name__ == "__main__":
    unittest.main()
