"""Chunked Phase-3 batch runner with the approved empty-candidate path."""

from __future__ import annotations

from dataclasses import dataclass, field
from collections import Counter, defaultdict
from itertools import islice
from pathlib import Path
from random import Random
from time import monotonic
from typing import Any, Iterable
import json
from datetime import datetime
from zoneinfo import ZoneInfo

from .approval import evaluate_approval
from .audit_lineage import new_run_id
from .behavioral_methods import FIT_SCORE_MODEL_VERSION, action_methods
from .doi_review import load_doi_review_groups, store_doi_review_groups
from .governance_policy import GovernancePolicy, GovernancePolicyError, load_governance_policy, validate_governance_policy
from .holdout import assign_experiment_group
from .offer_catalog import OfferCatalog
from .outcome_store import LocalOutcomeStore, build_decision_log_row
from .outreach_loop import (DEFAULT_CONTENT_DIR, DEFAULT_OUTREACH_DIR, append_manifest_and_event,
                            approved_variant, apply_outreach_retention,
                            load_approved_variants, load_exposure_history)
from .recommender.candidate_provider import CandidateProvider, NullCandidateProvider
from .reporting import DecisionReportInput, build_decision_report, render_markdown_report
from .reward import DECISION_MODEL_VERSION, calibration_acknowledged, decide_for_subject, score_action_reward
from .subject_erasure import DEFAULT_ERASURE_PATH, erase_subject, load_erased_subjects
from .vault_store import LocalVaultStore, now_iso


@dataclass(frozen=True)
class BatchConfig:
    output_path: Path
    decision_log_path: Path | None = None
    chunk_size: int = 500
    max_offers_per_subject: int = 3
    report_row_limit: int = 25
    doi_review_dir: Path | None = None
    content_dir: Path = DEFAULT_CONTENT_DIR
    outreach_dir: Path = DEFAULT_OUTREACH_DIR
    erasure_path: Path = DEFAULT_ERASURE_PATH
    gorse_client: Any = None
    vault_store: LocalVaultStore | None = None


@dataclass(frozen=True)
class BatchResult:
    status: str
    rows_total: int
    rows_decided: int
    selected_by_action: dict[str, int]
    selected_by_offer: dict[str, int]
    no_action_reasons: dict[str, int]
    candidate_fetch_failures: int
    duration_s: float
    run_id: str
    catalog_version: str | None
    decision_model_version: str
    governance_policy_version: str | None
    review_pack: dict[str, Any]
    experiment_group_source: dict[str, int] | None = None
    policy_override_rejections: int = 0
    anomaly_flags: tuple[str, ...] = ()
    decisions_without_variant: int = 0
    exposure_feedback_missing: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "rows_total": self.rows_total,
            "rows_decided": self.rows_decided,
            "selected_by_action": dict(self.selected_by_action),
            "selected_by_offer": dict(self.selected_by_offer),
            "no_action_reasons": dict(self.no_action_reasons),
            "candidate_fetch_failures": self.candidate_fetch_failures,
            "duration_s": self.duration_s,
            "run_id": self.run_id,
            "catalog_version": self.catalog_version,
            "decision_model_version": self.decision_model_version,
            "governance_policy_version": self.governance_policy_version,
            "review_pack": self.review_pack,
            "experiment_group_source": dict(self.experiment_group_source or {}),
            "policy_override_rejections": self.policy_override_rejections,
            "anomaly_flags": list(self.anomaly_flags),
            "decisions_without_variant": self.decisions_without_variant,
            "exposure_feedback_missing": list(self.exposure_feedback_missing),
        }


REQUIRED_CAMPAIGN_FIELDS = (
    "campaign_id", "target_category", "target_behavior_type", "holdout_ratio",
    "allowed_methods", "decision_model.calibration_acknowledged", "targeting_mode", "mode",
)


def validate_campaign_config(config: dict[str, Any], *, governance_policy: GovernancePolicy | dict | None = None) -> list[str]:
    """Return fail-closed reasons before starting a per-subject batch."""
    missing = []
    for field in REQUIRED_CAMPAIGN_FIELDS:
        model = config.get("decision_model")
        value = model.get("calibration_acknowledged") if field.startswith("decision_model.") and isinstance(model, dict) else (
            None if field.startswith("decision_model.") else config.get(field))
        if value is None or value == "":
            missing.append(f"campaign_config_incomplete:{field}")
    if missing:
        return missing
    policy = governance_policy.as_dict() if isinstance(governance_policy, GovernancePolicy) else governance_policy or {}
    if config["target_category"] in policy.get("sensitive_categories", []):
        return ["campaign_config_invalid:sensitive_category"]
    if config.get("paused") is True:
        return ["campaign_paused"]
    if config.get("targeting_mode") not in {"retention", "discovery", "mixed"}:
        return ["campaign_config_invalid:targeting_mode"]
    if config.get("mode") not in {"shadow", "live"}:
        return ["campaign_config_invalid:mode"]
    if not isinstance(config.get("allowed_methods"), list) or not set(config["allowed_methods"]) <= set(action_methods()):
        return ["campaign_config_invalid:allowed_methods"]
    if isinstance(config.get("holdout_ratio"), bool) or not isinstance(config.get("holdout_ratio"), (float, int)) or not 0 <= config["holdout_ratio"] <= 1:
        return ["campaign_config_invalid:holdout_ratio"]
    return []


def _runs_path(path: Path) -> Path:
    return Path(f"{path}.runs.jsonl")


def _legacy_run_rows(path: Path) -> list[dict]:
    if not path.exists():
        return []
    raw = path.read_text(encoding="utf-8")
    try:
        parsed = json.loads(raw)
        if isinstance(parsed, dict) and "rows" in parsed:
            return []
    except json.JSONDecodeError:
        pass
    rows = []
    for line in raw.splitlines():
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(row, dict) and "campaign_id" in row:
            rows.append(row)
    return rows


def _migrate_legacy_run_status(path: Path | None) -> None:
    if path is None or not path.exists():
        return
    old = _legacy_run_rows(path)
    if not old:
        return
    runs = _runs_path(path)
    runs.parent.mkdir(parents=True, exist_ok=True)
    existing = {row.get("run_id") for row in _legacy_run_rows(runs)}
    with runs.open("a", encoding="utf-8") as output:
        for row in old:
            if row.get("run_id") not in existing:
                output.write(json.dumps(row, sort_keys=True) + "\n")
    path.unlink()


def _run_history(path: Path | None, campaign_id: str | None) -> list[dict]:
    if path is None:
        return []
    rows = _legacy_run_rows(Path(path)) + _legacy_run_rows(_runs_path(Path(path)))
    return [row for row in rows if row.get("campaign_id") == campaign_id]


def _apply_vulnerability_rule(row: dict, policy: dict) -> None:
    if row.get("vulnerability_flag") is not None:
        return
    rule = policy.get("vulnerability", {}).get("rule")
    if not rule or rule.get("field") not in row:
        return
    actual, expected = row[rule["field"]], rule["value"]
    try:
        matched = {"eq": lambda: actual == expected, "lt": lambda: actual < expected,
                   "gt": lambda: actual > expected, "in": lambda: actual in expected}[rule["operator"]]()
    except (TypeError, KeyError):
        return
    row["vulnerability_flag"] = bool(matched)


def _stratified_sample(groups: dict[str, list[dict]], counts: dict[str, int], *, limit: int = 25) -> list[dict]:
    total = sum(counts.values())
    if total <= limit:
        return [row for action in sorted(groups) for row in groups[action]]
    actions = sorted(groups)
    quotas = {action: 1 for action in actions}
    remaining = max(0, limit - len(actions))
    shares = {action: remaining * counts[action] / total for action in actions}
    for action in actions:
        quotas[action] += int(shares[action])
    leftovers = limit - sum(quotas.values())
    for action in sorted(actions, key=lambda name: (-(shares[name] - int(shares[name])), name))[:leftovers]:
        quotas[action] += 1
    return [row for action in actions for row in groups[action][:quotas[action]]]


def _catalog_version(catalog: Any) -> str | None:
    if isinstance(catalog, dict):
        return catalog.get("catalog_version")
    return getattr(catalog, "catalog_version", None)


def _chunks(rows: Iterable[dict], size: int) -> Iterable[list[dict]]:
    iterator = iter(rows)
    while chunk := list(islice(iterator, size)):
        yield chunk


def _null_subject_decision(row: dict, *, config: dict, catalog_version: str | None) -> dict[str, Any]:
    context = {
        **row,
        "reward_calibrated": calibration_acknowledged(config),
        "no_action_baseline": config.get("no_action_baseline"),
    }
    result = score_action_reward(context, action="no_action")
    return {
        "subject_id": row.get("subject_id"),
        "candidate_mode": "per_subject_offers",
        "selected_offer_id": None,
        "selected_action": "no_action",
        "selected_status": result.status,
        "reason_codes": ["no_offer_candidates"],
        "selected_reason_codes": ["no_offer_candidates"],
        "selected_result": result.as_dict(),
        "offer_results": [],
        "no_action_utility": result.no_action_utility,
        "ranking_mode": result.ranking_mode,
        "claim_type": result.claim_type,
        "decision_model_version": DECISION_MODEL_VERSION,
        "fit_score_model_version": FIT_SCORE_MODEL_VERSION,
        "catalog_version": catalog_version,
        "calibration_status": result.calibration_status,
        "comparison_type": result.comparison_type,
    }


def _review_pack(*, run_id: str, status: str, rows_total: int, rows_decided: int,
                 selected_by_action: dict[str, int], selected_by_offer: dict[str, int],
                 no_action_reasons: dict[str, int], candidate_fetch_failures: int,
                 duration_s: float, catalog_version: str | None, sample: list[dict],
                 config: dict, report_row_limit: int, anomaly_flags: list[str] | None = None,
                 doi_review_groups: dict[str, dict] | None = None,
                 decisions_without_variant: int = 0,
                 exposure_feedback_missing: list[str] | None = None,
                 erased_subjects: set[str] | None = None) -> dict[str, Any]:
    sample = [row for row in sample if row.get("subject_id") not in (erased_subjects or set())]
    approval = evaluate_approval(
        config.get("approval_context"), required_scope="pilot_review", linked_run_id=run_id,
    ).as_dict()
    report = build_decision_report(DecisionReportInput(
        title="Nudge Engine Batch Review",
        orchestrator_result={"summary": f"Batch {run_id}: {rows_decided} decisions", "next_action": "approve"},
        policy_decisions=sample,
        segment_rows=sample[:report_row_limit],
        approval=approval,
    ))
    report["policy_rows_processed"] = rows_decided
    report["policy_rows_truncated"] = False
    report["governance_policy_version"] = config.get("governance_policy_version")
    return {
        "run_id": run_id,
        "status": status,
        "rows_total": rows_total,
        "rows_decided": rows_decided,
        "selected_by_action": dict(selected_by_action),
        "selected_by_offer": dict(selected_by_offer),
        "no_action_reasons": dict(no_action_reasons),
        "candidate_fetch_failures": candidate_fetch_failures,
        "duration_s": duration_s,
        "catalog_version": catalog_version,
        "decision_model_version": DECISION_MODEL_VERSION,
        "governance_policy_version": config.get("governance_policy_version"),
        "sample_decisions": sample,
        "sample": sample,
        "anomaly_flags": list(anomaly_flags or []),
        "decisions_without_variant": decisions_without_variant,
        "exposure_feedback_missing": list(exposure_feedback_missing or []),
        "doi_review_groups": list((doi_review_groups or {}).values()),
        "approval": approval,
        "report": report,
    }


def load_review_pack(path: Path | str, *, erasure_path: Path | str | None = None) -> dict[str, Any]:
    """Read an older review pack without surfacing subsequently erased subjects."""
    pack = json.loads(Path(path).read_text(encoding="utf-8"))
    erased = load_erased_subjects(erasure_path) if erasure_path is not None else load_erased_subjects()
    for field in ("sample_decisions", "sample"):
        pack[field] = [row for row in pack.get(field, []) if row.get("subject_id") not in erased]
    report = pack.get("report", {})
    for field in ("policy_decisions", "segment_view", "nudge_recommendations"):
        if isinstance(report.get(field), list):
            report[field] = [row for row in report[field] if row.get("subject_id") not in erased]
    pack["doi_review_groups"] = [
        {**group, "example_subject_ids": [sid for sid in group.get("example_subject_ids", []) if sid not in erased]}
        for group in pack.get("doi_review_groups", []) if group.get("group_key") not in erased
    ]
    return pack


def run_policy_batch(
    analytics_rows: Iterable[dict], *, catalog: Any, provider: CandidateProvider,
    config: dict, batch: BatchConfig,
) -> BatchResult:
    """Write one JSONL decision per row, holding at most one chunk plus review sample."""
    if batch.chunk_size <= 0:
        raise ValueError("chunk_size must be positive")
    started = monotonic()
    run_id = str(config.get("run_id") or new_run_id())
    catalog_version = _catalog_version(catalog)
    output_path = Path(batch.output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    rows_total = rows_decided = candidate_fetch_failures = 0
    selected_by_action: dict[str, int] = {}
    selected_by_offer: dict[str, int] = {}
    no_action_reasons: dict[str, int] = {}
    sample_groups: dict[str, list[dict]] = defaultdict(list)
    sample_seen: Counter[str] = Counter()
    experiment_group_source: Counter[str] = Counter()
    doi_review_groups: dict[str, dict] = {}
    doi_subjects_by_group: dict[str, list[str]] = defaultdict(list)
    declined_doi_group_keys: set[str] = set()
    policy_override_rejections = 0
    decisions_without_variant = 0
    rng = Random(run_id)
    strict = not isinstance(provider, NullCandidateProvider)
    policy_object = config.get("governance_policy")
    if policy_object is None:
        policy_object = load_governance_policy(config.get("governance_policy_path"))
    policy = policy_object.as_dict() if isinstance(policy_object, GovernancePolicy) else policy_object
    policy_error = None
    try:
        policy = validate_governance_policy(policy).as_dict()
    except GovernancePolicyError:
        policy_error = "governance_policy_invalid"
        policy = load_governance_policy().as_dict()
    local_config = {**config, "governance_policy": policy,
                    "governance_policy_version": policy.get("policy_version")}
    hold_reasons = validate_campaign_config(local_config, governance_policy=policy) if strict else []
    if strict and not isinstance(catalog, OfferCatalog):
        hold_reasons.append("offer_catalog_invalid")
    if policy_error and strict:
        hold_reasons.append(policy_error)
    if batch.decision_log_path is not None:
        _migrate_legacy_run_status(Path(batch.decision_log_path))
    history = _run_history(batch.decision_log_path, config.get("campaign_id")) if strict else []
    retention = policy.get("retention", {})
    outcome_store = (LocalOutcomeStore(batch.decision_log_path,
                                      retention_days=int(retention.get("decision_log_days", 365)))
                     if batch.decision_log_path is not None else None)
    if outcome_store is not None:
        outcome_store.apply_retention_policy(now=config.get("run_timestamp"))
    if strict:
        apply_outreach_retention(outreach_dir=batch.outreach_dir, now=config.get("run_timestamp"),
                                 retention_days=int(retention.get("outreach_manifest_days", 365)))
    erased_subjects = load_erased_subjects(batch.erasure_path)
    exposure_events, exposure_feedback_missing = load_exposure_history(
        outreach_dir=batch.outreach_dir, now=config.get("run_timestamp"),
        retention_days=int(retention.get("outreach_manifest_days", 365)),
        erasure_path=batch.erasure_path,
    ) if strict else ([], [])
    if strict and batch.decision_log_path is not None:
        campaign_runs = {entry.get("run_id") for entry in history if entry.get("mode") == "live"}
        exposure_feedback_missing = [run for run in exposure_feedback_missing if run in campaign_runs]
    current_month = datetime.fromisoformat(str(config.get("run_timestamp") or now_iso()).replace("Z", "+00:00"))
    timezone = ZoneInfo(str(policy.get("timezone", "Europe/Berlin")))
    current_month_key = current_month.astimezone(timezone).strftime("%Y-%m")
    prior_contacts: Counter[str] = Counter()
    for event in exposure_events:
        if event.get("event_type") != "offer_received":
            continue
        at = datetime.fromisoformat(event["observed_at"].replace("Z", "+00:00"))
        if at.astimezone(timezone).strftime("%Y-%m") == current_month_key:
            prior_contacts[str(event["subject_id"])] += 1
    variants = load_approved_variants(str(config.get("campaign_id")), content_dir=batch.content_dir) if strict and config.get("mode") == "live" else {}
    doi_root = batch.doi_review_dir or output_path.parent / "doi_reviews"
    reviewed_source = None
    if strict and config.get("doi_review_source_run_id"):
        reviewed_source = load_doi_review_groups(doi_root, run_id=str(config["doi_review_source_run_id"]))
    if strict and config.get("mode") == "live":
        shadows = sum(entry.get("mode") == "shadow" and entry.get("status") == "completed" for entry in history)
        required = int(policy.get("min_shadow_runs", 2))
        if shadows < required:
            hold_reasons.append(f"shadow_runs_required:{required}")
    ready = getattr(provider, "ready", lambda: True)
    try:
        provider_ready = bool(ready())
    except Exception:
        provider_ready = False
    if not provider_ready:
        hold_reasons.append("recommender_unavailable")
    status = "hold" if hold_reasons else "completed"
    with output_path.open("w", encoding="utf-8") as output:
        if status != "hold":
            for chunk in _chunks(analytics_rows, batch.chunk_size):
                rows_total += len(chunk)
                erasure_failed = False
                for item in chunk:
                    observations = item.get("observations") or item.get("events") or []
                    withdrawn = item.get("consent_withdrawn") is True or item.get("event_type") == "consent_withdrawn" or any(
                        event.get("event_type") == "consent_withdrawn" for event in observations if isinstance(event, dict)
                    )
                    subject_id = item.get("subject_id")
                    if withdrawn and subject_id and subject_id not in erased_subjects:
                        client = batch.gorse_client
                        if client is None and hasattr(provider, "client") and hasattr(provider.client, "list_user_feedback"):
                            client = provider.client
                        erasure_report = erase_subject(
                            str(subject_id), reason="consent_withdrawn", actor="batch_runner",
                            gorse_client=client, outcome_store=outcome_store or LocalOutcomeStore(),
                            policy=policy, vault_store=batch.vault_store,
                            registry_path=batch.erasure_path)
                        erased_subjects.add(str(subject_id))
                        if erasure_report.remote_error:
                            erasure_failed = True
                if erasure_failed:
                    status = "aborted"
                    break
                active_chunk = [item for item in chunk if item.get("subject_id") not in erased_subjects]
                attached = provider.attach(
                    active_chunk, k=int(config.get("recommender", {}).get("max_merchants_per_subject", 5)) if strict else batch.max_offers_per_subject,
                    categories=[config["target_category"]] if config.get("target_category") else None,
                )
                active_rows = iter(attached.rows)
                ordered_rows = [next(active_rows) if item.get("subject_id") not in erased_subjects else
                                {**item, "offer_candidates": []} for item in chunk]
                log_rows = []
                for row in ordered_rows:
                    row = dict(row)
                    prior_count = prior_contacts.get(str(row.get("subject_id")), 0)
                    if prior_count:
                        row["recent_nudge_count"] = max(int(row.get("recent_nudge_count") or 0), prior_count)
                        cap = int(policy.get("contact_cap", {}).get("count", 3))
                        row["recent_exposure_norm"] = max(float(row.get("recent_exposure_norm") or 0),
                                                          min(1.0, prior_count / cap))
                    if row.get("subject_id") in erased_subjects:
                        row["consent_withdrawn"] = True
                        row["consent"] = False
                    if row.get("candidate_error"):
                        candidate_fetch_failures += 1
                    if strict:
                        if "experiment_group" in row:
                            experiment_group_source["crm"] += 1
                        else:
                            row["experiment_group"] = assign_experiment_group(
                                str(row.get("subject_id")), campaign_id=config["campaign_id"],
                                holdout_ratio=config["holdout_ratio"],
                            )
                            experiment_group_source["assigned"] += 1
                        cap = int(policy.get("contact_cap", {}).get("count", 3))
                        row_cap = cap if row.get("frequency_cap") is None else int(row["frequency_cap"])
                        if row_cap > cap:
                            policy_override_rejections += 1
                        row["frequency_cap"] = min(row_cap, cap)
                        row["fatigue_hold_threshold"] = min(
                            float(row.get("fatigue_hold_threshold", policy.get("fatigue_hold_threshold", 0.75))),
                            float(policy.get("fatigue_hold_threshold", 0.75)),
                        )
                        _apply_vulnerability_rule(row, policy)
                        row["reachable_channels"] = [channel for channel in config.get("channels", ["app_push", "email"])
                                                     if channel in row.get("channels_available", [])]
                        row["channel_allowed"] = bool(row["reachable_channels"])
                        decision = decide_for_subject(row, catalog=catalog, config=local_config)
                        doi_field = policy.get("double_opt_in", {}).get("field")
                        if doi_field is None:
                            decision["doi_basis"] = "upstream_assumed"
                        elif row.get(doi_field) is False:
                            decision = _null_subject_decision(row, config=local_config, catalog_version=catalog_version)
                            decision["reason_codes"] = ["double_opt_in_declined"]
                            decision["selected_reason_codes"] = ["double_opt_in_declined"]
                            group_field = policy["double_opt_in"]["review_group_field"]
                            declined_doi_group_keys.add(str(row.get(group_field) or row.get("subject_id")))
                        elif row.get(doi_field) is not True:
                            group_field = policy["double_opt_in"]["review_group_field"]
                            group_key = str(row.get(group_field) or row.get("subject_id"))
                            relevant_answer = None
                            if reviewed_source and row.get("subject_id") in reviewed_source.get("subjects_by_group", {}).get(group_key, []):
                                relevant_answer = next((answer for answer in reversed(reviewed_source["answers"])
                                                        if answer["group_key"] == group_key), None)
                            if relevant_answer and relevant_answer["decision"] == "yes":
                                decision["doi_basis"] = "review_approved"
                            elif relevant_answer and relevant_answer["decision"] == "no":
                                decision = _null_subject_decision(row, config=local_config, catalog_version=catalog_version)
                                decision["reason_codes"] = ["double_opt_in_denied_by_reviewer"]
                                decision["selected_reason_codes"] = ["double_opt_in_denied_by_reviewer"]
                            else:
                                decision["selected_status"] = "pending_doi_review"
                                decision["reason_codes"].append("double_opt_in_unverified")
                                decision["selected_reason_codes"].append("double_opt_in_unverified")
                                group = doi_review_groups.setdefault(group_key, {
                                    "group_key": group_key, "subject_count": 0, "example_subject_ids": [],
                                    "question": "Is a Double Opt-in existing?",
                                })
                                group["subject_count"] += 1
                                doi_subjects_by_group[group_key].append(str(row.get("subject_id")))
                                if len(group["example_subject_ids"]) < 5:
                                    group["example_subject_ids"].append(row.get("subject_id"))
                        if not row["reachable_channels"] and decision["selected_status"] != "pending_doi_review" and not set(decision["reason_codes"]) & {"double_opt_in_declined", "double_opt_in_denied_by_reviewer"}:
                            decision = _null_subject_decision(row, config=local_config, catalog_version=catalog_version)
                            decision["reason_codes"] = ["no_channel_available"]
                            decision["selected_reason_codes"] = ["no_channel_available"]
                        profiling = policy.get("consent", {})
                        if profiling.get("profiling_gate_enabled") and row.get(profiling.get("profiling_gate_field")) is not True and "double_opt_in_declined" not in decision["reason_codes"]:
                            decision = _null_subject_decision(row, config=local_config, catalog_version=catalog_version)
                            decision["reason_codes"] = ["profiling_consent_missing"]
                            decision["selected_reason_codes"] = ["profiling_consent_missing"]
                        if (decision.get("selected_action") == "no_action" and
                                decision.get("reason_codes") == ["no_action_wins_all_offers"] and
                                row.get("recent_nudge_count", 0) >= row["frequency_cap"]):
                            decision["reason_codes"] = ["frequency_cap_exceeded"]
                            decision["selected_reason_codes"] = ["frequency_cap_exceeded"]
                        decision["selected_channel"] = row["reachable_channels"][0] if row["reachable_channels"] and decision["selected_action"] != "no_action" else None
                        decision["governance_policy_version"] = policy.get("policy_version")
                        decision["experiment_group"] = row["experiment_group"]
                    else:
                        if row.get("offer_candidates") != []:
                            raise NotImplementedError("Phase 3 batch runner supports only empty offer_candidates")
                        decision = _null_subject_decision(row, config=config, catalog_version=catalog_version)
                    if row.get("subject_id") in erased_subjects:
                        decision = _null_subject_decision(row, config=local_config, catalog_version=catalog_version)
                        decision["reason_codes"] = ["consent_withdrawn"]
                        decision["selected_reason_codes"] = ["consent_withdrawn"]
                    selected_offer = catalog.get(str(decision.get("selected_offer_id"))) if isinstance(catalog, OfferCatalog) and decision.get("selected_offer_id") else None
                    if selected_offer is not None:
                        decision["valid_until"] = selected_offer.valid_until
                        decision["redemption_mode"] = selected_offer.redemption_mode
                    if (strict and config.get("mode") == "live" and decision.get("selected_action") != "no_action"
                            and decision.get("selected_status") != "pending_doi_review"
                            and row.get("subject_id") not in erased_subjects):
                        variant = approved_variant(decision, variants)
                        if variant is None:
                            decision["reason_codes"].append("no_approved_variant")
                            decision["selected_reason_codes"].append("no_approved_variant")
                            decisions_without_variant += 1
                            status = "partial"
                        else:
                            planned_at = str(config.get("run_timestamp") or now_iso())
                            append_manifest_and_event(decision, run_id=run_id, planned_at=planned_at,
                                                      variant=variant, outreach_dir=batch.outreach_dir)
                            decision["sent_at"] = planned_at
                    if row.get("candidate_error"):
                        decision["reason_codes"].append("candidate_fetch_failed")
                    output.write(json.dumps(decision, ensure_ascii=False, sort_keys=True) + "\n")
                    if outcome_store is not None:
                        log_rows.append(build_decision_log_row(
                            row, decision, run_id=run_id, subject_id=str(row.get("subject_id")),
                            recorded_at=str(config.get("run_timestamp") or now_iso()),
                        ))
                    rows_decided += 1
                    action = decision["selected_action"]
                    selected_by_action[action] = selected_by_action.get(action, 0) + 1
                    if decision.get("selected_offer_id"):
                        offer_id = decision["selected_offer_id"]
                        selected_by_offer[offer_id] = selected_by_offer.get(offer_id, 0) + 1
                    if action == "no_action" and decision["reason_codes"]:
                        reason = decision["reason_codes"][0]
                        no_action_reasons[reason] = no_action_reasons.get(reason, 0) + 1
                    sample_seen[action] += 1
                    group = sample_groups[action]
                    if len(group) < 25:
                        group.append(decision)
                    else:
                        slot = rng.randrange(sample_seen[action])
                        if slot < 25:
                            group[slot] = decision
                if outcome_store is not None and log_rows:
                    log_result = outcome_store.append_rows(log_rows)
                    if log_result["rejected"]:
                        status = "partial"
                    for subject_id in {row.subject_id for row in log_rows} & erased_subjects:
                        outcome_store.erase_subject(subject_id)
                if strict and rows_decided and candidate_fetch_failures / rows_decided > config.get("recommender", {}).get("max_failure_ratio", 0.05):
                    status = "aborted"
                    break
    if candidate_fetch_failures and status == "completed":
        status = "partial"
    sample = _stratified_sample(sample_groups, selected_by_action)
    anomaly_flags: list[str] = []
    if strict and rows_decided and history:
        previous = next((entry for entry in reversed(history) if entry.get("status") == "completed"), {})
        previous_share = previous.get("no_action_share")
        share = selected_by_action.get("no_action", 0) / rows_decided
        threshold = policy.get("anomaly_thresholds", {}).get("no_action_share_delta", 0.20)
        if previous_share is not None and abs(share - previous_share) > threshold:
            anomaly_flags.append("no_action_share_delta_exceeded")
    if status == "hold":
        anomaly_flags.extend(hold_reasons)
    if exposure_feedback_missing:
        anomaly_flags.append("exposure_feedback_missing")
    for group in doi_review_groups.values():
        group["share"] = group["subject_count"] / rows_decided if rows_decided else 0.0
        if group["share"] > 0.25:
            group["warning"] = "export_error_suspected"
    duration_s = round(monotonic() - started, 4)
    review_pack = _review_pack(
        run_id=run_id, status=status, rows_total=rows_total, rows_decided=rows_decided,
        selected_by_action=selected_by_action, selected_by_offer=selected_by_offer,
        no_action_reasons=no_action_reasons, candidate_fetch_failures=candidate_fetch_failures,
        duration_s=duration_s, catalog_version=catalog_version,
        sample=sample, config=local_config, report_row_limit=batch.report_row_limit,
        anomaly_flags=anomaly_flags, doi_review_groups=doi_review_groups,
        decisions_without_variant=decisions_without_variant,
        exposure_feedback_missing=exposure_feedback_missing,
        erased_subjects=erased_subjects,
    )
    review_path = Path(f"{output_path}.review.json")
    review_path.write_text(json.dumps(review_pack, ensure_ascii=False, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    markdown = render_markdown_report(review_pack["report"])
    markdown += f"\nGovernance-Policy: {policy.get('policy_version')}\n"
    Path(f"{output_path}.review.md").write_text(markdown, encoding="utf-8")
    if strict:
        store_doi_review_groups(doi_root, run_id=run_id,
                                groups=list(doi_review_groups.values()),
                                declined_group_keys=sorted(declined_doi_group_keys),
                                subjects_by_group=dict(doi_subjects_by_group))
    if strict and batch.decision_log_path is not None and status in {"completed", "partial"}:
        log_path = _runs_path(Path(batch.decision_log_path))
        log_path.parent.mkdir(parents=True, exist_ok=True)
        with log_path.open("a", encoding="utf-8") as log:
            log.write(json.dumps({"run_id": run_id, "campaign_id": config["campaign_id"],
                                  "mode": config["mode"], "status": status,
                                  "no_action_share": selected_by_action.get("no_action", 0) / rows_decided if rows_decided else 0.0},
                                 sort_keys=True) + "\n")
    return BatchResult(
        status=status,
        rows_total=rows_total,
        rows_decided=rows_decided,
        selected_by_action=selected_by_action,
        selected_by_offer=selected_by_offer,
        no_action_reasons=no_action_reasons,
        candidate_fetch_failures=candidate_fetch_failures,
        duration_s=duration_s,
        run_id=run_id,
        catalog_version=catalog_version,
        decision_model_version=DECISION_MODEL_VERSION,
        governance_policy_version=policy.get("policy_version"),
        review_pack=review_pack,
        experiment_group_source=dict(experiment_group_source),
        policy_override_rejections=policy_override_rejections,
        anomaly_flags=tuple(anomaly_flags),
        decisions_without_variant=decisions_without_variant,
        exposure_feedback_missing=list(exposure_feedback_missing),
    )
