from __future__ import annotations

import json
from email.message import Message
from io import BytesIO
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest

from src.api import NudgeEngineRequestHandler, analyze_payload, run_server


ROOT = Path(__file__).resolve().parents[1]
API_FIXTURE = ROOT / "tests" / "fixtures" / "api_activation_payload.json"


class ApiTests(unittest.TestCase):
    def test_analyze_payload_returns_report_for_valid_customer_rows(self) -> None:
        status, body = analyze_payload(
            {
                "question": "Which nudge should we test?",
                "identity_fields": ["user_id"],
                "customer_rows": [
                    {
                        "user_id": f"u{index}",
                        "event_time": f"2026-05-{(index % 28) + 1:02d}T09:00:00Z",
                        "activation_score": 1 if index % 2 else 0,
                        "consent": True,
                        "experiment_group": "treatment" if index % 2 else "control",
                        "friction_signal": 0.4,
                        "resistance_signal": 0.2,
                        "reward_calibrated": True,
                        "guardrails": ["consent", "frequency_cap", "protected_state_check", "no_dark_patterns"],
                        "no_action_baseline": {
                            "baseline_action": "no_action",
                            "sample_size": 20,
                            "mean_outcome": 0.4,
                            "ci_lower": 0.3,
                            "ci_upper": 0.5,
                            "confidence_level": 0.95,
                            "monitoring_required": True,
                        },
                    }
                    for index in range(40)
                ],
            }
        )

        self.assertEqual(status, 200)
        self.assertIn("executive_summary", body)
        self.assertIn("result_quality", body)
        self.assertIn("audit_lineage", body)

    def test_analyze_payload_returns_structured_error_for_bad_payload(self) -> None:
        status, body = analyze_payload({"question": "Analyze"})

        self.assertEqual(status, 400)
        self.assertEqual(body["error"]["code"], "missing_customer_rows")
        self.assertNotIn("Traceback", str(body))

    def test_api_activation_fixture_is_valid_engine_input(self) -> None:
        payload = json.loads(API_FIXTURE.read_text(encoding="utf-8"))

        status, body = analyze_payload(payload)

        self.assertEqual(status, 200)
        self.assertEqual(body["result_quality"]["data_readiness"]["status"], "ready")
        self.assertTrue(body["security_and_governance"]["no_pii_in_segment_view"])
        self.assertFalse(body["audit_lineage"]["stored_raw_rows"])
        self.assertNotIn("user001@example.com", json.dumps(body))

    def test_catalog_upload_round_trip_and_limits(self) -> None:
        csv_path = ROOT / "config" / "offer_catalog.example.csv"
        with tempfile.TemporaryDirectory() as temporary:
            catalog_path = Path(temporary) / "config" / "offer_catalog.json"
            status, page = self._request("GET", "/catalog/upload", catalog_path)
            self.assertEqual(status, 200)
            self.assertIn(b"fetch('/catalog/upload'", page)
            valid = csv_path.read_bytes()
            status, raw = self._request("POST", "/catalog/upload", catalog_path, valid)
            accepted = json.loads(raw)
            self.assertEqual(status, 200)
            self.assertTrue(accepted["valid"])
            self.assertEqual(len(accepted["imported"]), 3)
            self.assertTrue(accepted["catalog_version"])
            status, raw = self._request("GET", "/catalog/current", catalog_path)
            self.assertEqual(json.loads(raw)["catalog_version"], accepted["catalog_version"])
            invalid = valid.replace(b"kino_mitte_01", b"unknown_merchant")
            status, raw = self._request("POST", "/catalog/upload", catalog_path, invalid)
            self.assertEqual(status, 422)
            self.assertTrue(json.loads(raw)["errors"])
            status, raw = self._request("GET", "/catalog/current", catalog_path)
            self.assertEqual(json.loads(raw)["catalog_version"], accepted["catalog_version"])
            status, _ = self._request("POST", "/catalog/upload", catalog_path, b"x" * 6_000_000)
            self.assertEqual(status, 413)
        with self.assertRaises(ValueError):
            run_server(host="0.0.0.0")

    @staticmethod
    def _request(method: str, path: str, catalog_path: Path, payload: bytes = b"") -> tuple[int, bytes]:
        handler = object.__new__(NudgeEngineRequestHandler)
        handler.server = SimpleNamespace(catalog_path=catalog_path)
        handler.path = path
        handler.rfile = BytesIO(payload)
        handler.wfile = BytesIO()
        handler.headers = Message()
        handler.headers["Content-Type"] = "text/csv"
        handler.headers["Content-Length"] = str(len(payload))
        statuses = []
        handler.send_response = lambda code: statuses.append(code)
        handler.send_header = lambda *_: None
        handler.end_headers = lambda: None
        getattr(handler, f"do_{method}")()
        return statuses[0], handler.wfile.getvalue()


if __name__ == "__main__":
    unittest.main()
