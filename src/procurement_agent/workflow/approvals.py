"""Human-only actions on an RFQ: edit, approve, reject.

Called by the CLI / sandbox on behalf of a named person. NEVER registered as agent tools.
"""

from procurement_agent.config import BuyerConfig, load_buyer_config
from procurement_agent.models.rfq import ApprovalDecision, ApprovalRecord, Case, CaseState, utc_now
from procurement_agent.store import CaseStore
from procurement_agent.tools.rfq import (
    RfqError,
    check_supplier_selection,
    require_state,
    save_with_audit,
)


def edit_rfq(
    case: Case,
    editor: str,
    store: CaseStore,
    message_body: str | None = None,
    supplier_ids: list[str] | None = None,
    config: BuyerConfig | None = None,
) -> Case:
    """Add a human version of the RFQ (the agent's proposal is kept). Only while pending."""
    require_state(case, CaseState.RFQ_PENDING_APPROVAL)
    editor = named_person(editor)
    if supplier_ids is not None:
        check_supplier_selection(supplier_ids, config or load_buyer_config())
    previous = case.current_rfq
    changes = {
        key: value
        for key, value in {"message_body": message_body, "supplier_ids": supplier_ids}.items()
        if value is not None
    }
    if not changes:
        raise RfqError("Nothing to edit: give a new message body and/or supplier list")
    edited = previous.model_copy(update={**changes, "author": editor})
    case.rfq_versions.append(edited)
    save_with_audit(
        case,
        store,
        editor,
        "rfq_edited",
        changed=sorted(changes),
        old_hash=previous.content_hash(),
        new_hash=edited.content_hash(),
    )
    return case


def approve_rfq(case: Case, approver: str, store: CaseStore) -> Case:
    """RFQ_PENDING_APPROVAL → RFQ_APPROVED. Binds the approval to the exact current content."""
    return _decide(case, approver, store, ApprovalDecision.APPROVED, comment=None)


def reject_rfq(case: Case, approver: str, store: CaseStore, comment: str | None) -> Case:
    """RFQ_PENDING_APPROVAL → RFQ_REJECTED (terminal in the pre-MVP)."""
    return _decide(case, approver, store, ApprovalDecision.REJECTED, comment=comment)


def _decide(
    case: Case, approver: str, store: CaseStore, decision: ApprovalDecision, comment: str | None
) -> Case:
    require_state(case, CaseState.RFQ_PENDING_APPROVAL)
    approver = named_person(approver)
    content_hash = case.current_rfq.content_hash()
    case.approval = ApprovalRecord(
        decision=decision,
        decided_by=approver,
        decided_at=utc_now(),
        content_hash=content_hash,
        comment=comment,
    )
    approved = decision == ApprovalDecision.APPROVED
    case.state = CaseState.RFQ_APPROVED if approved else CaseState.RFQ_REJECTED
    event = "rfq_approved" if approved else "rfq_rejected"
    save_with_audit(case, store, approver, event, hash=content_hash, comment=comment)
    return case


def named_person(person: str) -> str:
    """Approvals must name a human; an empty name is treated as no approval."""
    if not person or not person.strip():
        raise RfqError("A named person is required for this action")
    return person.strip()
