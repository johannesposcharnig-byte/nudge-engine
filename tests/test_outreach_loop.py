from __future__ import annotations

from datetime import date
import json
from pathlib import Path
import tempfile
import unittest

from src.batch_runner import BatchConfig, run_policy_batch
from src.governance_policy import load_governance_policy
from src.offer_catalog import load_merchants, load_offer_catalog
from src.outcome_store import LocalOutcomeStore
from src.outreach_loop import (import_exposure_feedback, load_exposure_history,
                               merge_exposure_events, variant_key)
from src.recommender.candidate_provider import RecordedCandidateProvider
from src.signal_builder import SignalBuilderConfig, build_signal_vector


ROOT = Path(__file__).resolve().parents[1]


class OutreachLoopTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.policy = load_governance_policy().as_dict()
        cls.policy["min_shadow_runs"] = 0
        cls.catalog = load_offer_catalog(ROOT / "config/offer_catalog.example.json",
                                         merchants=load_merchants(ROOT / "config/merchants.json"),
                                         governance_policy=cls.policy,
                                         import_date=date(2026, 10, 10))

    @staticmethod
    def row(index: int) -> dict:
        return {"subject_id": f"sub_{index:016x}", "consent": True,
                "vulnerability_flag": False, "double_opt_in_confirmed": True,
                "experiment_group": "treatment", "channels_available": ["app_push"],
                "baseline_activation_score": 0.0,
                "own_merchants": ["restaurant_mitte_01"]}

    def config(self, run_id: str, at: str) -> dict:
        return {"run_id": run_id, "run_timestamp": at, "campaign_id": "restaurants_q4_2026",
                "target_category": "restaurant", "target_behavior_type": "adoption",
                "holdout_ratio": 0.0, "allowed_methods": ["gain_frame", "timely_reminder"],
                "decision_model": {"calibration_acknowledged": True},
                "targeting_mode": "retention", "mode": "live", "channels": ["app_push"],
                "governance_policy": self.policy}

    def batch(self, root: Path, run_id: str) -> BatchConfig:
        return BatchConfig(output_path=root / f"{run_id}.decisions.jsonl",
                           decision_log_path=root / "decision_log.json",
                           content_dir=root / "content", outreach_dir=root / "outreach",
                           erasure_path=root / "erasure.json")

    def provider(self) -> RecordedCandidateProvider:
        return RecordedCandidateProvider(self.catalog, {}, targeting_mode="retention",
                                         run_timestamp="2026-10-10T00:00:00Z")

    @staticmethod
    def approve_variant(root: Path) -> None:
        path = root / "content/restaurants_q4_2026/approved_variants.json"
        path.parent.mkdir(parents=True)
        path.write_text(json.dumps({variant_key("restaurant_mitte_5eur", "gain_frame", "app_push"):
                                    {"variant_id": "v1", "approved_by": "owner",
                                     "approved_at": "2026-10-09T00:00:00Z", "text_hash": "sha256:a"}}))

    def run_batch(self, root: Path, run_id: str, at: str, count: int = 100):
        rows = [self.row(index) for index in range(1, count + 1)]
        return run_policy_batch(rows, catalog=self.catalog, provider=self.provider(),
                                config=self.config(run_id, at), batch=self.batch(root, run_id))

    def test_manifest_events_and_feedback_override(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.approve_variant(root)
            first = self.run_batch(root, "live-1", "2026-10-10T09:00:00Z")
            self.assertEqual(first.status, "completed")
            manifest = root / "outreach/live-1.manifest.jsonl"
            events_path = root / "outreach/live-1.events.jsonl"
            self.assertEqual(len(manifest.read_text().splitlines()), 100)
            self.assertEqual(len(events_path.read_text().splitlines()), 100)
            raw = [json.loads(line) for line in events_path.read_text().splitlines()]
            self.assertTrue(all(item["event_type"] == "offer_received" and
                                item["source_confidence"] == 0.6 for item in raw))
            first_vector = build_signal_vector(
                [item for item in raw if item["subject_id"] == "sub_0000000000000001"],
                config=SignalBuilderConfig(as_of="2026-10-11T09:00:00Z",
                                           target_category="restaurant", target_merchant_id=None),
                peer_stats=None)
            self.assertEqual(first_vector.signals["recent_nudge_count"], 1)

            second = self.run_batch(root, "live-2", "2026-10-11T09:00:00Z")
            self.assertEqual(second.exposure_feedback_missing, ["live-1"])
            self.assertEqual(second.review_pack["exposure_feedback_missing"], ["live-1"])
            log = LocalOutcomeStore(root / "decision_log.json")
            second_rows = [row for row in log.load_rows(erasure_path=root / "erasure.json")
                           if row["run_id"] == "live-2"]
            self.assertEqual(len(second_rows), 100)
            self.assertTrue(all(row["context_signals"]["recent_exposure_norm"] == 0.3333
                                for row in second_rows))

            feedback = [{"subject_id": f"sub_{index:016x}",
                         "offer_id": "restaurant_mitte_5eur",
                         "event_type": "clicked" if index == 1 else "delivered",
                         "occurred_at": "2026-10-10T09:05:00Z"} for index in range(1, 101)]
            import_exposure_feedback(feedback, outreach_dir=root / "outreach", run_id="live-1")
            exposure, missing = load_exposure_history(outreach_dir=root / "outreach",
                                                      now="2026-10-12T09:00:00Z")
            self.assertEqual(missing, ["live-2"])
            self.assertEqual(sum(item["event_type"] == "offer_received" and
                                 item["source_confidence"] == 0.9 for item in exposure), 100)
            self.assertEqual(sum(item["event_type"] == "offer_clicked" for item in exposure), 1)
            source = [item for item in raw if item["subject_id"] == "sub_0000000000000001"]
            merged = merge_exposure_events(source, outreach_dir=root / "outreach",
                                           now="2026-10-26T09:00:00Z")
            self.assertEqual(sum(item["event_type"] == "offer_received" and
                                 item["run_id"] == "live-1" for item in merged), 1)
            vector = build_signal_vector([item for item in merged if item["subject_id"] == "sub_0000000000000001"],
                                         config=SignalBuilderConfig(as_of="2026-10-26T09:00:00Z",
                                                                    target_category="restaurant",
                                                                    target_merchant_id=None), peer_stats=None)
            self.assertGreaterEqual(vector.signals["recent_nudge_count"], 2)
            without_click = build_signal_vector(
                [item for item in merged if item["subject_id"] == "sub_0000000000000001"
                 and item["event_type"] != "offer_clicked"],
                config=SignalBuilderConfig(as_of="2026-10-26T09:00:00Z",
                                           target_category="restaurant", target_merchant_id=None),
                peer_stats=None)
            self.assertLess(vector.signals["fatigue_signal"], without_click.signals["fatigue_signal"])

    def test_contact_cap_enforced_across_runs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.approve_variant(root)
            for index in range(1, 4):
                result = self.run_batch(root, f"live-{index}", f"2026-10-{index + 9:02d}T09:00:00Z", count=3)
                self.assertEqual(result.selected_by_action.get("gain_frame"), 3)
            fourth = self.run_batch(root, "live-4", "2026-10-13T09:00:00Z", count=3)
            self.assertEqual(fourth.selected_by_action, {"no_action": 3})
            self.assertEqual(fourth.no_action_reasons, {"frequency_cap_exceeded": 3})

    def test_missing_variant_blocks_export(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            result = self.run_batch(root, "live-1", "2026-10-10T09:00:00Z", count=1)
            self.assertEqual(result.status, "partial")
            self.assertEqual(result.decisions_without_variant, 1)
            self.assertIn("no_approved_variant", json.loads(self.batch(root, "live-1").output_path.read_text())["reason_codes"])
            self.assertFalse((root / "outreach/live-1.manifest.jsonl").exists())


if __name__ == "__main__":
    unittest.main()
