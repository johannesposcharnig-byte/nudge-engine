"""Input adapters for pseudonymized V2 behavioral evidence."""

from __future__ import annotations

import csv
from dataclasses import dataclass, field
from datetime import datetime, timezone
import hashlib
import hmac
import io
import json
import math
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .domain_v2 import (
    BehavioralObservation,
    EVIDENCE_LEVELS,
    PRE_POST_TREATMENT,
    VALIDATION_STATUSES,
)
from .pii_vault import IDENTITY_FIELD_NAMES, PII_FIELD_NAMES
from .security import leonidas_security_review


ALLOWED_FIELD_TYPES = {"string", "number", "integer", "boolean", "string_list"}
UNSTRUCTURED_TEXT_FIELD_NAMES = {
    "body",
    "comment",
    "comments",
    "content",
    "description",
    "message",
    "messages",
    "note",
    "notes",
    "summary",
    "text",
    "ticket",
    "ticket_text",
    "transcript",
}
MIN_TEXT_REFERENCE_SECRET_LENGTH = 32


class InputAdapterError(ValueError):
    """Raised when external input cannot safely become behavioral evidence."""


@dataclass(frozen=True)
class SourceConfig:
    source_id: str
    source_type: str
    timestamp_field: str
    value_fields: tuple[str, ...]
    subject_field: str = "subject_id"
    event_type_field: str | None = None
    default_event_type: str | None = None
    journey_step_field: str | None = None
    unit_field: str | None = None
    pre_post_treatment_field: str | None = None
    default_pre_post_treatment: str = "unknown"
    source_confidence: float = 0.8
    validation_status: str = "approved"
    evidence_level: str = "medium"
    default_timezone: str = "UTC"
    field_types: dict[str, str] = field(default_factory=dict)
    provenance_metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.source_id.strip() or not self.source_type.strip():
            raise InputAdapterError("source_id and source_type are required.")
        if self.subject_field != "subject_id":
            raise InputAdapterError("V2 adapters accept only a pseudonymous subject_id field.")
        if not self.timestamp_field.strip():
            raise InputAdapterError("timestamp_field is required.")
        if not self.value_fields:
            raise InputAdapterError("At least one explicit value_field is required.")
        if len(self.value_fields) != len(set(self.value_fields)):
            raise InputAdapterError("value_fields must be unique.")
        reserved_value_fields = sorted(
            set(self.value_fields) & {self.subject_field, self.timestamp_field}
        )
        if reserved_value_fields:
            raise InputAdapterError(f"Identity or timestamp fields cannot be value_fields: {reserved_value_fields}")
        if not self.event_type_field and not self.default_event_type:
            raise InputAdapterError("event_type_field or default_event_type is required.")
        if (
            isinstance(self.source_confidence, bool)
            or not isinstance(self.source_confidence, (int, float))
            or not math.isfinite(float(self.source_confidence))
            or not 0.0 <= self.source_confidence <= 1.0
        ):
            raise InputAdapterError("source_confidence must be between 0.0 and 1.0.")
        if self.validation_status not in VALIDATION_STATUSES:
            raise InputAdapterError("validation_status is not supported.")
        if self.evidence_level not in EVIDENCE_LEVELS:
            raise InputAdapterError("evidence_level is not supported.")
        if self.default_pre_post_treatment not in PRE_POST_TREATMENT:
            raise InputAdapterError("default_pre_post_treatment is not supported.")
        invalid_types = sorted(set(self.field_types.values()) - ALLOWED_FIELD_TYPES)
        if invalid_types:
            raise InputAdapterError(f"Unsupported field types: {invalid_types}")
        unknown_typed_fields = sorted(set(self.field_types) - set(self.value_fields))
        if unknown_typed_fields:
            raise InputAdapterError(f"field_types contains fields outside value_fields: {unknown_typed_fields}")
        unstructured_fields = sorted(
            field_name
            for field_name in self.value_fields
            if field_name.strip().lower() in UNSTRUCTURED_TEXT_FIELD_NAMES
        )
        if unstructured_fields:
            raise InputAdapterError(
                "Unstructured prose fields must use adapt_text_observation instead of generic value_fields: "
                f"{unstructured_fields}"
            )
        try:
            ZoneInfo(self.default_timezone)
        except ZoneInfoNotFoundError as exc:
            raise InputAdapterError(f"Unknown default timezone: {self.default_timezone}") from exc


@dataclass(frozen=True)
class NormalizedSource:
    source_id: str
    observations: list[BehavioralObservation]
    provenance: dict[str, Any]
    security_review: dict[str, Any]
    warnings: list[str]


def adapt_rows(
    rows: list[dict[str, Any]],
    config: SourceConfig,
    *,
    ingested_at: str | None = None,
) -> NormalizedSource:
    if not rows:
        raise InputAdapterError(f"Source {config.source_id} contains no rows.")

    _reject_direct_identity_fields(rows, config)
    security_review = leonidas_security_review(
        {
            "rows": rows,
            "time_fields": [config.timestamp_field],
            "source_metadata": {
                config.source_id: {
                    "validation_status": config.validation_status,
                }
            },
        }
    )
    if security_review.security_status in {"hold", "reject"}:
        risks = sorted({risk.risk_type for risk in security_review.detected_risks})
        raise InputAdapterError(f"Security or integrity gate blocked source {config.source_id}: {risks}")

    normalized_ingested_at = normalize_timestamp(
        ingested_at or datetime.now(timezone.utc).isoformat(),
        default_timezone="UTC",
    )
    observations: list[BehavioralObservation] = []
    warnings = list(security_review.required_mitigations)
    required_fields = _required_fields(config)

    for row_index, row in enumerate(rows):
        missing = sorted(field_name for field_name in required_fields
                         if row.get(field_name) is None or row.get(field_name) == "")
        if missing:
            raise InputAdapterError(
                f"Source {config.source_id} row {row_index} is missing required fields: {missing}"
            )
        subject_id = str(row[config.subject_field]).strip()
        if not subject_id.startswith("sub_"):
            raise InputAdapterError(
                f"Source {config.source_id} row {row_index} contains a non-pseudonymous subject_id."
            )
        observed_at = normalize_timestamp(row[config.timestamp_field], config.default_timezone)
        event_type = (
            str(row[config.event_type_field]).strip()
            if config.event_type_field
            else str(config.default_event_type).strip()
        )
        values = {
            field_name: _coerce_value(row.get(field_name), config.field_types.get(field_name, "string"))
            for field_name in config.value_fields
        }
        value: Any = values[config.value_fields[0]] if len(config.value_fields) == 1 else values
        pre_post_treatment = (
            str(row.get(config.pre_post_treatment_field, config.default_pre_post_treatment)).strip().lower()
            if config.pre_post_treatment_field
            else config.default_pre_post_treatment
        )
        if pre_post_treatment not in PRE_POST_TREATMENT:
            raise InputAdapterError(
                f"Source {config.source_id} row {row_index} has invalid pre/post-treatment status."
            )
        observation_id = _observation_id(
            source_id=config.source_id,
            subject_id=subject_id,
            observed_at=observed_at,
            event_type=event_type,
            row_index=row_index,
        )
        observations.append(
            BehavioralObservation(
                observation_id=observation_id,
                subject_id=subject_id,
                source_id=config.source_id,
                source_type=config.source_type,
                observed_at=observed_at,
                ingested_at=normalized_ingested_at,
                event_type=event_type,
                value=value,
                source_confidence=config.source_confidence,
                validation_status=config.validation_status,
                evidence_level=config.evidence_level,
                provenance_hash=_provenance_hash(row),
                pre_or_post_treatment=pre_post_treatment,
                unit=_optional_text(row, config.unit_field),
                journey_step=_optional_text(row, config.journey_step_field),
                content_excerpt_ref=(
                    f"{config.source_id}:row:{row_index}"
                    if any(config.field_types.get(name) == "string" for name in config.value_fields)
                    else None
                ),
            )
        )

    return NormalizedSource(
        source_id=config.source_id,
        observations=observations,
        provenance={
            "source_id": config.source_id,
            "source_type": config.source_type,
            "validation_status": config.validation_status,
            "evidence_level": config.evidence_level,
            "source_confidence": config.source_confidence,
            "record_count": len(observations),
            "retrieval_method": "provided_input",
            **config.provenance_metadata,
        },
        security_review=security_review.as_dict(),
        warnings=warnings,
    )


def adapt_csv_text(
    payload: str,
    config: SourceConfig,
    *,
    ingested_at: str | None = None,
) -> NormalizedSource:
    reader = csv.DictReader(io.StringIO(payload))
    if not reader.fieldnames:
        raise InputAdapterError("CSV payload has no header.")
    return adapt_rows([dict(row) for row in reader], config, ingested_at=ingested_at)


def adapt_csv_file(
    path: str | Path,
    config: SourceConfig,
    *,
    ingested_at: str | None = None,
) -> NormalizedSource:
    return adapt_csv_text(Path(path).read_text(encoding="utf-8-sig"), config, ingested_at=ingested_at)


def adapt_json_payload(
    payload: str | list[dict[str, Any]] | dict[str, Any],
    config: SourceConfig,
    *,
    ingested_at: str | None = None,
) -> NormalizedSource:
    parsed: Any = json.loads(payload) if isinstance(payload, str) else payload
    if isinstance(parsed, dict):
        for collection_key in ("records", "rows", "events", "data"):
            if isinstance(parsed.get(collection_key), list):
                parsed = parsed[collection_key]
                break
        else:
            parsed = [parsed]
    if not isinstance(parsed, list) or not all(isinstance(item, dict) for item in parsed):
        raise InputAdapterError("JSON/API payload must contain an object or a list of objects.")
    return adapt_rows([dict(item) for item in parsed], config, ingested_at=ingested_at)


def adapt_api_payload(
    payload: dict[str, Any] | list[dict[str, Any]],
    config: SourceConfig,
    *,
    ingested_at: str | None = None,
) -> NormalizedSource:
    return adapt_json_payload(payload, config, ingested_at=ingested_at)


def adapt_text_observation(
    *,
    text: str,
    subject_id: str,
    observed_at: str,
    source_id: str,
    source_type: str = "text_observation",
    event_type: str = "reported_observation",
    ingested_at: str | None = None,
    default_timezone: str = "UTC",
    secret_key: str,
    key_version: str = "v1",
) -> NormalizedSource:
    if not isinstance(text, str) or not text.strip():
        raise InputAdapterError("Text observation must not be empty.")
    if not isinstance(secret_key, str) or len(secret_key) < MIN_TEXT_REFERENCE_SECRET_LENGTH:
        raise InputAdapterError(
            f"A local secret_key with at least {MIN_TEXT_REFERENCE_SECRET_LENGTH} characters is required "
            "for protected text references."
        )
    raw_security_review = leonidas_security_review({"external_content": text})
    if raw_security_review.security_status in {"hold", "reject"}:
        risks = sorted({risk.risk_type for risk in raw_security_review.detected_risks})
        raise InputAdapterError(f"Security or integrity gate blocked source {source_id}: {risks}")

    content_hash = hmac.new(
        secret_key.encode("utf-8"),
        f"{key_version}:{text}".encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    excerpt_ref = f"text:{content_hash[:16]}"
    config = SourceConfig(
        source_id=source_id,
        source_type=source_type,
        timestamp_field="observed_at",
        value_fields=("excerpt_ref", "content_hash"),
        default_event_type=event_type,
        default_timezone=default_timezone,
        field_types={"excerpt_ref": "string", "content_hash": "string"},
        source_confidence=0.6,
        validation_status="draft",
        evidence_level="low",
        provenance_metadata={
            "raw_text_retained": False,
            "raw_text_storage": "not_stored_by_adapter",
            "external_quarantine_required": True,
            "text_reference_key_version": key_version,
        },
    )
    normalized = adapt_rows(
        [
            {
                "subject_id": subject_id,
                "observed_at": observed_at,
                "excerpt_ref": excerpt_ref,
                "content_hash": content_hash,
            }
        ],
        config,
        ingested_at=ingested_at,
    )
    return NormalizedSource(
        source_id=normalized.source_id,
        observations=normalized.observations,
        provenance=normalized.provenance,
        security_review=raw_security_review.as_dict(),
        warnings=sorted(set([*normalized.warnings, "raw_text_not_retained_in_behavioral_case"])),
    )


def adapt_excel_file(
    path: str | Path,
    config: SourceConfig,
    *,
    sheet_name: str | None = None,
    ingested_at: str | None = None,
) -> NormalizedSource:
    """Read an XLSX source when the optional openpyxl dependency is installed."""

    try:
        from openpyxl import load_workbook
    except ModuleNotFoundError as exc:
        raise InputAdapterError(
            "Excel import requires the optional 'openpyxl' dependency. CSV and JSON remain available."
        ) from exc

    workbook = load_workbook(filename=Path(path), read_only=True, data_only=True)
    worksheet = workbook[sheet_name] if sheet_name else workbook.active
    values = worksheet.iter_rows(values_only=True)
    try:
        header = next(values)
    except StopIteration as exc:
        raise InputAdapterError("Excel sheet is empty.") from exc
    field_names = [str(value).strip() if value is not None else "" for value in header]
    if not all(field_names):
        raise InputAdapterError("Excel header contains empty field names.")
    rows = [dict(zip(field_names, row)) for row in values]
    return adapt_rows(rows, config, ingested_at=ingested_at)


def normalize_timestamp(value: Any, default_timezone: str) -> str:
    if isinstance(value, bool):
        raise InputAdapterError("Boolean values are not valid timestamps.")
    if isinstance(value, (int, float)):
        numeric = float(value)
        if not math.isfinite(numeric):
            raise InputAdapterError("Timestamp must be finite.")
        try:
            return datetime.fromtimestamp(numeric, tz=timezone.utc).isoformat()
        except (OverflowError, OSError, ValueError) as exc:
            raise InputAdapterError(f"Invalid numeric timestamp: {value}") from exc
    if not isinstance(value, str) or not value.strip():
        raise InputAdapterError("Timestamp value is required.")
    candidate = value.strip().replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(candidate)
    except ValueError as exc:
        raise InputAdapterError(f"Invalid timestamp: {value}") from exc
    if parsed.tzinfo is None:
        try:
            parsed = parsed.replace(tzinfo=ZoneInfo(default_timezone))
        except ZoneInfoNotFoundError as exc:
            raise InputAdapterError(f"Unknown default timezone: {default_timezone}") from exc
    return parsed.isoformat()


def _reject_direct_identity_fields(rows: list[dict[str, Any]], config: SourceConfig) -> None:
    forbidden = {item.lower() for item in PII_FIELD_NAMES | IDENTITY_FIELD_NAMES}
    forbidden.discard(config.subject_field.lower())
    present = sorted(
        {
            str(field_name)
            for row in rows
            for field_name in row
            if str(field_name).lower() in forbidden
        }
    )
    if present:
        raise InputAdapterError(
            f"Direct identity fields must be pseudonymized before V2 adaptation: {present}"
        )


def _required_fields(config: SourceConfig) -> set[str]:
    fields = {config.subject_field, config.timestamp_field, *config.value_fields}
    for optional_required in (
        config.event_type_field,
        config.pre_post_treatment_field,
    ):
        if optional_required:
            fields.add(optional_required)
    return fields


def _coerce_value(value: Any, field_type: str) -> Any:
    if value is None:
        return None
    if field_type == "string_list":
        try:
            parsed = json.loads(value) if isinstance(value, str) else value
        except json.JSONDecodeError as exc:
            raise InputAdapterError("string_list must be a JSON array of strings.") from exc
        if not isinstance(parsed, list) or not all(isinstance(item, str) for item in parsed):
            raise InputAdapterError("string_list must be a JSON array of strings.")
        return list(parsed)
    if field_type == "string":
        return str(value)
    if field_type == "number":
        if isinstance(value, bool):
            raise InputAdapterError("Boolean cannot be coerced to number.")
        try:
            numeric = float(value)
        except (TypeError, ValueError) as exc:
            raise InputAdapterError(f"Cannot coerce value to number: {value}") from exc
        if not math.isfinite(numeric):
            raise InputAdapterError(f"Number must be finite: {value}")
        return numeric
    if field_type == "integer":
        if isinstance(value, bool):
            raise InputAdapterError("Boolean cannot be coerced to integer.")
        try:
            numeric = float(value)
        except (TypeError, ValueError) as exc:
            raise InputAdapterError(f"Cannot coerce value to integer: {value}") from exc
        if not numeric.is_integer():
            raise InputAdapterError(f"Value is not an integer: {value}")
        if not math.isfinite(numeric):
            raise InputAdapterError(f"Integer must be finite: {value}")
        return int(numeric)
    if field_type == "boolean":
        if isinstance(value, bool):
            return value
        normalized = str(value).strip().lower()
        if normalized in {"true", "1", "yes", "ja"}:
            return True
        if normalized in {"false", "0", "no", "nein"}:
            return False
        raise InputAdapterError(f"Cannot coerce value to boolean: {value}")
    raise InputAdapterError(f"Unsupported field type: {field_type}")


def _optional_text(row: dict[str, Any], field_name: str | None) -> str | None:
    if not field_name or row.get(field_name) in {None, ""}:
        return None
    return str(row[field_name]).strip()


def _observation_id(
    *,
    source_id: str,
    subject_id: str,
    observed_at: str,
    event_type: str,
    row_index: int,
) -> str:
    canonical = f"{source_id}|{subject_id}|{observed_at}|{event_type}|{row_index}"
    return f"obs_{hashlib.sha256(canonical.encode('utf-8')).hexdigest()[:16]}"


def _provenance_hash(row: dict[str, Any]) -> str:
    canonical = json.dumps(row, sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()
