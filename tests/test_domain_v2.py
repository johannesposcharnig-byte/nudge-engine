from __future__ import annotations

import math
import unittest

from src.domain_v2 import (
    AnalysisWindow,
    BehavioralCase,
    BehavioralObservation,
    ContentVariant,
    EffectEvidence,
    StrategyCandidate,
    VariantDecision,
)
from src.schemas_v2 import behavioral_case_from_json, behavioral_case_to_json


SUBJECT_ID = "sub_0123456789abcdef"


def observation(*, subject_id: str = SUBJECT_ID, value: object = "step_3_abandoned") -> BehavioralObservation:
    return BehavioralObservation(
        observation_id="obs_1",
        subject_id=subject_id,
        source_id="journey_events",
        source_type="event_stream",
        observed_at="2026-09-10T10:00:00+00:00",
        ingested_at="2026-09-16T10:00:00+00:00",
        event_type="journey_abandonment",
        value=value,
        source_confidence=0.95,
        validation_status="approved",
        evidence_level="medium",
        provenance_hash="abc123",
        pre_or_post_treatment="pre",
        journey_step="step_3",
    )


def candidate(
    *,
    candidate_id: str,
    method_id: str,
    subject_id: str = SUBJECT_ID,
    trait_proxy_contribution: float = 0.0,
) -> StrategyCandidate:
    return StrategyCandidate(
        candidate_id=candidate_id,
        subject_id=subject_id,
        method_id=method_id,
        frame_id="neutral" if method_id == "no_action" else "gain",
        target_behavior="complete onboarding step 3",
        primary_mechanism="baseline" if method_id == "no_action" else "reduce perceived effort",
        eligible=True,
        eligibility_reasons=["consent_granted"],
        action_fit=0.0 if method_id == "no_action" else 0.7,
        effect_evidence=EffectEvidence(),
        uncertainty=0.8,
        risk_tier="low",
        governance_status="approved",
        consent_status="granted",
        trait_proxy_contribution=trait_proxy_contribution,
        no_action_comparison={"mode": "cold_start"},
        score_breakdown={"action_fit": 0.0 if method_id == "no_action" else 0.7},
        experiment_requirement={"required": method_id != "no_action"},
    )


def valid_case(**updates: object) -> BehavioralCase:
    payload = {
        "case_id": "case_1",
        "subject_id": SUBJECT_ID,
        "profile_label": "Profile P-4711",
        "target_behavior": "complete onboarding step 3",
        "target_behavior_status": "confirmed",
        "analysis_window": AnalysisWindow(
            start="2026-08-01T00:00:00+00:00",
            end="2026-09-16T00:00:00+00:00",
            timezone="Europe/Vienna",
        ),
        "locale": "de",
        "channel_options": ["in_app", "email"],
        "brand_profile_ref": "brand_v1",
        "consent_state": {"status": "granted", "identity_status": "active"},
        "data_provenance": [{"source_id": "journey_events", "validation_status": "approved"}],
        "observations": [observation()],
        "patterns": [],
        "states": [],
        "tendencies": [],
        "hypotheses": [],
        "strategy_candidates": [
            candidate(candidate_id="cand_gain", method_id="gain_frame"),
            candidate(candidate_id="cand_none", method_id="no_action"),
        ],
        "content_variants": [],
        "variant_decision": None,
        "decision_state": "experiment_required",
        "lineage": {"run_id": "run_1", "schema_hash": "schema_1", "engine_version": "v2-dev"},
    }
    payload.update(updates)
    return BehavioralCase(**payload)


class BehavioralDomainV2Tests(unittest.TestCase):
    def test_case_round_trip_is_deterministic(self) -> None:
        case = valid_case()
        encoded = behavioral_case_to_json(case)

        restored = behavioral_case_from_json(encoded)

        self.assertEqual(case, restored)
        self.assertEqual(encoded, behavioral_case_to_json(restored))

    def test_cross_subject_observation_is_rejected(self) -> None:
        with self.assertRaisesRegex(ValueError, "Cross-subject"):
            valid_case(observations=[observation(subject_id="sub_other")])

    def test_direct_pii_is_rejected_even_inside_observation_value(self) -> None:
        with self.assertRaisesRegex(ValueError, "Email-like PII"):
            valid_case(observations=[observation(value="contact person@example.com")])

    def test_populated_ranking_requires_no_action(self) -> None:
        with self.assertRaisesRegex(ValueError, "no_action"):
            valid_case(strategy_candidates=[candidate(candidate_id="cand_gain", method_id="gain_frame")])

    def test_trait_proxy_contribution_is_capped_at_ten_percent(self) -> None:
        with self.assertRaisesRegex(ValueError, "0.10"):
            candidate(
                candidate_id="cand_gain",
                method_id="gain_frame",
                trait_proxy_contribution=0.11,
            )

    def test_incomplete_or_reversed_confidence_interval_is_rejected(self) -> None:
        with self.assertRaisesRegex(ValueError, "provided together"):
            EffectEvidence(status="experimental", estimate=0.1, ci_lower=0.01)
        with self.assertRaisesRegex(ValueError, "must not exceed"):
            EffectEvidence(
                status="experimental",
                estimate=0.1,
                ci_lower=0.2,
                ci_upper=0.0,
                confidence_level=0.95,
            )

    def test_unconfirmed_target_cannot_advance_to_strategy(self) -> None:
        with self.assertRaisesRegex(ValueError, "Unconfirmed target"):
            valid_case(target_behavior_status="suggested")

    def test_deleted_identity_cannot_be_approved_for_test(self) -> None:
        with self.assertRaisesRegex(ValueError, "verified active"):
            valid_case(
                decision_state="approved_for_test",
                consent_state={"status": "granted", "identity_status": "deleted"},
            )

    def test_expired_identity_cannot_be_approved_for_test(self) -> None:
        with self.assertRaisesRegex(ValueError, "verified active"):
            valid_case(
                decision_state="approved_for_test",
                consent_state={"status": "granted", "identity_status": "expired"},
            )

    def test_case_requires_minimum_audit_lineage(self) -> None:
        with self.assertRaisesRegex(ValueError, "lineage.engine_version"):
            valid_case(lineage={"run_id": "run_1", "schema_hash": "schema_1"})

    def test_variant_decision_cannot_approve_unresolved_conflict(self) -> None:
        with self.assertRaisesRegex(ValueError, "unresolved conflicts"):
            VariantDecision(
                subject_id=SUBJECT_ID,
                selected_variant_id="variant_1",
                ranked_variant_ids=["variant_1"],
                decision="approve_for_test",
                rationale="Candidate is preferred for a controlled test.",
                evidence_used=["obs_1"],
                counterevidence_considered=[],
                critic_status="approve",
                governance_status="approve",
                human_review_required=True,
                experiment_design_ref="experiment_1",
                unresolved_conflicts=["governance_disagreement"],
                review_model_version="strong-test",
            )

    def test_variant_must_reference_candidate_from_same_case(self) -> None:
        variant = ContentVariant(
            variant_id="variant_1",
            subject_id=SUBJECT_ID,
            candidate_id="missing_candidate",
            language="de",
            channel="in_app",
            brand_profile_version="brand_v1",
            copy="Schliessen Sie den letzten Schritt ab.",
            mechanism_label="cognitive_ease",
            frame_label="gain",
            claim_permissions_used=["hypothesis"],
            prohibited_language_check="passed",
            content_risk_flags=[],
            generation_model_version="small-test",
        )
        with self.assertRaisesRegex(ValueError, "unknown candidates"):
            valid_case(content_variants=[variant])

    def test_unknown_effect_cannot_carry_an_estimate(self) -> None:
        with self.assertRaisesRegex(ValueError, "Unknown effect"):
            EffectEvidence(status="unknown", estimate=0.2)

    def test_active_candidate_requires_granted_consent(self) -> None:
        base = candidate(candidate_id="cand_gain", method_id="gain_frame")
        with self.assertRaisesRegex(ValueError, "requires granted consent"):
            StrategyCandidate(**{**base.__dict__, "consent_status": "unknown"})

    def test_case_rejects_unsupported_channel(self) -> None:
        with self.assertRaisesRegex(ValueError, "Unsupported channel"):
            valid_case(channel_options=["telepathy"])

    def test_observation_rejects_blocked_evidence_state_values(self) -> None:
        base = observation()
        with self.assertRaisesRegex(ValueError, "validation_status"):
            BehavioralObservation(**{**base.__dict__, "validation_status": "trusted_by_agent"})

    def test_reviewer_cannot_approve_without_critic_and_governance(self) -> None:
        with self.assertRaisesRegex(ValueError, "Critic and Governance"):
            VariantDecision(
                subject_id=SUBJECT_ID,
                selected_variant_id="variant_1",
                ranked_variant_ids=["variant_1"],
                decision="approve_for_test",
                rationale="Candidate is preferred for a controlled test.",
                evidence_used=["obs_1"],
                counterevidence_considered=[],
                critic_status="approve",
                governance_status="hold",
                human_review_required=True,
                experiment_design_ref="experiment_1",
                unresolved_conflicts=[],
                review_model_version="strong-test",
            )

    def test_experimental_evidence_requires_complete_uncertainty_metadata(self) -> None:
        with self.assertRaisesRegex(ValueError, "complete confidence interval"):
            EffectEvidence(status="experimental", estimate=0.2)
        with self.assertRaisesRegex(ValueError, "requires a method"):
            EffectEvidence(
                status="experimental",
                estimate=0.2,
                ci_lower=0.1,
                ci_upper=0.3,
                confidence_level=0.95,
                sample_size=100,
            )

    def test_blocked_source_cannot_supply_case_observations(self) -> None:
        with self.assertRaisesRegex(ValueError, "Blocked or deprecated"):
            valid_case(
                data_provenance=[{"source_id": "journey_events", "validation_status": "blocked"}]
            )

    def test_observation_without_provenance_is_rejected(self) -> None:
        with self.assertRaisesRegex(ValueError, "requires provenance"):
            valid_case(data_provenance=[])

    def test_non_finite_or_boolean_scores_are_rejected(self) -> None:
        base = candidate(candidate_id="cand_gain", method_id="gain_frame")
        with self.assertRaisesRegex(ValueError, "finite number"):
            StrategyCandidate(**{**base.__dict__, "action_fit": math.nan})
        with self.assertRaisesRegex(ValueError, "finite number"):
            StrategyCandidate(**{**base.__dict__, "trait_proxy_contribution": True})

    def test_confidence_interval_without_estimate_is_rejected(self) -> None:
        with self.assertRaisesRegex(ValueError, "requires an effect estimate"):
            EffectEvidence(
                status="correlational",
                ci_lower=0.1,
                ci_upper=0.2,
                confidence_level=0.95,
            )

    def test_mutated_nested_case_fails_revalidation_at_serialization_boundary(self) -> None:
        approved = valid_case(decision_state="approved_for_test")
        approved.consent_state["identity_status"] = "deleted"

        with self.assertRaisesRegex(ValueError, "verified active"):
            behavioral_case_to_json(approved)

        emptied = valid_case()
        emptied.observations.clear()
        with self.assertRaisesRegex(ValueError, "at least one validated observation"):
            behavioral_case_to_json(emptied)


if __name__ == "__main__":
    unittest.main()
