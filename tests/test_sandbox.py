"""Smoke tests for the observation-only sandbox (no LLM calls)."""

from datetime import UTC, datetime
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from procurement_agent.models import ActionDecision, InboundDocument, NextAction, PurchaseRequest
from procurement_agent.models.rfq import Case
from procurement_agent.store import CaseStore

APP = str(Path(__file__).resolve().parents[1] / "sandbox" / "app.py")


class FakeLLM:
    """Stands in for Claude in the sandbox tests: no API calls."""

    def __init__(self, *args, **kwargs):
        pass

    def extract(self, system_prompt, user_text, output_model):
        from procurement_agent.models.purchase_order import PoCoverMessage
        from procurement_agent.models.quote_extraction import ExtractedQuote, ExtractedQuotedItem
        from procurement_agent.simulation.suppliers import SimulatedEmail

        if output_model is PoCoverMessage:
            return PoCoverMessage(body="Estimados, adjuntamos la orden de compra.")
        if output_model is SimulatedEmail:
            return SimulatedEmail(
                subject="RE: Request for Quotation RFQ-PR-26-9001", body="Guantes $250 por caja."
            )
        return ExtractedQuote(
            declined=False,
            items=[
                ExtractedQuotedItem(
                    rfq_item=1, quantity="", unit_text="caja", price="250", price_per_quantity=""
                )
            ],
            currency="MXN",
            incoterm_rule="DAP",
            incoterm_place="Monterrey / Plant 02",
            lead_time_days="5",
            valid_until="",
            valid_days="",
            payment_terms="30 días",
            cost_lines=[],
            notes="",
        )


@pytest.fixture
def runtime(tmp_path, monkeypatch):
    import streamlit as st

    monkeypatch.setenv("PROCURE_RUNTIME_DIR", str(tmp_path))
    monkeypatch.setattr("procurement_agent.llm.client.ClaudeLLM", FakeLLM)
    st.cache_resource.clear()
    return CaseStore(tmp_path)


def _store_case(store: CaseStore) -> None:
    store.save(
        Case(
            case_id="PR-26-9001",
            created_at=datetime(2026, 12, 4, tzinfo=UTC),
            inbound=InboundDocument(
                source_format="txt",
                file_name="01_gloves_rfq.txt",
                text="Solicito 40 cajas de guantes",
                metadata={"subject": "Guantes"},
            ),
            purchase_request=PurchaseRequest.model_validate(
                {
                    "source_format": "txt",
                    "requisition_approval": "APPROVED",
                    "delivery_site": "Monterrey / Plant 02",
                    "items": [{"description": "Guantes", "quantity": 40, "unit": "BOX"}],
                    "required_by": "2026-12-20",
                }
            ),
            decision=ActionDecision(action=NextAction.RFQ),
        )
    )


def test_start_screen_lists_demo_requests(runtime):
    app = AppTest.from_file(APP, default_timeout=30).run()
    assert not app.exception
    assert any("01_gloves_rfq.txt" in str(o) for o in app.sidebar.selectbox[0].options)


def _open(case_id: str) -> AppTest:
    app = AppTest.from_file(APP, default_timeout=30)
    app.session_state["case_id"] = case_id
    return app.run()


def _pending(store: CaseStore) -> None:
    from datetime import date

    from procurement_agent.config import load_buyer_config
    from procurement_agent.tools.registry import ToolContext, execute
    from procurement_agent.tools.rfq import start_rfq_drafting

    _store_case(store)
    case = store.load("PR-26-9001")
    config = load_buyer_config()
    start_rfq_drafting(case, store, config)
    ctx = ToolContext(store=store, config=config, today=date(2026, 12, 4))
    execute("search_suppliers", {"category": "safety_ppe"}, case, ctx)
    execute(
        "draft_rfq", {"supplier_ids": ["SUP-026", "SUP-029"], "message_body": "Hola"}, case, ctx
    )
    execute("submit_rfq_for_approval", {}, case, ctx)


def test_intake_only_case_shows_no_agent_stages(runtime):
    _store_case(runtime)  # INTAKE_DONE, no agent run
    app = _open("PR-26-9001")
    assert not app.exception
    text = " ".join(m.value for m in app.markdown)
    assert "1. Received" in text and "4. Decision" in text
    assert "6. RFQ draft" not in text and "7. Human approval" not in text


def test_pending_case_shows_agent_steps_and_waits_for_approval(runtime):
    _pending(runtime)
    app = _open("PR-26-9001")
    assert not app.exception
    text = " ".join(m.value for m in app.markdown)
    assert "5. RFQ agent" in text and "6. RFQ draft" in text and "waiting for your approval" in text


def test_approve_without_name_is_refused_then_approve_sends(runtime):
    _pending(runtime)
    app = _open("PR-26-9001")
    approve = next(b for b in app.button if b.label.startswith("✅"))
    app = approve.click().run()
    assert runtime.load("PR-26-9001").state == "RFQ_PENDING_APPROVAL"
    assert any("Refused" in e.value for e in app.error)

    app.text_input(key="approver").input("Alexis").run()
    app = next(b for b in app.button if b.label.startswith("✅")).click().run()
    assert not app.exception
    # approval → sent → simulated suppliers reply through the webhook → reception closes
    case = runtime.load("PR-26-9001")
    assert case.state == "COMPARISON_READY" and len(case.quotes) == 2
    app = app.run()
    text = " ".join(m.value for m in app.markdown)
    assert "9. Quotes received" in text
    assert "10. Comparison (FINAL" in text
    assert any(b.label.startswith("⬇") for b in app.get("download_button"))


def test_choose_supplier_then_approve_and_send_the_po(runtime):
    _pending(runtime)
    app = _open("PR-26-9001")
    app.text_input(key="approver").input("Alexis").run()
    app = next(b for b in app.button if b.label.startswith("✅")).click().run()
    assert runtime.load("PR-26-9001").state == "COMPARISON_READY"

    app = app.run()
    app.text_input(key="chooser").input("Alexis").run()
    app = next(b for b in app.button if b.label.startswith("Choose")).click().run()
    case = runtime.load("PR-26-9001")
    assert case.state == "PO_PENDING_APPROVAL" and case.selection.rank == 1

    app = app.run()
    app.text_input(key="po_approver").input("Alexis").run()
    app = next(b for b in app.button if b.label.startswith("✅ Approve and send PO")).click().run()
    assert not app.exception
    assert runtime.load("PR-26-9001").state == "PO_SENT"
    app = app.run()
    text = " ".join(m.value for m in app.markdown)
    assert "14. Purchase order sent" in text
    assert any(b.label == "⬇ PO PDF" for b in app.get("download_button"))


def test_real_email_mode_waits_for_real_replies_instead_of_simulating(runtime, monkeypatch):
    sent = []
    monkeypatch.setenv("PROCURE_EMAIL_MODE", "mailgun")
    monkeypatch.setattr(
        "procurement_agent.mail.senders.MailgunSender.from_env",
        classmethod(
            lambda cls: type("Fake", (), {"send": lambda self, e: sent.append(e) or "id"})()
        ),
    )
    _pending(runtime)
    app = _open("PR-26-9001")
    app.text_input(key="approver").input("Alexis").run()
    app = next(b for b in app.button if b.label.startswith("✅")).click().run()
    app = app.run()

    assert not app.exception
    assert len(sent) == 2  # one real email per supplier (fake Mailgun)
    case = runtime.load("PR-26-9001")
    assert case.state == "RFQ_SENT" and case.quotes == []  # no simulated replies
    assert any("Waiting for real supplier replies" in i.value for i in app.info)
    assert any("REAL email" in m.value for m in app.sidebar.markdown)
