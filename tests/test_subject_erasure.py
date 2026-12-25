from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock

from src.attribution import attribute_outcomes
from src.batch_runner import BatchConfig, load_review_pack, run_policy_batch
from src.governance_policy import load_governance_policy
from src.offer_catalog import load_merchants
from src.offline_learning import load_calibration_dataset
from src.outcome_store import DecisionLogRow, LocalOutcomeStore
from src.outreach_export import build_outreach_export
from src.partner_export import build_partner_audience_summary
from src.recommender.candidate_provider import NullCandidateProvider
from src.subject_erasure import erase_subject, load_erased_subjects
from src.signal_builder import SignalBuilderConfig, build_signal_vector
from src.vault_store import LocalVaultStore


ROOT = Path(__file__).resolve().parents[1]


class SubjectErasureTests(unittest.TestCase):
    @staticmethod
    def decision_log_row(subject_id: str) -> DecisionLogRow:
        return DecisionLogRow(
            subject_id=subject_id, run_id="old-run", recorded_at="2026-10-10T00:00:00Z",
            decision_model_version="v1", fit_score_model_version="v1",
            evaluated_action="gain_frame", action_status="hypothesis", ranking_mode="cold_start",
            predicted_fit_score=0.5, context_signals={"activation_gap": 0.7},
            experiment_group="treatment", consent=True, vulnerability_flag=False,
            realized_outcome={"redeemed": True}, guardrails_snapshot=[],
            offer_id="restaurant_mitte_5eur", merchant_id="restaurant_mitte_01",
            sent_at="2026-10-10T00:00:00Z", valid_until="2026-12-31",
            redemption_mode="partner_code",
        )

    def test_erasure_propagates_to_all_readers(self) -> None:
        subject_id = "sub_1111111111111111"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            registry = root / "erasure.json"
            store = LocalOutcomeStore(root / "decision_log.json")
            self.assertEqual(store.append_rows([self.decision_log_row(subject_id)])["accepted"], 1)
            vault = LocalVaultStore(root / "vault.json")
            vault.add_records([{"subject_id": subject_id, "pii_payload": {"customer_id": "customer-1"},
                                "pii_fields": ["customer_id"]}])
            client = Mock()
            client.list_user_feedback.return_value = [{"ItemId": "merchant-a"}, {"ItemId": "merchant-b"}]
            policy = load_governance_policy().as_dict()
            report = erase_subject(subject_id, reason="consent_withdrawn", actor="operator",
                                   gorse_client=client, outcome_store=store, policy=policy,
                                   vault_store=vault, registry_path=registry)
            self.assertEqual(report.gorse_feedback_deleted, 2)
            self.assertEqual(report.outcome_rows_erased, 1)
            self.assertEqual(report.approval["approved_scopes"], ["subject_erasure"])
            client.delete_feedback.assert_any_call(subject_id, "merchant-a")
            client.delete_feedback.assert_any_call(subject_id, "merchant-b")
            client.delete_user.assert_called_once_with(subject_id)
            self.assertEqual(store.load_rows(erasure_path=registry), [])
            self.assertEqual(store.summary()["erased_rows"], 1)
            self.assertIn(subject_id, load_erased_subjects(registry))
            audit = [json.loads(line) for line in (root / "erasure_audit.jsonl").read_text().splitlines()]
            self.assertEqual(audit[0]["gorse_feedback_deleted"], 2)
            self.assertEqual(audit[0]["approval"]["actor"], "operator")

            old = self.decision_log_row(subject_id).as_dict()
            old["status"] = "active"
            review_path = root / "old.review.json"
            review_path.write_text(json.dumps({"sample": [{"subject_id": subject_id}],
                                               "sample_decisions": [{"subject_id": subject_id}],
                                               "report": {"segment_view": [{"subject_id": subject_id}]}}))
            self.assertEqual(load_review_pack(review_path, erasure_path=registry)["sample"], [])
            merchants = load_merchants(ROOT / "config/merchants.json")
            partner_decision = {"subject_id": subject_id, "selected_action": "gain_frame",
                                "selected_offer_id": "restaurant_mitte_5eur",
                                "merchant_id": "restaurant_mitte_01"}
            self.assertEqual(build_partner_audience_summary([partner_decision], merchants=merchants,
                                                            min_group_size=1, erasure_path=registry), [])
            self.assertEqual(attribute_outcomes([old], [], policy=policy,
                                                erasure_path=registry), [])
            self.assertEqual(load_calibration_dataset([old], source="production_outcome_store",
                                                      randomized_assignment=False,
                                                      erasure_path=registry).rows, [])
            manifest = root / "old.manifest.jsonl"
            manifest.write_text(json.dumps({"run_id": "old-run", "subject_id": subject_id,
                                            "offer_id": "restaurant_mitte_5eur",
                                            "merchant_id": "restaurant_mitte_01",
                                            "method": "gain_frame", "channel": "email",
                                            "variant_id": "v1", "planned_at": "2026-10-10T00:00:00Z"}) + "\n")
            self.assertEqual(build_outreach_export(manifest, vault, actor="operator", reason="outreach",
                                                   approval=True, erasure_path=registry), [])

    def test_consent_withdrawn_in_batch_triggers_erasure_before_decision(self) -> None:
        subject_id = "sub_2222222222222222"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            client = Mock()
            client.list_user_feedback.return_value = [{"ItemId": "merchant-a"}]
            batch = BatchConfig(output_path=root / "decisions.jsonl",
                                decision_log_path=root / "log.json",
                                erasure_path=root / "erasure.json", gorse_client=client,
                                outreach_dir=root / "outreach")
            observation = {"subject_id": subject_id, "event_type": "consent_withdrawn",
                           "observed_at": "2026-10-11T00:00:00Z", "value": {}}
            vector = build_signal_vector([observation],
                                         config=SignalBuilderConfig(as_of="2026-10-12T00:00:00Z",
                                                                    target_category="restaurant",
                                                                    target_merchant_id=None), peer_stats=None)
            self.assertTrue(vector.signals["consent_withdrawn"])

            class DeletionBeforeAttach(NullCandidateProvider):
                def attach(self, analytics_rows, *, k, categories):
                    client.delete_user.assert_called_once_with(subject_id)
                    return super().attach(analytics_rows, k=k, categories=categories)

            result = run_policy_batch([{**vector.as_row(), "consent": False}], catalog=None,
                                      provider=DeletionBeforeAttach(), config={"run_id": "withdrawal"},
                                      batch=batch)
            self.assertEqual(result.rows_decided, 1)
            self.assertIn(subject_id, load_erased_subjects(batch.erasure_path))
            self.assertEqual(LocalOutcomeStore(batch.decision_log_path).load_rows(
                erasure_path=batch.erasure_path), [])
            client.delete_user.assert_called_once_with(subject_id)

    def test_remote_failure_keeps_local_erasure_and_aborts_batch(self) -> None:
        subject_id = "sub_3333333333333333"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            store = LocalOutcomeStore(root / "log.json")
            store.append_rows([self.decision_log_row(subject_id)])
            client = Mock()
            client.list_user_feedback.side_effect = RuntimeError("unavailable")
            batch = BatchConfig(output_path=root / "decisions.jsonl", decision_log_path=root / "log.json",
                                erasure_path=root / "erasure.json", outreach_dir=root / "outreach",
                                gorse_client=client)
            result = run_policy_batch([{"subject_id": subject_id, "consent_withdrawn": True}],
                                      catalog=None, provider=NullCandidateProvider(),
                                      config={"run_id": "remote-down"}, batch=batch)
            self.assertEqual(result.status, "aborted")
            self.assertEqual(result.rows_decided, 0)
            self.assertEqual(store.load_rows(erasure_path=batch.erasure_path), [])
            self.assertIn(subject_id, load_erased_subjects(batch.erasure_path))
            audit = [json.loads(line) for line in (root / "erasure_audit.jsonl").read_text().splitlines()]
            self.assertEqual(audit[-1]["remote_error"], "RuntimeError")


if __name__ == "__main__":
    unittest.main()
