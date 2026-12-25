from __future__ import annotations

import unittest

from src.agents_v2.evidence_analyst import BehavioralEvidenceAnalyst, EvidenceAnalystOutputError
from src.case_builder import CaseBuildRequest, build_behavioral_cases
from src.evidence_pack_v2 import build_behavioral_evidence_pack
from src.input_adapters import SourceConfig, adapt_api_payload
from src.model_provider import OfflineFakeProvider, StructuredModelResponse, UsageMetadata


SUBJECT_ID = "sub_aaaaaaaaaaaaaaaa"
INGESTED_AT = "2026-09-16T12:00:00+00:00"


def build_pack(*, phase: str = "pre", locale: str = "de"):
    source = adapt_api_payload(
        [
            {
                "subject_id": SUBJECT_ID,
                "event_time": "2026-09-01T08:00:00Z",
                "event_type": "journey_abandonment",
                "step": "step_3",
                "completed": False,
                "phase": phase,
            }
        ],
        SourceConfig(
            source_id="journey",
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
    case = build_behavioral_cases(
        [source],
        CaseBuildRequest(
            target_behavior="complete onboarding step 3",
            locale=locale,
            consent_by_subject={SUBJECT_ID: "granted"},
            identity_status_by_subject={SUBJECT_ID: "active"},
            brand_profile_ref="brand_v1",
            run_id=f"run_analyst_{locale}_{phase}",
        ),
    ).cases[0]
    return build_behavioral_evidence_pack(case)


def valid_output(evidence_id: str, *, language: str = "de") -> dict[str, object]:
    statement = (
        "Der Abbruch kann mit einer produktbezogenen Huerde vereinbar sein."
        if language == "de"
        else "The abandonment may be consistent with a product-related barrier."
    )
    return {
        "summary": "One observed abandonment supports hypotheses, not a causal conclusion.",
        "hypotheses": [
            {
                "hypothesis_id": "H1",
                "statement": statement,
                "category": "product_or_journey",
                "mece_group": "product_journey",
                "claim_type": "behavioral_hypothesis",
                "status": "testable",
                "supporting_evidence": [evidence_id],
                "counterevidence": [],
                "alternative_hypothesis_ids": [],
                "required_data": ["step_3_error_telemetry"],
                "test_method": "Inspect step-level error and usability evidence.",
                "falsification_condition": "No technical or usability issue is present during repeated attempts.",
                "decision_impact": "Keep product remediation separate from message testing.",
                "confidence_basis": "Single pre-treatment journey event; low evidence breadth.",
            }
        ],
        "mece_coverage": {
            "data_quality": {"status": "unknown", "rationale": "More instrumentation context is required."},
            "product_journey": {"status": "addressed", "rationale": "A journey event is available."},
            "capability": {"status": "unknown", "rationale": "No capability evidence is available."},
            "opportunity": {"status": "unknown", "rationale": "No opportunity evidence is available."},
            "motivation": {"status": "unknown", "rationale": "No motivation evidence is available."},
        },
        "clarification_questions": ["Were errors recorded at step 3?"],
        "unknowns": ["Reason for abandonment"],
        "requested_reviews": ["data", "critic", "governance"],
        "reasoning_summary": "The event is descriptive; product and behavioral explanations remain open.",
    }


class BehavioralEvidenceAnalystV2Tests(unittest.TestCase):
    def test_blocked_pack_returns_hold_without_model_call(self) -> None:
        pack = build_pack(phase="post")
        analyst = BehavioralEvidenceAnalyst(OfflineFakeProvider())

        result = analyst.run(pack)

        self.assertEqual(result.status, "hold")
        self.assertIn("no_pre_treatment_evidence", result.blockers)
        self.assertIsNone(result.provider)

    def test_german_and_english_outputs_are_validated(self) -> None:
        for locale in ("de", "en"):
            pack = build_pack(locale=locale)
            evidence_id = pack.observations[0]["observation_id"]
            analyst = BehavioralEvidenceAnalyst(
                OfflineFakeProvider(responses=[valid_output(evidence_id, language=locale)])
            )

            result = analyst.run(pack)

            self.assertEqual(result.status, "complete")
            self.assertEqual(result.hypotheses[0].claim_type, "behavioral_hypothesis")
            self.assertEqual(result.provider, "offline-fake")

    def test_fabricated_evidence_reference_is_rejected(self) -> None:
        pack = build_pack()
        output = valid_output("invented_evidence")
        analyst = BehavioralEvidenceAnalyst(OfflineFakeProvider(responses=[output]))

        with self.assertRaisesRegex(EvidenceAnalystOutputError, "unknown evidence"):
            analyst.run(pack)

    def test_hidden_belief_cannot_be_observed_or_supported_fact(self) -> None:
        pack = build_pack()
        output = valid_output(pack.observations[0]["observation_id"])
        hypothesis = output["hypotheses"][0]  # type: ignore[index]
        hypothesis["category"] = "hidden_belief"  # type: ignore[index]
        hypothesis["status"] = "supported_descriptively"  # type: ignore[index]
        analyst = BehavioralEvidenceAnalyst(OfflineFakeProvider(responses=[output]))

        with self.assertRaisesRegex(EvidenceAnalystOutputError, "Hidden-belief"):
            analyst.run(pack)

    def test_effect_and_causal_wording_is_rejected(self) -> None:
        pack = build_pack()
        output = valid_output(pack.observations[0]["observation_id"])
        output["summary"] = "This proves the nudge will increase activation."
        analyst = BehavioralEvidenceAnalyst(OfflineFakeProvider(responses=[output]))

        with self.assertRaisesRegex(EvidenceAnalystOutputError, "prohibited"):
            analyst.run(pack)

    def test_mece_group_cannot_be_marked_addressed_without_hypothesis(self) -> None:
        pack = build_pack()
        output = valid_output(pack.observations[0]["observation_id"])
        output["mece_coverage"]["motivation"] = {  # type: ignore[index]
            "status": "addressed",
            "rationale": "Incorrectly marked.",
        }
        analyst = BehavioralEvidenceAnalyst(OfflineFakeProvider(responses=[output]))

        with self.assertRaisesRegex(EvidenceAnalystOutputError, "without a hypothesis"):
            analyst.run(pack)

    def test_not_testable_hypothesis_requires_missing_data(self) -> None:
        pack = build_pack()
        output = valid_output(pack.observations[0]["observation_id"])
        hypothesis = output["hypotheses"][0]  # type: ignore[index]
        hypothesis["status"] = "not_testable_yet"  # type: ignore[index]
        hypothesis["supporting_evidence"] = []  # type: ignore[index]
        hypothesis["required_data"] = []  # type: ignore[index]
        analyst = BehavioralEvidenceAnalyst(OfflineFakeProvider(responses=[output]))

        with self.assertRaisesRegex(EvidenceAnalystOutputError, "required_data"):
            analyst.run(pack)

    def test_output_pii_is_blocked_in_every_text_field(self) -> None:
        pack = build_pack()
        output = valid_output(pack.observations[0]["observation_id"])
        output["clarification_questions"] = ["Should we contact alice@example.com?"]
        analyst = BehavioralEvidenceAnalyst(OfflineFakeProvider(responses=[output]))

        with self.assertRaisesRegex(EvidenceAnalystOutputError, "Security & Integrity"):
            analyst.run(pack)

    def test_german_causal_wording_is_blocked_outside_statement(self) -> None:
        pack = build_pack()
        output = valid_output(pack.observations[0]["observation_id"])
        output["hypotheses"][0]["decision_impact"] = "Diese Huerde verursacht den Abbruch."  # type: ignore[index]
        analyst = BehavioralEvidenceAnalyst(OfflineFakeProvider(responses=[output]))

        with self.assertRaisesRegex(EvidenceAnalystOutputError, "prohibited"):
            analyst.run(pack)

    def test_non_stop_provider_response_is_rejected(self) -> None:
        pack = build_pack()
        output = valid_output(pack.observations[0]["observation_id"])

        class TruncatedProvider:
            def generate_structured(self, request):  # type: ignore[no-untyped-def]
                return StructuredModelResponse(
                    provider="test",
                    model=request.model_tier,
                    structured_output=output,
                    finish_reason="length",
                    usage=UsageMetadata(),
                )

        with self.assertRaisesRegex(EvidenceAnalystOutputError, "incomplete"):
            BehavioralEvidenceAnalyst(TruncatedProvider()).run(pack)


if __name__ == "__main__":
    unittest.main()
