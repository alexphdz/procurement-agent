"""Quote reception: matching (task 3), extraction (task 4) and the webhook workflow (task 5)."""

from datetime import UTC, date, datetime

import pytest

from procurement_agent.config import load_buyer_config
from procurement_agent.llm.client import LLMOutputError
from procurement_agent.models import ActionDecision, NextAction, PurchaseRequest
from procurement_agent.models.quote import QuoteFlag, QuoteStatus, WebhookPayload
from procurement_agent.models.quote_extraction import (
    ExtractedCost,
    ExtractedQuote,
    ExtractedQuotedItem,
)
from procurement_agent.models.rfq import Case, CaseState
from procurement_agent.store import CaseStore
from procurement_agent.tools.quotes import QuoteRejected, extract_quote, match_quote
from procurement_agent.tools.registry import ToolContext, execute
from procurement_agent.tools.rfq import start_rfq_drafting
from procurement_agent.workflow.pipeline import approve_and_send
from procurement_agent.workflow.quotes import close_reception_if_due, receive_quote_webhook

SUP_026 = "mayoreo@ferrecentral.example"  # invited
SUP_029 = "ventas@proteccion-regio.example"  # invited
SUP_001 = "ventas@acerosnorte.example"  # exists, NOT invited
DAY_6 = datetime(2026, 12, 6, 10, tzinfo=UTC)


@pytest.fixture
def store(tmp_path):
    return CaseStore(tmp_path)


@pytest.fixture
def sent_case(store) -> Case:
    """A case whose RFQ (2 items, DAP Monterrey, MXN, deadline 2026-12-09) was sent."""
    request = PurchaseRequest.model_validate(
        {
            "source_format": "txt",
            "request_id": "PR-26-9001",
            "requisition_approval": "APPROVED",
            "delivery_site": "Monterrey / Plant 02",
            "items": [
                {"description": "Nitrile gloves", "quantity": 40, "unit": "BOX"},
                {"description": "Safety glasses", "quantity": 10, "unit": "EA"},
            ],
            "required_by": "2026-12-20",
        }
    )
    case = Case(
        case_id="PR-26-9001",
        created_at=datetime(2026, 12, 4, tzinfo=UTC),
        purchase_request=request,
        decision=ActionDecision(action=NextAction.RFQ),
    )
    config = load_buyer_config()
    start_rfq_drafting(case, store, config)
    ctx = ToolContext(store=store, config=config, today=date(2026, 12, 4))
    execute("search_suppliers", {"category": "safety_ppe"}, case, ctx)
    execute(
        "draft_rfq", {"supplier_ids": ["SUP-026", "SUP-029"], "message_body": "Hola"}, case, ctx
    )
    execute("submit_rfq_for_approval", {}, case, ctx)
    approve_and_send(case, "Alexis", store)
    return case


def _payload(sender=SUP_026, subject="RE: Request for Quotation RFQ-PR-26-9001", **overrides):
    data = {
        "from_email": sender,
        "to": "purchasing@demo-manufacturing.example",
        "subject": subject,
        "body": "Precio guantes $250 por caja, lentes $1,200 por 10 piezas. Flete $300.",
        "received_at": DAY_6,
    }
    return WebhookPayload.model_validate({**data, **overrides})


def _item(rfq_item, price, **overrides) -> ExtractedQuotedItem:
    data = {
        "rfq_item": rfq_item,
        "quantity": "",
        "unit_text": "",
        "price": price,
        "price_per_quantity": "",
    }
    return ExtractedQuotedItem.model_validate({**data, **overrides})


def _extracted(**overrides) -> ExtractedQuote:
    data = {
        "declined": False,
        "items": [_item(1, "250"), _item(2, "1,200", price_per_quantity="10", unit_text="pzas")],
        "currency": "MXN",
        "incoterm_rule": "DAP",
        "incoterm_place": "Monterrey Plant 02",
        "lead_time_days": "5",
        "valid_until": "2026-12-31",
        "valid_days": "",
        "payment_terms": "30 días",
        "cost_lines": [ExtractedCost(kind="FREIGHT", description="Flete", amount="$300")],
        "notes": "",
    }
    return ExtractedQuote.model_validate({**data, **overrides})


class FakeLLM:
    def __init__(self, *responses):
        self.responses, self.calls = list(responses), []

    def extract(self, system_prompt, user_text, output_model):
        self.calls.append(user_text)
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response


# --- Task 3: matching ----------------------------------------------------------------------------


def test_match_by_rfq_id_and_invited_sender(store, sent_case):
    case, supplier = match_quote(_payload(), store)
    assert (case.case_id, supplier.id) == ("PR-26-9001", "SUP-026")


def test_match_is_case_insensitive_on_email_and_finds_id_in_body(store, sent_case):
    payload = _payload(
        sender=SUP_029.upper(), subject="Cotización", body="Respecto a su RFQ-PR-26-9001."
    )
    assert match_quote(payload, store)[1].id == "SUP-029"


@pytest.mark.parametrize(
    ("payload_kwargs", "reason"),
    [
        ({"sender": SUP_001}, "not invited"),
        ({"sender": "intruder@evil.example"}, "not invited"),
        ({"subject": "RE: RFQ-PR-00-0000"}, "Unknown RFQ"),
        ({"subject": "Hello", "body": "Our catalog attached"}, "No RFQ reference"),
        ({"subject": "RFQ-PR-26-9001 and RFQ-PR-26-9002"}, "several RFQs"),
    ],
)
def test_rejections(store, sent_case, payload_kwargs, reason):
    with pytest.raises(QuoteRejected, match=reason):
        match_quote(_payload(**payload_kwargs), store)


def test_closed_reception_rejects_new_replies(store, sent_case):
    sent_case.state = CaseState.QUOTES_CLOSED
    store.save(sent_case)
    with pytest.raises(QuoteRejected, match="not receiving"):
        match_quote(_payload(), store)


# --- Task 4: extraction --------------------------------------------------------------------------


def test_extraction_normalizes_values(sent_case):
    quote = extract_quote(_payload(), sent_case.current_rfq, "SUP-026", FakeLLM(_extracted()), 1)
    assert quote.status == QuoteStatus.VALID
    assert quote.quote_id == "Q-RFQ-PR-26-9001-SUP-026-1"
    assert [i.unit_price for i in quote.items] == [250.0, 120.0]
    assert quote.items[1].unit == "EA" and quote.items[1].unit_raw == "pzas"
    assert (quote.currency, quote.incoterm.rule, quote.lead_time_days) == ("MXN", "DAP", 5)
    assert quote.cost_lines[0].amount == 300
    assert quote.payload.body.startswith("Precio guantes")  # raw message kept


def test_rfq_items_are_given_to_the_llm_but_not_the_expected_terms(sent_case):
    llm = FakeLLM(_extracted())
    extract_quote(_payload(), sent_case.current_rfq, "SUP-026", llm, 1)
    assert "1. 40 BOX Nitrile gloves" in llm.calls[0]
    assert "MXN" not in llm.calls[0].split("Supplier message")[0]  # no hint about currency


def test_unknown_currency_is_kept_raw(sent_case):
    quote = extract_quote(
        _payload(), sent_case.current_rfq, "SUP-026", FakeLLM(_extracted(currency="gbp")), 1
    )
    assert (quote.currency, quote.currency_raw) == (None, "GBP")


def test_incomplete_incoterm_becomes_none(sent_case):
    quote = extract_quote(
        _payload(), sent_case.current_rfq, "SUP-026", FakeLLM(_extracted(incoterm_place="")), 1
    )
    assert quote.incoterm is None


def test_invalid_item_reference_is_retried(sent_case):
    llm = FakeLLM(_extracted(items=[_item(7, "250")]), _extracted())
    quote = extract_quote(_payload(), sent_case.current_rfq, "SUP-026", llm, 1)
    assert quote.status == QuoteStatus.VALID and len(llm.calls) == 2


def test_two_failures_keep_the_raw_message(sent_case):
    llm = FakeLLM(LLMOutputError("bad"), LLMOutputError("bad again"))
    quote = extract_quote(_payload(), sent_case.current_rfq, "SUP-026", llm, 1)
    assert quote.status == QuoteStatus.EXTRACTION_FAILED
    assert "bad again" in quote.error
    assert quote.payload.subject.startswith("RE:")


# --- Task 5: webhook workflow --------------------------------------------------------------------


def _receive(store, payload, extracted):
    return receive_quote_webhook(payload, FakeLLM(extracted), store, load_buyer_config())


def test_first_quote_opens_reception(store, sent_case):
    receipt = _receive(store, _payload(), _extracted())
    case = store.load("PR-26-9001")
    assert receipt.rejected_reason is None
    assert case.state == CaseState.RECEIVING_QUOTES
    assert case.quotes[0].issues == []
    assert store.read_audit("PR-26-9001")[-1].event == "quote_received"


def test_flags_are_attached(store, sent_case):
    _receive(store, _payload(), _extracted(currency="USD"))
    flags = [i.flag for i in store.load("PR-26-9001").quotes[0].issues]
    assert flags == [QuoteFlag.CURRENCY_MISMATCH]


def test_all_invited_replied_closes_reception(store, sent_case):
    _receive(store, _payload(), _extracted())
    receipt = _receive(store, _payload(sender=SUP_029), _extracted())
    assert receipt.reception.outcome == "CLOSED"
    assert store.load("PR-26-9001").state == CaseState.COMPARISON_READY  # closed → compared
    events = [e.event for e in store.read_audit("PR-26-9001")]
    assert events[-2:] == ["reception_closed", "comparison_ready"]


def test_rejected_message_is_logged_and_attached_to_nothing(store, sent_case):
    receipt = _receive(store, _payload(sender=SUP_001), _extracted())
    assert "not invited" in receipt.rejected_reason
    assert store.load("PR-26-9001").quotes == []
    assert store.read_audit("unmatched")[-1].event == "quote_rejected"


def test_second_reply_from_same_supplier_keeps_history(store, sent_case):
    _receive(store, _payload(), _extracted(lead_time_days="9"))
    _receive(store, _payload(), _extracted(lead_time_days="4"))
    case = store.load("PR-26-9001")
    assert [q.quote_id[-1] for q in case.quotes] == ["1", "2"]
    assert case.current_quotes()[0].lead_time_days == 4
    assert case.state == CaseState.RECEIVING_QUOTES  # SUP-029 has not replied yet


def test_deadline_with_too_few_quotes_is_insufficient(store, sent_case):
    _receive(store, _payload(), _extracted())
    case = close_reception_if_due(
        "PR-26-9001", store, load_buyer_config(), now=datetime(2026, 12, 10, tzinfo=UTC)
    )
    # below the minimum, but the one valid quote is still compared (the summary says so)
    assert case.state == CaseState.COMPARISON_READY
    assert "minimum" in case.comparison.summary


def test_deadline_not_reached_keeps_reception_open(store, sent_case):
    _receive(store, _payload(), _extracted())
    case = close_reception_if_due("PR-26-9001", store, load_buyer_config(), now=DAY_6)
    assert case.state == CaseState.RECEIVING_QUOTES
