"""Phase 5: supplier selection (human), PO drafted by code + LLM cover text, approval gate."""

from datetime import UTC, date, datetime

import pytest

from procurement_agent.config import BuyerConfig, load_buyer_config
from procurement_agent.models import ActionDecision, NextAction, PurchaseRequest
from procurement_agent.models.purchase_order import PoCoverMessage
from procurement_agent.models.quote import QuoteFlag, WebhookPayload
from procurement_agent.models.quote_extraction import (
    ExtractedCost,
    ExtractedQuote,
    ExtractedQuotedItem,
)
from procurement_agent.models.rfq import Case, CaseState
from procurement_agent.store import CaseStore
from procurement_agent.tools.purchase_order import send_purchase_order
from procurement_agent.tools.registry import ToolContext, execute
from procurement_agent.tools.rfq import start_rfq_drafting
from procurement_agent.workflow.pipeline import approve_and_send
from procurement_agent.workflow.purchase_order import (
    approve_and_send_po,
    approve_po,
    draft_purchase_order,
    edit_po_message,
    reject_po,
)
from procurement_agent.workflow.quotes import receive_quote_webhook
from procurement_agent.workflow.selection import select_supplier

SUP_026, SUP_029 = "mayoreo@ferrecentral.example", "ventas@proteccion-regio.example"


class FakeLLM:
    """Reads quotes with fixed terms per sender; writes a fixed PO cover message."""

    def __init__(self, quotes=None):
        self.quotes = quotes or {}
        self.sender = None
        self.po_briefs = []

    def extract(self, system_prompt, user_text, output_model):
        if output_model is PoCoverMessage:
            self.po_briefs.append(user_text)
            return PoCoverMessage(body="Estimados, adjuntamos nuestra orden de compra.")
        price, currency = self.quotes[self.sender]
        return ExtractedQuote(
            declined=False,
            items=[
                ExtractedQuotedItem(
                    rfq_item=1, quantity="", unit_text="", price=price, price_per_quantity=""
                )
            ],
            currency=currency,
            incoterm_rule="DAP",
            incoterm_place="Monterrey / Plant 02",
            lead_time_days="5",
            valid_until="",
            valid_days="",
            payment_terms="30 días",
            cost_lines=[ExtractedCost(kind="FREIGHT", description="Flete", amount="300")],
            notes="",
        )


@pytest.fixture
def store(tmp_path):
    return CaseStore(tmp_path)


def _compared_case(store, sup_026=("250", "MXN"), sup_029=("240", "MXN")) -> Case:
    """RFQ for 40 BOX gloves sent to SUP-026 and SUP-029; both replied; comparison FINAL."""
    request = PurchaseRequest.model_validate(
        {
            "source_format": "txt",
            "request_id": "PR-26-9001",
            "requisition_approval": "APPROVED",
            "delivery_site": "Monterrey / Plant 02",
            "cost_center": "ALM-200",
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

    llm = FakeLLM({SUP_026: sup_026, SUP_029: sup_029})
    for sender in (SUP_026, SUP_029):
        llm.sender = sender
        payload = WebhookPayload(
            from_email=sender,
            to="purchasing@demo.example",
            subject="RE: RFQ-PR-26-9001",
            body=f"Precio {llm.quotes[sender][0]} por caja, flete 300.",  # grounded in the text
            received_at=datetime(2026, 12, 6, 10, tzinfo=UTC),
        )
        receive_quote_webhook(payload, llm, store, config)
    case = store.load("PR-26-9001")
    assert case.state == CaseState.COMPARISON_READY
    return case


def _drafted(store, supplier="SUP-029", reason=None, **quotes) -> Case:
    case = _compared_case(store, **quotes)
    select_supplier(case, supplier, "Alexis", reason, store)
    draft_purchase_order(case, FakeLLM(), store)
    return case


# --- Task 2: selection (human) -------------------------------------------------------------------


def test_selecting_rank_1_needs_no_reason(store):
    case = _compared_case(store)  # SUP-029 is cheaper → rank 1
    select_supplier(case, "SUP-029", "Alexis", None, store)
    assert case.state == CaseState.SUPPLIER_SELECTED
    assert (case.selection.supplier_id, case.selection.rank) == ("SUP-029", 1)
    assert store.read_audit(case.case_id)[-1].event == "supplier_selected"


def test_selecting_another_rank_needs_a_reason(store):
    case = _compared_case(store)
    with pytest.raises(ValueError, match="reason"):
        select_supplier(case, "SUP-026", "Alexis", "  ", store)
    select_supplier(case, "SUP-026", "Alexis", "Better service history", store)
    assert (case.selection.rank, case.selection.reason) == (2, "Better service history")


def test_a_non_comparable_quote_can_be_chosen_with_a_reason(store):
    case = _compared_case(store, sup_026=("15", "USD"))
    with pytest.raises(ValueError, match="reason"):
        select_supplier(case, "SUP-026", "Alexis", None, store)
    select_supplier(case, "SUP-026", "Alexis", "Only stock available", store)
    assert case.selection.rank is None


@pytest.mark.parametrize(
    ("supplier", "name", "match"),
    [("SUP-001", "Alexis", "not in the comparison"), ("SUP-029", " ", "named person")],
)
def test_invalid_selections_are_refused(store, supplier, name, match):
    case = _compared_case(store)
    with pytest.raises(ValueError, match=match):
        select_supplier(case, supplier, name, None, store)
    assert case.state == CaseState.COMPARISON_READY


def test_selection_needs_a_final_comparison(store):
    case = _compared_case(store)
    case.state = CaseState.RECEIVING_QUOTES
    with pytest.raises(ValueError):
        select_supplier(case, "SUP-029", "Alexis", None, store)


# --- Task 3: drafting --------------------------------------------------------------------------


def test_nothing_is_drafted_without_a_selection(store):
    case = _compared_case(store)
    with pytest.raises(ValueError):
        draft_purchase_order(case, FakeLLM(), store)
    assert case.po_versions == []


def test_po_content_comes_from_rfq_quote_and_request(store):
    case = _drafted(store)
    po = case.current_po
    assert case.state == CaseState.PO_PENDING_APPROVAL
    assert (po.po_number, po.supplier_id) == ("PO-PR-26-9001", "SUP-029")
    assert po.supplier_email == SUP_029
    line = po.lines[0]
    assert (line.quantity, line.unit_price, line.line_total) == (40, 240.0, 9600.0)
    assert (po.subtotal, po.total) == (9600.0, 9900.0)  # + 300 freight
    assert (po.currency, po.incoterm, po.payment_terms) == (
        "MXN",
        "DAP Monterrey / Plant 02",
        "30 días",
    )
    assert (po.delivery_site, po.cost_center) == ("Monterrey / Plant 02", "ALM-200")
    assert po.required_by == date(2026, 12, 20)
    assert po.warnings == []
    assert po.author == "system"
    assert po.message_body.startswith("Estimados")
    assert store.read_audit(case.case_id)[-1].event == "po_drafted"


def test_llm_brief_has_no_prices(store):
    case = _compared_case(store)
    select_supplier(case, "SUP-029", "Alexis", None, store)
    llm = FakeLLM()
    draft_purchase_order(case, llm, store)
    assert "240" not in llm.po_briefs[0] and "9600" not in llm.po_briefs[0]


def test_non_comparable_choice_keeps_quoted_terms_and_warns(store):
    case = _drafted(store, supplier="SUP-026", reason="Only stock", sup_026=("15", "USD"))
    po = case.current_po
    assert po.currency == "USD"
    assert [w.flag for w in po.warnings] == [QuoteFlag.CURRENCY_MISMATCH]


# --- Task 4: approval gate, sending, documents -------------------------------------------------


def test_send_refused_before_approval(store):
    case = _drafted(store)
    with pytest.raises(ValueError):
        send_purchase_order(case, store, load_buyer_config())
    assert not (store.outbox_dir / "PO-PR-26-9001").exists()


def test_rejected_po_is_never_sent(store):
    case = _drafted(store)
    reject_po(case, "Alexis", store, comment="Wrong supplier")
    assert case.state == CaseState.PO_REJECTED
    with pytest.raises(ValueError):
        send_purchase_order(case, store, load_buyer_config())


def test_changed_after_approval_is_not_sent(store):
    case = _drafted(store)
    approve_po(case, "Alexis", store)
    case.po_versions[-1] = case.current_po.model_copy(update={"total": 1.0})
    with pytest.raises(ValueError, match="changed after approval"):
        send_purchase_order(case, store, load_buyer_config())


def test_approval_needs_a_named_person(store):
    case = _drafted(store)
    with pytest.raises(ValueError):
        approve_po(case, "", store)


def test_edit_keeps_the_system_version_and_only_while_pending(store):
    case = _drafted(store)
    edit_po_message(case, "Alexis", "Hola, va la orden.", store)
    assert [v.author for v in case.po_versions] == ["system", "Alexis"]
    approve_po(case, "Alexis", store)
    with pytest.raises(ValueError):
        edit_po_message(case, "Alexis", "otra", store)


def test_approve_and_send_writes_email_and_documents(store):
    case = _drafted(store)
    paths = approve_and_send_po(case, "Alexis", store, load_buyer_config())
    assert case.state == CaseState.PO_SENT
    email = (store.outbox_dir / "PO-PR-26-9001" / "SUP-029.txt").read_text()
    # Test phase: the fictitious supplier email is replaced by a test inbox.
    to = next(line for line in email.splitlines() if line.startswith("To: "))
    assert to.removeprefix("To: ") in load_buyer_config().email.test_supplier_inboxes
    assert "PO-PR-26-9001" in email and "9,900.00" in email
    assert [p.suffix for p in paths] == [".pdf"]  # default purchase_order_formats
    assert store.read_audit(case.case_id)[-1].event == "po_sent"


def test_po_documents_follow_the_configured_formats(store):
    case = _drafted(store)
    config = BuyerConfig.model_validate(
        load_buyer_config().model_dump() | {"purchase_order_formats": ["XLSX", "DOCX", "PDF"]}
    )
    paths = approve_and_send_po(case, "Alexis", store, config)
    assert sorted(p.suffix for p in paths) == [".docx", ".pdf", ".xlsx"]
