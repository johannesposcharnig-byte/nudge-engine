"""Derive transparent current states and slower tendencies from V2 patterns."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime

from .behavioral_math import temporal_decay
from .domain_v2 import BehavioralCase, BehavioralPattern, BehavioralState, BehavioralTendency
from .pattern_detection import detect_repeated_abandonment


STATE_MODEL_VERSION = "behavioral_state_v1_expert_prior"
TENDENCY_MODEL_VERSION = "behavioral_tendency_v1_expert_prior"


def enrich_case_with_deterministic_behavior(
    case: BehavioralCase,
    *,
    as_of: str | None = None,
) -> BehavioralCase:
    """Add currently implemented descriptive patterns, states and tendencies."""

    if case.decision_state not in {"not_started", "hypothesis_only"}:
        raise ValueError("Deterministic behavioral enrichment must run before strategy decisioning.")
    detected = detect_repeated_abandonment(case, as_of=as_of)
    preserved_patterns = [item for item in case.patterns if item.pattern_type != "repeated_abandonment"]
    patterns = [*preserved_patterns, *detected]
    friction_state = derive_friction_state(case, patterns, as_of=as_of)
    preserved_states = [item for item in case.states if item.state_type != "current_friction"]
    states = [*preserved_states, *([friction_state] if friction_state else [])]
    abandonment_tendency = derive_abandonment_tendency(case, patterns, as_of=as_of)
    preserved_tendencies = [
        item for item in case.tendencies if item.tendency_type != "repeated_abandonment_tendency"
    ]
    tendencies = [*preserved_tendencies, *([abandonment_tendency] if abandonment_tendency else [])]
    return replace(
        case,
        patterns=patterns,
        states=states,
        tendencies=tendencies,
        decision_state="hypothesis_only" if patterns else case.decision_state,
    )


def derive_friction_state(
    case: BehavioralCase,
    patterns: list[BehavioralPattern],
    *,
    as_of: str | None = None,
    half_life_days: float = 14.0,
) -> BehavioralState | None:
    relevant = [item for item in patterns if item.pattern_type == "repeated_abandonment"]
    if not relevant:
        return None
    decision_time = _parse_time(as_of or case.analysis_window.end)
    weighted = []
    for pattern in relevant:
        age_days = (decision_time - _parse_time(pattern.window_end)).total_seconds() / 86400.0
        if age_days < 0:
            raise ValueError("Pattern cannot occur after state decision time.")
        decay = temporal_decay(age_days=age_days, half_life_days=half_life_days)
        weighted.append((pattern, decay))
    total_decay = sum(decay for _, decay in weighted)
    level = sum(pattern.support_score * decay for pattern, decay in weighted) / total_decay
    current_weight = sum(decay for _, decay in weighted) / len(weighted)
    support_count = sum(len(pattern.supporting_observation_ids) for pattern in relevant)
    evidence_coverage = min(1.0, support_count / 5.0)
    uncertainty = 1.0 - evidence_coverage * current_weight
    return BehavioralState(
        state_id="state_current_friction",
        subject_id=case.subject_id,
        state_type="current_friction",
        level=level,
        supported_by=[pattern.pattern_id for pattern in relevant],
        contradicted_by=sorted(
            {
                observation_id
                for pattern in relevant
                for observation_id in pattern.contradicting_observation_ids
            }
        ),
        as_of=as_of or case.analysis_window.end,
        decay_policy=f"exponential_half_life_days:{half_life_days}",
        current_weight=current_weight,
        uncertainty=uncertainty,
        claim_type="data_inferred",
        score_components={
            "pattern_count": len(relevant),
            "supporting_observation_count": support_count,
            "evidence_coverage_index": evidence_coverage,
            "is_probability": False,
        },
        model_version=STATE_MODEL_VERSION,
        calibration_status="expert_prior_not_validated",
    )


def derive_abandonment_tendency(
    case: BehavioralCase,
    patterns: list[BehavioralPattern],
    *,
    as_of: str | None = None,
    half_life_days: float = 90.0,
    minimum_span_days: float = 14.0,
    minimum_sources: int = 2,
) -> BehavioralTendency | None:
    relevant = [item for item in patterns if item.pattern_type == "repeated_abandonment"]
    if not relevant:
        return None
    observation_by_id = {item.observation_id: item for item in case.observations}
    supporting = [
        observation_by_id[observation_id]
        for pattern in relevant
        for observation_id in pattern.supporting_observation_ids
        if observation_id in observation_by_id
    ]
    if len(supporting) < 3:
        return None
    times = sorted(_parse_time(item.observed_at) for item in supporting)
    span_days = (times[-1] - times[0]).total_seconds() / 86400.0
    source_count = len({item.source_id for item in supporting})
    if span_days < minimum_span_days or source_count < minimum_sources:
        return None

    decision_time = _parse_time(as_of or case.analysis_window.end)
    weighted = []
    for pattern in relevant:
        age_days = (decision_time - _parse_time(pattern.window_end)).total_seconds() / 86400.0
        if age_days < 0:
            raise ValueError("Pattern cannot occur after tendency decision time.")
        decay = temporal_decay(age_days=age_days, half_life_days=half_life_days)
        weighted.append((pattern, decay))
    total_decay = sum(decay for _, decay in weighted)
    level = sum(pattern.support_score * decay for pattern, decay in weighted) / total_decay
    current_weight = sum(decay for _, decay in weighted) / len(weighted)
    coverage = min(1.0, len(supporting) / 6.0) * min(1.0, span_days / 30.0) * min(1.0, source_count / 2.0)
    uncertainty = 1.0 - coverage * current_weight
    return BehavioralTendency(
        tendency_id="tendency_repeated_abandonment",
        subject_id=case.subject_id,
        tendency_type="repeated_abandonment_tendency",
        level=level,
        supported_by=[pattern.pattern_id for pattern in relevant],
        contradicted_by=sorted(
            {
                observation_id
                for pattern in relevant
                for observation_id in pattern.contradicting_observation_ids
            }
        ),
        as_of=as_of or case.analysis_window.end,
        decay_policy=f"exponential_half_life_days:{half_life_days}",
        current_weight=current_weight,
        uncertainty=uncertainty,
        is_trait_proxy=False,
        claim_type="data_inferred",
        score_components={
            "supporting_observation_count": len(supporting),
            "span_days": span_days,
            "source_count": source_count,
            "evidence_coverage_index": coverage,
            "is_probability": False,
        },
        model_version=TENDENCY_MODEL_VERSION,
        calibration_status="expert_prior_not_validated",
    )


def _parse_time(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))
