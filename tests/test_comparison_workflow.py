"""Comparison inside the quote workflow: DRAFT on each quote, FINAL + reports + notice on close."""

from datetime import UTC, date, datetime

import pytest

from procurement_agent.config import BuyerConfig, load_buyer_config
from procurement_agent.models import ActionDecision, NextAction, PurchaseRequest
from procurement_agent.models.quote import WebhookPayload
from procurement_agent.models.quote_extraction import ExtractedQuote, ExtractedQuotedItem
from procurement_agent.models.rfq import Case, CaseState
from procurement_agent.store import CaseStore
from procurement_agent.tools.registry import ToolContext, execute
from procurement_agent.tools.rfq import start_rfq_drafting
from procurement_agent.workflow.pipeline import approve_and_send
from procurement_agent.workflow.quotes import close_reception_if_due, receive_quote_webhook

SUP_026, SUP_029 = "mayoreo@ferrecentral.example", "ventas@proteccion-regio.example"
AFTER_DEADLINE = datetime(2026, 12, 12, tzinfo=UTC)


@pytest.fixture
def store(tmp_path):
    return CaseStore(tmp_path)


@pytest.fixture
def sent_case(store) -> Case:
    request = PurchaseRequest.model_validate(
        {
            "source_format": "txt",
            "request_id": "PR-26-9001",
            "requisition_approval": "APPROVED",
            "delivery_site": "Monterrey / Plant 02",
            "items": [{"description": "Nitrile gloves", "quantity": 40, "unit": "BOX"}],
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


class FakeLLM:
    def __init__(self, price="250", currency="MXN"):
        self.price, self.currency = price, currency

    def extract(self, system_prompt, user_text, output_model):
        return ExtractedQuote(
            declined=False,
            items=[
                ExtractedQuotedItem(
                    rfq_item=1, quantity="", unit_text="", price=self.price, price_per_quantity=""
                )
            ],
            currency=self.currency,
            incoterm_rule="DAP",
            incoterm_place="Monterrey / Plant 02",
            lead_time_days="5",
            valid_until="",
            valid_days="",
            payment_terms="30 days",
            cost_lines=[],
            notes="",
        )


def _receive(store, sender, config=None, **llm):
    payload = WebhookPayload(
        from_email=sender,
        to="purchasing@demo.example",
        subject="RE: Request for Quotation RFQ-PR-26-9001",
        body=f"Our price: {llm.get('price', '250')} per box.",  # grounded in the text
        received_at=datetime(2026, 12, 6, 10, tzinfo=UTC),
    )
    return receive_quote_webhook(payload, FakeLLM(**llm), store, config or load_buyer_config())


def test_each_quote_updates_a_draft_comparison(store, sent_case):
    _receive(store, SUP_026)
    case = store.load("PR-26-9001")
    assert case.state == CaseState.RECEIVING_QUOTES
    assert case.comparison.status == "DRAFT"
    assert [r.supplier_id for r in case.comparison.ranked] == ["SUP-026"]
    assert case.comparison.report_files == []  # reports only for the final comparison


def test_closing_produces_final_comparison_reports_and_notice(store, sent_case):
    _receive(store, SUP_026, price="250")
    _receive(store, SUP_029, price="240")
    case = store.load("PR-26-9001")

    assert case.state == CaseState.COMPARISON_READY
    assert case.comparison.status == "FINAL"
    assert [r.supplier_id for r in case.comparison.ranked] == ["SUP-029", "SUP-026"]
    assert len(case.comparison.report_files) == 1
    assert case.comparison.report_files[0].endswith(".xlsx")
    assert (store.root / "reports" / "PR-26-9001").exists()
    assert case.notifications[-1].kind == "comparison_ready"
    events = [e.event for e in store.read_audit("PR-26-9001")]
    assert events[-2:] == ["reception_closed", "comparison_ready"]


def test_configured_formats_are_all_produced(store, sent_case):
    data = load_buyer_config().model_dump() | {"comparison_formats": ["XLSX", "DOCX", "PDF"]}
    config = BuyerConfig.model_validate(data)
    _receive(store, SUP_026, config=config)
    _receive(store, SUP_029, config=config)
    files = store.load("PR-26-9001").comparison.report_files
    assert sorted(f.rsplit(".", 1)[1] for f in files) == ["docx", "pdf", "xlsx"]


def test_deadline_with_one_valid_quote_still_compares_and_says_so(store, sent_case):
    _receive(store, SUP_026)
    case = close_reception_if_due("PR-26-9001", store, load_buyer_config(), now=AFTER_DEADLINE)
    assert case.state == CaseState.COMPARISON_READY
    assert "minimum" in case.comparison.summary


def test_no_valid_quote_means_nothing_to_compare(store, sent_case):
    case = close_reception_if_due("PR-26-9001", store, load_buyer_config(), now=AFTER_DEADLINE)
    assert case.state == CaseState.QUOTES_INSUFFICIENT
    assert case.comparison is None


def test_non_comparable_quotes_still_produce_a_table(store, sent_case):
    _receive(store, SUP_026, currency="USD")
    _receive(store, SUP_029, currency="USD")
    case = store.load("PR-26-9001")
    assert case.state == CaseState.COMPARISON_READY
    assert case.comparison.ranked == []
    assert case.comparison.summary.startswith("No comparable quote")
