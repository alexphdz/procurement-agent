"""Quote comparison (Phase 4). Pure and deterministic: no LLM computes anything here.

Comparable = latest valid quote of an invited supplier without an excluding flag.
Total = Σ unit price × RFQ quantity + extra costs. Score = weighted price and lead-time scores.
"""

from datetime import datetime, timedelta

from procurement_agent.config import BuyerConfig
from procurement_agent.models.comparison import Comparison, ComparisonRow, ComparisonStatus
from procurement_agent.models.quote import Quote, QuoteFlag, QuoteIssue, QuoteStatus
from procurement_agent.models.rfq import Case, Rfq
from procurement_agent.tools.suppliers import load_suppliers

EXCLUDING_FLAGS = {
    QuoteFlag.CURRENCY_MISMATCH,
    QuoteFlag.INCOTERM_MISMATCH,
    QuoteFlag.UNIT_MISMATCH,
    QuoteFlag.INCOMPLETE,
    QuoteFlag.EXPIRED,
    QuoteFlag.UNGROUNDED_VALUE,  # a figure the supplier did not write cannot be ranked
}


def compare_quotes(
    case: Case, config: BuyerConfig, now: datetime, status: ComparisonStatus
) -> Comparison:
    rfq = case.current_rfq
    names = {s.id: s.name for s in load_suppliers()}
    quotes = [q for q in case.current_quotes() if q.supplier_id in rfq.supplier_ids]
    rows = [
        _row(quote, rfq, config, names.get(quote.supplier_id, quote.supplier_id))
        for quote in quotes
    ]
    _score_and_rank(rows, config)

    ranked = sorted((r for r in rows if r.rank is not None), key=lambda r: r.rank)
    others = sorted((r for r in rows if r.rank is None), key=lambda r: r.supplier_id)
    weights = config.comparison_weights
    return Comparison(
        case_id=case.case_id,
        rfq_id=rfq.rfq_id,
        status=status,
        created_at=now,
        currency=rfq.currency,
        weights={"price": weights.price, "lead_time": weights.lead_time},
        rows=ranked + others,
        summary=_summary(ranked, others, rfq.currency),
    )


def _row(quote: Quote, rfq: Rfq, config: BuyerConfig, name: str) -> ComparisonRow:
    if quote.status == QuoteStatus.DECLINED:
        reasons = [QuoteIssue(flag=QuoteFlag.DECLINED, detail="The supplier declined to quote")]
        warnings: list[QuoteIssue] = []
    elif quote.status != QuoteStatus.VALID:
        reasons = [
            QuoteIssue(flag=QuoteFlag.EXTRACTION_FAILED, detail=f"Extraction failed: {quote.error}")
        ]
        warnings: list[QuoteIssue] = []
    else:
        reasons = [i for i in quote.issues if i.flag in EXCLUDING_FLAGS]
        warnings = [i for i in quote.issues if i.flag not in EXCLUDING_FLAGS]

    unit_prices: list[float | None] = []
    for number in range(1, len(rfq.items) + 1):
        priced = [i for i in quote.items if i.rfq_item == number and i.unit_price is not None]
        unit_prices.append(priced[-1].unit_price if priced else None)

    subtotal = None
    if all(price is not None for price in unit_prices):
        subtotal = sum(
            price * (item.quantity or 0) for price, item in zip(unit_prices, rfq.items, strict=True)
        )
    extra = sum(cost.amount for cost in quote.cost_lines)

    on_time = None
    if quote.lead_time_days is not None and rfq.required_by is not None:
        sent = rfq.response_deadline - timedelta(days=config.rfq_response_days)
        on_time = sent + timedelta(days=quote.lead_time_days) <= rfq.required_by

    incoterm = quote.incoterm
    return ComparisonRow(
        supplier_id=quote.supplier_id,
        supplier_name=name,
        quote_id=quote.quote_id,
        comparable=not reasons,
        reasons=reasons,
        warnings=warnings,
        item_unit_prices=unit_prices,
        items_subtotal=subtotal,
        extra_costs=extra,
        total=None if subtotal is None else subtotal + extra,
        currency=quote.currency or quote.currency_raw,
        incoterm=f"{incoterm.rule} {incoterm.named_place}" if incoterm else None,
        lead_time_days=quote.lead_time_days,
        on_time=on_time,
        valid_until=quote.valid_until,
        payment_terms=quote.payment_terms,
    )


def _score_and_rank(rows: list[ComparisonRow], config: BuyerConfig) -> None:
    """Scores and ranks the comparable rows in place (1 = best)."""
    scored = [r for r in rows if r.comparable and r.total is not None]
    if not scored:
        return
    lowest_total = min(r.total for r in scored)
    leads = [r.lead_time_days for r in scored if r.lead_time_days is not None]
    shortest_lead = min(leads) if leads else None
    weights = config.comparison_weights

    for row in scored:
        row.price_score = round(lowest_total / row.total, 4) if row.total else 1.0
        if row.lead_time_days is None:
            row.lead_score = 0.0
        elif row.lead_time_days == 0:
            row.lead_score = 1.0
        else:
            row.lead_score = round(shortest_lead / row.lead_time_days, 4)
        row.score = round(weights.price * row.price_score + weights.lead_time * row.lead_score, 4)

    ordered = sorted(scored, key=lambda r: (-r.score, r.total, r.supplier_id))
    for rank, row in enumerate(ordered, start=1):
        row.rank = rank


def _summary(ranked: list[ComparisonRow], others: list[ComparisonRow], currency: str) -> str:
    received = len(ranked) + len(others)
    if not ranked:
        text = f"No comparable quote among {received} received."
    else:
        best = ranked[0]
        lead = f"{best.lead_time_days} days" if best.lead_time_days is not None else "no lead time"
        timing = {True: "on time", False: "late for the required date", None: "timing unknown"}
        text = (
            f"{received} quotes, {len(ranked)} comparable. Best: {best.supplier_name} — "
            f"total {best.total:,.2f} {currency}, {lead}, {timing[best.on_time]}."
        )
    excluded = [r for r in others if not r.comparable]
    if excluded:
        listed = "; ".join(
            f"{r.supplier_name} ({', '.join(i.flag for i in r.reasons)})" for r in excluded
        )
        text += f" Not comparable: {listed}."
    return text
