from __future__ import annotations

import unittest

from src.customer_models import CUSTOMER_MODEL_REGISTRY, evaluate_customer_model_use, get_customer_model


class CustomerModelRegistryV2Tests(unittest.TestCase):
    def test_every_model_has_sources_and_a_governed_status(self) -> None:
        self.assertGreaterEqual(len(CUSTOMER_MODEL_REGISTRY), 6)
        for model_id, model in CUSTOMER_MODEL_REGISTRY.items():
            self.assertEqual(model_id, model.model_id)
            self.assertTrue(model.source_records)
            self.assertTrue(model.blocked_uses)

    def test_com_b_is_hypothesis_framework_not_observed_fact(self) -> None:
        allowed = evaluate_customer_model_use(
            "com_b",
            measurement_mode="evidence_based_hypothesis",
            decision_scope="individual_nudge",
            claim_type="behavioral_hypothesis",
            consent=True,
        )
        blocked = evaluate_customer_model_use(
            "com_b",
            measurement_mode="evidence_based_hypothesis",
            decision_scope="individual_nudge",
            claim_type="data_inferred",
            consent=True,
        )
        self.assertTrue(allowed.allowed)
        self.assertTrue(allowed.human_review_required)
        self.assertFalse(blocked.allowed)
        self.assertIn("claim_type_not_permitted", blocked.blockers)

    def test_tipi_requires_questionnaire_consent_and_respects_proxy_cap(self) -> None:
        allowed = evaluate_customer_model_use(
            "tipi_big_five",
            measurement_mode="validated_questionnaire",
            decision_scope="individual_nudge",
            claim_type="behavioral_hypothesis",
            consent=True,
            ranking_contribution=0.10,
        )
        no_consent = evaluate_customer_model_use(
            "tipi_big_five",
            measurement_mode="validated_questionnaire",
            decision_scope="individual_nudge",
            claim_type="behavioral_hypothesis",
            consent=False,
        )
        inferred = evaluate_customer_model_use(
            "tipi_big_five",
            measurement_mode="behavioral_trace_inference",
            decision_scope="individual_nudge",
            claim_type="behavioral_hypothesis",
            consent=True,
        )
        over_cap = evaluate_customer_model_use(
            "tipi_big_five",
            measurement_mode="validated_questionnaire",
            decision_scope="individual_nudge",
            claim_type="behavioral_hypothesis",
            consent=True,
            ranking_contribution=0.1001,
        )
        self.assertTrue(allowed.allowed)
        self.assertFalse(no_consent.allowed)
        self.assertIn("explicit_consent_required", no_consent.blockers)
        self.assertFalse(inferred.allowed)
        self.assertIn("measurement_mode_not_permitted", inferred.blockers)
        self.assertFalse(over_cap.allowed)
        self.assertIn("ranking_contribution_exceeds_cap", over_cap.blockers)

    def test_research_candidates_cannot_enter_runtime_decisioning(self) -> None:
        for model_id in ("ipip_big_five", "regulatory_focus"):
            model = get_customer_model(model_id)
            decision = evaluate_customer_model_use(
                model_id,
                measurement_mode=model.permitted_measurement_modes[0],
                decision_scope="individual_nudge",
                claim_type="behavioral_hypothesis",
                consent=True,
            )
            self.assertFalse(decision.allowed)
            self.assertIn("model_status_research_candidate", decision.blockers)

    def test_lifestyle_typology_is_not_an_individual_nudge_model(self) -> None:
        decision = evaluate_customer_model_use(
            "zukunftsinstitut_lifestyles",
            measurement_mode="licensed_segment_research",
            decision_scope="individual_nudge",
            claim_type="behavioral_hypothesis",
            consent=True,
        )
        self.assertFalse(decision.allowed)
        self.assertIn("model_status_reference_only", decision.blockers)
        self.assertIn("decision_scope_not_permitted", decision.blockers)

    def test_digital_trace_personality_inference_is_hard_blocked(self) -> None:
        decision = evaluate_customer_model_use(
            "inferred_big_five_from_digital_traces",
            measurement_mode="behavioral_trace_inference",
            decision_scope="individual_nudge",
            claim_type="behavioral_hypothesis",
            consent=True,
        )
        self.assertFalse(decision.allowed)
        self.assertIn("model_status_prohibited_inference", decision.blockers)
        self.assertEqual(decision.ranking_contribution_cap, 0.0)

    def test_unknown_model_fails_closed(self) -> None:
        with self.assertRaisesRegex(ValueError, "Unknown customer model"):
            get_customer_model("invented_persona")


if __name__ == "__main__":
    unittest.main()
