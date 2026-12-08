"""Phase 5 workflow: draft the PO (code + one LLM call for the cover text), then the human
approval gate, then sending. No agent loop: there is nothing for an LLM to decide here."""

from pathlib import Path

from procurement_agent.config import BuyerConfig, load_buyer_config
from procurement_agent.llm.client import LLM, load_prompt
from procurement_agent.llm.usage import usage_scope
from procurement_agent.models.purchase_order import PoCoverMessage
from procurement_agent.models.rfq import ApprovalDecision, ApprovalRecord, Case, CaseState, utc_now
from procurement_agent.store import CaseStore
from procurement_agent.tools.purchase_order import build_purchase_order, send_purchase_order
from procurement_agent.tools.rfq import RfqError, require_state, save_with_audit
from procurement_agent.tools.suppliers import load_suppliers
from procurement_agent.workflow.approvals import named_person
from procurement_agent.workflow.selection import select_supplier

SPANISH_SPEAKING = {"MX", "ES", "PE", "CL"}


def draft_purchase_order(case: Case, llm: LLM, store: CaseStore) -> Case:
    """SUPPLIER_SELECTED → PO_PENDING_APPROVAL. The LLM sees no prices, only who and what."""
    require_state(case, CaseState.SUPPLIER_SELECTED)
    supplier = {s.id: s for s in load_suppliers()}[case.selection.supplier_id]
    language = "Spanish" if supplier.country in SPANISH_SPEAKING else "English"
    brief = (
        f"Supplier: {supplier.name}\nLanguage: {language}\n"
        f"RFQ awarded: {case.current_rfq.rfq_id}\n"
        f"Purchase order: PO-{case.case_id}\n"
        f"Items: {', '.join(item.description for item in case.current_rfq.items)}"
    )
    with usage_scope(purpose="po_cover_message", case_id=case.case_id):
        cover = llm.extract(load_prompt("po_cover_message"), brief, PoCoverMessage)
    po = build_purchase_order(case, cover.body.strip())
    case.po_versions = [po]
    case.state = CaseState.PO_PENDING_APPROVAL
    save_with_audit(
        case,
        store,
        "system",
        "po_drafted",
        po_number=po.po_number,
        total=po.total,
        currency=po.currency,
        hash=po.content_hash(),
    )
    return case


def select_and_draft(
    case: Case,
    supplier_id: str,
    selected_by: str,
    reason: str | None,
    llm: LLM,
    store: CaseStore,
) -> Case:
    """The buyer's choice, then the PO draft (used by the CLI and the sandbox)."""
    select_supplier(case, supplier_id, selected_by, reason, store)
    return draft_purchase_order(case, llm, store)


# --- Human actions on the PO (never agent tools) ---------------------------------------------


def edit_po_message(case: Case, editor: str, message_body: str, store: CaseStore) -> Case:
    """Add a human version of the cover message; the system's version is kept."""
    require_state(case, CaseState.PO_PENDING_APPROVAL)
    editor = named_person(editor)
    if not message_body.strip():
        raise RfqError("The new message is empty")
    previous = case.current_po
    edited = previous.model_copy(update={"message_body": message_body.strip(), "author": editor})
    case.po_versions.append(edited)
    save_with_audit(
        case,
        store,
        editor,
        "po_edited",
        old_hash=previous.content_hash(),
        new_hash=edited.content_hash(),
    )
    return case


def approve_po(case: Case, approver: str, store: CaseStore) -> Case:
    return _decide(case, approver, store, ApprovalDecision.APPROVED, None)


def reject_po(case: Case, approver: str, store: CaseStore, comment: str | None) -> Case:
    return _decide(case, approver, store, ApprovalDecision.REJECTED, comment)


def approve_and_send_po(
    case: Case, approver: str, store: CaseStore, config: BuyerConfig | None = None
) -> list[Path]:
    """Human approval, then the system sends the exact approved PO."""
    approve_po(case, approver, store)
    return send_purchase_order(case, store, config or load_buyer_config())


def _decide(
    case: Case, approver: str, store: CaseStore, decision: ApprovalDecision, comment: str | None
) -> Case:
    require_state(case, CaseState.PO_PENDING_APPROVAL)
    approver = named_person(approver)
    content_hash = case.current_po.content_hash()
    case.po_approval = ApprovalRecord(
        decision=decision,
        decided_by=approver,
        decided_at=utc_now(),
        content_hash=content_hash,
        comment=comment,
    )
    approved = decision == ApprovalDecision.APPROVED
    case.state = CaseState.PO_APPROVED if approved else CaseState.PO_REJECTED
    save_with_audit(
        case,
        store,
        approver,
        "po_approved" if approved else "po_rejected",
        hash=content_hash,
        comment=comment,
    )
    return case
