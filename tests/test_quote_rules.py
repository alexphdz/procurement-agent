"""Quote models, deterministic flags and reception closing rules."""

from datetime import UTC, datetime

import pytest

from procurement_agent.config import load_buyer_config
from procurement_agent.models import ActionDecision, NextAction, PurchaseRequest
from procurement_agent.models.quote import (
    CostLine,
    Quote,
    QuotedItem,
    QuoteFlag,
    WebhookPayload,
)
from procurement_agent.models.rfq import Case, CaseState, Rfq
from procurement_agent.rules.quote_flags import flag_quote
from procurement_agent.rules.reception import ReceptionOutcome, quote_status

RFQ = Rfq.model_validate(
    {
        "rfq_id": "RFQ-PR-1",
        "case_id": "PR-1",
        "supplier_ids": ["SUP-026", "SUP-029", "SUP-001"],
        "items": [
            {"description": "Nitrile gloves", "quantity": 40, "unit": "BOX"},
            {"description": "Safety glasses", "quantity": 10, "unit": "EA"},
        ],
        "required_by": "2026-12-20",
        "delivery_site": "Monterrey / Plant 02",
        "incoterm": {"rule": "DAP", "named_place": "Monterrey / Plant 02"},
        "currency": "MXN",
        "response_deadline": "2026-12-09",
        "message_body": "Hola",
        "author": "agent",
    }
)


def _payload(**overrides) -> WebhookPayload:
    data = {
        "from_email": "mayoreo@ferrecentral.example",
        "to": "purchasing@demo-manufacturing.example",
        "subject": "RE: Request for Quotation RFQ-PR-1",
        # Every figure the tests quote is written here (prices must be grounded in the text).
        "body": "Gloves 250 per box; glasses 1200 per 10 (120 each), or 2.5 each. Freight 300.",
        "received_at": datetime(2026, 12, 6, 10, tzinfo=UTC),
    }
    return WebhookPayload.model_validate({**data, **overrides})


def _quote(supplier_id="SUP-026", **overrides) -> Quote:
    data = {
        "quote_id": f"Q-RFQ-PR-1-{supplier_id}-1",
        "rfq_id": "RFQ-PR-1",
        "supplier_id": supplier_id,
        "received_at": datetime(2026, 12, 6, 10, tzinfo=UTC),
        "payload": _payload(),
        "status": "VALID",
        "items": [
            {"rfq_item": 1, "quantity": 40, "unit": "BOX", "price": 250.0},
            {
                "rfq_item": 2,
                "quantity": 10,
                "unit": "EA",
                "price": 1200.0,
                "price_per_quantity": 10,
            },
        ],
        "currency": "MXN",
        "incoterm": {"rule": "DAP", "named_place": "Planta Monterrey Plant 02"},
        "lead_time_days": 5,
        "valid_until": "2026-12-31",
        "payment_terms": "30 days",
        "cost_lines": [{"kind": "FREIGHT", "description": "Delivery", "amount": 300}],
    }
    return Quote.model_validate({**data, **overrides})


def _flags(quote: Quote) -> list[QuoteFlag]:
    return [issue.flag for issue in flag_quote(quote, RFQ)]


# --- Models --------------------------------------------------------------------------------------


def test_unit_price_uses_the_price_basis():
    item = QuotedItem(rfq_item=2, quantity=10, unit="EA", price=1200.0, price_per_quantity=10)
    assert item.unit_price == 120.0
    assert item.line_total == 1200.0


def test_unit_price_is_none_without_price():
    assert QuotedItem(rfq_item=1).unit_price is None


def test_cost_lines_are_validated():
    with pytest.raises(ValueError):
        CostLine(kind="FREIGHT", description="x", amount=-1)


# --- Flags ---------------------------------------------------------------------------------------


def test_clean_quote_has_no_flags():
    assert _flags(_quote()) == []


def test_missing_item_is_incomplete():
    quote = _quote(items=[{"rfq_item": 1, "quantity": 40, "unit": "BOX", "price": 250.0}])
    assert _flags(quote) == [QuoteFlag.INCOMPLETE]


def test_item_without_price_is_incomplete():
    quote = _quote(items=[{"rfq_item": 1, "price": 250.0}, {"rfq_item": 2, "price": None}])
    assert QuoteFlag.INCOMPLETE in _flags(quote)


@pytest.mark.parametrize(("currency", "raw"), [("USD", "USD"), (None, "GBP"), (None, None)])
def test_other_or_unstated_currency(currency, raw):
    assert _flags(_quote(currency=currency, currency_raw=raw)) == [QuoteFlag.CURRENCY_MISMATCH]


@pytest.mark.parametrize(
    "incoterm",
    [
        {"rule": "EXW", "named_place": "Monterrey / Plant 02"},
        {"rule": "DAP", "named_place": "Saltillo warehouse"},
        None,
    ],
)
def test_other_or_unstated_incoterm(incoterm):
    assert _flags(_quote(incoterm=incoterm)) == [QuoteFlag.INCOTERM_MISMATCH]


@pytest.mark.parametrize(
    "place", ["Monterrey / Planta 02", "planta 02, Monterrey", "Monterrey Plant 02 (dock 3)"]
)
def test_same_place_in_other_words_or_language_matches(place):
    assert _flags(_quote(incoterm={"rule": "DAP", "named_place": place})) == []


@pytest.mark.parametrize("place", ["Monterrey / Plant 03", "Saltillo / Plant 02", "Monterrey"])
def test_other_plant_or_city_is_a_mismatch(place):
    quote = _quote(incoterm={"rule": "DAP", "named_place": place})
    assert _flags(quote) == [QuoteFlag.INCOTERM_MISMATCH]


def test_explicit_other_unit_is_a_mismatch_but_unstated_unit_is_not():
    other = _quote(
        items=[
            {"rfq_item": 1, "unit": "EA", "price": 2.5},
            {"rfq_item": 2, "unit": "EA", "price": 120},
        ]
    )
    unstated = _quote(items=[{"rfq_item": 1, "price": 250}, {"rfq_item": 2, "price": 120}])
    assert _flags(other) == [QuoteFlag.UNIT_MISMATCH]
    assert _flags(unstated) == []


def test_expired_and_late():
    late = datetime(2026, 12, 10, 9, tzinfo=UTC)  # deadline 2026-12-09
    quote = _quote(received_at=late, valid_until="2026-12-08")
    assert _flags(quote) == [QuoteFlag.EXPIRED, QuoteFlag.LATE]


def test_every_flag_explains_itself():
    issues = flag_quote(_quote(currency="USD", currency_raw="USD"), RFQ)
    assert "USD" in issues[0].detail and "MXN" in issues[0].detail


def test_failed_extraction_gets_no_flags():
    assert _flags(_quote(status="EXTRACTION_FAILED", items=[], currency=None)) == []


# --- Reception -----------------------------------------------------------------------------------


def _case(quotes) -> Case:
    request = PurchaseRequest.model_validate(
        {
            "source_format": "txt",
            "items": [{"description": "x", "quantity": 1, "unit": "EA"}],
            "required_by": "2026-12-20",
            "requisition_approval": "APPROVED",
        }
    )
    return Case(
        case_id="PR-1",
        created_at=datetime(2026, 12, 4, tzinfo=UTC),
        purchase_request=request,
        decision=ActionDecision(action=NextAction.RFQ),
        state=CaseState.RECEIVING_QUOTES,
        rfq_versions=[RFQ],
        quotes=quotes,
    )


BEFORE = datetime(2026, 12, 7, tzinfo=UTC)
AFTER = datetime(2026, 12, 10, tzinfo=UTC)  # deadline 2026-12-09 has passed


def _status(quotes, now):
    return quote_status(_case(quotes), load_buyer_config(), now)


def test_reception_open_while_waiting():
    status = _status([_quote("SUP-026")], BEFORE)
    assert (status.received, status.invited, status.outcome) == (1, 3, ReceptionOutcome.OPEN)


def test_closes_when_every_invited_supplier_replied():
    quotes = [_quote("SUP-026"), _quote("SUP-029"), _quote("SUP-001")]
    assert _status(quotes, BEFORE).outcome == ReceptionOutcome.CLOSED


def test_closes_at_deadline_when_minimum_is_met():
    assert _status([_quote("SUP-026"), _quote("SUP-029")], AFTER).outcome == ReceptionOutcome.CLOSED


def test_insufficient_at_deadline_below_minimum():
    assert _status([_quote("SUP-026")], AFTER).outcome == ReceptionOutcome.INSUFFICIENT


def test_failed_extractions_do_not_count_as_valid_quotes():
    quotes = [_quote("SUP-026"), _quote("SUP-029", status="EXTRACTION_FAILED", items=[])]
    status = _status(quotes, AFTER)
    assert (status.received, status.valid) == (2, 1)
    assert status.outcome == ReceptionOutcome.INSUFFICIENT


def test_latest_quote_per_supplier_counts():
    first = _quote("SUP-026", status="EXTRACTION_FAILED", items=[])
    second = _quote("SUP-026", quote_id="Q-RFQ-PR-1-SUP-026-2")
    case = _case([first, second])
    assert [q.quote_id for q in case.current_quotes()] == ["Q-RFQ-PR-1-SUP-026-2"]
    assert quote_status(case, load_buyer_config(), BEFORE).valid == 1
