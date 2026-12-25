from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.adaptation import generate_100_person_adaptation_sample
from src.outcome_store import (
    DecisionLogRow,
    LocalOutcomeStore,
    build_decision_log_row,
    rows_are_outcome_log_safe,
)


class OutcomeStoreTests(unittest.TestCase):
    def make_store(self) -> tuple[LocalOutcomeStore, Path]:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name) / "decision_log.json"
        return LocalOutcomeStore(path), path

    def sample_rows(self, count: int = 5) -> list[DecisionLogRow]:
        people = generate_100_person_adaptation_sample(seed=3)[:count]
        return [
            build_decision_log_row(
                person,
                person["policy_decision"],
                run_id="run-1",
                subject_id=person["user_id"],
            )
            for person in people
        ]

    def test_clean_synthetic_rows_are_accepted_and_persisted(self) -> None:
        store, path = self.make_store()
        rows = self.sample_rows()

        result = store.append_rows(rows)

        self.assertEqual(result["accepted"], len(rows))
        self.assertEqual(result["rejected"], [])
        self.assertTrue(path.exists())
        loaded = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(len(loaded["rows"]), len(rows))

    def test_row_with_injected_email_is_rejected(self) -> None:
        store, _ = self.make_store()
        rows = self.sample_rows(count=1)
        tainted = rows[0].as_dict()
        tainted["context_signals"] = {**tainted["context_signals"], "notes": "person@example.com"}
        tainted_row = DecisionLogRow(**tainted)

        result = store.append_rows([tainted_row])

        self.assertEqual(result["accepted"], 0)
        self.assertEqual(len(result["rejected"]), 1)
        self.assertEqual(result["rejected"][0]["reason"], "failed_pii_or_security_check")

    def test_round_trip_load_rows(self) -> None:
        store, path = self.make_store()
        rows = self.sample_rows()
        store.append_rows(rows)

        reloaded_store = LocalOutcomeStore(path)
        loaded_rows = reloaded_store.load_rows()

        self.assertEqual(len(loaded_rows), len(rows))
        self.assertTrue(all(row["status"] == "active" for row in loaded_rows))

    def test_retention_policy_expires_old_rows(self) -> None:
        store, _ = self.make_store()
        rows = self.sample_rows(count=2)
        store.append_rows(rows)

        far_future = (datetime.now(timezone.utc) + timedelta(days=store.retention_days + 1)).isoformat(
            timespec="seconds"
        )
        expired = store.apply_retention_policy(now=far_future)

        self.assertEqual(len(expired), len(rows))
        self.assertEqual(store.load_rows(), [])

    def test_summary_counts_by_action_and_version(self) -> None:
        store, _ = self.make_store()
        rows = self.sample_rows(count=10)
        store.append_rows(rows)

        summary = store.summary()

        self.assertEqual(summary["total_active_rows"], len(store.load_rows()))
        self.assertEqual(sum(summary["rows_by_action"].values()), summary["total_active_rows"])

    def test_unrounded_float_scores_do_not_trigger_false_positive_phone_match(self) -> None:
        # Regression guard: an unrounded predicted_fit_score (e.g.
        # 0.7448800000000001) previously produced a digit run long enough
        # to match the phone-number heuristic in pii_vault.PHONE_PATTERN
        # and get a clean row wrongly rejected. Use a larger sample than a
        # handful of rows, since the failure was float-value-dependent.
        store, _ = self.make_store()
        rows = self.sample_rows(count=50)

        result = store.append_rows(rows)

        self.assertEqual(result["accepted"], len(rows))
        self.assertEqual(result["rejected"], [])

    def test_rows_are_outcome_log_safe_detects_phone_numbers(self) -> None:
        self.assertTrue(rows_are_outcome_log_safe([{"context_signals": {"fatigue_signal": 0.2}}]))
        self.assertFalse(
            rows_are_outcome_log_safe([{"context_signals": {"fatigue_signal": 0.2}, "phone": "+1-555-0100"}])
        )


if __name__ == "__main__":
    unittest.main()
