"""Local file intake for uploaded, pseudonymized batch inputs."""

from __future__ import annotations

import csv
import argparse
from datetime import datetime, timezone
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
from pathlib import Path
import re
import secrets
import tempfile
import threading
from typing import Any

from .batch_runner import validate_campaign_config
from .governance_policy import load_governance_policy
from .offer_catalog import load_merchants, load_offer_catalog
from .pii_vault import EMAIL_PATTERN, IDENTITY_FIELD_NAMES, PII_FIELD_NAMES


HOST = "127.0.0.1"
PORT = 8766
MAX_REQUEST_BYTES = 10_000_000
MAX_ROWS = 10_000
SUBJECT_ID = re.compile(r"sub_[0-9a-f]{16}\Z")
FILES = {"rows", "events", "merchants", "catalog", "config"}
STATE_ROOT = Path(__file__).resolve().parents[1] / "vault" / "local_intake"
ROOT = Path(__file__).resolve().parents[1]
TEMPLATES = {
    "rows.jsonl": ROOT / "examples/upload/rows.jsonl",
    "merchants.json": ROOT / "config/merchants.json",
    "catalog.json": ROOT / "config/offer_catalog.example.json",
    "config.json": ROOT / "examples/upload/campaign.json",
}
ALLOWED_CONFIG_KEYS = {
    "campaign_id", "target_category", "target_behavior_type",
    "holdout_ratio", "allowed_methods", "decision_model", "targeting_mode", "mode",
    "channels", "recommender", "no_action_baseline", "paused",
}

PAGE = """<!doctype html><html lang="de"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Nudge Engine – lokaler Datenimport</title>
<style>body{font:16px system-ui;max-width:760px;margin:3rem auto;padding:0 1rem;line-height:1.5}
label{display:block;margin:1rem 0}input{display:block;margin:.25rem 0}button{padding:.6rem 1rem}
pre{white-space:pre-wrap;background:#f3f3f3;padding:1rem}aside{padding:1rem;background:#fff4d6}</style>
<h1>Lokaler Datenimport</h1>
<aside>Diese Seite nimmt pseudonymisierte Batchdateien entgegen. Echte Kundendaten benötigen
einen dafür freigegebenen Server und eine dateigebundene Freigabe. Der Import prüft und speichert
zuerst; der Shadow-Lauf wird anschließend gesondert gestartet.</aside>
<p>Für den ersten Test die vier <strong>Beispieldateien</strong> herunterladen und unten auswählen:
<a href="/templates/rows.jsonl" download>Personen</a> ·
<a href="/templates/merchants.json" download>Händler</a> ·
<a href="/templates/catalog.json" download>Angebote</a> ·
<a href="/templates/config.json" download>Kampagne</a>.</p>
<form id="intake">
<label>Personen / Signale (.jsonl oder .csv)<input name="rows" type="file" accept=".jsonl,.csv" required></label>
<label>Ereignisse (.jsonl oder .csv, optional)<input name="events" type="file" accept=".jsonl,.csv"></label>
<label>Händlerregister (.json)<input name="merchants" type="file" accept=".json" required></label>
<label>Angebotskatalog (.json)<input name="catalog" type="file" accept=".json" required></label>
<label>Kampagne (.json, Modus shadow)<input name="config" type="file" accept=".json" required></label>
<label>Datenklasse<select id="classification"><option value="synthetic">Synthetische Testdaten</option>
<option value="real">Pseudonymisierte Kundendaten</option></select></label>
<button type="submit">Dateien prüfen und speichern</button></form>
<h2>Vorhandenen Upload öffnen</h2><select id="uploads"></select>
<button id="open-upload" type="button">Status laden</button>
<button id="run" type="button" disabled>Shadow-Lauf starten</button>
<button id="report" type="button" disabled>Prüfbericht ansehen</button>
<button id="decisions" type="button" disabled>Entscheidungen herunterladen</button>
<h2>Status und Prüfbericht</h2><pre id="result">Noch kein Upload.</pre>
<script>const token = __TOKEN__;
let uploadId=null;const output=document.getElementById('result'),run=document.getElementById('run'),
 report=document.getElementById('report'),decisions=document.getElementById('decisions');
async function refreshUploads(){const response=await fetch('/api/uploads',{headers:{'X-Intake-Token':token}});
 const entries=await response.json(),select=document.getElementById('uploads');select.replaceChildren();
 for(const entry of entries){const option=document.createElement('option');option.value=entry.upload_id;
 option.textContent=entry.upload_id+' · '+entry.classification+' · '+entry.status;select.append(option)}}
refreshUploads();
document.getElementById('open-upload').addEventListener('click',async()=>{uploadId=document.getElementById('uploads').value;
 if(!uploadId)return;const response=await fetch('/api/status/'+uploadId,{headers:{'X-Intake-Token':token}});
 const state=await response.json();output.textContent=JSON.stringify(state,null,2);
 run.disabled=!(state.status==='pending'||(state.status==='hold'&&state.reason));
 report.disabled=!state.review_path;decisions.disabled=!(state.status==='completed'&&state.exit_code===0)});
document.getElementById('intake').addEventListener('submit',async event=>{
 event.preventDefault();output.textContent='Prüfung läuft …';run.disabled=true;report.disabled=true;decisions.disabled=true;uploadId=null;
 const form=event.currentTarget,files={};
 for(const name of ['rows','events','merchants','catalog','config']){
  const file=form.elements[name].files[0];if(file)files[name]={filename:file.name,content:await file.text()};
 }
 try{const response=await fetch('/api/upload',{method:'POST',headers:{'Content-Type':'application/json','X-Intake-Token':token},
  body:JSON.stringify({classification:document.getElementById('classification').value,files})});
  const result=await response.json();output.textContent=JSON.stringify(result,null,2);
  if(response.ok){uploadId=result.upload_id;run.disabled=false;refreshUploads()}
 }catch(error){output.textContent='Lokaler Import fehlgeschlagen: '+String(error)}
});
run.addEventListener('click',async()=>{if(!uploadId)return;run.disabled=true;
 const response=await fetch('/api/run',{method:'POST',headers:{'Content-Type':'application/json','X-Intake-Token':token},
 body:JSON.stringify({upload_id:uploadId})});
 const result=await response.json();output.textContent=JSON.stringify(result,null,2);
 if(!response.ok)return;
 const timer=setInterval(async()=>{const status=await fetch('/api/status/'+uploadId,{headers:{'X-Intake-Token':token}});
 const state=await status.json();output.textContent=JSON.stringify(state,null,2);
 if(state.status!=='running'){clearInterval(timer);report.disabled=!state.review_path;decisions.disabled=!(state.status==='completed'&&state.exit_code===0);
  run.disabled=!(state.status==='hold'&&state.reason)}},1000);
});
report.addEventListener('click',async()=>{const response=await fetch('/api/report/'+uploadId,{headers:{'X-Intake-Token':token}});
 output.textContent=response.ok?await response.text():JSON.stringify(await response.json(),null,2)});
decisions.addEventListener('click',async()=>{const response=await fetch('/api/decisions/'+uploadId,{headers:{'X-Intake-Token':token}});
 if(!response.ok){output.textContent=JSON.stringify(await response.json(),null,2);return}
 const url=URL.createObjectURL(await response.blob());const a=document.createElement('a');a.href=url;
 a.download=uploadId+'.decisions.jsonl';a.click();URL.revokeObjectURL(url)});
</script></html>"""


class IntakeError(ValueError):
    pass


def _parse_records(content: str, suffix: str) -> list[dict[str, Any]]:
    if suffix == "jsonl":
        try:
            rows = [json.loads(line) for line in content.splitlines() if line.strip()]
        except json.JSONDecodeError as exc:
            raise IntakeError("invalid_jsonl") from exc
    elif suffix == "csv":
        reader = csv.DictReader(io.StringIO(content))
        if not reader.fieldnames or len(reader.fieldnames) != len(set(reader.fieldnames)):
            raise IntakeError("invalid_csv_header")
        rows = []
        for source in reader:
            if None in source:
                raise IntakeError("invalid_csv_columns")
            row = {}
            for key, value in source.items():
                try:
                    row[key] = json.loads(value) if value else None
                except json.JSONDecodeError:
                    row[key] = value
            rows.append(row)
    else:
        raise IntakeError("unsupported_format")
    if len(rows) > MAX_ROWS:
        raise IntakeError("too_many_rows")
    if any(not isinstance(row, dict) for row in rows):
        raise IntakeError("records_must_be_objects")
    return rows


def _check_safe_values(value: Any) -> None:
    if isinstance(value, dict):
        for key, child in value.items():
            if str(key).lower() in PII_FIELD_NAMES | IDENTITY_FIELD_NAMES:
                raise IntakeError("direct_identity_or_pii_field")
            _check_safe_values(child)
    elif isinstance(value, list):
        for child in value:
            _check_safe_values(child)
    elif isinstance(value, str) and EMAIL_PATTERN.search(value):
        raise IntakeError("email_detected")


def _validate_subject(row: dict[str, Any]) -> str:
    subject_id = row.get("subject_id")
    if not isinstance(subject_id, str) or not SUBJECT_ID.fullmatch(subject_id):
        raise IntakeError("invalid_subject_id")
    if not isinstance(row.get("consent"), bool) or not isinstance(row.get("double_opt_in_confirmed"), bool):
        raise IntakeError("consent_fields_must_be_boolean")
    channels = row.get("channels_available")
    if not isinstance(channels, list) or any(not isinstance(value, str) for value in channels):
        raise IntakeError("channels_available_must_be_string_list")
    observations = row.get("observations", row.get("events", []))
    if not isinstance(observations, list):
        raise IntakeError("observations_must_be_list")
    for event in observations:
        _validate_event(event, subject_ids=None)
    return subject_id


def _validate_event(event: dict[str, Any], *, subject_ids: set[str] | None) -> None:
    if not isinstance(event, dict):
        raise IntakeError("invalid_event")
    if subject_ids is not None and event.get("subject_id") not in subject_ids:
        raise IntakeError("event_subject_not_in_rows")
    if not isinstance(event.get("event_type"), str) or not isinstance(event.get("observed_at"), str):
        raise IntakeError("invalid_event")
    try:
        timestamp = datetime.fromisoformat(event["observed_at"].replace("Z", "+00:00"))
    except ValueError as exc:
        raise IntakeError("invalid_event_timestamp") from exc
    if timestamp.tzinfo is None:
        raise IntakeError("event_timestamp_timezone_required")
    if event["event_type"] in {"purchase", "offer_redeemed", "offer_clicked", "offer_received"}:
        value = event.get("value")
        if not isinstance(value, dict) or not (value.get("merchant_id") or value.get("offer_id")):
            raise IntakeError("merchant_or_offer_required_for_feedback")


def validate_upload(payload: Any, *, allow_real_staging: bool = False) -> tuple[dict[str, Any], dict[str, str]]:
    """Validate the exact files to stage; never return row contents to the browser."""
    if not isinstance(payload, dict) or payload.get("classification") not in {"synthetic", "real"}:
        raise IntakeError("invalid_classification")
    if payload["classification"] == "real" and not allow_real_staging:
        raise IntakeError("real_staging_not_enabled")
    files = payload.get("files")
    if (not isinstance(files, dict) or not {"rows", "merchants", "catalog", "config"} <= files.keys()
            or not files.keys() <= FILES):
        raise IntakeError("rows_merchants_catalog_config_required")
    normalized: dict[str, str] = {}
    parsed: dict[str, Any] = {}
    for kind, entry in files.items():
        if not isinstance(entry, dict) or not isinstance(entry.get("filename"), str) or not isinstance(entry.get("content"), str):
            raise IntakeError("invalid_file")
        suffix = Path(entry["filename"]).suffix.lower().lstrip(".")
        expected = {"rows": {"csv", "jsonl"}, "events": {"csv", "jsonl"},
                    "merchants": {"json"}, "catalog": {"json"}, "config": {"json"}}[kind]
        if suffix not in expected:
            raise IntakeError("unsupported_format")
        content = entry["content"]
        if not content.strip():
            raise IntakeError("empty_file")
        if kind in {"rows", "events"}:
            parsed[kind] = _parse_records(content, suffix)
        else:
            try:
                parsed[kind] = json.loads(content)
            except json.JSONDecodeError as exc:
                raise IntakeError("invalid_json") from exc
        _check_safe_values(parsed[kind])
        normalized[f"{kind}.{suffix}"] = content
    rows = parsed["rows"]
    if not rows:
        raise IntakeError("empty_rows")
    ids = []
    for row in rows:
        ids.append(_validate_subject(row))
    if len(ids) != len(set(ids)):
        raise IntakeError("duplicate_subject_id")
    known_ids = set(ids)
    for event in parsed.get("events", []):
        _validate_event(event, subject_ids=known_ids)
    if "catalog" in parsed:
        catalog = parsed["catalog"]
        if not isinstance(catalog, dict) or not isinstance(catalog.get("offers"), list):
            raise IntakeError("invalid_catalog_shape")
    if "merchants" in parsed:
        registry = parsed["merchants"]
        if not isinstance(registry, dict) or not isinstance(registry.get("merchants"), list):
            raise IntakeError("invalid_merchants_shape")
    if "config" in parsed:
        config = parsed["config"]
        if not isinstance(config, dict) or config.get("mode") != "shadow":
            raise IntakeError("shadow_config_required")
        if set(config) - ALLOWED_CONFIG_KEYS:
            raise IntakeError("unsupported_campaign_config_field")
        try:
            reasons = validate_campaign_config({**config, "run_id": "upload-pending",
                                                "run_timestamp": datetime.now(timezone.utc).isoformat()},
                                               governance_policy=load_governance_policy())
        except (KeyError, TypeError, ValueError) as exc:
            raise IntakeError("invalid_campaign_config") from exc
        if reasons:
            raise IntakeError("invalid_campaign_config")
    summary = {"classification": payload["classification"], "rows": len(rows),
               "uploaded_at": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
               "events": len(parsed.get("events", [])),
               "consent_true": sum(row.get("consent") is True for row in rows),
               "double_opt_in_true": sum(row.get("double_opt_in_confirmed") is True for row in rows),
               "files": sorted(normalized), "batch_started": False,
               "gorse_sync_started": False}
    return summary, normalized


def stage_upload(payload: Any, state_root: Path, *, allow_real_staging: bool = False) -> dict[str, Any]:
    summary, files = validate_upload(payload, allow_real_staging=allow_real_staging)
    if state_root.is_symlink():
        raise IntakeError("unsafe_state_root")
    state_root.mkdir(parents=True, exist_ok=True, mode=0o700)
    if state_root.stat().st_mode & 0o077:
        raise IntakeError("state_root_permissions_too_open")
    staging_root = state_root.parent / ".intake-staging"
    if staging_root.is_symlink():
        raise IntakeError("unsafe_staging_root")
    staging_root.mkdir(parents=True, exist_ok=True, mode=0o700)
    if staging_root.stat().st_mode & 0o077:
        raise IntakeError("staging_root_permissions_too_open")
    upload_id = secrets.token_hex(12)
    temporary = Path(tempfile.mkdtemp(prefix=".upload-", dir=staging_root))
    try:
        for filename, content in files.items():
            path = temporary / filename
            path.write_text(content, encoding="utf-8")
            path.chmod(0o600)
        try:
            load_offer_catalog(temporary / "catalog.json",
                               merchants=load_merchants(temporary / "merchants.json"),
                               governance_policy=load_governance_policy(),
                               import_date=datetime.now(timezone.utc).date())
        except (KeyError, TypeError, ValueError) as exc:
            raise IntakeError("catalog_or_merchants_invalid") from exc
        summary["sha256"] = {filename: hashlib.sha256(content.encode("utf-8")).hexdigest()
                             for filename, content in files.items()}
        (temporary / "manifest.json").write_text(json.dumps(summary, sort_keys=True) + "\n", encoding="utf-8")
        (temporary / "manifest.json").chmod(0o600)
        temporary.rename(state_root / upload_id)
    except Exception:
        for path in temporary.iterdir():
            path.unlink()
        temporary.rmdir()
        raise
    return {**summary, "upload_id": upload_id, "stored_at": str(state_root / upload_id)}


class IntakeHandler(BaseHTTPRequestHandler):
    server_version = "NudgeEngineLocalIntake/0.1"

    def do_GET(self) -> None:
        if self.path.startswith("/templates/"):
            name = self.path.removeprefix("/templates/")
            path = TEMPLATES.get(name)
            if path is None:
                self._json(404, {"error": "not_found"})
                return
            raw = path.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "application/x-ndjson" if name.endswith(".jsonl") else "application/json")
            self.send_header("Content-Disposition", f'attachment; filename="{name}"')
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
            return
        if self.path == "/api/uploads":
            if not self._authorized(include_origin=False):
                self._json(403, {"error": "forbidden"})
                return
            from deploy.server.run_uploaded_batch import UPLOAD_ID
            inbox = self.server.state_root / "inbox"
            entries = []
            for directory in sorted(inbox.glob("*"), key=lambda path: path.stat().st_mtime, reverse=True)[:50]:
                if not directory.is_dir() or not UPLOAD_ID.fullmatch(directory.name):
                    continue
                try:
                    manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
                    status_file = self.server.state_root / "status" / f"{directory.name}.json"
                    status = json.loads(status_file.read_text(encoding="utf-8"))["status"] if status_file.is_file() else "pending"
                    entries.append({"upload_id": directory.name, "classification": manifest["classification"],
                                    "rows": manifest["rows"], "status": status})
                except (OSError, ValueError, KeyError, TypeError):
                    continue
            self._json(200, entries)
            return
        if self.path.startswith("/api/report/") or self.path.startswith("/api/decisions/"):
            if not self._authorized(include_origin=False):
                self._json(403, {"error": "forbidden"})
                return
            from deploy.server.run_uploaded_batch import UPLOAD_ID
            report = self.path.startswith("/api/report/")
            upload_id = self.path.removeprefix("/api/report/" if report else "/api/decisions/")
            if not UPLOAD_ID.fullmatch(upload_id):
                self._json(404, {"error": "not_found"})
                return
            path = self.server.state_root / "output" / f"{upload_id}.decisions.jsonl"
            if report:
                path = Path(str(path) + ".review.md")
            if not path.is_file():
                self._json(404, {"error": "result_not_found"})
                return
            raw = path.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/markdown; charset=utf-8" if report else "application/x-ndjson")
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
            return
        if self.path.startswith("/api/status/"):
            if not self._authorized(include_origin=False):
                self._json(403, {"error": "forbidden"})
                return
            upload_id = self.path.removeprefix("/api/status/")
            from deploy.server.run_uploaded_batch import UPLOAD_ID
            if (not UPLOAD_ID.fullmatch(upload_id) or not
                    (self.server.state_root / "inbox" / upload_id / "manifest.json").is_file()):
                self._json(404, {"error": "not_found"})
                return
            path = self.server.state_root / "status" / f"{upload_id}.json"
            if path.is_file():
                self._json(200, json.loads(path.read_text(encoding="utf-8")))
            else:
                with self.server.active_lock:
                    reason = self.server.run_errors.get(upload_id)
                    active = upload_id in self.server.active_ids
                self._json(200, {"upload_id": upload_id,
                                 "status": "hold" if reason else "running" if active else "pending",
                                 **({"reason": reason} if reason else {})})
            return
        if self.path != "/":
            self._json(404, {"error": "not_found"})
            return
        page = PAGE.replace("__TOKEN__", json.dumps(self.server.intake_token))
        raw = page.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Security-Policy", "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_POST(self) -> None:
        if self.path not in {"/api/upload", "/api/run"}:
            self._json(404, {"error": "not_found"})
            return
        if not self._authorized(include_origin=True) or self.headers.get_content_type() != "application/json":
            self._json(403, {"error": "forbidden"})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            length = 0
        if length <= 0 or length > MAX_REQUEST_BYTES:
            self._json(413 if length > MAX_REQUEST_BYTES else 422, {"error": "invalid_size"})
            return
        try:
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
            if self.path == "/api/run":
                self._start_run(payload)
                return
            result = stage_upload(payload, self.server.state_root / "inbox",
                                  allow_real_staging=self.server.allow_real_staging)
        except (UnicodeDecodeError, json.JSONDecodeError):
            self._json(422, {"error": "invalid_json"})
            return
        except IntakeError as exc:
            self._json(422, {"error": str(exc)})
            return
        except OSError:
            self._json(500, {"error": "storage_unavailable"})
            return
        self._json(201, result)

    def _authorized(self, *, include_origin: bool) -> bool:
        if (self.headers.get("Host") != f"{HOST}:{self.server.server_port}" or
                self.headers.get("X-Intake-Token") != self.server.intake_token):
            return False
        return not include_origin or self.headers.get("Origin") == f"http://{HOST}:{self.server.server_port}"

    def _start_run(self, payload: Any) -> None:
        from deploy.server.run_uploaded_batch import UPLOAD_ID, UploadRunError, run_upload
        upload_id = payload.get("upload_id") if isinstance(payload, dict) else None
        if not isinstance(upload_id, str) or not UPLOAD_ID.fullmatch(upload_id):
            self._json(422, {"error": "invalid_upload_id"})
            return
        if not (self.server.state_root / "inbox" / upload_id / "manifest.json").is_file():
            self._json(404, {"error": "upload_not_found"})
            return
        with self.server.active_lock:
            if upload_id in self.server.active_ids or (self.server.state_root / "status" / f"{upload_id}.json").exists():
                self._json(409, {"error": "upload_already_run"})
                return
            self.server.active_ids.add(upload_id)
            self.server.run_errors.pop(upload_id, None)

        def worker() -> None:
            try:
                run_upload(self.server.state_root, upload_id, gate_path=self.server.real_data_gate)
            except UploadRunError as exc:
                # A failed preflight leaves the upload available for a later run.
                with self.server.active_lock:
                    self.server.run_errors[upload_id] = str(exc)
            except Exception:
                with self.server.active_lock:
                    self.server.run_errors[upload_id] = "internal_error"
            finally:
                with self.server.active_lock:
                    self.server.active_ids.discard(upload_id)

        threading.Thread(target=worker, daemon=True).start()
        self._json(202, {"upload_id": upload_id, "status": "running"})

    def _json(self, status: int, body: Any) -> None:
        raw = json.dumps(body, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def log_message(self, _format: str, *_args: Any) -> None:
        return


def run_server(*, port: int = PORT, state_root: Path = STATE_ROOT,
               allow_real_staging: bool = False, real_data_gate: Path | None = None) -> None:
    server = ThreadingHTTPServer((HOST, port), IntakeHandler)
    server.intake_token = secrets.token_urlsafe(32)
    server.state_root = state_root
    server.allow_real_staging = allow_real_staging
    server.real_data_gate = real_data_gate
    server.active_ids = set()
    server.run_errors = {}
    server.active_lock = threading.Lock()
    print(f"Local batch intake at http://{HOST}:{port}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=PORT)
    parser.add_argument("--state-root", type=Path, default=STATE_ROOT)
    parser.add_argument("--allow-real-staging", action="store_true")
    parser.add_argument("--real-data-gate", type=Path)
    arguments = parser.parse_args()
    run_server(port=arguments.port, state_root=arguments.state_root,
               allow_real_staging=arguments.allow_real_staging,
               real_data_gate=arguments.real_data_gate)
