"""Write deterministic policy decisions for the 100-person sample."""

from __future__ import annotations

import json
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.adaptation import generate_100_person_adaptation_sample


LEGACY_PATH = ROOT / "tests" / "fixtures" / "decisions_100_v2_legacy.json"
V3_PATH = ROOT / "tests" / "fixtures" / "decisions_100_v3.json"


def current_decisions() -> list[dict]:
    return [
        {"user_id": row["user_id"], "policy_decision": row["policy_decision"]}
        for row in generate_100_person_adaptation_sample(seed=41)
    ]


def main() -> None:
    V3_PATH.write_text(
        json.dumps(current_decisions(), ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
