"""Simulated suppliers. Code chooses the facts of each reply (reproducible, with optional quirks);
the LLM only writes the email text. Because code chose the facts, each reply has a ground truth."""

import hashlib
import json
import random
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta
from enum import StrEnum

from pydantic import BaseModel, Field, TypeAdapter

from procurement_agent.config import BuyerConfig
from procurement_agent.llm.client import LLM, load_prompt
from procurement_agent.llm.usage import usage_scope
from procurement_agent.models import Currency, Supplier
from procurement_agent.models.quote import WebhookPayload
from procurement_agent.models.rfq import CaseState, Rfq
from procurement_agent.store import CaseStore
from procurement_agent.tools.suppliers import load_suppliers
from procurement_agent.workflow.quotes import (
    QuoteReceipt,
    close_reception_if_due,
    receive_quote_webhook,
)

SPANISH_SPEAKING = {"MX", "ES", "PE", "CL"}
PAYMENT_TERMS = ["30 days net", "50% advance, 50% on delivery", "15 days net", "cash on delivery"]
PACK_SIZE = 10


class Quirk(StrEnum):
    NONE = "NONE"
    OTHER_CURRENCY = "OTHER_CURRENCY"
    OTHER_INCOTERM = "OTHER_INCOTERM"
    MISSING_ITEM = "MISSING_ITEM"
    PRICE_PER_PACK = "PRICE_PER_PACK"
    LATE = "LATE"
    NO_REPLY = "NO_REPLY"


# How often each quirk happens when none is forced.
QUIRK_WEIGHTS = {
    Quirk.NONE: 40,
    Quirk.OTHER_CURRENCY: 10,
    Quirk.OTHER_INCOTERM: 15,
    Quirk.MISSING_ITEM: 10,
    Quirk.PRICE_PER_PACK: 15,
    Quirk.LATE: 5,
    Quirk.NO_REPLY: 5,
}
EXPECTED_FLAGS = {
    Quirk.OTHER_CURRENCY: ["CURRENCY_MISMATCH"],
    Quirk.OTHER_INCOTERM: ["INCOTERM_MISMATCH"],
    Quirk.MISSING_ITEM: ["INCOMPLETE"],
    Quirk.LATE: ["LATE"],
}


class FactItem(BaseModel):
    rfq_item: int
    quoted: bool
    price: float  # as the supplier writes it
    price_per_quantity: int = 1  # units the price covers


class QuoteFacts(BaseModel):
    """Ground truth of one simulated reply."""

    supplier_id: str
    quirk: Quirk
    replies: bool
    received_at: datetime
    items: list[FactItem]
    currency: Currency
    incoterm_rule: str
    incoterm_place: str
    lead_time_days: int
    valid_until: str
    payment_terms: str
    freight: float | None
    expected_flags: list[str] = Field(default_factory=list)


class SimulatedEmail(BaseModel):
    subject: str
    body: str


@dataclass
class SimulatedReply:
    facts: QuoteFacts
    payload: WebhookPayload | None  # None when the supplier does not reply
    receipt: QuoteReceipt | None


def choose_facts(
    rfq: Rfq,
    supplier: Supplier,
    config: BuyerConfig,
    seed: int = 0,
    quirk: Quirk | None = None,
) -> QuoteFacts:
    """Code decides every fact. Same RFQ + supplier + seed → same facts."""
    rng = random.Random(_seed(rfq.rfq_id, supplier.id, seed))
    if quirk is None:
        quirk = rng.choices(list(QUIRK_WEIGHTS), weights=list(QUIRK_WEIGHTS.values()))[0]
    if quirk == Quirk.MISSING_ITEM and len(rfq.items) < 2:
        quirk = Quirk.NONE

    sent = rfq.response_deadline - timedelta(days=config.rfq_response_days)
    reply_day = sent + timedelta(days=rng.randint(1, config.rfq_response_days))
    if quirk == Quirk.LATE:
        reply_day = rfq.response_deadline + timedelta(days=1)
    received_at = datetime.combine(
        reply_day, time(9 + rng.randint(0, 8), rng.randint(0, 59)), tzinfo=UTC
    )

    items = []
    for number, _ in enumerate(rfq.items, start=1):
        price = round(rng.uniform(20, 800), 2)
        per = PACK_SIZE if quirk == Quirk.PRICE_PER_PACK and number == len(rfq.items) else 1
        items.append(
            FactItem(
                rfq_item=number,
                quoted=not (quirk == Quirk.MISSING_ITEM and number == len(rfq.items)),
                price=round(price * per, 2),
                price_per_quantity=per,
            )
        )
    currency = rfq.currency
    if quirk == Quirk.OTHER_CURRENCY:
        currency = Currency.USD if rfq.currency != Currency.USD else Currency.EUR
    rule, place = rfq.incoterm.rule.value, rfq.incoterm.named_place
    if quirk == Quirk.OTHER_INCOTERM:
        rule, place = "EXW", f"our warehouse in {supplier.city}"

    return QuoteFacts(
        supplier_id=supplier.id,
        quirk=quirk,
        replies=quirk != Quirk.NO_REPLY,
        received_at=received_at,
        items=items,
        currency=currency,
        incoterm_rule=rule,
        incoterm_place=place,
        lead_time_days=max(1, supplier.lead_time_days + rng.randint(-1, 2)),
        valid_until=str(reply_day + timedelta(days=rng.randint(15, 30))),
        payment_terms=rng.choice(PAYMENT_TERMS),
        freight=round(rng.uniform(150, 900), 2) if rng.random() < 0.3 else None,
        expected_flags=EXPECTED_FLAGS.get(quirk, []),
    )


def write_reply(facts: QuoteFacts, rfq: Rfq, supplier: Supplier, llm: LLM) -> WebhookPayload:
    """The LLM writes the email text from the facts. The facts themselves never come from it."""
    language = "Spanish" if supplier.country in SPANISH_SPEAKING else "English"
    lines = [
        f"RFQ ID: {rfq.rfq_id}",
        f"Your company: {supplier.name} ({supplier.city})",
        f"Language: {language}",
        f"Currency: {facts.currency}",
        "Items:",
    ]
    for fact, item in zip(facts.items, rfq.items, strict=True):
        if not fact.quoted:
            lines.append(f"- {item.description}: NOT AVAILABLE")
        elif fact.price_per_quantity > 1:
            lines.append(
                f"- {item.description}: {fact.price:.2f} per pack of "
                f"{fact.price_per_quantity} {item.unit}"
            )
        else:
            lines.append(f"- {item.description}: {fact.price:.2f} per {item.unit}")
    lines += [
        f"Delivery terms: {facts.incoterm_rule} {facts.incoterm_place}",
        f"Lead time: {facts.lead_time_days} days",
        f"Quote valid until: {facts.valid_until}",
        f"Payment terms: {facts.payment_terms}",
    ]
    if facts.freight is not None:
        lines.append(f"Freight charge: {facts.freight:.2f}")
    with usage_scope(purpose="simulated_supplier_email", case_id=rfq.case_id):
        email = llm.extract(
            load_prompt("simulate_supplier_reply"), "\n".join(lines), SimulatedEmail
        )
    return WebhookPayload(
        from_email=supplier.email,
        to="purchasing@demo-manufacturing.example",
        subject=email.subject,
        body=email.body,
        received_at=facts.received_at,
    )


def simulate_replies(
    case_id: str,
    llm: LLM,
    store: CaseStore,
    config: BuyerConfig,
    seed: int = 0,
    quirks: dict[str, Quirk] | None = None,
    on_reply: Callable[[SimulatedReply], None] = lambda reply: None,
    supplier_ids: list[str] | None = None,
) -> list[SimulatedReply]:
    """Every invited supplier (or only `supplier_ids`, e.g. invited later) answers or not
    through the real webhook, in time order; then the clock moves past the deadline so the
    closing rule runs."""
    case = store.load(case_id)
    if case.state not in (CaseState.RFQ_SENT, CaseState.RECEIVING_QUOTES):
        raise ValueError(f"Case {case_id} is {case.state}: simulation needs a sent RFQ")
    rfq = case.current_rfq
    suppliers = {s.id: s for s in load_suppliers()}
    all_facts = [
        choose_facts(rfq, suppliers[sid], config, seed, (quirks or {}).get(sid))
        for sid in (supplier_ids if supplier_ids is not None else rfq.supplier_ids)
    ]
    earlier = [
        f
        for f in load_facts(case_id, store)
        if f.supplier_id not in {f.supplier_id for f in all_facts}
    ]
    _save_facts(case_id, earlier + all_facts, store)

    replies = []
    for facts in sorted(all_facts, key=lambda f: f.received_at):
        payload = receipt = None
        if facts.replies:
            payload = write_reply(facts, rfq, suppliers[facts.supplier_id], llm)
            receipt = receive_quote_webhook(payload, llm, store, config)
        reply = SimulatedReply(facts=facts, payload=payload, receipt=receipt)
        replies.append(reply)
        on_reply(reply)

    after_deadline = datetime.combine(rfq.response_deadline + timedelta(days=2), time(), tzinfo=UTC)
    close_reception_if_due(case_id, store, config, now=after_deadline)
    return replies


def load_facts(case_id: str, store: CaseStore) -> list[QuoteFacts]:
    path = _facts_path(case_id, store)
    if not path.exists():
        return []
    return TypeAdapter(list[QuoteFacts]).validate_json(path.read_text(encoding="utf-8"))


def _save_facts(case_id: str, facts: list[QuoteFacts], store: CaseStore) -> None:
    path = _facts_path(case_id, store)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps([f.model_dump(mode="json") for f in facts], indent=2), encoding="utf-8"
    )


def _facts_path(case_id: str, store: CaseStore):
    return store.root / "simulation" / f"{case_id}.json"


def _seed(*parts) -> int:
    return int(hashlib.sha256("|".join(map(str, parts)).encode()).hexdigest()[:12], 16)
