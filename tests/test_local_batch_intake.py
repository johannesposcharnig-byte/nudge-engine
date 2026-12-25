from __future__ import annotations

from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
import json
import os
from pathlib import Path
import subprocess
import tempfile
import threading
import unittest
from unittest.mock import patch

from deploy.server.run_uploaded_batch import UploadRunError, run_upload, verify_upload
from deploy.server.register_uploaded_files import register_files
from src.local_batch_intake import IntakeError, IntakeHandler, stage_upload, validate_upload

ROOT = Path(__file__).resolve().parents[1]


def _payload() -> dict:
    catalog = json.loads((ROOT / "config" / "offer_catalog.example.json").read_text())
    for offer in catalog["offers"]:
        offer["valid_until"] = "2100-01-01"
    return {
        "classification": "synthetic",
        "files": {
            "rows": {"filename": "sample.jsonl", "content": json.dumps({
                "subject_id": "sub_0123456789abcdef", "consent": True,
                "double_opt_in_confirmed": True, "vulnerability_flag": False,
                "channels_available": ["app_push"],
            }) + "\n"},
            "events": {"filename": "events.csv", "content":
                       "subject_id,event_type,observed_at,value\n"
                       "sub_0123456789abcdef,purchase,2026-10-25T10:00:00Z,"
                       "\"{\"\"merchant_id\"\":\"\"restaurant_mitte_01\"\"}\"\n"},
            "merchants": {"filename": "merchants.json", "content":
                          (ROOT / "config" / "merchants.json").read_text()},
            "catalog": {"filename": "catalog.json", "content": json.dumps(catalog)},
            "config": {"filename": "campaign.json", "content": json.dumps({
                "campaign_id": "local_intake_test", "target_category": "restaurant",
                "target_behavior_type": "adoption", "holdout_ratio": 0.0,
                "allowed_methods": ["gain_frame", "timely_reminder"],
                "decision_model": {"calibration_acknowledged": True},
                "targeting_mode": "discovery", "mode": "shadow", "channels": ["app_push"],
            })},
        },
    }


class LocalBatchIntakeTests(unittest.TestCase):
    def test_valid_synthetic_files_are_staged_privately_without_running(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            result = stage_upload(_payload(), Path(temporary) / "intake")
            location = Path(result["stored_at"])
            self.assertEqual(result["rows"], 1)
            self.assertEqual(result["events"], 1)
            self.assertFalse(result["batch_started"])
            self.assertFalse(result["gorse_sync_started"])
            self.assertEqual(location.stat().st_mode & 0o077, 0)
            self.assertEqual((location / "rows.jsonl").stat().st_mode & 0o077, 0)
            self.assertEqual(len(json.loads((location / "manifest.json").read_text())["sha256"]), 5)

    def test_real_classification_and_direct_identifiers_are_rejected(self) -> None:
        real = _payload()
        real["classification"] = "real"
        with self.assertRaisesRegex(IntakeError, "real_staging_not_enabled"):
            validate_upload(real)
        unsafe = _payload()
        unsafe["files"]["rows"]["content"] = json.dumps({
            "subject_id": "sub_0123456789abcdef", "email": "person@example.com",
        }) + "\n"
        with self.assertRaisesRegex(IntakeError, "direct_identity_or_pii_field"):
            validate_upload(unsafe)

    def test_malformed_uploaded_campaign_is_rejected_as_validation_error(self) -> None:
        invalid = _payload()
        invalid["files"]["config"]["content"] = json.dumps({
            "campaign_id": "broken", "mode": "shadow", "channels": {"bad": "shape"},
        })
        with self.assertRaises(IntakeError):
            validate_upload(invalid)

    def test_uploaded_files_drive_runner_and_real_data_need_matching_gate(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            state = Path(temporary)
            staged = stage_upload(_payload(), state / "inbox")
            upload_id = staged["upload_id"]
            fake = subprocess.CompletedProcess([], 0, '{"status":"completed"}\n', "")
            with patch.dict(os.environ, {"GORSE_API_KEY": "test-only"}), \
                 patch("deploy.server.run_uploaded_batch.subprocess.run", return_value=fake) as process:
                result = run_upload(state, upload_id)
            self.assertEqual(result["status"], "completed")
            command = process.call_args.args[0]
            self.assertEqual(command[command.index("--rows") + 1], str(state / "inbox" / upload_id / "rows.jsonl"))
            self.assertEqual(command[command.index("--merchants") + 1],
                             str(state / "inbox" / upload_id / "merchants.json"))
            self.assertIn("--events", command)
            self.assertEqual(json.loads((state / "status" / "latest.json").read_text())["upload_id"], upload_id)
            with self.assertRaisesRegex(UploadRunError, "upload_already_run"):
                with patch.dict(os.environ, {"GORSE_API_KEY": "test-only"}):
                    run_upload(state, upload_id)

            real = _payload()
            real["classification"] = "real"
            real_id = stage_upload(real, state / "inbox", allow_real_staging=True)["upload_id"]
            with self.assertRaisesRegex(UploadRunError, "real_data_gate_missing_or_unprotected"):
                verify_upload(state, real_id)
            manifest = json.loads((state / "inbox" / real_id / "manifest.json").read_text())
            gate = state / "real-data-gate.json"
            gate.write_text(json.dumps({
                "status": "approved", "g2_consent_binding": True,
                "g4_full_export_identity_check": True, "encrypted_storage": True,
                "production_secrets": True, "authenticated_access": True,
                "persistent_audit": True, "evidence_ref": "test-only-audit-ref",
                "expires_at": "2100-01-01T00:00:00Z",
                "rows_sha256": manifest["sha256"]["rows.jsonl"], "events_sha256": manifest["sha256"]["events.csv"],
            }))
            self.assertEqual(verify_upload(state, real_id, gate_path=gate)["manifest"]["classification"], "real")
            gate_payload = json.loads(gate.read_text())
            gate_payload["rows_sha256"] = "0" * 64
            gate.write_text(json.dumps(gate_payload))
            with self.assertRaisesRegex(UploadRunError, "real_data_gate_file_mismatch"):
                verify_upload(state, real_id, gate_path=gate)

    def test_batch_timeout_is_recorded_as_aborted(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            state = Path(temporary)
            upload_id = stage_upload(_payload(), state / "inbox")["upload_id"]
            with patch.dict(os.environ, {"GORSE_API_KEY": "test-only"}), \
                 patch("deploy.server.run_uploaded_batch.subprocess.run",
                       side_effect=subprocess.TimeoutExpired("run_batch", 7200)):
                result = run_upload(state, upload_id)
            self.assertEqual(result["status"], "aborted")
            self.assertEqual(result["reason"], "batch_timeout")
            self.assertEqual(json.loads((state / "status" / "latest.json").read_text())["status"], "aborted")

    def test_local_http_upload_requires_same_origin_and_token(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            server = ThreadingHTTPServer(("127.0.0.1", 0), IntakeHandler)
            server.intake_token = "test-token"
            server.state_root = Path(temporary) / "intake"
            server.allow_real_staging = False
            server.real_data_gate = None
            server.active_ids = set()
            server.run_errors = {}
            server.active_lock = threading.Lock()
            worker = threading.Thread(target=server.serve_forever, daemon=True)
            worker.start()
            try:
                connection = HTTPConnection("127.0.0.1", server.server_port)
                connection.request("GET", "/")
                response = connection.getresponse()
                page = response.read().decode()
                self.assertEqual(response.status, 200)
                self.assertIn("test-token", page)
                self.assertIn("Synthetische Testdaten", page)
                self.assertIn("/templates/rows.jsonl", page)
                connection.request("GET", "/templates/rows.jsonl")
                response = connection.getresponse()
                self.assertEqual(response.status, 200)
                self.assertEqual(len(response.read().splitlines()), 3)
                body = json.dumps(_payload())
                headers = {"Content-Type": "application/json", "X-Intake-Token": "test-token",
                           "Origin": "https://other.example"}
                connection.request("POST", "/api/upload", body=body, headers=headers)
                response = connection.getresponse()
                self.assertEqual(response.status, 403)
                response.read()
                self.assertFalse(server.state_root.exists())
                headers["Origin"] = f"http://127.0.0.1:{server.server_port}"
                connection.request("POST", "/api/upload", body=body, headers=headers)
                response = connection.getresponse()
                accepted = json.loads(response.read())
                self.assertEqual(response.status, 201)
                self.assertEqual(accepted["rows"], 1)
                connection.close()
            finally:
                server.shutdown()
                server.server_close()
                worker.join(timeout=2)

    def test_server_file_registration_accepts_supplied_rows_without_generation(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "source"
            source.mkdir()
            (source / "rows.jsonl").write_text("".join(json.dumps({
                "subject_id": f"sub_{index:016x}", "consent": True,
                "double_opt_in_confirmed": True,
                "channels_available": ["app_push"],
            }) + "\n" for index in range(1000)))
            catalog = json.loads((ROOT / "config" / "offer_catalog.example.json").read_text())
            for offer in catalog["offers"]:
                offer["valid_until"] = "2100-01-01"
            (source / "catalog.json").write_text(json.dumps(catalog))
            (source / "merchants.json").write_text((ROOT / "config" / "merchants.json").read_text())
            (source / "config.json").write_text((ROOT / "examples" / "upload" / "campaign.json").read_text())
            state = root / "state"
            registered = register_files(source, state, classification="synthetic")
            self.assertEqual(registered["rows"], 1000)
            self.assertEqual(registered["events"], 0)
            self.assertEqual(len(registered["sha256"]), 4)
            self.assertEqual(verify_upload(state, registered["upload_id"])["manifest"]["rows"], 1000)
            self.assertTrue((source / "rows.jsonl").exists())


if __name__ == "__main__":
    unittest.main()
