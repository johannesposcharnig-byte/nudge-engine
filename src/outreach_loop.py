"""Approved content mapping and conservative exposure history for live runs."""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from typing import Any

from .subject_erasure import load_erased_subjects


DEFAULT_CONTENT_DIR = Path("vault/content")
DEFAULT_OUTREACH_DIR = Path("vault/outreach")


def variant_key(offer_id: str, method: str, channel: str) -> str:
    return f"({offer_id}, {method}, {channel})"


def load_approved_variants(campaign_id: str, *, content_dir: Path | str = DEFAULT_CONTENT_DIR) -> dict[str, dict]:
    path = Path(content_dir) / campaign_id / "approved_variants.json"
    if not path.exists():
        return {}
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("approved_variants must be a JSON object")
    result = {}
    for key, item in payload.items():
        if not isinstance(item, dict) or any(not item.get(field) for field in
                                             ("variant_id", "approved_by", "approved_at", "text_hash")):
            raise ValueError("approved_variant_incomplete")
        result[str(key)] = dict(item)
    return result


def approved_variant(decision: dict, variants: dict[str, dict]) -> dict | None:
    offer_id = decision.get("selected_offer_id")
    action = decision.get("selected_action")
    channel = decision.get("selected_channel")
    return variants.get(variant_key(str(offer_id), str(action), str(channel)))


def append_manifest_and_event(
    decision: dict, *, run_id: str, planned_at: str, variant: dict,
    outreach_dir: Path | str = DEFAULT_OUTREACH_DIR,
) -> dict[str, Any]:
    root = Path(outreach_dir)
    root.mkdir(parents=True, exist_ok=True)
    manifest = {
        "run_id": run_id, "subject_id": decision["subject_id"],
        "offer_id": decision["selected_offer_id"], "merchant_id": decision["merchant_id"],
        "method": decision["selected_action"], "channel": decision["selected_channel"],
        "variant_id": variant["variant_id"], "planned_at": planned_at,
    }
    event = {
        "subject_id": manifest["subject_id"], "event_type": "offer_received",
        "observed_at": planned_at, "source_id": "outreach_manifest",
        "source_confidence": 0.6, "run_id": run_id,
        "value": {"offer_id": manifest["offer_id"], "merchant_id": manifest["merchant_id"]},
    }
    for suffix, payload in (("manifest", manifest), ("events", event)):
        with (root / f"{run_id}.{suffix}.jsonl").open("a", encoding="utf-8") as output:
            output.write(json.dumps(payload, ensure_ascii=False, sort_keys=True) + "\n")
    return manifest


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def import_exposure_feedback(
    feedback: list[dict[str, Any]] | Path | str, *, outreach_dir: Path | str = DEFAULT_OUTREACH_DIR,
    run_id: str, voucher_resolver: Any = None, erasure_path: Path | str | None = None,
) -> list[dict[str, Any]]:
    """Validate delivery feedback and save it for exposure overlay on later runs."""
    if isinstance(feedback, (Path, str)):
        path = Path(feedback)
        rows = _read_jsonl(path) if path.suffix == ".jsonl" else json.loads(path.read_text(encoding="utf-8"))
    else:
        rows = feedback
    allowed = {"delivered", "opened", "clicked"}
    known = {(row["subject_id"], row["offer_id"]): row for row in
             _read_jsonl(Path(outreach_dir) / f"{run_id}.manifest.jsonl")}
    erased = load_erased_subjects(erasure_path) if erasure_path is not None else load_erased_subjects()
    accepted = []
    for row in rows:
        if row.get("event_type") not in allowed or not row.get("offer_id") or not row.get("occurred_at"):
            raise ValueError("invalid_exposure_feedback")
        subject_id = row.get("subject_id")
        if subject_id is None and row.get("voucher_code") and voucher_resolver is not None:
            subject_id = voucher_resolver(row["voucher_code"])
        if not subject_id or subject_id in erased or (subject_id, row["offer_id"]) not in known:
            continue
        occurred_at = datetime.fromisoformat(str(row["occurred_at"]).replace("Z", "+00:00"))
        if occurred_at.tzinfo is None:
            raise ValueError("feedback occurred_at requires a timezone")
        accepted.append({"subject_id": subject_id, "offer_id": row["offer_id"],
                         "event_type": row["event_type"], "occurred_at": row["occurred_at"],
                         "run_id": run_id})
    target = Path(outreach_dir) / f"{run_id}.feedback.jsonl"
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("w", encoding="utf-8") as output:
        for row in accepted:
            output.write(json.dumps(row, sort_keys=True) + "\n")
    return accepted


def load_exposure_history(
    *, outreach_dir: Path | str = DEFAULT_OUTREACH_DIR,
    now: str | None = None, retention_days: int = 365,
    erasure_path: Path | str | None = None,
) -> tuple[list[dict[str, Any]], list[str]]:
    """Return one exposure per manifest row, overlaid by confirmed feedback."""
    root = Path(outreach_dir)
    if not root.exists():
        return [], []
    current = datetime.fromisoformat(now.replace("Z", "+00:00")) if now else datetime.now(timezone.utc)
    cutoff = current - timedelta(days=retention_days)
    erased = load_erased_subjects(erasure_path) if erasure_path is not None else load_erased_subjects()
    events = []
    missing = []
    for event_path in sorted(root.glob("*.events.jsonl")):
        run_id = event_path.name.removesuffix(".events.jsonl")
        feedback_path = root / f"{run_id}.feedback.jsonl"
        feedback = _read_jsonl(feedback_path)
        by_pair: dict[tuple[str, str], list[dict]] = defaultdict(list)
        for item in feedback:
            by_pair[(item["subject_id"], item["offer_id"])].append(item)
        eligible_run = False
        for original in _read_jsonl(event_path):
            at = datetime.fromisoformat(original["observed_at"].replace("Z", "+00:00"))
            if at < cutoff or at > current or original["subject_id"] in erased:
                continue
            eligible_run = True
            confirmations = by_pair.get((original["subject_id"], original["value"]["offer_id"]), [])
            if confirmations:
                confirmed = min(confirmations, key=lambda item: item["occurred_at"])
                event = {**original, "observed_at": confirmed["occurred_at"],
                         "source_id": "delivery_feedback", "source_confidence": 0.9}
                events.append(event)
                if any(item["event_type"] == "clicked" for item in confirmations):
                    click = next(item for item in confirmations if item["event_type"] == "clicked")
                    events.append({"subject_id": original["subject_id"], "event_type": "offer_clicked",
                                   "observed_at": click["occurred_at"], "source_id": "delivery_feedback",
                                   "source_confidence": 0.9, "run_id": run_id,
                                   "value": {"offer_id": original["value"]["offer_id"]}})
            else:
                events.append(original)
        if eligible_run and not feedback:
            missing.append(run_id)
    return events, missing


def apply_outreach_retention(*, outreach_dir: Path | str = DEFAULT_OUTREACH_DIR,
                             now: str | None = None, retention_days: int = 365) -> list[str]:
    """Remove expired per-run manifests, events, and delivery feedback."""
    root = Path(outreach_dir)
    if not root.exists():
        return []
    current = datetime.fromisoformat(now.replace("Z", "+00:00")) if now else datetime.now(timezone.utc)
    cutoff = current - timedelta(days=retention_days)
    removed = []
    for event_path in root.glob("*.events.jsonl"):
        events = _read_jsonl(event_path)
        if not events or any(datetime.fromisoformat(item["observed_at"].replace("Z", "+00:00")) >= cutoff
                             for item in events):
            continue
        run_id = event_path.name.removesuffix(".events.jsonl")
        for suffix in ("events", "manifest", "feedback"):
            path = root / f"{run_id}.{suffix}.jsonl"
            if path.exists():
                path.unlink()
                removed.append(str(path))
    return removed


def merge_exposure_events(observations: list[dict], *, outreach_dir: Path | str = DEFAULT_OUTREACH_DIR,
                          now: str | None = None, retention_days: int = 365,
                          erasure_path: Path | str | None = None) -> list[dict]:
    """Give the signal builder one deduplicated stream with feedback precedence."""
    manifest_events, _ = load_exposure_history(outreach_dir=outreach_dir, now=now,
                                               retention_days=retention_days,
                                               erasure_path=erasure_path)
    subjects = {row.get("subject_id") for row in observations}
    manifest_events = [row for row in manifest_events if row.get("subject_id") in subjects]
    keys = {(row.get("subject_id"), row.get("run_id"), row.get("value", {}).get("offer_id"))
            for row in manifest_events if row.get("event_type") == "offer_received"}
    original = [row for row in observations if row.get("source_id") != "outreach_manifest" or
                (row.get("subject_id"), row.get("run_id"), row.get("value", {}).get("offer_id")) not in keys]
    return original + manifest_events
