"""The buyer corrects the purchase request before the RFQ is sent (Phase 15), whatever channel
it came from: by editing the data (validated by code, no LLM) or with a corrected document
(read as a follow-up of this case). The case goes back to the request analysis."""

from datetime import date

from pydantic import BaseModel

from procurement_agent.config import BuyerConfig
from procurement_agent.llm.client import LLM
from procurement_agent.models import InboundDocument
from procurement_agent.models.follow_up import (
    ExtractedChange,
    FollowUpKind,
    FollowUpRecord,
    FollowUpStatus,
)
from procurement_agent.models.rfq import Case, utc_now
from procurement_agent.rules.follow_ups import BEFORE_RFQ_SENT
from procurement_agent.store import CaseStore
from procurement_agent.tools.rfq import RfqError, save_with_audit
from procurement_agent.workflow.approvals import named_person
from procurement_agent.workflow.follow_ups import (
    _changed_request,
    apply_request_update,
    handle_follow_up,
    resolve_gaps,
)


class ItemEdit(BaseModel):
    item: int  # 1-based
    quantity: str | None = None
    unit: str | None = None
    specifications: str | None = None


class RequestEdit(BaseModel):
    items: list[ItemEdit] = []
    required_by: str | None = None  # YYYY-MM-DD
    delivery_site: str | None = None
    requisition_approval: str | None = None  # APPROVED / PENDING / CANCELLED
    approval_note: str | None = None  # evidence, required to mark APPROVED
    resolved_gaps: list[str] = []  # open specification gaps answered in the specifications


def _correctable(case: Case) -> None:
    if case.state not in BEFORE_RFQ_SENT:
        raise RfqError(
            f"The RFQ was already sent ({case.state}): the request can no longer be corrected "
            "here; suppliers would need an RFQ amendment."
        )


def check_correction(case: Case, edit: RequestEdit):
    """Validate an edit without applying it: (updated request, changes, approval note).
    Raises RfqError with the reason (used before starting the background work)."""
    _correctable(case)
    wanted = [
        ExtractedChange(field=name, item=item.item, value=value.strip())
        for item in edit.items
        for name in ("quantity", "unit", "specifications")
        if (value := getattr(item, name)) and value.strip()
    ] + [
        ExtractedChange(field=name, item=0, value=value.strip())
        for name in ("required_by", "delivery_site", "requisition_approval")
        if (value := getattr(edit, name)) and value.strip()
    ]
    if not wanted:
        raise RfqError("Nothing to change")
    unknown = [g for g in edit.resolved_gaps if g not in case.purchase_request.spec_gaps]
    if unknown:
        raise RfqError(f"Not an open specification gap: {', '.join(unknown)}")
    if edit.resolved_gaps and not any(c.field == "specifications" for c in wanted):
        raise RfqError("Write the answer in the item specifications to mark a gap as answered")
    note = (edit.approval_note or "").strip()
    if note and (edit.requisition_approval or "").strip().upper() != "APPROVED":
        raise RfqError("An approval note goes with marking the requisition APPROVED")
    if (edit.requisition_approval or "").strip().upper() == "APPROVED" and not note:
        raise RfqError(
            "Marking the requisition APPROVED needs a note with the evidence "
            "(who approved it and how)"
        )
    updated, changes, rejected = _changed_request(case.purchase_request, wanted, None)
    if rejected:
        raise RfqError("; ".join(rejected))
    updated, changes = resolve_gaps(updated, changes, edit.resolved_gaps)
    return updated, changes, note


def correct_request(
    case: Case,
    edit: RequestEdit,
    by: str,
    llm: LLM,
    store: CaseStore,
    config: BuyerConfig,
    today: date,
) -> Case:
    with store.lock(case.case_id):
        case = store.load(case.case_id)
        by = named_person(by)
        updated, changes, note = check_correction(case, edit)
        summary = "; ".join(_describe(change) for change in changes)
        record = FollowUpRecord(
            at=utc_now(),
            source=f"Correction by {by}",
            kind=FollowUpKind.CORRECTION,
            summary=summary,
            changes=changes,
            status=FollowUpStatus.APPLIED,
        )
        save_with_audit(
            case, store, by, "request_corrected", changes=changes, approval_note=note or None
        )
        detail = apply_request_update(case, updated, store, config, llm, today)
        record.detail = detail + (f" Approval evidence: {note}" if note else "")
        case.follow_ups.append(record)
        store.save(case)
        return case


def correct_request_from_document(
    case: Case,
    doc: InboundDocument,
    by: str,
    llm: LLM,
    store: CaseStore,
    config: BuyerConfig,
    today: date,
) -> FollowUpRecord:
    """A corrected document, read as a follow-up of THIS case (no case ID needed in it)."""
    _correctable(case)
    by = named_person(by)
    return handle_follow_up(
        case.case_id, doc, llm, store, config, today, source=f"Correction by {by} ({doc.file_name})"
    )


def _describe(change: dict) -> str:
    where = f" (item {change['item']})" if change["item"] else ""
    return f"{change['field']}{where}: {change['old']} → {change['new']}"
