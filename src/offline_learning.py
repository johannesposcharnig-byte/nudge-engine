"""Governed offline-learning scaffold for calibrating decision weights.

Implements the seven-step contract from
``docs/MATHEMATICAL_DECISION_MODEL_V2.md`` section 12 ("Offline Learning")
and ``docs/V2_AGENT_WORK_PACKAGES.md`` WP-11:

    1. log decision, version, exposure and outcome;
    2. validate data integrity and treatment assignment;
    3. estimate aggregate and heterogeneous effects with uncertainty;
    4. check calibration, overlap, drift and adverse outcomes;
    5. propose parameter updates;
    6. require Statistical, Governance and human approval;
    7. publish a new version with rollback capability.

    "No production weight is silently changed by an agent."

This module is a **scaffold**, proven against synthetic data only
(``OFFLINE_LEARNING_CONTRACT_VERSION`` says so explicitly, and so does
every ``CalibrationProposal.data_provenance`` built from a non-production
dataset). It never imports or mutates the live constants in
``src/behavioral_methods.py`` or ``src/reward.py`` -- it only reads their
current values via ``current_weights_snapshot()`` to put them in a
proposal for a human to compare against. Moving a published calibration
version into production remains a separate, manual code change by a human,
who must also bump ``FIT_SCORE_CALIBRATION_STATUS`` / the relevant
``*_MODEL_VERSION`` constants by hand.

Step 5 deliberately does not fit a new model. Method-level effect estimates
cannot identify individual signal weights in FIT_SCORE_SPEC_V2. It emits one
evidence card per weight, with no suggested update until signal-level evidence
is available.

The estimator stays stdlib-only (reusing ``src/simulation.py``'s existing
CI helpers), consistent with the rest of this repository, which has no
external dependencies anywhere in ``src/``. If a more powerful estimator
(real CATE/DR-OPE, as declared but not implemented in ``src/formulas.py``)
is wanted later, it should follow the same optional-dependency-gate
pattern already used for XLSX import in ``src/input_adapters.py`` rather
than adding a hard new dependency.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any
from uuid import uuid4
import json

from .approval import ApprovalDecision, evaluate_approval
from .behavioral_heuristics import correlation_support
from .behavioral_methods import FIT_SCORE_SPEC_V2
from .claim_permissions import evaluate_claim_permission
from .reward import ActionFitWeights, DecisionWeights, MANIPULATION_SENSITIVE_METHODS, RiskWeights
from .security import leonidas_security_review
from .simulation import ab_mean_difference_ci
from .vault_store import now_iso


OFFLINE_LEARNING_CONTRACT_VERSION = "offline_learning_v1_scaffold_not_production"
MIN_SAMPLE_SIZE_PER_ARM = 20
MIN_HETEROGENEITY_SLICE_SIZE = 5
CALIBRATION_UPDATE_APPROVAL_SCOPE = "calibration_update"
SYNTHETIC_DATA_PROVENANCE = "synthetic_only_not_real_customer_outcomes"
PRODUCTION_DATA_PROVENANCE = "production_outcome_store"
VALID_DATASET_SOURCES = {
    "synthetic_adaptation_sample",
    "synthetic_fixture_csv",
    "production_outcome_store",
}
LEARNING_RATE = 0.1
MAX_PROPOSAL_STEP = 0.05
DEFAULT_CALIBRATION_VERSIONS_DIR = Path("vault/calibration/versions")


# ---------------------------------------------------------------------------
# Step 1: log (dataset loading -- capture itself happens in outcome_store.py)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class CalibrationDataset:
    rows: list[dict[str, Any]]
    source: str
    collected_at: str
    randomized_assignment: bool


def load_calibration_dataset(
    rows: list[dict[str, Any]],
    *,
    source: str,
    randomized_assignment: bool,
    collected_at: str | None = None,
    erasure_path: Path | str | None = None,
) -> CalibrationDataset:
    """Wrap already-captured rows (from outcome_store or a synthetic source).

    ``randomized_assignment`` must be stated explicitly by the caller; it is
    never inferred from the data shape, so causal language can never sneak
    in just because a dataset happens to contain an experiment_group field.
    """
    if source not in VALID_DATASET_SOURCES:
        raise ValueError(f"Unknown calibration dataset source: {source}")
    from .subject_erasure import load_erased_subjects

    erased = load_erased_subjects(erasure_path) if erasure_path is not None else load_erased_subjects()
    return CalibrationDataset(
        rows=[row for row in rows if row.get("subject_id") not in erased
              and row.get("status") != "erased"
              and row.get("realized_outcome", {}).get("pending") is not True],
        source=source,
        collected_at=collected_at or now_iso(),
        randomized_assignment=bool(randomized_assignment),
    )


def _data_provenance(dataset: CalibrationDataset) -> str:
    return PRODUCTION_DATA_PROVENANCE if dataset.source == "production_outcome_store" else SYNTHETIC_DATA_PROVENANCE


def _outcome_value(row: dict[str, Any], outcome_field: str) -> float | None:
    value = row.get("realized_outcome", {}).get(outcome_field)
    if isinstance(value, bool):
        return 1.0 if value else 0.0
    if isinstance(value, (int, float)):
        return float(value)
    return None


# ---------------------------------------------------------------------------
# Step 2: validate
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class DataValidationResult:
    valid: bool
    blockers: list[str]
    action_sample_sizes: dict[str, int]
    eligible_actions: list[str]
    security_status: str

    def as_dict(self) -> dict[str, Any]:
        return {
            "valid": self.valid,
            "blockers": list(self.blockers),
            "action_sample_sizes": dict(self.action_sample_sizes),
            "eligible_actions": list(self.eligible_actions),
            "security_status": self.security_status,
        }


def validate_calibration_dataset(dataset: CalibrationDataset) -> DataValidationResult:
    """Hard data-integrity gate, reusing security.py's existing scans.

    Duplicate-ID, invalid-timestamp, label-leakage and treatment/control
    contamination checks are handled by ``leonidas_security_review`` for
    free -- this function does not reimplement them.
    """
    review = leonidas_security_review(
        {
            "customer_rows": dataset.rows,
            "unique_id_field": "subject_id",
            "entity_field": "subject_id",
        }
    )
    blockers: list[str] = []
    if not review.safe_to_execute or review.security_status == "block":
        blockers.append("security_review_blocked")

    action_sample_sizes: dict[str, int] = {}
    for row in dataset.rows:
        action = str(row.get("evaluated_action", "unknown"))
        action_sample_sizes[action] = action_sample_sizes.get(action, 0) + 1
    eligible_actions = sorted(
        action for action, count in action_sample_sizes.items() if count >= MIN_SAMPLE_SIZE_PER_ARM
    )
    return DataValidationResult(
        valid=not blockers,
        blockers=sorted(set(blockers)),
        action_sample_sizes=action_sample_sizes,
        eligible_actions=eligible_actions,
        security_status=review.security_status,
    )


# ---------------------------------------------------------------------------
# Step 3: estimate
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ActionEffectEstimate:
    action: str
    outcome_field: str
    status: str  # "estimated" | "insufficient_data"
    estimate: float | None
    ci_lower: float | None
    ci_upper: float | None
    confidence_level: float
    sample_size: int
    evidence_level: str
    significance_claim_allowed: bool
    causal_claim_allowed: bool
    heterogeneity: dict[str, Any]

    def as_dict(self) -> dict[str, Any]:
        return {
            "action": self.action,
            "outcome_field": self.outcome_field,
            "status": self.status,
            "estimate": self.estimate,
            "ci_lower": self.ci_lower,
            "ci_upper": self.ci_upper,
            "confidence_level": self.confidence_level,
            "sample_size": self.sample_size,
            "evidence_level": self.evidence_level,
            "significance_claim_allowed": self.significance_claim_allowed,
            "causal_claim_allowed": self.causal_claim_allowed,
            "heterogeneity": dict(self.heterogeneity),
        }


def _fatigue_split_heterogeneity(
    dataset: CalibrationDataset, action: str, outcome_field: str, confidence_level: float
) -> dict[str, Any]:
    """Deliberately simple median-split slice -- NOT a CATE model.

    This exists to surface gross heterogeneity (e.g. "this action only
    works for low-fatigue people") without pretending to be the real
    conditional-average-treatment-effect model that
    ``src/formulas.py``'s ``cate``/``dr_ope`` entries describe but do not
    implement.
    """
    fatigue_values = sorted(
        row.get("context_signals", {}).get("fatigue_signal")
        for row in dataset.rows
        if isinstance(row.get("context_signals", {}).get("fatigue_signal"), (int, float))
    )
    if len(fatigue_values) < 4:
        return {"status": "insufficient_data", "method": "median_split_fatigue_signal_not_a_cate_model"}
    median = fatigue_values[len(fatigue_values) // 2]

    slices: dict[str, Any] = {}
    for label, keep in (("low_fatigue", lambda v: v <= median), ("high_fatigue", lambda v: v > median)):
        treatment = [
            _outcome_value(row, outcome_field)
            for row in dataset.rows
            if row.get("evaluated_action") == action
            and isinstance(row.get("context_signals", {}).get("fatigue_signal"), (int, float))
            and keep(row["context_signals"]["fatigue_signal"])
            and _outcome_value(row, outcome_field) is not None
        ]
        control = [
            _outcome_value(row, outcome_field)
            for row in dataset.rows
            if row.get("evaluated_action") == "no_action"
            and isinstance(row.get("context_signals", {}).get("fatigue_signal"), (int, float))
            and keep(row["context_signals"]["fatigue_signal"])
            and _outcome_value(row, outcome_field) is not None
        ]
        if len(treatment) < MIN_HETEROGENEITY_SLICE_SIZE or len(control) < MIN_HETEROGENEITY_SLICE_SIZE:
            slices[label] = {"status": "insufficient_data"}
            continue
        interval = ab_mean_difference_ci(treatment, control, confidence_level=confidence_level)
        slices[label] = {
            "status": "estimated",
            "estimate": round(interval.effect_estimate, 4),
            "ci_lower": round(interval.ci_lower, 4),
            "ci_upper": round(interval.ci_upper, 4),
            "sample_size": interval.sample_size,
        }
    return {"status": "estimated", "method": "median_split_fatigue_signal_not_a_cate_model", "slices": slices}


def estimate_action_effects(
    dataset: CalibrationDataset,
    *,
    action: str,
    outcome_field: str = "redeemed",
    confidence_level: float = 0.95,
) -> ActionEffectEstimate:
    treatment = [
        value
        for row in dataset.rows
        if row.get("evaluated_action") == action
        for value in [_outcome_value(row, outcome_field)]
        if value is not None
    ]
    control = [
        value
        for row in dataset.rows
        if row.get("evaluated_action") == "no_action"
        for value in [_outcome_value(row, outcome_field)]
        if value is not None
    ]
    if len(treatment) < MIN_SAMPLE_SIZE_PER_ARM or len(control) < MIN_SAMPLE_SIZE_PER_ARM:
        return ActionEffectEstimate(
            action=action,
            outcome_field=outcome_field,
            status="insufficient_data",
            estimate=None,
            ci_lower=None,
            ci_upper=None,
            confidence_level=confidence_level,
            sample_size=len(treatment) + len(control),
            evidence_level="unknown",
            significance_claim_allowed=False,
            causal_claim_allowed=False,
            heterogeneity={},
        )

    interval = ab_mean_difference_ci(treatment, control, confidence_level=confidence_level)
    permission = evaluate_claim_permission(
        uncertainty=interval.as_uncertainty(),
        has_treatment_control=True,
        has_no_action_baseline=True,
        identification_strategy="randomized_assignment" if dataset.randomized_assignment else None,
    )
    return ActionEffectEstimate(
        action=action,
        outcome_field=outcome_field,
        status="estimated",
        estimate=round(interval.effect_estimate, 4),
        ci_lower=round(interval.ci_lower, 4),
        ci_upper=round(interval.ci_upper, 4),
        confidence_level=confidence_level,
        sample_size=interval.sample_size,
        evidence_level=permission.evidence_level,
        significance_claim_allowed=permission.significance_claim_allowed,
        # Belt-and-suspenders: never allow a causal claim unless the caller
        # explicitly declared randomized assignment, regardless of what
        # evaluate_claim_permission's evidence-level heuristic concludes.
        causal_claim_allowed=permission.causal_claim_allowed and dataset.randomized_assignment,
        heterogeneity=_fatigue_split_heterogeneity(dataset, action, outcome_field, confidence_level),
    )


# ---------------------------------------------------------------------------
# Step 4: check (calibration, overlap, drift, adverse outcomes)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class CalibrationDiagnostic:
    diagnostic_type: str  # "calibration" | "overlap" | "drift" | "adverse_outcome"
    severity: str  # "info" | "warning" | "blocking"
    reason: str
    evidence: dict[str, Any]
    blocks_proposal: bool

    def as_dict(self) -> dict[str, Any]:
        return {
            "diagnostic_type": self.diagnostic_type,
            "severity": self.severity,
            "reason": self.reason,
            "evidence": dict(self.evidence),
            "blocks_proposal": self.blocks_proposal,
        }


def run_calibration_diagnostics(
    dataset: CalibrationDataset,
    validation: DataValidationResult,
    effects: dict[str, ActionEffectEstimate],
) -> list[CalibrationDiagnostic]:
    diagnostics: list[CalibrationDiagnostic] = []

    for action, estimate in effects.items():
        fit_scores: list[float] = []
        outcomes: list[float] = []
        for row in dataset.rows:
            if row.get("evaluated_action") != action:
                continue
            score = row.get("predicted_fit_score")
            outcome = _outcome_value(row, estimate.outcome_field)
            if isinstance(score, (int, float)) and outcome is not None:
                fit_scores.append(float(score))
                outcomes.append(outcome)
        if len(fit_scores) >= 3:
            support = correlation_support(fit_scores, outcomes)
            correlation = float(support.get("correlation", 0.0))
            if correlation < 0:
                diagnostics.append(
                    CalibrationDiagnostic(
                        diagnostic_type="calibration",
                        severity="blocking" if correlation < -0.1 else "warning",
                        reason=(
                            f"predicted fit_score for {action} is negatively correlated with the "
                            "realized outcome -- the current formula points the wrong way for this sample"
                        ),
                        evidence={"action": action, "correlation": correlation, "n": len(fit_scores)},
                        blocks_proposal=correlation < -0.1,
                    )
                )

    for action in validation.action_sample_sizes:
        if action == "no_action":
            continue
        if action not in validation.eligible_actions or "no_action" not in validation.eligible_actions:
            diagnostics.append(
                CalibrationDiagnostic(
                    diagnostic_type="overlap",
                    severity="blocking",
                    reason=(
                        f"{action} or no_action has fewer than {MIN_SAMPLE_SIZE_PER_ARM} rows; "
                        "no reliable comparison is possible"
                    ),
                    evidence={
                        "action": action,
                        "action_sample_size": validation.action_sample_sizes.get(action, 0),
                        "no_action_sample_size": validation.action_sample_sizes.get("no_action", 0),
                    },
                    blocks_proposal=True,
                )
            )

    fit_versions = sorted({row.get("fit_score_model_version") for row in dataset.rows if row.get("fit_score_model_version")})
    decision_versions = sorted({row.get("decision_model_version") for row in dataset.rows if row.get("decision_model_version")})
    if len(fit_versions) > 1 or len(decision_versions) > 1:
        diagnostics.append(
            CalibrationDiagnostic(
                diagnostic_type="drift",
                severity="blocking",
                reason="dataset mixes rows logged under different model versions; effects are not comparable",
                evidence={"fit_score_model_versions": fit_versions, "decision_model_versions": decision_versions},
                blocks_proposal=True,
            )
        )

    for action in effects:
        vulnerable_rows = [
            row for row in dataset.rows if row.get("evaluated_action") == action and row.get("vulnerability_flag") is True
        ]
        if vulnerable_rows:
            diagnostics.append(
                CalibrationDiagnostic(
                    diagnostic_type="adverse_outcome",
                    severity="blocking",
                    reason=(
                        f"{action} has logged rows with vulnerability_flag=True; these should never "
                        "have been eligible and must be investigated before any proposal"
                    ),
                    evidence={"action": action, "count": len(vulnerable_rows)},
                    blocks_proposal=True,
                )
            )

    return diagnostics


# ---------------------------------------------------------------------------
# Step 5: propose
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class WeightEvidenceCard:
    parameter_path: str
    current_value: float
    observed_effect: float | None
    ci_lower: float | None
    ci_upper: float | None
    evidence_level: str
    recommended_direction: str  # increase | decrease | no_change | insufficient_evidence
    suggested_value: float | None
    rationale: str

    def as_dict(self) -> dict[str, Any]:
        return {
            "parameter_path": self.parameter_path,
            "current_value": self.current_value,
            "observed_effect": self.observed_effect,
            "ci_lower": self.ci_lower,
            "ci_upper": self.ci_upper,
            "evidence_level": self.evidence_level,
            "recommended_direction": self.recommended_direction,
            "suggested_value": self.suggested_value,
            "rationale": self.rationale,
        }


@dataclass(frozen=True)
class CalibrationProposal:
    proposal_id: str
    created_at: str
    data_provenance: str
    dataset_source: str
    blocked: bool
    blocking_diagnostics: list[dict[str, Any]]
    evidence_cards: list[dict[str, Any]]

    def as_dict(self) -> dict[str, Any]:
        return {
            "proposal_id": self.proposal_id,
            "created_at": self.created_at,
            "data_provenance": self.data_provenance,
            "dataset_source": self.dataset_source,
            "blocked": self.blocked,
            "blocking_diagnostics": list(self.blocking_diagnostics),
            "evidence_cards": list(self.evidence_cards),
        }


def current_weights_snapshot() -> dict[str, Any]:
    """Read-only snapshot of the live decision weights for comparison.

    Never written back to -- this module has no code path that constructs
    ``ActionFitWeights``/``RiskWeights``/``DecisionWeights`` with anything
    other than their defaults, and no code path that imports
    ``behavioral_methods.FIT_SCORE_SPEC_V2`` for writing.
    """
    return {
        "action_fit_weights": asdict(ActionFitWeights()),
        "risk_weights": asdict(RiskWeights()),
        "decision_weights": asdict(DecisionWeights()),
        "fit_score_spec_v2": {
            method: {
                "enabler_weights": dict(spec.enabler_weights),
                "dampener_weights": dict(spec.dampener_weights),
            }
            for method, spec in FIT_SCORE_SPEC_V2.items()
        },
    }


def propose_weight_updates(
    dataset: CalibrationDataset,
    effects: dict[str, ActionEffectEstimate],
    diagnostics: list[CalibrationDiagnostic],
    *,
    current_weights: dict[str, Any],
) -> CalibrationProposal:
    blocking = [diagnostic for diagnostic in diagnostics if diagnostic.blocks_proposal]
    blocked_actions = {diagnostic.evidence.get("action") for diagnostic in blocking if diagnostic.evidence.get("action")}
    dataset_wide_block = any(diagnostic.diagnostic_type == "drift" for diagnostic in blocking)

    cards: list[WeightEvidenceCard] = []
    for action, spec in FIT_SCORE_SPEC_V2.items():
        action_weights = current_weights.get(action, {})
        estimate = effects.get(action)
        blocked = dataset_wide_block or action in blocked_actions
        for weight_kind, live_weights in (
            ("enabler_weights", spec.enabler_weights),
            ("dampener_weights", spec.dampener_weights),
        ):
            supplied_weights = action_weights.get(weight_kind, {}) if isinstance(action_weights, dict) else {}
            for signal, live_value in live_weights.items():
                current_value = float(supplied_weights.get(signal, live_value))
                rationale = (
                    "blocked by a calibration diagnostic"
                    if blocked else
                    "no action effect estimate or signal-level evidence"
                    if estimate is None or estimate.status != "estimated" else
                    "method-level effects cannot identify this signal's weight; signal-level evidence required"
                )
                cards.append(
                    WeightEvidenceCard(
                        parameter_path=f"FIT_SCORE_SPEC_V2.{action}.{weight_kind}.{signal}",
                        current_value=current_value,
                        observed_effect=None,
                        ci_lower=None,
                        ci_upper=None,
                        evidence_level="insufficient_evidence",
                        recommended_direction="insufficient_evidence",
                        suggested_value=None,
                        rationale=rationale,
                    )
                )

    return CalibrationProposal(
        proposal_id=f"calib_{uuid4().hex[:12]}",
        created_at=now_iso(),
        data_provenance=_data_provenance(dataset),
        dataset_source=dataset.source,
        blocked=bool(blocking),
        blocking_diagnostics=[diagnostic.as_dict() for diagnostic in blocking],
        evidence_cards=[card.as_dict() for card in cards],
    )


# ---------------------------------------------------------------------------
# Step 6: require Statistical, Governance and human approval
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class StatisticalReview:
    approved: bool
    reason_codes: list[str]

    def as_dict(self) -> dict[str, Any]:
        return {"approved": self.approved, "reason_codes": list(self.reason_codes)}


def review_proposal_statistically(proposal: CalibrationProposal) -> StatisticalReview:
    reasons: list[str] = []
    if proposal.blocked:
        reasons.append("blocked_by_diagnostics")
    for card in proposal.evidence_cards:
        if card["recommended_direction"] == "insufficient_evidence":
            continue
        if card["ci_lower"] is None or card["ci_upper"] is None:
            reasons.append("incomplete_confidence_interval")
            break
    return StatisticalReview(approved=not reasons, reason_codes=sorted(set(reasons)))


@dataclass(frozen=True)
class GovernanceReview:
    approved: bool
    reason_codes: list[str]

    def as_dict(self) -> dict[str, Any]:
        return {"approved": self.approved, "reason_codes": list(self.reason_codes)}


def review_proposal_for_governance(proposal: CalibrationProposal) -> GovernanceReview:
    reasons: list[str] = []
    for card in proposal.evidence_cards:
        action = card["parameter_path"].rsplit("action=", 1)[-1]
        if action in MANIPULATION_SENSITIVE_METHODS and card["recommended_direction"] == "increase":
            reasons.append(f"manipulation_sensitive_increase:{action}")
    return GovernanceReview(approved=not reasons, reason_codes=sorted(set(reasons)))


def request_calibration_approval(
    approval_payload: dict[str, Any] | None,
    *,
    linked_run_id: str | None,
    active_blockers: list[str] | None = None,
) -> ApprovalDecision:
    """Thin wrapper around approval.evaluate_approval -- no new gate logic.

    Uses the exact same actor/reason/timestamp/run-id contract as every
    other approval in this codebase.
    """
    return evaluate_approval(
        approval_payload,
        required_scope=CALIBRATION_UPDATE_APPROVAL_SCOPE,
        linked_run_id=linked_run_id,
        active_blockers=active_blockers,
    )


# ---------------------------------------------------------------------------
# Step 7: publish, with rollback (= retrieval of a prior version)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class CalibrationVersionRecord:
    version_id: str
    parent_version_id: str | None
    created_at: str
    proposal: dict[str, Any]
    statistical_review: dict[str, Any]
    governance_review: dict[str, Any]
    approval_decision: dict[str, Any]
    status: str

    def as_dict(self) -> dict[str, Any]:
        return {
            "version_id": self.version_id,
            "parent_version_id": self.parent_version_id,
            "created_at": self.created_at,
            "proposal": dict(self.proposal),
            "statistical_review": dict(self.statistical_review),
            "governance_review": dict(self.governance_review),
            "approval_decision": dict(self.approval_decision),
            "status": self.status,
        }


def publish_calibration_version(
    proposal: CalibrationProposal,
    *,
    statistical_review: StatisticalReview,
    governance_review: GovernanceReview,
    approval_decision: ApprovalDecision,
    parent_version_id: str | None = None,
    versions_dir: Path | str = DEFAULT_CALIBRATION_VERSIONS_DIR,
) -> CalibrationVersionRecord | None:
    """Write an immutable version record only if all three Step-6 gates passed.

    This never touches ``behavioral_methods.py``/``reward.py``. Promoting a
    published version to production is a separate, manual, human-reviewed
    code change.
    """
    if not (statistical_review.approved and governance_review.approved and approval_decision.valid):
        return None
    record = CalibrationVersionRecord(
        version_id=f"calver_{uuid4().hex[:12]}",
        parent_version_id=parent_version_id,
        created_at=now_iso(),
        proposal=proposal.as_dict(),
        statistical_review=statistical_review.as_dict(),
        governance_review=governance_review.as_dict(),
        approval_decision=approval_decision.as_dict(),
        status="published_not_wired",
    )
    path = Path(versions_dir)
    path.mkdir(parents=True, exist_ok=True)
    (path / f"{record.version_id}.json").write_text(
        json.dumps(record.as_dict(), indent=2, sort_keys=True), encoding="utf-8"
    )
    return record


def load_calibration_version(
    version_id: str, *, versions_dir: Path | str = DEFAULT_CALIBRATION_VERSIONS_DIR
) -> dict[str, Any] | None:
    """Retrieve a prior published version -- the "rollback" read path.

    Nothing in this module applies a loaded version automatically; a human
    uses this to compare against the live code before making a manual edit.
    """
    path = Path(versions_dir) / f"{version_id}.json"
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))
