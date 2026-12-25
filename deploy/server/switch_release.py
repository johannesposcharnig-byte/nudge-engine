#!/usr/bin/env python3
"""Atomically point the server's current symlink at a checked release."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path


def switch(releases_root: Path, current_link: Path, release: str) -> dict[str, str | None]:
    if not release or "/" in release or release in {".", ".."}:
        raise ValueError("release must be a directory name")
    target = (releases_root / release).resolve(strict=True)
    if target.parent != releases_root.resolve(strict=True):
        raise ValueError("release must be directly below releases root")
    if not (target / "deploy/gorse/docker-compose.yml").is_file() or not (target / "scripts/run_batch.py").is_file():
        raise ValueError("release lacks required files")
    if current_link.exists() and not current_link.is_symlink():
        raise ValueError("current path must be a symlink")
    previous = str(current_link.resolve()) if current_link.is_symlink() else None
    temporary = current_link.with_name(current_link.name + ".next")
    if temporary.exists() or temporary.is_symlink():
        raise ValueError("temporary release link already exists")
    temporary.symlink_to(target)
    os.replace(temporary, current_link)
    return {"previous": previous, "current": str(target)}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--releases-root", type=Path, default=Path("/opt/nudge-engine/releases"))
    parser.add_argument("--current-link", type=Path, default=Path("/opt/nudge-engine/current"))
    parser.add_argument("--release", required=True)
    args = parser.parse_args()
    print(json.dumps(switch(args.releases_root, args.current_link, args.release), sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
