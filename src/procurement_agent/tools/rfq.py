"""RFQ tools (Phase 2). State checks and RFQ content are code; the LLM only picks
suppliers (from what it searched) and writes the message text."""

from datetime import date, timedelta
from pathlib import Path

from procurement_agent.config import BuyerConfig, load_buyer_config
from procurement_agent.mail.addresses import (
    buyer_address,
    effective_supplier_email,
    new_reply_token,
    reply_address,
)
from procurement_agent.mail.senders import (
    EmailBlocked,
    EmailSender,
    EmailSendError,
    OutgoingEmail,
    check_allowed,
    deliver,
)
from procurement_agent.models import NextAction, Supplier, SupplierCategory
from procurement_agent.models.request import Incoterm
from procurement_agent.models.rfq import ApprovalDecision, AuditEvent, Case, CaseState, Rfq
from procurement_agent.rules.guards import check_rfq_message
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
) -> SupplierSearchResult:
    """Agent tool `search_suppliers`. Country and date come from the case, not the LLM."""
    require_state(case, CaseState.RFQ_DRAFTING)
    request = case.purchase_request
    country = config.site_country(request.delivery_site)
    result = search_suppliers(category, country, request.required_by, today)
    found = [s.id for s in result.suppliers]
    case.searched_supplier_ids = sorted(set(case.searched_supplier_ids) | set(found))
    save_with_audit(
        case, store, "agent", "suppliers_searched", category=category.value, found=found
    )
    return result


def draft_rfq(
    case: Case,
    supplier_ids: list[str],
    message_body: str,
    store: CaseStore,
    config: BuyerConfig,
    today: date,
) -> Rfq:
    """Agent tool `draft_rfq`. Builds the RFQ from the request + config. Re-drafting replaces it."""
    require_state(case, CaseState.RFQ_DRAFTING)
    problems = check_rfq_message(message_body)
    if problems:
        raise RfqError(
            f"RFQ message rejected: {', '.join(problems)}. Suppliers reply to the address set "
            "by the system; write the message without links, addresses or phone numbers."
        )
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
        author="agent",
    )
    case.rfq_versions = [rfq]  # while drafting, only the agent's latest draft counts
    save_with_audit(
        case, store, "agent", "rfq_drafted", supplier_ids=supplier_ids, hash=rfq.content_hash()
    )
    return rfq


def submit_rfq_for_approval(case: Case, store: CaseStore) -> Case:
    """Agent tool `submit_rfq_for_approval`. RFQ_DRAFTING → RFQ_PENDING_APPROVAL."""
    require_state(case, CaseState.RFQ_DRAFTING)
    if case.current_rfq is None:
        raise RfqError("Nothing to submit: call draft_rfq first")
    case.state = CaseState.RFQ_PENDING_APPROVAL
    save_with_audit(
        case, store, "agent", "rfq_awaiting_buyer_approval", hash=case.current_rfq.content_hash()
    )
    return case


def send_rfq(
    case: Case,
    store: CaseStore,
    config: BuyerConfig | None = None,
    sender: EmailSender | None = None,
    only: list[str] | None = None,
) -> list[Path]:
    """Send the approved RFQ, called by code after approval. Never an agent tool.
    `only`: send just to these suppliers (invited later; the others already have it).

    Refuses unless the case is approved and the RFQ is exactly the content that was approved.
    Each supplier gets its own reply address (token → supplier, stored on the case). In Mailgun
    mode every recipient must be allowed: if one is not, nothing is sent at all.
    """
    require_state(case, CaseState.RFQ_APPROVED)
    rfq = case.current_rfq
    if case.approval is None or case.approval.decision != ApprovalDecision.APPROVED:
        raise RfqError("No approval recorded: nothing is sent")
    if rfq is None or rfq.content_hash() != case.approval.content_hash:
        raise RfqError("RFQ content changed after approval: nothing is sent")

    settings = (config or load_buyer_config()).email
    suppliers = load_suppliers()
    by_id = {s.id: s for s in suppliers}
    all_ids = [s.id for s in suppliers]
    tokens: dict[str, str] = {}
    emails = []
    for supplier_id in only if only is not None else rfq.supplier_ids:
        token = new_reply_token()
        while token in tokens or token in case.reply_tokens:
            token = new_reply_token()
        tokens[token] = supplier_id
        emails.append(
            OutgoingEmail(
                from_address=buyer_address(settings),
                from_name=settings.buyer_display_name,
                to=[effective_supplier_email(by_id[supplier_id], all_ids, settings)],
                reply_to=reply_address(settings, token),
                subject=rfq_subject(rfq, by_id[supplier_id]),
                text=render_rfq_body(rfq),
                kind="rfq",
                case_id=case.case_id,
                supplier_id=supplier_id,
            )
        )

    try:  # all recipients are checked before anything is sent
        for email in emails:
            check_allowed(email.to, settings)
    except EmailBlocked as error:
        save_with_audit(case, store, "system", "email_blocked", reason=str(error))
        raise RfqError(f"Sending blocked, nothing was sent: {error}") from error

    results, sent_tokens = [], {}
    for email, (token, supplier_id) in zip(emails, tokens.items(), strict=True):
        try:
            results.append(deliver(email, settings, store, sender))
        except (EmailBlocked, EmailSendError) as error:
            # Keep the tokens of the emails that did go out, so their replies are traceable.
            case.reply_tokens.update(sent_tokens)
            save_with_audit(
                case,
                store,
                "system",
                "email_failed",
                error=str(error),
                sent_to=list(sent_tokens.values()),
                failed=supplier_id,
            )
            raise RfqError(f"Sending failed, the RFQ stays approved: {error}") from error
        sent_tokens[token] = supplier_id

    case.reply_tokens.update(tokens)
    case.state = CaseState.RFQ_SENT
    paths = [result.recorded_path for result in results]
    save_with_audit(
        case,
        store,
        "system",
        "rfq_sent",
        hash=rfq.content_hash(),
        files=[str(p) for p in paths],
        message_ids=[r.message_id for r in results if r.message_id],
    )
    return paths


def rfq_subject(rfq: Rfq, supplier: Supplier) -> str:
    """Addressed to the supplier by name (also tells test inboxes apart)."""
    return f"Request for Quotation {rfq.rfq_id} — {supplier.name}"


def render_rfq_body(rfq: Rfq) -> str:
    """The email text: the agent's message + the exact RFQ data from code."""
    lines = [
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


def render_rfq_message(rfq: Rfq, supplier: Supplier, to_address: str | None = None) -> str:
    """Preview of what a supplier receives (To, Subject, body)."""
    to = to_address or supplier.email
    return f"To: {to}\nSubject: {rfq_subject(rfq, supplier)}\n\n{render_rfq_body(rfq)}"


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
