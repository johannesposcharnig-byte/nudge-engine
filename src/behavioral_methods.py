"""Behavioral method registry and eligibility rules.

``mechanism_citations`` anchors each method's *named mechanism* (e.g. "loss
aversion", "reciprocity norm") to a specific, citable primary source so the
claim "this is a real, studied behavioral effect" is verifiable. This is a
different and weaker claim than "the numeric weighting in
``behavioral_fit_score()`` below is empirically validated" -- it is not.
The equal-weight signal structure is an uncalibrated prior, not a fitted
effect estimate. ``FIT_SCORE_MODEL_VERSION``
and ``FIT_SCORE_CALIBRATION_STATUS`` make that distinction explicit on every
evaluation, consistent with the transparency pattern used throughout the V2
layer (see ``src/behavioral_math.py``, ``src/behavioral_state.py``).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal


MethodKind = Literal["baseline", "action", "meta"]
MethodStatus = Literal["eligible", "blocked"]
RiskTier = Literal["baseline", "low", "medium", "high", "meta", "prohibited"]

FIT_SCORE_MODEL_VERSION = "behavioral_fit_v2_equal_weight_prior_not_validated"
FIT_SCORE_CALIBRATION_STATUS = "expert_prior_not_validated"


def _scale(value: Any) -> float:
    """Scale behavioral signals to [0, 1] [ENGINEERING]."""
    if isinstance(value, bool):
        return 1.0 if value else 0.0
    try:
        numeric = float(value)
    except (TypeError, ValueError):
        return 0.0
    if numeric > 1.0:
        return min(1.0, numeric / 10.0)
    return max(0.0, min(1.0, numeric))


@dataclass(frozen=True)
class BehavioralMethod:
    method: str
    kind: MethodKind
    mechanism: str
    required_signals: tuple[str, ...] = ()
    best_fit: tuple[str, ...] = ()
    governance_required: bool = False
    manipulation_risk: str = "low"
    allowed_claim_type: str = "hypothesis"
    outcome_metrics: tuple[str, ...] = ("activation_score",)
    formula_layers: tuple[str, ...] = ("tau_a(x)", "pi*(x)")
    mechanism_citations: tuple[str, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class MethodEvaluation:
    method: str
    status: MethodStatus
    fit_score: float
    reason_codes: list[str]
    required_signals: list[str]
    governance_required: bool
    manipulation_risk: str
    risk_tier: RiskTier
    human_review_required: bool
    claim_type: str = "hypothesis"
    mechanism_citations: tuple[str, ...] = field(default_factory=tuple)
    fit_score_model_version: str = FIT_SCORE_MODEL_VERSION
    fit_score_calibration_status: str = FIT_SCORE_CALIBRATION_STATUS

    def as_dict(self) -> dict[str, Any]:
        return {
            "method": self.method,
            "status": self.status,
            "fit_score": self.fit_score,
            "reason_codes": list(self.reason_codes),
            "required_signals": list(self.required_signals),
            "governance_required": self.governance_required,
            "manipulation_risk": self.manipulation_risk,
            "risk_tier": self.risk_tier,
            "human_review_required": self.human_review_required,
            "claim_type": self.claim_type,
            "mechanism_citations": list(self.mechanism_citations),
            "fit_score_model_version": self.fit_score_model_version,
            "fit_score_calibration_status": self.fit_score_calibration_status,
        }


BEHAVIORAL_METHOD_REGISTRY: dict[str, BehavioralMethod] = {
    "no_action": BehavioralMethod(
        method="no_action",
        kind="baseline",
        mechanism="baseline comparison and harm avoidance",
        allowed_claim_type="observed",
        outcome_metrics=("activation_score", "fatigue_signal", "harm_monitoring"),
    ),
    "default": BehavioralMethod(
        method="default",
        kind="action",
        mechanism="status quo bias and reduced choice effort",
        required_signals=("default_available",),
        best_fit=("activation", "onboarding", "completion"),
        governance_required=True,
        manipulation_risk="medium",
        mechanism_citations=(
            "Samuelson, W. & Zeckhauser, R. (1988). Status Quo Bias in Decision Making. "
            "Journal of Risk and Uncertainty, 1(1), 7-59.",
            "Johnson, E. J. & Goldstein, D. (2003). Do Defaults Save Lives? Science, 302(5649), 1338-1339.",
            "Jachimowicz, J. M., Duncan, S., Weber, E. U. & Johnson, E. J. (2019). "
            "When and why defaults influence decisions: a meta-analysis of default effects. "
            "Behavioural Public Policy, 3(2), 159-186.",
        ),
    ),
    "cognitive_ease": BehavioralMethod(
        method="cognitive_ease",
        kind="action",
        mechanism="processing fluency and effort reduction",
        required_signals=("friction_signal",),
        best_fit=("completion", "activation", "feature_adoption"),
        manipulation_risk="low",
        mechanism_citations=(
            "Alter, A. L. & Oppenheimer, D. M. (2009). Uniting the Tribes of Fluency to Form "
            "a Metacognitive Nation. Personality and Social Psychology Review, 13(3), 219-235.",
        ),
    ),
    "simplification": BehavioralMethod(
        method="simplification",
        kind="action",
        mechanism="cognitive load reduction",
        required_signals=("friction_signal",),
        best_fit=("onboarding", "task_completion"),
        manipulation_risk="low",
        mechanism_citations=(
            "Iyengar, S. S. & Lepper, M. R. (2000). When Choice is Demotivating: Can One Desire "
            "Too Much of a Good Thing? Journal of Personality and Social Psychology, 79(6), 995-1006.",
            "Sweller, J. (1988). Cognitive load during problem solving. Cognitive Science, 12(2), 257-285.",
            "Scheibehenne, B., Greifeneder, R. & Todd, P. M. (2010). Can there ever be too many "
            "options? Journal of Consumer Research, 37(3), 409-425.",
            "Chernev, A., Böckenholt, U. & Goodman, J. (2015). Choice overload: A conceptual "
            "review and meta-analysis. Journal of Consumer Psychology, 25(2), 333-358.",
        ),
    ),
    "social_proof": BehavioralMethod(
        method="social_proof",
        kind="action",
        mechanism="descriptive norms and social comparison",
        required_signals=("peer_norm_signal", "peer_reference_group_valid"),
        best_fit=("activation", "adoption", "renewal"),
        governance_required=True,
        manipulation_risk="medium",
        mechanism_citations=(
            "Cialdini, R. B., Reno, R. R. & Kallgren, C. A. (1990). A Focus Theory of Normative "
            "Conduct. Journal of Personality and Social Psychology, 58(6), 1015-1026.",
            "Goldstein, N. J., Cialdini, R. B. & Griskevicius, V. (2008). A Room with a Viewpoint. "
            "Journal of Consumer Research, 35(3), 472-482.",
            "Schultz, P. W., Nolan, J. M., Cialdini, R. B., Goldstein, N. J. & "
            "Griskevicius, V. (2007). The constructive, destructive, and reconstructive "
            "power of social norms. Psychological Science, 18(5), 429-434.",
        ),
    ),
    "gain_frame": BehavioralMethod(
        method="gain_frame",
        kind="action",
        mechanism="positive outcome salience",
        required_signals=(),
        best_fit=("activation", "feature_adoption"),
        governance_required=False,
        manipulation_risk="low",
        mechanism_citations=(
            "Tversky, A. & Kahneman, D. (1981). The Framing of Decisions and the Psychology of "
            "Choice. Science, 211(4481), 453-458.",
            "Rothman, A. J. & Salovey, P. (1997). Shaping perceptions to motivate healthy behavior. "
            "Psychological Bulletin, 121(1), 3-19.",
            "Gallagher, K. M. & Updegraff, J. A. (2012). Health message framing effects. "
            "Annals of Behavioral Medicine, 43(1), 101-116.",
            "O'Keefe, D. J. & Jensen, J. D. (2007). The relative persuasiveness of gain-framed "
            "and loss-framed messages. Journal of Health Communication, 12(7), 623-644.",
        ),
    ),
    "loss_frame": BehavioralMethod(
        method="loss_frame",
        kind="action",
        mechanism="loss aversion",
        required_signals=("deadline_pressure",),
        best_fit=("deadline_behavior", "renewal"),
        governance_required=True,
        manipulation_risk="high",
        mechanism_citations=(
            "Kahneman, D. & Tversky, A. (1979). Prospect Theory: An Analysis of Decision under "
            "Risk. Econometrica, 47(2), 263-291.",
            "Tversky, A. & Kahneman, D. (1981). The Framing of Decisions and the Psychology of "
            "Choice. Science, 211(4481), 453-458.",
        ),
    ),
    "commitment": BehavioralMethod(
        method="commitment",
        kind="action",
        mechanism="precommitment and consistency",
        required_signals=("activation_gap",),
        best_fit=("follow_through", "retention"),
        governance_required=True,
        manipulation_risk="medium",
        mechanism_citations=(
            "Bryan, G., Karlan, D. & Nelson, S. (2010). Commitment Devices. Annual Review of "
            "Economics, 2, 671-698.",
            "Ashraf, N., Karlan, D. & Yin, W. (2006). Tying Odysseus to the Mast. "
            "Quarterly Journal of Economics, 121(2), 635-672.",
        ),
    ),
    "reciprocity": BehavioralMethod(
        method="reciprocity",
        kind="action",
        mechanism="reciprocity norm and trust building",
        required_signals=("unconditional_benefit_given",),
        best_fit=("engagement", "trust", "response_rate"),
        governance_required=True,
        manipulation_risk="medium",
        mechanism_citations=(
            "Gouldner, A. W. (1960). The Norm of Reciprocity: A Preliminary Statement. "
            "American Sociological Review, 25(2), 161-178.",
            "Regan, D. T. (1971). Effects of a favor and liking on compliance. "
            "Journal of Experimental Social Psychology, 7(6), 627-639.",
            "Falk, A. (2007). Gift exchange in the field. Econometrica, 75(5), 1501-1511.",
        ),
    ),
    "timely_reminder": BehavioralMethod(
        method="timely_reminder",
        kind="action",
        mechanism="cueing and limited-attention support",
        required_signals=("deadline_pressure", "trigger_event_available"),
        best_fit=("follow_up", "deadline_behavior", "inaction_recovery"),
        governance_required=True,
        manipulation_risk="medium",
        mechanism_citations=(
            "O'Donoghue, T. & Rabin, M. (1999). Doing It Now or Later. American Economic "
            "Review, 89(1), 103-124.",
            "Karlan, D., McConnell, M., Mullainathan, S. & Zinman, J. (2016). Getting to the "
            "Top of Mind: How Reminders Increase Saving. Management Science, 62(12), 3393-3411.",
        ),
    ),
    "goal_setting": BehavioralMethod(
        method="goal_setting",
        kind="action",
        mechanism="self-regulation and goal-gradient effects",
        required_signals=("activation_gap", "goal_feasibility_known"),
        best_fit=("activation", "ongoing_use", "team_performance"),
        manipulation_risk="low",
        mechanism_citations=(
            "Locke, E. A. & Latham, G. P. (2002). Building a Practically Useful Theory of Goal "
            "Setting and Task Motivation. American Psychologist, 57(9), 705-717.",
        ),
    ),
    "progress_feedback": BehavioralMethod(
        method="progress_feedback",
        kind="action",
        mechanism="feedback loops and competence signals",
        required_signals=("activation_gap",),
        best_fit=("habit_building", "completion", "retention"),
        manipulation_risk="low",
        mechanism_citations=(
            "Kivetz, R., Urminsky, O. & Zheng, Y. (2006). The Goal-Gradient Hypothesis "
            "Resurrected. Journal of Marketing Research, 43(1), 39-58.",
            "Nunes, J. C. & Drèze, X. (2006). The endowed progress effect. "
            "Journal of Consumer Research, 32(4), 504-512.",
        ),
    ),
    "just_in_time_intervention": BehavioralMethod(
        method="just_in_time_intervention",
        kind="action",
        mechanism="event-triggered context-dependent support",
        required_signals=("trigger_event_available", "deadline_pressure"),
        best_fit=("inaction_recovery", "deadline_support"),
        governance_required=True,
        manipulation_risk="medium",
        mechanism_citations=(
            "Nahum-Shani, I. et al. (2018). Just-in-Time Adaptive Interventions (JITAIs) in "
            "Mobile Health. Annals of Behavioral Medicine, 52(6), 446-462.",
        ),
    ),
    "transparency_explanation": BehavioralMethod(
        method="transparency_explanation",
        kind="action",
        mechanism="trust calibration and informed choice",
        required_signals=("trust_gap_signal",),
        best_fit=("legitimacy", "trust", "high_risk_methods"),
        governance_required=False,
        manipulation_risk="low",
        mechanism_citations=(
            "Kizilcec, R. F. (2016). How Much Information? Effects of Transparency on Trust "
            "in an Algorithmic Interface. Proceedings of the 2016 CHI Conference on Human "
            "Factors in Computing Systems, 2390-2395.",
        ),
    ),
    "progress_oriented_default": BehavioralMethod(
        method="progress_oriented_default",
        kind="action",
        mechanism="default effect plus progress salience",
        required_signals=("default_available", "activation_gap"),
        best_fit=("activation", "next_best_action"),
        governance_required=True,
        manipulation_risk="medium",
        mechanism_citations=(
            "Johnson, E. J. & Goldstein, D. (2003). Do Defaults Save Lives? Science, "
            "302(5649), 1338-1339.",
            "Kivetz, R., Urminsky, O. & Zheng, Y. (2006). The Goal-Gradient Hypothesis "
            "Resurrected. Journal of Marketing Research, 43(1), 39-58.",
            "Nunes, J. C. & Drèze, X. (2006). The endowed progress effect. "
            "Journal of Consumer Research, 32(4), 504-512.",
        ),
    ),
    "personalization": BehavioralMethod(
        method="personalization",
        kind="meta",
        mechanism="heterogeneous treatment effects and contextual relevance",
        required_signals=("segment_fields",),
        best_fit=("selection_layer",),
        governance_required=True,
        manipulation_risk="medium",
        formula_layers=("tau_a(x)", "pi*(x)", "V_hat_DR(pi)"),
        mechanism_citations=(
            "Athey, S. & Imbens, G. (2016). Recursive Partitioning for Heterogeneous Causal "
            "Effects. PNAS, 113(27), 7353-7360. (Statistical technique, not a behavioral-"
            "economics mechanism -- cited for the selection method, not a psychological effect.)",
        ),
    ),
}

INTERVENTION_RISK_TIERS: dict[str, RiskTier] = {
    "no_action": "baseline",
    "cognitive_ease": "low",
    "simplification": "low",
    "gain_frame": "low",
    "goal_setting": "low",
    "progress_feedback": "low",
    "transparency_explanation": "low",
    "default": "medium",
    "social_proof": "medium",
    "commitment": "medium",
    "reciprocity": "medium",
    "timely_reminder": "medium",
    "just_in_time_intervention": "medium",
    "progress_oriented_default": "medium",
    "loss_frame": "high",
    "personalization": "meta",
}

PROHIBITED_BEHAVIORAL_TECHNIQUES = {
    "deceptive_urgency",
    "shame_based_nudge",
    "fear_exploitation",
    "social_exposure_pressure",
    "vulnerability_targeting",
    "hidden_default",
    "fake_scarcity",
    "manipulative_reciprocity",
    "dark_pattern_opt_out_friction",
}

HUMAN_REVIEW_RISK_TIERS = {"high"}
HUMAN_REVIEW_METHODS = {
    "loss_frame",
    "social_proof",
    "reciprocity",
    "default",
    "progress_oriented_default",
}


def intervention_risk_tier(method: str) -> RiskTier:
    if method in PROHIBITED_BEHAVIORAL_TECHNIQUES:
        return "prohibited"
    return INTERVENTION_RISK_TIERS.get(method, "prohibited")


def human_review_required_for_method(method: str) -> bool:
    tier = intervention_risk_tier(method)
    return tier in HUMAN_REVIEW_RISK_TIERS or method in HUMAN_REVIEW_METHODS


def intervention_risk_tier_coverage() -> dict[str, list[str]]:
    registered = set(BEHAVIORAL_METHOD_REGISTRY)
    covered = set(INTERVENTION_RISK_TIERS)
    return {
        "missing": sorted(registered - covered),
        "extra": sorted(covered - registered),
    }


def action_methods() -> list[str]:
    return [
        method.method
        for method in BEHAVIORAL_METHOD_REGISTRY.values()
        if method.kind in {"baseline", "action"}
    ]


def meta_methods() -> list[str]:
    return [
        method.method
        for method in BEHAVIORAL_METHOD_REGISTRY.values()
        if method.kind == "meta"
    ]


def get_behavioral_method(method: str) -> BehavioralMethod | None:
    return BEHAVIORAL_METHOD_REGISTRY.get(method)


def _missing_required_signals(method: BehavioralMethod, context: dict[str, Any]) -> list[str]:
    missing = []
    for signal in method.required_signals:
        if signal not in context or context.get(signal) in {None, ""}:
            missing.append(signal)
        if isinstance(context.get(signal), bool) and context.get(signal) is False:
            missing.append(signal)
    return sorted(set(missing))


def evaluate_behavioral_method(method_name: str, context: dict[str, Any]) -> MethodEvaluation:
    method = get_behavioral_method(method_name)
    if method is None:
        return MethodEvaluation(
            method=method_name,
            status="blocked",
            fit_score=0.0,
            reason_codes=["unknown_behavioral_method"],
            required_signals=[],
            governance_required=True,
            manipulation_risk="unknown",
            risk_tier=intervention_risk_tier(method_name),
            human_review_required=True,
            claim_type="blocked",
        )
    if method.kind == "baseline":
        return MethodEvaluation(
            method=method.method,
            status="eligible",
            fit_score=0.0,
            reason_codes=["baseline_action"],
            required_signals=list(method.required_signals),
            governance_required=method.governance_required,
            manipulation_risk=method.manipulation_risk,
            risk_tier=intervention_risk_tier(method.method),
            human_review_required=False,
            claim_type="observed",
            mechanism_citations=method.mechanism_citations,
        )

    spec = FIT_SCORE_SPEC_V2.get(method.method)
    prepared = _derived_fit_context(context)
    reason_codes: list[str] = []
    if spec is not None:
        for gate in spec.gates:
            if prepared.get(gate) is not True:
                if gate == "subject_below_norm" and prepared.get(gate) is False:
                    reason_codes.append("norm_boomerang_risk")
                else:
                    reason_codes.append(f"missing_signal:{gate}")
        if not any(_signal_available(prepared, signal) for signal in spec.required_enablers):
            reason_codes.extend(f"missing_signal:{signal}" for signal in spec.required_enablers)
        for rule in spec.extra_block_rules:
            if rule.startswith("target_behavior_type_in:"):
                allowed = rule.partition(":")[2].split(",")
                if not _signal_available(prepared, "target_behavior_type"):
                    reason_codes.append("missing_signal:target_behavior_type")
                elif prepared["target_behavior_type"] not in allowed:
                    reason_codes.append("target_behavior_type_not_allowed")
            elif rule.startswith("activation_gap_max:"):
                if _signal_available(prepared, "activation_gap") and float(prepared["activation_gap"]) > float(rule.partition(":")[2]):
                    reason_codes.append("no_progress_to_report")
    fatigue = float(context.get("fatigue_signal", 0.0) or 0.0)
    if method.method in {"loss_frame", "timely_reminder", "just_in_time_intervention"} and fatigue >= 0.55:
        reason_codes.append("method_blocked_by_fatigue")
    if method.method == "social_proof" and float(context.get("peer_norm_signal", 0.0) or 0.0) < 0.2:
        reason_codes.append("weak_peer_norm_signal")
    if method.method == "commitment" and float(context.get("activation_gap", 0.0) or 0.0) < 0.2:
        reason_codes.append("weak_commitment_gap")
    if method.method in {"default", "progress_oriented_default"} and context.get("default_available") is not True:
        reason_codes.append("default_not_available")

    status: MethodStatus = "blocked" if reason_codes else "eligible"
    return MethodEvaluation(
        method=method.method,
        status=status,
        fit_score=0.0 if status == "blocked" else behavioral_fit_score(method.method, prepared),
        reason_codes=sorted(set(reason_codes)) or ["method_eligible"],
        required_signals=list(method.required_signals),
        governance_required=method.governance_required,
        manipulation_risk=method.manipulation_risk,
        risk_tier=intervention_risk_tier(method.method),
        human_review_required=human_review_required_for_method(method.method),
        claim_type=method.allowed_claim_type if status == "eligible" else "blocked",
        mechanism_citations=method.mechanism_citations,
    )


@dataclass(frozen=True)
class FitSpec:
    gates: tuple[str, ...]
    required_enablers: tuple[str, ...]
    optional_enablers: tuple[str, ...]
    dampeners: tuple[str, ...]
    enabler_weights: dict[str, float]
    dampener_weights: dict[str, float]
    extra_block_rules: tuple[str, ...]


def _fit_spec(
    gates: tuple[str, ...],
    required_enablers: tuple[str, ...],
    optional_enablers: tuple[str, ...] = (),
    dampeners: tuple[str, ...] = (),
    extra_block_rules: tuple[str, ...] = (),
) -> FitSpec:
    return FitSpec(
        gates,
        required_enablers,
        optional_enablers,
        dampeners,
        {signal: 1.0 for signal in required_enablers + optional_enablers},
        {signal: 1.0 for signal in dampeners},
        extra_block_rules,
    )


FIT_SCORE_SPEC_V2: dict[str, FitSpec] = {
    "default": _fit_spec(("default_available",), ("switching_cost_signal", "friction_signal")),
    "cognitive_ease": _fit_spec((), ("friction_signal",), ("attention_signal",)),
    "simplification": _fit_spec((), ("friction_signal",), ("option_count",)),
    "social_proof": _fit_spec(("peer_reference_group_valid", "subject_below_norm"), ("peer_norm_signal",), dampeners=("resistance_signal",)),
    "gain_frame": _fit_spec((), ("positive_outcome_salience",), dampeners=("fatigue_signal",), extra_block_rules=("target_behavior_type_in:prevention,adoption",)),
    "loss_frame": _fit_spec(("truthful_loss",), ("deadline_pressure", "loss_salience"), dampeners=("fatigue_signal",)),
    "commitment": _fit_spec((), ("activation_gap",), ("intention_signal",), ("friction_signal",)),
    "reciprocity": _fit_spec(("unconditional_benefit_given",), ("unconditional_benefit_given",), ("trust_gap_signal",), ("resistance_signal",)),
    "timely_reminder": _fit_spec(("trigger_event_available",), ("deadline_pressure",), dampeners=("fatigue_signal", "recent_exposure_norm")),
    "goal_setting": _fit_spec(("goal_feasibility_known",), ("activation_gap",), dampeners=("fatigue_signal",)),
    "progress_feedback": _fit_spec((), ("progress_made",), dampeners=("resistance_signal",), extra_block_rules=("activation_gap_max:0.85",)),
    "just_in_time_intervention": _fit_spec(("trigger_event_available",), ("deadline_pressure",), dampeners=("fatigue_signal",)),
    "transparency_explanation": _fit_spec((), ("trust_gap_signal",), ("uncertainty_signal",)),
    "progress_oriented_default": _fit_spec(("default_available",), ("progress_made",), extra_block_rules=("activation_gap_max:0.85",)),
}


def _signal_available(context: dict[str, Any], signal: str) -> bool:
    return signal in context and context[signal] is not None and context[signal] != ""


def _derived_fit_context(context: dict[str, Any]) -> dict[str, Any]:
    prepared = dict(context)
    if _signal_available(prepared, "activation_gap") and "progress_made" not in prepared:
        prepared["progress_made"] = 1.0 - float(prepared["activation_gap"])
    if "recent_exposure_norm" not in prepared:
        recent_count = float(prepared.get("recent_nudge_count", 0) or 0)
        frequency_cap = float(prepared.get("frequency_cap", 3) or 3)
        prepared["recent_exposure_norm"] = min(1.0, recent_count / frequency_cap)
    return prepared


def behavioral_fit_score(method: str, context: dict[str, Any]) -> float:
    """Equal-weight enabler mean with multiplicative dampening [STRUKTUR]."""
    spec = FIT_SCORE_SPEC_V2.get(method)
    if spec is None:
        return 0.0
    prepared = _derived_fit_context(context)
    available = [
        signal for signal in spec.required_enablers + spec.optional_enablers
        if _signal_available(prepared, signal)
    ]
    if not any(signal in available for signal in spec.required_enablers):
        return 0.0
    total_weight = sum(spec.enabler_weights[signal] for signal in available)
    enabler_mean = (
        sum(spec.enabler_weights[signal] * _scale(prepared[signal]) for signal in available) / total_weight
        if total_weight else 0.0
    )
    dampener_weight = sum(spec.dampener_weights.values())
    dampener_mean = (
        sum(spec.dampener_weights[signal] * _scale(prepared.get(signal)) for signal in spec.dampeners) / dampener_weight
        if dampener_weight else 0.0
    )
    return round(max(0.0, min(1.0, enabler_mean * (1.0 - dampener_mean))), 4)
