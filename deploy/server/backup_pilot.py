#!/usr/bin/env python3
"""Create an encrypted PostgreSQL and file-state backup for the single-server pilot."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import fcntl
import json
import os
from pathlib import Path
import subprocess
import tarfile
import tempfile


ROOT = Path(__file__).resolve().parents[2]
COMPOSE = ROOT / "deploy/gorse/docker-compose.yml"
SERVER_COMPOSE = ROOT / "deploy/server/docker-compose.server.yml"
STATE_NAMES = ("vault", "inbox", "output", "work", "status")


def backup(state_root: Path, backup_dir: Path, *, recipient_file: Path,
           env_file: Path, keep: int = 7, project: str = "nudge-gorse") -> Path:
    if not state_root.is_absolute() or not backup_dir.is_absolute() or keep < 1:
        raise ValueError("absolute state/backup paths and positive keep count required")
    if backup_dir == state_root or state_root in backup_dir.parents:
        raise ValueError("backup directory must be separate from state directory")
    recipient = recipient_file.read_text(encoding="utf-8").strip()
    if not recipient.startswith("age1") or "\n" in recipient:
        raise ValueError("recipient file must contain one age public recipient")
    backup_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    (state_root / "locks").mkdir(parents=True, exist_ok=True)
    with (state_root / "locks" / "batch.lock").open("a+") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        with tempfile.TemporaryDirectory(prefix="nudge-backup-", dir=backup_dir) as temp_name:
            temp = Path(temp_name)
            dump = temp / "postgres.dump"
            compose = ["docker", "compose", "--env-file", str(env_file),
                       "-p", project, "-f", str(COMPOSE), "-f", str(SERVER_COMPOSE)]
            with dump.open("wb") as stream:
                subprocess.run(compose + ["exec", "-T", "postgres", "pg_dump", "-U", "gorse",
                                          "-d", "gorse", "-Fc"], stdout=stream, check=True)
            archive = temp / "snapshot.tar.gz"
            with tarfile.open(archive, "w:gz") as tar:
                tar.add(dump, arcname="postgres.dump")
                for name in STATE_NAMES:
                    path = state_root / name
                    if path.exists():
                        tar.add(path, arcname=f"state/{name}")
                manifest = temp / "manifest.json"
                manifest.write_text(json.dumps({"created_at": datetime.now(timezone.utc).isoformat(),
                                                "format": "nudge-pilot-backup-v1",
                                                "state_names": STATE_NAMES}, sort_keys=True), encoding="utf-8")
                tar.add(manifest, arcname="manifest.json")
            stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
            target = backup_dir / f"nudge-pilot-{stamp}.tar.gz.age"
            temporary = temp / "encrypted.age"
            subprocess.run(["age", "--recipient", recipient, "--output", str(temporary),
                            str(archive)], check=True)
            os.replace(temporary, target)
        for obsolete in sorted(backup_dir.glob("nudge-pilot-*.tar.gz.age"), reverse=True)[keep:]:
            obsolete.unlink()
    return target


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state-root", required=True, type=Path)
    parser.add_argument("--backup-dir", required=True, type=Path)
    parser.add_argument("--recipient-file", required=True, type=Path)
    parser.add_argument("--env-file", required=True, type=Path)
    parser.add_argument("--project", default="nudge-gorse")
    args = parser.parse_args()
    target = backup(args.state_root, args.backup_dir,
                    recipient_file=args.recipient_file, env_file=args.env_file,
                    project=args.project)
    print(json.dumps({"status": "completed", "backup": str(target)}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
