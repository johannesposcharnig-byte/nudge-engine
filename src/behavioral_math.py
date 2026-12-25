"""Transparent, uncalibrated scoring primitives for behavioral evidence."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
import math


PATTERN_MODEL_VERSION = "pattern_support_v1_expert_prior"


@dataclass(frozen=True)
class EvidencePoint:
    evidence_id: str
    observed_at: str
    source_id: str
    source_confidence: float
    supports: bool
    intensity: float | None = None

    def __post_init__(self) -> None:
        if not self.evidence_id or not self.source_id:
            raise ValueError("Evidence points require evidence_id and source_id.")
        _parse_time(self.observed_at)
        _unit_interval(self.source_confidence, "source_confidence")
        if self.intensity is not None:
            _unit_interval(self.intensity, "intensity")


@dataclass(frozen=True)
class PatternScoringConfig:
    frequency_target: int = 3
    source_diversity_target: int = 2
    half_life_days: float = 30.0
    weights: dict[str, float] = field(
        default_factory=lambda: {
            "frequency": 0.25,
            "recency": 0.20,
            "consistency": 0.20,
            "intensity": 0.15,
            "source_diversity": 0.20,
        }
    )
    contradiction_penalty: float = 0.35
    model_version: str = PATTERN_MODEL_VERSION
    calibration_status: str = "expert_prior_not_validated"

    def __post_init__(self) -> None:
        if self.frequency_target <= 0 or self.source_diversity_target <= 0:
            raise ValueError("Pattern scoring targets must be positive.")
        if not math.isfinite(self.half_life_days) or self.half_life_days <= 0:
            raise ValueError("half_life_days must be positive and finite.")
        expected = {"frequency", "recency", "consistency", "intensity", "source_diversity"}
        if set(self.weights) != expected:
            raise ValueError(f"Pattern scoring weights must contain exactly: {sorted(expected)}")
        if any(not math.isfinite(value) or value < 0 for value in self.weights.values()):
            raise ValueError("Pattern scoring weights must be finite and non-negative.")
        if not math.isclose(sum(self.weights.values()), 1.0, abs_tol=1e-9):
            raise ValueError("Pattern scoring weights must sum to 1.0.")
        if not math.isfinite(self.contradiction_penalty) or self.contradiction_penalty < 0:
            raise ValueError("contradiction_penalty must be finite and non-negative.")


@dataclass(frozen=True)
class PatternScore:
    support_score: float
    components: dict[str, float | None]
    contradiction_ratio: float
    supporting_count: int
    contradicting_count: int
    missing_components: list[str]
    model_version: str
    calibration_status: str
    is_probability: bool = False

    def as_dict(self) -> dict[str, object]:
        return {
            "support_score": self.support_score,
            "components": dict(self.components),
            "contradiction_ratio": self.contradiction_ratio,
            "supporting_count": self.supporting_count,
            "contradicting_count": self.contradicting_count,
            "missing_components": list(self.missing_components),
            "model_version": self.model_version,
            "calibration_status": self.calibration_status,
            "is_probability": self.is_probability,
        }


def temporal_decay(*, age_days: float, half_life_days: float) -> float:
    if not math.isfinite(age_days) or age_days < 0:
        raise ValueError("age_days must be finite and non-negative.")
    if not math.isfinite(half_life_days) or half_life_days <= 0:
        raise ValueError("half_life_days must be finite and positive.")
    return 0.5 ** (age_days / half_life_days)


def score_pattern(
    evidence: list[EvidencePoint],
    *,
    as_of: str,
    config: PatternScoringConfig | None = None,
) -> PatternScore:
    config = config or PatternScoringConfig()
    as_of_time = _parse_time(as_of)
    if not evidence:
        return PatternScore(
            support_score=0.0,
            components={name: None for name in config.weights},
            contradiction_ratio=0.0,
            supporting_count=0,
            contradicting_count=0,
            missing_components=sorted(config.weights),
            model_version=config.model_version,
            calibration_status=config.calibration_status,
        )

    weighted: list[tuple[EvidencePoint, float, float]] = []
    for point in evidence:
        observed_at = _parse_time(point.observed_at)
        age_seconds = (as_of_time - observed_at).total_seconds()
        if age_seconds < 0:
            raise ValueError("Evidence cannot occur after the pattern decision time.")
        decay = temporal_decay(age_days=age_seconds / 86400.0, half_life_days=config.half_life_days)
        weighted.append((point, decay, decay * point.source_confidence))

    supporting = [item for item in weighted if item[0].supports]
    contradicting = [item for item in weighted if not item[0].supports]
    supporting_mass = sum(weight for _, _, weight in supporting)
    contradicting_mass = sum(weight for _, _, weight in contradicting)
    total_mass = supporting_mass + contradicting_mass

    frequency = min(
        1.0,
        sum(point.source_confidence for point, _, _ in supporting) / config.frequency_target,
    )
    recency = _weighted_mean([(decay, quality) for _, decay, quality in supporting])
    consistency = supporting_mass / total_mass if total_mass else 0.0
    explicit_intensity = [
        (float(point.intensity), quality)
        for point, _, quality in supporting
        if point.intensity is not None
    ]
    intensity = _weighted_mean(explicit_intensity) if explicit_intensity else None
    source_diversity = min(
        1.0,
        len({point.source_id for point, _, _ in supporting}) / config.source_diversity_target,
    )
    contradiction_ratio = contradicting_mass / total_mass if total_mass else 0.0
    components: dict[str, float | None] = {
        "frequency": frequency,
        "recency": recency,
        "consistency": consistency,
        "intensity": intensity,
        "source_diversity": source_diversity,
    }
    available_weight = sum(
        config.weights[name] for name, value in components.items() if value is not None
    )
    positive_score = (
        sum(config.weights[name] * float(value) for name, value in components.items() if value is not None)
        / available_weight
        if available_weight
        else 0.0
    )
    final_score = max(0.0, min(1.0, positive_score - config.contradiction_penalty * contradiction_ratio))
    return PatternScore(
        support_score=final_score,
        components=components,
        contradiction_ratio=contradiction_ratio,
        supporting_count=len(supporting),
        contradicting_count=len(contradicting),
        missing_components=sorted(name for name, value in components.items() if value is None),
        model_version=config.model_version,
        calibration_status=config.calibration_status,
    )


def _weighted_mean(values: list[tuple[float, float]]) -> float:
    total_weight = sum(weight for _, weight in values)
    if total_weight <= 0:
        return 0.0
    return sum(value * weight for value, weight in values) / total_weight


def _parse_time(value: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (AttributeError, ValueError) as exc:
        raise ValueError("Timestamp must be valid ISO-8601.") from exc
    if parsed.tzinfo is None:
        raise ValueError("Timestamp must include a timezone.")
    return parsed


def _unit_interval(value: float, field_name: str) -> None:
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not math.isfinite(float(value))
        or not 0.0 <= float(value) <= 1.0
    ):
        raise ValueError(f"{field_name} must be a finite number in [0, 1].")
