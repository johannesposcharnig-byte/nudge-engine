"""Run a local batch from CSV or JSONL analytics rows."""

from __future__ import annotations

import argparse
import csv
from datetime import date
import json
import os
import sys
from pathlib import Path
from typing import Iterator


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.batch_runner import BatchConfig, run_policy_batch, validate_campaign_config
from src.doi_review import load_doi_review_groups
from src.governance_policy import load_governance_policy
from src.offer_catalog import load_merchants, load_offer_catalog
from src.outcome_store import DEFAULT_OUTCOME_LOG_PATH, LocalOutcomeStore
from src.subject_erasure import erase_subject, load_erased_subjects
from src.recommender.candidate_provider import (GorseCandidateProvider, NullCandidateProvider,
                                                RecordedCandidateProvider)
from src.recommender.gorse_client import GorseClient
from src.recommender.gorse_sync import (build_gorse_feedback, build_gorse_items,
                                        build_gorse_users, sync)


def input_rows(path: Path) -> Iterator[dict]:
    with path.open("r", encoding="utf-8", newline="") as source:
        if path.suffix.lower() == ".csv":
            for row in csv.DictReader(source):
                parsed = {}
                for key, value in row.items():
                    try:
                        parsed[key] = json.loads(value) if value else None
                    except (TypeError, json.JSONDecodeError):
                        parsed[key] = value
                yield parsed
        else:
            for line in source:
                if line.strip():
                    yield json.loads(line)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rows", required=True, type=Path)
    parser.add_argument("--catalog", type=Path)
    parser.add_argument("--merchants", type=Path, default=ROOT / "config" / "merchants.json")
    parser.add_argument("--provider", required=True, choices=("null", "recorded", "gorse"))
    parser.add_argument("--config", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--recorded-candidates", type=Path)
    parser.add_argument("--events", type=Path, help="Pseudonymized event JSONL/CSV for purchase feedback")
    parser.add_argument("--gorse-url", default=os.environ.get("GORSE_BASE_URL"))
    parser.add_argument("--gorse-sync-state", type=Path,
                        default=ROOT / "vault" / "recommender_sync_state.json")
    parser.add_argument("--decision-log", type=Path)
    parser.add_argument("--doi-review-dir", type=Path)
    args = parser.parse_args()
    config = json.loads(args.config.read_text(encoding="utf-8"))
    if args.provider in {"recorded", "gorse"}:
        if args.catalog is None:
            parser.error("--catalog is required for the selected provider")
        policy = load_governance_policy(config.get("governance_policy_path"))
        merchants = load_merchants(args.merchants)
        catalog = load_offer_catalog(
            args.catalog, merchants=merchants,
            governance_policy=policy,
            import_date=date.fromisoformat(str(config.get("run_timestamp") or date.today().isoformat())[:10]),
        )
        if args.provider == "recorded":
            recorded_path = args.recorded_candidates or config.get("recorded_candidates_path")
            if recorded_path is None:
                parser.error("--recorded-candidates is required for the recorded provider")
            provider = RecordedCandidateProvider(catalog, recorded_path,
                                                 targeting_mode=config.get("targeting_mode", "discovery"),
                                                 run_timestamp=config.get("run_timestamp", "2026-10-10T00:00:00Z"))
        else:
            if not args.gorse_url or not os.environ.get("GORSE_API_KEY"):
                parser.error("--gorse-url/GORSE_BASE_URL and GORSE_API_KEY are required")
            client = GorseClient(args.gorse_url, os.environ["GORSE_API_KEY"])
            completed_at = None
            if client.ready() and not validate_campaign_config(config, governance_policy=policy):
                users = []
                history = []
                row_chunk = []
                consent_policy = policy.as_dict()["consent"]
                doi_policy = policy.as_dict().get("double_opt_in", {})
                doi_field = doi_policy.get("field")
                review_root = args.doi_review_dir or args.out.parent / "doi_reviews"
                reviewed = (load_doi_review_groups(review_root, run_id=str(config["doi_review_source_run_id"]))
                            if config.get("doi_review_source_run_id") else None)
                erased = load_erased_subjects()
                external_events = list(input_rows(args.events)) if args.events is not None else []
                externally_withdrawn = {
                    str(event["subject_id"]) for event in external_events
                    if event.get("event_type") == "consent_withdrawn" and event.get("subject_id")
                }

                def erase_before_sync(subject_id: str) -> None:
                    deletion = erase_subject(
                        subject_id, reason="consent_withdrawn", actor="run_batch",
                        gorse_client=client,
                        outcome_store=LocalOutcomeStore(args.decision_log or DEFAULT_OUTCOME_LOG_PATH),
                        policy=policy.as_dict(),
                    )
                    if deletion.remote_error:
                        parser.error(f"Gorse erasure failed: {deletion.remote_error}")
                    erased.add(subject_id)

                for row in input_rows(args.rows):
                    observations = row.get("observations") or row.get("events") or []
                    withdrawn = (row.get("consent_withdrawn") is True or
                                 row.get("event_type") == "consent_withdrawn" or
                                 row.get("subject_id") in externally_withdrawn or
                                 any(isinstance(event, dict) and event.get("event_type") == "consent_withdrawn"
                                     for event in observations))
                    if withdrawn and row.get("subject_id") not in erased:
                        erase_before_sync(str(row["subject_id"]))
                    if withdrawn or row.get("subject_id") in erased:
                        continue
                    group_key = str(row.get(doi_policy.get("review_group_field")) or row.get("subject_id"))
                    answer = None
                    if (reviewed and row.get("subject_id") in
                            reviewed.get("subjects_by_group", {}).get(group_key, [])):
                        answer = next((item for item in reversed(reviewed["answers"])
                                       if item["group_key"] == group_key), None)
                    doi_approved = (doi_field is None or row.get(doi_field) is True or
                                    (row.get(doi_field) is not False and answer and
                                     answer.get("decision") == "yes"))
                    if not doi_approved:
                        continue
                    row_chunk.append(row)
                    if len(row_chunk) >= 500:
                        users.extend(build_gorse_users(
                            row_chunk,
                            label_allowlist=tuple(config.get("recommender", {}).get("user_label_allowlist", [])),
                            profiling_gate_enabled=bool(consent_policy["profiling_gate_enabled"]),
                        ))
                        row_chunk.clear()
                    for event in observations:
                        if isinstance(event, dict):
                            history.append({"subject_id": row.get("subject_id"), **event})
                if row_chunk:
                    users.extend(build_gorse_users(
                        row_chunk,
                        label_allowlist=tuple(config.get("recommender", {}).get("user_label_allowlist", [])),
                        profiling_gate_enabled=bool(consent_policy["profiling_gate_enabled"]),
                    ))
                for subject_id in sorted(externally_withdrawn - erased):
                    erase_before_sync(subject_id)
                history.extend(external_events)
                users = [user for user in users if user["UserId"] not in erased]
                items = build_gorse_items(
                    merchants, policy=policy.as_dict(),
                    timestamp=config.get("run_timestamp"),
                )
                feedback = build_gorse_feedback(
                    history, catalog=catalog, merchants=merchants, policy=policy.as_dict(),
                    allowed_subject_ids={user["UserId"] for user in users},
                )
                report = sync(
                    client, users=users, items=items, feedback=feedback,
                    key_version=config.get("recommender", {}).get("subject_key_version", "v1"),
                    state_path=args.gorse_sync_state,
                    hidden_item_ids=[item["merchant_id"] for item in merchants.merchants
                                     if not item["active"] or set(item["categories"]) &
                                     set(policy.as_dict().get("sensitive_categories", []))],
                )
                completed_at = report.sync_completed_at
            provider = GorseCandidateProvider(
                client, catalog, targeting_mode=config.get("targeting_mode", "discovery"),
                run_timestamp=config.get("run_timestamp"),
                max_offers_per_subject=int(config.get("recommender", {}).get("max_offers_per_subject", 3)),
                sync_completed_at=completed_at,
            )
    else:
        catalog = json.loads(args.catalog.read_text(encoding="utf-8")) if args.catalog else None
        provider = NullCandidateProvider()
    result = run_policy_batch(
        input_rows(args.rows), catalog=catalog, provider=provider,
        config=config, batch=BatchConfig(output_path=args.out, decision_log_path=args.decision_log,
                                         doi_review_dir=args.doi_review_dir),
    )
    print(json.dumps({"status": result.status, "rows_decided": result.rows_decided,
                      "run_id": result.run_id, "output_path": str(args.out)}, sort_keys=True))
    return 1 if result.status in {"hold", "aborted"} else 0


if __name__ == "__main__":
    raise SystemExit(main())
