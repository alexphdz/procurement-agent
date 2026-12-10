"""What the buyer sees, derived from a case: board column, status in words, the next step (and
whether it is the buyer's turn), progress steps and the activity feed. Pure functions."""

from datetime import date, datetime
from typing import Any

from procurement_agent.models import NextAction
from procurement_agent.models.follow_up import FollowUpStatus
from procurement_agent.models.rfq import AuditEvent, Case, CaseState

COLUMNS = [
    ("request", "Request"),
    ("rfq", "RFQ"),
    ("quotes", "Quotes"),
    ("comparison", "Comparison"),
    ("po", "Purchase order"),
    ("done", "Done"),
]

STEPS = [
    ("request", "Request read"),
    ("rfq_draft", "RFQ drafted"),
    ("rfq_approval", "Your approval"),
    ("rfq_sent", "RFQ sent"),
    ("quotes", "Quotes"),
    ("comparison", "Comparison"),
    ("choice", "Your choice"),
    ("po_draft", "PO drafted"),
    ("po_approval", "Your approval"),
    ("po_sent", "PO sent"),
]

# state → (column, index of the current step in STEPS)
_POSITION = {
    CaseState.INTAKE_DONE: ("request", 1),
    CaseState.RFQ_DRAFTING: ("request", 1),
    CaseState.RFQ_PENDING_APPROVAL: ("rfq", 2),
    CaseState.RFQ_APPROVED: ("rfq", 3),
    CaseState.RFQ_REJECTED: ("done", 2),
    CaseState.RFQ_SENT: ("quotes", 4),
    CaseState.RECEIVING_QUOTES: ("quotes", 4),
    CaseState.QUOTES_CLOSED: ("comparison", 5),
    CaseState.QUOTES_INSUFFICIENT: ("comparison", 4),
    CaseState.COMPARISON_READY: ("comparison", 6),
    CaseState.SUPPLIER_SELECTED: ("po", 7),
    CaseState.PO_PENDING_APPROVAL: ("po", 8),
    CaseState.PO_APPROVED: ("po", 9),
    CaseState.PO_REJECTED: ("done", 8),
    CaseState.PO_SENT: ("done", len(STEPS)),
}

# The buyer's actions: state → (action key, what to do)
ACTIONS = {
    CaseState.RFQ_PENDING_APPROVAL: ("approve_rfq", "Approve the RFQ"),
    CaseState.COMPARISON_READY: ("choose_supplier", "Choose a supplier"),
    CaseState.PO_PENDING_APPROVAL: ("approve_po", "Approve the purchase order"),
}

_STOPPED_INTAKE = {
    NextAction.CLARIFY: "Missing information: waiting for the requester",
    NextAction.HOLD_FOR_APPROVAL: "Waiting for the internal approval of the requisition",
    NextAction.CONTRACT_RELEASE: "Covered by a contract: release against it (not automated yet)",
}


def column(case: Case) -> str:
    if case.state == CaseState.INTAKE_DONE and case.decision.action == NextAction.DO_NOT_SOURCE:
        return "done"
    return _POSITION[case.state][0]


def status(case: Case, today: date, busy: bool = False) -> tuple[str, bool]:
    """(the situation in words, needs attention). Attention = stuck or something to review."""
    state, rfq = case.state, case.current_rfq
    if state == CaseState.INTAKE_DONE:
        action = case.decision.action
        if action == NextAction.DO_NOT_SOURCE:
            return "Cancelled: nothing to buy", False
        if action in _STOPPED_INTAKE:
            return _STOPPED_INTAKE[action], True
        return (
            ("The agent is starting the RFQ", False)
            if busy
            else ("Waiting for the agent to draft the RFQ", True)
        )
    if state == CaseState.RFQ_DRAFTING:
        return (
            ("The agent is drafting the RFQ", False)
            if busy
            else ("The agent stopped before finishing the RFQ", True)
        )
    if state == CaseState.RFQ_PENDING_APPROVAL:
        return f"RFQ ready for {len(rfq.supplier_ids)} suppliers: needs your approval", False
    if state == CaseState.RFQ_APPROVED:
        return "Sending the RFQ", False
    if state in (CaseState.RFQ_SENT, CaseState.RECEIVING_QUOTES):
        received, invited = quotes_progress(case)
        return (
            f"Waiting for suppliers: {received} of {invited} replied · "
            f"{deadline_text(rfq.response_deadline, today)}"
        ), False
    if state == CaseState.QUOTES_CLOSED:
        return "Comparing the quotes", False
    if state == CaseState.QUOTES_INSUFFICIENT:
        return "Reception closed without valid quotes: review the case", True
    if state == CaseState.COMPARISON_READY:
        ranked = [r for r in case.comparison.rows if r.rank == 1] if case.comparison else []
        best = f" · best: {ranked[0].supplier_name}" if ranked else ""
        return f"Comparison ready: choose a supplier{best}", False
    if state == CaseState.SUPPLIER_SELECTED:
        return "Drafting the purchase order", False
    if state == CaseState.PO_PENDING_APPROVAL:
        po = case.current_po
        return (
            f"PO to {po.supplier_name} for {po.total:,.2f} {po.currency}: needs your approval",
            False,
        )
    if state == CaseState.PO_APPROVED:
        return "Sending the purchase order", False
    if state == CaseState.PO_SENT:
        po = case.current_po
        return f"PO sent to {po.supplier_name} ({po.total:,.2f} {po.currency})", False
    who = (case.approval if state == CaseState.RFQ_REJECTED else case.po_approval).decided_by
    return f"{'RFQ' if state == CaseState.RFQ_REJECTED else 'PO'} rejected by {who}", False


def quotes_progress(case: Case) -> tuple[int, int]:
    rfq = case.current_rfq
    if rfq is None:
        return 0, 0
    replied = {q.supplier_id for q in case.current_quotes()} & set(rfq.supplier_ids)
    return len(replied), len(rfq.supplier_ids)


def deadline_text(deadline: date, today: date) -> str:
    days = (deadline - today).days
    if days < 0:
        return "deadline passed"
    if days == 0:
        return "closes today"
    return "closes tomorrow" if days == 1 else f"closes in {days} days"


def open_follow_ups(case: Case) -> int:
    """Follow-ups the buyer must review (corrections after the RFQ was sent, unclear ones)."""
    return sum(f.status == FollowUpStatus.NEEDS_BUYER for f in case.follow_ups)


def card(case: Case, today: date, busy_label: str | None = None) -> dict[str, Any]:
    request = case.purchase_request
    items = request.items
    title = items[0].description if items else "(no items)"
    if len(items) > 1:
        title += f" + {len(items) - 1} more"
    text, attention = status(case, today, busy=busy_label is not None)
    action = ACTIONS.get(case.state)
    questions = case.current_questions
    if (
        case.decision.action == NextAction.CLARIFY
        and case.state == CaseState.INTAKE_DONE
        and questions
    ):
        if questions.status == "DRAFT":  # Phase 16: the buyer approves the questions
            text, attention = "Missing information: questions ready for your approval", False
            action = ("send_questions", "Send questions to the requester")
        elif questions.status == "SENT":
            text, attention = f"Questions sent to {questions.to}: waiting for the answer", False
    received, invited = quotes_progress(case)
    rfq = case.current_rfq
    return {
        "case_id": case.case_id,
        "title": title,
        "title_main": items[0].description if items else "(no items)",
        "more_items": max(len(items) - 1, 0),
        "requester": request.requester or request.department or "",
        "column": column(case),
        "state": str(case.state),
        "status": text,
        "attention": attention or open_follow_ups(case) > 0,
        "follow_ups_to_review": open_follow_ups(case),
        "action": action[0] if action else None,
        "action_label": action[1] if action else None,
        "busy": busy_label is not None,
        "busy_label": busy_label,
        "quotes": {"received": received, "invited": invited} if invited else None,
        "security_flags": len(request.security_flags),
        "created_at": case.created_at.isoformat(),
        "deadline": rfq.response_deadline.isoformat() if rfq else None,
        "figures": figures(case, action[0] if action else None),
    }


def figures(case: Case, action: str | None) -> dict[str, Any]:
    """The numbers the buyer's decision needs, for the Cases home (UI-02). Empty otherwise."""
    rfq, po = case.current_rfq, case.current_po
    if action == "send_questions":
        questions = case.current_questions
        return {
            "missing": len(questions.needed) if questions else 0,
            "items": len(case.purchase_request.items),
        }
    if action == "approve_rfq" and rfq:
        return {"suppliers": len(rfq.supplier_ids), "answer_by": rfq.response_deadline.isoformat()}
    if action == "choose_supplier" and case.comparison:
        best = next((r for r in case.comparison.rows if r.rank == 1), None)
        return {
            "best_supplier": best.supplier_name if best else None,
            "best_total": best.total if best else None,
            "currency": (best.currency if best else None) or case.comparison.currency,
            "comparable": sum(r.rank is not None for r in case.comparison.rows),
        }
    if action == "approve_po" and po:
        return {
            "supplier": po.supplier_name,
            "total": po.total,
            "currency": po.currency,
            "warnings": len(po.warnings),
        }
    return {}


def steps(case: Case, busy: bool = False) -> list[dict[str, str]]:
    """Progress: done / current / pending / stopped (rejected, cancelled, stuck)."""
    if case.state == CaseState.INTAKE_DONE and case.decision.action != NextAction.RFQ:
        current, stopped = 0, True  # the flow stops after reading the request
    else:
        current = _POSITION[case.state][1]
        stopped = case.state in (
            CaseState.RFQ_REJECTED,
            CaseState.PO_REJECTED,
            CaseState.QUOTES_INSUFFICIENT,
        )
    result = []
    for index, (key, label) in enumerate(STEPS):
        if index < current:
            state = "done"
        elif index == current:
            state = "stopped" if stopped else ("working" if busy else "current")
        else:
            state = "pending"
        result.append({"key": key, "label": label, "status": state})
    return result


_EVENTS = {
    "case_created": "New request",
    "case_deleted": "Case deleted",
    "rfq_drafting_started": "Agent started the RFQ",
    "suppliers_searched": "Agent searched suppliers",
    "rfq_drafted": "Agent drafted the RFQ",
    "rfq_submitted": "RFQ submitted for approval",
    "rfq_awaiting_buyer_approval": "RFQ waiting for your approval",
    "rfq_edited": "RFQ edited",
    "rfq_approved": "RFQ approved",
    "rfq_rejected": "RFQ rejected",
    "rfq_sent": "RFQ sent to suppliers",
    "agent_failed": "Agent stopped with an error",
    "quote_received": "Quote received",
    "quote_rejected": "Email rejected",
    "reception_closed": "Quote reception closed",
    "reception_insufficient": "Reception closed: too few quotes",
    "comparison_ready": "Comparison ready",
    "supplier_selected": "Supplier chosen",
    "po_drafted": "Purchase order drafted",
    "po_edited": "Purchase order edited",
    "po_approved": "Purchase order approved",
    "po_rejected": "Purchase order rejected",
    "po_sent": "Purchase order sent",
    "follow_up_applied": "Correction applied",
    "follow_up_needs_buyer": "Follow-up needs your review",
    "follow_up_recorded": "Follow-up recorded",
    "email_blocked": "Email blocked",
    "email_failed": "Email failed",
    "job_failed": "Background work failed",
    "rfq_changes_requested": "You asked for changes to the RFQ",
    "po_changes_requested": "You asked for changes to the PO",
    "supplier_choice_reopened": "Back to the comparison",
    "request_corrected": "Request corrected",
    "suppliers_invited": "More suppliers invited",
    "reception_reopened": "Quote reception reopened",
    "questions_drafted": "Questions for the requester drafted",
    "questions_sent": "Questions sent to the requester",
    "questions_answered": "The requester answered",
    "answer_rejected": "Answer from another sender ignored",
    "questions_draft_failed": "Could not draft the questions",
}


_DECISIONS = {
    "rfq_approved", "rfq_rejected", "rfq_changes_requested", "supplier_selected",
    "supplier_choice_reopened", "po_approved", "po_rejected", "po_changes_requested",
    "questions_sent", "suppliers_invited", "request_corrected",
}  # fmt: skip
_FROM_SUPPLIER = {"quote_received", "quote_rejected"}
_FROM_REQUESTER = {"questions_answered", "answer_rejected"}


def who(event: AuditEvent) -> str:
    """agent / member / supplier / requester: who acted, as the buyer thinks of it."""
    if event.event in _FROM_SUPPLIER:
        return "supplier"
    if event.event in _FROM_REQUESTER or event.event.startswith("follow_up"):
        return "requester"
    if event.actor in ("agent", "system") or event.event not in _DECISIONS:
        return "agent"
    return "member"


def describe(event: AuditEvent) -> dict[str, Any]:
    """One activity line: when, case, who, what (in words) and a short detail."""
    details = event.details
    detail = ""
    if event.event == "quote_received":
        how = {"FORWARDED": "forwarded by", "ENTERED": "added by"}.get(details.get("source", ""))
        detail = details.get("supplier_id", "")
        if how and details.get("added_by"):
            detail += f" · {how} {details['added_by']}"
    elif event.event == "supplier_selected":
        detail = details.get("supplier_id", "")
    elif event.event.startswith("follow_up"):
        detail = details.get("summary", "")
    elif event.event in ("rfq_changes_requested", "po_changes_requested"):
        detail = f"“{details.get('comment', '')}”"
    elif event.event == "suppliers_invited":
        detail = ", ".join(details.get("suppliers", []))
    elif event.event in ("job_failed", "agent_failed", "email_failed", "email_blocked"):
        detail = details.get("error") or details.get("reason") or ""
    elif event.event == "po_drafted" and "total" in details:
        detail = f"{details['total']:,.2f} {details.get('currency', '')}"
    problem = event.event in (
        "job_failed",
        "agent_failed",
        "email_failed",
        "email_blocked",
        "quote_rejected",
        "follow_up_needs_buyer",
    )
    return {
        "at": event.at.isoformat(),
        "case_id": event.case_id,
        "actor": event.actor,
        "text": _EVENTS.get(event.event, event.event.replace("_", " ").capitalize()),
        "detail": str(detail)[:160],
        "problem": problem,
        "who": who(event),
        "decision": event.event in _DECISIONS,
    }


def is_today(timestamp: str, now: datetime) -> bool:
    try:
        return datetime.fromisoformat(timestamp).date() == now.date()
    except ValueError:
        return False
