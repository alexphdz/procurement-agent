"""Request changes on a draft instead of approving it (Phase 15). Human actions: the buyer's
comment goes back to the agent (RFQ) or to the cover-message writer (PO); the new draft needs
approval again. "Choose another supplier" returns a PO draft to the comparison."""

from collections.abc import Callable
from datetime import date

from procurement_agent.agent.rfq_agent import run_rfq_agent
from procurement_agent.config import BuyerConfig
from procurement_agent.llm.client import LLM, AgentLLM, load_prompt
from procurement_agent.llm.usage import usage_scope
from procurement_agent.models.follow_up import ChangeRequest, ChangeTarget, PoCoverRevision
from procurement_agent.models.rfq import Case, CaseState, ToolCall, utc_now
from procurement_agent.rules.guards import check_rfq_message, clean_for_prompt
from procurement_agent.store import CaseStore
from procurement_agent.tools.rfq import RfqError, require_state, save_with_audit
from procurement_agent.tools.suppliers import load_suppliers
from procurement_agent.workflow.approvals import named_person


def _comment(comment: str) -> str:
    comment = (comment or "").strip()
    if not comment:
        raise RfqError("A comment is required: say what to change")
    return comment


def request_rfq_changes(
    case: Case,
    comment: str,
    by: str,
    llm: AgentLLM,
    store: CaseStore,
    config: BuyerConfig,
    today: date,
    on_step: Callable[[ToolCall], None] = lambda call: None,
) -> Case:
    """RFQ_PENDING_APPROVAL → RFQ_DRAFTING → (agent redrafts) → RFQ_PENDING_APPROVAL."""
    require_state(case, CaseState.RFQ_PENDING_APPROVAL)
    by, comment = named_person(by), _comment(comment)
    rfq = case.current_rfq
    case.change_requests.append(
        ChangeRequest(
            at=utc_now(),
            by=by,
            target=ChangeTarget.RFQ,
            comment=comment,
            previous_hash=rfq.content_hash(),
            previous_message=rfq.message_body,
            previous_supplier_ids=list(rfq.supplier_ids),
        )
    )
    case.state, case.approval, case.agent_note = CaseState.RFQ_DRAFTING, None, None
    save_with_audit(
        case, store, by, "rfq_changes_requested", comment=comment, previous_hash=rfq.content_hash()
    )
    names = {s.id: s.name for s in load_suppliers()}
    revision = (
        "The buyer asked for changes to your previous draft.\n"
        "Previous draft — invited suppliers: "
        + ", ".join(f"{sid} ({names.get(sid, '?')})" for sid in rfq.supplier_ids)
        + f"\nPrevious message:\n<<<\n{rfq.message_body}\n>>>\n"
        f"Buyer's comment (from the buyer, your user):\n<<<\n{clean_for_prompt(comment, 1500)}"
        "\n>>>"
    )
    try:
        run_rfq_agent(case, llm, store, config, today, on_step, revision=revision)
    finally:
        # The agent's note goes on the LATEST case (never save an older copy over it).
        with store.lock(case.case_id):
            latest = store.load(case.case_id)
            latest.change_requests[-1].note = case.agent_note or ""
            store.save(latest)
    return latest


def request_po_changes(case: Case, comment: str, by: str, llm: LLM, store: CaseStore) -> Case:
    """Only the cover message can change (the PO figures come from the chosen quote)."""
    require_state(case, CaseState.PO_PENDING_APPROVAL)
    by, comment = named_person(by), _comment(comment)
    po = case.current_po
    brief = (
        f"PO {po.po_number} to {po.supplier_name}. Items: "
        f"{', '.join(line.description for line in po.lines)}.\n"
        f"Current message:\n<<<\n{po.message_body}\n>>>\n"
        f"Buyer's comment:\n<<<\n{clean_for_prompt(comment, 1500)}\n>>>"
    )
    with usage_scope(purpose="po_cover_revision", case_id=case.case_id):
        revision = llm.extract(load_prompt("po_cover_revision"), brief, PoCoverRevision)
    body = revision.body.strip()
    problems = check_rfq_message(body)
    if not body or problems:
        raise RfqError(f"The new message was not acceptable ({', '.join(problems) or 'empty'})")
    case.change_requests.append(
        ChangeRequest(
            at=utc_now(),
            by=by,
            target=ChangeTarget.PO,
            comment=comment,
            previous_hash=po.content_hash(),
            previous_message=po.message_body,
            note=revision.note.strip(),
        )
    )
    new = po.model_copy(update={"message_body": body, "author": "agent"})
    case.po_versions.append(new)
    case.po_approval = None
    save_with_audit(
        case,
        store,
        by,
        "po_changes_requested",
        comment=comment,
        old_hash=po.content_hash(),
        new_hash=new.content_hash(),
    )
    return case


def choose_another_supplier(case: Case, by: str, store: CaseStore) -> Case:
    """PO_PENDING_APPROVAL → COMPARISON_READY: the PO draft and the choice are discarded."""
    require_state(case, CaseState.PO_PENDING_APPROVAL)
    by = named_person(by)
    previous = case.selection.supplier_id if case.selection else None
    case.selection, case.po_versions, case.po_approval = None, [], None
    case.state = CaseState.COMPARISON_READY
    save_with_audit(case, store, by, "supplier_choice_reopened", previous_supplier=previous)
    return case
