"""Fail-closed CSV import using the shared offer validator (spec section 4.12)."""

from __future__ import annotations

import csv
from collections import Counter
from dataclasses import dataclass, replace
from datetime import date, datetime, timezone
import hashlib
import io
import json
import os
from pathlib import Path
from typing import Any

from .audit_lineage import new_run_id
from .governance_policy import GovernancePolicy, load_governance_policy
from .offer_catalog import (
    CATALOG_SIGNAL_TYPES, MerchantRegistry, Offer, load_merchants, validate_offer,
)


MAX_CATALOG_UPLOAD_BYTES = 5_000_000
CSV_REQUIRED_COLUMNS = {
    "offer_id", "merchant_id", "partner_id", "source", "redemption_mode",
    "title_internal", "categories", "allowed_methods", "valid_from", "valid_until",
}
CSV_OPTIONAL_COLUMNS = {"requires_human_review", *CATALOG_SIGNAL_TYPES}
REASON_FIELDS = {
    "missing_required_field": "required", "duplicate_offer_id": "offer_id",
    "unknown_merchant": "merchant_id", "unknown_method": "allowed_methods",
    "reserved_method_no_action": "allowed_methods",
    "partner_requires_human_review": "requires_human_review",
    "partner_method_not_reviewed": "allowed_methods",
    "sensitive_category_merchant": "merchant_id", "invalid_enum": "source/redemption_mode",
    "invalid_date_range": "valid_from/valid_until", "expired_on_import": "valid_until",
    "invalid_signal_value": "offer_signals", "unknown_signal": "offer_signals",
    "security_flagged": "title_internal", "unknown_column": "column",
}


@dataclass(frozen=True)
class CsvRowError:
    row_number: int
    offer_id: str | None
    field: str
    reason: str

    def as_dict(self) -> dict[str, Any]:
        return {"row_number": self.row_number, "offer_id": self.offer_id,
                "field": self.field, "reason": self.reason}


@dataclass(frozen=True)
class CsvImportResult:
    valid: bool
    offers: tuple[dict, ...]
    errors: tuple[CsvRowError, ...]
    row_count: int
    import_id: str
    file_sha256: str
    catalog_version: str


def _version() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _parse_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    lowered = str(value).strip().lower()
    if lowered in {"true", "1", "ja"}:
        return True
    if lowered in {"false", "0", "nein"}:
        return False
    raise ValueError("invalid_signal_value")


def _parse_float(value: Any) -> float:
    try:
        return float(str(value).replace(",", "."))
    except (TypeError, ValueError) as exc:
        raise ValueError("invalid_signal_value") from exc


def _scalar(value: str) -> Any:
    if value.strip().lower() in {"true", "false", "1", "0", "ja", "nein"}:
        return _parse_bool(value)
    try:
        return float(value.replace(",", "."))
    except ValueError:
        return value


def _split_list(value: Any) -> list[str]:
    return [part.strip() for part in str(value or "").split("|") if part.strip()]


def _offer_from_csv(row: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    reasons: list[str] = []
    signals: dict[str, Any] = {}
    for key, expected_type in CATALOG_SIGNAL_TYPES.items():
        raw = row.get(key)
        if raw in {None, ""}:
            continue
        try:
            signals[key] = _parse_bool(raw) if expected_type == "bool" else _parse_float(raw)
        except ValueError:
            reasons.append("invalid_signal_value")
    try:
        human_review = _parse_bool(row["requires_human_review"]) if row.get("requires_human_review") not in {None, ""} else False
    except ValueError:
        human_review = False
        reasons.append("invalid_signal_value")
    offer = {
        **{key: str(row.get(key) or "").strip() for key in (
            "offer_id", "merchant_id", "partner_id", "source", "redemption_mode",
            "title_internal", "valid_from", "valid_until",
        )},
        "categories": _split_list(row.get("categories")),
        "allowed_methods": _split_list(row.get("allowed_methods")),
        "requires_human_review": human_review,
        "offer_signals": signals,
        "contraindications": {key.removeprefix("contraindication_"): _scalar(str(value))
                               for key, value in row.items() if key.startswith("contraindication_")
                               and value not in {None, ""}},
        "gorse_labels": {key.removeprefix("gorse_label_"): str(value)
                         for key, value in row.items() if key.startswith("gorse_label_")
                         and value not in {None, ""}},
    }
    return offer, reasons


def validate_catalog_rows(
    rows: list[dict], *, merchants: MerchantRegistry, import_date: date,
    governance_policy: GovernancePolicy,
) -> CsvImportResult:
    """Validate every row and reject the entire import if any row fails."""
    errors: list[CsvRowError] = []
    offers: list[dict] = []
    ids = [str(row.get("offer_id") or "").strip() for row in rows]
    duplicate_ids = {offer_id for offer_id, count in Counter(ids).items() if offer_id and count > 1}
    for index, row in enumerate(rows, start=2):
        offer_id = str(row.get("offer_id") or "").strip() or None
        unknown_columns = [key for key in row if key not in CSV_REQUIRED_COLUMNS | CSV_OPTIONAL_COLUMNS
                           and not key.startswith(("contraindication_", "gorse_label_"))]
        for column in unknown_columns:
            errors.append(CsvRowError(index, offer_id, column, "unknown_column"))
        if any(row.get(column) in {None, ""} for column in CSV_REQUIRED_COLUMNS):
            errors.append(CsvRowError(index, offer_id, "required", "missing_required_field"))
        if offer_id in duplicate_ids:
            errors.append(CsvRowError(index, offer_id, "offer_id", "duplicate_offer_id"))
        offer, parse_reasons = _offer_from_csv(row)
        validation_reasons = validate_offer(offer, merchants=merchants, import_date=import_date,
                                            governance_policy=governance_policy)
        for reason in sorted(set(parse_reasons + validation_reasons) - {"unknown_column", "missing_required_field"}):
            errors.append(CsvRowError(index, offer_id, REASON_FIELDS.get(reason, "offer"), reason))
        offers.append(Offer.from_dict(offer).as_dict())
    errors.sort(key=lambda error: (error.row_number, error.reason, error.field))
    encoded = json.dumps(rows, sort_keys=True, ensure_ascii=False).encode("utf-8")
    return CsvImportResult(
        valid=not errors, offers=tuple(offers) if not errors else (), errors=tuple(errors),
        row_count=len(rows), import_id=new_run_id(), file_sha256=hashlib.sha256(encoded).hexdigest(),
        catalog_version=_version(),
    )


def parse_catalog_csv(file_bytes: bytes, *, import_date: date) -> CsvImportResult:
    if len(file_bytes) > MAX_CATALOG_UPLOAD_BYTES:
        raise ValueError("catalog_csv_too_large")
    try:
        text = file_bytes.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ValueError("catalog_csv_invalid_utf8") from exc
    try:
        dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;")
        reader = csv.DictReader(io.StringIO(text), dialect=dialect)
    except csv.Error as exc:
        raise ValueError("catalog_csv_invalid_format") from exc
    if reader.fieldnames is None:
        raise ValueError("catalog_csv_missing_header")
    rows = [dict(row) for row in reader]
    root = Path(__file__).resolve().parents[1]
    result = validate_catalog_rows(
        rows, merchants=load_merchants(root / "config" / "merchants.json"),
        import_date=import_date,
        governance_policy=load_governance_policy(root / "config" / "governance_policy.json"),
    )
    return replace(result, file_sha256=hashlib.sha256(file_bytes).hexdigest())


def write_catalog_version(result: CsvImportResult, *, path: Path, actor: str) -> Path:
    if not result.valid:
        raise ValueError("invalid_catalog_import")
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    previous_version = None
    if path.exists():
        try:
            previous_version = json.loads(path.read_text(encoding="utf-8")).get("catalog_version")
        except (OSError, json.JSONDecodeError):
            previous_version = None
    payload = {"catalog_version": result.catalog_version, "offers": list(result.offers)}
    encoded = (json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8")
    vault_root = (path.parent.parent if path.parent.name == "config" else path.parent) / "vault" / "catalog"
    version_dir = vault_root / "versions"
    version_dir.mkdir(parents=True, exist_ok=True)
    (version_dir / f"{result.catalog_version}.json").write_bytes(encoded)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_bytes(encoded)
    os.replace(temporary, path)
    log = {
        "import_id": result.import_id, "catalog_version": result.catalog_version,
        "actor": actor, "row_count": result.row_count, "file_sha256": result.file_sha256,
        "replaced_catalog_version": previous_version,
    }
    with (vault_root / "import_log.jsonl").open("a", encoding="utf-8") as output:
        output.write(json.dumps(log, ensure_ascii=False, sort_keys=True) + "\n")
    return path
