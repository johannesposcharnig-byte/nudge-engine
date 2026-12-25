#!/usr/bin/env python3
"""Run uploaded batches through the existing CLI; never generate input rows."""

from __future__ import annotations

import argparse
from datetime import date, datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
from urllib.parse import urlsplit


ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.batch_runner import validate_campaign_config
from src.governance_policy import load_governance_policy
from src.offer_catalog import load_merchants, load_offer_catalog


UPLOAD_ID = re.compile(r"[0-9a-f]{24}\Z")
REQUIRED_REAL_GATES = (
    "g2_consent_binding", "g4_full_export_identity_check", "encrypted_storage",
    "production_secrets", "authenticated_access", "persistent_audit",
)


class UploadRunError(ValueError):
    pass


def _write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(payload, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")
    temporary.chmod(0o600)
    temporary.replace(path)


def _path_for(files: list[str], kind: str, directory: Path) -> Path | None:
    matches = [name for name in files if name.split(".", 1)[0] == kind]
    if len(matches) > 1:
        raise UploadRunError("duplicate_file_kind")
    return directory / matches[0] if matches else None


def _check_real_gate(gate_path: Path | None, manifest: dict) -> None:
    if gate_path is None or not gate_path.is_file() or gate_path.stat().st_mode & 0o022:
        raise UploadRunError("real_data_gate_missing_or_unprotected")
    try:
        gate = json.loads(gate_path.read_text(encoding="utf-8"))
        expires = datetime.fromisoformat(gate["expires_at"].replace("Z", "+00:00"))
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise UploadRunError("real_data_gate_invalid") from exc
    if (not isinstance(gate, dict) or gate.get("status") != "approved" or
            not all(gate.get(name) is True for name in REQUIRED_REAL_GATES) or
            not gate.get("evidence_ref") or expires.tzinfo is None or
            expires <= datetime.now(timezone.utc)):
        raise UploadRunError("real_data_gate_not_approved")
    hashes = manifest["sha256"]
    if (gate.get("rows_sha256") != next((digest for name, digest in hashes.items() if name.startswith("rows.")), None)
            or gate.get("events_sha256") != next((digest for name, digest in hashes.items() if name.startswith("events.")), None)):
        raise UploadRunError("real_data_gate_file_mismatch")


def verify_upload(state_root: Path, upload_id: str, *, gate_path: Path | None = None) -> dict:
    if not UPLOAD_ID.fullmatch(upload_id):
        raise UploadRunError("invalid_upload_id")
    directory = state_root / "inbox" / upload_id
    if directory.is_symlink() or not directory.is_dir():
        raise UploadRunError("upload_not_found")
    try:
        manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise UploadRunError("manifest_invalid") from exc
    hashes = manifest.get("sha256")
    if not isinstance(hashes, dict) or not hashes:
        raise UploadRunError("manifest_invalid")
    for filename, expected in hashes.items():
        if (not re.fullmatch(r"(rows|events)\.(csv|jsonl)|(?:merchants|catalog|config)\.json", filename)
                or (directory / filename).is_symlink()):
            raise UploadRunError("manifest_invalid")
        try:
            actual = hashlib.sha256((directory / filename).read_bytes()).hexdigest()
        except OSError as exc:
            raise UploadRunError("upload_file_missing") from exc
        if actual != expected:
            raise UploadRunError("upload_checksum_mismatch")
    files = list(hashes)
    paths = {kind: _path_for(files, kind, directory) for kind in ("rows", "events", "merchants", "catalog", "config")}
    if any(paths[name] is None for name in ("rows", "merchants", "catalog", "config")):
        raise UploadRunError("upload_incomplete")
    try:
        config = json.loads(paths["config"].read_text(encoding="utf-8"))
        config = {**config, "run_id": f"upload-{upload_id}",
                  "run_timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")}
        policy = load_governance_policy(config.get("governance_policy_path"))
        reasons = validate_campaign_config(config, governance_policy=policy)
        if reasons or config.get("mode") != "shadow":
            raise UploadRunError("shadow_config_invalid")
        load_offer_catalog(paths["catalog"], merchants=load_merchants(paths["merchants"]),
                           governance_policy=policy,
                           import_date=date.fromisoformat(config["run_timestamp"][:10]))
    except (OSError, ValueError, KeyError, TypeError) as exc:
        if isinstance(exc, UploadRunError):
            raise
        raise UploadRunError("catalog_or_config_invalid") from exc
    if manifest.get("classification") == "real":
        _check_real_gate(gate_path, manifest)
    elif manifest.get("classification") != "synthetic":
        raise UploadRunError("classification_invalid")
    return {"manifest": manifest, "paths": paths, "config": config}


def _validate_url(url: str) -> None:
    parsed = urlsplit(url)
    if (parsed.scheme != "http" or parsed.hostname != "127.0.0.1" or not parsed.port or
            parsed.path or parsed.query or parsed.fragment or parsed.username or parsed.password):
        raise UploadRunError("gorse_url_must_be_loopback")


def run_upload(state_root: Path, upload_id: str, *, gate_path: Path | None = None,
               gorse_url: str = "http://127.0.0.1:8088") -> dict:
    """Verify exact uploaded bytes, then run one shadow batch under a shared lock."""
    if not state_root.is_absolute():
        raise UploadRunError("state_root_must_be_absolute")
    _validate_url(gorse_url)
    if not os.environ.get("GORSE_API_KEY"):
        raise UploadRunError("gorse_api_key_missing")
    status_path = state_root / "status" / f"{upload_id}.json"
    lock_path = state_root / "locks" / "batch.lock"
    lock_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with lock_path.open("a+") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise UploadRunError("batch_already_running") from exc
        if status_path.exists():
            raise UploadRunError("upload_already_run")
        verified = verify_upload(state_root, upload_id, gate_path=gate_path)
        paths = verified["paths"]
        config = verified["config"]
        output = state_root / "output" / f"{upload_id}.decisions.jsonl"
        output.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        execution_config = state_root / "work" / f"{upload_id}.config.json"
        _write_json(execution_config, config)
        command = [sys.executable, str(ROOT / "scripts" / "run_batch.py"),
                   "--provider", "gorse", "--rows", str(paths["rows"]),
                   "--catalog", str(paths["catalog"]), "--merchants", str(paths["merchants"]),
                   "--config", str(execution_config),
                   "--out", str(output), "--decision-log",
                   str(state_root / "vault" / "calibration" / "decision_log.json"),
                   "--gorse-sync-state", str(state_root / "vault" / "recommender_sync_state.json"),
                   "--gorse-url", gorse_url]
        if paths["events"] is not None:
            command += ["--events", str(paths["events"])]
        started = time.monotonic()
        _write_json(status_path, {"upload_id": upload_id, "status": "running"})
        try:
            completed = subprocess.run(command, cwd=state_root, text=True,
                                       capture_output=True, check=False, timeout=7200)
            try:
                reported = json.loads(completed.stdout.strip().splitlines()[-1])
                status = str(reported["status"])
            except (IndexError, ValueError, KeyError, TypeError):
                status = "error"
            summary = {"upload_id": upload_id, "run_id": config["run_id"],
                       "classification": verified["manifest"]["classification"],
                       "status": status, "exit_code": completed.returncode,
                       "rows": verified["manifest"]["rows"],
                       "finished_at": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
                       "duration_s": round(time.monotonic() - started, 3),
                       "output_path": str(output), "review_path": str(output) + ".review.md"}
            review_json = Path(str(output) + ".review.json")
            if review_json.is_file():
                try:
                    review = json.loads(review_json.read_text(encoding="utf-8"))
                    summary["review_status"] = review["report"]["executive_summary"]["status"]
                except (OSError, ValueError, KeyError, TypeError):
                    summary["review_status"] = "unavailable"
            summary["status_meaning"] = "Batch status is technical; review_status governs interpretation."
        except subprocess.TimeoutExpired:
            summary = {"upload_id": upload_id, "run_id": config["run_id"],
                       "status": "aborted", "exit_code": 2, "reason": "batch_timeout",
                       "finished_at": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")}
        except OSError:
            summary = {"upload_id": upload_id, "run_id": config["run_id"],
                       "status": "error", "exit_code": 2,
                       "finished_at": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")}
        _write_json(status_path, summary)
        _write_json(state_root / "status" / "latest.json", summary)
        return summary


def run_pending(state_root: Path, *, gate_path: Path | None = None,
                gorse_url: str = "http://127.0.0.1:8088") -> int:
    inbox = state_root / "inbox"
    if not inbox.is_dir():
        return 0
    failures = 0
    for directory in sorted(inbox.iterdir()):
        upload_id = directory.name
        if not directory.is_dir() or not UPLOAD_ID.fullmatch(upload_id) or (state_root / "status" / f"{upload_id}.json").exists():
            continue
        try:
            summary = run_upload(state_root, upload_id, gate_path=gate_path, gorse_url=gorse_url)
            print(json.dumps(summary, sort_keys=True))
            if summary["status"] != "completed" or summary["exit_code"] != 0:
                failures += 1
        except UploadRunError as exc:
            print(json.dumps({"upload_id": upload_id, "status": "hold", "reason": str(exc)}))
            failures += 1
    return 2 if failures else 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state-root", type=Path, required=True)
    parser.add_argument("--upload-id")
    parser.add_argument("--pending", action="store_true")
    parser.add_argument("--real-data-gate", type=Path)
    parser.add_argument("--gorse-url", default=os.environ.get("GORSE_BASE_URL", "http://127.0.0.1:8088"))
    args = parser.parse_args()
    if bool(args.upload_id) == bool(args.pending):
        parser.error("specify exactly one of --upload-id and --pending")
    try:
        if args.pending:
            return run_pending(args.state_root, gate_path=args.real_data_gate, gorse_url=args.gorse_url)
        result = run_upload(args.state_root, args.upload_id,
                            gate_path=args.real_data_gate, gorse_url=args.gorse_url)
    except UploadRunError as exc:
        print(json.dumps({"status": "hold", "reason": str(exc)}))
        return 2
    print(json.dumps(result, sort_keys=True))
    return 0 if result["status"] == "completed" and result["exit_code"] == 0 else 2


if __name__ == "__main__":
    raise SystemExit(main())
