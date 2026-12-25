"""Erase one subject from Gorse, the outcome store, and local identity access."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys
from urllib.parse import quote, urlparse
from urllib.request import Request, urlopen


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.outcome_store import DEFAULT_OUTCOME_LOG_PATH, LocalOutcomeStore
from src.subject_erasure import DEFAULT_ERASURE_PATH, erase_subject
from src.vault_store import DEFAULT_VAULT_PATH, LocalVaultStore


class GorseErasureHttpClient:
    def __init__(self, base_url: str, api_key: str) -> None:
        parsed = urlparse(base_url)
        if parsed.scheme != "https" or not parsed.netloc:
            raise ValueError("Gorse erasure requires an HTTPS base URL")
        if not api_key:
            raise ValueError("GORSE_API_KEY is required")
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key

    def _call(self, method: str, path: str):
        request = Request(self.base_url + path, method=method,
                          headers={"X-API-Key": self.api_key, "Accept": "application/json"})
        with urlopen(request, timeout=20) as response:
            body = response.read()
        return json.loads(body) if body else None

    def list_user_feedback(self, subject_id: str) -> list[dict]:
        result = self._call("GET", f"/api/user/{quote(subject_id, safe='')}/feedback")
        return result if isinstance(result, list) else result.get("Feedback", [])

    def delete_feedback(self, subject_id: str, item_id: str) -> None:
        self._call("DELETE", f"/api/feedback/{quote(subject_id, safe='')}/{quote(item_id, safe='')}")

    def delete_user(self, subject_id: str) -> None:
        self._call("DELETE", f"/api/user/{quote(subject_id, safe='')}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--subject-id", required=True)
    parser.add_argument("--actor", required=True)
    parser.add_argument("--reason", required=True)
    parser.add_argument("--gorse-url", default=os.environ.get("GORSE_BASE_URL"))
    parser.add_argument("--decision-log", type=Path, default=DEFAULT_OUTCOME_LOG_PATH)
    parser.add_argument("--vault", type=Path, default=DEFAULT_VAULT_PATH)
    parser.add_argument("--erasure-registry", type=Path, default=DEFAULT_ERASURE_PATH)
    parser.add_argument("--governance-policy", type=Path, default=ROOT / "config/governance_policy.json")
    args = parser.parse_args(argv)
    if not args.gorse_url:
        parser.error("--gorse-url or GORSE_BASE_URL is required for remote deletion")
    client = GorseErasureHttpClient(args.gorse_url, os.environ.get("GORSE_API_KEY", ""))
    policy = json.loads(args.governance_policy.read_text(encoding="utf-8"))
    store = LocalOutcomeStore(args.decision_log,
                              retention_days=int(policy.get("retention", {}).get("decision_log_days", 365)))
    report = erase_subject(args.subject_id, reason=args.reason, actor=args.actor,
                           gorse_client=client, outcome_store=store, policy=policy,
                           vault_store=LocalVaultStore(args.vault), registry_path=args.erasure_registry)
    print(json.dumps(report.as_dict(), sort_keys=True))
    return 1 if report.remote_error else 0


if __name__ == "__main__":
    raise SystemExit(main())
