from __future__ import annotations

from datetime import datetime, timedelta, timezone
import unittest

from src.behavioral_math import EvidencePoint, PatternScoringConfig, score_pattern, temporal_decay
from src.behavioral_state import (
    derive_abandonment_tendency,
    derive_friction_state,
    enrich_case_with_deterministic_behavior,
)
from src.case_builder import CaseBuildRequest, build_behavioral_cases
from src.input_adapters import SourceConfig, adapt_api_payload
from src.pattern_detection import detect_repeated_abandonment


SUBJECT_ID = "sub_aaaaaaaaaaaaaaaa"
INGESTED_AT = "2026-09-30T12:00:00+00:00"


def journey_config(source_id: str) -> SourceConfig:
    return SourceConfig(
        source_id=source_id,
        source_type="journey_event",
        timestamp_field="event_time",
        event_type_field="event_type",
        value_fields=("step", "completed"),
        journey_step_field="step",
        field_types={"step": "string", "completed": "boolean"},
        default_pre_post_treatment="pre",
    )


def build_case(*sources):
    return build_behavioral_cases(
        list(sources),
        CaseBuildRequest(
            target_behavior="complete onboarding step 3",
            consent_by_subject={SUBJECT_ID: "granted"},
            brand_profile_ref="brand_v1",
            run_id="run_behavioral_math",
        ),
    ).cases[0]


class BehavioralMathV2Tests(unittest.TestCase):
    def test_temporal_decay_is_monotonic_and_respects_half_life(self) -> None:
        self.assertEqual(temporal_decay(age_days=0, half_life_days=14), 1.0)
        self.assertAlmostEqual(temporal_decay(age_days=14, half_life_days=14), 0.5)
        self.assertGreater(
            temporal_decay(age_days=7, half_life_days=14),
            temporal_decay(age_days=21, half_life_days=14),
        )

    def test_counterevidence_reduces_support(self) -> None:
        supportive = [
            EvidencePoint(
                evidence_id=f"obs_{index}",
                observed_at=f"2026-09-0{index + 1}T00:00:00+00:00",
                source_id="journey",
                source_confidence=0.9,
                supports=True,
            )
            for index in range(3)
        ]
        without_counterevidence = score_pattern(supportive, as_of="2026-09-04T00:00:00+00:00")
        with_counterevidence = score_pattern(
            [
                *supportive,
                EvidencePoint(
                    evidence_id="obs_counter",
                    observed_at="2026-09-03T12:00:00+00:00",
                    source_id="journey",
                    source_confidence=0.9,
                    supports=False,
                ),
            ],
            as_of="2026-09-04T00:00:00+00:00",
        )

        self.assertLess(with_counterevidence.support_score, without_counterevidence.support_score)
        self.assertGreater(with_counterevidence.contradiction_ratio, 0.0)

    def test_missing_intensity_is_not_imputed_and_score_is_not_probability(self) -> None:
        score = score_pattern(
            [
                EvidencePoint(
                    evidence_id="obs_1",
                    observed_at="2026-09-01T00:00:00+00:00",
                    source_id="journey",
                    source_confidence=0.8,
                    supports=True,
                )
            ],
            as_of="2026-09-02T00:00:00+00:00",
        )

        self.assertIsNone(score.components["intensity"])
        self.assertIn("intensity", score.missing_components)
        self.assertFalse(score.is_probability)
        self.assertEqual(score.calibration_status, "expert_prior_not_validated")

    def test_low_confidence_sources_contribute_less_frequency_support(self) -> None:
        common = {
            "evidence_id": "obs_1",
            "observed_at": "2026-09-01T00:00:00+00:00",
            "source_id": "manual",
            "supports": True,
        }
        low = score_pattern(
            [EvidencePoint(**common, source_confidence=0.4)],
            as_of="2026-09-02T00:00:00+00:00",
        )
        high = score_pattern(
            [EvidencePoint(**common, source_confidence=1.0)],
            as_of="2026-09-02T00:00:00+00:00",
        )

        self.assertLess(low.components["frequency"], high.components["frequency"])
        self.assertLess(low.support_score, high.support_score)

    def test_scoring_config_rejects_uncontrolled_weight_changes(self) -> None:
        with self.assertRaisesRegex(ValueError, "sum to 1.0"):
            PatternScoringConfig(
                weights={
                    "frequency": 0.5,
                    "recency": 0.5,
                    "consistency": 0.5,
                    "intensity": 0.5,
                    "source_diversity": 0.5,
                }
            )

    def test_repeated_abandonment_is_detected_without_claiming_a_cause(self) -> None:
        rows = [
            {
                "subject_id": SUBJECT_ID,
                "event_time": "2026-09-01T08:00:00Z",
                "event_type": "journey_abandonment",
                "step": "step_3",
                "completed": False,
            },
            {
                "subject_id": SUBJECT_ID,
                "event_time": "2026-09-03T08:00:00Z",
                "event_type": "journey_abandonment",
                "step": "step_3",
                "completed": False,
            },
        ]
        source = adapt_api_payload(rows, journey_config("journey"), ingested_at=INGESTED_AT)
        case = build_case(source)

        patterns = detect_repeated_abandonment(case)

        self.assertEqual(len(patterns), 1)
        self.assertEqual(patterns[0].pattern_type, "repeated_abandonment")
        self.assertEqual(patterns[0].claim_type, "data_inferred")
        self.assertIsNone(patterns[0].intensity)
        self.assertIn("product_or_usability_problem", patterns[0].alternative_data_explanations)
        self.assertFalse(patterns[0].score_components["is_probability"])

    def test_later_completion_is_retained_as_counterevidence(self) -> None:
        base_rows = [
            {
                "subject_id": SUBJECT_ID,
                "event_time": "2026-09-01T08:00:00Z",
                "event_type": "journey_abandonment",
                "step": "step_3",
                "completed": False,
            },
            {
                "subject_id": SUBJECT_ID,
                "event_time": "2026-09-03T08:00:00Z",
                "event_type": "journey_abandonment",
                "step": "step_3",
                "completed": False,
            },
        ]
        completed = {
            "subject_id": SUBJECT_ID,
            "event_time": "2026-09-04T08:00:00Z",
            "event_type": "journey_step",
            "step": "step_3",
            "completed": True,
        }
        without_completion = build_case(
            adapt_api_payload(base_rows, journey_config("journey_a"), ingested_at=INGESTED_AT)
        )
        with_completion = build_case(
            adapt_api_payload([*base_rows, completed], journey_config("journey_b"), ingested_at=INGESTED_AT)
        )

        first = detect_repeated_abandonment(without_completion)[0]
        second = detect_repeated_abandonment(with_completion)[0]

        self.assertEqual(len(second.contradicting_observation_ids), 1)
        self.assertLess(second.support_score, first.support_score)

    def test_post_treatment_events_do_not_create_pre_decision_pattern(self) -> None:
        rows = [
            {
                "subject_id": SUBJECT_ID,
                "event_time": f"2026-09-0{index}T08:00:00Z",
                "event_type": "journey_abandonment",
                "step": "step_3",
                "completed": False,
            }
            for index in (1, 3)
        ]
        config = journey_config("post_journey")
        config = SourceConfig(**{**config.__dict__, "default_pre_post_treatment": "post"})
        case = build_case(adapt_api_payload(rows, config, ingested_at=INGESTED_AT))

        self.assertEqual(detect_repeated_abandonment(case), [])

    def test_mixed_pre_and_post_events_use_only_pre_treatment_evidence(self) -> None:
        config = SourceConfig(
            source_id="mixed_journey",
            source_type="journey_event",
            timestamp_field="event_time",
            event_type_field="event_type",
            value_fields=("step", "completed"),
            journey_step_field="step",
            pre_post_treatment_field="phase",
            field_types={"step": "string", "completed": "boolean"},
        )
        rows = [
            {
                "subject_id": SUBJECT_ID,
                "event_time": "2026-09-01T08:00:00Z",
                "event_type": "journey_abandonment",
                "step": "step_3",
                "completed": False,
                "phase": "pre",
            },
            {
                "subject_id": SUBJECT_ID,
                "event_time": "2026-09-03T08:00:00Z",
                "event_type": "journey_abandonment",
                "step": "step_3",
                "completed": False,
                "phase": "pre",
            },
            {
                "subject_id": SUBJECT_ID,
                "event_time": "2026-09-04T08:00:00Z",
                "event_type": "journey_abandonment",
                "step": "step_3",
                "completed": False,
                "phase": "post",
            },
        ]
        case = build_case(adapt_api_payload(rows, config, ingested_at=INGESTED_AT))

        pattern = detect_repeated_abandonment(case)[0]

        self.assertEqual(pattern.frequency, 2.0)
        self.assertEqual(len(pattern.supporting_observation_ids), 2)

    def test_current_state_decays_faster_than_long_term_tendency(self) -> None:
        rows_a = [
            {
                "subject_id": SUBJECT_ID,
                "event_time": "2026-09-01T08:00:00Z",
                "event_type": "journey_abandonment",
                "step": "step_3",
                "completed": False,
            },
            {
                "subject_id": SUBJECT_ID,
                "event_time": "2026-09-16T08:00:00Z",
                "event_type": "journey_abandonment",
                "step": "step_3",
                "completed": False,
            },
        ]
        rows_b = [
            {
                "subject_id": SUBJECT_ID,
                "event_time": "2026-09-30T08:00:00Z",
                "event_type": "journey_abandonment",
                "step": "step_3",
                "completed": False,
            }
        ]
        source_a = adapt_api_payload(rows_a, journey_config("journey_a"), ingested_at=INGESTED_AT)
        source_b = adapt_api_payload(rows_b, journey_config("journey_b"), ingested_at=INGESTED_AT)
        case = build_case(source_a, source_b)
        patterns = detect_repeated_abandonment(case)
        future = (datetime(2026, 9, 30, tzinfo=timezone.utc) + timedelta(days=45)).isoformat()

        state = derive_friction_state(case, patterns, as_of=future, half_life_days=14)
        tendency = derive_abandonment_tendency(case, patterns, as_of=future, half_life_days=90)

        self.assertIsNotNone(state)
        self.assertIsNotNone(tendency)
        assert state is not None and tendency is not None
        self.assertLess(state.current_weight, tendency.current_weight)
        self.assertFalse(state.score_components["is_probability"])
        self.assertFalse(tendency.score_components["is_probability"])

    def test_tendency_requires_time_span_and_source_diversity(self) -> None:
        rows = [
            {
                "subject_id": SUBJECT_ID,
                "event_time": "2026-09-01T08:00:00Z",
                "event_type": "journey_abandonment",
                "step": "step_3",
                "completed": False,
            },
            {
                "subject_id": SUBJECT_ID,
                "event_time": "2026-09-20T08:00:00Z",
                "event_type": "journey_abandonment",
                "step": "step_3",
                "completed": False,
            },
            {
                "subject_id": SUBJECT_ID,
                "event_time": "2026-09-30T08:00:00Z",
                "event_type": "journey_abandonment",
                "step": "step_3",
                "completed": False,
            },
        ]
        one_source = adapt_api_payload(rows, journey_config("journey"), ingested_at=INGESTED_AT)
        case = build_case(one_source)
        patterns = detect_repeated_abandonment(case)

        self.assertIsNone(derive_abandonment_tendency(case, patterns))

    def test_incomplete_snapshot_is_not_mislabeled_as_abandonment(self) -> None:
        rows = [
            {
                "subject_id": SUBJECT_ID,
                "event_time": "2026-09-01T08:00:00Z",
                "event_type": "journey_step",
                "step": "step_3",
                "completed": False,
            },
            {
                "subject_id": SUBJECT_ID,
                "event_time": "2026-09-03T08:00:00Z",
                "event_type": "journey_step",
                "step": "step_3",
                "completed": False,
            },
        ]
        source = adapt_api_payload(rows, journey_config("journey"), ingested_at=INGESTED_AT)
        case = build_case(source)

        self.assertEqual(detect_repeated_abandonment(case), [])

    def test_enrichment_updates_case_descriptively_without_strategy(self) -> None:
        rows = [
            {
                "subject_id": SUBJECT_ID,
                "event_time": "2026-09-01T08:00:00Z",
                "event_type": "journey_abandonment",
                "step": "step_3",
                "completed": False,
            },
            {
                "subject_id": SUBJECT_ID,
                "event_time": "2026-09-03T08:00:00Z",
                "event_type": "journey_abandonment",
                "step": "step_3",
                "completed": False,
            },
        ]
        source = adapt_api_payload(rows, journey_config("journey"), ingested_at=INGESTED_AT)
        case = build_case(source)

        enriched = enrich_case_with_deterministic_behavior(case)

        self.assertEqual(enriched.decision_state, "hypothesis_only")
        self.assertEqual(len(enriched.patterns), 1)
        self.assertEqual(len(enriched.states), 1)
        self.assertEqual(enriched.strategy_candidates, [])
        self.assertEqual(enriched.hypotheses, [])


if __name__ == "__main__":
    unittest.main()
