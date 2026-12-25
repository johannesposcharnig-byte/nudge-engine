from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from src.attribution import attribute_outcomes
from src.offline_learning import load_calibration_dataset


class AttributionTests(unittest.TestCase):
    def test_window_last_touch_and_pending(self) -> None:
        def row(subject: str, sent: str, until: str = "2026-12-31") -> dict:
            return {"subject_id": subject, "offer_id": "offer-1", "merchant_id": "merchant-1",
                    "redemption_mode": "partner_code", "sent_at": sent, "valid_until": until,
                    "realized_outcome": {}, "status": "active"}

        rows = [row("within", "2026-01-01T00:00:00Z"),
                row("late", "2026-01-01T00:00:00Z"),
                row("expired", "2026-01-01T00:00:00Z", "2026-01-07"),
                row("repeat", "2026-01-01T00:00:00Z"),
                row("repeat", "2026-01-06T00:00:00Z"),
                row("pending", "2026-01-19T00:00:00Z")]
        def event(subject: str, at: str) -> dict:
            return {"subject_id": subject, "event_type": "offer_redeemed",
                    "observed_at": at, "value": {"offer_id": "offer-1"}}
        events = [event("within", "2026-01-14T00:00:00Z"),
                  event("late", "2026-01-16T00:00:00Z"),
                  event("expired", "2026-01-11T00:00:00Z"),
                  event("repeat", "2026-01-09T00:00:00Z")]
        with tempfile.TemporaryDirectory() as tmp:
            erased = Path(tmp) / "erased.json"
            result = attribute_outcomes(rows, events, policy={"attribution_window_days": 14},
                                        now="2026-01-20T00:00:00Z", erasure_path=erased)
            self.assertEqual([r["realized_outcome"]["redeemed"] for r in result],
                             [True, False, False, False, True, False])
            self.assertEqual(result[4]["attribution_basis"], "last_touch_offer_redeemed")
            self.assertTrue(result[5]["realized_outcome"]["pending"])
            dataset = load_calibration_dataset(result, source="production_outcome_store",
                                               randomized_assignment=False, erasure_path=erased)
            self.assertNotIn("pending", {r["subject_id"] for r in dataset.rows})


if __name__ == "__main__":
    unittest.main()
