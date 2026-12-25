#!/usr/bin/env python3
"""Decrypt a pilot backup into an empty staging directory for a restore drill."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import subprocess
import tarfile
import tempfile


ALLOWED_TOP_LEVEL = {"manifest.json", "postgres.dump", "state"}


def restore_to_staging(archive: Path, identity_file: Path, target: Path) -> Path:
    if target.exists() and any(target.iterdir()):
        raise ValueError("restore target must be empty")
    if not target.is_absolute():
        raise ValueError("restore target must be absolute")
    target.mkdir(parents=True, exist_ok=True, mode=0o700)
    with tempfile.TemporaryDirectory(prefix="nudge-restore-", dir=target) as temp_name:
        decrypted = Path(temp_name) / "snapshot.tar.gz"
        subprocess.run(["age", "--decrypt", "--identity", str(identity_file),
                        "--output", str(decrypted), str(archive)], check=True)
        with tarfile.open(decrypted, "r:gz") as tar:
            members = tar.getmembers()
            if (not members or any(member.name.split("/")[0] not in ALLOWED_TOP_LEVEL or
                                   member.issym() or member.islnk() for member in members)):
                raise ValueError("invalid backup archive")
            tar.extractall(target, filter="data")
    manifest = json.loads((target / "manifest.json").read_text(encoding="utf-8"))
    if manifest.get("format") != "nudge-pilot-backup-v1" or not (target / "postgres.dump").is_file():
        raise ValueError("invalid backup manifest")
    return target


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", required=True, type=Path)
    parser.add_argument("--identity-file", required=True, type=Path)
    parser.add_argument("--target", required=True, type=Path)
    args = parser.parse_args()
    target = restore_to_staging(args.archive, args.identity_file, args.target)
    print(json.dumps({"status": "staged", "target": str(target)}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
