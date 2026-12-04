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
    assert "available in Phase 2" in text
    assert any("PR-26-9001" in b.label for b in app.sidebar.button)
