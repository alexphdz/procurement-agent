"""Purchase order (Phase 5): content built by code from the selection, quote and request;
sending guarded by the approval hash, like the RFQ."""

from pathlib import Path

from procurement_agent.config import BuyerConfig
from procurement_agent.mail.addresses import buyer_address, effective_supplier_email
from procurement_agent.mail.senders import (
    EmailBlocked,
    EmailSender,
    EmailSendError,
    OutgoingEmail,
    deliver,
)
from procurement_agent.models.purchase_order import PoLine, PurchaseOrder
from procurement_agent.models.quote import QuoteStatus
from procurement_agent.models.rfq import ApprovalDecision, Case, CaseState
from procurement_agent.reports.purchase_order_report import write_purchase_order_documents
from procurement_agent.store import CaseStore
from procurement_agent.tools.rfq import RfqError, require_state, save_with_audit
from procurement_agent.tools.suppliers import load_suppliers


def build_purchase_order(case: Case, message_body: str) -> PurchaseOrder:
    """Every figure comes from code: RFQ quantities × selected quote unit prices + extra costs."""
    selection, rfq, request = case.selection, case.current_rfq, case.purchase_request
    quote = next(q for q in case.quotes if q.quote_id == selection.quote_id)
    if quote.status != QuoteStatus.VALID:
        raise RfqError(f"Quote {quote.quote_id} could not be read: no PO can be built from it")
    supplier = {s.id: s for s in load_suppliers()}[selection.supplier_id]
    row = next(r for r in case.comparison.rows if r.supplier_id == selection.supplier_id)

    prices = {item.rfq_item: item.unit_price for item in quote.items if item.unit_price is not None}
    missing = [n for n in range(1, len(rfq.items) + 1) if n not in prices]
    if missing:
        raise RfqError(f"The selected quote has no price for RFQ items {missing}")
    lines = [
        PoLine(
            rfq_item=number,
            description=item.description,
            quantity=item.quantity,
            unit=item.unit,
            unit_price=prices[number],
            line_total=round(prices[number] * item.quantity, 2),
        )
        for number, item in enumerate(rfq.items, start=1)
    ]
    subtotal = round(sum(line.line_total for line in lines), 2)
    extra = round(sum(cost.amount for cost in quote.cost_lines), 2)
    return PurchaseOrder(
        po_number=f"PO-{case.case_id}",
        case_id=case.case_id,
        supplier_id=supplier.id,
        supplier_name=supplier.name,
        supplier_email=supplier.email,
        quote_id=quote.quote_id,
        lines=lines,
        extra_costs=quote.cost_lines,
        subtotal=subtotal,
        total=round(subtotal + extra, 2),
        currency=quote.currency or quote.currency_raw or rfq.currency,
        incoterm=f"{quote.incoterm.rule} {quote.incoterm.named_place}" if quote.incoterm else None,
        lead_time_days=quote.lead_time_days,
        payment_terms=quote.payment_terms,
        required_by=request.required_by,
        delivery_site=rfq.delivery_site,
        cost_center=request.cost_center,
        warnings=row.reasons,
        message_body=message_body,
        author="system",
    )


def send_purchase_order(
    case: Case, store: CaseStore, config: BuyerConfig, sender: EmailSender | None = None
) -> list[Path]:
    """Send the PO after approval. Refuses unless approved and unchanged since approval.
    Writes the PO documents (configured formats) and sends them attached, from the buyer's
    address (Mailgun mode: allowed recipients only); the email is recorded in the outbox."""
    require_state(case, CaseState.PO_APPROVED)
    po = case.current_po
    if case.po_approval is None or case.po_approval.decision != ApprovalDecision.APPROVED:
        raise RfqError("No approval recorded: nothing is sent")
    if po is None or po.content_hash() != case.po_approval.content_hash:
        raise RfqError("PO content changed after approval: nothing is sent")

    settings = config.email
    suppliers = load_suppliers()
    supplier = {s.id: s for s in suppliers}[po.supplier_id]
    # The PO documents (configured formats) travel as attachments.
    documents = write_purchase_order_documents(
        po, config.purchase_order_formats, store.root / "reports" / case.case_id
    )
    email = OutgoingEmail(
        from_address=buyer_address(settings),
        from_name=settings.buyer_display_name,
        to=[effective_supplier_email(supplier, [s.id for s in suppliers], settings)],
        reply_to=buyer_address(settings),
        subject=po_subject(po),
        text=render_po_body(po),
        kind="po",
        case_id=case.case_id,
        supplier_id=po.supplier_id,
        attachments=documents,
    )
    try:
        result = deliver(email, settings, store, sender)
    except EmailBlocked as error:
        save_with_audit(case, store, "system", "email_blocked", reason=str(error))
        raise RfqError(f"Sending blocked, nothing was sent: {error}") from error
    except EmailSendError as error:
        save_with_audit(case, store, "system", "email_failed", error=str(error))
        raise RfqError(f"Sending failed, the PO stays approved: {error}") from error

    case.state = CaseState.PO_SENT
    save_with_audit(
        case,
        store,
        "system",
        "po_sent",
        hash=po.content_hash(),
        documents=[str(p) for p in documents],
        message_id=result.message_id,
    )
    from procurement_agent.memory.history import record_case_prices_safely

    record_case_prices_safely(case, store)  # what we actually bought (Phase 20)
    return documents


def po_subject(po: PurchaseOrder) -> str:
    return f"Purchase Order {po.po_number}"


def render_po_body(po: PurchaseOrder) -> str:
    """The email text: the LLM's cover text + the exact PO from code."""
    lines = [
        po.message_body,
        "",
        "--- Purchase order ---",
        f"PO: {po.po_number}   (your quote {po.quote_id})",
    ]
    for line in po.lines:
        lines.append(
            f"{line.rfq_item}. {line.quantity:g} {line.unit or ''} {line.description} "
            f"@ {line.unit_price:,.2f} = {line.line_total:,.2f}"
        )
    for cost in po.extra_costs:
        lines.append(f"   + {cost.kind.title()}: {cost.amount:,.2f} ({cost.description})")
    lines += [
        f"Total: {po.total:,.2f} {po.currency}",
        f"Delivery: {po.incoterm or 'as quoted'} · deliver to {po.delivery_site} by "
        f"{po.required_by or 'the agreed date'}",
        f"Payment terms: {po.payment_terms or 'as quoted'}",
    ]
    if po.cost_center:
        lines.append(f"Cost center: {po.cost_center}")
    return "\n".join(lines) + "\n"


def render_po_message(po: PurchaseOrder, to_address: str | None = None) -> str:
    """Preview of what the supplier receives (To, Subject, body)."""
    to = to_address or po.supplier_email
    return f"To: {to}\nSubject: {po_subject(po)}\n\n{render_po_body(po)}"
