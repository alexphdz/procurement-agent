"""Intake step: inbound file → stored Case (state INTAKE_DONE) + audit event."""

import re
from collections.abc import Callable
from pathlib import Path

from procurement_agent.llm.client import LLM
from procurement_agent.llm.usage import UsageLog, link_scope_to_case, usage_scope
from procurement_agent.models import InboundDocument, PurchaseRequest
from procurement_agent.models.rfq import AuditEvent, Case, utc_now
from procurement_agent.rules.next_action import decide_next_action
from procurement_agent.store import CaseNotFoundError, CaseStore
from procurement_agent.tools.intake import extract_purchase_request, parse_inbound_message


class CaseExistsError(ValueError):
    def __init__(self, case_id: str):
        self.case_id = case_id
        super().__init__(
            f"Case {case_id} already exists (duplicates/follow-ups are not handled yet). "
            f"Delete it first with: procure delete {case_id}"
        )


def intake_file(
    path: Path,
    llm: LLM,
    store: CaseStore,
    case_id: str | None = None,
    replace: bool = False,
    on_step: Callable[[str], None] = lambda step: None,
) -> Case:
    """Parse → extract → decide → store a new case. `replace=True` overwrites an existing case
    with the same ID (used by the sandbox to re-run a request from scratch).
    `on_step` reports progress ("parse", "extract", "decide", "store") to a UI."""
    on_step("parse")
    doc = parse_inbound_message(path)
    return intake_document(doc, llm, store, case_id, replace, on_step, source=str(path))


def intake_document(
    doc: InboundDocument,
    llm: LLM,
    store: CaseStore,
    case_id: str | None = None,
    replace: bool = False,
    on_step: Callable[[str], None] = lambda step: None,
    source: str = "",
) -> Case:
    """Extract → decide → store, from an already-read document (a file or an email)."""
    on_step("extract")
    with usage_scope(purpose="request_extraction") as scope:
        request = extract_purchase_request(doc, llm)
    on_step("decide")
    decision = decide_next_action(request)
    on_step("store")

    case_id = case_id or _case_id_for(request)
    with store.lock(case_id):  # two emails with the same request ID cannot both create it
        return _create_case(doc, request, decision, case_id, replace, store, scope, source)


def _create_case(doc, request, decision, case_id, replace, store, scope, source) -> Case:
    if store.exists(case_id):
        if not replace:
            raise CaseExistsError(case_id)
        delete_case(case_id, store, actor="system")
    case = Case(
        case_id=case_id,
        created_at=utc_now(),
        inbound=doc,
        purchase_request=request,
        decision=decision,
    )
    store.save(case)
    # The extraction ran before the case ID existed: attribute its AI cost to the case now.
    link_scope_to_case(UsageLog(store.root / "usage.jsonl"), scope, case_id)
    store.append_audit(
        AuditEvent(
            case_id=case_id,
            actor="system",
            event="case_created",
            details={
                "file": source,
                "action": decision.action.value,
                "reasons": decision.reasons,
            },
        )
    )
    return case


def delete_case(case_id: str, store: CaseStore, actor: str) -> None:
    """Remove the case file (even one in an older, unreadable format).
    The audit log keeps its history (it is append-only)."""
    if not store.exists(case_id):
        raise CaseNotFoundError(f"Case not found: {case_id}")
    store.delete(case_id)
    store.append_audit(AuditEvent(case_id=case_id, actor=actor, event="case_deleted"))


def _case_id_for(request: PurchaseRequest) -> str:
    if request.request_id:
        safe = re.sub(r"[^A-Za-z0-9._-]+", "-", request.request_id).strip("-.")
        if safe:
            return safe
    return f"CASE-{utc_now():%Y%m%d-%H%M%S}"
