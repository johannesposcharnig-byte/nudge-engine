from __future__ import annotations

import sys
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.behavioral_methods import (
    BEHAVIORAL_METHOD_REGISTRY,
    FIT_SCORE_SPEC_V2,
    action_methods,
    behavioral_fit_score,
    evaluate_behavioral_method,
    human_review_required_for_method,
    intervention_risk_tier,
    intervention_risk_tier_coverage,
    meta_methods,
)


class BehavioralMethodRegistryTests(unittest.TestCase):
    def test_registry_contains_full_scientific_starting_set(self) -> None:
        expected_actions = {
            "no_action",
            "default",
            "cognitive_ease",
            "simplification",
            "social_proof",
            "gain_frame",
            "loss_frame",
            "commitment",
            "reciprocity",
            "timely_reminder",
            "goal_setting",
            "progress_feedback",
            "just_in_time_intervention",
            "transparency_explanation",
            "progress_oriented_default",
        }

        self.assertTrue(expected_actions.issubset(set(action_methods())))
        self.assertIn("personalization", meta_methods())

    def test_every_action_has_mechanism_and_hypothesis_claim_type(self) -> None:
        for method_name in action_methods():
            with self.subTest(method_name=method_name):
                method = BEHAVIORAL_METHOD_REGISTRY[method_name]
                self.assertTrue(method.mechanism)
                self.assertIn(method.allowed_claim_type, {"hypothesis", "observed"})
                if method.kind == "action":
                    self.assertEqual(method.allowed_claim_type, "hypothesis")

    def test_social_proof_requires_peer_norm_and_valid_reference_group(self) -> None:
        missing = evaluate_behavioral_method("social_proof", {"peer_norm_signal": 0.8, "subject_below_norm": True})
        self.assertEqual(missing.status, "blocked")
        self.assertIn("missing_signal:peer_reference_group_valid", missing.reason_codes)

        eligible = evaluate_behavioral_method(
            "social_proof",
            {"peer_norm_signal": 0.8, "peer_reference_group_valid": True, "subject_below_norm": True},
        )
        self.assertEqual(eligible.status, "eligible")
        self.assertGreater(eligible.fit_score, 0.0)

    def test_loss_frame_blocks_when_fatigue_is_elevated(self) -> None:
        result = evaluate_behavioral_method(
            "loss_frame",
            {"deadline_pressure": 0.9, "fatigue_signal": 0.65},
        )

        self.assertEqual(result.status, "blocked")
        self.assertIn("method_blocked_by_fatigue", result.reason_codes)

    def test_cognitive_ease_is_eligible_for_high_friction_and_resistance(self) -> None:
        result = evaluate_behavioral_method(
            "cognitive_ease",
            {"friction_signal": 0.9, "resistance_signal": 0.8},
        )

        self.assertEqual(result.status, "eligible")
        self.assertGreaterEqual(result.fit_score, 0.8)

    def test_unknown_method_is_blocked(self) -> None:
        result = evaluate_behavioral_method("scarcity_pressure", {})

        self.assertEqual(result.status, "blocked")
        self.assertIn("unknown_behavioral_method", result.reason_codes)
        self.assertEqual(result.claim_type, "blocked")

    def test_all_registered_methods_have_intervention_risk_tiers(self) -> None:
        coverage = intervention_risk_tier_coverage()

        self.assertEqual(coverage["missing"], [])
        self.assertEqual(coverage["extra"], [])
        self.assertEqual(intervention_risk_tier("loss_frame"), "high")
        self.assertEqual(intervention_risk_tier("no_action"), "baseline")
        self.assertEqual(intervention_risk_tier("personalization"), "meta")
        self.assertEqual(intervention_risk_tier("fake_scarcity"), "prohibited")

    def test_human_review_required_for_sensitive_methods(self) -> None:
        self.assertTrue(human_review_required_for_method("loss_frame"))
        self.assertTrue(human_review_required_for_method("social_proof"))
        self.assertFalse(human_review_required_for_method("cognitive_ease"))

        result = evaluate_behavioral_method(
            "social_proof",
            {"peer_norm_signal": 0.8, "peer_reference_group_valid": True, "subject_below_norm": True},
        )
        self.assertTrue(result.as_dict()["human_review_required"])
        self.assertEqual(result.as_dict()["risk_tier"], "medium")

    def test_every_action_and_meta_method_has_a_mechanism_citation(self) -> None:
        for method_name, method in BEHAVIORAL_METHOD_REGISTRY.items():
            if method.kind == "baseline":
                continue  # no_action is a comparison baseline, not a cited mechanism.
            self.assertTrue(
                method.mechanism_citations,
                msg=f"{method_name} is missing mechanism_citations",
            )

    def test_fit_spec_v2_pinned_values(self) -> None:
        pins = [
            ("cognitive_ease", {"friction_signal": 0.95}, 0.95),
            ("cognitive_ease", {"friction_signal": 0.95, "attention_signal": 0.45}, 0.70),
            ("simplification", {"friction_signal": 0.8}, 0.80),
            ("simplification", {"friction_signal": 0.8, "option_count": 12}, 0.90),
            ("gain_frame", {"positive_outcome_salience": 0.8, "fatigue_signal": 0.25, "target_behavior_type": "prevention"}, 0.60),
            ("loss_frame", {"truthful_loss": True, "deadline_pressure": 0.6, "loss_salience": 0.4, "fatigue_signal": 0.2}, 0.40),
            ("progress_feedback", {"activation_gap": 0.2, "resistance_signal": 0.1}, 0.72),
            ("timely_reminder", {"trigger_event_available": True, "deadline_pressure": 0.8, "fatigue_signal": 0.2, "recent_nudge_count": 1, "frequency_cap": 4}, 0.62),
            ("social_proof", {"peer_reference_group_valid": True, "subject_below_norm": True, "peer_norm_signal": 0.9, "resistance_signal": 0.3}, 0.63),
            ("reciprocity", {"unconditional_benefit_given": True, "trust_gap_signal": 0.5}, 0.75),
            ("default", {"default_available": True, "switching_cost_signal": 0.6}, 0.60),
            ("default", {"default_available": True, "friction_signal": 0.4, "switching_cost_signal": 0.6}, 0.50),
        ]
        for method, context, expected in pins:
            with self.subTest(method=method, context=context):
                self.assertAlmostEqual(behavioral_fit_score(method, context), expected, places=9)

        blocked = [
            ("gain_frame", {"positive_outcome_salience": 0.8, "target_behavior_type": "detection"}, "target_behavior_type_not_allowed"),
            ("loss_frame", {"truthful_loss": False, "deadline_pressure": 0.9}, "missing_signal:truthful_loss"),
            ("progress_feedback", {"activation_gap": 0.9}, "no_progress_to_report"),
            ("social_proof", {"peer_reference_group_valid": True, "subject_below_norm": False, "peer_norm_signal": 0.9}, "norm_boomerang_risk"),
        ]
        for method, context, reason in blocked:
            with self.subTest(method=method, context=context):
                result = evaluate_behavioral_method(method, context)
                self.assertEqual(result.status, "blocked")
                self.assertIn(reason, result.reason_codes)

    def test_no_fit_without_signals_for_every_method(self) -> None:
        for method, spec in FIT_SCORE_SPEC_V2.items():
            with self.subTest(method=method):
                self.assertEqual(evaluate_behavioral_method(method, {}).status, "blocked")
                context = {signal: 0.0 for signal in spec.required_enablers + spec.optional_enablers}
                context.update({signal: True for signal in spec.gates if signal not in spec.required_enablers})
                if method == "gain_frame":
                    context["target_behavior_type"] = "prevention"
                if method in {"progress_feedback", "progress_oriented_default"}:
                    context["activation_gap"] = 1.0
                self.assertEqual(behavioral_fit_score(method, context), 0.0)

    def test_goal_gradient_direction(self) -> None:
        for method in ("progress_feedback", "progress_oriented_default"):
            gate = {"default_available": True} if method == "progress_oriented_default" else {}
            near = evaluate_behavioral_method(method, {"activation_gap": 0.2, **gate})
            far = evaluate_behavioral_method(method, {"activation_gap": 0.7, **gate})
            blocked = evaluate_behavioral_method(method, {"activation_gap": 0.9, **gate})
            self.assertGreater(near.fit_score, far.fit_score)
            self.assertEqual(blocked.status, "blocked")
            self.assertIn("no_progress_to_report", blocked.reason_codes)


if __name__ == "__main__":
    unittest.main()
