"""Deterministic V2 pattern detectors built on traceable observations."""

from __future__ import annotations

from datetime import datetime
from dataclasses import asdict
from typing import Any

from .behavioral_math import EvidencePoint, PatternScoringConfig, score_pattern
from .domain_v2 import BehavioralCase, BehavioralObservation, BehavioralPattern
from .schemas_v2 import behavioral_case_from_dict


ABANDONMENT_PATTERN_VERSION = "repeated_abandonment_v1"


def detect_repeated_abandonment(
    case: BehavioralCase,
    *,
    as_of: str | None = None,
    minimum_supporting_events: int = 2,
    scoring_config: PatternScoringConfig | None = None,
) -> list[BehavioralPattern]:
    """Detect repeated journey abandonment without assigning a cause."""

    if minimum_supporting_events < 2:
        raise ValueError("Repeated abandonment requires at least two supporting events.")
    # Revalidate mutable nested fields before crossing the calculation boundary.
    behavioral_case_from_dict(asdict(case))
    decision_time = as_of or case.analysis_window.end
    grouped: dict[str, list[tuple[BehavioralObservation, bool]]] = {}
    for observation in case.observations:
        if observation.pre_or_post_treatment != "pre":
            continue
        classification = _classify_journey_observation(observation)
        if classification is None:
            continue
        step, supports = classification
        grouped.setdefault(step, []).append((observation, supports))

    patterns: list[BehavioralPattern] = []
    for step, classified in sorted(grouped.items()):
        supporting = [item for item, supports in classified if supports]
        contradicting = [item for item, supports in classified if not supports]
        if len(supporting) < minimum_supporting_events:
            continue
        evidence = [
            EvidencePoint(
                evidence_id=item.observation_id,
                observed_at=item.observed_at,
                source_id=item.source_id,
                source_confidence=item.source_confidence,
                supports=supports,
                intensity=_explicit_intensity(item.value),
            )
            for item, supports in classified
        ]
        score = score_pattern(evidence, as_of=decision_time, config=scoring_config)
        ordered = sorted(classified, key=lambda item: _parse_time(item[0].observed_at))
        pattern_id = f"pattern_repeated_abandonment_{_safe_identifier(step)}"
        patterns.append(
            BehavioralPattern(
                pattern_id=pattern_id,
                subject_id=case.subject_id,
                pattern_type="repeated_abandonment",
                statement=(
                    f"Repeated abandonment at {step} is observed in "
                    f"{len(supporting)} admissible events."
                ),
                supporting_observation_ids=[item.observation_id for item in supporting],
                contradicting_observation_ids=[item.observation_id for item in contradicting],
                window_start=ordered[0][0].observed_at,
                window_end=ordered[-1][0].observed_at,
                frequency=float(len(supporting)),
                intensity=score.components["intensity"],
                recency=float(score.components["recency"] or 0.0),
                consistency=float(score.components["consistency"] or 0.0),
                source_diversity=float(score.components["source_diversity"] or 0.0),
                support_score=score.support_score,
                evidence_status="exploratory_uncalibrated",
                alternative_data_explanations=[
                    "product_or_usability_problem",
                    "temporary_interruption",
                    "instrumentation_error",
                    "unclear_or_insufficient_value",
                ],
                claim_type="data_inferred",
                score_components=score.as_dict(),
                model_version=ABANDONMENT_PATTERN_VERSION,
                calibration_status=score.calibration_status,
            )
        )
    return patterns


def _classify_journey_observation(
    observation: BehavioralObservation,
) -> tuple[str, bool] | None:
    step = observation.journey_step or _value_field(observation.value, "step")
    if not step:
        return None
    event_type = observation.event_type.strip().lower()
    status = str(_value_field(observation.value, "status") or "").strip().lower()
    completed = _value_field(observation.value, "completed")
    abandoned = _value_field(observation.value, "abandoned")
    if event_type in {"journey_abandonment", "step_abandonment", "funnel_abandonment"}:
        return str(step), True
    if abandoned is True or str(abandoned).strip().lower() in {"true", "1", "yes", "ja"}:
        return str(step), True
    if status in {"abandoned", "abgebrochen", "dropoff", "dropped"}:
        return str(step), True
    if completed is True or str(completed).strip().lower() in {"true", "1", "yes", "ja"}:
        return str(step), False
    if status in {"completed", "complete", "finished", "abgeschlossen"}:
        return str(step), False
    return None


def _value_field(value: Any, field_name: str) -> Any:
    return value.get(field_name) if isinstance(value, dict) else None


def _explicit_intensity(value: Any) -> float | None:
    if not isinstance(value, dict):
        return None
    for field_name in ("emotion_intensity", "intensity"):
        candidate = value.get(field_name)
        if isinstance(candidate, bool) or not isinstance(candidate, (int, float)):
            continue
        numeric = float(candidate)
        if 0.0 <= numeric <= 1.0:
            return numeric
    return None


def _safe_identifier(value: str) -> str:
    safe = "".join(character.lower() if character.isalnum() else "_" for character in value)
    return "_".join(part for part in safe.split("_") if part)[:48] or "unknown"


def _parse_time(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))
