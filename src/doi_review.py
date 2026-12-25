"""Run-bound group review for missing upstream double opt-in evidence."""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import re
from typing import Any

from .approval import evaluate_approval


RUN_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]+$")


def _paths(root: Path, run_id: str) -> tuple[Path, Path]:
    if not RUN_ID_PATTERN.fullmatch(run_id):
        raise ValueError("invalid_run_id")
    root = Path(root)
    return root / f"{run_id}.groups.json", root / f"{run_id}.jsonl"


def store_doi_review_groups(root: Path, *, run_id: str, groups: list[dict],
                            declined_group_keys: list[str] | None = None,
                            subjects_by_group: dict[str, list[str]] | None = None) -> Path:
    group_path, _ = _paths(root, run_id)
    group_path.parent.mkdir(parents=True, exist_ok=True)
    payload = {"run_id": run_id, "groups": groups,
               "declined_group_keys": list(declined_group_keys or []),
               "subjects_by_group": subjects_by_group or {}}
    group_path.write_text(json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
                          encoding="utf-8")
    return group_path


def load_doi_review_groups(root: Path, *, run_id: str) -> dict[str, Any] | None:
    group_path, answers_path = _paths(root, run_id)
    if not group_path.exists():
        return None
    payload = json.loads(group_path.read_text(encoding="utf-8"))
    answers = []
    if answers_path.exists():
        answers = [json.loads(line) for line in answers_path.read_text(encoding="utf-8").splitlines() if line]
    payload["answers"] = answers
    return payload


def submit_doi_review(root: Path, payload: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    run_id = str(payload.get("run_id") or "")
    group_key = str(payload.get("group_key") or "")
    try:
        state = load_doi_review_groups(root, run_id=run_id)
    except ValueError:
        return 422, {"error": "invalid_run_id"}
    if state is None:
        return 404, {"error": "run_id_unknown"}
    group = next((item for item in state["groups"] if item["group_key"] == group_key), None)
    if group is None or group_key in state.get("declined_group_keys", []):
        return 409, {"error": "doi_group_not_reviewable"}
    if payload.get("decision") not in {"yes", "no"}:
        return 422, {"error": "invalid_doi_decision"}
    if any(item["group_key"] == group_key for item in state["answers"]) and payload.get("supersede") is not True:
        return 409, {"error": "doi_group_already_reviewed"}
    reason = str(payload.get("reason") or "").strip()
    if len(reason) < 10:
        return 422, {"error": "doi_review_reason_too_short"}
    record = {
        "status": "approved", "approved_scope": "double_opt_in_confirmation",
        "linked_run_id": run_id, "actor": payload.get("actor"),
        "timestamp": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "reason": reason, "group_key": group_key, "subject_count": group["subject_count"],
        "decision": payload["decision"], "supersede": payload.get("supersede") is True,
    }
    approval = evaluate_approval(record, required_scope="double_opt_in_confirmation", linked_run_id=run_id)
    if not approval.valid:
        return 422, {"error": "doi_review_invalid", "blockers": approval.blockers}
    _, answers_path = _paths(root, run_id)
    with answers_path.open("a", encoding="utf-8") as saved:
        saved.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")
    return 200, {"valid": True, "run_id": run_id, "group_key": group_key,
                 "decision": payload["decision"], "approval": approval.as_dict()}
