"""Local, PII-safe decision/outcome logging for future calibration work.

This is new infrastructure, not a repurposing of an existing module.
``src/audit_lineage.py`` deliberately stores only run-level metadata
(``stored_raw_rows: False`` by contract); ``src/vault_store.py`` is built
for re-identifiable PII under actor/reason/approval, not for pseudonymized
behavioral signals. Neither is the right place for a (context, action,
outcome) row, so this module exists alongside them, reusing their
timestamp/retention helpers rather than duplicating them.

``LocalOutcomeStore`` never trusts its caller: every batch is re-checked
with ``pii_vault.analytics_rows_are_pii_safe()`` and
``security.leonidas_security_review()`` before anything is written, and
rows that fail either check are rejected, not silently stored.

Nothing in this module feeds ``src/behavioral_methods.py`` or
``src/reward.py``. It only captures data that a future calibration pass
(``src/offline_learning.py``) could read.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any
import json

from .pii_vault import analytics_rows_are_pii_safe
from .security import leonidas_security_review
from .vault_store import now_iso, parse_iso, retention_until


DECISION_LOG_SCHEMA_VERSION = "decision_log_v1"
DEFAULT_OUTCOME_LOG_PATH = Path("vault/calibration/decision_log.json")
DEFAULT_RETENTION_DAYS = 365
ACTIVE = "active"
EXPIRED = "expired"
ERASED = "erased"

# Context fields that are safe to log as calibration signals: normalized
# [0, 1] behavioral signals only. Anything not in this allowlist is
# deliberately dropped by build_decision_log_row() rather than logged
# "just in case" -- an allowlist, not a denylist, matching the fail-closed
# posture used throughout this codebase (see pii_vault.py, security.py).
ALLOWED_CONTEXT_SIGNAL_KEYS = {
    "fatigue_signal",
    "resistance_signal",
    "friction_signal",
    "trust_gap_signal",
    "peer_norm_signal",
    "deadline_pressure",
    "activation_gap",
    "openness_proxy",
    "baseline_activation_score",
    "progress_made",
    "recent_exposure_norm",
    "positive_outcome_salience",
    "loss_salience",
    "switching_cost_signal",
}

ALLOWED_OUTCOME_KEYS = {
    "clicked_nudge", "renewed", "activation_score", "opened_nudge",
    "redeemed", "clicked", "impression",
}


@dataclass(frozen=True)
class DecisionLogRow:
    subject_id: str
    run_id: str
    recorded_at: str
    decision_model_version: str
    fit_score_model_version: str
    evaluated_action: str
    action_status: str
    ranking_mode: str
    predicted_fit_score: float | None
    context_signals: dict[str, float]
    experiment_group: str | None
    consent: bool
    vulnerability_flag: bool | None
    realized_outcome: dict[str, Any]
    guardrails_snapshot: list[str]
    offer_id: str | None = None
    merchant_id: str | None = None
    doi_basis: str | None = None
    sent_at: str | None = None
    valid_until: str | None = None
    redemption_mode: str | None = None
    schema_version: str = DECISION_LOG_SCHEMA_VERSION

    def as_dict(self) -> dict[str, Any]:
        return {
            "subject_id": self.subject_id,
            "run_id": self.run_id,
            "recorded_at": self.recorded_at,
            "decision_model_version": self.decision_model_version,
            "fit_score_model_version": self.fit_score_model_version,
            "evaluated_action": self.evaluated_action,
            "action_status": self.action_status,
            "ranking_mode": self.ranking_mode,
            "predicted_fit_score": self.predicted_fit_score,
            "context_signals": dict(self.context_signals),
            "experiment_group": self.experiment_group,
            "consent": self.consent,
            "vulnerability_flag": self.vulnerability_flag,
            "realized_outcome": dict(self.realized_outcome),
            "guardrails_snapshot": list(self.guardrails_snapshot),
            "offer_id": self.offer_id,
            "merchant_id": self.merchant_id,
            "doi_basis": self.doi_basis,
            "sent_at": self.sent_at,
            "valid_until": self.valid_until,
            "redemption_mode": self.redemption_mode,
            "schema_version": self.schema_version,
        }


def build_decision_log_row(
    person: dict[str, Any],
    policy_decision: dict[str, Any],
    *,
    run_id: str,
    subject_id: str,
    recorded_at: str | None = None,
) -> DecisionLogRow:
    """Build a single log row from a person's context and its policy decision.

    Only allowlisted signal/outcome fields are copied -- this is the
    boundary that keeps the decision log pseudonymized-behavioral-data-only,
    not a place raw customer rows can leak into.
    """
    selected = policy_decision.get("selected_result", {})
    context_signals = {
        key: round(float(person[key]), 4)
        for key in ALLOWED_CONTEXT_SIGNAL_KEYS
        if key in person and isinstance(person.get(key), (int, float)) and not isinstance(person.get(key), bool)
    }
    realized_outcome = {key: person[key] for key in ALLOWED_OUTCOME_KEYS if key in person}
    raw_fit_score = selected.get("action_fit", {}).get("score")
    return DecisionLogRow(
        subject_id=subject_id,
        run_id=run_id,
        recorded_at=recorded_at or now_iso(),
        decision_model_version=str(policy_decision.get("decision_model_version") or selected.get("action_fit", {}).get("model_version", "unknown")),
        fit_score_model_version=str(
            policy_decision.get("fit_score_model_version") or selected.get("method_evaluation", {}).get("fit_score_model_version", "unknown")
        ),
        evaluated_action=str(selected.get("evaluated_action", selected.get("action", "unknown"))),
        action_status=str(selected.get("status", "unknown")),
        ranking_mode=str(selected.get("ranking_mode", "unknown")),
        predicted_fit_score=round(float(raw_fit_score), 4) if isinstance(raw_fit_score, (int, float)) else None,
        context_signals=context_signals,
        experiment_group=person.get("experiment_group"),
        consent=bool(person.get("consent", False)),
        vulnerability_flag=person.get("vulnerability_flag"),
        realized_outcome=realized_outcome,
        guardrails_snapshot=sorted(person.get("guardrails", []) or []),
        offer_id=policy_decision.get("selected_offer_id"),
        merchant_id=policy_decision.get("merchant_id"),
        doi_basis=policy_decision.get("doi_basis"),
        sent_at=policy_decision.get("sent_at"),
        valid_until=policy_decision.get("valid_until"),
        redemption_mode=policy_decision.get("redemption_mode"),
    )


def rows_are_outcome_log_safe(rows: list[dict[str, Any]]) -> bool:
    """Fail-closed safety check applied before any row is persisted."""
    checked = []
    for row in rows:
        safe_row = dict(row)
        valid_until = safe_row.pop("valid_until", None)
        if valid_until is not None:
            try:
                date.fromisoformat(str(valid_until))
            except ValueError:
                return False
        checked.append(safe_row)
    if not analytics_rows_are_pii_safe(checked):
        return False
    review = leonidas_security_review({"customer_rows": checked})
    return review.safe_to_execute and review.security_status != "block"


class LocalOutcomeStore:
    """Tiny local, git-ignored store for decision/outcome calibration rows.

    Mirrors ``vault_store.LocalVaultStore``'s storage/retention pattern, but
    holds a different kind of record (pseudonymized behavioral rows, not
    re-identifiable PII), and gates every write with
    ``rows_are_outcome_log_safe()`` instead of an actor/reason/approval
    triple -- there is no re-identification happening here, so that gate
    would be the wrong one.
    """

    def __init__(self, path: Path | str = DEFAULT_OUTCOME_LOG_PATH, *, retention_days: int = DEFAULT_RETENTION_DAYS) -> None:
        self.path = Path(path)
        self.retention_days = retention_days
        self._data = self._load()

    def _load(self) -> dict[str, Any]:
        if not self.path.exists():
            return {"schema_version": DECISION_LOG_SCHEMA_VERSION, "rows": []}
        return json.loads(self.path.read_text(encoding="utf-8"))

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self._data, indent=2, sort_keys=True), encoding="utf-8")

    def append_rows(self, rows: list[DecisionLogRow], *, persist: bool = True) -> dict[str, Any]:
        accepted: list[dict[str, Any]] = []
        rejected: list[dict[str, Any]] = []
        for row in rows:
            payload = row.as_dict()
            if not rows_are_outcome_log_safe([payload]):
                rejected.append({"subject_id": row.subject_id, "reason": "failed_pii_or_security_check"})
                continue
            payload["stored_at"] = now_iso()
            payload["retention_until"] = retention_until(payload["stored_at"], self.retention_days)
            payload["status"] = ACTIVE
            accepted.append(payload)
        self._data["rows"].extend(accepted)
        if persist and accepted:
            self.save()
        return {"accepted": len(accepted), "rejected": rejected}

    def load_rows(self, *, erasure_path: Path | str | None = None) -> list[dict[str, Any]]:
        from .subject_erasure import load_erased_subjects

        erased = load_erased_subjects(erasure_path) if erasure_path is not None else load_erased_subjects()
        return [dict(row) for row in self._data["rows"] if row.get("status") == ACTIVE
                and row.get("subject_id") not in erased]

    def attribute_outcomes(self, outcome_events: list[dict[str, Any]], *, policy: dict[str, Any],
                           now: str | None = None, erasure_path: Path | str | None = None) -> list[dict[str, Any]]:
        from .attribution import attribute_outcomes

        active = [row for row in self._data["rows"] if row.get("status") == ACTIVE]
        result = attribute_outcomes(active, outcome_events, policy=policy, now=now,
                                    erasure_path=erasure_path)
        self.save()
        return result

    def erase_subject(self, subject_id: str) -> int:
        erased = 0
        for row in self._data["rows"]:
            if row.get("subject_id") == subject_id and row.get("status") != ERASED:
                row["status"] = ERASED
                erased += 1
        if erased:
            self.save()
        return erased

    def apply_retention_policy(self, *, now: str | None = None) -> list[dict[str, Any]]:
        current = parse_iso(now or now_iso())
        expired: list[dict[str, Any]] = []
        for row in self._data["rows"]:
            if row.get("status") != ACTIVE:
                continue
            expires_at = parse_iso(str(row.get("retention_until")))
            if expires_at <= current:
                row["status"] = EXPIRED
                expired.append(dict(row))
        if expired:
            self.save()
        return expired

    def summary(self) -> dict[str, Any]:
        rows = self.load_rows()
        by_action: dict[str, int] = {}
        by_version: dict[str, int] = {}
        for row in rows:
            by_action[row["evaluated_action"]] = by_action.get(row["evaluated_action"], 0) + 1
            by_version[row["fit_score_model_version"]] = by_version.get(row["fit_score_model_version"], 0) + 1
        return {
            "total_active_rows": len(rows),
            "erased_rows": sum(row.get("status") == ERASED for row in self._data["rows"]),
            "rows_by_action": by_action,
            "rows_by_fit_score_model_version": by_version,
        }
