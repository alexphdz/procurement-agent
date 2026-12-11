"""Actions the chat can propose (Phase 17). Code validates them when proposed and again when the
buyer confirms; they run the same workflow functions as the UI. Nothing here approves or sends
on its own: inviting suppliers is confirmed with "Approve and send", like in the case page."""

import uuid
from datetime import date
from typing import Any

from procurement_agent.config import BuyerConfig, EmailMode
from procurement_agent.models import NextAction
from procurement_agent.models.chat import Proposal, ProposalStatus
from procurement_agent.models.rfq import Case, CaseState
from procurement_agent.store import CaseStore
from procurement_agent.tools.rfq import RfqError, require_state
from procurement_agent.tools.suppliers import load_suppliers

ACTIONS = {
    "propose_rfq_changes": "rfq_changes",
    "propose_po_changes": "po_changes",
    "propose_choose_another_supplier": "another_supplier",
    "propose_invite_suppliers": "invite_suppliers",
    "propose_correct_request": "correct_request",
    "propose_draft_questions": "draft_questions",
}


def allowed_actions(case: Case) -> list[str]:
    """The propose_* tools that make sense for the case's current state."""
    from procurement_agent.rules.follow_ups import BEFORE_RFQ_SENT
    from procurement_agent.workflow.invitations import INVITABLE

    allowed = []
    if case.state == CaseState.RFQ_PENDING_APPROVAL:
        allowed.append("propose_rfq_changes")
    if case.state == CaseState.PO_PENDING_APPROVAL:
        allowed += ["propose_po_changes", "propose_choose_another_supplier"]
    if case.state in INVITABLE:
        allowed.append("propose_invite_suppliers")
    if case.state in BEFORE_RFQ_SENT:
        allowed.append("propose_correct_request")
    if case.state == CaseState.INTAKE_DONE and case.decision.action == NextAction.CLARIFY:
        allowed.append("propose_draft_questions")
    return allowed


def _comment(params: dict[str, Any]) -> str:
    comment = str(params.get("comment") or "").strip()
    if not comment:
        raise RfqError("A comment is required: say what to change")
    return comment


def validate(action: str, case: Case, params: dict[str, Any]) -> None:
    """Raise RfqError if the action cannot run on the case now."""
    if action == "rfq_changes":
        require_state(case, CaseState.RFQ_PENDING_APPROVAL)
        _comment(params)
    elif action == "po_changes":
        require_state(case, CaseState.PO_PENDING_APPROVAL)
        _comment(params)
    elif action == "another_supplier":
        require_state(case, CaseState.PO_PENDING_APPROVAL)
    elif action == "invite_suppliers":
        from procurement_agent.workflow.invitations import INVITABLE, _validated

        require_state(case, *INVITABLE)
        _validated(case, list(params.get("supplier_ids") or []))
    elif action == "correct_request":
        from procurement_agent.workflow.corrections import RequestEdit, check_correction

        check_correction(case, RequestEdit.model_validate(params))
    elif action == "draft_questions":
        require_state(case, CaseState.INTAKE_DONE)
        if case.decision.action != NextAction.CLARIFY:
            raise RfqError(f"{case.case_id} is not missing information")
    else:
        raise RfqError(f"Unknown action {action}")


def describe(action: str, case: Case, params: dict[str, Any]) -> str:
    """What will happen, in words (written by code, shown on the card)."""
    cid = case.case_id
    if action == "rfq_changes":
        return (
            f"Redo the RFQ draft of {cid} with your comment: “{params['comment']}”. "
            "You approve the new draft before anything is sent."
        )
    if action == "po_changes":
        return (
            f"Rewrite the PO message of {cid} with your comment: “{params['comment']}”. "
            "Prices and terms stay as quoted. You approve it again."
        )
    if action == "another_supplier":
        return f"Discard the PO draft of {cid} and go back to the comparison to choose again."
    if action == "invite_suppliers":
        names = {s.id: s.name for s in load_suppliers()}
        who = ", ".join(names.get(i, i) for i in params["supplier_ids"])
        return f"Approve and send the same RFQ of {cid} to: {who}. Reception reopens."
    if action == "correct_request":
        parts = [
            f"item {i['item']} "
            + ", ".join(f"{k} → {v}" for k, v in i.items() if k != "item" and v)
            for i in params.get("items") or []
        ]
        parts += [f"{k} → {params[k]}" for k in ("required_by", "delivery_site") if params.get(k)]
        return f"Correct the request of {cid}: {'; '.join(parts)}. The RFQ is drafted again."
    if action == "draft_questions":
        return f"Draft questions for the requester of {cid} (you approve them before sending)."
    return action


def make_proposal(tool: str, case: Case, params: dict[str, Any]) -> Proposal:
    action = ACTIONS[tool]
    validate(action, case, params)
    return Proposal(
        id=uuid.uuid4().hex[:8],
        case_id=case.case_id,
        action=action,
        params=params,
        summary=describe(action, case, params),
    )


def confirm_proposal(
    proposal_id: str, chat, store: CaseStore, decided: dict[str, Any] | None = None
) -> Proposal:
    """The buyer's Confirm (or decision): still valid now? Then it is marked to run.
    `decided`: the buyer's input on a decision card (supplier, reason, email)."""
    from procurement_agent.chat.decisions import check_decision

    proposal = chat.proposal(proposal_id)
    if proposal is None:
        raise RfqError("Unknown proposal")
    if proposal.status != ProposalStatus.PENDING:
        raise RfqError(f"This card is {proposal.status}")
    case = store.load(proposal.case_id)
    if proposal.kind == "decision":
        try:
            check_decision(proposal, case, decided or {})
        except RfqError as error:
            if "changed" in str(error) or "no longer" in str(error):
                chat.set_status(proposal_id, ProposalStatus.EXPIRED, str(error))
            raise
        chat.set_decided(proposal_id, decided or {})
    else:
        validate(proposal.action, case, proposal.params)
    chat.set_status(proposal_id, ProposalStatus.CONFIRMED)
    return proposal


def run_proposal(
    proposal_id: str,
    by: str,
    chat,
    store: CaseStore,
    config: BuyerConfig,
    llm,
    today: date,
) -> None:
    """Run a confirmed proposal (background job) and post the result in the chat."""
    from procurement_agent.chat.decisions import execute_decision
    from procurement_agent.chat.store import RECENT, focus_of
    from procurement_agent.web.views import status

    proposal = chat.proposal(proposal_id)
    focus = focus_of(chat.messages(RECENT), proposal_id)
    try:
        if proposal.kind == "decision":
            execute_decision(proposal, by, store, config, llm)
        else:
            _execute(proposal, by, store, config, llm, today)
    except Exception as error:  # reported to the buyer, never lost
        chat.set_status(proposal_id, ProposalStatus.FAILED, str(error))
        chat.add(
            "system", f"✗ {proposal.case_id}: could not finish — {str(error)[:300]}", focus=focus
        )
        return
    case = store.load(proposal.case_id)
    text, _ = status(case, today)
    chat.set_status(proposal_id, ProposalStatus.DONE, text)
    chat.add("system", f"✓ {proposal.case_id}: {text}", focus=focus)


def _execute(proposal: Proposal, by: str, store, config, llm, today) -> None:
    from procurement_agent.workflow.changes import (
        choose_another_supplier,
        request_po_changes,
        request_rfq_changes,
    )

    case, params = store.load(proposal.case_id), proposal.params
    if proposal.action == "rfq_changes":
        request_rfq_changes(case, params["comment"], by, llm, store, config, today)
    elif proposal.action == "po_changes":
        request_po_changes(case, params["comment"], by, llm, store)
    elif proposal.action == "another_supplier":
        choose_another_supplier(case, by, store)
    elif proposal.action == "invite_suppliers":
        from procurement_agent.workflow.invitations import invite_suppliers

        ids = list(params["supplier_ids"])
        invite_suppliers(case, ids, by, store, config, today)
        if config.email.mode == EmailMode.SIMULATED:  # demo: the new suppliers reply
            from procurement_agent.simulation.suppliers import simulate_replies

            simulate_replies(case.case_id, llm, store, config, supplier_ids=ids)
    elif proposal.action == "correct_request":
        from procurement_agent.workflow.corrections import RequestEdit, correct_request

        correct_request(case, RequestEdit.model_validate(params), by, llm, store, config, today)
    elif proposal.action == "draft_questions":
        from procurement_agent.workflow.questions import draft_questions

        draft_questions(case, llm, store, config)
