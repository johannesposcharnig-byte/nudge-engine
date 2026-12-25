"""Minimal local HTTP API for guarded Nudge Engine analysis."""

from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from datetime import date
import json
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

from .analysis_service import run_analysis
from .catalog_csv_import import MAX_CATALOG_UPLOAD_BYTES, parse_catalog_csv, write_catalog_version
from .doi_review import load_doi_review_groups, submit_doi_review


DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8765
MAX_REQUEST_BYTES = 2_000_000
DEFAULT_CATALOG_PATH = Path(__file__).resolve().parents[1] / "config" / "offer_catalog.json"
DEFAULT_DOI_REVIEW_DIR = Path(__file__).resolve().parents[1] / "vault" / "doi_reviews"

UPLOAD_PAGE = """<!doctype html>
<html lang="de"><meta charset="utf-8"><title>Angebotskatalog hochladen</title>
<h1>Angebotskatalog hochladen</h1>
<input id="catalog-file" type="file" accept=".csv,text/csv">
<button id="upload" type="button">Hochladen</button><pre id="result"></pre>
<script>
document.getElementById('upload').addEventListener('click', async () => {
  const file = document.getElementById('catalog-file').files[0];
  const output = document.getElementById('result');
  if (!file) { output.textContent = 'Bitte eine CSV-Datei auswählen.'; return; }
  try {
    const response = await fetch('/catalog/upload', {
      method: 'POST', headers: {'Content-Type': 'text/csv'}, body: file
    });
    output.textContent = JSON.stringify(await response.json(), null, 2);
  } catch (error) { output.textContent = String(error); }
});
</script></html>"""


def analyze_payload(payload: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    """Validate and analyze a JSON payload without leaking raw exceptions."""

    if not isinstance(payload, dict):
        return 400, _error("invalid_payload", "Request body must be a JSON object.")
    if "customer_rows" not in payload:
        return 400, _error("missing_customer_rows", "Payload must include customer_rows.")
    if not isinstance(payload.get("customer_rows"), list):
        return 400, _error("invalid_customer_rows", "customer_rows must be a list of objects.")
    if "question" not in payload:
        payload = {**payload, "question": "Analyze activation and recommend safe next steps."}
    try:
        return 200, run_analysis(payload)
    except Exception:
        return 500, _error(
            "analysis_failed",
            "Analysis failed safely. Check server logs in development; no raw exception is exposed in API output.",
        )


def _error(code: str, message: str) -> dict[str, Any]:
    return {
        "error": {
            "code": code,
            "message": message,
        }
    }


class NudgeEngineRequestHandler(BaseHTTPRequestHandler):
    server_version = "NudgeEngineLocalAPI/0.1"

    def do_OPTIONS(self) -> None:
        self._send_json(204, {})

    def do_GET(self) -> None:
        parsed = urlsplit(self.path)
        if parsed.path == "/review/doi":
            run_id = parse_qs(parsed.query).get("run_id", [""])[0]
            try:
                groups = load_doi_review_groups(self._doi_review_dir(), run_id=run_id)
            except ValueError:
                self._send_json(422, _error("invalid_run_id", "Invalid run ID."))
                return
            if groups is None:
                self._send_json(404, _error("run_id_unknown", "Review run not found."))
                return
            from html import escape
            blocks = []
            for group in groups["groups"]:
                key = escape(str(group["group_key"]))
                warning = " Exportfehler wahrscheinlich, bitte Datenquelle prüfen." if group.get("warning") else ""
                blocks.append(f"<section><h2>{key}</h2><p>{group['subject_count']} Personen ({group.get('share', 0):.1%}).{warning}</p>"
                              f"<p>Is a Double Opt-in existing?</p><button data-group=\"{key}\" data-decision=\"yes\">Yes</button>"
                              f"<button data-group=\"{key}\" data-decision=\"no\">No</button></section>")
            page = ("<!doctype html><html lang=\"de\"><meta charset=\"utf-8\"><title>Double-Opt-in Review</title>"
                    + "<h1>Double-Opt-in unbestätigt</h1>" + "".join(blocks)
                    + "<script>document.querySelectorAll('button').forEach(b=>b.onclick=async()=>{"
                      "const actor=prompt('Akteur'); const reason=prompt('Grund (mindestens 10 Zeichen)');"
                      "const response=await fetch('/review/doi',{method:'POST',headers:{'Content-Type':'application/json'},"
                      "body:JSON.stringify({run_id:new URLSearchParams(location.search).get('run_id'),"
                      "group_key:b.dataset.group,decision:b.dataset.decision,actor,reason})});"
                      "alert(JSON.stringify(await response.json()));});</script></html>")
            self._send_html(200, page)
            return
        if self.path == "/health":
            self._send_json(200, {"status": "ok", "service": "nudge-engine-local-api"})
            return
        if self.path == "/catalog/upload":
            self._send_html(200, UPLOAD_PAGE)
            return
        if self.path == "/catalog/current":
            path = self._catalog_path()
            if not path.exists():
                self._send_json(200, {"catalog_version": None, "offers": []})
                return
            try:
                self._send_json(200, json.loads(path.read_text(encoding="utf-8")))
            except (OSError, json.JSONDecodeError):
                self._send_json(500, _error("catalog_unavailable", "Current catalog cannot be read."))
            return
        self._send_json(404, _error("not_found", "Endpoint not found."))

    def do_POST(self) -> None:
        if self.path == "/review/doi":
            try:
                length = int(self.headers.get("Content-Length", "0") or "0")
            except ValueError:
                length = 0
            if length <= 0 or length > MAX_REQUEST_BYTES:
                self._send_json(413 if length > MAX_REQUEST_BYTES else 422,
                                _error("invalid_body", "A JSON body is required within the API limit."))
                return
            try:
                payload = json.loads(self.rfile.read(length).decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                self._send_json(422, _error("invalid_json", "Request body must be valid JSON."))
                return
            if not isinstance(payload, dict):
                self._send_json(422, _error("invalid_payload", "Request body must be a JSON object."))
                return
            status, body = submit_doi_review(self._doi_review_dir(), payload)
            self._send_json(status, body)
            return
        if self.path == "/catalog/upload":
            self._upload_catalog()
            return
        if self.path != "/analyze":
            self._send_json(404, _error("not_found", "Endpoint not found."))
            return
        length = int(self.headers.get("Content-Length", "0") or "0")
        if length <= 0:
            self._send_json(400, _error("empty_body", "Request body is required."))
            return
        if length > MAX_REQUEST_BYTES:
            self._send_json(413, _error("payload_too_large", "Request body exceeds local API limit."))
            return
        try:
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
        except json.JSONDecodeError:
            self._send_json(400, _error("invalid_json", "Request body must be valid JSON."))
            return
        status, body = analyze_payload(payload)
        self._send_json(status, body)

    def _catalog_path(self) -> Path:
        return Path(getattr(self.server, "catalog_path", DEFAULT_CATALOG_PATH))

    def _doi_review_dir(self) -> Path:
        return Path(getattr(self.server, "doi_review_dir", DEFAULT_DOI_REVIEW_DIR))

    def _upload_catalog(self) -> None:
        if self.headers.get_content_type() != "text/csv":
            self._send_json(422, _error("invalid_content_type", "Upload must be text/csv."))
            return
        try:
            length = int(self.headers.get("Content-Length", "0") or "0")
        except ValueError:
            self._send_json(422, _error("invalid_content_length", "Content-Length must be an integer."))
            return
        if length > MAX_CATALOG_UPLOAD_BYTES:
            self._send_json(413, _error("payload_too_large", "Catalog upload exceeds 5 MB."))
            return
        if length <= 0:
            self._send_json(422, _error("empty_body", "CSV body is required."))
            return
        try:
            result = parse_catalog_csv(self.rfile.read(length), import_date=date.today())
        except ValueError as exc:
            self._send_json(422, {"valid": False, "row_count": 0, "imported": [],
                                  "errors": [{"row_number": 0, "offer_id": None, "field": "file", "reason": str(exc)}],
                                  "catalog_version": None, "import_id": None})
            return
        if result.valid:
            actor = self.headers.get("X-Catalog-Actor", "local_operator").strip() or "local_operator"
            write_catalog_version(result, path=self._catalog_path(), actor=actor)
        self._send_json(200 if result.valid else 422, {
            "valid": result.valid, "row_count": result.row_count,
            "imported": [offer["offer_id"] for offer in result.offers],
            "errors": [error.as_dict() for error in result.errors],
            "catalog_version": result.catalog_version if result.valid else None,
            "import_id": result.import_id,
        })

    def log_message(self, format: str, *args: Any) -> None:
        return

    def _send_json(self, status: int, body: dict[str, Any]) -> None:
        raw = json.dumps(body, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET,POST,OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type,X-Catalog-Actor")
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        if status != 204:
            self.wfile.write(raw)

    def _send_html(self, status: int, body: str) -> None:
        raw = body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)


def run_server(host: str = DEFAULT_HOST, port: int = DEFAULT_PORT) -> None:
    if host != DEFAULT_HOST:
        raise ValueError("Catalog API must bind to 127.0.0.1")
    server = ThreadingHTTPServer((host, port), NudgeEngineRequestHandler)
    print(f"Nudge Engine local API running at http://{host}:{port}")
    server.serve_forever()


if __name__ == "__main__":
    run_server()
