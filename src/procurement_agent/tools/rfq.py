"""RFQ tools (Phase 2). State checks and RFQ content are code; the LLM only picks
suppliers (from what it searched) and writes the message text."""

from datetime import date, timedelta
from pathlib import Path

from procurement_agent.config import BuyerConfig
from procurement_agent.models import NextAction, Supplier, SupplierCategory
from procurement_agent.models.request import Incoterm
from procurement_agent.models.rfq import ApprovalDecision, AuditEvent, Case, CaseState, Rfq
from procurement_agent.store import CaseStore
from procurement_agent.tools.suppliers import SupplierSearchResult, load_suppliers, search_suppliers


class RfqError(ValueError):
    """An RFQ action is not allowed (wrong state, invalid input, missing approval)."""


def require_state(case: Case, *allowed: CaseState) -> None:
    if case.state not in allowed:
        names = ", ".join(allowed)
        raise RfqError(f"Case {case.case_id} is {case.state}; this action needs {names}")


def start_rfq_drafting(case: Case, store: CaseStore, config: BuyerConfig) -> Case:
    """INTAKE_DONE → RFQ_DRAFTING. Only for requests whose next action is RFQ."""
    require_state(case, CaseState.INTAKE_DONE)
    if case.decision.action != NextAction.RFQ:
        raise RfqError(f"Case {case.case_id} action is {case.decision.action}, not RFQ")
    if config.site_country(case.purchase_request.delivery_site) is None:
        raise RfqError(
            f"Unknown delivery site {case.purchase_request.delivery_site!r}: "
            "add it to config/buyer.json before drafting"
        )
    case.state = CaseState.RFQ_DRAFTING
    save_with_audit(case, store, "system", "rfq_drafting_started")
    return case


def search_suppliers_for_case(
    case: Case,
    category: SupplierCategory,
    store: CaseStore,
    config: BuyerConfig,
    today: date,
    actor: str = "agent",
) -> SupplierSearchResult:
    """Agent tool `search_suppliers`. Country and date come from the case, not the LLM."""
    require_state(case, CaseState.RFQ_DRAFTING)
    request = case.purchase_request
    country = config.site_country(request.delivery_site)
    result = search_suppliers(category, country, request.required_by, today)
    found = [s.id for s in result.suppliers]
    case.searched_supplier_ids = sorted(set(case.searched_supplier_ids) | set(found))
    save_with_audit(case, store, actor, "suppliers_searched", category=category.value, found=found)
    return result


def draft_rfq(
    case: Case,
    supplier_ids: list[str],
    message_body: str,
    store: CaseStore,
    config: BuyerConfig,
    today: date,
    actor: str = "agent",
) -> Rfq:
    """Agent tool `draft_rfq`. Builds the RFQ from the request + config. Re-drafting replaces it."""
    require_state(case, CaseState.RFQ_DRAFTING)
    not_searched = [s for s in supplier_ids if s not in case.searched_supplier_ids]
    if not_searched:
        raise RfqError(f"Suppliers not returned by search_suppliers: {not_searched}")
    check_supplier_selection(supplier_ids, config)

    request = case.purchase_request
    country = config.site_country(request.delivery_site)
    rfq = Rfq(
        rfq_id=f"RFQ-{case.case_id}",
        case_id=case.case_id,
        supplier_ids=supplier_ids,
        items=request.items,
        required_by=request.required_by,
        delivery_site=request.delivery_site,
        incoterm=Incoterm(rule=config.default_incoterm_rule, named_place=request.delivery_site),
        currency=config.currency_by_country[country],
        response_deadline=today + timedelta(days=config.rfq_response_days),
        message_body=message_body,
        author=actor,
    )
    case.rfq_versions = [rfq]  # while drafting, only the agent's latest draft counts
    save_with_audit(
        case, store, actor, "rfq_drafted", supplier_ids=supplier_ids, hash=rfq.content_hash()
    )
    return rfq


def submit_rfq_for_approval(case: Case, store: CaseStore, actor: str = "agent") -> Case:
    """Agent tool `submit_rfq_for_approval`. RFQ_DRAFTING → RFQ_PENDING_APPROVAL."""
    require_state(case, CaseState.RFQ_DRAFTING)
    if case.current_rfq is None:
        raise RfqError("Nothing to submit: call draft_rfq first")
    case.state = CaseState.RFQ_PENDING_APPROVAL
    save_with_audit(case, store, actor, "rfq_submitted", hash=case.current_rfq.content_hash())
    return case


def send_rfq(case: Case, store: CaseStore) -> list[Path]:
    """Simulated send, called by code after approval. Never an agent tool.

    Refuses unless the case is approved and the RFQ is exactly the content that was approved.
    """
    require_state(case, CaseState.RFQ_APPROVED)
    rfq = case.current_rfq
    if case.approval is None or case.approval.decision != ApprovalDecision.APPROVED:
        raise RfqError("No approval recorded: nothing is sent")
    if rfq is None or rfq.content_hash() != case.approval.content_hash:
        raise RfqError("RFQ content changed after approval: nothing is sent")

    suppliers = {s.id: s for s in load_suppliers()}
    folder = store.outbox_dir / rfq.rfq_id
    folder.mkdir(parents=True, exist_ok=True)
    paths = []
    for supplier_id in rfq.supplier_ids:
        path = folder / f"{supplier_id}.txt"
        path.write_text(render_rfq_message(rfq, suppliers[supplier_id]), encoding="utf-8")
        paths.append(path)
    case.state = CaseState.RFQ_SENT
    save_with_audit(
        case, store, "system", "rfq_sent", hash=rfq.content_hash(), files=[str(p) for p in paths]
    )
    return paths


def render_rfq_message(rfq: Rfq, supplier: Supplier) -> str:
    """The message a supplier receives: the agent's text + the exact RFQ data from code."""
    lines = [
        f"To: {supplier.email}",
        f"Subject: Request for Quotation {rfq.rfq_id}",
        "",
        f"Dear {supplier.name},",
        "",
        rfq.message_body,
        "",
        "--- RFQ details ---",
        f"RFQ: {rfq.rfq_id}",
    ]
    for index, item in enumerate(rfq.items, start=1):
        quantity = f"{item.quantity:g}" if item.quantity is not None else "?"
        lines.append(f"{index}. {quantity} {item.unit} {item.description}")
        if item.specifications:
            lines.append(f"   Specifications: {item.specifications}")
    lines += [
        f"Delivery: {rfq.incoterm.rule} {rfq.incoterm.named_place}",
        f"Required by: {rfq.required_by or 'to be agreed'}",
        f"Currency: {rfq.currency}",
        f"Please reply by: {rfq.response_deadline}",
    ]
    return "\n".join(lines) + "\n"


def check_supplier_selection(supplier_ids: list[str], config: BuyerConfig) -> None:
    """Shared by the agent's draft and the human's edit: unique, known, active, within limits."""
    if len(set(supplier_ids)) != len(supplier_ids):
        raise RfqError(f"Duplicate suppliers: {supplier_ids}")
    low, high = config.min_suppliers_per_rfq, config.max_suppliers_per_rfq
    if not low <= len(supplier_ids) <= high:
        raise RfqError(f"An RFQ needs between {low} and {high} suppliers, got {len(supplier_ids)}")
    suppliers = {s.id: s for s in load_suppliers()}
    unknown = [s for s in supplier_ids if s not in suppliers]
    inactive = [s for s in supplier_ids if s in suppliers and not suppliers[s].active]
    if unknown or inactive:
        raise RfqError(f"Unknown suppliers: {unknown}; inactive suppliers: {inactive}")


def save_with_audit(case: Case, store: CaseStore, actor: str, event: str, **details) -> None:
    """Persist the case and append one audit event (every state change goes through here)."""
    store.save(case)
    store.append_audit(AuditEvent(case_id=case.case_id, actor=actor, event=event, details=details))
