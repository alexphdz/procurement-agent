"""What the user can do next with a case. Shared by the CLI and the sandbox UI."""

from procurement_agent.models import NextAction
from procurement_agent.models.rfq import Case, CaseState

# What the user can do next, per state (and per intake action for INTAKE_DONE).
NEXT_STEP_BY_ACTION = {
    NextAction.RFQ: "procure draft-rfq {id}   (the agent searches suppliers and drafts the RFQ)",
    NextAction.CLARIFY: "Ask the requester for the items listed above (sending is in the backlog).",
    NextAction.HOLD_FOR_APPROVAL: "Wait for internal approval of the request; nothing to send.",
    NextAction.CONTRACT_RELEASE: "Release against the contract (backlog); no RFQ needed.",
    NextAction.DO_NOT_SOURCE: "Nothing to do: the request is cancelled.",
}
NEXT_STEP_BY_STATE = {
    CaseState.RFQ_DRAFTING: "The agent stopped without submitting (see agent steps). Re-run it.",
    CaseState.RFQ_PENDING_APPROVAL: "Your turn: procure approve {id} --by NAME  (or reject)",
    CaseState.RFQ_APPROVED: "Approved but not sent (sending failed?): procure show {id}",
    CaseState.RFQ_REJECTED: "Closed (rejected).",
    CaseState.RFQ_SENT: "Waiting for supplier quotes. See: procure outbox {id}",
    CaseState.RECEIVING_QUOTES: "Receiving quotes: procure quotes {id}",
    CaseState.QUOTES_CLOSED: "Reception closed: the comparison is being prepared.",
    CaseState.COMPARISON_READY: "Your turn: procure select {id} SUPPLIER --by NAME",
    CaseState.SUPPLIER_SELECTED: "Supplier chosen: the purchase order is being drafted.",
    CaseState.PO_PENDING_APPROVAL: "Your turn: procure approve-po {id} --by NAME  (or reject-po)",
    CaseState.PO_APPROVED: "PO approved but not sent (sending failed?): procure po {id}",
    CaseState.PO_REJECTED: "Closed: the purchase order was rejected.",
    CaseState.PO_SENT: "Done: the purchase order was sent to the supplier.",
    CaseState.QUOTES_INSUFFICIENT: "Deadline passed with too few valid quotes: buyer decides.",
}


def next_step(case: Case) -> str:
    template = (
        NEXT_STEP_BY_ACTION[case.decision.action]
        if case.state == CaseState.INTAKE_DONE
        else NEXT_STEP_BY_STATE[case.state]
    )
    return template.format(id=case.case_id)
