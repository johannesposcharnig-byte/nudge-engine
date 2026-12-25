#!/usr/bin/env python3
"""Check container, Gorse, disk and batch health without exposing credentials."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[2]
COMPOSE = ROOT / "deploy/gorse/docker-compose.yml"
SERVER_COMPOSE = ROOT / "deploy/server/docker-compose.server.yml"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def check(state_root: Path, *, env_file: Path, min_free_fraction: float = 0.10,
          max_batch_age_hours: int = 36, max_batch_duration_s: int = 7200,
          project: str = "nudge-gorse", gorse_url: str = "http://127.0.0.1:8088",
          backup_dir: Path | None = None, max_backup_age_hours: int = 36) -> dict:
    from src.recommender.gorse_client import GorseClient

    problems: list[str] = []
    compose = ["docker", "compose", "--env-file", str(env_file),
               "-p", project, "-f", str(COMPOSE), "-f", str(SERVER_COMPOSE)]
    try:
        result = subprocess.run(compose + ["ps", "--format", "json"], capture_output=True,
                                text=True, check=True, timeout=30)
        services = {}
        for line in result.stdout.splitlines():
            if line.strip():
                item = json.loads(line)
                services[item["Service"]] = item
        restarts = {}
        for name in ("gorse", "postgres", "redis"):
            item = services.get(name)
            if not item or item.get("State") != "running":
                problems.append(f"container_not_running:{name}")
            elif name != "gorse" and item.get("Health") != "healthy":
                problems.append(f"container_unhealthy:{name}")
            if item and item.get("ID"):
                count = subprocess.run(["docker", "inspect", "--format", "{{.RestartCount}}", item["ID"]],
                                       capture_output=True, text=True, check=True, timeout=10)
                restarts[name] = int(count.stdout.strip())
        restart_path = state_root / "status/container_restarts.json"
        previous = json.loads(restart_path.read_text(encoding="utf-8")) if restart_path.exists() else {}
        for name, count in restarts.items():
            if count > int(previous.get(name, count)):
                problems.append(f"container_restarted:{name}")
        restart_path.parent.mkdir(parents=True, exist_ok=True)
        temporary = restart_path.with_suffix(".tmp")
        temporary.write_text(json.dumps(restarts, sort_keys=True), encoding="utf-8")
        temporary.replace(restart_path)
    except (OSError, subprocess.SubprocessError, ValueError, KeyError):
        problems.append("compose_status_unavailable")

    key = os.environ.get("GORSE_API_KEY")
    if not key or not GorseClient(gorse_url, key).ready():
        problems.append("gorse_not_ready")
    try:
        usage = shutil.disk_usage(state_root)
        if usage.free / usage.total < min_free_fraction:
            problems.append("disk_space_low")
    except OSError:
        problems.append("state_disk_unavailable")

    pending = [directory for directory in (state_root / "inbox").glob("*")
               if directory.is_dir() and (directory / "manifest.json").is_file()
               and not (state_root / "status" / f"{directory.name}.json").exists()]
    if pending and (state_root / "status/schedule_enabled").exists():
        oldest = min(directory.stat().st_mtime for directory in pending)
        if datetime.now(timezone.utc).timestamp() - oldest > max_batch_age_hours * 3600:
            problems.append("upload_pending_stale")
    latest = state_root / "status/latest.json"
    if latest.exists():
        try:
            payload = json.loads(latest.read_text(encoding="utf-8"))
            if payload.get("status") != "completed" or payload.get("exit_code") != 0:
                problems.append("batch_failed")
            if float(payload.get("duration_s", 0)) > max_batch_duration_s:
                problems.append("batch_slow")
        except (ValueError, KeyError, TypeError, OSError):
            problems.append("batch_status_invalid")
    if backup_dir is not None:
        backups = sorted(backup_dir.glob("nudge-pilot-*.tar.gz.age"), reverse=True)
        if not backups:
            problems.append("backup_missing")
        elif (datetime.now(timezone.utc).timestamp() - backups[0].stat().st_mtime >
              max_backup_age_hours * 3600):
            problems.append("backup_stale")
        try:
            backup_usage = shutil.disk_usage(backup_dir)
            if backup_usage.free / backup_usage.total < min_free_fraction:
                problems.append("backup_disk_space_low")
        except OSError:
            problems.append("backup_disk_unavailable")
    return {"status": "ok" if not problems else "error", "problems": problems}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state-root", required=True, type=Path)
    parser.add_argument("--env-file", required=True, type=Path)
    parser.add_argument("--project", default="nudge-gorse")
    parser.add_argument("--gorse-url", default="http://127.0.0.1:8088")
    parser.add_argument("--backup-dir", type=Path)
    args = parser.parse_args()
    result = check(args.state_root, env_file=args.env_file,
                   project=args.project, gorse_url=args.gorse_url,
                   backup_dir=args.backup_dir)
    print(json.dumps(result, sort_keys=True))
    return 0 if result["status"] == "ok" else 2


if __name__ == "__main__":
    raise SystemExit(main())
