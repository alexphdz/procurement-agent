"""V1-01: supplier replies outside the flow (forwarded by the buyer, or added on the case page)."""

from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient
from test_comparison_workflow import (  # noqa: F401
    AFTER_DEADLINE,
    SUP_026,
    SUP_029,
    FakeLLM,
    _receive,
    sent_case,
    store,
)

from procurement_agent.config import BuyerConfig, load_buyer_config
from procurement_agent.mail.forwarded import forwarded_sender
from procurement_agent.mail.inbound import handle_inbound, read_inbox
from procurement_agent.models.quote import QuoteSource, WebhookPayload
from procurement_agent.models.rfq import CaseState
from procurement_agent.rules.reception import ReceptionOutcome, quote_status
from procurement_agent.server import create_app
from procurement_agent.tools.rfq import RfqError
from procurement_agent.workflow.quotes import add_buyer_quote, close_reception_if_due

NOW = datetime(2026, 12, 6, 12, tzinfo=UTC)
BUYER = "alexphyt@gmail.com"


def _config(**email) -> BuyerConfig:
    data = load_buyer_config().model_dump(mode="json")
    data["email"] |= {"buyer_addresses": [BUYER], "allowed_requesters": [BUYER]} | email
    return BuyerConfig.model_validate(data)


def _typed(text="Por teléfono: 230 MXN por caja, entrega 3 días, DAP Monterrey / Plant 02"):
    return WebhookPayload(
        from_email=BUYER, to="pa-alexis@quoly.app", subject="Quote added on the case page",
        body=text, received_at=NOW,
    )  # fmt: skip


def _add(store, supplier_id="SUP-026", payload=None, price="230", config=None):  # noqa: F811
    return add_buyer_quote(
        "PR-26-9001", supplier_id, payload or _typed(), QuoteSource.ENTERED, "Alexis",
        FakeLLM(price=price), store, config or load_buyer_config(), NOW,
    )  # fmt: skip


# --- Reception rule ---------------------------------------------------------------------------


def test_closed_status_is_decided_by_the_valid_count(store, sent_case):  # noqa: F811
    _receive(store, SUP_026)
    case, config = store.load("PR-26-9001"), load_buyer_config()
    assert quote_status(case, config, NOW).outcome == ReceptionOutcome.OPEN
    assert quote_status(case, config, NOW, closed=True).outcome == ReceptionOutcome.INSUFFICIENT
    _receive(store, SUP_029)
    case = store.load("PR-26-9001")
    assert quote_status(case, config, NOW, closed=True).outcome == ReceptionOutcome.CLOSED


# --- Added on the case page -------------------------------------------------------------------


def test_a_typed_quote_goes_through_the_same_path_and_is_marked(store, sent_case):  # noqa: F811
    case = _add(store)
    quote = case.quotes[-1]
    assert (quote.supplier_id, quote.source, quote.added_by) == ("SUP-026", "ENTERED", "Alexis")
    assert quote.status == "VALID" and quote.items[0].price == 230
    assert case.state == CaseState.RECEIVING_QUOTES and case.comparison.status == "DRAFT"
    event = store.read_audit("PR-26-9001")[-1]
    assert event.event == "quote_received" and event.actor == "Alexis"
    assert event.details["source"] == "ENTERED"


def test_the_last_missing_quote_closes_reception_as_usual(store, sent_case):  # noqa: F811
    _receive(store, SUP_029, price="240")
    case = _add(store, price="230")
    assert case.state == CaseState.COMPARISON_READY and case.comparison.status == "FINAL"
    assert [r.supplier_id for r in case.comparison.ranked][0] == "SUP-026"


def test_on_a_closed_reception_the_comparison_is_redone_and_stays_closed(store, sent_case):  # noqa: F811
    _receive(store, SUP_026, price="250")
    _receive(store, SUP_029, price="240")
    assert store.load("PR-26-9001").comparison.ranked[0].supplier_id == "SUP-029"
    # A better price by phone, after the close:
    case = _add(store, "SUP-026", _typed("Por teléfono: 200 MXN por caja"), price="200")
    assert case.state == CaseState.COMPARISON_READY
    assert case.comparison.status == "FINAL" and case.comparison.report_files
    assert case.comparison.ranked[0].supplier_id == "SUP-026"  # the newer quote replaced it
    assert len(case.quotes) == 3  # the older one stays visible
    events = [e.event for e in store.read_audit("PR-26-9001")]
    assert events[-2:] == ["quote_received", "comparison_ready"]
    assert "reception_reopened" not in events


def test_a_quote_after_an_empty_close_produces_the_comparison(store, sent_case):  # noqa: F811
    case = close_reception_if_due("PR-26-9001", store, load_buyer_config(), AFTER_DEADLINE)
    assert case.state == CaseState.QUOTES_INSUFFICIENT and case.comparison is None
    case = _add(store)
    assert case.state == CaseState.COMPARISON_READY and case.comparison.status == "FINAL"
    assert "Only 1 valid" in case.comparison.summary


def test_refusals(store, sent_case):  # noqa: F811
    with pytest.raises(RfqError, match="not invited"):
        _add(store, "SUP-001")
    with pytest.raises(RfqError, match="text or attach"):
        _add(store, payload=_typed(text="  "))
    from procurement_agent.workflow.selection import select_supplier

    _receive(store, SUP_026, price="250")
    _receive(store, SUP_029, price="240")
    select_supplier(store.load("PR-26-9001"), "SUP-029", "Alexis", None, store)
    with pytest.raises(RfqError, match="SUPPLIER_SELECTED"):
        _add(store)
    assert len(store.load("PR-26-9001").quotes) == 2  # nothing added


def test_a_supplier_email_still_cannot_reopen_a_closed_reception(store, sent_case):  # noqa: F811
    _receive(store, SUP_026, price="250")
    _receive(store, SUP_029, price="240")
    receipt = _receive(store, SUP_026, price="100")
    assert receipt.rejected_reason and "not receiving quotes" in receipt.rejected_reason


# --- Forwarded by the buyer -------------------------------------------------------------------

GMAIL = """Te reenvío la cotización.

---------- Forwarded message ---------
From: Ventas Ferrecentral <mayoreo@ferrecentral.example>
Date: Tue, Dec 8, 2026 at 10:15 AM
Subject: RE: Request for Quotation RFQ-PR-26-9001
To: Alexis <alexphyt@gmail.com>

Precio 230 MXN por caja, DAP Monterrey / Plant 02, entrega 3 días.
"""

GMAIL_ES = GMAIL.replace(
    "---------- Forwarded message ---------", "---------- Mensaje reenviado ---------"
).replace("From:", "De:")  # noqa: E501

OUTLOOK = """FYI

________________________________
From: Ventas Ferrecentral <mailto:mayoreo@ferrecentral.example>
Sent: Tuesday, December 8, 2026 10:15
To: Alexis
Subject: RE: Request for Quotation RFQ-PR-26-9001

Precio 230 MXN por caja.
"""


@pytest.mark.parametrize("body", [GMAIL, GMAIL_ES, OUTLOOK])
def test_the_original_sender_is_read_from_the_forwarded_block(body):
    sender = forwarded_sender(body, "Fwd: RE: Request for Quotation")
    assert sender == "mayoreo@ferrecentral.example"


def test_no_forwarded_block_means_no_original_sender():
    assert forwarded_sender("Hola, necesito 40 cajas de guantes.", "Solicitud") is None


def _forward(store, body=GMAIL, sender=BUYER, config=None, subject=None):  # noqa: F811
    form = {
        "recipient": "pa-alexis@quoly.app",
        "sender": sender,
        "from": f"Alexis <{sender}>",
        "subject": subject or "Fwd: RE: Request for Quotation RFQ-PR-26-9001",
        "body-plain": body,
        "Message-Id": f"<fwd-{abs(hash((body, sender)))}@mail.gmail.com>",
    }
    return handle_inbound(form, store, config or _config(), FakeLLM(price="230"), NOW)


def test_a_forward_from_the_buyer_becomes_the_suppliers_quote(store, sent_case):  # noqa: F811
    result = _forward(store)
    assert result.status == "quote"
    case = store.load("PR-26-9001")
    quote = case.quotes[-1]
    assert (quote.supplier_id, quote.source, quote.added_by) == ("SUP-026", "FORWARDED", BUYER)
    assert len(store.list_cases()) == 1  # not a new purchase request


def test_a_forward_with_an_unknown_original_sender_attaches_nothing(store, sent_case):  # noqa: F811
    result = _forward(store, body=GMAIL.replace("mayoreo@ferrecentral.example", "x@other.example"))
    assert result.status == "rejected" and "which supplier" in result.detail
    assert store.load("PR-26-9001").quotes == [] and len(store.list_cases()) == 1
    assert read_inbox(store)[0]["status"] == "rejected"


def test_a_forward_from_someone_else_is_never_read_as_a_quote(store, sent_case):  # noqa: F811
    result = _forward(store, sender="warehouse@demo-manufacturing.example")
    assert result.status == "ignored_sender"  # not a buyer, not an allowed requester
    assert store.load("PR-26-9001").quotes == []


def test_without_an_rfq_id_a_buyer_forward_is_handled_as_today(store, sent_case):  # noqa: F811
    body = "---------- Forwarded message ---------\nFrom: Almacén <alm@demo.example>\n\nHola"
    config = _config(allowed_requesters=[])
    result = _forward(store, body=body, config=config, subject="Fwd: Solicitud")
    assert result.status == "ignored_sender"  # the request path, unchanged
    assert store.load("PR-26-9001").quotes == []


# --- API --------------------------------------------------------------------------------------


def _client(store):  # noqa: F811
    app = create_app(store=store, config=load_buyer_config(), llm_factory=lambda: FakeLLM("230"))
    return TestClient(app)


def test_api_adds_a_typed_quote_and_reports_refusals(store, sent_case):  # noqa: F811
    client = _client(store)
    detail = client.get("/api/cases/PR-26-9001").json()
    assert detail["can_add_quote"] is True
    response = client.post(
        "/api/cases/PR-26-9001/quotes",
        data={"supplier_id": "SUP-026", "text": "230 MXN por caja, entrega 3 días"},
    )
    assert response.status_code == 200
    quote = store.load("PR-26-9001").quotes[-1]  # background work already ran (TestClient)
    assert (quote.source, quote.added_by) == ("ENTERED", "Alexis")
    bad = client.post("/api/cases/PR-26-9001/quotes", data={"supplier_id": "SUP-001", "text": "x"})
    assert bad.status_code == 409 and "not invited" in bad.json()["detail"]
    empty = client.post("/api/cases/PR-26-9001/quotes", data={"supplier_id": "SUP-026"})
    assert empty.status_code == 400
