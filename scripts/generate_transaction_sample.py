"""Generate deterministic, pseudonymous transaction histories for Phase 3b."""

from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
from random import Random


AS_OF = datetime(2026, 10, 11, tzinfo=timezone.utc)
CATEGORIES = ("restaurant", "cinema", "grocery")


def generate_transaction_sample(*, seed: int = 41, subjects: int = 1000) -> list[dict]:
    if subjects <= 0:
        raise ValueError("subjects must be positive")
    rng = Random(seed)
    rows: list[dict] = []
    for index in range(subjects):
        digest = hashlib.sha256(f"transaction-sample:{seed}:{index}".encode()).hexdigest()[:16]
        subject_id = f"sub_{digest}"
        category = CATEGORIES[index % len(CATEGORIES)]
        merchant_id = f"merchant_{index % 17:02d}"
        base = AS_OF - timedelta(days=30 + rng.randrange(20))

        def append(kind: str, when: datetime, value: dict) -> None:
            rows.append({"subject_id": subject_id, "observed_at": when.isoformat().replace("+00:00", "Z"),
                         "event_type": kind, "value": value})

        append("deposit", base, {"amount": 50 + rng.randrange(100)})
        append("purchase", base + timedelta(days=1),
               {"merchant_id": merchant_id, "category": category, "amount": 10 + rng.randrange(40),
                "location_id": f"location_{index % 5}"})
        append("preference_stated", base + timedelta(days=2), {"categories": [category]})
        # The first tenth is the accepted cold start with no previous contact.
        if index >= max(1, subjects // 10):
            offer_id = f"offer_{index % 23:02d}"
            exposure = AS_OF - timedelta(days=14 + rng.randrange(10))
            append("offer_received", exposure, {"offer_id": offer_id, "merchant_id": merchant_id})
            append("nudge_sent", exposure, {"method": "gain_frame", "offer_id": offer_id})
            if index % 2 == 0:
                append("offer_clicked", exposure + timedelta(days=1), {"offer_id": offer_id})
            if index % 4 == 0:
                append("offer_redeemed", exposure + timedelta(days=2),
                       {"offer_id": offer_id, "merchant_id": merchant_id, "amount": 5})
    return rows


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=41)
    parser.add_argument("--subjects", type=int, default=1000)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    rows = generate_transaction_sample(seed=args.seed, subjects=args.subjects)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(rows, ensure_ascii=False, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"subjects": args.subjects, "events": len(rows), "output": str(args.output)}))


if __name__ == "__main__":
    main()
