from __future__ import annotations

from datetime import date
import json
from pathlib import Path
import tempfile
import unittest

from src.batch_runner import BatchConfig, run_policy_batch
from src.governance_policy import load_governance_policy
from src.offer_catalog import load_merchants, load_offer_catalog
from src.pii_vault import stable_subject_id, verify_identity_stability
from src.recommender.candidate_provider import RecordedCandidateProvider
from src.signal_builder import SignalBuilderConfig, build_signal_vector


ROOT = Path(__file__).resolve().parents[1]


class Phase4PipelineTests(unittest.TestCase):
    def test_raw_history_to_review_pack(self) -> None:
        raw = [{"user_id": "customer-1", "observed_at": "2026-10-09T10:00:00Z",
                "event_type": "purchase", "value": {"merchant_id": "restaurant_mitte_01",
                                                    "category": "restaurant", "amount": 12.0}}]
        self.assertEqual(verify_identity_stability(raw, "user_id").status, "ok")
        subject_id = stable_subject_id("customer-1", secret_key="synthetic-test-secret")
        observations = [{"subject_id": subject_id, "observed_at": item["observed_at"],
                         "event_type": item["event_type"], "value": item["value"]} for item in raw]
        vector = build_signal_vector(observations, config=SignalBuilderConfig(
            as_of="2026-10-10T00:00:00Z", target_category="restaurant", target_merchant_id=None,
        ), peer_stats=None)
        row = {**vector.as_row(), "consent": True, "vulnerability_flag": False,
               "double_opt_in_confirmed": True, "channels_available": ["email"],
               "experiment_group": "treatment"}
        self.assertIn("restaurant_mitte_01", row["own_merchants"])
        policy = load_governance_policy(ROOT / "config" / "governance_policy.json")
        catalog = load_offer_catalog(ROOT / "config" / "offer_catalog.example.json",
                                     merchants=load_merchants(ROOT / "config" / "merchants.json"),
                                     governance_policy=policy, import_date=date(2026, 10, 10))
        provider = RecordedCandidateProvider(
            catalog, {subject_id: [{"merchant_id": "restaurant_mitte_01", "score": 0.6}]},
            targeting_mode="retention", run_timestamp="2026-10-10T00:00:00Z",
        )
        config = {"run_id": "pipeline-synthetic", "run_timestamp": "2026-10-10T00:00:00Z",
                  "campaign_id": "restaurant_synthetic", "target_category": "restaurant",
                  "target_behavior_type": "adoption", "holdout_ratio": 0.0,
                  "allowed_methods": ["gain_frame", "transparency_explanation"],
                  "decision_model": {"calibration_acknowledged": True},
                  "targeting_mode": "retention", "mode": "shadow", "channels": ["app_push", "email"]}
        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary) / "decisions.jsonl"
            result = run_policy_batch([row], catalog=catalog, provider=provider, config=config,
                                      batch=BatchConfig(output_path=output))
            self.assertEqual(result.status, "completed")
            decision = json.loads(output.read_text().splitlines()[0])
            self.assertEqual(decision["subject_id"], subject_id)
            self.assertEqual(decision["offer_results"][0]["offer_id"], "restaurant_mitte_5eur")
            self.assertEqual(result.review_pack["sample"][0]["subject_id"], subject_id)
            self.assertTrue(Path(f"{output}.review.md").exists())


if __name__ == "__main__":
    unittest.main()
