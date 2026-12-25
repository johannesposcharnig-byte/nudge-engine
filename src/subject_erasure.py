"""Propagate consent withdrawal to local stores and an injected Gorse client."""

from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
from typing import Any

from .approval import evaluate_approval, legacy_approval_context
from .outcome_store import LocalOutcomeStore
from .vault_store import LocalVaultStore, now_iso


DEFAULT_ERASURE_PATH = Path("vault/erasure/erased_subjects.json")


def load_erased_subjects(path: Path | str = DEFAULT_ERASURE_PATH) -> set[str]:
    target = Path(path)
    if not target.exists():
        return set()
    payload = json.loads(target.read_text(encoding="utf-8"))
    if isinstance(payload, dict):
        return set(payload.get("subjects", {}))
    return set(payload)


def _register_erasure(subject_id: str, *, actor: str, reason: str, path: Path) -> None:
    payload: dict[str, Any] = {"subjects": {}}
    if path.exists():
        prior = json.loads(path.read_text(encoding="utf-8"))
        payload = prior if isinstance(prior, dict) else {"subjects": {item: {} for item in prior}}
    payload.setdefault("subjects", {})[subject_id] = {
        "erased_at": now_iso(), "actor": actor, "reason": reason,
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")


@dataclass(frozen=True)
class ErasureReport:
    subject_id: str
    erased_at: str
    outcome_rows_erased: int
    gorse_feedback_deleted: int
    gorse_user_deleted: bool
    vault_status: str | None
    approval: dict[str, Any]
    remote_error: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "subject_id": self.subject_id,
            "erased_at": self.erased_at,
            "outcome_rows_erased": self.outcome_rows_erased,
            "gorse_feedback_deleted": self.gorse_feedback_deleted,
            "gorse_user_deleted": self.gorse_user_deleted,
            "vault_status": self.vault_status,
            "approval": dict(self.approval),
            "remote_error": self.remote_error,
        }


def erase_subject(
    subject_id: str, *, reason: str, actor: str, gorse_client: Any,
    outcome_store: LocalOutcomeStore, policy: dict[str, Any],
    vault_store: LocalVaultStore | None = None,
    registry_path: Path | str = DEFAULT_ERASURE_PATH,
) -> ErasureReport:
    """Erase local access immediately and delete each known Gorse feedback row."""
    if not subject_id or not actor or not reason:
        raise ValueError("subject_id, actor and reason are required")
    approval = evaluate_approval(
        legacy_approval_context(approval=True, actor=actor, reason=reason,
                                linked_run_id=f"erasure:{subject_id}", scopes=["subject_erasure"]),
        required_scope="subject_erasure", linked_run_id=f"erasure:{subject_id}",
    )
    if not approval.valid:
        raise PermissionError(",".join(approval.blockers))

    rows_erased = outcome_store.erase_subject(subject_id)
    _register_erasure(subject_id, actor=actor, reason=reason, path=Path(registry_path))
    vault_status = None
    if vault_store is not None:
        vault_store.purge_voucher_mappings(subject_id, actor=actor, reason=reason, approval=True)
        vault_status = vault_store.delete_subject(subject_id, actor=actor, reason=reason,
                                                  approval=True).status
    feedback_deleted = 0
    user_deleted = False
    remote_error = None
    if gorse_client is not None:
        try:
            feedback = gorse_client.list_user_feedback(subject_id)
            for item in feedback:
                item_id = item.get("ItemId") or item.get("item_id")
                if item_id:
                    gorse_client.delete_feedback(subject_id, str(item_id))
                    feedback_deleted += 1
            gorse_client.delete_user(subject_id)
            user_deleted = True
        except Exception as exc:
            remote_error = type(exc).__name__
    report = ErasureReport(
        subject_id=subject_id, erased_at=now_iso(), outcome_rows_erased=rows_erased,
        gorse_feedback_deleted=feedback_deleted, gorse_user_deleted=user_deleted,
        vault_status=vault_status, approval=approval.as_dict(), remote_error=remote_error,
    )
    audit_path = Path(registry_path).with_name("erasure_audit.jsonl")
    audit_path.parent.mkdir(parents=True, exist_ok=True)
    with audit_path.open("a", encoding="utf-8") as audit:
        audit.write(json.dumps(report.as_dict(), ensure_ascii=False, sort_keys=True) + "\n")
    return report
