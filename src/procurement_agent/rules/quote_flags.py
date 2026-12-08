"""Deterministic checks of a quote against its RFQ. Flags never reject a quote: they are shown
to the buyer and decide comparability in Phase 4."""

import re

from procurement_agent.models.quote import Quote, QuoteFlag, QuoteIssue, QuoteStatus
from procurement_agent.models.rfq import Rfq
from procurement_agent.rules.guards import find_injection_markers, number_in_text


def flag_quote(quote: Quote, rfq: Rfq) -> list[QuoteIssue]:
    if quote.status != QuoteStatus.VALID:
        return []
    issues: list[QuoteIssue] = []

    priced = {item.rfq_item for item in quote.items if item.price is not None}
    missing = [i for i in range(1, len(rfq.items) + 1) if i not in priced]
    if missing:
        issues.append(QuoteIssue(flag=QuoteFlag.INCOMPLETE, detail=f"No price for items {missing}"))

    if quote.currency != rfq.currency:
        stated = quote.currency or quote.currency_raw or "not stated"
        issues.append(
            QuoteIssue(
                flag=QuoteFlag.CURRENCY_MISMATCH,
                detail=f"Quoted in {stated}, RFQ asks for {rfq.currency}",
            )
        )

    wanted = f"{rfq.incoterm.rule} {rfq.incoterm.named_place}"
    if quote.incoterm is None:
        issues.append(
            QuoteIssue(flag=QuoteFlag.INCOTERM_MISMATCH, detail=f"Not stated, RFQ asks {wanted}")
        )
    elif quote.incoterm.rule != rfq.incoterm.rule or not _same_place(
        rfq.incoterm.named_place, quote.incoterm.named_place
    ):
        offered = f"{quote.incoterm.rule} {quote.incoterm.named_place}"
        issues.append(
            QuoteIssue(
                flag=QuoteFlag.INCOTERM_MISMATCH, detail=f"Offered {offered}, RFQ asks {wanted}"
            )
        )

    # Only an explicitly different unit is a mismatch; an unstated unit refers to the RFQ's.
    for item in quote.items:
        expected = rfq.items[item.rfq_item - 1].unit if item.rfq_item <= len(rfq.items) else None
        if item.unit is not None and expected is not None and item.unit != expected:
            issues.append(
                QuoteIssue(
                    flag=QuoteFlag.UNIT_MISMATCH,
                    detail=f"Item {item.rfq_item} quoted per {item.unit}, RFQ asks {expected}",
                )
            )
            break

    source = quote_source_text(quote)
    ungrounded = [
        f"item {item.rfq_item} price {item.price:g}"
        for item in quote.items
        if item.price is not None and not number_in_text(item.price, source)
    ] + [
        f"{cost.kind.lower()} {cost.amount:g}"
        for cost in quote.cost_lines
        if not number_in_text(cost.amount, source)
    ]
    if ungrounded:
        issues.append(
            QuoteIssue(
                flag=QuoteFlag.UNGROUNDED_VALUE,
                detail="Not written in the email or attachments: " + "; ".join(ungrounded),
            )
        )
    markers = find_injection_markers(source)
    if markers:
        issues.append(
            QuoteIssue(
                flag=QuoteFlag.SUSPICIOUS_CONTENT,
                detail="Text addressed to the AI: " + ", ".join(markers),
            )
        )

    received = quote.received_at.date()
    if quote.valid_until is not None and quote.valid_until < received:
        issues.append(QuoteIssue(flag=QuoteFlag.EXPIRED, detail=f"Valid until {quote.valid_until}"))
    if received > rfq.response_deadline:
        issues.append(
            QuoteIssue(
                flag=QuoteFlag.LATE,
                detail=f"Received {received}, deadline {rfq.response_deadline}",
            )
        )
    return issues


def quote_source_text(quote: Quote) -> str:
    """Everything the supplier actually sent: subject, body and attachment text."""
    parts = [quote.payload.subject, quote.payload.body]
    parts += [attachment.text for attachment in quote.payload.attachments]
    return "\n".join(parts)


def _same_place(wanted: str, offered: str) -> bool:
    """Same delivery place despite wording or translation ("Plant 02" vs "Planta 02"):
    the city (first word of the RFQ's place) and every identifier with digits must appear."""
    wanted_words = re.findall(r"\w+", wanted.casefold())
    offered_words = set(re.findall(r"\w+", offered.casefold()))
    if not wanted_words:
        return False
    identifiers = {w for w in wanted_words if any(ch.isdigit() for ch in w)}
    return wanted_words[0] in offered_words and identifiers <= offered_words
