from __future__ import annotations

from datetime import date
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock

from src.governance_policy import load_governance_policy
from src.offer_catalog import MerchantRegistry, load_merchants, load_offer_catalog
from src.recommender.gorse_sync import (build_gorse_feedback, build_gorse_items,
                                        build_gorse_users, sync)


ROOT = Path(__file__).resolve().parents[1]


class GorseSyncTests(unittest.TestCase):
    def test_user_payload_rejects_pii_and_forbidden_labels(self) -> None:
        base = {"subject_id": "sub_1111111111111111", "consent": True}
        self.assertEqual(build_gorse_users([base], label_allowlist=()),
                         [{"UserId": base["subject_id"], "Labels": {}, "Comment": ""}])
        self.assertEqual(build_gorse_users([{**base, "consent": False}], label_allowlist=()), [])
        for labels, allowlist in [
            ({"segment": "x"}, ()),
            ({"segment": "a@example.org"}, ("segment",)),
            ({"segment": "+49 123 45678901"}, ("segment",)),
            ({"income": "high"}, ("income",)),
            ({"health_status": "good"}, ("health_status",)),
        ]:
            with self.subTest(labels=labels), self.assertRaises(ValueError):
                build_gorse_users([{**base, "user_labels": labels}], label_allowlist=allowlist)

    def test_sensitive_merchants_and_purchase_feedback_are_excluded(self) -> None:
        policy = load_governance_policy().as_dict()
        registry = load_merchants(ROOT / "config/merchants.json")
        catalog = load_offer_catalog(ROOT / "config/offer_catalog.example.json", merchants=registry,
                                     governance_policy=policy, import_date=date(2026, 10, 10))
        sensitive = MerchantRegistry(tuple({**merchant, "categories": ["apotheke"]}
                                           if merchant["merchant_id"] == "kino_mitte_01" else merchant
                                           for merchant in registry.merchants))
        self.assertNotIn("kino_mitte_01", [item["ItemId"] for item in
                                        build_gorse_items(sensitive, policy=policy,
                                                          timestamp="2026-10-10T00:00:00Z")])
        events = [{"subject_id": "sub_1111111111111111", "event_type": "purchase",
                   "observed_at": "2026-10-10T00:00:00Z",
                   "value": {"merchant_id": "kino_mitte_01", "amount": 5000}}]
        self.assertEqual(build_gorse_feedback(events, catalog=catalog, merchants=sensitive,
                                              policy=policy), [])
        payload = build_gorse_feedback(events, catalog=catalog, merchants=registry, policy=policy)
        self.assertEqual(payload[0]["Value"], 1.0)
        self.assertEqual(payload[0]["FeedbackType"], "purchase")
        self.assertNotIn("amount", payload[0])
        top_level = [{"subject_id": "sub_1111111111111111", "event_type": "purchase",
                      "observed_at": "2026-10-10T00:00:00Z", "merchant_id": "kino_mitte_01",
                      "amount": 5000}]
        self.assertEqual(build_gorse_feedback(top_level, catalog=catalog, merchants=registry,
                                              policy=policy)[0]["ItemId"], "kino_mitte_01")

    def test_sync_refuses_key_rotation_before_remote_write(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp) / "state.json"
            client = Mock()
            client.upsert_users.side_effect = lambda rows: len(rows)
            client.upsert_items.side_effect = lambda rows: len(rows)
            client.upsert_feedback.side_effect = lambda rows: len(rows)
            report = sync(client, users=[], items=[], feedback=[], state_path=state)
            self.assertTrue(report.sync_completed_at)
            client.reset_mock()
            with self.assertRaisesRegex(ValueError, "full re-sync"):
                sync(client, users=[], items=[], feedback=[], state_path=state, key_version="v2")
            client.assert_not_called()

    def test_removed_merchant_is_hidden_after_prior_sync(self) -> None:
        item = {"ItemId": "merchant_1", "IsHidden": False, "Categories": ["kino"],
                "Labels": {}, "Timestamp": "2026-10-10T00:00:00Z", "Comment": ""}
        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp) / "state.json"
            client = Mock()
            client.upsert_users.side_effect = lambda rows: len(rows)
            client.upsert_items.side_effect = lambda rows: len(rows)
            client.upsert_feedback.side_effect = lambda rows: len(rows)
            sync(client, users=[], items=[item], feedback=[], state_path=state)
            client.reset_mock()
            sync(client, users=[], items=[], feedback=[], state_path=state)
            client.hide_item.assert_called_once_with("merchant_1")


if __name__ == "__main__":
    unittest.main()
