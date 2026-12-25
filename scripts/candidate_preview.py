"""Preview raw GorseCandidateProvider output for a sample of subjects.

This is the missing intermediate inspection step between Gorse's merchant
recommendations and the Framing-Layer decision (see docs addendum 4.17
discussion): lets an operator sanity-check what Gorse actually returned
*before* it is consumed by reward.decide_for_subject(). It does not modify
any decision logic; it calls the same GorseCandidateProvider.attach() that
the production batch path uses, and only writes a report.

Usage:
  GORSE_BASE_URL=http://localhost:8088 GORSE_API_KEY=... \\
  python3 scripts/candidate_preview.py \\
    --rows analytics.jsonl \\
    --merchants config/merchants.json \\
    --catalog config/offer_catalog.example.json \\
    --sample-size 25 \\
    --out candidate_preview.json
"""
from __future__ import annotations

import argparse
import json
import os
import random
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.offer_catalog import load_merchants, load_offer_catalog  # noqa: E402
from src.governance_policy import load_governance_policy  # noqa: E402
from src.recommender.gorse_client import GorseClient  # noqa: E402
from src.recommender.candidate_provider import GorseCandidateProvider  # noqa: E402


def load_rows(path: str) -> list[dict]:
    rows = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rows", required=True, help="Pseudonymized analytics rows, JSONL (one dict per line, needs subject_id)")
    parser.add_argument("--merchants", default=str(ROOT / "config/merchants.json"))
    parser.add_argument("--catalog", default=str(ROOT / "config/offer_catalog.example.json"))
    parser.add_argument("--governance-policy", default=str(ROOT / "config/governance_policy.json"))
    parser.add_argument("--gorse-url", default=os.environ.get("GORSE_BASE_URL"))
    parser.add_argument("--sample-size", type=int, default=25)
    parser.add_argument("--targeting-mode", default="discovery", choices=["retention", "discovery", "mixed"])
    parser.add_argument("--k", type=int, default=3, help="Max offer candidates per subject")
    parser.add_argument("--seed", type=int, default=None, help="Fix the sample for reproducible preview runs")
    parser.add_argument("--out", required=True)
    args = parser.parse_args()

    if not args.gorse_url or not os.environ.get("GORSE_API_KEY"):
        parser.error("--gorse-url/GORSE_BASE_URL and GORSE_API_KEY are required")

    rows = load_rows(args.rows)
    merchants = load_merchants(args.merchants)
    policy = load_governance_policy(args.governance_policy)
    catalog = load_offer_catalog(args.catalog, merchants=merchants, governance_policy=policy,
                                  import_date=date.today())

    client = GorseClient(args.gorse_url, os.environ["GORSE_API_KEY"])
    if not client.ready():
        parser.error("Gorse not ready at --gorse-url; check it is running and synced first")

    provider = GorseCandidateProvider(client, catalog, targeting_mode=args.targeting_mode,
                                       run_timestamp=date.today().isoformat() + "T00:00:00Z",
                                       max_offers_per_subject=args.k)

    rng = random.Random(args.seed)
    sample_size = min(args.sample_size, len(rows))
    sample = rng.sample(rows, sample_size)
    report = provider.attach(sample, k=args.k, categories=None)

    out_rows = [{"subject_id": row["subject_id"], "offer_candidates": row.get("offer_candidates", [])}
                for row in report.rows]

    payload = {
        "generated_at": report.sync_completed_at,
        "sample_size": len(out_rows),
        "total_subjects": len(rows),
        "targeting_mode": args.targeting_mode,
        "merchants_without_offers": report.merchants_without_offers,
        "rows": out_rows,
    }
    Path(args.out).write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(f"Wrote preview for {len(out_rows)}/{len(rows)} subjects to {args.out}")
    print(f"merchants_without_offers: {report.merchants_without_offers}")


if __name__ == "__main__":
    main()
