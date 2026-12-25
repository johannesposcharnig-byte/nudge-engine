from __future__ import annotations

from dataclasses import replace
import unittest

from src.case_builder import CaseBuildRequest, build_behavioral_cases
from src.domain_v2 import BehavioralHypothesis, BehavioralState
from src.evidence_pack_v2 import BehavioralEvidencePack, EvidencePackError, build_behavioral_evidence_pack
from src.input_adapters import SourceConfig, adapt_api_payload
from src.pattern_detection import detect_repeated_abandonment


SUBJECT_ID = "sub_aaaaaaaaaaaaaaaa"
INGESTED_AT = "2026-09-16T12:00:00+00:00"


def source_for(rows: list[dict[str, object]], *, source_id: str = "journey"):
    return adapt_api_payload(
        rows,
        SourceConfig(
            source_id=source_id,
            source_type="journey_event",
            timestamp_field="event_time",
            event_type_field="event_type",
            value_fields=("step", "completed"),
            journey_step_field="step",
            pre_post_treatment_field="phase",
            field_types={"step": "string", "completed": "boolean"},
        ),
        ingested_at=INGESTED_AT,
    )


def case_for(rows: list[dict[str, object]]):
    source = source_for(rows)
    return build_behavioral_cases(
        [source],
        CaseBuildRequest(
            target_behavior="complete onboarding step 3",
            consent_by_subject={SUBJECT_ID: "granted"},
            identity_status_by_subject={SUBJECT_ID: "active"},
            brand_profile_ref="brand_v1",
            run_id="run_evidence_pack",
        ),
    ).cases[0]


def event(index: int, *, phase: str = "pre", event_type: str = "journey_abandonment"):
    return {
        "subject_id": SUBJECT_ID,
        "event_time": f"2026-09-{index:02d}T08:00:00Z",
        "event_type": event_type,
        "step": "step_3",
        "completed": event_type != "journey_abandonment",
        "phase": phase,
    }


class BehavioralEvidencePackV2Tests(unittest.TestCase):
    def test_pack_contains_only_pre_treatment_observations(self) -> None:
        case = case_for([event(1), event(2), event(3, phase="post")])

        pack = build_behavioral_evidence_pack(case)

        self.assertTrue(pack.dispatch_allowed)
        self.assertEqual(len(pack.observations), 2)
        self.assertEqual({item["pre_or_post_treatment"] for item in pack.observations}, {"pre"})
        self.assertIn("excluded_post_treatment_phase", {item["reason"] for item in pack.exclusions})

    def test_no_pre_treatment_evidence_blocks_dispatch(self) -> None:
        case = case_for([event(1, phase="post")])

        pack = build_behavioral_evidence_pack(case)

        self.assertFalse(pack.dispatch_allowed)
        self.assertIn("no_pre_treatment_evidence", pack.blockers)

    def test_pattern_evidence_is_prioritized_within_budget(self) -> None:
        case = case_for([event(1), event(2)])
        pattern = detect_repeated_abandonment(case)[0]
        case = replace(case, patterns=[pattern], decision_state="hypothesis_only")

        pack = build_behavioral_evidence_pack(case, max_observations=2)

        self.assertTrue(pack.dispatch_allowed)
        selected = {item["observation_id"] for item in pack.observations}
        self.assertEqual(selected, set(pattern.supporting_observation_ids))

    def test_required_evidence_over_budget_blocks_instead_of_silent_truncation(self) -> None:
        case = case_for([event(1), event(2), event(3)])
        pattern = detect_repeated_abandonment(case)[0]
        case = replace(case, patterns=[pattern], decision_state="hypothesis_only")

        pack = build_behavioral_evidence_pack(case, max_observations=1)

        self.assertFalse(pack.dispatch_allowed)
        self.assertIn("required_evidence_exceeds_context_budget", pack.blockers)

    def test_unstructured_value_is_redacted_before_provider_boundary(self) -> None:
        case = case_for([event(1)])
        observation = case.observations[0]
        unsafe = replace(observation, value="Alice Smith says checkout is confusing")
        case.observations[0] = unsafe

        pack = build_behavioral_evidence_pack(case)

        self.assertEqual(pack.observations[0]["value"], {"redacted_unstructured_text": True})
        self.assertNotIn("Alice", str(pack.as_dict()))

    def test_mutated_invalid_case_is_rejected_before_pack_creation(self) -> None:
        case = case_for([event(1)])
        case.observations.clear()

        with self.assertRaisesRegex(ValueError, "at least one validated observation"):
            build_behavioral_evidence_pack(case)

    def test_unknown_role_and_invalid_budget_fail_closed(self) -> None:
        case = case_for([event(1)])
        with self.assertRaisesRegex(EvidencePackError, "Unsupported"):
            build_behavioral_evidence_pack(case, role="content_agent")
        with self.assertRaisesRegex(EvidencePackError, "between 1"):
            build_behavioral_evidence_pack(case, max_observations=0)

    def test_pack_separates_hypotheses_from_effect_claims(self) -> None:
        case = case_for([event(1)])

        pack = build_behavioral_evidence_pack(case)

        self.assertEqual(pack.claim_permissions["effect_evidence_status"], "unknown")
        self.assertIn("hidden_belief_as_observed_fact", pack.claim_permissions["forbidden"])
        self.assertEqual(pack.customer_model_policy["active_frameworks"], ("com_b",))
        self.assertNotIn("consent_state", pack.as_dict())

    def test_pack_is_deeply_immutable_and_revalidated_before_dispatch(self) -> None:
        pack = build_behavioral_evidence_pack(case_for([event(1)]))

        with self.assertRaises(TypeError):
            pack.observations[0]["value"] = "changed"  # type: ignore[index]
        with self.assertRaises(TypeError):
            pack.claim_permissions["allowed"] = ("causal",)  # type: ignore[index]
        pack.validate_for_dispatch()

    def test_direct_pack_construction_cannot_forge_dispatch_authority(self) -> None:
        pack = build_behavioral_evidence_pack(case_for([event(1)]))
        values = pack.as_dict()
        values["dispatch_allowed"] = True

        with self.assertRaisesRegex(EvidencePackError, "governed builder"):
            BehavioralEvidencePack(**values)

    def test_free_text_refs_metadata_and_derived_statements_do_not_cross_boundary(self) -> None:
        source = source_for([event(1), event(2)])
        source.provenance["retrieval_method"] = "Alice Smith copied a private note"
        case = build_behavioral_cases(
            [source],
            CaseBuildRequest(
                target_behavior="complete onboarding step 3",
                consent_by_subject={SUBJECT_ID: "granted"},
                identity_status_by_subject={SUBJECT_ID: "active"},
                brand_profile_ref="brand_v1",
                run_id="run_text_boundary",
            ),
        ).cases[0]
        observation = replace(case.observations[0], content_excerpt_ref="Alice Smith private note")
        case.observations[0] = observation
        pattern = detect_repeated_abandonment(case)[0]
        pattern = replace(pattern, statement="Alice Smith has a hidden belief")
        case = replace(case, patterns=[pattern], decision_state="hypothesis_only")

        pack = build_behavioral_evidence_pack(case)
        serialized = str(pack.as_dict())

        self.assertNotIn("Alice Smith", serialized)
        self.assertEqual(pack.observations[0]["content_excerpt_ref"], "redacted")
        self.assertNotIn("statement", pack.patterns[0])

    def test_post_treatment_references_in_derived_graph_block_dispatch(self) -> None:
        case = case_for([event(1), event(2), event(3, phase="post")])
        pre_id = next(
            item.observation_id for item in case.observations if item.pre_or_post_treatment == "pre"
        )
        post_id = next(
            item.observation_id for item in case.observations if item.pre_or_post_treatment == "post"
        )
        pattern = detect_repeated_abandonment(case)[0]
        pattern = replace(pattern, supporting_observation_ids=[pre_id, post_id])
        state = BehavioralState(
            state_id="state_unsafe",
            subject_id=SUBJECT_ID,
            state_type="current_friction",
            level=0.5,
            supported_by=[pattern.pattern_id],
            contradicted_by=[post_id],
            as_of=INGESTED_AT,
            decay_policy="none",
            current_weight=0.5,
            uncertainty=0.5,
        )
        hypothesis = BehavioralHypothesis(
            hypothesis_id="H-existing",
            subject_id=SUBJECT_ID,
            statement="Existing hypothesis.",
            category="product_or_journey",
            mece_group="product_journey",
            claim_type="behavioral_hypothesis",
            status="testable",
            supporting_evidence=[post_id],
            counterevidence=[],
            alternative_hypothesis_ids=[],
            required_data=["error_telemetry"],
            test_method="Review telemetry.",
            falsification_condition="No issue is observed.",
            decision_impact="Keep explanations separate.",
            confidence_basis="Unvalidated prior hypothesis.",
        )
        case = replace(
            case,
            patterns=[pattern],
            states=[state],
            hypotheses=[hypothesis],
            decision_state="hypothesis_only",
        )

        pack = build_behavioral_evidence_pack(case)

        self.assertFalse(pack.dispatch_allowed)
        self.assertIn("pattern_references_non_pre_observation", pack.blockers)
        self.assertIn("state_references_non_pre_observation", pack.blockers)
        self.assertIn("hypothesis_references_unvalidated_evidence", pack.blockers)

    def test_derived_collection_budget_is_enforced(self) -> None:
        case = case_for([event(1), event(2)])
        pattern = detect_repeated_abandonment(case)[0]
        patterns = [replace(pattern, pattern_id=f"pattern_{index}") for index in range(21)]
        case = replace(case, patterns=patterns, decision_state="hypothesis_only")

        pack = build_behavioral_evidence_pack(case)

        self.assertFalse(pack.dispatch_allowed)
        self.assertIn("patterns_exceeds_context_budget", pack.blockers)


if __name__ == "__main__":
    unittest.main()
