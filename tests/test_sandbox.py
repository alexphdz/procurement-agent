"""Smoke tests for the sandbox UI (no LLM calls)."""

from datetime import UTC, datetime
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from procurement_agent.models import ActionDecision, InboundDocument, NextAction, PurchaseRequest
from procurement_agent.models.rfq import Case
from procurement_agent.store import CaseStore

APP = str(Path(__file__).resolve().parents[1] / "sandbox" / "app.py")


@pytest.fixture
def runtime(tmp_path, monkeypatch):
    monkeypatch.setenv("PROCURE_RUNTIME_DIR", str(tmp_path))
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
                    "approval_status": "APPROVED",
                    "delivery_site": "Monterrey / Plant 02",
                    "items": [{"description": "Guantes de nitrilo", "quantity": 40, "unit": "BOX"}],
                    "required_by": "2026-12-20",
                    "spec_suggestions": ["Glove thickness"],
                }
            ),
            decision=ActionDecision(action=NextAction.RFQ),
        )
    )


def test_new_request_view_renders_with_demo_requests(runtime):
    app = AppTest.from_file(APP, default_timeout=30).run()
    assert not app.exception
    assert app.header[0].value == "Simulate an incoming request"
    assert any("01_gloves_rfq.txt" in str(o) for o in app.selectbox[0].options)


def test_case_view_shows_stages_and_future_phases(runtime):
    _store_case(runtime)
    app = AppTest.from_file(APP, default_timeout=30)
    app.session_state["view"] = "case"
    app.session_state["case_id"] = "PR-26-9001"
    app.run()

    assert not app.exception
    text = " ".join(m.value for m in app.markdown)
    assert "1. Received" in text and "4. Decision" in text
    assert "5. Suppliers" in text and "7. Approval" in text
    assert "available in Phase 3" in text
    assert any("PR-26-9001" in b.label for b in app.sidebar.button)


def _open(case_id: str, name: str = "") -> AppTest:
    app = AppTest.from_file(APP, default_timeout=30)
    app.session_state["view"] = "case"
    app.session_state["case_id"] = case_id
    app.session_state["user_name"] = name
    return app.run()


def _pending_case(store: CaseStore) -> None:
    from datetime import date

    from procurement_agent.config import load_buyer_config
    from procurement_agent.models import SupplierCategory
    from procurement_agent.workflow.rfq import manual_draft

    _store_case(store)
    case = store.load("PR-26-9001")
    manual_draft(
        case,
        SupplierCategory.SAFETY_PPE,
        ["SUP-026", "SUP-029"],
        "Please quote.",
        actor="test (manual)",
        store=store,
        config=load_buyer_config(),
        today=date(2026, 12, 4),
    )


def _click(app: AppTest, label_start: str) -> AppTest:
    button = next(b for b in app.button if b.label.startswith(label_start))
    return button.click().run()


def test_approve_and_send_from_the_sandbox(runtime):
    _pending_case(runtime)
    app = _click(_open("PR-26-9001", name="Alexis"), "✅ Approve")
    assert not app.exception
    assert runtime.load("PR-26-9001").state == "RFQ_APPROVED"

    app = _click(app, "📤 Send RFQ")
    assert runtime.load("PR-26-9001").state == "RFQ_SENT"
    assert len(list((runtime.outbox_dir / "RFQ-PR-26-9001").glob("*.txt"))) == 2


def test_approve_without_name_is_refused_in_the_sandbox(runtime):
    _pending_case(runtime)
    app = _click(_open("PR-26-9001"), "✅ Approve")
    assert runtime.load("PR-26-9001").state == "RFQ_PENDING_APPROVAL"
    assert any("Refused" in e.value for e in app.error)
