#!/usr/bin/env python3
"""Register externally supplied batch files after bounded, streaming validation."""

from __future__ import annotations

import argparse
import csv
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import secrets
import shutil
import sys
import tempfile
from typing import Iterator


ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.batch_runner import validate_campaign_config
from src.governance_policy import load_governance_policy
from src.local_batch_intake import (ALLOWED_CONFIG_KEYS, IntakeError, _check_safe_values,
                                    _validate_event, _validate_subject)
from src.offer_catalog import load_merchants, load_offer_catalog


MAX_FILE_BYTES = 500_000_000
MAX_RECORDS = 100_000
MAX_EVENTS = 250_000
SMALL_JSON_BYTES = 5_000_000
CANONICAL = {"rows": ("jsonl", "csv"), "events": ("jsonl", "csv"),
             "merchants": ("json",), "catalog": ("json",), "config": ("json",)}


def _source_file(source_dir: Path, kind: str) -> Path | None:
    found = [source_dir / f"{kind}.{suffix}" for suffix in CANONICAL[kind]
             if (source_dir / f"{kind}.{suffix}").exists()]
    if len(found) > 1:
        raise IntakeError("duplicate_file_kind")
    if found and (found[0].is_symlink() or not found[0].is_file()):
        raise IntakeError("source_must_be_regular_file")
    return found[0] if found else None


def _copy_bounded(source: Path, target: Path) -> str:
    if source.stat().st_size > MAX_FILE_BYTES:
        raise IntakeError("file_too_large")
    digest = hashlib.sha256()
    total = 0
    with source.open("rb") as input_file, target.open("xb") as output_file:
        while block := input_file.read(1024 * 1024):
            total += len(block)
            if total > MAX_FILE_BYTES:
                raise IntakeError("file_too_large")
            output_file.write(block)
            digest.update(block)
    target.chmod(0o600)
    return digest.hexdigest()


def _records(path: Path) -> Iterator[dict]:
    with path.open("r", encoding="utf-8", newline="") as stream:
        if path.suffix == ".jsonl":
            for line in stream:
                if line.strip():
                    try:
                        row = json.loads(line)
                    except json.JSONDecodeError as exc:
                        raise IntakeError("invalid_jsonl") from exc
                    if not isinstance(row, dict):
                        raise IntakeError("records_must_be_objects")
                    yield row
        else:
            reader = csv.DictReader(stream)
            if not reader.fieldnames or len(reader.fieldnames) != len(set(reader.fieldnames)):
                raise IntakeError("invalid_csv_header")
            for source in reader:
                if None in source:
                    raise IntakeError("invalid_csv_columns")
                row = {}
                for key, value in source.items():
                    try:
                        row[key] = json.loads(value) if value else None
                    except json.JSONDecodeError:
                        row[key] = value
                yield row


def _validate_staged(paths: dict[str, Path | None], *, classification: str) -> dict:
    ids = set()
    count = consent = doi = 0
    for row in _records(paths["rows"]):
        count += 1
        if count > MAX_RECORDS:
            raise IntakeError("too_many_rows")
        _check_safe_values(row)
        subject_id = _validate_subject(row)
        if subject_id in ids:
            raise IntakeError("duplicate_subject_id")
        ids.add(subject_id)
        consent += row.get("consent") is True
        doi += row.get("double_opt_in_confirmed") is True
    if not count:
        raise IntakeError("empty_rows")
    events = 0
    if paths["events"] is not None:
        for event in _records(paths["events"]):
            events += 1
            if events > MAX_EVENTS:
                raise IntakeError("too_many_events")
            _check_safe_values(event)
            _validate_event(event, subject_ids=ids)
    try:
        merchants = json.loads(paths["merchants"].read_text(encoding="utf-8"))
        catalog = json.loads(paths["catalog"].read_text(encoding="utf-8"))
        config = json.loads(paths["config"].read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise IntakeError("invalid_json") from exc
    _check_safe_values(merchants)
    _check_safe_values(catalog)
    _check_safe_values(config)
    if not isinstance(config, dict) or config.get("mode") != "shadow" or set(config) - ALLOWED_CONFIG_KEYS:
        raise IntakeError("shadow_config_required")
    policy = load_governance_policy()
    try:
        reasons = validate_campaign_config({**config, "run_id": "upload-pending",
                                            "run_timestamp": datetime.now(timezone.utc).isoformat()},
                                           governance_policy=policy)
    except (KeyError, TypeError, ValueError) as exc:
        raise IntakeError("invalid_campaign_config") from exc
    if reasons:
        raise IntakeError("invalid_campaign_config")
    try:
        load_offer_catalog(paths["catalog"], merchants=load_merchants(paths["merchants"]),
                           governance_policy=policy, import_date=datetime.now(timezone.utc).date())
    except (KeyError, TypeError, ValueError) as exc:
        raise IntakeError("invalid_catalog") from exc
    return {"classification": classification, "rows": count, "events": events,
            "consent_true": consent, "double_opt_in_true": doi,
            "uploaded_at": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
            "batch_started": False, "gorse_sync_started": False}


def register_files(source_dir: Path, state_root: Path, *, classification: str,
                   allow_real_staging: bool = False) -> dict:
    if classification not in {"synthetic", "real"}:
        raise IntakeError("invalid_classification")
    if classification == "real" and not allow_real_staging:
        raise IntakeError("real_staging_not_enabled")
    if not source_dir.is_absolute() or not state_root.is_absolute() or source_dir.is_symlink():
        raise IntakeError("absolute_safe_paths_required")
    unexpected = sorted(path.name for path in source_dir.iterdir()
                        if path.name not in {f"{kind}.{suffix}" for kind, suffixes in CANONICAL.items()
                                             for suffix in suffixes})
    if unexpected:
        raise IntakeError("unknown_source_file")
    sources = {kind: _source_file(source_dir, kind) for kind in CANONICAL}
    if any(sources[kind] is None for kind in ("rows", "merchants", "catalog", "config")):
        raise IntakeError("rows_merchants_catalog_config_required")
    for kind in ("merchants", "catalog", "config"):
        if sources[kind].stat().st_size > SMALL_JSON_BYTES:
            raise IntakeError("json_file_too_large")
    inbox = state_root / "inbox"
    staging = state_root / ".intake-staging"
    for path in (inbox, staging):
        if path.is_symlink():
            raise IntakeError("unsafe_state_root")
        path.mkdir(parents=True, exist_ok=True, mode=0o700)
        if path.stat().st_mode & 0o077:
            raise IntakeError("state_root_permissions_too_open")
    temporary = Path(tempfile.mkdtemp(prefix=".register-", dir=staging))
    try:
        paths = {}
        hashes = {}
        for kind, source in sources.items():
            if source is None:
                paths[kind] = None
                continue
            target = temporary / source.name
            hashes[source.name] = _copy_bounded(source, target)
            paths[kind] = target
        summary = _validate_staged(paths, classification=classification)
        summary["files"] = sorted(hashes)
        summary["sha256"] = hashes
        manifest = temporary / "manifest.json"
        manifest.write_text(json.dumps(summary, sort_keys=True) + "\n", encoding="utf-8")
        manifest.chmod(0o600)
        upload_id = secrets.token_hex(12)
        temporary.rename(inbox / upload_id)
    except Exception:
        shutil.rmtree(temporary)
        raise
    return {**summary, "upload_id": upload_id, "stored_at": str(inbox / upload_id)}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-dir", required=True, type=Path)
    parser.add_argument("--state-root", required=True, type=Path)
    parser.add_argument("--classification", required=True, choices=("synthetic", "real"))
    parser.add_argument("--allow-real-staging", action="store_true")
    args = parser.parse_args()
    try:
        result = register_files(args.source_dir, args.state_root,
                                classification=args.classification,
                                allow_real_staging=args.allow_real_staging)
    except (IntakeError, OSError) as exc:
        print(json.dumps({"status": "rejected", "reason": str(exc)}))
        return 2
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
