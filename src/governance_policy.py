"""Versioned governance policy and fail-closed validation (spec section 4.10)."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
import json
import math
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from .approval import evaluate_approval
from .behavioral_methods import action_methods


DEFAULT_POLICY: dict[str, Any] = {
    "policy_version": "governance_policy_default_conservative",
    "stakeholders": ["platform"],
    "timezone": "Europe/Berlin",
    "contact_cap": {"count": 3, "period": "calendar_month"},
    "fatigue_hold_threshold": 0.75,
    "vulnerability": {"unknown_policy": "no_action", "rule": None, "override_approval_ref": None},
    "consent": {
        "contact_gate_field": "consent",
        "profiling_gate_enabled": False,
        "profiling_gate_field": "consent_recommender_profiling",
        "profiling_basis": "upstream_double_opt_in",
    },
    "attribution_window_days": 14,
    "approver_role": "campaign_owner",
    "partner_min_group_size": 50,
    "partner_method_review": {},
    "sensitive_categories": ["apotheke", "gesundheit", "religion", "gluecksspiel", "erotik"],
    "natural_progress_prior": 0.42,
    "retention": {"decision_log_days": 365, "gorse_feedback_days": 365, "outreach_manifest_days": 365},
    "double_opt_in": {"field": "double_opt_in_confirmed", "review_group_field": "crm_export_batch"},
    "anomaly_thresholds": {"no_action_share_delta": 0.20, "selected_action_share_delta": 0.25},
    "min_shadow_runs": 2,
}


class GovernancePolicyError(ValueError):
    """A policy cannot safely be used for a batch."""


@dataclass(frozen=True)
class GovernancePolicy:
    values: dict[str, Any]

    @property
    def policy_version(self) -> str:
        return str(self.values["policy_version"])

    @property
    def sensitive_categories(self) -> tuple[str, ...]:
        return tuple(self.values["sensitive_categories"])

    @property
    def partner_method_review(self) -> dict[str, list[str]]:
        return deepcopy(self.values["partner_method_review"])

    def as_dict(self) -> dict[str, Any]:
        return deepcopy(self.values)


def _require_number(value: Any, name: str, *, minimum: float, maximum: float | None = None) -> None:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value < minimum or (
        maximum is not None and value > maximum
    ):
        raise GovernancePolicyError(f"Invalid governance policy field: {name}")


def validate_governance_policy(payload: dict[str, Any]) -> GovernancePolicy:
    if not isinstance(payload, dict):
        raise GovernancePolicyError("Governance policy must be a JSON object")
    values = deepcopy(payload)
    if not isinstance(values.get("policy_version"), str) or not values["policy_version"].strip():
        raise GovernancePolicyError("policy_version is required")
    stakeholders = values.get("stakeholders")
    if not isinstance(stakeholders, list) or not set(stakeholders) <= {"platform", "employer", "partner"}:
        raise GovernancePolicyError("Invalid stakeholders")
    try:
        ZoneInfo(values["timezone"])
    except (KeyError, TypeError, ValueError) as exc:
        raise GovernancePolicyError("Invalid timezone") from exc
    cap = values.get("contact_cap")
    if not isinstance(cap, dict):
        raise GovernancePolicyError("contact_cap is required")
    _require_number(cap.get("count"), "contact_cap.count", minimum=1)
    if not isinstance(cap["count"], int) or cap.get("period") not in {"calendar_month", "rolling_30_days"}:
        raise GovernancePolicyError("Invalid contact_cap")
    _require_number(values.get("fatigue_hold_threshold"), "fatigue_hold_threshold", minimum=0, maximum=0.75)
    vulnerability = values.get("vulnerability")
    consent = values.get("consent")
    if not isinstance(vulnerability, dict) or not isinstance(consent, dict):
        raise GovernancePolicyError("vulnerability and consent are required")
    if vulnerability.get("unknown_policy") not in {"no_action", "treat_as_not_vulnerable"}:
        raise GovernancePolicyError("Invalid vulnerability.unknown_policy")
    rule = vulnerability.get("rule")
    if rule is not None and (
        not isinstance(rule, dict) or not isinstance(rule.get("field"), str)
        or rule.get("operator") not in {"eq", "lt", "gt", "in"} or "value" not in rule
    ):
        raise GovernancePolicyError("Invalid vulnerability.rule")
    if vulnerability["unknown_policy"] == "treat_as_not_vulnerable":
        ref = vulnerability.get("override_approval_ref")
        if not rule or not isinstance(ref, dict) or not evaluate_approval(
            ref, required_scope="governance_policy", linked_run_id=ref.get("linked_run_id"),
        ).valid:
            raise GovernancePolicyError("Vulnerability override requires a valid governance_policy approval and rule")
    if "employer" in stakeholders and (rule is None or consent.get("contact_gate_field") == "consent"):
        raise GovernancePolicyError("Employer policy requires vulnerability rule and distinct consent field")
    if not isinstance(consent.get("profiling_gate_enabled"), bool):
        raise GovernancePolicyError("Invalid consent.profiling_gate_enabled")
    if not isinstance(consent.get("contact_gate_field"), str) or not consent["contact_gate_field"]:
        raise GovernancePolicyError("Invalid consent.contact_gate_field")
    _require_number(values.get("attribution_window_days"), "attribution_window_days", minimum=1, maximum=90)
    _require_number(values.get("partner_min_group_size"), "partner_min_group_size", minimum=20)
    if not isinstance(values.get("sensitive_categories"), list) or not all(
        isinstance(item, str) for item in values["sensitive_categories"]
    ):
        raise GovernancePolicyError("sensitive_categories is required")
    reviews = values.get("partner_method_review")
    if not isinstance(reviews, dict) or any(
        not isinstance(methods, list) or not set(methods) <= set(action_methods())
        for methods in reviews.values()
    ):
        raise GovernancePolicyError("Invalid partner_method_review")
    _require_number(values.get("natural_progress_prior"), "natural_progress_prior", minimum=0, maximum=1)
    retention = values.get("retention")
    if not isinstance(retention, dict):
        raise GovernancePolicyError("retention is required")
    for name in ("decision_log_days", "gorse_feedback_days", "outreach_manifest_days"):
        _require_number(retention.get(name), f"retention.{name}", minimum=1)
    doi = values.get("double_opt_in")
    if not isinstance(doi, dict) or not isinstance(doi.get("review_group_field"), str):
        raise GovernancePolicyError("double_opt_in is required")
    if doi.get("field") is not None and not isinstance(doi["field"], str):
        raise GovernancePolicyError("Invalid double_opt_in.field")
    thresholds = values.get("anomaly_thresholds")
    if not isinstance(thresholds, dict):
        raise GovernancePolicyError("anomaly_thresholds is required")
    for name in ("no_action_share_delta", "selected_action_share_delta"):
        _require_number(thresholds.get(name), f"anomaly_thresholds.{name}", minimum=0, maximum=1)
    _require_number(values.get("min_shadow_runs"), "min_shadow_runs", minimum=0)
    return GovernancePolicy(values)


def load_governance_policy(path: str | Path | None = None) -> GovernancePolicy:
    if path is None or not Path(path).exists():
        return validate_governance_policy(deepcopy(DEFAULT_POLICY))
    try:
        payload = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise GovernancePolicyError("Governance policy cannot be loaded") from exc
    return validate_governance_policy(payload)
