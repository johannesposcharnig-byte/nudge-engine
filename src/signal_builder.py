"""Deterministic transaction-history features from architecture spec section 3.5."""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from statistics import median
from typing import Any, Iterable
from zoneinfo import ZoneInfo

from .behavioral_math import temporal_decay


SIGNAL_BUILDER_VERSION = "signal_builder_v1_expert_prior_not_validated"
KNOWN_EVENT_TYPES = {
    "purchase", "deposit", "offer_received", "offer_clicked",
    "offer_redeemed", "nudge_sent", "preference_stated", "consent_withdrawn",
}
REQUIRED_VALUE_FIELDS = {
    "purchase": ("merchant_id", "category", "amount"),
    "deposit": ("amount",),
    "offer_received": ("offer_id", "merchant_id"),
    "offer_clicked": ("offer_id",),
    "offer_redeemed": ("offer_id", "merchant_id"),
    "nudge_sent": ("method",),
    "preference_stated": ("categories",),
    "consent_withdrawn": (),
}


@dataclass(frozen=True)
class SignalBuilderConfig:
    as_of: str
    target_category: str
    target_merchant_id: str | None
    recent_window_days: int = 90
    exposure_window: str = "calendar_month"
    half_life_days: float = 30.0
    frequency_target: int = 3
    trust_recency_days: int = 180
    peer_group_min_size: int = 50
    frequency_cap: int = 3
    no_action_baseline: dict[str, Any] | None = None
    natural_progress_prior: float = 0.42
    timezone: str = "Europe/Berlin"
    max_merchants_per_subject: int = 5

    def __post_init__(self) -> None:
        _time(self.as_of)
        ZoneInfo(self.timezone)
        if self.exposure_window != "calendar_month":
            raise ValueError("exposure_window must be calendar_month")
        if min(self.recent_window_days, self.frequency_target, self.trust_recency_days,
               self.peer_group_min_size, self.frequency_cap, self.max_merchants_per_subject) <= 0:
            raise ValueError("SignalBuilderConfig counts and windows must be positive")
        if self.half_life_days <= 0 or not 0 <= self.natural_progress_prior <= 1:
            raise ValueError("Invalid half_life_days or natural_progress_prior")


@dataclass(frozen=True)
class PeerStats:
    groups: dict[str, dict[str, Any]]


@dataclass(frozen=True)
class SignalVector:
    subject_id: str
    signals: dict[str, Any]
    signal_derivations: dict[str, dict[str, Any]]
    ignored_event_types: dict[str, int]
    peer_features: dict[str, Any] = field(repr=False)

    def as_row(self) -> dict[str, Any]:
        return {
            "subject_id": self.subject_id,
            **{key: round(value, 4) if isinstance(value, float) else value
               for key, value in self.signals.items()},
            "signal_builder_version": SIGNAL_BUILDER_VERSION,
            "signal_derivations": {key: dict(value) for key, value in self.signal_derivations.items()},
            "ignored_event_types": dict(self.ignored_event_types),
        }

    def as_peer_row(self) -> dict[str, Any]:
        """Pass-one aggregate input; no event history or direct identity leaves this object."""
        return dict(self.peer_features)


def _time(value: str) -> datetime:
    parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("observed_at and as_of require a timezone")
    return parsed.astimezone(timezone.utc)


def _field(observation: Any, name: str) -> Any:
    return observation.get(name) if isinstance(observation, dict) else getattr(observation, name)


def _value(observation: Any, kind: str) -> dict[str, Any]:
    value = _field(observation, "value")
    if isinstance(value, dict):
        return value
    scalar_fields = {
        "deposit": "amount",
        "offer_clicked": "offer_id",
        "nudge_sent": "method",
        "preference_stated": "categories",
    }
    return {scalar_fields[kind]: value} if kind in scalar_fields else {}


def _clip01(value: float) -> float:
    return max(0.0, min(1.0, float(value)))


def _windowed(events: list[tuple[datetime, dict[str, Any]]], as_of: datetime, days: int) -> list[tuple[datetime, dict[str, Any]]]:
    start = as_of - timedelta(days=days)
    return [(when, row) for when, row in events if start <= when <= as_of]


def _weighted_count(events: list[tuple[datetime, dict[str, Any]]], as_of: datetime, half_life: float) -> float:
    return sum(temporal_decay(age_days=(as_of - when).total_seconds() / 86400, half_life_days=half_life)
               for when, _ in events)


def _matched_exposures(
    exposures: list[tuple[datetime, dict[str, Any]]],
    actions: list[tuple[datetime, dict[str, Any]]],
    *, max_days: int | None = None,
) -> set[int]:
    """Attribute each action to the latest preceding exposure of its offer."""
    matched: set[int] = set()
    for action_time, action in actions:
        offer_id = action.get("offer_id")
        candidates = [
            (index, exposed_at) for index, (exposed_at, exposure) in enumerate(exposures)
            if offer_id is not None and exposure.get("offer_id") == offer_id
            and exposed_at <= action_time
            and (max_days is None or action_time <= exposed_at + timedelta(days=max_days))
        ]
        if candidates:
            matched.add(max(candidates, key=lambda item: (item[1], item[0]))[0])
    return matched


def build_signal_vector(
    observations: list[dict], *, config: SignalBuilderConfig, peer_stats: PeerStats | None,
) -> SignalVector:
    """Derive only evidenced fields; unknown event types are counted, not interpreted."""
    if not observations:
        raise ValueError("At least one observation is required to identify the subject")
    subject_ids = {_field(item, "subject_id") for item in observations}
    if len(subject_ids) != 1:
        raise ValueError("Observations must belong to one subject")
    subject_id = next(iter(subject_ids))
    as_of = _time(config.as_of)
    ignored: Counter[str] = Counter()
    events: dict[str, list[tuple[datetime, dict[str, Any]]]] = defaultdict(list)
    for observation in observations:
        kind = str(_field(observation, "event_type"))
        if kind not in KNOWN_EVENT_TYPES:
            ignored[kind] += 1
            continue
        when = _time(_field(observation, "observed_at"))
        if when <= as_of:
            value = _value(observation, kind)
            missing = [key for key in REQUIRED_VALUE_FIELDS[kind]
                       if value.get(key) is None or value.get(key) == ""]
            if missing:
                raise ValueError(f"{kind} is missing required value fields: {missing}")
            if kind == "preference_stated" and (
                not isinstance(value["categories"], list)
                or not all(isinstance(item, str) for item in value["categories"])
            ):
                raise ValueError("preference_stated.categories must be list[str]")
            events[kind].append((when, value))
    for rows in events.values():
        rows.sort(key=lambda item: item[0])

    recent = {kind: _windowed(rows, as_of, config.recent_window_days) for kind, rows in events.items()}
    purchases = recent.get("purchase", [])
    target_purchases = [(when, value) for when, value in purchases if value.get("category") == config.target_category]
    target_count = _weighted_count(target_purchases, as_of, config.half_life_days)
    activation_gap = _clip01(1 - min(1.0, target_count / config.frequency_target))
    signals: dict[str, Any] = {}
    derivations: dict[str, dict[str, Any]] = {}

    def add(name: str, value: Any, derivation: str, count: int, days: int, **detail: Any) -> None:
        signals[name] = value
        derivations[name] = {"derivation": derivation, "evidence_count": count, "window_days": days, **detail}

    withdrawn_count = len(events.get("consent_withdrawn", []))
    add("consent_withdrawn", withdrawn_count > 0, "consent_withdrawn_event",
        withdrawn_count, 0)

    add("activation_gap", activation_gap, "1-min(1,decayed_purchase_count/frequency_target)",
        len(target_purchases), config.recent_window_days)
    add("progress_made", 1 - activation_gap, "1-activation_gap", len(target_purchases), config.recent_window_days)

    exposures = recent.get("offer_received", [])
    redemptions = recent.get("offer_redeemed", [])
    if len(exposures) >= 3:
        matched = _matched_exposures(exposures, redemptions)
        weights = [temporal_decay(age_days=(as_of - when).total_seconds() / 86400,
                                  half_life_days=config.half_life_days) for when, _ in exposures]
        baseline = sum(weights[index] for index in matched) / sum(weights)
        source = "own_redemption_rate"
        count = len(exposures)
    elif config.no_action_baseline is not None and config.no_action_baseline.get("mean_outcome") is not None:
        baseline = float(config.no_action_baseline["mean_outcome"])
        source, count = "campaign_baseline", 0
    else:
        baseline = config.natural_progress_prior
        source, count = "policy_prior", 0
    add("baseline_activation_score", _clip01(baseline), "weighted_redemption_rate_or_baseline_or_prior",
        count, config.recent_window_days, natural_progress_source=source)

    merchant_counts: dict[str, float] = defaultdict(float)
    category_counts: dict[str, float] = defaultdict(float)
    for when, value in purchases:
        weight = temporal_decay(age_days=(as_of - when).total_seconds() / 86400,
                                half_life_days=config.half_life_days)
        if value.get("category"):
            category_counts[str(value["category"])] += weight
        if value.get("category") == config.target_category and value.get("merchant_id"):
            merchant_counts[str(value["merchant_id"])] += weight
    own_merchants = [merchant for merchant, _ in sorted(merchant_counts.items(), key=lambda item: (-item[1], item[0]))
                     [:config.max_merchants_per_subject]]
    add("own_merchants", own_merchants, "top_weighted_merchants_in_target_category", len(target_purchases),
        config.recent_window_days)

    local_month = as_of.astimezone(ZoneInfo(config.timezone)).strftime("%Y-%m")
    contacts = events.get("nudge_sent", []) + events.get("offer_received", [])
    recent_nudge_count = sum(when.astimezone(ZoneInfo(config.timezone)).strftime("%Y-%m") == local_month
                             for when, _ in contacts)
    add("recent_nudge_count", recent_nudge_count, "calendar_month_contact_count", recent_nudge_count, 0)
    exposure_norm = _clip01(recent_nudge_count / config.frequency_cap)
    add("recent_exposure_norm", exposure_norm, "min(1,recent_nudge_count/frequency_cap)",
        recent_nudge_count, 0)
    if exposures:
        responses = recent.get("offer_clicked", []) + redemptions
        responded = _matched_exposures(exposures, responses, max_days=14)
        ignored_count = sum(index not in responded and when + timedelta(days=14) <= as_of
                            for index, (when, _) in enumerate(exposures))
        ignored_ratio = ignored_count / len(exposures)
        fatigue = _clip01((exposure_norm + ignored_ratio) / 2)
    else:
        fatigue = 0.0
    add("fatigue_signal", fatigue, "mean(recent_exposure_norm,ignored_ratio_14_days)" if exposures else "no_exposures",
        len(exposures), config.recent_window_days)

    # resistance_signal [EXPERT_PRIOR, observed-behavior proxy, not a personality trait]:
    # repeated non-response to delivered offers despite exposure, read as a reactance
    # proxy (Brehm 1966, psychological reactance theory). Reuses the same ignored_ratio
    # fatigue_signal already computes; both are currently derived from one underlying
    # observed quantity and will be collinear until an independent signal (e.g. explicit
    # ticket-stated opt-out requests) differentiates them. Present only when there is
    # exposure evidence to base it on; absent otherwise (never silently defaulted to 0).
    if exposures:
        add("resistance_signal", _clip01(ignored_ratio), "ignored_ratio_14_days_reactance_proxy",
            len(exposures), config.recent_window_days)

    if config.target_merchant_id is not None:
        merchant_history = [(when, value) for when, value in events.get("purchase", [])
                            if value.get("merchant_id") == config.target_merchant_id]
        if not merchant_history:
            trust = 1.0
        elif any(when >= as_of - timedelta(days=config.trust_recency_days) for when, _ in merchant_history):
            trust = 0.0
        else:
            trust = 0.5
        add("trust_gap_signal", trust, "merchant_purchase_recency", len(merchant_history), config.trust_recency_days)

    clicks = recent.get("offer_clicked", [])
    if clicks:
        redeemed_clicks = _matched_exposures(clicks, redemptions)
        add("friction_signal", _clip01(1 - len(redeemed_clicks) / len(clicks)),
            "clicked_without_redeemed_ratio", len(clicks), config.recent_window_days)

    preferences = recent.get("preference_stated", [])
    if any(config.target_category in value.get("categories", []) for _, value in preferences):
        add("intention_signal", 1.0, "target_category_in_stated_preferences", len(preferences),
            config.recent_window_days)

    deposits = recent.get("deposit", [])
    latencies = []
    for when, _ in deposits:
        later = [purchase_time for purchase_time, _ in purchases if purchase_time >= when]
        if later:
            latencies.append((min(later) - when).total_seconds() / 86400)
    if latencies:
        add("deposit_to_spend_latency_norm", _clip01(median(latencies) / 30),
            "median_days_deposit_to_first_purchase_div_30", len(latencies), config.recent_window_days)

    top_category = min(category_counts, key=lambda name: (-category_counts[name], name)) if category_counts else None
    peer_features = {
        "subject_id": subject_id,
        "top_category": top_category,
        "target_purchase_count": target_count,
        "target_merchant_purchase_count": _weighted_count(
            [(when, value) for when, value in purchases if value.get("merchant_id") == config.target_merchant_id],
            as_of, config.half_life_days,
        ) if config.target_merchant_id is not None else 0.0,
    }
    if peer_stats is not None:
        group = peer_stats.groups.get(top_category, {}) if top_category is not None else {}
        size = int(group.get("size", 0))
        valid = size >= config.peer_group_min_size
        add("peer_reference_group_valid", valid, "same_top_category_group_min_size", size,
            config.recent_window_days)
        if valid:
            add("peer_norm_signal", _clip01(group.get("purchase_share", 0.0)),
                "group_share_with_target_purchase", size, config.recent_window_days)
            add("subject_below_norm", target_count < float(group.get("median_purchase_count", 0.0)),
                "target_category_count_below_group_median", size, config.recent_window_days)
    return SignalVector(str(subject_id), signals, derivations, dict(sorted(ignored.items())), peer_features)


def build_peer_stats(all_subject_vectors: Iterable[dict], *, config: SignalBuilderConfig) -> PeerStats:
    """Hold only group sizes, medians and purchase shares after the second pass."""
    groups: dict[str, list[dict]] = defaultdict(list)
    for row in all_subject_vectors:
        if isinstance(row, SignalVector):
            row = row.as_peer_row()
        category = row.get("top_category")
        if category is not None:
            groups[str(category)].append(row)
    purchase_key = "target_merchant_purchase_count" if config.target_merchant_id else "target_purchase_count"
    return PeerStats({
        category: {
            "size": len(rows),
            "median_purchase_count": median(float(row.get("target_purchase_count", 0.0)) for row in rows),
            "purchase_share": sum(float(row.get(purchase_key, 0.0)) > 0 for row in rows) / len(rows),
        }
        for category, rows in groups.items()
    })
