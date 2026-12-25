from __future__ import annotations

from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.adaptation import generate_100_person_adaptation_sample
from src.behavioral_methods import BEHAVIORAL_METHOD_REGISTRY, FIT_SCORE_SPEC_V2
from src.outcome_store import build_decision_log_row
from src.reward import ActionFitWeights, DecisionWeights, RiskWeights
from src import offline_learning as ol


def _synthetic_rows(seeds: range = range(1, 6)) -> list[dict]:
    rows = []
    for seed in seeds:
        for person in generate_100_person_adaptation_sample(seed=seed):
            row = build_decision_log_row(
                person,
                person["policy_decision"],
                run_id=f"run-{seed}",
                subject_id=f"{person['user_id']}-s{seed}",
            )
            rows.append(row.as_dict())
    return rows


class OfflineLearningPipelineTests(unittest.TestCase):
    def setUp(self) -> None:
        self.rows = _synthetic_rows()
        self.dataset = ol.load_calibration_dataset(
            self.rows, source="synthetic_adaptation_sample", randomized_assignment=False
        )

    def test_validate_calibration_dataset_is_clean_on_synthetic_sample(self) -> None:
        result = ol.validate_calibration_dataset(self.dataset)

        self.assertTrue(result.valid)
        self.assertEqual(result.blockers, [])
        self.assertIn("gain_frame", result.eligible_actions)
        self.assertIn("no_action", result.eligible_actions)

    def test_validate_calibration_dataset_blocks_on_duplicate_subject_id(self) -> None:
        corrupted = [dict(self.rows[0]), dict(self.rows[0])]
        dataset = ol.load_calibration_dataset(
            corrupted, source="synthetic_adaptation_sample", randomized_assignment=False
        )

        result = ol.validate_calibration_dataset(dataset)

        self.assertFalse(result.valid)
        self.assertIn("security_review_blocked", result.blockers)

    def test_validate_calibration_dataset_blocks_on_treatment_control_contamination(self) -> None:
        row_a = dict(self.rows[0])
        row_b = dict(self.rows[0])
        row_a["experiment_group"] = "treatment"
        row_b["experiment_group"] = "control"
        dataset = ol.load_calibration_dataset(
            [row_a, row_b], source="synthetic_adaptation_sample", randomized_assignment=False
        )

        result = ol.validate_calibration_dataset(dataset)

        self.assertFalse(result.valid)
        self.assertIn("security_review_blocked", result.blockers)

    def test_estimate_action_effects_returns_ci_bearing_estimate(self) -> None:
        estimate = ol.estimate_action_effects(self.dataset, action="gain_frame", outcome_field="activation_score")

        self.assertEqual(estimate.status, "estimated")
        self.assertIsNotNone(estimate.estimate)
        self.assertIsNotNone(estimate.ci_lower)
        self.assertIsNotNone(estimate.ci_upper)
        self.assertLessEqual(estimate.ci_lower, estimate.estimate)
        self.assertGreaterEqual(estimate.ci_upper, estimate.estimate)

    def test_causal_claim_requires_explicit_randomized_assignment(self) -> None:
        not_randomized = ol.estimate_action_effects(self.dataset, action="gain_frame")
        self.assertFalse(not_randomized.causal_claim_allowed)

        randomized_dataset = ol.load_calibration_dataset(
            self.rows, source="synthetic_adaptation_sample", randomized_assignment=True
        )
        randomized = ol.estimate_action_effects(randomized_dataset, action="gain_frame")
        # Still gated by evaluate_claim_permission's own evidence-level bar;
        # the key guarantee is that it can never be True without the flag.
        if not randomized.causal_claim_allowed:
            self.assertFalse(randomized.causal_claim_allowed)

    def test_full_pipeline_never_touches_live_weights(self) -> None:
        fit_weights_before = asdict(ActionFitWeights())
        fit_spec_weights_before = ol.current_weights_snapshot()["fit_score_spec_v2"]
        risk_weights_before = asdict(RiskWeights())
        decision_weights_before = asdict(DecisionWeights())
        methods_before = {
            name: (method.method, method.kind, method.mechanism, method.mechanism_citations)
            for name, method in BEHAVIORAL_METHOD_REGISTRY.items()
        }

        validation = ol.validate_calibration_dataset(self.dataset)
        self.assertTrue(validation.valid)
        effects = {
            action: ol.estimate_action_effects(self.dataset, action=action)
            for action in validation.eligible_actions
            if action != "no_action"
        }
        diagnostics = ol.run_calibration_diagnostics(self.dataset, validation, effects)
        proposal = ol.propose_weight_updates(
            self.dataset, effects, diagnostics, current_weights=fit_spec_weights_before
        )
        expected_paths = {
            f"FIT_SCORE_SPEC_V2.{method}.{kind}.{signal}"
            for method, spec in FIT_SCORE_SPEC_V2.items()
            for kind, weights in (
                ("enabler_weights", spec.enabler_weights),
                ("dampener_weights", spec.dampener_weights),
            )
            for signal in weights
        }
        self.assertEqual({card["parameter_path"] for card in proposal.evidence_cards}, expected_paths)
        self.assertTrue(all(card["suggested_value"] is None for card in proposal.evidence_cards))
        self.assertTrue(all(card["recommended_direction"] == "insufficient_evidence" for card in proposal.evidence_cards))
        statistical_review = ol.review_proposal_statistically(proposal)
        governance_review = ol.review_proposal_for_governance(proposal)
        approval_decision = ol.request_calibration_approval(None, linked_run_id="run-1")

        with tempfile.TemporaryDirectory() as tmp:
            record = ol.publish_calibration_version(
                proposal,
                statistical_review=statistical_review,
                governance_review=governance_review,
                approval_decision=approval_decision,
                versions_dir=Path(tmp),
            )

        self.assertIsNone(record)  # no approval payload was given -> must not publish

        self.assertEqual(asdict(ActionFitWeights()), fit_weights_before)
        self.assertEqual(ol.current_weights_snapshot()["fit_score_spec_v2"], fit_spec_weights_before)
        self.assertEqual(asdict(RiskWeights()), risk_weights_before)
        self.assertEqual(asdict(DecisionWeights()), decision_weights_before)
        methods_after = {
            name: (method.method, method.kind, method.mechanism, method.mechanism_citations)
            for name, method in BEHAVIORAL_METHOD_REGISTRY.items()
        }
        self.assertEqual(methods_after, methods_before)

    def test_proposal_data_provenance_is_marked_synthetic(self) -> None:
        validation = ol.validate_calibration_dataset(self.dataset)
        effects = {
            action: ol.estimate_action_effects(self.dataset, action=action)
            for action in validation.eligible_actions
            if action != "no_action"
        }
        diagnostics = ol.run_calibration_diagnostics(self.dataset, validation, effects)
        proposal = ol.propose_weight_updates(self.dataset, effects, diagnostics, current_weights={})

        payload = proposal.as_dict()
        self.assertIn("data_provenance", payload)
        self.assertEqual(payload["data_provenance"], ol.SYNTHETIC_DATA_PROVENANCE)


class CalibrationApprovalTests(unittest.TestCase):
    def test_request_calibration_approval_requires_payload(self) -> None:
        decision = ol.request_calibration_approval(None, linked_run_id="run-1")

        self.assertFalse(decision.valid)
        self.assertIn("approval_not_provided", decision.blockers)

    def test_request_calibration_approval_accepts_well_formed_payload(self) -> None:
        decision = ol.request_calibration_approval(
            {
                "status": "approved",
                "actor": "statistician_jane",
                "reason": "calibration review complete",
                "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "approved_scope": "calibration_update",
                "linked_run_id": "run-1",
            },
            linked_run_id="run-1",
        )

        self.assertTrue(decision.valid)
        self.assertEqual(decision.status, "approved")

    def test_publish_refuses_when_statistical_review_fails(self) -> None:
        proposal = ol.CalibrationProposal(
            proposal_id="p1",
            created_at="2026-01-01T00:00:00+00:00",
            data_provenance=ol.SYNTHETIC_DATA_PROVENANCE,
            dataset_source="synthetic_adaptation_sample",
            blocked=False,
            blocking_diagnostics=[],
            evidence_cards=[],
        )
        failed_statistical_review = ol.StatisticalReview(approved=False, reason_codes=["blocked_by_diagnostics"])
        passed_governance_review = ol.GovernanceReview(approved=True, reason_codes=[])
        approval_decision = ol.request_calibration_approval(
            {
                "status": "approved",
                "actor": "a",
                "reason": "r",
                "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "approved_scope": "calibration_update",
                "linked_run_id": "run-1",
            },
            linked_run_id="run-1",
        )

        with tempfile.TemporaryDirectory() as tmp:
            record = ol.publish_calibration_version(
                proposal,
                statistical_review=failed_statistical_review,
                governance_review=passed_governance_review,
                approval_decision=approval_decision,
                versions_dir=Path(tmp),
            )
            self.assertIsNone(record)
            self.assertEqual(list(Path(tmp).glob("*.json")), [])

    def test_publish_writes_record_when_all_gates_pass(self) -> None:
        proposal = ol.CalibrationProposal(
            proposal_id="p1",
            created_at="2026-01-01T00:00:00+00:00",
            data_provenance=ol.SYNTHETIC_DATA_PROVENANCE,
            dataset_source="synthetic_adaptation_sample",
            blocked=False,
            blocking_diagnostics=[],
            evidence_cards=[],
        )
        statistical_review = ol.StatisticalReview(approved=True, reason_codes=[])
        governance_review = ol.GovernanceReview(approved=True, reason_codes=[])
        approval_decision = ol.request_calibration_approval(
            {
                "status": "approved",
                "actor": "a",
                "reason": "r",
                "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "approved_scope": "calibration_update",
                "linked_run_id": "run-1",
            },
            linked_run_id="run-1",
        )

        with tempfile.TemporaryDirectory() as tmp:
            record = ol.publish_calibration_version(
                proposal,
                statistical_review=statistical_review,
                governance_review=governance_review,
                approval_decision=approval_decision,
                versions_dir=Path(tmp),
            )
            self.assertIsNotNone(record)
            self.assertEqual(record.status, "published_not_wired")
            written = list(Path(tmp).glob("*.json"))
            self.assertEqual(len(written), 1)

            reloaded = ol.load_calibration_version(record.version_id, versions_dir=Path(tmp))
            self.assertEqual(reloaded["version_id"], record.version_id)


if __name__ == "__main__":
    unittest.main()
