from __future__ import annotations

import sys
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.analysis_service import REPORT_ROW_LIMIT, _policy_decisions, _segment_rows


class AnalysisScaleTests(unittest.TestCase):
    def test_default_policy_processing_exceeds_report_limit(self) -> None:
        rows = [{"subject_id": f"sub_{index:016x}", "consent": True} for index in range(40)]
        self.assertEqual(REPORT_ROW_LIMIT, 25)
        self.assertEqual(len(_segment_rows(rows)), REPORT_ROW_LIMIT)
        self.assertEqual(len(_policy_decisions(rows, {"actions": ["no_action"]})), 40)
        self.assertEqual(len(_policy_decisions(rows, {"actions": ["no_action"], "max_policy_rows": 12})), 12)


if __name__ == "__main__":
    unittest.main()
