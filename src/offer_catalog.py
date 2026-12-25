"""Operator-maintained merchant and offer catalog (spec sections 3.3 and 4.12)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
import json
from pathlib import Path
from typing import Any

from .behavioral_methods import HUMAN_REVIEW_METHODS, action_methods
from .governance_policy import GovernancePolicy
from .security import leonidas_security_review


CATALOG_SIGNAL_TYPES = {
    "deadline_pressure": "unit_float",
    "positive_outcome_salience": "unit_float",
    "truthful_loss": "bool",
    "unconditional_benefit_given": "bool",
    "default_available": "bool",
    "trigger_event_available": "bool",
}
OFFER_FIELDS = {
    "offer_id", "merchant_id", "partner_id", "source", "title_internal", "categories",
    "gorse_labels", "allowed_methods", "offer_signals", "contraindications",
    "valid_from", "valid_until", "redemption_mode", "requires_human_review",
    "deadline_pressure_dynamic",
}
REQUIRED_OFFER_FIELDS = {
    "offer_id", "merchant_id", "partner_id", "source", "title_internal", "categories",
    "allowed_methods", "valid_from", "valid_until", "redemption_mode",
}


class OfferCatalogError(ValueError):
    def __init__(self, reason_codes: list[str] | str):
        self.reason_codes = [reason_codes] if isinstance(reason_codes, str) else list(reason_codes)
        super().__init__(", ".join(self.reason_codes))


@dataclass(frozen=True)
class MerchantRegistry:
    merchants: tuple[dict[str, Any], ...]

    def get(self, merchant_id: str) -> dict[str, Any] | None:
        return next((item for item in self.merchants if item.get("merchant_id") == merchant_id), None)


def load_merchants(path: str | Path) -> MerchantRegistry:
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    rows = payload.get("merchants") if isinstance(payload, dict) else payload
    if not isinstance(rows, list):
        raise OfferCatalogError("invalid_merchant_registry")
    seen: set[str] = set()
    for row in rows:
        if not isinstance(row, dict) or any(key not in row for key in (
            "merchant_id", "partner_id", "categories", "location_id", "active",
        )) or not isinstance(row["categories"], list) or not isinstance(row["active"], bool):
            raise OfferCatalogError("invalid_merchant_registry")
        if row["merchant_id"] in seen:
            raise OfferCatalogError("duplicate_merchant_id")
        seen.add(row["merchant_id"])
    return MerchantRegistry(tuple(dict(item) for item in rows))


@dataclass(frozen=True)
class Offer:
    offer_id: str
    merchant_id: str
    partner_id: str
    source: str
    title_internal: str
    categories: tuple[str, ...]
    gorse_labels: dict[str, str]
    allowed_methods: tuple[str, ...]
    offer_signals: dict[str, Any]
    contraindications: dict[str, Any]
    valid_from: str
    valid_until: str
    redemption_mode: str
    requires_human_review: bool
    deadline_pressure_dynamic: bool = False

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> Offer:
        return cls(
            offer_id=payload["offer_id"], merchant_id=payload["merchant_id"],
            partner_id=payload["partner_id"], source=payload["source"],
            title_internal=payload["title_internal"], categories=tuple(payload["categories"]),
            gorse_labels=dict(payload.get("gorse_labels", {})),
            allowed_methods=tuple(payload["allowed_methods"]),
            offer_signals=dict(payload.get("offer_signals", {})),
            contraindications=dict(payload.get("contraindications", {})),
            valid_from=payload["valid_from"], valid_until=payload["valid_until"],
            redemption_mode=payload["redemption_mode"],
            requires_human_review=bool(payload.get("requires_human_review", False)),
            deadline_pressure_dynamic=bool(payload.get("deadline_pressure_dynamic", False)),
        )

    def as_dict(self) -> dict[str, Any]:
        return {
            "offer_id": self.offer_id, "merchant_id": self.merchant_id,
            "partner_id": self.partner_id, "source": self.source,
            "title_internal": self.title_internal, "categories": list(self.categories),
            "gorse_labels": dict(self.gorse_labels), "allowed_methods": list(self.allowed_methods),
            "offer_signals": dict(self.offer_signals),
            "contraindications": dict(self.contraindications),
            "valid_from": self.valid_from, "valid_until": self.valid_until,
            "redemption_mode": self.redemption_mode,
            "requires_human_review": self.requires_human_review,
            "deadline_pressure_dynamic": self.deadline_pressure_dynamic,
        }


@dataclass(frozen=True)
class OfferCatalog:
    catalog_version: str
    offers: tuple[Offer, ...]

    def get(self, offer_id: str) -> Offer | None:
        return next((offer for offer in self.offers if offer.offer_id == offer_id), None)

    def allowed_methods(self, offer_id: str) -> tuple[str, ...]:
        offer = self.get(offer_id)
        return offer.allowed_methods if offer else ()

    def signals(self, offer_id: str) -> dict[str, Any]:
        offer = self.get(offer_id)
        return dict(offer.offer_signals) if offer else {}

    def is_contraindicated(self, offer_id: str, row: dict[str, Any]) -> bool:
        offer = self.get(offer_id)
        return bool(offer and any(row.get(key) == value for key, value in offer.contraindications.items()))

    def is_expired(self, offer_id: str, *, as_of: date) -> bool:
        offer = self.get(offer_id)
        return bool(offer and date.fromisoformat(offer.valid_until) < as_of)

    def active_offers_for_merchant(self, merchant_id: str, *, as_of: date) -> tuple[Offer, ...]:
        return tuple(offer for offer in self.offers if offer.merchant_id == merchant_id
                     and date.fromisoformat(offer.valid_from) <= as_of <= date.fromisoformat(offer.valid_until))

    def as_dict(self) -> dict[str, Any]:
        return {"catalog_version": self.catalog_version, "offers": [offer.as_dict() for offer in self.offers]}


def _policy_values(governance_policy: GovernancePolicy | dict[str, Any]) -> dict[str, Any]:
    return governance_policy.as_dict() if isinstance(governance_policy, GovernancePolicy) else governance_policy


def validate_offer(
    offer: dict[str, Any], *, merchants: MerchantRegistry, import_date: date,
    governance_policy: GovernancePolicy | dict[str, Any],
) -> list[str]:
    """Shared JSON/CSV validator; returns machine-readable reason codes."""
    if not isinstance(offer, dict):
        return ["missing_required_field"]
    policy = _policy_values(governance_policy)
    reasons: set[str] = set()
    if any(offer.get(key) is None or offer.get(key) == "" for key in REQUIRED_OFFER_FIELDS):
        reasons.add("missing_required_field")
    if set(offer) - OFFER_FIELDS:
        reasons.add("unknown_column")
    merchant = merchants.get(str(offer.get("merchant_id", "")))
    if merchant is None or not merchant.get("active"):
        reasons.add("unknown_merchant")
    elif set(merchant.get("categories", [])) & set(policy.get("sensitive_categories", [])):
        reasons.add("sensitive_category_merchant")
    if offer.get("source") not in {"internal", "partner"} or offer.get("redemption_mode") not in {
        "wallet_auto", "partner_code",
    }:
        reasons.add("invalid_enum")
    methods = offer.get("allowed_methods")
    if not isinstance(methods, (list, tuple)):
        reasons.add("missing_required_field")
        methods = []
    if "no_action" in methods:
        reasons.add("reserved_method_no_action")
    if any(method != "no_action" and method not in action_methods() for method in methods):
        reasons.add("unknown_method")
    if offer.get("source") == "partner":
        if offer.get("requires_human_review") is not True:
            reasons.add("partner_requires_human_review")
        reviewed = policy.get("partner_method_review", {}).get(offer.get("partner_id"), [])
        if any(method in HUMAN_REVIEW_METHODS and method not in reviewed for method in methods):
            reasons.add("partner_method_not_reviewed")
    if not isinstance(offer.get("categories"), (list, tuple)) or not offer.get("categories"):
        reasons.add("missing_required_field")
    if not isinstance(offer.get("gorse_labels", {}), dict) or not isinstance(offer.get("contraindications", {}), dict):
        reasons.add("invalid_signal_value")
    signals = offer.get("offer_signals", {})
    if not isinstance(signals, dict):
        reasons.add("invalid_signal_value")
    else:
        for key, value in signals.items():
            expected = CATALOG_SIGNAL_TYPES.get(key)
            if expected is None:
                reasons.add("unknown_signal")
            elif expected == "bool" and not isinstance(value, bool):
                reasons.add("invalid_signal_value")
            elif expected == "unit_float" and (
                isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value <= 1
            ):
                reasons.add("invalid_signal_value")
    if "deadline_pressure_dynamic" in offer and not isinstance(offer["deadline_pressure_dynamic"], bool):
        reasons.add("invalid_signal_value")
    try:
        valid_from = date.fromisoformat(str(offer["valid_from"]))
        valid_until = date.fromisoformat(str(offer["valid_until"]))
        if valid_from > valid_until:
            reasons.add("invalid_date_range")
        if valid_until < import_date:
            reasons.add("expired_on_import")
    except (KeyError, TypeError, ValueError):
        reasons.add("invalid_date_range")
    if offer.get("title_internal") and leonidas_security_review(
        {"external_content": offer["title_internal"]}
    ).security_status in {"hold", "reject"}:
        reasons.add("security_flagged")
    return sorted(reasons)


def load_offer_catalog(
    path: str | Path, *, merchants: MerchantRegistry,
    governance_policy: GovernancePolicy | dict[str, Any], import_date: date,
) -> OfferCatalog:
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(payload, dict) or not isinstance(payload.get("offers"), list) or not payload.get("catalog_version"):
        raise OfferCatalogError("invalid_catalog_schema")
    reasons: list[str] = []
    seen: set[str] = set()
    for raw in payload["offers"]:
        reasons.extend(validate_offer(raw, merchants=merchants, import_date=import_date,
                                      governance_policy=governance_policy))
        offer_id = raw.get("offer_id") if isinstance(raw, dict) else None
        if offer_id in seen:
            reasons.append("duplicate_offer_id")
        seen.add(offer_id)
    if reasons:
        raise OfferCatalogError(sorted(set(reasons)))
    return OfferCatalog(str(payload["catalog_version"]), tuple(Offer.from_dict(raw) for raw in payload["offers"]))
