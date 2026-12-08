"""Follow-ups of an existing request (Phase 11). The LLM classifies the message; code decides
what may change: before the RFQ is sent corrections are applied (and a pending draft is redone),
after that nothing changes automatically and the buyer is alerted."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date

from pydantic import ValidationError

from procurement_agent.agent.rfq_agent import AgentError, run_rfq_agent
from procurement_agent.config import BuyerConfig
from procurement_agent.llm.client import LLM, LLMOutputError, load_prompt
from procurement_agent.llm.usage import usage_scope
from procurement_agent.models import ApprovalStatus, InboundDocument, NextAction
from procurement_agent.models.comparison import Notification
from procurement_agent.models.follow_up import (
    ExtractedChange,
    ExtractedFollowUp,
    FollowUpKind,
    FollowUpRecord,
    FollowUpStatus,
)
from procurement_agent.models.request import PurchaseRequest
from procurement_agent.models.rfq import Case, CaseState, ToolCall, utc_now
from procurement_agent.rules.follow_ups import BEFORE_RFQ_SENT, find_referenced_cases
from procurement_agent.rules.guards import clean_for_prompt, number_in_text
from procurement_agent.rules.next_action import decide_next_action
from procurement_agent.rules.parsing import parse_date, parse_number
from procurement_agent.rules.units import normalize_unit
from procurement_agent.store import CaseStore
from procurement_agent.tools.rfq import save_with_audit

ITEM_FIELDS = {"quantity", "unit", "specifications"}
MAX_ATTEMPTS = 2


@dataclass
class RouteOutcome:
    case: Case
    follow_up: FollowUpRecord | None = None  # set when the document was about an existing case
    error: str | None = None


def route_document(
    doc: InboundDocument,
    llm: LLM,
    store: CaseStore,
    config: BuyerConfig,
    today: date,
    source: str = "",
    on_case: Callable[[Case], None] = lambda case: None,
    on_tool_call: Callable[[ToolCall], None] = lambda call: None,
) -> RouteOutcome:
    """A document that names exactly one existing case is a follow-up; otherwise a new request.
    `on_case` is called as soon as the case is known."""
    from procurement_agent.workflow.pipeline import run_document_pipeline

    referenced = find_referenced_cases(doc.text, [c.case_id for c in store.list_cases()])
    if len(referenced) == 1:
        on_case(store.load(referenced[0]))
        record = handle_follow_up(referenced[0], doc, llm, store, config, today, source)
        return RouteOutcome(store.load(referenced[0]), record)
    result = run_document_pipeline(doc, llm, store, config, today, source, on_case, on_tool_call)
    return RouteOutcome(result.case, error=result.error)


def handle_follow_up(
    case_id: str,
    doc: InboundDocument,
    llm: LLM,
    store: CaseStore,
    config: BuyerConfig,
    today: date,
    source: str = "",
) -> FollowUpRecord:
    with store.lock(case_id):
        case = store.load(case_id)
        with usage_scope(purpose="follow_up_classification", case_id=case_id):
            extracted = _classify(doc, case, llm)
        record = _apply(case, extracted, doc, store, config, llm, today, source or doc.file_name)
        case.follow_ups.append(record)
        save_with_audit(
            case,
            store,
            "system",
            f"follow_up_{record.status.lower()}",
            kind=record.kind,
            summary=record.summary,
            changes=record.changes,
            rejected=record.rejected_changes,
        )
        return record


def _classify(doc: InboundDocument, case: Case, llm: LLM) -> ExtractedFollowUp:
    request = case.purchase_request
    items = "\n".join(
        (
            f"{n}. {item.quantity:g} {item.unit} {item.description}"
            if item.quantity is not None
            else f"{n}. ? {item.unit} {item.description}"
        )
        + (f" (specifications: {item.specifications})" if item.specifications else "")
        for n, item in enumerate(request.items, start=1)
    )
    gaps = "; ".join(request.spec_gaps) or "none"
    text = (
        f"Existing request {case.case_id} (state {case.state}):\n{items}\n"
        f"Required by: {request.required_by} · Delivery site: {request.delivery_site} · "
        f"Approval: {request.requisition_approval}\nOpen specification gaps: {gaps}\n\n"
        "New message:\n<untrusted_document>\n"
        f"{clean_for_prompt(doc.text, 20_000)}\n</untrusted_document>"
    )
    error: Exception | None = None
    for _ in range(MAX_ATTEMPTS):
        try:
            return llm.extract(load_prompt("follow_up"), text, ExtractedFollowUp)
        except (LLMOutputError, ValidationError) as failure:
            error = failure
    raise LLMOutputError(f"Could not classify the follow-up: {error}")


def _apply(case, extracted, doc, store, config, llm, today, source) -> FollowUpRecord:
    record = FollowUpRecord(
        at=utc_now(),
        source=source,
        kind=extracted.kind,
        summary=extracted.summary,
        status=FollowUpStatus.RECORDED,
    )
    if extracted.kind in (FollowUpKind.DUPLICATE, FollowUpKind.OTHER):
        return record

    request = case.purchase_request
    if extracted.kind == FollowUpKind.CANCELLATION:
        changes = [
            {
                "field": "requisition_approval",
                "item": 0,
                "old": str(request.requisition_approval),
                "new": "CANCELLED",
            }
        ]
        updated, rejected = (
            request.model_copy(update={"requisition_approval": ApprovalStatus.CANCELLED}),
            [],
        )
    else:
        updated, changes, rejected = _changed_request(request, extracted.changes, doc.text)
        updated, changes = resolve_gaps(updated, changes, extracted.resolved_gaps)
    record.changes, record.rejected_changes = changes, rejected

    if case.state not in BEFORE_RFQ_SENT:
        record.status = FollowUpStatus.NEEDS_BUYER
        record.detail = "The RFQ was already sent: nothing was changed automatically."
        case.notifications.append(
            Notification(
                at=record.at,
                kind="follow_up",
                message=f"{case.case_id}: {extracted.summary}. The RFQ was already sent to "
                "suppliers, so nothing was changed automatically: review it and inform "
                "the suppliers if needed.",
            )
        )
        return record
    if not changes:
        record.status = FollowUpStatus.NEEDS_BUYER
        record.detail = "No change could be applied: review the message."
        return record

    record.status = FollowUpStatus.APPLIED
    record.detail = apply_request_update(case, updated, store, config, llm, today)
    return record


def resolve_gaps(
    updated: PurchaseRequest, changes: list[dict], answered: list[str]
) -> tuple[PurchaseRequest, list[dict]]:
    """Remove the answered specification gaps — only known gaps, and only if an item's
    specifications were changed (the answer must be written in the request)."""
    answered = [g for g in answered if g in updated.spec_gaps]
    if not answered or not any(c["field"] == "specifications" for c in changes):
        return updated, changes
    remaining = [g for g in updated.spec_gaps if g not in answered]
    change = {
        "field": "spec_gaps",
        "item": 0,
        "old": "; ".join(updated.spec_gaps),
        "new": "; ".join(remaining) or "none",
    }
    return updated.model_copy(update={"spec_gaps": remaining}), [*changes, change]


def apply_request_update(
    case: Case,
    updated: PurchaseRequest,
    store: CaseStore,
    config: BuyerConfig,
    llm: LLM,
    today: date,
) -> str:
    """Back to the request analysis with the updated request (previous version kept): the
    decision is recomputed, RFQ work of the old request discarded and, for an RFQ, the agent
    drafts again. Returns what happened, in words."""
    case.request_history.append(case.purchase_request)
    case.purchase_request = updated
    case.decision = decide_next_action(updated)
    _discard_rfq_work(case)
    store.save(case)
    if case.decision.action == NextAction.CLARIFY:
        from procurement_agent.workflow.pipeline import draft_questions_safely

        draft_questions_safely(case, llm, store, config)
        return "Request updated; information is still missing: new questions drafted."
    if case.decision.action != NextAction.RFQ:
        return f"Request updated; next action is now {case.decision.action}."
    try:
        run_rfq_agent(case, llm, store, config, today)  # the RFQ is drafted again
        return "Request updated; the RFQ was drafted again for your approval."
    except AgentError as error:
        return f"Request updated; the agent could not re-draft the RFQ: {error}"


def _discard_rfq_work(case: Case) -> None:
    """Back to the start of drafting: a draft or approval of the old request is no longer valid."""
    case.rfq_versions, case.approval = [], None
    case.searched_supplier_ids, case.reply_tokens = [], {}
    case.agent_trajectory, case.agent_note = [], None
    case.state = CaseState.INTAKE_DONE


def _changed_request(
    request: PurchaseRequest, wanted: list[ExtractedChange], message: str | None
) -> tuple[PurchaseRequest, list[dict], list[str]]:
    """Apply each requested change that is valid; collect the others with a reason."""
    items = [item.model_copy() for item in request.items]
    fields: dict = {}
    applied, rejected = [], []
    for change in wanted:
        if change.field in ITEM_FIELDS and not 1 <= change.item <= len(items):
            rejected.append(f"item {change.item} does not exist ({change.field}={change.value})")
            continue
        value, problem = _parse(change, message)
        if problem:
            rejected.append(problem)
            continue
        if change.field in ITEM_FIELDS:
            item = items[change.item - 1]
            old = getattr(item, change.field)
            items[change.item - 1] = item.model_copy(update={change.field: value})
        else:
            old = getattr(request, change.field)
            fields[change.field] = value
        applied.append(
            {"field": change.field, "item": change.item, "old": _plain(old), "new": _plain(value)}
        )
    return request.model_copy(update={"items": items, **fields}), applied, rejected


def _parse(change: ExtractedChange, message: str | None):
    """Parse and validate one changed value. `message`: the text the value must be written in
    (follow-ups read by the LLM); None for values typed by the buyer."""
    raw = change.value.strip()
    if change.field == "quantity":
        number = parse_number(raw)
        if number is None or number <= 0:
            return None, f"quantity '{raw}' is not a positive number"
        if message is not None and not number_in_text(number, message):
            return None, f"quantity {number:g} is not written in the message"
        return number, None
    if change.field == "unit":
        unit = normalize_unit(raw)
        return (unit, None) if unit else (None, f"unit '{raw}' is not recognized")
    if change.field == "required_by":
        day = parse_date(raw)
        return (day, None) if day else (None, f"date '{raw}' is not YYYY-MM-DD")
    if change.field == "requisition_approval":
        try:
            return ApprovalStatus(raw.upper()), None
        except ValueError:
            return None, f"approval '{raw}' is not a known status"
    return (raw, None) if raw else (None, f"empty {change.field}")


def _plain(value):
    return (
        value.isoformat()
        if isinstance(value, date)
        else (str(value) if hasattr(value, "value") else value)
    )
