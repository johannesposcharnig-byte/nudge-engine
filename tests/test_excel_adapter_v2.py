from __future__ import annotations

from pathlib import Path
import sys
from types import ModuleType
import unittest
from unittest.mock import Mock, patch

from src.input_adapters import InputAdapterError, SourceConfig, adapt_excel_file


INGESTED_AT = "2026-09-16T12:00:00+00:00"
SUBJECT_A = "sub_aaaaaaaaaaaaaaaa"


def excel_config() -> SourceConfig:
    return SourceConfig(
        source_id="excel_journey",
        source_type="journey_event",
        timestamp_field="event_time",
        event_type_field="event_type",
        value_fields=("step", "completed"),
        journey_step_field="step",
        field_types={"step": "string", "completed": "boolean"},
        provenance_metadata={
            "origin": "customer_upload",
            "format": "xlsx",
            "source": "activation_export.xlsx",
        },
    )


class FakeWorksheet:
    def __init__(self, rows: list[tuple[object, ...]]) -> None:
        self._rows = rows

    def iter_rows(self, *, values_only: bool):
        assert values_only is True
        return iter(self._rows)


class FakeWorkbook:
    def __init__(self, active: FakeWorksheet) -> None:
        self.active = active


def fake_openpyxl(workbook: FakeWorkbook) -> tuple[ModuleType, Mock]:
    module = ModuleType("openpyxl")
    loader = Mock(return_value=workbook)
    module.load_workbook = loader  # type: ignore[attr-defined]
    return module, loader


class ExcelAdapterV2Tests(unittest.TestCase):
    def test_missing_openpyxl_fails_with_explicit_safe_error(self) -> None:
        with patch.dict(sys.modules, {"openpyxl": None}):
            with self.assertRaisesRegex(InputAdapterError, "optional 'openpyxl' dependency"):
                adapt_excel_file("events.xlsx", excel_config(), ingested_at=INGESTED_AT)

    def test_active_worksheet_header_and_rows_are_adapted(self) -> None:
        worksheet = FakeWorksheet(
            [
                ("subject_id", "event_time", "event_type", "step", "completed"),
                (SUBJECT_A, "2026-09-01T10:00:00+00:00", "journey_step", "step_3", False),
            ]
        )
        workbook = FakeWorkbook(worksheet)
        openpyxl, load_workbook = fake_openpyxl(workbook)

        with patch.dict(sys.modules, {"openpyxl": openpyxl}):
            source = adapt_excel_file(
                Path("events.xlsx"), excel_config(), ingested_at=INGESTED_AT
            )

        load_workbook.assert_called_once_with(
            filename=Path("events.xlsx"), read_only=True, data_only=True
        )
        self.assertEqual(len(source.observations), 1)
        observation = source.observations[0]
        self.assertEqual(observation.subject_id, SUBJECT_A)
        self.assertEqual(observation.value, {"step": "step_3", "completed": False})
        self.assertEqual(observation.journey_step, "step_3")
        self.assertEqual(observation.ingested_at, INGESTED_AT)

    def test_excel_provenance_preserves_origin_format_and_source_metadata(self) -> None:
        worksheet = FakeWorksheet(
            [
                ("subject_id", "event_time", "event_type", "step", "completed"),
                (SUBJECT_A, "2026-09-01T10:00:00Z", "journey_step", "step_1", True),
            ]
        )
        openpyxl, _ = fake_openpyxl(FakeWorkbook(worksheet))

        with patch.dict(sys.modules, {"openpyxl": openpyxl}):
            source = adapt_excel_file("activation_export.xlsx", excel_config(), ingested_at=INGESTED_AT)

        self.assertEqual(source.source_id, "excel_journey")
        self.assertEqual(source.provenance["source_id"], "excel_journey")
        self.assertEqual(source.provenance["source_type"], "journey_event")
        self.assertEqual(source.provenance["origin"], "customer_upload")
        self.assertEqual(source.provenance["format"], "xlsx")
        self.assertEqual(source.provenance["source"], "activation_export.xlsx")
        self.assertEqual(source.provenance["retrieval_method"], "provided_input")
        self.assertEqual(source.provenance["record_count"], 1)

    def test_empty_active_sheet_is_rejected(self) -> None:
        worksheet = FakeWorksheet([])
        openpyxl, _ = fake_openpyxl(FakeWorkbook(worksheet))

        with patch.dict(sys.modules, {"openpyxl": openpyxl}):
            with self.assertRaisesRegex(InputAdapterError, "Excel sheet is empty"):
                adapt_excel_file("empty.xlsx", excel_config(), ingested_at=INGESTED_AT)

    def test_direct_pii_in_excel_rows_is_rejected_by_normalization(self) -> None:
        worksheet = FakeWorksheet(
            [
                ("subject_id", "email", "event_time", "event_type", "step", "completed"),
                (SUBJECT_A, "person@example.com", "2026-09-01T10:00:00Z", "journey_step", "step_1", True),
            ]
        )
        openpyxl, _ = fake_openpyxl(FakeWorkbook(worksheet))

        with patch.dict(sys.modules, {"openpyxl": openpyxl}):
            with self.assertRaisesRegex(InputAdapterError, "must be pseudonymized"):
                adapt_excel_file("pii.xlsx", excel_config(), ingested_at=INGESTED_AT)

    def test_invalid_excel_row_is_rejected_by_normalization(self) -> None:
        worksheet = FakeWorksheet(
            [
                ("subject_id", "event_time", "event_type", "step", "completed"),
                ("customer-17", "2026-09-01T10:00:00Z", "journey_step", "step_1", True),
            ]
        )
        openpyxl, _ = fake_openpyxl(FakeWorkbook(worksheet))

        with patch.dict(sys.modules, {"openpyxl": openpyxl}):
            with self.assertRaisesRegex(InputAdapterError, "non-pseudonymous"):
                adapt_excel_file("invalid.xlsx", excel_config(), ingested_at=INGESTED_AT)


if __name__ == "__main__":
    unittest.main()
