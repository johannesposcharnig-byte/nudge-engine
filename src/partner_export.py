"""Aggregate-only partner reporting and unlinkable voucher export."""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
import re
import secrets
from typing import Any

from .offer_catalog import MerchantRegistry, OfferCatalog
from .behavioral_methods import action_methods
from .vault_store import LocalVaultStore


PARTNER_EXPORT_KEYS = {
    "partner_id", "offer_id", "audience_size", "selected_method_distribution",
    "redemption_count", "redemption_rate", "voucher_code", "valid_until",
}
SUBJECT_ID_PATTERN = re.compile(r"^sub_[0-9a-f]{16}$")


def generate_voucher_code(subject_id: str | None = None) -> str:
    """Generate a fresh random code; the subject is deliberately unused."""
    while True:
        code = secrets.token_urlsafe(12)
        if not SUBJECT_ID_PATTERN.fullmatch(code):
            return code


def build_partner_audience_summary(
    decisions: list[dict[str, Any]], *, merchants: MerchantRegistry,
    min_group_size: int = 50, erasure_path: Path | str | None = None,
) -> list[dict[str, Any]]:
    if min_group_size < 1:
        raise ValueError("min_group_size must be positive")
    from .subject_erasure import load_erased_subjects

    erased = load_erased_subjects(erasure_path) if erasure_path is not None else load_erased_subjects()
    groups: dict[tuple[str, str], dict[str, dict[str, Any]]] = defaultdict(dict)
    for decision in decisions:
        if (decision.get("subject_id") in erased or decision.get("selected_action") not in action_methods()
                or decision.get("selected_status") == "pending_doi_review"):
            continue
        merchant = merchants.get(str(decision.get("merchant_id") or ""))
        offer_id = decision.get("selected_offer_id") or decision.get("offer_id")
        if merchant and offer_id and not SUBJECT_ID_PATTERN.fullmatch(str(merchant["partner_id"])) and not SUBJECT_ID_PATTERN.fullmatch(str(offer_id)):
            groups[(str(merchant["partner_id"]), str(offer_id))][str(decision["subject_id"])] = decision
    result = []
    for (partner_id, offer_id), by_subject in sorted(groups.items()):
        rows = list(by_subject.values())
        size = len(rows)
        if size < min_group_size:
            suppressed = f"<{min_group_size}"
            result.append({"partner_id": partner_id, "offer_id": offer_id,
                           "audience_size": suppressed, "selected_method_distribution": {"total": suppressed},
                           "redemption_count": suppressed, "redemption_rate": suppressed})
            continue
        methods = Counter(str(row.get("selected_action")) for row in rows)
        distribution = dict(sorted(methods.items())) if all(count >= min_group_size for count in methods.values()) else {"total": size}
        redeemed = sum(row.get("realized_outcome", {}).get("redeemed") is True for row in rows)
        result.append({"partner_id": partner_id, "offer_id": offer_id,
                       "audience_size": size, "selected_method_distribution": distribution,
                       "redemption_count": redeemed, "redemption_rate": round(redeemed / size, 4)})
    return result


def build_partner_vouchers(
    decisions: list[dict[str, Any]], *, catalog: OfferCatalog, vault: LocalVaultStore,
    actor: str, reason: str, approval: bool, erasure_path: Path | str | None = None,
) -> list[dict[str, str]]:
    """Return only partner-safe code rows; mappings stay in LocalVaultStore."""
    from .subject_erasure import load_erased_subjects

    if not actor or not reason or approval is not True:
        raise PermissionError("voucher_export_approval_required")
    erased = load_erased_subjects(erasure_path) if erasure_path is not None else load_erased_subjects()
    rows: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for decision in decisions:
        subject_id = decision.get("subject_id")
        offer_id = decision.get("selected_offer_id") or decision.get("offer_id")
        if (not subject_id or subject_id in erased or not offer_id or
                decision.get("selected_action") not in action_methods() or
                decision.get("selected_status") == "pending_doi_review"):
            continue
        existing_record = vault.get_record(str(subject_id))
        if existing_record is not None and existing_record.get("status") != "active":
            continue
        offer = catalog.get(str(offer_id))
        if offer is None or offer.redemption_mode != "partner_code" or SUBJECT_ID_PATTERN.fullmatch(str(offer_id)):
            continue
        pair = (str(subject_id), str(offer_id))
        if pair in seen:
            continue
        seen.add(pair)
        code = generate_voucher_code()
        vault.store_voucher_mapping(code, subject_id=pair[0], offer_id=pair[1],
                                    valid_until=offer.valid_until, actor=actor, reason=reason,
                                    approval=approval, merchant_id=offer.merchant_id)
        rows.append({"voucher_code": code, "offer_id": pair[1], "valid_until": offer.valid_until})
    return rows


def resolve_partner_redemptions(
    redemptions: list[dict[str, str]], *, vault: LocalVaultStore,
    actor: str, reason: str, approval: bool, erasure_path: Path | str | None = None,
) -> list[dict[str, Any]]:
    """Resolve returned codes to internal offer_redeemed events."""
    from .subject_erasure import load_erased_subjects

    erased = load_erased_subjects(erasure_path) if erasure_path is not None else load_erased_subjects()
    events: list[dict[str, Any]] = []
    for item in redemptions:
        redeemed_at = str(item["redeemed_at"])
        parsed = datetime.fromisoformat(redeemed_at.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            raise ValueError("redeemed_at requires a timezone")
        mapping = vault.consume_voucher_mapping(str(item.get("voucher_code") or ""),
                                                redeemed_at=redeemed_at,
                                                actor=actor, reason=reason, approval=approval)
        if mapping is None or mapping["subject_id"] in erased:
            continue
        events.append({"subject_id": mapping["subject_id"], "event_type": "offer_redeemed",
                       "observed_at": redeemed_at,
                       "value": {"offer_id": mapping["offer_id"],
                                 "merchant_id": mapping.get("merchant_id")}})
    return events
