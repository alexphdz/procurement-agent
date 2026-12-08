"""Decision cards (Phase 17b): the human gates brought into the chat. Code builds what the card
shows and remembers a hash of it; the buyer's click is the decision and is refused if the draft
changed since the card was shown. Rejecting (closing a case) stays on the case page."""

import hashlib
import json
import uuid
from typing import Any

from procurement_agent.models import NextAction
from procurement_agent.models.chat import Proposal
from procurement_agent.models.rfq import Case, CaseState
from procurement_agent.store import CaseStore
from procurement_agent.tools.rfq import RfqError
from procurement_agent.tools.suppliers import load_suppliers


def _hash(data: Any) -> str:
    return hashlib.sha256(json.dumps(data, sort_keys=True, default=str).encode()).hexdigest()


def decision_for(case: Case) -> str | None:
    """Which human decision the case is waiting for, if any."""
    if case.state == CaseState.RFQ_PENDING_APPROVAL:
        return "approve_rfq"
    if case.state == CaseState.COMPARISON_READY:
        return "choose_supplier"
    if case.state == CaseState.PO_PENDING_APPROVAL:
        return "approve_po"
    questions = case.current_questions
    if (
        case.state == CaseState.INTAKE_DONE
        and case.decision.action == NextAction.CLARIFY
        and questions
        and questions.status == "DRAFT"
    ):
        return "send_questions"
    return None


def current_hash(case: Case, decision: str) -> str:
    """Fingerprint of what the buyer decides on."""
    if decision == "approve_rfq":
        return case.current_rfq.content_hash()
    if decision == "approve_po":
        return case.current_po.content_hash()
    if decision == "choose_supplier":
        rows = [(r.supplier_id, r.total, r.rank) for r in case.comparison.rows]
        return _hash([str(case.comparison.status), rows])
    if decision == "send_questions":
        q = case.current_questions
        return _hash([q.subject, q.body])
    raise RfqError(f"Unknown decision {decision}")


def decision_card(case: Case) -> Proposal:
    decision = decision_for(case)
    if decision is None:
        raise RfqError(f"{case.case_id} has nothing to decide now ({case.state})")
    names = {s.id: s.name for s in load_suppliers()}
    cid = case.case_id
    if decision == "approve_rfq":
        rfq = case.current_rfq
        facts = {
            "rfq_id": rfq.rfq_id,
            "suppliers": [{"id": s, "name": names.get(s, s)} for s in rfq.supplier_ids],
            "items": [
                {
                    "description": i.description,
                    "quantity": i.quantity,
                    "unit": i.unit and str(i.unit),
                    "specifications": i.specifications,
                }
                for i in rfq.items
            ],
            "delivery": f"{rfq.delivery_site} · by {rfq.required_by}",
            "terms": f"{rfq.incoterm.rule} {rfq.incoterm.named_place} · {rfq.currency}",
            "response_deadline": str(rfq.response_deadline),
            "message": rfq.message_body,
        }
        summary = f"Approve the RFQ of {cid} and send it to {len(rfq.supplier_ids)} suppliers."
    elif decision == "choose_supplier":
        cmp = case.comparison
        rows = sorted(cmp.rows, key=lambda r: (r.rank is None, r.rank or 0))
        facts = {
            "summary": cmp.summary,
            "rows": [
                {
                    "supplier_id": r.supplier_id,
                    "supplier": r.supplier_name,
                    "rank": r.rank,
                    "total": r.total,
                    "currency": r.currency,
                    "lead_time_days": r.lead_time_days,
                    "on_time": r.on_time,
                    "notes": [*r.reasons, *r.warnings],
                }
                for r in rows
            ],
        }
        summary = f"Choose the supplier for {cid}; the purchase order is drafted next."
    elif decision == "approve_po":
        po = case.current_po
        facts = {
            "po_number": po.po_number,
            "supplier": po.supplier_name,
            "total": po.total,
            "currency": po.currency,
            "payment_terms": po.payment_terms,
            "incoterm": f"{po.incoterm}",
            "lead_time_days": po.lead_time_days,
            "lines": [
                {
                    "description": line.description,
                    "quantity": line.quantity,
                    "unit": line.unit and str(line.unit),
                    "unit_price": line.unit_price,
                    "line_total": line.line_total,
                }
                for line in po.lines
            ],
            "warnings": [str(w.detail) for w in po.warnings],
            "draft_url": f"/api/cases/{cid}/po-draft?format=PDF",
        }
        summary = f"Approve the purchase order {po.po_number} and send it to {po.supplier_name}."
    else:
        q = case.current_questions
        facts = {"to": q.to, "subject": q.subject, "body": q.body}
        summary = f"Send the questions about {cid} to the requester."
    return Proposal(
        id=uuid.uuid4().hex[:8],
        case_id=cid,
        action=decision,
        kind="decision",
        summary=summary,
        facts=facts,
        content_hash=current_hash(case, decision),
    )


def files_card(case: Case, store: CaseStore) -> Proposal:
    folder = store.root / "reports" / case.case_id
    names = sorted(p.name for p in folder.iterdir() if p.is_file()) if folder.exists() else []
    files = [{"name": n, "url": f"/api/cases/{case.case_id}/files/{n}"} for n in names]
    if decision_for(case) == "approve_po":
        files.append(
            {
                "name": f"{case.current_po.po_number}-DRAFT.pdf",
                "url": f"/api/cases/{case.case_id}/po-draft?format=PDF",
            }
        )
    if not files:
        raise RfqError(f"{case.case_id} has no documents yet")
    return Proposal(
        id=uuid.uuid4().hex[:8],
        case_id=case.case_id,
        action="files",
        kind="files",
        summary=f"Documents of {case.case_id}",
        facts={"files": files},
        status="DONE",
    )


def check_decision(proposal: Proposal, case: Case, decided: dict[str, Any]) -> None:
    """Still the same content, and the buyer's input is complete? (RfqError otherwise)."""
    if decision_for(case) != proposal.action:
        raise RfqError(f"{case.case_id} is no longer waiting for this decision ({case.state})")
    if current_hash(case, proposal.action) != proposal.content_hash:
        raise RfqError("The draft changed since this card was shown: ask again to see it")
    if proposal.action == "choose_supplier":
        row = next(
            (r for r in case.comparison.rows if r.supplier_id == decided.get("supplier_id")), None
        )
        if row is None:
            raise RfqError("Choose one of the suppliers in the comparison")
        if row.rank != 1 and not str(decided.get("reason") or "").strip():
            raise RfqError(f"{row.supplier_name} is not #1: write the reason for your choice")
    if proposal.action == "send_questions" and not (
        case.current_questions.to or str(decided.get("to") or "").strip()
    ):
        raise RfqError("The requester's email is needed")


def execute_decision(proposal: Proposal, by: str, store: CaseStore, config, llm) -> None:
    from procurement_agent.config import EmailMode

    case, decided = store.load(proposal.case_id), proposal.decided
    if proposal.action == "approve_rfq":
        from procurement_agent.tools.rfq import send_rfq
        from procurement_agent.workflow.approvals import approve_rfq

        approve_rfq(case, by, store)
        send_rfq(case, store, config)
        if config.email.mode == EmailMode.SIMULATED and llm is not None:
            from procurement_agent.simulation.suppliers import simulate_replies

            simulate_replies(case.case_id, llm, store, config)
    elif proposal.action == "choose_supplier":
        from procurement_agent.workflow.purchase_order import select_and_draft

        select_and_draft(
            case,
            decided["supplier_id"],
            by,
            (decided.get("reason") or "").strip() or None,
            llm,
            store,
        )
    elif proposal.action == "approve_po":
        from procurement_agent.workflow.purchase_order import approve_and_send_po

        approve_and_send_po(case, by, store, config)
    elif proposal.action == "send_questions":
        from procurement_agent.workflow.questions import send_questions

        send_questions(case, by, store, config, to=(decided.get("to") or None))
