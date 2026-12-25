"""Attach per-subject offers from retained, recorded, or recommended merchants."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timezone
from copy import deepcopy
import json
from pathlib import Path
from typing import Protocol

from ..offer_catalog import OfferCatalog


@dataclass(frozen=True)
class AttachReport:
    rows: list[dict]
    merchants_without_offers: int = 0
    sync_completed_at: str | None = None


class CandidateProvider(Protocol):
    def attach(self, analytics_rows: list[dict], *, k: int, categories: list[str] | None) -> AttachReport: ...


class NullCandidateProvider:
    """Attach an empty candidate list without contacting a recommender."""

    def ready(self) -> bool:
        return True

    def attach(self, analytics_rows: list[dict], *, k: int, categories: list[str] | None) -> AttachReport:
        return AttachReport(rows=[{**row, "offer_candidates": []} for row in analytics_rows])


class GorseCandidateProvider:
    """Expand merchant recommendations to offers; the client is injected."""

    def __init__(self, client: object, catalog: OfferCatalog, *, targeting_mode: str = "discovery",
                 run_timestamp: str | None = None, max_offers_per_subject: int = 3,
                 sync_completed_at: str | None = None) -> None:
        if targeting_mode not in {"retention", "discovery", "mixed"}:
            raise ValueError("invalid_targeting_mode")
        self.client = client
        self.catalog = catalog
        self.targeting_mode = targeting_mode
        self.run_timestamp = run_timestamp
        self.max_offers_per_subject = max_offers_per_subject
        self.sync_completed_at = sync_completed_at

    def ready(self) -> bool:
        ready = getattr(self.client, "ready", lambda: True)
        return bool(ready())

    def _recommend(self, subject_id: str, *, n: int, categories: list[str] | None) -> list[tuple[str, float | None]]:
        return self.client.recommend(subject_id, n=n, categories=categories)

    def attach(self, analytics_rows: list[dict], *, k: int, categories: list[str] | None) -> AttachReport:
        as_of = date.fromisoformat((self.run_timestamp or date.today().isoformat())[:10])
        fetched_at = self.run_timestamp or datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        attached: list[dict] = []
        missing = 0
        for original in analytics_rows:
            row = deepcopy(original)
            own = [entry["merchant_id"] if isinstance(entry, dict) else entry
                   for entry in row.get("own_merchants", [])]
            merchants: list[tuple[str, float | None, str]] = []
            if self.targeting_mode in {"retention", "mixed"}:
                merchants.extend((merchant_id, None, "own_history") for merchant_id in own[:k])
            if self.targeting_mode in {"discovery", "mixed"}:
                try:
                    recommended = self._recommend(str(row["subject_id"]), n=k, categories=categories)
                    has_feedback = getattr(self.client, "user_has_feedback", lambda _user: True)
                    source = "personalized" if has_feedback(str(row["subject_id"])) else "fallback"
                    merchants.extend((merchant_id, score, source) for merchant_id, score in recommended
                                     if merchant_id not in own)
                except Exception as exc:
                    row["candidate_error"] = str(exc)
            deduplicated: list[tuple[str, float | None, str]] = []
            seen: set[str] = set()
            for merchant_id, score, source in merchants:
                if merchant_id not in seen:
                    seen.add(merchant_id)
                    deduplicated.append((merchant_id, score, source))
                if len(deduplicated) >= k:
                    break
            candidates: list[dict] = []
            for merchant_rank, (merchant_id, score, source) in enumerate(deduplicated, start=1):
                offers = self.catalog.active_offers_for_merchant(merchant_id, as_of=as_of)
                if not offers:
                    missing += 1
                for offer in offers:
                    if categories and not set(categories) & set(offer.categories):
                        continue
                    candidates.append({"offer_id": offer.offer_id, "merchant_id": merchant_id,
                                       "merchant_rank": merchant_rank, "rank": len(candidates) + 1,
                                       "score": score, "source": source,
                                       "provider": "gorse", "fetched_at": fetched_at})
            row["offer_candidates"] = candidates[:self.max_offers_per_subject]
            attached.append(row)
        return AttachReport(rows=attached, merchants_without_offers=missing,
                            sync_completed_at=self.sync_completed_at)


class RecordedCandidateProvider(GorseCandidateProvider):
    """Replay fixture merchant rankings with a fixed timestamp."""

    def __init__(self, catalog: OfferCatalog, recorded_candidates: dict | str | Path, *,
                 targeting_mode: str = "discovery", run_timestamp: str = "2026-10-10T00:00:00Z") -> None:
        if isinstance(recorded_candidates, (str, Path)):
            recorded_candidates = json.loads(Path(recorded_candidates).read_text(encoding="utf-8"))
        self.recorded_candidates = recorded_candidates
        super().__init__(self, catalog, targeting_mode=targeting_mode, run_timestamp=run_timestamp)

    def ready(self) -> bool:
        return True

    def recommend(self, user_id: str, *, n: int, categories: list[str] | None) -> list[tuple[str, float | None]]:
        raw = self.recorded_candidates.get(user_id, [])
        return [(item["merchant_id"], item.get("score")) if isinstance(item, dict) else
                (item[0], item[1] if len(item) > 1 else None) for item in raw[:n]]

    def _recommend(self, subject_id: str, *, n: int, categories: list[str] | None) -> list[tuple[str, float | None]]:
        return self.recommend(subject_id, n=n, categories=categories)

    def attach(self, analytics_rows: list[dict], *, k: int, categories: list[str] | None) -> AttachReport:
        report = super().attach(analytics_rows, k=k, categories=categories)
        for row in report.rows:
            for candidate in row["offer_candidates"]:
                candidate["provider"] = "recorded"
                if candidate["source"] != "own_history":
                    candidate["source"] = "recorded"
        return report
