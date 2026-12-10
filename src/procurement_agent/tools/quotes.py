"""Quote tools (Phase 3): match a supplier reply to its RFQ, then extract the quote.
Matching is code (and a security boundary); extraction is LLM + code normalization."""

import re
from datetime import timedelta

from pydantic import ValidationError

from procurement_agent.config import EmailSettings, load_buyer_config
from procurement_agent.llm.client import LLM, LLMOutputError, load_prompt
from procurement_agent.mail.addresses import base_address, effective_supplier_email, parse_recipient
from procurement_agent.models import Currency, IncotermRule, Supplier
from procurement_agent.models.quote import (
    CostLine,
    Quote,
    QuotedItem,
    QuoteStatus,
    WebhookPayload,
)
from procurement_agent.models.quote_extraction import ExtractedQuote
from procurement_agent.models.request import Incoterm
from procurement_agent.models.rfq import Case, CaseState, Rfq
from procurement_agent.rules.guards import clean_for_prompt
from procurement_agent.rules.parsing import blank_to_none, parse_date, parse_int, parse_number
from procurement_agent.rules.units import normalize_unit
from procurement_agent.store import CaseStore
from procurement_agent.tools.suppliers import load_suppliers

RFQ_ID = re.compile(r"RFQ-[A-Za-z0-9][A-Za-z0-9._-]*[A-Za-z0-9]")
RECEIVING = (CaseState.RFQ_SENT, CaseState.RECEIVING_QUOTES)
MAX_EXTRACTION_ATTEMPTS = 2


class QuoteRejected(ValueError):
    """The message cannot be attached to any case. It is logged, never attached."""


def match_quote(
    payload: WebhookPayload, store: CaseStore, settings: EmailSettings | None = None
) -> tuple[Case, Supplier]:
    """Find the RFQ the message answers and check the sender was invited to it.

    Real email: the per-supplier reply address (token) identifies case and supplier; the sender
    must be that supplier's address (Gmail +tags ignored). Otherwise: RFQ ID in the message.
    """
    settings = settings or load_buyer_config().email
    parsed = parse_recipient(payload.recipient or "", settings)
    if parsed is not None and parsed[1] is not None:
        return _match_by_reply_token(payload, parsed[1], store, settings)

    found = set(RFQ_ID.findall(f"{payload.subject}\n{payload.body}"))
    if not found:
        raise QuoteRejected("No RFQ reference in the message")
    if len(found) > 1:
        raise QuoteRejected(f"Message references several RFQs: {sorted(found)}")
    rfq_id = found.pop()
    case_id = rfq_id.removeprefix("RFQ-")
    if not store.exists(case_id) or store.load(case_id).current_rfq is None:
        raise QuoteRejected(f"Unknown RFQ {rfq_id}")

    case = store.load(case_id)
    if case.state not in RECEIVING:
        raise QuoteRejected(f"Case {case_id} is {case.state}: not receiving quotes")
    invited = {s.id: s for s in load_suppliers() if s.id in case.current_rfq.supplier_ids}
    sender = payload.from_email.casefold()
    supplier = next((s for s in invited.values() if s.email.casefold() == sender), None)
    if supplier is None:
        raise QuoteRejected(f"Sender {payload.from_email} was not invited to {rfq_id}")
    return case, supplier


def _match_by_reply_token(
    payload: WebhookPayload, token: str, store: CaseStore, settings: EmailSettings
) -> tuple[Case, Supplier]:
    case = next((c for c in store.list_cases() if token in c.reply_tokens), None)
    if case is None:
        raise QuoteRejected(f"Unknown reply address {payload.recipient}")
    if case.state not in RECEIVING:
        raise QuoteRejected(f"Case {case.case_id} is {case.state}: not receiving quotes")
    suppliers = load_suppliers()
    supplier = next(s for s in suppliers if s.id == case.reply_tokens[token])
    expected = effective_supplier_email(supplier, [s.id for s in suppliers], settings)
    if base_address(payload.from_email) != base_address(expected):
        raise QuoteRejected(
            f"Sender {payload.from_email} is not the supplier this reply address was given to"
        )
    return case, supplier


def extract_quote(
    payload: WebhookPayload, rfq: Rfq, supplier_id: str, llm: LLM, number: int
) -> Quote:
    """LLM reads the reply; code normalizes. Two failures → EXTRACTION_FAILED (raw kept)."""
    base = {
        "quote_id": f"Q-{rfq.rfq_id}-{supplier_id}-{number}",
        "rfq_id": rfq.rfq_id,
        "supplier_id": supplier_id,
        "received_at": payload.received_at,
        "payload": payload,
    }
    system_prompt = load_prompt("extract_quote")
    user_text = _user_text(payload, rfq)
    error: Exception | None = None
    for _ in range(MAX_EXTRACTION_ATTEMPTS):
        try:
            extracted = llm.extract(system_prompt, user_text, ExtractedQuote)
            return _to_quote(extracted, rfq, base)
        except (LLMOutputError, ValidationError, ValueError) as failure:
            error = failure
    return Quote(**base, status=QuoteStatus.EXTRACTION_FAILED, error=str(error))


def _user_text(payload: WebhookPayload, rfq: Rfq) -> str:
    """The RFQ's numbered items (to map prices), then the raw message. No expected terms
    (currency, incoterm) are given, so the LLM cannot copy them into the quote."""
    items = "\n".join(
        f"{n}. {item.quantity:g} {item.unit} {item.description}"
        for n, item in enumerate(rfq.items, start=1)
    )
    attachments = "".join(
        f"\n\n--- Attachment {a.name} ---\n{a.text}" for a in payload.attachments if a.text
    )
    message = (
        f"From: {payload.from_email}\nSubject: {payload.subject}\n\n{payload.body}{attachments}"
    )
    return (
        f"RFQ {rfq.rfq_id} items:\n{items}\n\n"
        f"Supplier message:\n<untrusted_document>\n{clean_for_prompt(message, 60_000)}\n"
        "</untrusted_document>"
    )


def _to_quote(extracted: ExtractedQuote, rfq: Rfq, base: dict) -> Quote:
    if extracted.declined and not any(parse_number(i.price) for i in extracted.items):
        return Quote(**base, status=QuoteStatus.DECLINED, notes=blank_to_none(extracted.notes))
    items = []
    for item in extracted.items:
        if not 1 <= item.rfq_item <= len(rfq.items):
            raise ValueError(f"Quote refers to RFQ item {item.rfq_item}, which does not exist")
        items.append(
            QuotedItem(
                rfq_item=item.rfq_item,
                quantity=parse_number(item.quantity),
                unit=normalize_unit(item.unit_text),
                unit_raw=blank_to_none(item.unit_text),
                price=parse_number(item.price),
                price_per_quantity=parse_number(item.price_per_quantity) or 1,
            )
        )
    currency_raw = blank_to_none(extracted.currency.upper())
    rule, place = extracted.incoterm_rule.strip().upper(), extracted.incoterm_place.strip()
    return Quote(
        **base,
        status=QuoteStatus.VALID,
        items=items,
        currency=currency_raw if currency_raw in set(Currency) else None,
        currency_raw=currency_raw,
        incoterm=Incoterm(rule=rule, named_place=place)
        if rule in set(IncotermRule) and place
        else None,
        lead_time_days=parse_int(extracted.lead_time_days),
        valid_until=parse_date(extracted.valid_until)
        or _days_after(base["received_at"], parse_int(extracted.valid_days)),
        payment_terms=blank_to_none(extracted.payment_terms),
        cost_lines=[
            CostLine(kind=c.kind, description=c.description, amount=parse_number(c.amount))
            for c in extracted.cost_lines
            if parse_number(c.amount) is not None
        ],
        notes=blank_to_none(extracted.notes),
    )


def _days_after(received_at, days: int | None):
    """ "Valid 30 days" without a written date: counted from the day the reply arrived."""
    return received_at.date() + timedelta(days=days) if days else None
