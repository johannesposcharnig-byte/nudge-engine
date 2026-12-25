"""Build isolated BehavioralCase objects from normalized V2 sources."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
import hashlib
import json
from typing import Any
from uuid import uuid4

from .domain_v2 import AnalysisWindow, BehavioralCase, BehavioralObservation
from .input_adapters import NormalizedSource


@dataclass(frozen=True)
class CaseBuildRequest:
    target_behavior: str | None
    locale: str = "de"
    channel_options: tuple[str, ...] = ("email", "in_app", "push", "sms", "chat")
    brand_profile_ref: str = "brand_unconfigured"
    consent_by_subject: dict[str, str] = field(default_factory=dict)
    identity_status_by_subject: dict[str, str] = field(default_factory=dict)
    run_id: str | None = None
    engine_version: str = "v2-dev"


@dataclass(frozen=True)
class CaseBuildResult:
    status: str
    cases: list[BehavioralCase]
    clarification_questions: list[dict[str, str]]
    warnings: list[str]
    conflicts: list[dict[str, Any]]


def build_behavioral_cases(
    sources: list[NormalizedSource],
    request: CaseBuildRequest,
) -> CaseBuildResult:
    if not sources:
        return CaseBuildResult(
            status="data_required",
            cases=[],
            clarification_questions=[
                {"scope": "global", "question": "Provide at least one pseudonymized behavioral data source."}
            ],
            warnings=[],
            conflicts=[],
        )
    if not request.target_behavior or not request.target_behavior.strip():
        return CaseBuildResult(
            status="clarification_required",
            cases=[],
            clarification_questions=[
                {
                    "scope": "global",
                    "question": "Which measurable target behavior should the engine support?",
                }
            ],
            warnings=[],
            conflicts=[],
        )

    source_ids = [source.source_id for source in sources]
    if len(source_ids) != len(set(source_ids)):
        raise ValueError("Each normalized source_id must be unique within a case build.")
    for source in sources:
        security_status = str(source.security_review.get("security_status", "reject"))
        safe_to_reason = source.security_review.get("safe_to_reason") is True
        if security_status in {"hold", "reject"} or not safe_to_reason:
            raise ValueError(f"Source {source.source_id} did not pass the Security & Integrity Gate.")
        if source.provenance.get("source_id") != source.source_id:
            raise ValueError(f"Source {source.source_id} has inconsistent provenance identity.")
        mismatched_observations = [
            item.observation_id for item in source.observations if item.source_id != source.source_id
        ]
        if mismatched_observations:
            raise ValueError(
                f"Source {source.source_id} contains observations with a different source_id: "
                f"{mismatched_observations}"
            )

    observations_by_subject: dict[str, list[BehavioralObservation]] = {}
    provenance_by_subject: dict[str, dict[str, dict[str, Any]]] = {}
    warnings: list[str] = []
    for source in sources:
        warnings.extend(source.warnings)
        for observation in source.observations:
            observations_by_subject.setdefault(observation.subject_id, []).append(observation)
            provenance_by_subject.setdefault(observation.subject_id, {})[source.source_id] = dict(source.provenance)

    if not observations_by_subject:
        return CaseBuildResult(
            status="data_required",
            cases=[],
            clarification_questions=[
                {"scope": "global", "question": "The provided sources contain no usable observations."}
            ],
            warnings=sorted(set(warnings)),
            conflicts=[],
        )

    run_id = request.run_id or f"run_{uuid4().hex}"
    cases: list[BehavioralCase] = []
    questions: list[dict[str, str]] = []
    conflicts: list[dict[str, Any]] = []
    if request.brand_profile_ref == "brand_unconfigured":
        questions.append(
            {
                "scope": "global",
                "question": "Provide a BrandProfile before customer-facing content is approved.",
            }
        )

    for subject_id in sorted(observations_by_subject):
        observations = sorted(
            observations_by_subject[subject_id],
            key=lambda item: (_timestamp_sort_key(item.observed_at), item.source_id, item.observation_id),
        )
        conflicts.extend(_possible_duplicate_conflicts(subject_id, observations))
        consent_status = request.consent_by_subject.get(subject_id, "unknown")
        identity_status = request.identity_status_by_subject.get(subject_id, "unknown")
        if consent_status == "unknown":
            questions.append(
                {
                    "scope": subject_id,
                    "question": "Confirm purpose-specific consent before strategy selection or outreach.",
                }
            )
        if identity_status == "unknown":
            questions.append(
                {
                    "scope": subject_id,
                    "question": "Confirm that the pseudonymous subject identity is active and not deleted or expired.",
                }
            )
        source_provenance = [
            provenance_by_subject[subject_id][source_id]
            for source_id in sorted(provenance_by_subject[subject_id])
        ]
        schema_hash = _case_schema_hash(observations, source_provenance)
        cases.append(
            BehavioralCase(
                case_id=f"case_{hashlib.sha256(f'{run_id}|{subject_id}'.encode('utf-8')).hexdigest()[:16]}",
                subject_id=subject_id,
                profile_label=_profile_label(subject_id),
                target_behavior=request.target_behavior.strip(),
                target_behavior_status="confirmed",
                analysis_window=AnalysisWindow(
                    start=observations[0].observed_at,
                    end=observations[-1].observed_at,
                    timezone="source_timezones_preserved",
                ),
                locale=request.locale,
                channel_options=list(request.channel_options),
                brand_profile_ref=request.brand_profile_ref,
                consent_state={"status": consent_status, "identity_status": identity_status},
                data_provenance=source_provenance,
                observations=observations,
                patterns=[],
                states=[],
                tendencies=[],
                hypotheses=[],
                strategy_candidates=[],
                content_variants=[],
                variant_decision=None,
                decision_state="not_started",
                lineage={
                    "run_id": run_id,
                    "schema_hash": schema_hash,
                    "engine_version": request.engine_version,
                    "source_ids": sorted(provenance_by_subject[subject_id]),
                },
            )
        )

    return CaseBuildResult(
        status="review_required" if conflicts else "ready_with_questions" if questions else "ready",
        cases=cases,
        clarification_questions=questions,
        warnings=sorted(set(warnings)),
        conflicts=conflicts,
    )


def _profile_label(subject_id: str) -> str:
    suffix = hashlib.sha256(subject_id.encode("utf-8")).hexdigest()[:4].upper()
    return f"Profile P-{suffix}"


def _case_schema_hash(
    observations: list[BehavioralObservation],
    provenance: list[dict[str, Any]],
) -> str:
    signature = [
        *sorted({f"{item.source_type}:{item.event_type}" for item in observations}),
        *sorted(str(item.get("source_id")) for item in provenance),
    ]
    return hashlib.sha256("|".join(signature).encode("utf-8")).hexdigest()[:16]


def _possible_duplicate_conflicts(
    subject_id: str,
    observations: list[BehavioralObservation],
) -> list[dict[str, Any]]:
    signatures: dict[str, list[BehavioralObservation]] = {}
    for observation in observations:
        canonical_value = json.dumps(observation.value, sort_keys=True, default=str, separators=(",", ":"))
        value_hash = hashlib.sha256(canonical_value.encode("utf-8")).hexdigest()[:12]
        signature = f"{observation.observed_at}|{observation.event_type}|{value_hash}"
        signatures.setdefault(signature, []).append(observation)
    return [
        {
            "subject_id": subject_id,
            "conflict_type": "possible_duplicate_observation",
            "observation_ids": [item.observation_id for item in items],
            "source_ids": sorted({item.source_id for item in items}),
            "resolution_status": "review_required",
        }
        for items in signatures.values()
        if len(items) > 1
    ]


def _timestamp_sort_key(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))
