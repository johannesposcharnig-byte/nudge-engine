"""Versioned domain objects for individual behavioral decisions.

The V2 objects are intentionally independent from the V1 runtime. They encode
invariants at the boundary before model-backed agents are introduced.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime
import math
import re
from typing import Any

from .pii_vault import EMAIL_PATTERN, IDENTITY_FIELD_NAMES, PHONE_PATTERN, PII_FIELD_NAMES


SCHEMA_VERSION = "behavioral_case.v1"

TARGET_BEHAVIOR_STATUSES = {"confirmed", "suggested", "clarification_required"}
CLAIM_TYPES = {
    "observed",
    "data_inferred",
    "behavioral_hypothesis",
    "unknown",
    "contradicted",
    "blocked",
}
HYPOTHESIS_STATUSES = {
    "testable",
    "not_testable_yet",
    "supported_descriptively",
    "supported_correlationally",
    "contradicted",
    "blocked",
    "validated_experimentally",
}
DECISION_STATES_V2 = {
    "not_started",
    "data_required",
    "security_blocked",
    "privacy_hold",
    "data_invalid",
    "hypothesis_only",
    "strategy_candidate",
    "experiment_required",
    "human_review_required",
    "approved_for_test",
    "rejected",
}
PRE_POST_TREATMENT = {"pre", "treatment", "post", "unknown"}
VALIDATION_STATUSES = {"draft", "revise", "approved", "deprecated", "blocked"}
EVIDENCE_LEVELS = {"low", "medium", "high", "experimentally_validated"}
RISK_TIERS = {"low", "medium", "high", "prohibited"}
GOVERNANCE_STATUSES = {"approved", "review_required", "hold", "rejected"}
EFFECT_STATUSES = {
    "unknown",
    "descriptive",
    "correlational",
    "predictive",
    "quasi_causal",
    "experimental",
    "replicated",
}
VARIANT_DECISIONS = {"approve_for_test", "revise", "hold", "reject"}
CONSENT_STATUSES = {"granted", "denied", "unknown", "not_required"}
IDENTITY_STATUSES = {"active", "deleted", "expired", "unknown"}
CHANNELS = {"email", "in_app", "push", "sms", "chat", "call_guide", "customer_success_task"}

_PROFILE_LABEL_PATTERN = re.compile(r"^Profile [A-Z0-9_-]{2,32}$")
_PHONE_SCAN_KEYS = {"value", "copy", "statement", "summary", "text", "excerpt"}
_PII_KEYS = {item.lower() for item in PII_FIELD_NAMES | IDENTITY_FIELD_NAMES}


def _require_text(value: str, field_name: str) -> None:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field_name} must be a non-empty string.")


def _require_allowed(value: str, allowed: set[str], field_name: str) -> None:
    if value not in allowed:
        raise ValueError(f"{field_name} must be one of {sorted(allowed)}.")


def _require_unit_interval(value: float, field_name: str) -> None:
    _require_number(value, field_name)
    if not 0.0 <= float(value) <= 1.0:
        raise ValueError(f"{field_name} must be between 0.0 and 1.0.")


def _require_number(value: float, field_name: str) -> None:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(float(value)):
        raise ValueError(f"{field_name} must be a finite number.")


def _parse_timestamp(value: str, field_name: str) -> datetime:
    _require_text(value, field_name)
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(f"{field_name} must be an ISO-8601 timestamp.") from exc
    if parsed.tzinfo is None:
        raise ValueError(f"{field_name} must include a timezone.")
    return parsed


def _looks_like_timestamp(value: str) -> bool:
    try:
        datetime.fromisoformat(value.replace("Z", "+00:00"))
        return True
    except ValueError:
        return False


def _assert_pii_safe(value: Any, *, key: str = "root") -> None:
    """Reject direct identity and common PII before objects reach agents."""

    if isinstance(value, dict):
        for child_key, child_value in value.items():
            normalized = str(child_key).strip().lower()
            if normalized in _PII_KEYS:
                raise ValueError(f"Direct identity field is forbidden in BehavioralCase: {child_key}")
            _assert_pii_safe(child_value, key=normalized)
        return
    if isinstance(value, (list, tuple)):
        for item in value:
            _assert_pii_safe(item, key=key)
        return
    if not isinstance(value, str):
        return
    if EMAIL_PATTERN.search(value):
        raise ValueError(f"Email-like PII is forbidden in BehavioralCase field: {key}")
    if key in _PHONE_SCAN_KEYS and PHONE_PATTERN.search(value) and not _looks_like_timestamp(value):
        raise ValueError(f"Phone-like PII is forbidden in BehavioralCase field: {key}")


def _ensure_unique(values: list[str], field_name: str) -> None:
    if len(values) != len(set(values)):
        raise ValueError(f"{field_name} values must be unique.")


@dataclass(frozen=True)
class AnalysisWindow:
    start: str
    end: str
    timezone: str

    def __post_init__(self) -> None:
        start = _parse_timestamp(self.start, "analysis_window.start")
        end = _parse_timestamp(self.end, "analysis_window.end")
        _require_text(self.timezone, "analysis_window.timezone")
        if start > end:
            raise ValueError("analysis_window.start must not be after analysis_window.end.")


@dataclass(frozen=True)
class EffectEvidence:
    status: str = "unknown"
    estimate: float | None = None
    ci_lower: float | None = None
    ci_upper: float | None = None
    confidence_level: float | None = None
    method: str | None = None
    sample_size: int | None = None
    support_status: str = "unknown"
    causal_level: str = "unknown"
    transportability_status: str = "unknown"

    def __post_init__(self) -> None:
        _require_allowed(self.status, EFFECT_STATUSES, "effect_evidence.status")
        ci_values = (self.ci_lower, self.ci_upper, self.confidence_level)
        if any(value is not None for value in ci_values) and not all(value is not None for value in ci_values):
            raise ValueError("CI lower, upper and confidence level must be provided together.")
        if self.ci_lower is not None and self.ci_upper is not None:
            if self.estimate is None:
                raise ValueError("A confidence interval requires an effect estimate.")
            _require_number(self.ci_lower, "effect_evidence.ci_lower")
            _require_number(self.ci_upper, "effect_evidence.ci_upper")
            if self.ci_lower > self.ci_upper:
                raise ValueError("effect_evidence.ci_lower must not exceed ci_upper.")
            _require_unit_interval(self.confidence_level, "effect_evidence.confidence_level")
        if self.estimate is not None:
            _require_number(self.estimate, "effect_evidence.estimate")
        if self.sample_size is not None and (
            isinstance(self.sample_size, bool) or not isinstance(self.sample_size, int) or self.sample_size < 0
        ):
            raise ValueError("effect_evidence.sample_size must be a non-negative integer.")
        if self.status == "unknown" and self.estimate is not None:
            raise ValueError("Unknown effect evidence cannot contain an effect estimate.")
        if self.status in {"experimental", "replicated"} and self.estimate is None:
            raise ValueError("Experimental effect evidence requires an effect estimate.")
        if self.status in {"experimental", "replicated"}:
            if not all(value is not None for value in ci_values):
                raise ValueError("Experimental effect evidence requires a complete confidence interval.")
            if not self.method or not self.method.strip():
                raise ValueError("Experimental effect evidence requires a method.")
            if self.sample_size is None or self.sample_size <= 0:
                raise ValueError("Experimental effect evidence requires a positive sample size.")


@dataclass(frozen=True)
class BehavioralObservation:
    observation_id: str
    subject_id: str
    source_id: str
    source_type: str
    observed_at: str
    ingested_at: str
    event_type: str
    value: Any
    source_confidence: float
    validation_status: str
    evidence_level: str
    provenance_hash: str
    pre_or_post_treatment: str = "unknown"
    unit: str | None = None
    journey_step: str | None = None
    content_excerpt_ref: str | None = None

    def __post_init__(self) -> None:
        for name in ("observation_id", "subject_id", "source_id", "source_type", "event_type", "provenance_hash"):
            _require_text(getattr(self, name), name)
        observed_at = _parse_timestamp(self.observed_at, "observation.observed_at")
        ingested_at = _parse_timestamp(self.ingested_at, "observation.ingested_at")
        if observed_at > ingested_at:
            raise ValueError("observation.observed_at must not be after ingested_at.")
        _require_unit_interval(self.source_confidence, "observation.source_confidence")
        _require_allowed(self.validation_status, VALIDATION_STATUSES, "observation.validation_status")
        _require_allowed(self.evidence_level, EVIDENCE_LEVELS, "observation.evidence_level")
        _require_allowed(self.pre_or_post_treatment, PRE_POST_TREATMENT, "observation.pre_or_post_treatment")


@dataclass(frozen=True)
class BehavioralPattern:
    pattern_id: str
    subject_id: str
    pattern_type: str
    statement: str
    supporting_observation_ids: list[str]
    contradicting_observation_ids: list[str]
    window_start: str
    window_end: str
    frequency: float
    intensity: float | None
    recency: float
    consistency: float
    source_diversity: float
    support_score: float
    evidence_status: str
    alternative_data_explanations: list[str] = field(default_factory=list)
    claim_type: str = "data_inferred"
    score_components: dict[str, Any] = field(default_factory=dict)
    model_version: str = "unversioned"
    calibration_status: str = "not_calibrated"

    def __post_init__(self) -> None:
        for name in ("pattern_id", "subject_id", "pattern_type", "statement", "evidence_status"):
            _require_text(getattr(self, name), name)
        window_start = _parse_timestamp(self.window_start, "pattern.window_start")
        window_end = _parse_timestamp(self.window_end, "pattern.window_end")
        if window_start > window_end:
            raise ValueError("pattern.window_start must not be after window_end.")
        for name in ("recency", "consistency", "source_diversity", "support_score"):
            _require_unit_interval(getattr(self, name), f"pattern.{name}")
        if self.intensity is not None:
            _require_unit_interval(self.intensity, "pattern.intensity")
        _require_number(self.frequency, "pattern.frequency")
        if self.frequency < 0:
            raise ValueError("pattern.frequency must be non-negative.")
        _require_allowed(self.claim_type, CLAIM_TYPES, "pattern.claim_type")


@dataclass(frozen=True)
class BehavioralState:
    state_id: str
    subject_id: str
    state_type: str
    level: float
    supported_by: list[str]
    contradicted_by: list[str]
    as_of: str
    decay_policy: str
    current_weight: float
    uncertainty: float
    claim_type: str = "data_inferred"
    score_components: dict[str, Any] = field(default_factory=dict)
    model_version: str = "unversioned"
    calibration_status: str = "not_calibrated"

    def __post_init__(self) -> None:
        for name in ("state_id", "subject_id", "state_type", "decay_policy"):
            _require_text(getattr(self, name), name)
        _parse_timestamp(self.as_of, "state.as_of")
        for name in ("level", "current_weight", "uncertainty"):
            _require_unit_interval(getattr(self, name), f"state.{name}")
        _require_allowed(self.claim_type, CLAIM_TYPES, "state.claim_type")


@dataclass(frozen=True)
class BehavioralTendency:
    tendency_id: str
    subject_id: str
    tendency_type: str
    level: float
    supported_by: list[str]
    contradicted_by: list[str]
    as_of: str
    decay_policy: str
    current_weight: float
    uncertainty: float
    is_trait_proxy: bool = False
    claim_type: str = "behavioral_hypothesis"
    score_components: dict[str, Any] = field(default_factory=dict)
    model_version: str = "unversioned"
    calibration_status: str = "not_calibrated"

    def __post_init__(self) -> None:
        for name in ("tendency_id", "subject_id", "tendency_type", "decay_policy"):
            _require_text(getattr(self, name), name)
        _parse_timestamp(self.as_of, "tendency.as_of")
        for name in ("level", "current_weight", "uncertainty"):
            _require_unit_interval(getattr(self, name), f"tendency.{name}")
        _require_allowed(self.claim_type, CLAIM_TYPES, "tendency.claim_type")


@dataclass(frozen=True)
class BehavioralHypothesis:
    hypothesis_id: str
    subject_id: str
    statement: str
    category: str
    mece_group: str
    claim_type: str
    status: str
    supporting_evidence: list[str]
    counterevidence: list[str]
    alternative_hypothesis_ids: list[str]
    required_data: list[str]
    test_method: str
    falsification_condition: str
    decision_impact: str
    confidence_basis: str

    def __post_init__(self) -> None:
        for name in (
            "hypothesis_id",
            "subject_id",
            "statement",
            "category",
            "mece_group",
            "test_method",
            "falsification_condition",
            "decision_impact",
            "confidence_basis",
        ):
            _require_text(getattr(self, name), name)
        _require_allowed(self.claim_type, CLAIM_TYPES, "hypothesis.claim_type")
        _require_allowed(self.status, HYPOTHESIS_STATUSES, "hypothesis.status")


@dataclass(frozen=True)
class StrategyCandidate:
    candidate_id: str
    subject_id: str
    method_id: str
    frame_id: str
    target_behavior: str
    primary_mechanism: str
    eligible: bool
    eligibility_reasons: list[str]
    action_fit: float
    effect_evidence: EffectEvidence
    uncertainty: float
    risk_tier: str
    governance_status: str
    consent_status: str
    trait_proxy_contribution: float
    no_action_comparison: dict[str, Any]
    score_breakdown: dict[str, float]
    experiment_requirement: dict[str, Any]

    def __post_init__(self) -> None:
        for name in ("candidate_id", "subject_id", "method_id", "frame_id", "target_behavior", "primary_mechanism"):
            _require_text(getattr(self, name), name)
        _require_unit_interval(self.action_fit, "candidate.action_fit")
        _require_unit_interval(self.uncertainty, "candidate.uncertainty")
        _require_allowed(self.risk_tier, RISK_TIERS, "candidate.risk_tier")
        _require_allowed(self.governance_status, GOVERNANCE_STATUSES, "candidate.governance_status")
        _require_allowed(self.consent_status, CONSENT_STATUSES, "candidate.consent_status")
        _require_unit_interval(self.trait_proxy_contribution, "candidate.trait_proxy_contribution")
        if self.trait_proxy_contribution > 0.10:
            raise ValueError("candidate.trait_proxy_contribution must be between 0.0 and 0.10.")
        for component, value in self.score_breakdown.items():
            _require_number(value, f"candidate.score_breakdown.{component}")
        if self.risk_tier == "prohibited" and self.eligible:
            raise ValueError("A prohibited candidate cannot be eligible.")
        if self.method_id != "no_action" and self.eligible and self.consent_status != "granted":
            raise ValueError("An active eligible candidate requires granted consent.")


@dataclass(frozen=True)
class ContentVariant:
    variant_id: str
    subject_id: str
    candidate_id: str
    language: str
    channel: str
    brand_profile_version: str
    copy: str
    mechanism_label: str
    frame_label: str
    claim_permissions_used: list[str]
    prohibited_language_check: str
    content_risk_flags: list[str]
    generation_model_version: str

    def __post_init__(self) -> None:
        for name in (
            "variant_id",
            "subject_id",
            "candidate_id",
            "language",
            "channel",
            "brand_profile_version",
            "copy",
            "mechanism_label",
            "frame_label",
            "prohibited_language_check",
            "generation_model_version",
        ):
            _require_text(getattr(self, name), name)
        if self.language not in {"de", "en"}:
            raise ValueError("content_variant.language must be 'de' or 'en'.")
        _require_allowed(self.channel, CHANNELS, "content_variant.channel")


@dataclass(frozen=True)
class VariantDecision:
    subject_id: str
    selected_variant_id: str | None
    ranked_variant_ids: list[str]
    decision: str
    rationale: str
    evidence_used: list[str]
    counterevidence_considered: list[str]
    critic_status: str
    governance_status: str
    human_review_required: bool
    experiment_design_ref: str | None
    unresolved_conflicts: list[str]
    review_model_version: str

    def __post_init__(self) -> None:
        for name in ("subject_id", "rationale", "critic_status", "governance_status", "review_model_version"):
            _require_text(getattr(self, name), name)
        _require_allowed(self.decision, VARIANT_DECISIONS, "variant_decision.decision")
        _require_allowed(self.critic_status, {"approve", "revise", "reject", "hold"}, "critic_status")
        _require_allowed(self.governance_status, {"approve", "revise", "reject", "hold"}, "governance_status")
        _ensure_unique(self.ranked_variant_ids, "ranked_variant_ids")
        if self.decision == "approve_for_test":
            if not self.selected_variant_id:
                raise ValueError("approve_for_test requires selected_variant_id.")
            if self.selected_variant_id not in self.ranked_variant_ids:
                raise ValueError("selected_variant_id must be included in ranked_variant_ids.")
            if self.critic_status != "approve" or self.governance_status != "approve":
                raise ValueError("approve_for_test requires Critic and Governance approval.")
        if self.unresolved_conflicts and self.decision == "approve_for_test":
            raise ValueError("A decision with unresolved conflicts cannot be approved for test.")


@dataclass(frozen=True)
class BehavioralCase:
    case_id: str
    subject_id: str
    profile_label: str
    target_behavior: str
    target_behavior_status: str
    analysis_window: AnalysisWindow
    locale: str
    channel_options: list[str]
    brand_profile_ref: str
    consent_state: dict[str, Any]
    data_provenance: list[dict[str, Any]]
    observations: list[BehavioralObservation]
    patterns: list[BehavioralPattern]
    states: list[BehavioralState]
    tendencies: list[BehavioralTendency]
    hypotheses: list[BehavioralHypothesis]
    strategy_candidates: list[StrategyCandidate]
    content_variants: list[ContentVariant]
    variant_decision: VariantDecision | None
    decision_state: str
    lineage: dict[str, Any]
    schema_version: str = SCHEMA_VERSION

    def __post_init__(self) -> None:
        for name in ("case_id", "subject_id", "profile_label", "target_behavior", "brand_profile_ref"):
            _require_text(getattr(self, name), name)
        if not self.subject_id.startswith("sub_"):
            raise ValueError("BehavioralCase.subject_id must be pseudonymous and start with 'sub_'.")
        if not _PROFILE_LABEL_PATTERN.fullmatch(self.profile_label):
            raise ValueError("profile_label must be a non-identifying label such as 'Profile P-4711'.")
        _require_allowed(self.target_behavior_status, TARGET_BEHAVIOR_STATUSES, "target_behavior_status")
        _require_allowed(self.decision_state, DECISION_STATES_V2, "decision_state")
        if self.locale not in {"de", "en"}:
            raise ValueError("BehavioralCase.locale must be 'de' or 'en'.")
        if not self.channel_options:
            raise ValueError("BehavioralCase.channel_options must not be empty.")
        invalid_channels = sorted(set(self.channel_options) - CHANNELS)
        if invalid_channels:
            raise ValueError(f"Unsupported channel options: {invalid_channels}")
        _ensure_unique(self.channel_options, "channel_options")
        if self.schema_version != SCHEMA_VERSION:
            raise ValueError(f"schema_version must be {SCHEMA_VERSION}.")
        if not self.observations:
            raise ValueError("BehavioralCase requires at least one validated observation.")

        consent_status = self.consent_state.get("status")
        identity_status = self.consent_state.get("identity_status")
        _require_allowed(str(consent_status), CONSENT_STATUSES, "consent_state.status")
        _require_allowed(str(identity_status), IDENTITY_STATUSES, "consent_state.identity_status")
        for required_lineage_field in ("run_id", "schema_hash", "engine_version"):
            _require_text(str(self.lineage.get(required_lineage_field, "")), f"lineage.{required_lineage_field}")

        provenance_by_source: dict[str, str] = {}
        for source in self.data_provenance:
            source_id = str(source.get("source_id", "")).strip()
            validation_status = str(source.get("validation_status", "")).strip()
            _require_text(source_id, "data_provenance.source_id")
            _require_allowed(validation_status, VALIDATION_STATUSES, "data_provenance.validation_status")
            if source_id in provenance_by_source:
                raise ValueError(f"Duplicate data provenance source: {source_id}")
            provenance_by_source[source_id] = validation_status
        blocked_observation_sources = sorted(
            observation.source_id
            for observation in self.observations
            if provenance_by_source.get(observation.source_id) in {"deprecated", "blocked"}
        )
        if blocked_observation_sources:
            raise ValueError(f"Blocked or deprecated sources cannot supply observations: {blocked_observation_sources}")
        missing_provenance = sorted(
            observation.source_id
            for observation in self.observations
            if observation.source_id not in provenance_by_source
        )
        if missing_provenance:
            raise ValueError(f"Every observation source requires provenance: {missing_provenance}")
        blocked_observations = sorted(
            observation.observation_id
            for observation in self.observations
            if observation.validation_status in {"deprecated", "blocked"}
        )
        if blocked_observations:
            raise ValueError(f"Blocked or deprecated observations cannot enter a case: {blocked_observations}")

        child_objects = [
            *self.observations,
            *self.patterns,
            *self.states,
            *self.tendencies,
            *self.hypotheses,
            *self.strategy_candidates,
            *self.content_variants,
        ]
        if self.variant_decision is not None:
            child_objects.append(self.variant_decision)
        mismatches = [type(item).__name__ for item in child_objects if item.subject_id != self.subject_id]
        if mismatches:
            raise ValueError(f"Cross-subject objects are forbidden: {sorted(set(mismatches))}")

        _ensure_unique([item.observation_id for item in self.observations], "observation_id")
        _ensure_unique([item.pattern_id for item in self.patterns], "pattern_id")
        _ensure_unique([item.state_id for item in self.states], "state_id")
        _ensure_unique([item.tendency_id for item in self.tendencies], "tendency_id")
        _ensure_unique([item.hypothesis_id for item in self.hypotheses], "hypothesis_id")
        _ensure_unique([item.candidate_id for item in self.strategy_candidates], "candidate_id")
        _ensure_unique([item.variant_id for item in self.content_variants], "variant_id")

        candidate_ids = {candidate.candidate_id for candidate in self.strategy_candidates}
        no_action_count = sum(candidate.method_id == "no_action" for candidate in self.strategy_candidates)
        if self.strategy_candidates and no_action_count != 1:
            raise ValueError("Every populated strategy ranking must include exactly one no_action candidate.")
        mismatched_targets = sorted(
            candidate.candidate_id
            for candidate in self.strategy_candidates
            if candidate.target_behavior != self.target_behavior
        )
        if mismatched_targets:
            raise ValueError(f"Strategy candidates use a different target behavior: {mismatched_targets}")
        unknown_candidate_ids = sorted(
            variant.candidate_id for variant in self.content_variants if variant.candidate_id not in candidate_ids
        )
        if unknown_candidate_ids:
            raise ValueError(f"Content variants reference unknown candidates: {unknown_candidate_ids}")
        candidates_by_id = {candidate.candidate_id: candidate for candidate in self.strategy_candidates}
        ineligible_variant_candidates = sorted(
            variant.candidate_id
            for variant in self.content_variants
            if not candidates_by_id[variant.candidate_id].eligible
        )
        if ineligible_variant_candidates:
            raise ValueError(f"Content variants reference ineligible candidates: {ineligible_variant_candidates}")
        invalid_variant_channels = sorted(
            variant.channel for variant in self.content_variants if variant.channel not in self.channel_options
        )
        if invalid_variant_channels:
            raise ValueError(f"Content variants use channels outside the case scope: {invalid_variant_channels}")
        invalid_variant_languages = sorted(
            variant.language for variant in self.content_variants if variant.language != self.locale
        )
        if invalid_variant_languages:
            raise ValueError(f"Content variants use a language outside the case locale: {invalid_variant_languages}")

        variant_ids = {variant.variant_id for variant in self.content_variants}
        if self.variant_decision is not None:
            referenced = set(self.variant_decision.ranked_variant_ids)
            if self.variant_decision.selected_variant_id:
                referenced.add(self.variant_decision.selected_variant_id)
            if not referenced.issubset(variant_ids):
                raise ValueError("Variant decision references variants outside this BehavioralCase.")

        if self.target_behavior_status != "confirmed" and self.decision_state in {
            "strategy_candidate",
            "experiment_required",
            "human_review_required",
            "approved_for_test",
        }:
            raise ValueError("Unconfirmed target behavior cannot advance to strategy or test approval.")
        if self.decision_state == "approved_for_test" and consent_status != "granted":
            raise ValueError("approved_for_test requires granted consent.")
        if self.decision_state == "approved_for_test" and identity_status != "active":
            raise ValueError("Only a verified active identity can be approved for test.")

        _assert_pii_safe(asdict(self))
