"""Build minimal merchant-level Gorse payloads and synchronize them."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import json
from pathlib import Path
import re
from typing import Any, Iterable

from ..offer_catalog import MerchantRegistry, OfferCatalog
from ..pii_vault import (EMAIL_PATTERN, PHONE_PATTERN, PII_FIELD_NAMES,
                         IDENTITY_FIELD_NAMES, analytics_rows_are_pii_safe)
from ..subject_erasure import load_erased_subjects


OUTCOME_FEEDBACK = {
    "purchase": ("purchase", 1.0),
    "offer_redeemed": ("redeemed", 1.0),
    "offer_clicked": ("clicked", 0.5),
    "offer_received": ("impression", 1.0),
}

FORBIDDEN_LABEL_KEYS = frozenset(PII_FIELD_NAMES | IDENTITY_FIELD_NAMES | {
    "vulnerability_flag", "consent", "religion", "ethnicity", "age", "gender", "income",
})
DEFAULT_SYNC_STATE_PATH = Path("vault/recommender_sync_state.json")


def _forbidden_label(key: str) -> bool:
    return key.lower() in FORBIDDEN_LABEL_KEYS or key.lower().startswith("health")


def build_gorse_users(
    analytics_rows: list[dict], *, label_allowlist: tuple[str, ...],
    profiling_gate_enabled: bool = False, erasure_path: Path | str | None = None,
) -> list[dict]:
    """Keep only consented, pseudonymous users and explicitly allowed labels."""
    allowed = set(label_allowlist)
    if any(_forbidden_label(key) for key in allowed):
        raise ValueError("forbidden_gorse_label")
    erased = load_erased_subjects(erasure_path) if erasure_path is not None else load_erased_subjects()
    users = []
    for row in analytics_rows:
        if (row.get("consent") is not True or row.get("consent_withdrawn") is True or
                row.get("subject_id") in erased):
            continue
        if profiling_gate_enabled and row.get("consent_recommender_profiling") is not True:
            continue
        subject_id = row.get("subject_id")
        if not isinstance(subject_id, str) or not re.fullmatch(r"sub_[0-9a-f]{16}", subject_id):
            raise ValueError("Gorse UserId must be a stable pseudonymous subject_id")
        labels = row.get("user_labels", row.get("labels", {})) or {}
        if not isinstance(labels, dict):
            raise ValueError("user_labels must be a mapping")
        for key, value in labels.items():
            if _forbidden_label(key) or key not in allowed:
                raise ValueError("forbidden_gorse_label")
            if EMAIL_PATTERN.search(str(value)) or PHONE_PATTERN.search(str(value)):
                raise ValueError("PII in Gorse label")
        payload = {"UserId": subject_id, "Labels": dict(labels), "Comment": ""}
        if not analytics_rows_are_pii_safe([payload]):
            raise ValueError("PII in Gorse user payload")
        users.append(payload)
    return users


def build_gorse_items(
    catalog: MerchantRegistry | OfferCatalog, *, merchants: MerchantRegistry | None = None,
    policy: dict[str, Any] | None = None, timestamp: str | None = None,
) -> list[dict[str, Any]]:
    """Create Gorse Items from the merchant register, never from offers."""
    registry = catalog if isinstance(catalog, MerchantRegistry) else merchants
    if registry is None:
        raise ValueError("merchant registry is required for Gorse items")
    values = policy.as_dict() if hasattr(policy, "as_dict") else (policy or {})
    sensitive = set(values.get("sensitive_categories", []))
    timestamp = timestamp or datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    items = []
    for merchant in registry.merchants:
        if not merchant.get("active") or sensitive.intersection(merchant.get("categories", [])):
            continue
        item = {
            "ItemId": str(merchant["merchant_id"]), "IsHidden": False,
            "Categories": list(merchant["categories"]),
            "Labels": {"partner_id": str(merchant["partner_id"]),
                       "location_id": str(merchant["location_id"])},
            "Timestamp": timestamp, "Comment": "",
        }
        if not analytics_rows_are_pii_safe([item]):
            raise ValueError("PII in Gorse item payload")
        items.append(item)
    return items


@dataclass(frozen=True)
class SyncReport:
    users_synced: int
    items_synced: int
    feedback_synced: int
    sync_completed_at: str
    key_version: str


def sync(
    client: Any, *, users: list[dict], items: list[dict], feedback: list[dict],
    key_version: str = "v1", state_path: Path | str = DEFAULT_SYNC_STATE_PATH,
    hidden_item_ids: Iterable[str] = (),
) -> SyncReport:
    """Refuse key-version drift before any remote write; record completed sync."""
    state_file = Path(state_path)
    state: dict[str, Any] = {}
    if state_file.exists():
        state = json.loads(state_file.read_text(encoding="utf-8"))
        if state.get("key_version") != key_version:
            raise ValueError("Gorse key_version changed; full re-sync required")
    user_ids = {row["UserId"] for row in users}
    item_ids = {row["ItemId"] for row in items}
    if any(row.get("UserId") not in user_ids or row.get("ItemId") not in item_ids for row in feedback):
        raise ValueError("Gorse feedback requires synchronized user and merchant")
    users_synced = client.upsert_users(users)
    items_synced = client.upsert_items(items)
    previously_synced = set(state.get("item_ids", []))
    to_hide = (set(hidden_item_ids) | (previously_synced - item_ids)) & previously_synced
    for item_id in sorted(to_hide):
        client.hide_item(item_id)
    feedback_synced = client.upsert_feedback(feedback)
    completed_at = datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    state_file.parent.mkdir(parents=True, exist_ok=True)
    temporary = state_file.with_suffix(state_file.suffix + ".tmp")
    temporary.write_text(json.dumps({"key_version": key_version, "sync_completed_at": completed_at,
                                     "item_ids": sorted(item_ids)},
                                    sort_keys=True), encoding="utf-8")
    temporary.replace(state_file)
    return SyncReport(users_synced, items_synced, feedback_synced, completed_at, key_version)


def build_gorse_feedback(
    outcome_events: Iterable[dict[str, Any]], *, catalog: OfferCatalog,
    merchants: MerchantRegistry, policy: dict[str, Any],
    erasure_path: Path | str | None = None,
    allowed_subject_ids: set[str] | None = None,
) -> list[dict[str, Any]]:
    erased = load_erased_subjects(erasure_path) if erasure_path is not None else load_erased_subjects()
    policy_values = policy.as_dict() if hasattr(policy, "as_dict") else policy
    sensitive = set(policy_values.get("sensitive_categories", []))
    feedback = []
    for event in outcome_events:
        event_type = event.get("event_type")
        if (event_type not in OUTCOME_FEEDBACK or not event.get("subject_id") or
                not event.get("observed_at") or event.get("subject_id") in erased):
            continue
        if allowed_subject_ids is not None and event["subject_id"] not in allowed_subject_ids:
            continue
        value = event.get("value") or {}
        if not isinstance(value, dict):
            continue
        merchant_id = value.get("merchant_id") or event.get("merchant_id")
        offer_id = value.get("offer_id") or event.get("offer_id")
        if not merchant_id and offer_id:
            offer = catalog.get(str(offer_id))
            merchant_id = offer.merchant_id if offer else None
        merchant = merchants.get(str(merchant_id)) if merchant_id else None
        if not merchant or not merchant.get("active") or sensitive.intersection(merchant.get("categories", [])):
            continue
        feedback_type, weight = OUTCOME_FEEDBACK[event_type]
        feedback.append({
            "FeedbackType": feedback_type, "UserId": str(event["subject_id"]),
            "ItemId": str(merchant_id), "Value": weight,
            "Timestamp": str(event["observed_at"]), "Comment": "",
        })
    return feedback
