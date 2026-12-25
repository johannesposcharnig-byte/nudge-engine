from __future__ import annotations

import json
from datetime import date, datetime
from dataclasses import asdict
import hashlib
import os
from pathlib import Path
import resource
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.batch_runner import BatchConfig, run_policy_batch
from src.governance_policy import load_governance_policy
from src.offer_catalog import OfferCatalog, load_merchants, load_offer_catalog
from src.recommender.candidate_provider import GorseCandidateProvider, NullCandidateProvider, RecordedCandidateProvider
from src.outcome_store import LocalOutcomeStore
from src.outreach_loop import variant_key
from src.reward import ActionFitWeights, RiskWeights, DecisionWeights
from src.behavioral_methods import FIT_SCORE_SPEC_V2
from unittest.mock import Mock


def _rows(count: int):
    for index in range(count):
        yield {"subject_id": f"sub_{index:016x}", "consent": True}


class BatchRunnerScaleTests(unittest.TestCase):
    def test_two_thousand_rows_default(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "decisions.jsonl"
            result = run_policy_batch(
                _rows(2_000), catalog=None, provider=NullCandidateProvider(),
                config={"run_id": "phase3-2000"}, batch=BatchConfig(output_path=output),
            )
            self.assertEqual(result.status, "completed")
            self.assertEqual((result.rows_total, result.rows_decided), (2_000, 2_000))
            self.assertEqual(result.selected_by_action, {"no_action": 2_000})
            self.assertEqual(result.no_action_reasons, {"no_offer_candidates": 2_000})
            self.assertEqual(result.review_pack["rows_total"], 2_000)
            self.assertEqual(result.review_pack["candidate_fetch_failures"], 0)
            self.assertEqual(result.review_pack["selected_by_offer"], {})
            self.assertEqual(len(result.review_pack["sample_decisions"]), 25)
            self.assertLessEqual(len(result.review_pack["report"]["segment_view"]), 25)
            self.assertFalse(result.review_pack["report"]["policy_rows_truncated"])
            with output.open(encoding="utf-8") as saved:
                self.assertEqual(sum(1 for _ in saved), 2_000)
            self.assertTrue(Path(f"{output}.review.json").exists())
            self.assertTrue(Path(f"{output}.review.md").exists())
            with output.open(encoding="utf-8") as saved:
                first = json.loads(saved.readline())
            self.assertEqual(first["reason_codes"], ["no_offer_candidates"])

    @unittest.skipUnless(os.environ.get("NUDGE_SCALE_TESTS"), "set NUDGE_SCALE_TESTS=1 for 100k rows")
    def test_hundred_thousand_rows_without_truncation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "decisions.jsonl"
            result = run_policy_batch(
                _rows(100_000), catalog=None, provider=NullCandidateProvider(),
                config={"run_id": "phase3-100000"}, batch=BatchConfig(output_path=output),
            )
            self.assertEqual(result.status, "completed")
            self.assertEqual(result.rows_decided, 100_000)
            self.assertFalse(result.review_pack["report"]["policy_rows_truncated"])
            self.assertLessEqual(len(result.review_pack["report"]["segment_view"]), 25)
            peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
            peak_bytes = peak if sys.platform == "darwin" else peak * 1024
            self.assertLess(peak_bytes, 500 * 1024 * 1024)


class BatchRunnerPhase4Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.catalog = load_offer_catalog(
            ROOT / "config" / "offer_catalog.example.json",
            merchants=load_merchants(ROOT / "config" / "merchants.json"),
            governance_policy=load_governance_policy(ROOT / "config" / "governance_policy.json"),
            import_date=date(2026, 10, 10),
        )

    @staticmethod
    def config(**updates) -> dict:
        return {
            "run_id": "phase4-deterministic", "run_timestamp": "2026-10-10T00:00:00Z",
            "campaign_id": "restaurants_q4_2026", "target_category": "restaurant",
            "target_behavior_type": "adoption", "holdout_ratio": 0.0,
            "allowed_methods": ["gain_frame", "timely_reminder"],
            "decision_model": {"calibration_acknowledged": True},
            "targeting_mode": "discovery", "mode": "shadow", "channels": ["app_push", "email"],
            **updates,
        }

    @staticmethod
    def row(subject_id: str = "sub_1111111111111111", channels=None) -> dict:
        return {"subject_id": subject_id, "consent": True, "vulnerability_flag": False,
                "double_opt_in_confirmed": True, "experiment_group": "treatment",
                "channels_available": ["app_push", "email"] if channels is None else channels,
                "baseline_activation_score": 0.0}

    def recorded(self) -> RecordedCandidateProvider:
        return RecordedCandidateProvider(self.catalog, ROOT / "tests" / "fixtures" / "gorse_candidates_small.json")

    def test_recommender_unavailable_holds_batch(self) -> None:
        client = Mock()
        client.ready.return_value = False
        provider = GorseCandidateProvider(client, self.catalog,
                                          run_timestamp="2026-10-10T00:00:00Z")
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "decisions.jsonl"
            result = run_policy_batch([self.row()], catalog=self.catalog, provider=provider,
                                      config=self.config(), batch=BatchConfig(output_path=output))
            self.assertEqual(result.status, "hold")
            self.assertEqual(result.rows_decided, 0)
            self.assertEqual(output.read_bytes(), b"")
            self.assertIn("recommender_unavailable", result.anomaly_flags)
            client.recommend.assert_not_called()

    def test_recorded_provider_is_deterministic(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            rows = [self.row(), self.row("sub_2222222222222222")]
            paths = [Path(tmp) / f"decisions_{index}.jsonl" for index in range(2)]
            for path in paths:
                result = run_policy_batch(rows, catalog=self.catalog, provider=self.recorded(),
                                          config=self.config(), batch=BatchConfig(output_path=path))
                self.assertEqual(result.status, "completed")
            self.assertEqual(hashlib.sha256(paths[0].read_bytes()).digest(),
                             hashlib.sha256(paths[1].read_bytes()).digest())

    def test_decision_log_written_and_weights_untouched(self) -> None:
        before = (asdict(ActionFitWeights()), asdict(RiskWeights()),
                  asdict(DecisionWeights()), repr(FIT_SCORE_SPEC_V2))
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            rows = [self.row(f"sub_{index:016x}") for index in range(1, 4)]
            result = run_policy_batch(rows, catalog=self.catalog, provider=self.recorded(),
                                      config=self.config(run_id="phase6-log"),
                                      batch=BatchConfig(output_path=root / "decisions.jsonl",
                                                        decision_log_path=root / "decision_log.json"))
            store = LocalOutcomeStore(root / "decision_log.json")
            self.assertEqual(store.summary()["total_active_rows"], result.rows_decided)
            self.assertEqual(len(store.load_rows()), result.rows_decided)
            self.assertTrue(all("offer_id" in row and "merchant_id" in row for row in store.load_rows()))
        self.assertEqual((asdict(ActionFitWeights()), asdict(RiskWeights()),
                          asdict(DecisionWeights()), repr(FIT_SCORE_SPEC_V2)), before)

    def test_legacy_run_status_migrates_to_sidecar(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / "decision_log.jsonl"
            path.write_text(json.dumps({"run_id": "legacy-shadow", "campaign_id": "restaurants_q4_2026",
                                        "mode": "shadow", "status": "completed", "no_action_share": 0.0}) + "\n")
            result = run_policy_batch([self.row()], catalog=self.catalog, provider=self.recorded(),
                                      config=self.config(run_id="new-shadow"),
                                      batch=BatchConfig(output_path=root / "decisions.jsonl",
                                                        decision_log_path=path))
            self.assertEqual(result.status, "completed")
            self.assertEqual(len(LocalOutcomeStore(path).load_rows()), 1)
            history = [json.loads(line) for line in Path(f"{path}.runs.jsonl").read_text().splitlines()]
            self.assertEqual([item["run_id"] for item in history], ["legacy-shadow", "new-shadow"])

    def test_decision_log_retention_comes_from_policy(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            policy = load_governance_policy().as_dict()
            policy["retention"]["decision_log_days"] = 7
            result = run_policy_batch([self.row()], catalog=self.catalog, provider=self.recorded(),
                                      config=self.config(run_id="retention-seven-days",
                                                         governance_policy=policy),
                                      batch=BatchConfig(output_path=root / "decisions.jsonl",
                                                        decision_log_path=root / "decision_log.json"))
            self.assertEqual(result.status, "completed")
            saved = LocalOutcomeStore(root / "decision_log.json").load_rows()[0]
            stored_at = datetime.fromisoformat(saved["stored_at"])
            retention_until = datetime.fromisoformat(saved["retention_until"])
            self.assertEqual((retention_until - stored_at).days, 7)

    def test_campaign_config_is_validated_before_start(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "decisions.jsonl"
            config = self.config()
            del config["target_behavior_type"]
            held = run_policy_batch([self.row()], catalog=self.catalog, provider=self.recorded(),
                                    config=config, batch=BatchConfig(output_path=output))
            self.assertEqual(held.status, "hold")
            self.assertEqual(held.rows_decided, 0)
            self.assertIn("campaign_config_incomplete:target_behavior_type", held.anomaly_flags)
            self.assertEqual(output.read_bytes(), b"")
            run_policy_batch([self.row()], catalog=self.catalog, provider=self.recorded(),
                             config=self.config(target_behavior_type="detection"),
                             batch=BatchConfig(output_path=output))
            decisions = [json.loads(line) for line in output.read_text().splitlines()]
            gain = [item for decision in decisions for offer in decision["offer_results"]
                    for item in offer["ranking"] if item["evaluated_action"] == "gain_frame"]
            self.assertTrue(gain)
            self.assertTrue(all(item["status"] != "hypothesis" for item in gain))

    def test_empty_catalog_is_valid_state(self) -> None:
        empty = OfferCatalog("empty-v1", ())
        client = Mock()
        client.ready.return_value = True
        client.recommend.return_value = [(f"merchant_{index}", None) for index in range(5)]
        provider = GorseCandidateProvider(client, empty, run_timestamp="2026-10-10T00:00:00Z")
        rows = [self.row(), self.row("sub_2222222222222222")]
        report = provider.attach(rows, k=5, categories=None)
        self.assertEqual(report.merchants_without_offers, 10)
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "decisions.jsonl"
            result = run_policy_batch(rows, catalog=empty, provider=provider, config=self.config(),
                                      batch=BatchConfig(output_path=output))
            self.assertEqual(result.status, "completed")
            self.assertEqual(result.no_action_reasons, {"no_offer_candidates": 2})

    def test_channel_blocker_and_priority(self) -> None:
        rows = [self.row(channels=[]), self.row(channels=["email"]),
                self.row(channels=["app_push", "email"])]
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "decisions.jsonl"
            run_policy_batch(rows, catalog=self.catalog, provider=self.recorded(), config=self.config(),
                             batch=BatchConfig(output_path=output))
            decisions = [json.loads(line) for line in output.read_text().splitlines()]
            self.assertEqual(decisions[0]["selected_action"], "no_action")
            self.assertEqual(decisions[0]["reason_codes"], ["no_channel_available"])
            self.assertEqual(decisions[1]["selected_channel"], "email")
            self.assertEqual(decisions[2]["selected_channel"], "app_push")

    def test_review_pack_is_stratified_and_run_bound(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "decisions.jsonl"
            result = run_policy_batch(_rows(2_000), catalog=None, provider=NullCandidateProvider(),
                                      config={"run_id": "review-2000"}, batch=BatchConfig(output_path=output))
            self.assertEqual(len(result.review_pack["sample"]), 25)
            self.assertEqual({row["selected_action"] for row in result.review_pack["sample"]},
                             set(result.selected_by_action))
            self.assertIn("Governance-Policy", Path(f"{output}.review.md").read_text())

    def test_shadow_pause_and_anomaly_flags(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "decisions.jsonl"
            history = Path(tmp) / "run_status.jsonl"
            content_dir = Path(tmp) / "content"
            approved_path = content_dir / "restaurants_q4_2026" / "approved_variants.json"
            approved_path.parent.mkdir(parents=True)
            approved_path.write_text(json.dumps({
                variant_key(offer.offer_id, method, channel): {
                    "variant_id": "approved-v1", "approved_by": "campaign_owner",
                    "approved_at": "2026-10-09T00:00:00Z", "text_hash": "sha256:approved",
                }
                for offer in self.catalog.offers
                for method in ("gain_frame", "timely_reminder")
                for channel in ("app_push", "email")
            }))
            batch = BatchConfig(output_path=output, decision_log_path=history,
                                content_dir=content_dir, outreach_dir=Path(tmp) / "outreach",
                                erasure_path=Path(tmp) / "erasure.json")
            live = run_policy_batch([self.row()], catalog=self.catalog, provider=self.recorded(),
                                    config=self.config(mode="live"), batch=batch)
            self.assertEqual(live.status, "hold")
            self.assertIn("shadow_runs_required:2", live.anomaly_flags)
            for index in range(2):
                shadow = run_policy_batch([self.row()], catalog=self.catalog, provider=self.recorded(),
                                          config=self.config(run_id=f"shadow-{index}"), batch=batch)
                self.assertEqual(shadow.status, "completed")
            live = run_policy_batch([self.row()], catalog=self.catalog, provider=self.recorded(),
                                    config=self.config(mode="live"), batch=batch)
            self.assertEqual(live.status, "completed")
            paused = run_policy_batch([self.row()], catalog=self.catalog, provider=self.recorded(),
                                      config=self.config(paused=True), batch=batch)
            self.assertEqual(paused.status, "hold")
            self.assertIn("campaign_paused", paused.anomaly_flags)
            with Path(f"{history}.runs.jsonl").open("a", encoding="utf-8") as saved:
                saved.write(json.dumps({"campaign_id": "restaurants_q4_2026", "mode": "shadow",
                                        "status": "completed", "no_action_share": 0.5}) + "\n")
            rows = [self.row() for _ in range(2)] + [self.row(f"sub_{index:016x}") for index in range(10, 18)]
            changed = run_policy_batch(rows, catalog=self.catalog, provider=self.recorded(),
                                       config=self.config(run_id="share-change"), batch=batch)
            self.assertEqual(changed.selected_by_action.get("no_action"), 8)
            self.assertIn("no_action_share_delta_exceeded", changed.anomaly_flags)


if __name__ == "__main__":
    unittest.main()
