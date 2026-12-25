"""Last-touch redemption attribution within the governed offer window."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from .subject_erasure import load_erased_subjects


def _timestamp(value: str) -> datetime:
    parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("attribution timestamps require a timezone")
    return parsed.astimezone(timezone.utc)


def _valid_until(value: str | None, *, timezone_name: str) -> datetime | None:
    if not value:
        return None
    if len(value) == 10:
        return datetime.combine(date.fromisoformat(value), time.max,
                                tzinfo=ZoneInfo(timezone_name)).astimezone(timezone.utc)
    return _timestamp(value)


def attribute_outcomes(
    decision_log_rows: list[dict[str, Any]], outcome_events: list[dict[str, Any]], *,
    policy: dict[str, Any], now: str | None = None,
    erasure_path: Path | str | None = None,
) -> list[dict[str, Any]]:
    """Update rows in place and return only non-erased rows for downstream readers."""
    erased = load_erased_subjects(erasure_path) if erasure_path is not None else load_erased_subjects()
    rows = [row for row in decision_log_rows if row.get("subject_id") not in erased and row.get("status") != "erased"]
    current = _timestamp(now) if now else datetime.now(timezone.utc)
    policy_values = policy.as_dict() if hasattr(policy, "as_dict") else policy
    days = int(policy_values.get("attribution_window_days", 14))
    timezone_name = str(policy_values.get("timezone", "Europe/Berlin"))
    if days < 1:
        raise ValueError("attribution_window_days must be positive")
    bounds: dict[int, tuple[datetime, datetime]] = {}
    for index, row in enumerate(rows):
        sent_at = row.get("sent_at")
        if not sent_at or not row.get("offer_id"):
            continue
        start = _timestamp(str(sent_at))
        end = start + timedelta(days=days)
        valid_until = _valid_until(row.get("valid_until"), timezone_name=timezone_name)
        if valid_until is not None:
            end = min(end, valid_until)
        bounds[index] = (start, end)
        realized = row.setdefault("realized_outcome", {})
        realized["redeemed"] = False
        realized["pending"] = current <= end
        row["attribution_basis"] = None

    for event in sorted(outcome_events, key=lambda item: str(item.get("observed_at") or item.get("redeemed_at") or "")):
        subject_id = event.get("subject_id")
        if subject_id in erased:
            continue
        kind = event.get("event_type")
        if kind not in {"offer_redeemed", "purchase"}:
            continue
        value = event.get("value") or {}
        if not isinstance(value, dict):
            continue
        at = _timestamp(str(event.get("observed_at") or event.get("redeemed_at")))
        if at > current:
            continue
        candidates = []
        for index, (start, end) in bounds.items():
            row = rows[index]
            if row.get("subject_id") != subject_id or not start <= at <= end:
                continue
            if kind == "offer_redeemed" and row.get("offer_id") != value.get("offer_id"):
                continue
            if kind == "purchase" and (row.get("redemption_mode") != "wallet_auto" or
                                       row.get("merchant_id") != value.get("merchant_id")):
                continue
            candidates.append((start, index))
        if candidates:
            _, winner = max(candidates)
            row = rows[winner]
            row["realized_outcome"]["redeemed"] = True
            row["realized_outcome"]["pending"] = False
            row["attribution_basis"] = "last_touch_offer_redeemed" if kind == "offer_redeemed" else "last_touch_wallet_purchase"
    return rows
