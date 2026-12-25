"""Import delivery feedback for one live run's outreach manifest."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.outreach_loop import DEFAULT_OUTREACH_DIR, import_exposure_feedback
from src.subject_erasure import DEFAULT_ERASURE_PATH
from src.vault_store import DEFAULT_VAULT_PATH, LocalVaultStore


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--feedback", required=True, type=Path)
    parser.add_argument("--outreach-dir", type=Path, default=DEFAULT_OUTREACH_DIR)
    parser.add_argument("--vault", type=Path, default=DEFAULT_VAULT_PATH)
    parser.add_argument("--erasure-registry", type=Path, default=DEFAULT_ERASURE_PATH)
    parser.add_argument("--actor", required=True)
    parser.add_argument("--reason", required=True)
    parser.add_argument("--approve", action="store_true")
    args = parser.parse_args(argv)
    if not args.approve:
        parser.error("--approve is required to resolve voucher codes")
    vault = LocalVaultStore(args.vault)

    def resolve(code: str) -> str | None:
        mapping = vault.resolve_voucher_mapping(code, actor=args.actor, reason=args.reason,
                                                approval=args.approve)
        return mapping["subject_id"] if mapping else None

    accepted = import_exposure_feedback(
        args.feedback, outreach_dir=args.outreach_dir, run_id=args.run_id,
        voucher_resolver=resolve, erasure_path=args.erasure_registry)
    print(json.dumps({"run_id": args.run_id, "accepted": len(accepted)}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
