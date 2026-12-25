from __future__ import annotations

from copy import deepcopy
from email.message import Message
from io import BytesIO
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest

from src.api import NudgeEngineRequestHandler
from src.batch_runner import BatchConfig, run_policy_batch
from src.doi_review import load_doi_review_groups
from src.governance_policy import DEFAULT_POLICY
from src.offer_catalog import OfferCatalog
from src.recommender.candidate_provider import AttachReport


class BlankProvider:
    def ready(self) -> bool:
        return True

    def attach(self, rows, *, k, categories):
        return AttachReport([{**row, "offer_candidates": []} for row in rows])


def config(**updates) -> dict:
    return {
        "run_id": "doi-run-1", "run_timestamp": "2026-10-10T00:00:00Z",
        "campaign_id": "doi_campaign", "target_category": "restaurant",
        "target_behavior_type": "adoption", "holdout_ratio": 0.0,
        "allowed_methods": ["gain_frame"],
        "decision_model": {"calibration_acknowledged": True},
        "targeting_mode": "retention", "mode": "shadow",
        "governance_policy": deepcopy(DEFAULT_POLICY), **updates,
    }


def row(index: int, doi: bool | None = True, group: str = "batch-a") -> dict:
    item = {"subject_id": f"sub_{index:016x}", "consent": True,
            "vulnerability_flag": False, "experiment_group": "treatment",
            "channels_available": ["email"], "crm_export_batch": group}
    if doi is not None:
        item["double_opt_in_confirmed"] = doi
    return item


class DoiReviewTests(unittest.TestCase):
    def run_batch(self, rows: list[dict], temporary: str, *, policy: dict | None = None,
                  config_updates: dict | None = None):
        config_updates = config_updates or {}
        output = Path(temporary) / f"{config_updates.get('run_id', 'doi-run-1')}.decisions.jsonl"
        review_root = Path(temporary) / "vault" / "doi_reviews"
        campaign = config(governance_policy=policy or deepcopy(DEFAULT_POLICY), **config_updates)
        result = run_policy_batch(rows, catalog=OfferCatalog("empty", ()), provider=BlankProvider(),
                                  config=campaign, batch=BatchConfig(output_path=output,
                                                                       doi_review_dir=review_root))
        decisions = [json.loads(line) for line in output.read_text().splitlines()]
        return result, decisions, review_root

    def test_missing_doi_is_grouped_and_pending(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            rows = [row(index, None if index < 30 else True) for index in range(1000)]
            result, decisions, root = self.run_batch(rows, temporary)
            self.assertEqual(sum(item["selected_status"] == "pending_doi_review" for item in decisions), 30)
            self.assertEqual(result.review_pack["doi_review_groups"][0]["subject_count"], 30)
            self.assertEqual(len(load_doi_review_groups(root, run_id="doi-run-1")["groups"]), 1)

    def test_review_yes_no_and_duplicate_guard(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            _, _, root = self.run_batch([row(0, None)], temporary)
            status, page = self._request("GET", "/review/doi?run_id=doi-run-1", root)
            self.assertEqual(status, 200)
            self.assertIn(b"Is a Double Opt-in existing?", page)
            payload = {"run_id": "doi-run-1", "group_key": "batch-a", "decision": "yes",
                       "actor": "operator", "reason": "CRM source confirmed opt-in"}
            status, raw = self._request("POST", "/review/doi", root, json.dumps(payload).encode())
            self.assertEqual(status, 200)
            self.assertTrue(json.loads(raw)["approval"]["valid"])
            _, approved, _ = self.run_batch([row(0, None)], temporary,
                                            config_updates={"run_id": "doi-run-2",
                                                            "doi_review_source_run_id": "doi-run-1"})
            self.assertNotEqual(approved[0]["selected_status"], "pending_doi_review")
            self.assertEqual(approved[0]["doi_basis"], "review_approved")
            status, _ = self._request("POST", "/review/doi", root, json.dumps(payload).encode())
            self.assertEqual(status, 409)
            payload["decision"] = "no"
            payload["supersede"] = True
            status, _ = self._request("POST", "/review/doi", root, json.dumps(payload).encode())
            self.assertEqual(status, 200)
            _, denied, _ = self.run_batch([row(0, None)], temporary,
                                          config_updates={"run_id": "doi-run-3",
                                                          "doi_review_source_run_id": "doi-run-1"})
            self.assertEqual(denied[0]["reason_codes"], ["double_opt_in_denied_by_reviewer"])

    def test_false_doi_cannot_be_reviewed(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            _, decisions, root = self.run_batch([row(0, False)], temporary)
            self.assertEqual(decisions[0]["selected_action"], "no_action")
            self.assertEqual(decisions[0]["reason_codes"], ["double_opt_in_declined"])
            payload = {"run_id": "doi-run-1", "group_key": "batch-a", "decision": "yes",
                       "actor": "operator", "reason": "CRM source confirmed opt-in"}
            status, _ = self._request("POST", "/review/doi", root, json.dumps(payload).encode())
            self.assertEqual(status, 409)

    def test_large_review_group_has_export_warning(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            rows = [row(index, None if index < 300 else True) for index in range(1000)]
            result, _, _ = self.run_batch(rows, temporary)
            self.assertEqual(result.review_pack["doi_review_groups"][0]["warning"],
                             "export_error_suspected")

    def test_null_policy_field_marks_upstream_assumed(self) -> None:
        policy = deepcopy(DEFAULT_POLICY)
        policy["double_opt_in"]["field"] = None
        with tempfile.TemporaryDirectory() as temporary:
            result, decisions, _ = self.run_batch([row(0, None)], temporary, policy=policy)
            self.assertEqual(result.review_pack["doi_review_groups"], [])
            self.assertEqual(decisions[0]["doi_basis"], "upstream_assumed")

    @staticmethod
    def _request(method: str, path: str, root: Path, payload: bytes = b"") -> tuple[int, bytes]:
        handler = object.__new__(NudgeEngineRequestHandler)
        handler.server = SimpleNamespace(doi_review_dir=root)
        handler.path = path
        handler.rfile = BytesIO(payload)
        handler.wfile = BytesIO()
        handler.headers = Message()
        handler.headers["Content-Type"] = "application/json"
        handler.headers["Content-Length"] = str(len(payload))
        statuses = []
        handler.send_response = lambda code: statuses.append(code)
        handler.send_header = lambda *_: None
        handler.end_headers = lambda: None
        getattr(handler, f"do_{method}")()
        return statuses[0], handler.wfile.getvalue()


if __name__ == "__main__":
    unittest.main()
