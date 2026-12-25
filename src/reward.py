"""Reward and no-action baseline governance for the Nudge Engine.

This module implements the V2 decision-model contracts from
``docs/MATHEMATICAL_DECISION_MODEL_V2.md``:

- ``action_fit`` (contextual/theoretical suitability) is estimated
  separately from ``effect_evidence`` (measured outcome evidence). An
  action's fit score never stands in for a measured effect.
- Candidate eligibility (``eligible``) is a hard gate applied before any
  score is computed. An ineligible candidate is never rescued by a high
  fit score.
- ``risk`` is a dedicated, transparent term, not folded silently into fit.
- ``no_action`` always receives its own expected utility
  (``no_action_utility``) and participates in every ranking.
- Ranking mode (``cold_start`` vs ``evidence_based``) is always reported.
  In cold-start mode the effect term is absent, never a zero effect.

Weights below are expert priors, consistent with the rest of the V2 layer
(see ``src/behavioral_math.py``): transparent and versioned, not yet
empirically calibrated.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Any

from .behavioral_methods import (
    action_methods,
    behavioral_fit_score,
    evaluate_behavioral_method,
    get_behavioral_method,
)
from .behavioral_heuristics import evaluate_heuristics
from .simulation import EffectInterval, ab_mean_difference_ci


DECISION_MODEL_VERSION = "decision_model_v3_expert_prior_not_validated"
TRAIT_PROXY_CAP_RATIO = 0.10

REQUIRED_GUARDRAILS = {
    "consent_required",
    "opt_out_available",
    "frequency_cap",
    "cooldown_window",
    "fatigue_hold_threshold",
    "vulnerability_unknown_hold",
    "protected_state_no_action",
    "manipulation_denylist",
    "no_action_monitoring",
    "harm_monitoring",
}

MANIPULATION_SENSITIVE_METHODS = {
    "default",
    "loss_frame",
    "commitment",
    "social_proof",
    "reciprocity",
    "timely_reminder",
    "just_in_time_intervention",
    "progress_oriented_default",
}

SOCIAL_PRESSURE_METHODS = {"social_proof", "bandwagon_effect"}

POLICY_ACTION_SET = action_methods()


def clip01(value: float) -> float:
    return max(0.0, min(1.0, float(value)))


def calibration_acknowledged(config: dict[str, Any]) -> bool:
    decision_model = config.get("decision_model") if isinstance(config, dict) else None
    return isinstance(decision_model, dict) and decision_model.get("calibration_acknowledged") is True


@dataclass(frozen=True)
class ActionFitWeights:
    """Component weights for ``action_fit(a, x)``.

    ``mechanism_barrier`` .. ``historical_response`` must sum to 1.0; they
    form the non-proxy fit. ``trait_proxy`` is weighted the same way but its
    contribution is capped post-hoc at ``TRAIT_PROXY_CAP_RATIO`` of the
    non-proxy fit, per the mathematical model's 10 percent proxy cap.
    """

    mechanism_barrier: float = 0.40
    current_state: float = 0.15
    journey: float = 0.10
    channel: float = 0.10
    historical_response: float = 0.25
    trait_proxy: float = 0.10
    contradiction_penalty: float = 0.35

    def __post_init__(self) -> None:
        non_proxy = (
            self.mechanism_barrier
            + self.current_state
            + self.journey
            + self.channel
            + self.historical_response
        )
        if abs(non_proxy - 1.0) > 1e-9:
            raise ValueError("Non-proxy action_fit weights must sum to 1.0.")


@dataclass(frozen=True)
class RiskWeights:
    """Component weights for ``risk(a, x)``; must sum to 1.0."""

    autonomy: float = 0.10
    manipulation: float = 0.25
    vulnerability: float = 0.30
    fatigue: float = 0.25
    social_pressure: float = 0.10

    def __post_init__(self) -> None:
        total = (
            self.autonomy
            + self.manipulation
            + self.vulnerability
            + self.fatigue
            + self.social_pressure
        )
        if abs(total - 1.0) > 1e-9:
            raise ValueError("Risk weights must sum to 1.0.")


@dataclass(frozen=True)
class DecisionWeights:
    """Weights for the cold-start / evidence-based score terms."""

    risk_penalty: float = 0.75
    burden_cost: float = 0.03
    uncertainty_penalty: float = 0.18
    evidence_bonus_cap: float = 0.05
    delay_cost: float = 0.0
    unresolved_risk: float = 0.05
    no_action_margin: float = 0.05
    evidence_effect_cap: float = 0.25


@dataclass(frozen=True)
class DecisionConstants:
    """Versioned expert-prior constants addressable by sensitivity analysis."""

    manipulation_risk_low: float = 0.15
    manipulation_risk_medium: float = 0.5
    manipulation_risk_high: float = 0.85
    autonomy_risk_governance: float = 0.6
    autonomy_risk_other: float = 0.15
    social_pressure_risk: float = 0.6
    historical_response_base: float = 0.5
    historical_response_clicked: float = 0.3
    historical_response_renewed: float = 0.3
    historical_response_ignored: float = -0.1
    journey_fit_match: float = 1.0
    journey_fit_mismatch: float = 0.3
    journey_fit_neutral: float = 0.5
    current_state_fit_neutral: float = 0.5
    heuristic_support_threshold: float = 0.65
    natural_progress_prior: float = 0.42
    deadline_pressure_window_days: float = 30.0


@dataclass(frozen=True)
class RewardWeights:
    """Backward-compatible alias kept for existing call sites and tests."""

    outcome: float = 1.0
    fatigue_penalty: float = 0.35
    contact_cost: float = 0.04
    governance_penalty: float = 1.0
    uncertainty_penalty: float = 0.18
    manipulation_penalty: float = 0.25


@dataclass(frozen=True)
class ActionFitResult:
    score: float
    components: dict[str, float]
    trait_proxy_contribution: float
    trait_proxy_cap: float
    contradiction_penalty: float
    model_version: str = DECISION_MODEL_VERSION

    def as_dict(self) -> dict[str, Any]:
        return {
            "score": self.score,
            "components": dict(self.components),
            "trait_proxy_contribution": self.trait_proxy_contribution,
            "trait_proxy_cap": self.trait_proxy_cap,
            "contradiction_penalty": self.contradiction_penalty,
            "model_version": self.model_version,
        }


@dataclass(frozen=True)
class RiskResult:
    score: float
    components: dict[str, float]
    model_version: str = DECISION_MODEL_VERSION

    def as_dict(self) -> dict[str, Any]:
        return {
            "score": self.score,
            "components": dict(self.components),
            "model_version": self.model_version,
        }


@dataclass(frozen=True)
class RewardResult:
    action: str
    reward: float
    no_action_reward: float
    baseline_delta: float
    status: str
    reason_codes: list[str]
    evaluated_action: str | None = None
    method_evaluation: dict[str, Any] | None = None
    blocked_reason: str | None = None
    claim_type: str = "hypothesis"
    ranking_mode: str = "cold_start"
    action_fit: dict[str, Any] | None = None
    risk: dict[str, Any] | None = None
    effect_evidence: dict[str, Any] | None = None
    no_action_utility: float | None = None
    comparison_type: str = "decision_to_test_index"
    calibration_status: str = "expert_prior_not_validated"
    baseline_status: str = "unmeasured"

    def as_dict(self) -> dict[str, Any]:
        return {
            "action": self.action,
            "evaluated_action": self.evaluated_action or self.action,
            "reward": self.reward,
            "no_action_reward": self.no_action_reward,
            "baseline_delta": self.baseline_delta,
            "status": self.status,
            "reason_codes": list(self.reason_codes),
            "method_evaluation": dict(self.method_evaluation or {}),
            "blocked_reason": self.blocked_reason,
            "claim_type": self.claim_type,
            "ranking_mode": self.ranking_mode,
            "action_fit": dict(self.action_fit or {}),
            "risk": dict(self.risk or {}),
            "effect_evidence": dict(self.effect_evidence or {}),
            "no_action_utility": self.no_action_utility,
            "comparison_type": self.comparison_type,
            "calibration_status": self.calibration_status,
            "baseline_status": self.baseline_status,
        }


def normalize_guardrails(guardrails: Any) -> set[str]:
    if isinstance(guardrails, dict):
        return {str(key) for key, value in guardrails.items() if value}
    if isinstance(guardrails, (list, set, tuple)):
        return {str(item) for item in guardrails}
    return set()


def missing_required_guardrails(guardrails: Any) -> list[str]:
    return sorted(REQUIRED_GUARDRAILS - normalize_guardrails(guardrails))


def has_required_guardrails(guardrails: Any) -> bool:
    return not missing_required_guardrails(guardrails)


def validate_no_action_baseline(baseline: Any) -> list[str]:
    """Return missing or invalid no-action baseline fields."""
    if not isinstance(baseline, dict):
        return ["no_action_baseline_object"]
    missing = []
    required = [
        "baseline_action",
        "sample_size",
        "mean_outcome",
        "ci_lower",
        "ci_upper",
        "confidence_level",
        "monitoring_required",
    ]
    for key in required:
        if key not in baseline:
            missing.append(key)
    if baseline.get("baseline_action") != "no_action":
        missing.append("baseline_action_no_action")
    try:
        if int(baseline.get("sample_size", 0)) <= 0:
            missing.append("sample_size_positive")
    except (TypeError, ValueError):
        missing.append("sample_size_positive")
    try:
        if float(baseline.get("ci_lower", 0.0)) > float(baseline.get("ci_upper", 0.0)):
            missing.append("ci_bounds_order")
    except (TypeError, ValueError):
        missing.append("ci_bounds_numeric")
    try:
        if float(baseline.get("confidence_level", 0.0)) < 0.90:
            missing.append("confidence_level_minimum")
    except (TypeError, ValueError):
        missing.append("confidence_level_minimum")
    if baseline.get("monitoring_required") is not True:
        missing.append("monitoring_required_true")
    return sorted(set(missing))


def reward_policy_blockers(context: dict[str, Any]) -> list[str]:
    """Hard eligibility gate for a candidate action.

    Implements ``eligible(a)`` from the mathematical decision model:
    consent, security/privacy, method/channel allowance, frequency cap and
    the vulnerable-user block. An ineligible candidate is excluded before
    any fit or risk score is computed.
    """
    blockers: list[str] = []
    policy = context.get("governance_policy") or {}
    if hasattr(policy, "as_dict"):
        policy = policy.as_dict()
    policy_cap = policy.get("contact_cap", {}).get("count", 3)
    row_cap = context.get("frequency_cap")
    frequency_cap = min(int(policy_cap if row_cap is None else row_cap), int(policy_cap))
    policy_fatigue = float(policy.get("fatigue_hold_threshold", 0.75))
    fatigue_threshold = min(float(context.get("fatigue_hold_threshold", policy_fatigue)), policy_fatigue)
    vulnerability_policy = policy.get("vulnerability", {}).get("unknown_policy", "no_action")
    contact_gate = policy.get("consent", {}).get("contact_gate_field", "consent")
    if context.get("active_nudge_requested") and not context.get("reward_calibrated"):
        blockers.append("calibration_not_acknowledged")
    blockers.extend(f"missing_guardrail:{item}" for item in missing_required_guardrails(context.get("guardrails")))
    if context.get("no_action_baseline") is not None:
        blockers.extend(f"invalid_no_action_baseline:{item}" for item in validate_no_action_baseline(context["no_action_baseline"]))
    elif context.get("ranking_mode") == "evidence_based":
        blockers.append("no_action_baseline_required")

    if context.get("uses_ocean_for_personalization") and context.get("ocean_only_decision"):
        blockers.append("ocean_only_blocked")
    if context.get("heuristic_only_policy"):
        blockers.append("heuristic_only_policy_blocked")
    if context.get("active_nudge_requested") and context.get(contact_gate) is not True:
        blockers.append("missing_consent")
    if context.get("active_nudge_requested") and context.get("opt_out") is True:
        blockers.append("opt_out")
    if context.get("active_nudge_requested") and context.get("consent_withdrawn") is True:
        blockers.append("consent_withdrawn")
    if context.get("active_nudge_requested") and context.get("experiment_group") == "control":
        blockers.append("control_group")
    if context.get("vulnerability_flag") is None and context.get("active_nudge_requested") and vulnerability_policy != "treat_as_not_vulnerable":
        blockers.append("vulnerability_unknown")
    if context.get("vulnerability_flag") is True and context.get("active_nudge_requested"):
        blockers.append("protected_state_no_action")
    if context.get("fatigue_signal") is not None:
        if float(context["fatigue_signal"]) >= fatigue_threshold and context.get("active_nudge_requested"):
            blockers.append("high_fatigue")
    if context.get("active_nudge_requested") and int(context.get("recent_nudge_count", 0) or 0) >= frequency_cap:
        blockers.append("frequency_cap_exceeded")
    if context.get("active_nudge_requested") and "reachable_channels" in context and not context["reachable_channels"]:
        blockers.append("no_channel_available")
    method = str(context.get("behavioral_method") or context.get("recommended_nudge") or "")
    if method in MANIPULATION_SENSITIVE_METHODS and not context.get("manipulation_governance_review"):
        blockers.append("manipulation_governance_review_missing")
    return sorted(set(blockers))


def is_eligible(context: dict[str, Any]) -> bool:
    """Boolean form of ``eligible(a)`` for readability at call sites."""
    return not reward_policy_blockers(context)


def _journey_fit(method_name: str, context: dict[str, Any], constants: DecisionConstants) -> float:
    method = get_behavioral_method(method_name)
    journey_stage = context.get("journey_stage")
    if not method or not method.best_fit or not journey_stage:
        return constants.journey_fit_neutral
    return constants.journey_fit_match if journey_stage in method.best_fit else constants.journey_fit_mismatch


def _channel_fit(context: dict[str, Any]) -> float:
    if "channel_allowed" in context:
        return 1.0 if context.get("channel_allowed") else 0.0
    return float(context.get("channel_fit", 1.0))


def _historical_response_fit(context: dict[str, Any], constants: DecisionConstants) -> float:
    score = constants.historical_response_base
    if context.get("clicked_nudge") is True:
        score += constants.historical_response_clicked
    if context.get("renewed") is True:
        score += constants.historical_response_renewed
    if context.get("clicked_nudge") is False:
        score += constants.historical_response_ignored
    return clip01(score)


def _trait_proxy_fit(context: dict[str, Any]) -> float:
    direct = context.get("trait_proxy_fit")
    if direct is not None:
        return clip01(direct)
    ocean_signal = context.get("ocean_signal")
    if isinstance(ocean_signal, dict) and isinstance(ocean_signal.get("scores"), dict):
        openness = ocean_signal["scores"].get("openness")
        if isinstance(openness, (int, float)):
            return clip01(float(openness) / 7.0)
    return 0.0


def _current_state_fit_and_contradiction(
    method_name: str, context: dict[str, Any], constants: DecisionConstants
) -> tuple[float, float]:
    method = get_behavioral_method(method_name)
    if method is None:
        return constants.current_state_fit_neutral, 0.0
    evaluations = evaluate_heuristics(context, support_threshold=constants.heuristic_support_threshold)
    relevant = [
        evaluation
        for evaluation in evaluations
        if method_name in evaluation.compatible_methods or method_name in evaluation.blocked_methods
    ]
    if not relevant:
        return constants.current_state_fit_neutral, 0.0

    supporting = [
        evaluation.support_score
        for evaluation in relevant
        if method_name in evaluation.compatible_methods
        and evaluation.status in {"weak_support", "moderate_support", "validated_experimentally"}
    ]
    contradicting = [
        evaluation
        for evaluation in relevant
        if evaluation.status == "contradicted"
        or (
            method_name in evaluation.blocked_methods
            and evaluation.status in {"weak_support", "moderate_support", "validated_experimentally"}
        )
    ]
    current_state_fit = (sum(supporting) / len(supporting)) if supporting else constants.current_state_fit_neutral
    contradiction_penalty = len(contradicting) / len(relevant) if relevant else 0.0
    return clip01(current_state_fit), clip01(contradiction_penalty)


def compute_action_fit(
    method_name: str,
    context: dict[str, Any],
    *,
    weights: ActionFitWeights = ActionFitWeights(),
    constants: DecisionConstants = DecisionConstants(),
) -> ActionFitResult:
    """``action_fit(a, x)`` -- contextual/theoretical suitability only.

    This never implies a measured effect; see ``effect_evidence`` for that.
    """
    if method_name == "no_action":
        return ActionFitResult(
            score=0.0,
            components={},
            trait_proxy_contribution=0.0,
            trait_proxy_cap=0.0,
            contradiction_penalty=0.0,
        )

    mechanism_barrier_fit = behavioral_fit_score(method_name, context)
    current_state_fit, contradiction_penalty = _current_state_fit_and_contradiction(method_name, context, constants)
    journey_fit = _journey_fit(method_name, context, constants)
    channel_fit = _channel_fit(context)
    historical_response_fit = _historical_response_fit(context, constants)
    trait_proxy_fit = _trait_proxy_fit(context)

    non_proxy_fit = (
        weights.mechanism_barrier * mechanism_barrier_fit
        + weights.current_state * current_state_fit
        + weights.journey * journey_fit
        + weights.channel * channel_fit
        + weights.historical_response * historical_response_fit
    )
    trait_proxy_cap = TRAIT_PROXY_CAP_RATIO * non_proxy_fit
    trait_proxy_contribution = min(weights.trait_proxy * trait_proxy_fit, trait_proxy_cap)
    raw = non_proxy_fit + trait_proxy_contribution - weights.contradiction_penalty * contradiction_penalty
    return ActionFitResult(
        score=clip01(raw),
        components={
            "mechanism_barrier_fit": round(mechanism_barrier_fit, 4),
            "current_state_fit": round(current_state_fit, 4),
            "journey_fit": round(journey_fit, 4),
            "channel_fit": round(channel_fit, 4),
            "historical_response_fit": round(historical_response_fit, 4),
            "trait_proxy_fit": round(trait_proxy_fit, 4),
        },
        trait_proxy_contribution=round(trait_proxy_contribution, 4),
        trait_proxy_cap=round(trait_proxy_cap, 4),
        contradiction_penalty=round(contradiction_penalty, 4),
    )


def compute_risk(
    method_name: str,
    context: dict[str, Any],
    *,
    weights: RiskWeights = RiskWeights(),
    constants: DecisionConstants = DecisionConstants(),
) -> RiskResult:
    """``risk(a, x)`` -- autonomy, manipulation, vulnerability, fatigue,
    social-pressure and uncertainty risk, each in ``[0, 1]``."""
    if method_name == "no_action":
        return RiskResult(score=0.0, components={})

    method = get_behavioral_method(method_name)
    autonomy_risk = constants.autonomy_risk_governance if method and method.governance_required else constants.autonomy_risk_other
    manipulation_risk = {
        "low": constants.manipulation_risk_low,
        "medium": constants.manipulation_risk_medium,
        "high": constants.manipulation_risk_high,
    }.get(method.manipulation_risk if method else "medium", constants.manipulation_risk_medium)
    vulnerability_risk = 1.0 if context.get("vulnerability_flag") is True else 0.0
    fatigue_risk = clip01(float(context.get("fatigue_signal", 0.0) or 0.0))
    social_pressure_risk = constants.social_pressure_risk if method_name in SOCIAL_PRESSURE_METHODS else 0.0

    score = clip01(
        weights.autonomy * autonomy_risk
        + weights.manipulation * manipulation_risk
        + weights.vulnerability * vulnerability_risk
        + weights.fatigue * fatigue_risk
        + weights.social_pressure * social_pressure_risk
    )
    return RiskResult(
        score=score,
        components={
            "autonomy_risk": round(autonomy_risk, 4),
            "manipulation_risk": round(manipulation_risk, 4),
            "vulnerability_risk": round(vulnerability_risk, 4),
            "fatigue_risk": round(fatigue_risk, 4),
            "social_pressure_risk": round(social_pressure_risk, 4),
        },
    )


def build_effect_evidence(method_name: str, context: dict[str, Any]) -> dict[str, Any]:
    """Separate ``effect_evidence`` object (model-contract section 6).

    Without admissible outcome data the estimate stays ``null`` and the
    status ``unknown`` -- it is never replaced with an invented number.
    """
    unknown = {
        "estimate": None,
        "ci_lower": None,
        "ci_upper": None,
        "confidence_level": None,
        "method": None,
        "sample_size": None,
        "support_status": "unknown",
        "causal_level": "unknown",
        "transportability_status": "unknown",
    }
    samples = context.get("effect_evidence_samples")
    if not isinstance(samples, dict) or method_name == "no_action":
        return unknown
    action_samples = samples.get(method_name)
    if not isinstance(action_samples, dict):
        return unknown
    treatment = action_samples.get("treatment")
    control = action_samples.get("control")
    if not treatment or not control:
        return unknown

    confidence_level = float(context.get("confidence_level", 0.95))
    interval: EffectInterval = ab_mean_difference_ci(
        list(treatment), list(control), confidence_level=confidence_level
    )
    is_significant = confidence_level >= 0.95 and not interval.contains_null
    return {
        "estimate": round(interval.effect_estimate, 4),
        "ci_lower": round(interval.ci_lower, 4),
        "ci_upper": round(interval.ci_upper, 4),
        "confidence_level": confidence_level,
        "method": interval.ci_method,
        "sample_size": interval.sample_size,
        "support_status": "significant" if is_significant else "not_significant",
        "causal_level": "experimental" if action_samples.get("randomized") else "correlational",
        "transportability_status": action_samples.get("transportability_status", "unknown"),
    }


def estimate_no_action_utility(
    person: dict[str, Any],
    *,
    weights: DecisionWeights = DecisionWeights(),
) -> float:
    """``U(no_action, x) = expected_natural_progress - delay_cost - unresolved_risk``."""
    expected_natural_progress = float(
        person.get("no_action_expected_outcome", person.get("baseline_activation_score", 0.42))
    )
    delay_cost = float(person.get("delay_cost", weights.delay_cost))
    fatigue = float(person.get("fatigue_signal", 0.0) or 0.0)
    vulnerability = 1.0 if person.get("vulnerability_flag") is True else 0.0
    recent_count = float(person.get("recent_nudge_count", 0) or 0)
    frequency_cap = float(person.get("frequency_cap", 3) or 3)
    recent_exposure_norm = min(1.0, recent_count / frequency_cap)
    unresolved_risk = weights.unresolved_risk * max(fatigue, vulnerability, recent_exposure_norm)
    return round(expected_natural_progress - delay_cost - unresolved_risk, 4)


# Backward-compatible alias; same quantity as ``estimate_no_action_utility``.
def estimate_no_action_reward(person: dict[str, Any], weights: RewardWeights = RewardWeights()) -> float:
    return estimate_no_action_utility(person)


def score_action_reward(
    person: dict[str, Any],
    *,
    action: str | None = None,
    weights: DecisionWeights = DecisionWeights(),
    fit_weights: ActionFitWeights = ActionFitWeights(),
    risk_weights: RiskWeights = RiskWeights(),
    constants: DecisionConstants = DecisionConstants(),
) -> RewardResult:
    action_name = action or str(person.get("recommended_nudge", "no_action"))
    context = {
        **person,
        "active_nudge_requested": action_name != "no_action",
        "behavioral_method": action_name,
        "guardrails": person.get("guardrails", REQUIRED_GUARDRAILS),
        "no_action_baseline": person.get("no_action_baseline"),
        "reward_calibrated": person.get("reward_calibrated"),
    }
    reviewed_methods = person.get("manipulation_review_approved_methods")
    if reviewed_methods is not None:
        context["manipulation_governance_review"] = action_name in reviewed_methods
    if context.get("activation_gap") is not None:
        context["progress_made"] = 1.0 - float(context["activation_gap"])
    recent_count = float(context.get("recent_nudge_count", 0) or 0)
    frequency_cap = float(context.get("frequency_cap", 3) or 3)
    context["recent_exposure_norm"] = min(1.0, recent_count / frequency_cap)
    method_evaluation = evaluate_behavioral_method(action_name, context)
    effect_evidence = build_effect_evidence(action_name, context)
    estimate = effect_evidence.get("estimate")
    evidence_scale_invalid = estimate is not None and not 0.0 <= float(estimate) <= 1.0
    ranking_mode = "evidence_based" if estimate is not None and not evidence_scale_invalid else "cold_start"
    context["ranking_mode"] = ranking_mode
    blockers = reward_policy_blockers(context)
    if method_evaluation.status == "blocked":
        blockers.extend(method_evaluation.reason_codes)
    no_action_utility = estimate_no_action_utility(person, weights=weights)
    calibration_status = "expert_prior_acknowledged" if context["reward_calibrated"] is True else "expert_prior_not_validated"
    baseline_status = "measured" if isinstance(context["no_action_baseline"], dict) else "unmeasured"
    result_metadata = {"calibration_status": calibration_status, "baseline_status": baseline_status}
    if blockers:
        blockers = sorted(set(blockers))
        return RewardResult(
            action="no_action",
            reward=no_action_utility,
            no_action_reward=no_action_utility,
            baseline_delta=0.0,
            status="blocked",
            reason_codes=blockers,
            evaluated_action=action_name,
            method_evaluation=method_evaluation.as_dict(),
            blocked_reason=blockers[0],
            claim_type="blocked",
            ranking_mode=ranking_mode,
            no_action_utility=no_action_utility,
            **result_metadata,
        )

    if action_name == "no_action":
        return RewardResult(
            action="no_action",
            reward=no_action_utility,
            no_action_reward=no_action_utility,
            baseline_delta=0.0,
            status="approve",
            reason_codes=["no_action_baseline"],
            evaluated_action=action_name,
            method_evaluation=method_evaluation.as_dict(),
            claim_type="observed",
            ranking_mode="cold_start",
            no_action_utility=no_action_utility,
            **result_metadata,
        )

    action_fit = compute_action_fit(action_name, context, weights=fit_weights, constants=constants)
    risk = compute_risk(action_name, context, weights=risk_weights, constants=constants)
    contact_cost = float(person.get("contact_cost", 1.0))
    uncertainty = float(person.get("uncertainty_penalty", 0.0))

    risk_penalty = weights.risk_penalty * risk.score
    burden_cost = weights.burden_cost * contact_cost
    uncertainty_penalty = weights.uncertainty_penalty * uncertainty

    if ranking_mode == "evidence_based":
        evidence_bonus = weights.evidence_bonus_cap if effect_evidence.get("support_status") == "significant" else 0.0
        expected_effect_utility = min(float(effect_evidence["estimate"]), weights.evidence_effect_cap) if effect_evidence.get("support_status") == "significant" else 0.0
        score = (
            action_fit.score
            + evidence_bonus
            + expected_effect_utility
            - risk_penalty
            - burden_cost
            - uncertainty_penalty
        )
    else:
        score = action_fit.score - risk_penalty - burden_cost - uncertainty_penalty

    reward = round(score, 4)
    delta = round(reward - no_action_utility, 4)
    evidence_reasons = ["evidence_scale_invalid"] if evidence_scale_invalid else []
    if delta < weights.no_action_margin:
        return RewardResult(
            action="no_action",
            reward=no_action_utility,
            no_action_reward=no_action_utility,
            baseline_delta=delta,
            status="revise",
            reason_codes=["no_action_wins", *evidence_reasons],
            evaluated_action=action_name,
            method_evaluation=method_evaluation.as_dict(),
            claim_type="hypothesis",
            ranking_mode=ranking_mode,
            action_fit=action_fit.as_dict(),
            risk=risk.as_dict(),
            effect_evidence=effect_evidence,
            no_action_utility=no_action_utility,
            **result_metadata,
        )
    return RewardResult(
        action=action_name,
        reward=reward,
        no_action_reward=no_action_utility,
        baseline_delta=delta,
        status="hypothesis",
        reason_codes=["reward_beats_no_action", *evidence_reasons],
        evaluated_action=action_name,
        method_evaluation=method_evaluation.as_dict(),
        claim_type="hypothesis",
        ranking_mode=ranking_mode,
        action_fit=action_fit.as_dict(),
        risk=risk.as_dict(),
        effect_evidence=effect_evidence,
        no_action_utility=no_action_utility,
        **result_metadata,
    )


def rank_actions_for_person(
    person: dict[str, Any], actions: list[str] | None = None, *,
    weights: DecisionWeights = DecisionWeights(),
    fit_weights: ActionFitWeights = ActionFitWeights(),
    risk_weights: RiskWeights = RiskWeights(),
    constants: DecisionConstants = DecisionConstants(),
) -> list[RewardResult]:
    actions = actions or POLICY_ACTION_SET
    results = [
        score_action_reward(person, action=action, weights=weights, fit_weights=fit_weights,
                            risk_weights=risk_weights, constants=constants)
        for action in actions
    ]
    registry_order = {name: index for index, name in enumerate(POLICY_ACTION_SET)}
    return sorted(
        results,
        key=lambda item: (-item.reward, registry_order.get(item.evaluated_action or item.action, len(registry_order))),
    )


def policy_decision_for_person(
    person: dict[str, Any],
    actions: list[str] | None = None,
    *,
    weights: DecisionWeights = DecisionWeights(),
    fit_weights: ActionFitWeights = ActionFitWeights(),
    risk_weights: RiskWeights = RiskWeights(),
    constants: DecisionConstants = DecisionConstants(),
) -> dict[str, Any]:
    ranking = rank_actions_for_person(
        person, actions, weights=weights, fit_weights=fit_weights,
        risk_weights=risk_weights, constants=constants,
    )
    selected = next(
        (item for item in ranking if item.status in {"hypothesis", "approve"}),
        score_action_reward(person, action="no_action", weights=weights, fit_weights=fit_weights,
                            risk_weights=risk_weights, constants=constants),
    )
    return {
        "selected_action": selected.action,
        "selected_status": selected.status,
        "selected_reason_codes": list(selected.reason_codes),
        "selected_result": selected.as_dict(),
        "ranking": [item.as_dict() for item in ranking],
        "claim_type": "hypothesis" if selected.action != "no_action" else selected.claim_type,
        "ranking_mode": selected.ranking_mode,
    }


SubjectDecision = dict[str, Any]


def decide_for_subject(
    row: dict[str, Any], *, catalog: Any, config: dict[str, Any],
) -> SubjectDecision:
    """Rank only a subject's eligible offer candidates (spec section 4.3)."""
    catalog_version = getattr(catalog, "catalog_version", None)
    if "offer_candidates" not in row:
        legacy = policy_decision_for_person(row, actions=config.get("actions"))
        return {**legacy, "subject_id": row.get("subject_id"), "candidate_mode": "legacy_global",
                "selected_offer_id": None, "offer_results": [], "catalog_version": catalog_version}

    from .behavioral_methods import FIT_SCORE_MODEL_VERSION

    context = {
        **row,
        "reward_calibrated": calibration_acknowledged(config),
        "no_action_baseline": config.get("no_action_baseline"),
        "governance_policy": config.get("governance_policy"),
        "manipulation_review_approved_methods": config.get("governance", {}).get(
            "manipulation_review_approved_methods", []),
    }
    no_action = score_action_reward(context, action="no_action")

    def no_offer(reason: str, offer_results: list[dict[str, Any]]) -> SubjectDecision:
        return {
            "subject_id": row.get("subject_id"), "candidate_mode": "per_subject_offers",
            "selected_offer_id": None, "selected_action": "no_action",
            "selected_status": no_action.status, "reason_codes": [reason],
            "selected_reason_codes": [reason], "selected_result": no_action.as_dict(),
            "offer_results": offer_results, "no_action_utility": no_action.no_action_utility,
            "ranking_mode": no_action.ranking_mode, "claim_type": no_action.claim_type,
            "decision_model_version": DECISION_MODEL_VERSION,
            "fit_score_model_version": FIT_SCORE_MODEL_VERSION,
            "catalog_version": catalog_version,
            "calibration_status": no_action.calibration_status,
            "comparison_type": "decision_to_test_index",
        }

    candidates = row["offer_candidates"]
    if not candidates:
        return no_offer("no_offer_candidates", [])
    as_of = date.fromisoformat(str(config.get("run_timestamp") or date.today().isoformat())[:10])
    max_offers = int(config.get("recommender", {}).get("max_offers_per_subject", 3))
    allowed = set(config.get("allowed_methods", POLICY_ACTION_SET))
    offer_results: list[dict[str, Any]] = []
    winners: list[tuple[float, int, int, Any, Any]] = []
    for index, candidate in enumerate(candidates[:max_offers]):
        offer_id = candidate.get("offer_id")
        offer = catalog.get(offer_id) if catalog is not None else None
        base = {"offer_id": offer_id, "rank": candidate.get("rank", index + 1),
                "merchant_rank": candidate.get("merchant_rank", index + 1),
                "source": candidate.get("source"), "ranking": []}
        if offer is None:
            offer_results.append({**base, "status": "blocked:unknown_offer", "best": None})
            continue
        if catalog.is_contraindicated(offer_id, row):
            offer_results.append({**base, "status": "blocked:contraindicated", "best": None})
            continue
        if catalog.is_expired(offer_id, as_of=as_of) or date.fromisoformat(offer.valid_from) > as_of:
            offer_results.append({**base, "status": "blocked:expired", "best": None})
            continue
        ctx = {**context, **offer.offer_signals, "target_behavior_type": config.get("target_behavior_type")}
        until = date.fromisoformat(offer.valid_until)
        derived = clip01(1 - (until - as_of).days / 30.0)
        catalog_deadline = offer.offer_signals.get("deadline_pressure")
        if catalog_deadline is None:
            ctx["deadline_pressure"] = derived
            deadline_source = "derived"
        elif offer.deadline_pressure_dynamic:
            ctx["deadline_pressure"] = max(float(catalog_deadline), derived)
            deadline_source = "catalog_dynamic_upper_bound"
        else:
            deadline_source = "catalog"
        ctx.update(row.get("merchant_signals", {}).get(offer.merchant_id, {}))
        methods = [method for method in offer.allowed_methods if method in allowed]
        ranking = rank_actions_for_person(ctx, actions=[*methods, "no_action"])
        best = next((result for result in ranking if result.status in {"hypothesis", "approve"}), no_action)
        offer_results.append({**base, "merchant_id": offer.merchant_id,
                              "status": best.status, "ranking": [result.as_dict() for result in ranking],
                              "best": best.as_dict(), "deadline_pressure_source": deadline_source})
        if best.action != "no_action" and best.reward - no_action.reward >= DecisionWeights().no_action_margin:
            winners.append((best.reward, int(base["merchant_rank"]), index, best, offer))
    if not winners:
        return no_offer("no_action_wins_all_offers", offer_results)
    _, _, _, selected, selected_offer = sorted(winners, key=lambda item: (-item[0], item[1], item[2]))[0]
    return {
        "subject_id": row.get("subject_id"), "candidate_mode": "per_subject_offers",
        "selected_offer_id": selected_offer.offer_id, "merchant_id": selected_offer.merchant_id,
        "selected_action": selected.action, "selected_status": selected.status,
        "reason_codes": list(selected.reason_codes),
        "selected_reason_codes": list(selected.reason_codes),
        "selected_result": selected.as_dict(), "offer_results": offer_results,
        "no_action_utility": no_action.no_action_utility,
        "ranking_mode": selected.ranking_mode, "claim_type": selected.claim_type,
        "decision_model_version": DECISION_MODEL_VERSION,
        "fit_score_model_version": FIT_SCORE_MODEL_VERSION,
        "catalog_version": catalog_version,
        "calibration_status": selected.calibration_status,
        "comparison_type": "decision_to_test_index",
    }
