"""Minimal, governed evidence packs for V2 model-backed roles."""

from __future__ import annotations

from dataclasses import InitVar, dataclass, fields
import hashlib
import json
import re
from typing import Any

from .domain_v2 import BehavioralCase
from .schemas_v2 import behavioral_case_to_dict
from .security import leonidas_security_review


EVIDENCE_PACK_VERSION = "behavioral_evidence_pack.v1"
SUPPORTED_ROLES = {"behavioral_evidence_analyst"}
DEFAULT_MAX_OBSERVATIONS = 20
MAX_OBSERVATIONS_LIMIT = 50
MAX_DERIVED_ITEMS_PER_TYPE = 20
MAX_SOURCE_METADATA_ITEMS = 20
MAX_SERIALIZED_PACK_CHARS = 30000
_SAFE_TOKEN = re.compile(r"^[A-Za-z0-9_.:/+-]{1,64}$")
_SOURCE_METADATA_KEYS = {
    "source_id",
    "source_type",
    "validation_status",
    "evidence_level",
    "source_confidence",
    "lifecycle_status",
    "retrieval_method",
}
_PACK_BUILDER_AUTHORITY = object()


class EvidencePackError(ValueError):
    """Raised when a case cannot safely cross the model boundary."""


class _FrozenDict(dict[str, Any]):
    def __init__(self, values: dict[str, Any]) -> None:
        dict.__init__(self, {str(key): _freeze_value(value) for key, value in values.items()})

    def _immutable(self, *args: Any, **kwargs: Any) -> None:
        raise TypeError("evidence pack values are immutable")

    __setitem__ = _immutable
    __delitem__ = _immutable
    clear = _immutable
    pop = _immutable
    popitem = _immutable
    setdefault = _immutable
    update = _immutable


def _freeze_value(value: Any) -> Any:
    if isinstance(value, dict):
        return _FrozenDict(value)
    if isinstance(value, (list, tuple)):
        return tuple(_freeze_value(item) for item in value)
    if value is None or isinstance(value, (str, bool, int, float)):
        return value
    raise EvidencePackError(f"Evidence pack contains unsupported value type: {type(value).__name__}")


def _thaw_value(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(key): _thaw_value(item) for key, item in value.items()}
    if isinstance(value, tuple):
        return [_thaw_value(item) for item in value]
    return value


@dataclass(frozen=True)
class BehavioralEvidencePack:
    pack_version: str
    pack_id: str
    role: str
    case_id: str
    subject_id: str
    case_snapshot_hash: str
    target_behavior: str
    locale: str
    analysis_window: dict[str, str]
    consent_summary: dict[str, str]
    observations: tuple[dict[str, Any], ...]
    patterns: tuple[dict[str, Any], ...]
    states: tuple[dict[str, Any], ...]
    tendencies: tuple[dict[str, Any], ...]
    existing_hypotheses: tuple[dict[str, Any], ...]
    source_metadata: tuple[dict[str, Any], ...]
    claim_permissions: dict[str, Any]
    customer_model_policy: dict[str, Any]
    context_budget: dict[str, Any]
    exclusions: tuple[dict[str, str], ...]
    blockers: tuple[str, ...]
    clarification_questions: tuple[str, ...]
    security_review: dict[str, Any]
    dispatch_allowed: bool
    integrity_hash: str
    builder_authority: InitVar[object | None] = None

    def __post_init__(self, builder_authority: object | None) -> None:
        if builder_authority is not _PACK_BUILDER_AUTHORITY:
            raise EvidencePackError("Evidence packs must be created by the governed builder.")
        if self.pack_version != EVIDENCE_PACK_VERSION:
            raise EvidencePackError("Unsupported evidence pack version.")
        if self.role not in SUPPORTED_ROLES:
            raise EvidencePackError("Unsupported evidence pack role.")
        for field_name in (
            "analysis_window",
            "consent_summary",
            "claim_permissions",
            "customer_model_policy",
            "context_budget",
            "security_review",
        ):
            object.__setattr__(self, field_name, _freeze_value(getattr(self, field_name)))
        for field_name in (
            "observations",
            "patterns",
            "states",
            "tendencies",
            "existing_hypotheses",
            "source_metadata",
            "exclusions",
        ):
            object.__setattr__(self, field_name, tuple(_freeze_value(item) for item in getattr(self, field_name)))
        expected = _pack_integrity_hash(self.as_dict(include_integrity=False))
        if self.integrity_hash != expected:
            raise EvidencePackError("Evidence pack integrity hash is invalid.")

    def as_dict(self, *, include_integrity: bool = True) -> dict[str, Any]:
        payload = {field.name: _thaw_value(getattr(self, field.name)) for field in fields(self)}
        if not include_integrity:
            payload.pop("integrity_hash", None)
        return payload

    def validate_for_dispatch(self) -> None:
        expected = _pack_integrity_hash(self.as_dict(include_integrity=False))
        if self.integrity_hash != expected:
            raise EvidencePackError("Evidence pack changed after governance review.")
        expected_dispatch = not self.blockers and self.security_review.get("safe_to_reason") is True
        if self.dispatch_allowed is not expected_dispatch:
            raise EvidencePackError("Evidence pack dispatch authority is inconsistent with its gates.")
        outbound = self.as_dict()
        outbound.pop("security_review", None)
        review = leonidas_security_review(
            {
                "external_content": outbound,
                "source_metadata": {item["source_id"]: item for item in outbound["source_metadata"]},
            }
        )
        if review.safe_to_reason is not True:
            raise EvidencePackError("Evidence pack failed dispatch-time Security & Integrity review.")


def build_behavioral_evidence_pack(
    case: BehavioralCase,
    *,
    role: str = "behavioral_evidence_analyst",
    max_observations: int = DEFAULT_MAX_OBSERVATIONS,
) -> BehavioralEvidencePack:
    """Build a pre-treatment-only provider payload from a validated snapshot."""

    if role not in SUPPORTED_ROLES:
        raise EvidencePackError(f"Unsupported V2 evidence-pack role: {role}")
    if (
        isinstance(max_observations, bool)
        or not isinstance(max_observations, int)
        or not 1 <= max_observations <= MAX_OBSERVATIONS_LIMIT
    ):
        raise EvidencePackError(
            f"max_observations must be an integer between 1 and {MAX_OBSERVATIONS_LIMIT}."
        )

    snapshot = behavioral_case_to_dict(case)
    canonical_snapshot = json.dumps(snapshot, sort_keys=True, separators=(",", ":"), default=str)
    snapshot_hash = hashlib.sha256(canonical_snapshot.encode("utf-8")).hexdigest()
    pre_observations = [item for item in snapshot["observations"] if item["pre_or_post_treatment"] == "pre"]
    pre_ids = {item["observation_id"] for item in pre_observations}
    required_ids = _required_pre_observation_ids(snapshot, pre_ids)

    blockers: list[str] = []
    questions: list[str] = []
    exclusions: list[dict[str, str]] = []
    reference_blockers = _derived_reference_blockers(snapshot, pre_ids)
    if reference_blockers:
        blockers.extend(reference_blockers)
        questions.append("Rebuild derived objects from the validated pre-treatment evidence graph.")
    for item in snapshot["observations"]:
        if item["pre_or_post_treatment"] != "pre":
            exclusions.append(
                {
                    "evidence_id": item["observation_id"],
                    "reason": f"excluded_{item['pre_or_post_treatment']}_treatment_phase",
                }
            )
    unavailable_required = sorted(required_ids - pre_ids)
    if unavailable_required:
        blockers.append("derived_evidence_references_non_pre_observation")
        questions.append("Rebuild derived patterns from explicitly pre-treatment observations only.")
    if not pre_observations:
        blockers.append("no_pre_treatment_evidence")
        questions.append("Provide or label admissible pre-treatment observations before agent analysis.")
    if len(required_ids) > max_observations:
        blockers.append("required_evidence_exceeds_context_budget")
        questions.append("Increase the reviewed context budget or reduce the derived evidence scope.")

    selected = _select_observations(pre_observations, required_ids, max_observations)
    omitted_ids = sorted(pre_ids - {item["observation_id"] for item in selected})
    exclusions.extend({"evidence_id": item_id, "reason": "context_budget"} for item_id in omitted_ids)
    safe_observations = tuple(_safe_observation(item) for item in selected)
    if len(snapshot["data_provenance"]) > MAX_SOURCE_METADATA_ITEMS:
        blockers.append("source_metadata_exceeds_context_budget")
    source_metadata = tuple(
        _safe_source_metadata(item) for item in snapshot["data_provenance"][:MAX_SOURCE_METADATA_ITEMS]
    )
    bounded_collections: dict[str, tuple[dict[str, Any], ...]] = {}
    for collection_name, sanitizer in (
        ("patterns", _safe_derived_item),
        ("states", _safe_derived_item),
        ("tendencies", _safe_derived_item),
        ("hypotheses", _safe_hypothesis),
    ):
        values = snapshot[collection_name]
        if len(values) > MAX_DERIVED_ITEMS_PER_TYPE:
            blockers.append(f"{collection_name}_exceeds_context_budget")
        bounded_collections[collection_name] = tuple(
            sanitizer(item) for item in values[:MAX_DERIVED_ITEMS_PER_TYPE]
        )

    pack_payload = {
        "pack_version": EVIDENCE_PACK_VERSION,
        "role": role,
        "case_id": snapshot["case_id"],
        "subject_id": snapshot["subject_id"],
        "case_snapshot_hash": snapshot_hash,
        "target_behavior": snapshot["target_behavior"],
        "locale": snapshot["locale"],
        "analysis_window": snapshot["analysis_window"],
        "consent_summary": {
            "status": str(snapshot["consent_state"].get("status", "unknown")),
            "identity_status": str(snapshot["consent_state"].get("identity_status", "unknown")),
        },
        "observations": safe_observations,
        "patterns": bounded_collections["patterns"],
        "states": bounded_collections["states"],
        "tendencies": bounded_collections["tendencies"],
        "existing_hypotheses": bounded_collections["hypotheses"],
        "source_metadata": source_metadata,
        "claim_permissions": {
            "allowed": ["observed", "data_inferred", "behavioral_hypothesis", "unknown"],
            "forbidden": [
                "causal_effect_without_identification",
                "effectiveness_without_outcome_evidence",
                "significance_without_complete_95_percent_ci",
                "personality_diagnosis",
                "hidden_belief_as_observed_fact",
            ],
            "effect_evidence_status": "unknown",
        },
        "customer_model_policy": {
            "active_frameworks": ["com_b"],
            "measured_signal_only": ["tipi_big_five"],
            "blocked_runtime_models": [
                "ipip_big_five",
                "regulatory_focus",
                "zukunftsinstitut_lifestyles",
                "inferred_big_five_from_digital_traces",
            ],
            "trait_proxy_ranking_cap": 0.10,
        },
        "context_budget": {
            "mode": "minimal_evidence_pack",
            "max_observations": max_observations,
            "available_pre_observations": len(pre_observations),
            "selected_observations": len(selected),
            "omitted_pre_observations": len(omitted_ids),
            "full_context_allowed": False,
            "max_derived_items_per_type": MAX_DERIVED_ITEMS_PER_TYPE,
            "max_source_metadata_items": MAX_SOURCE_METADATA_ITEMS,
            "max_serialized_pack_chars": MAX_SERIALIZED_PACK_CHARS,
        },
        "exclusions": tuple(exclusions),
        "blockers": tuple(dict.fromkeys(blockers)),
        "clarification_questions": tuple(dict.fromkeys(questions)),
    }
    serialized_pack_chars = len(
        json.dumps(pack_payload, sort_keys=True, separators=(",", ":"), default=str)
    )
    pack_payload["context_budget"]["serialized_pack_chars"] = serialized_pack_chars
    if serialized_pack_chars > MAX_SERIALIZED_PACK_CHARS:
        blockers.append("serialized_context_exceeds_budget")
    security_review = leonidas_security_review(
        {
            "external_content": pack_payload,
            "source_metadata": {item["source_id"]: item for item in source_metadata},
        }
    ).as_dict()
    if security_review["safe_to_reason"] is not True:
        blockers.append("security_integrity_gate_failed")

    blockers = list(dict.fromkeys(blockers))
    pack_id = "pack_" + hashlib.sha256(
        f"{snapshot_hash}|{role}|{max_observations}".encode("utf-8")
    ).hexdigest()[:16]
    constructor_payload = {
        "pack_version": EVIDENCE_PACK_VERSION,
        "pack_id": pack_id,
        "role": role,
        "case_id": snapshot["case_id"],
        "subject_id": snapshot["subject_id"],
        "case_snapshot_hash": snapshot_hash,
        "target_behavior": snapshot["target_behavior"],
        "locale": snapshot["locale"],
        "analysis_window": dict(snapshot["analysis_window"]),
        "consent_summary": dict(pack_payload["consent_summary"]),
        "observations": safe_observations,
        "patterns": pack_payload["patterns"],
        "states": pack_payload["states"],
        "tendencies": pack_payload["tendencies"],
        "existing_hypotheses": pack_payload["existing_hypotheses"],
        "source_metadata": source_metadata,
        "claim_permissions": dict(pack_payload["claim_permissions"]),
        "customer_model_policy": dict(pack_payload["customer_model_policy"]),
        "context_budget": dict(pack_payload["context_budget"]),
        "exclusions": tuple(exclusions),
        "blockers": tuple(blockers),
        "clarification_questions": tuple(dict.fromkeys(questions)),
        "security_review": security_review,
        "dispatch_allowed": not blockers and security_review["safe_to_reason"] is True,
    }
    integrity_hash = _pack_integrity_hash(constructor_payload)
    return BehavioralEvidencePack(
        **constructor_payload,
        integrity_hash=integrity_hash,
        builder_authority=_PACK_BUILDER_AUTHORITY,
    )


def _pack_integrity_hash(payload: dict[str, Any]) -> str:
    canonical = json.dumps(
        _thaw_value(payload),
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _required_pre_observation_ids(snapshot: dict[str, Any], pre_ids: set[str]) -> set[str]:
    pattern_ids = {item["pattern_id"] for item in snapshot["patterns"]}
    state_ids = {item["state_id"] for item in snapshot["states"]}
    tendency_ids = {item["tendency_id"] for item in snapshot["tendencies"]}
    derived_ids = pattern_ids | state_ids | tendency_ids
    required: set[str] = set()
    for pattern in snapshot["patterns"]:
        required.update(str(item) for item in pattern.get("supporting_observation_ids", []))
        required.update(str(item) for item in pattern.get("contradicting_observation_ids", []))
    for item in (*snapshot["states"], *snapshot["tendencies"]):
        required.update(str(value) for value in item.get("contradicted_by", []))
    for hypothesis in snapshot["hypotheses"]:
        for value in (*hypothesis.get("supporting_evidence", []), *hypothesis.get("counterevidence", [])):
            if value not in derived_ids:
                required.add(str(value))
    return required & pre_ids


def _derived_reference_blockers(snapshot: dict[str, Any], pre_ids: set[str]) -> list[str]:
    blockers: list[str] = []
    pattern_ids = {str(item["pattern_id"]) for item in snapshot["patterns"]}
    state_ids = {str(item["state_id"]) for item in snapshot["states"]}
    tendency_ids = {str(item["tendency_id"]) for item in snapshot["tendencies"]}
    authoritative_ids = pre_ids | pattern_ids | state_ids | tendency_ids

    for pattern in snapshot["patterns"]:
        supporting = {str(item) for item in pattern.get("supporting_observation_ids", [])}
        counter = {str(item) for item in pattern.get("contradicting_observation_ids", [])}
        if supporting & counter:
            blockers.append("pattern_support_counter_overlap")
        if not (supporting | counter) <= pre_ids:
            blockers.append("pattern_references_non_pre_observation")

    for kind, values in (("state", snapshot["states"]), ("tendency", snapshot["tendencies"])):
        for item in values:
            supporting = {str(value) for value in item.get("supported_by", [])}
            counter = {str(value) for value in item.get("contradicted_by", [])}
            if not supporting <= pattern_ids:
                blockers.append(f"{kind}_references_unknown_pattern")
            if not counter <= pre_ids:
                blockers.append(f"{kind}_references_non_pre_observation")

    for hypothesis in snapshot["hypotheses"]:
        supporting = {str(item) for item in hypothesis.get("supporting_evidence", [])}
        counter = {str(item) for item in hypothesis.get("counterevidence", [])}
        if supporting & counter:
            blockers.append("hypothesis_support_counter_overlap")
        if not (supporting | counter) <= authoritative_ids:
            blockers.append("hypothesis_references_unvalidated_evidence")
    return list(dict.fromkeys(blockers))


def _select_observations(
    observations: list[dict[str, Any]],
    required_ids: set[str],
    maximum: int,
) -> list[dict[str, Any]]:
    by_id = {item["observation_id"]: item for item in observations}
    required = [by_id[item_id] for item_id in sorted(required_ids) if item_id in by_id]
    remaining = [item for item in observations if item["observation_id"] not in required_ids]
    remaining.sort(key=lambda item: (item["observed_at"], item["observation_id"]), reverse=True)
    selected = [*required, *remaining[: max(0, maximum - len(required))]]
    return sorted(selected[:maximum], key=lambda item: (item["observed_at"], item["observation_id"]))


def _safe_observation(item: dict[str, Any]) -> dict[str, Any]:
    return {
        "observation_id": item["observation_id"],
        "source_id": item["source_id"],
        "source_type": item["source_type"],
        "observed_at": item["observed_at"],
        "event_type": _safe_token_or_redacted(item["event_type"]),
        "value": _safe_structured_value(item["value"]),
        "source_confidence": item["source_confidence"],
        "validation_status": item["validation_status"],
        "evidence_level": item["evidence_level"],
        "pre_or_post_treatment": item["pre_or_post_treatment"],
        "journey_step": _safe_token_or_redacted(item.get("journey_step")),
        "content_excerpt_ref": _safe_token_or_redacted(item.get("content_excerpt_ref")),
    }


def _safe_structured_value(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(key): _safe_structured_value(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_safe_structured_value(item) for item in value]
    if isinstance(value, str):
        return value if _SAFE_TOKEN.fullmatch(value) else {"redacted_unstructured_text": True}
    if value is None or isinstance(value, (bool, int, float)):
        return value
    return {"redacted_unsupported_value": True}


def _safe_token_or_redacted(value: Any) -> str | None:
    if value is None:
        return None
    candidate = str(value)
    return candidate if _SAFE_TOKEN.fullmatch(candidate) else "redacted"


def _safe_source_metadata(item: dict[str, Any]) -> dict[str, Any]:
    safe: dict[str, Any] = {}
    for key in sorted(_SOURCE_METADATA_KEYS):
        if key not in item:
            continue
        value = item[key]
        if value is None or isinstance(value, (bool, int, float)):
            safe[key] = value
        else:
            safe[key] = _safe_token_or_redacted(value)
    return safe


def _safe_derived_item(item: dict[str, Any]) -> dict[str, Any]:
    token_fields = {
        "pattern_id",
        "state_id",
        "tendency_id",
        "pattern_type",
        "state_type",
        "tendency_type",
        "window_start",
        "window_end",
        "as_of",
        "claim_type",
        "calibration_status",
    }
    id_list_fields = {
        "supporting_observation_ids",
        "contradicting_observation_ids",
        "supported_by",
        "contradicted_by",
    }
    numeric_fields = {"support_score", "level", "uncertainty"}
    safe: dict[str, Any] = {}
    for key in sorted(token_fields):
        if key in item:
            safe[key] = _safe_token_or_redacted(item[key])
    for key in sorted(id_list_fields):
        if key in item:
            safe[key] = [_safe_token_or_redacted(value) for value in item[key]]
    for key in sorted(numeric_fields):
        if key in item:
            safe[key] = item[key]
    if "is_trait_proxy" in item:
        safe["is_trait_proxy"] = bool(item["is_trait_proxy"])
    return safe


def _safe_hypothesis(item: dict[str, Any]) -> dict[str, Any]:
    token_fields = {"hypothesis_id", "category", "mece_group", "claim_type", "status"}
    id_list_fields = {"supporting_evidence", "counterevidence", "alternative_hypothesis_ids"}
    safe = {
        key: _safe_token_or_redacted(item[key])
        for key in sorted(token_fields)
        if key in item
    }
    for key in sorted(id_list_fields):
        if key in item:
            safe[key] = [_safe_token_or_redacted(value) for value in item[key]]
    return safe
