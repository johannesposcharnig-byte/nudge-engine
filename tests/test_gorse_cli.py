from __future__ import annotations

import json
import io
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from contextlib import redirect_stdout
from unittest.mock import Mock, patch

from scripts import run_batch


class GorseCliTests(unittest.TestCase):
    def test_supplied_merchant_register_controls_gorse_items(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "rows.jsonl").write_text(json.dumps({
                "subject_id": "sub_aaaaaaaaaaaaaaaa", "consent": True,
                "double_opt_in_confirmed": True, "channels_available": ["app_push"],
            }) + "\n")
            merchants = {"merchants": [{"merchant_id": "restaurant_uploaded_01",
                                        "partner_id": "platform", "categories": ["restaurant"],
                                        "location_id": "test_area", "active": True}]}
            (root / "merchants.json").write_text(json.dumps(merchants))
            catalog = json.loads((run_batch.ROOT / "config/offer_catalog.example.json").read_text())
            offer = next(item for item in catalog["offers"] if item["merchant_id"] == "restaurant_mitte_01")
            offer["merchant_id"] = "restaurant_uploaded_01"
            offer["offer_id"] = "uploaded_offer_01"
            offer["valid_until"] = "2100-01-01"
            catalog["offers"] = [offer]
            (root / "catalog.json").write_text(json.dumps(catalog))
            config = {"run_id": "uploaded-merchant-test", "run_timestamp": "2026-10-26T00:00:00Z",
                      "campaign_id": "uploaded-merchant-test", "target_category": "restaurant",
                      "target_behavior_type": "adoption", "holdout_ratio": 0.0,
                      "allowed_methods": ["gain_frame"],
                      "decision_model": {"calibration_acknowledged": True},
                      "targeting_mode": "discovery", "mode": "shadow"}
            (root / "config.json").write_text(json.dumps(config))
            client = Mock()
            client.ready.return_value = True

            def fake_sync(_client, **kwargs):
                self.assertEqual([item["ItemId"] for item in kwargs["items"]], ["restaurant_uploaded_01"])
                return SimpleNamespace(sync_completed_at="2026-10-26T00:00:01Z")

            argv = ["run_batch.py", "--rows", str(root / "rows.jsonl"),
                    "--merchants", str(root / "merchants.json"),
                    "--catalog", str(root / "catalog.json"), "--provider", "gorse",
                    "--config", str(root / "config.json"), "--out", str(root / "out.jsonl")]
            with (patch.dict(os.environ, {"GORSE_API_KEY": "test-secret",
                                         "GORSE_BASE_URL": "http://127.0.0.1:8088"}),
                  patch("sys.argv", argv),
                  patch.object(run_batch, "GorseClient", return_value=client),
                  patch.object(run_batch, "sync", side_effect=fake_sync),
                  patch.object(run_batch, "run_policy_batch", return_value=SimpleNamespace(
                      status="completed", rows_decided=1, run_id="uploaded-merchant-test"))):
                with redirect_stdout(io.StringIO()):
                    self.assertEqual(run_batch.main(), 0)

    def test_sync_is_completed_before_batch_and_filters_unverified_doi(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            rows = root / "rows.jsonl"
            source = [
                {"subject_id": "sub_1111111111111111", "consent": True,
                 "double_opt_in_confirmed": True,
                 "observations": [{"event_type": "purchase", "observed_at": "2026-10-10T00:00:00Z",
                                   "value": {"merchant_id": "kino_mitte_01", "amount": 20}}]},
                {"subject_id": "sub_2222222222222222", "consent": True,
                 "observations": [{"event_type": "purchase", "observed_at": "2026-10-10T00:00:00Z",
                                   "value": {"merchant_id": "kino_mitte_01", "amount": 30}}]},
            ]
            rows.write_text("".join(json.dumps(row) + "\n" for row in source), encoding="utf-8")
            campaign = root / "campaign.json"
            campaign.write_text(json.dumps({
                "run_timestamp": "2026-10-10T00:00:00Z", "campaign_id": "synthetic_gorse_test",
                "target_category": "kino", "target_behavior_type": "adoption",
                "holdout_ratio": 0.0, "allowed_methods": ["gain_frame"],
                "decision_model": {"calibration_acknowledged": True},
                "targeting_mode": "discovery", "mode": "shadow",
            }), encoding="utf-8")
            client = Mock()
            client.ready.return_value = True
            ordering = []

            def fake_sync(_client, **kwargs):
                ordering.append("sync")
                self.assertEqual([user["UserId"] for user in kwargs["users"]],
                                 ["sub_1111111111111111"])
                self.assertEqual(len(kwargs["feedback"]), 1)
                self.assertEqual(kwargs["feedback"][0]["Value"], 1.0)
                self.assertNotIn("amount", kwargs["feedback"][0])
                return SimpleNamespace(sync_completed_at="2026-10-10T00:00:01Z")

            def fake_batch(*_args, **kwargs):
                ordering.append("batch")
                self.assertEqual(kwargs["provider"].sync_completed_at, "2026-10-10T00:00:01Z")
                return SimpleNamespace(status="completed", rows_decided=2, run_id="test-run")

            argv = ["run_batch.py", "--rows", str(rows), "--catalog",
                    str(run_batch.ROOT / "config/offer_catalog.example.json"),
                    "--provider", "gorse", "--config", str(campaign),
                    "--out", str(root / "out.jsonl")]
            with (patch.dict(os.environ, {"GORSE_API_KEY": "test-secret",
                                         "GORSE_BASE_URL": "http://127.0.0.1:8088"}),
                  patch("sys.argv", argv),
                  patch.object(run_batch, "GorseClient", return_value=client),
                  patch.object(run_batch, "sync", side_effect=fake_sync),
                  patch.object(run_batch, "run_policy_batch", side_effect=fake_batch)):
                with redirect_stdout(io.StringIO()):
                    self.assertEqual(run_batch.main(), 0)
            self.assertEqual(ordering, ["sync", "batch"])


if __name__ == "__main__":
    unittest.main()
