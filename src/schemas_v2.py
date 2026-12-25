"""Serialization helpers for versioned BehavioralCase domain objects."""

from __future__ import annotations

from dataclasses import asdict
import json
from typing import Any

from .domain_v2 import (
    AnalysisWindow,
    BehavioralCase,
    BehavioralHypothesis,
    BehavioralObservation,
    BehavioralPattern,
    BehavioralState,
    BehavioralTendency,
    ContentVariant,
    EffectEvidence,
    StrategyCandidate,
    VariantDecision,
)


def behavioral_case_to_dict(case: BehavioralCase) -> dict[str, Any]:
    payload = asdict(case)
    # Frozen dataclasses can still contain mutated lists and dictionaries.
    # Reconstructing here re-runs all invariants at the serialization boundary.
    behavioral_case_from_dict(payload)
    return payload


def behavioral_case_to_json(case: BehavioralCase) -> str:
    return json.dumps(behavioral_case_to_dict(case), sort_keys=True, separators=(",", ":"))


def behavioral_case_from_json(payload: str) -> BehavioralCase:
    parsed = json.loads(payload)
    if not isinstance(parsed, dict):
        raise ValueError("BehavioralCase JSON must contain an object.")
    return behavioral_case_from_dict(parsed)


def behavioral_case_from_dict(payload: dict[str, Any]) -> BehavioralCase:
    data = dict(payload)
    data["analysis_window"] = AnalysisWindow(**dict(data["analysis_window"]))
    data["observations"] = [BehavioralObservation(**dict(item)) for item in data.get("observations", [])]
    data["patterns"] = [BehavioralPattern(**dict(item)) for item in data.get("patterns", [])]
    data["states"] = [BehavioralState(**dict(item)) for item in data.get("states", [])]
    data["tendencies"] = [BehavioralTendency(**dict(item)) for item in data.get("tendencies", [])]
    data["hypotheses"] = [BehavioralHypothesis(**dict(item)) for item in data.get("hypotheses", [])]

    candidates = []
    for item in data.get("strategy_candidates", []):
        candidate = dict(item)
        candidate["effect_evidence"] = EffectEvidence(**dict(candidate["effect_evidence"]))
        candidates.append(StrategyCandidate(**candidate))
    data["strategy_candidates"] = candidates
    data["content_variants"] = [ContentVariant(**dict(item)) for item in data.get("content_variants", [])]

    variant_decision = data.get("variant_decision")
    data["variant_decision"] = VariantDecision(**dict(variant_decision)) if variant_decision else None
    return BehavioralCase(**data)
