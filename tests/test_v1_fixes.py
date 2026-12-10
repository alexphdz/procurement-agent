"""V1-03: fixes from the 2026-12-09 test (declines, close now, new-request result, validity)."""

from datetime import UTC, date, datetime

import pytest
from fastapi.testclient import TestClient
from test_comparison_workflow import (  # noqa: F401
    SUP_026,
    SUP_029,
    FakeLLM,
    _receive,
    sent_case,
    store,
)

from procurement_agent.config import load_buyer_config
from procurement_agent.models.quote import WebhookPayload
from procurement_agent.models.quote_extraction import ExtractedQuote
from procurement_agent.models.rfq import CaseState
from procurement_agent.server import create_app
from procurement_agent.tools.quotes import extract_quote
from procurement_agent.tools.rfq import RfqError
from procurement_agent.workflow.quotes import close_reception_now, receive_quote_webhook

NOW = datetime(2026, 12, 6, 12, tzinfo=UTC)


class DecliningLLM:
    def extract(self, system_prompt, user_text, output_model):
        return ExtractedQuote(
            declined=True, items=[], currency="", incoterm_rule="", incoterm_place="",
            lead_time_days="", valid_until="", valid_days="", payment_terms="", cost_lines=[],
            notes="Cannot quote for now",
        )  # fmt: skip


def _decline(store, sender=SUP_026):  # noqa: F811
    payload = WebhookPayload(
        from_email=sender, to="purchasing@demo.example",
        subject="RE: Request for Quotation RFQ-PR-26-9001",
        body="No podemos cotizar por ahora.", received_at=NOW,
    )  # fmt: skip
    return receive_quote_webhook(payload, DecliningLLM(), store, load_buyer_config(), NOW)


# --- 1. Declines ------------------------------------------------------------------------------


def test_a_decline_is_a_reply_but_never_a_quote(store, sent_case):  # noqa: F811
    receipt = _decline(store)
    assert receipt.quote.status == "DECLINED" and receipt.quote.issues == []
    _receive(store, SUP_029, price="240")  # everyone replied → reception closes
    case = store.load("PR-26-9001")
    assert case.state == CaseState.COMPARISON_READY
    row = next(r for r in case.comparison.rows if r.supplier_id == "SUP-026")
    assert not row.comparable and row.reasons[0].flag == "DECLINED"
    assert [r.supplier_id for r in case.comparison.ranked] == ["SUP-029"]


def test_prompt_asks_for_declines_and_validity_days():
    from procurement_agent.llm.client import load_prompt

    prompt = load_prompt("extract_quote")
    assert "`declined`" in prompt and "`valid_days`" in prompt


# --- 4. Validity in days ----------------------------------------------------------------------


def _extracted(valid_until="", valid_days=""):
    return ExtractedQuote(
        declined=False, items=[], currency="MXN", incoterm_rule="", incoterm_place="",
        lead_time_days="", valid_until=valid_until, valid_days=valid_days, payment_terms="",
        cost_lines=[], notes="",
    )  # fmt: skip


class _Fixed:
    def __init__(self, extracted):
        self.extracted = extracted

    def extract(self, system_prompt, user_text, output_model):
        return self.extracted


@pytest.mark.parametrize(
    ("valid_until", "valid_days", "expected"),
    [("", "30", date(2027, 1, 5)), ("2026-12-20", "30", date(2026, 12, 20)), ("", "", None)],
)
def test_validity_in_days_counts_from_the_reception_date(
    store,  # noqa: F811
    sent_case,  # noqa: F811
    valid_until,
    valid_days,
    expected,
):
    payload = WebhookPayload(
        from_email=SUP_026, to="x@y.example", subject="RFQ", body="Vigencia 30 días",
        received_at=NOW,
    )  # fmt: skip
    rfq = store.load("PR-26-9001").current_rfq
    quote = extract_quote(payload, rfq, "SUP-026", _Fixed(_extracted(valid_until, valid_days)), 1)
    assert quote.valid_until == expected


# --- 2. Close reception now -------------------------------------------------------------------


def test_closing_now_compares_what_arrived(store, sent_case):  # noqa: F811
    _receive(store, SUP_026, price="250")
    case = close_reception_now("PR-26-9001", "Alexis", store, load_buyer_config(), NOW)
    assert case.state == CaseState.COMPARISON_READY and case.comparison.status == "FINAL"
    event = [e for e in store.read_audit("PR-26-9001") if e.event == "reception_closed_by_buyer"]
    assert event and event[0].actor == "Alexis"


def test_closing_now_without_valid_quotes_is_insufficient(store, sent_case):  # noqa: F811
    case = close_reception_now("PR-26-9001", "Alexis", store, load_buyer_config(), NOW)
    assert case.state == CaseState.QUOTES_INSUFFICIENT


def test_closing_now_is_refused_once_closed(store, sent_case):  # noqa: F811
    _receive(store, SUP_026, price="250")
    _receive(store, SUP_029, price="240")
    with pytest.raises(RfqError, match="not receiving quotes"):
        close_reception_now("PR-26-9001", "Alexis", store, load_buyer_config(), NOW)


def test_api_close_reception(store, sent_case):  # noqa: F811
    client = TestClient(create_app(store=store, config=load_buyer_config(), llm_factory=FakeLLM))
    assert client.get("/api/cases/PR-26-9001").json()["can_close_reception"] is True
    assert client.post("/api/cases/PR-26-9001/close-reception").status_code == 200
    assert store.load("PR-26-9001").state == CaseState.QUOTES_INSUFFICIENT
    assert client.post("/api/cases/PR-26-9001/close-reception").status_code == 409


# --- 3. Result of "+ New request" -------------------------------------------------------------


def test_new_request_result_says_new_case_or_follow_up(tmp_path):
    from test_email_intake import FakeLLM as IntakeLLM

    from procurement_agent.store import CaseStore

    store, llm = CaseStore(tmp_path), IntakeLLM()  # noqa: F811
    client = TestClient(
        create_app(store=store, config=load_buyer_config(), llm_factory=lambda: llm)
    )
    text = "Solicitud PR-26-9101: 40 cajas de guantes de nitrilo para Monterrey / Plant 02"
    first = client.post("/api/requests", data={"text": text}).json()["job_id"]
    result = client.get(f"/api/jobs/{first}").json()
    assert result["running"] is False
    assert result["result"] == {"case_id": "PR-26-9101", "created": True, "follow_up": None}
    second = client.post("/api/requests", data={"text": text}).json()["job_id"]
    result = client.get(f"/api/jobs/{second}").json()["result"]
    assert result["case_id"] == "PR-26-9101" and result["created"] is False
    assert result["follow_up"]["kind"] == "DUPLICATE"
    assert len(store.list_cases()) == 1


def test_unknown_job(tmp_path):
    from procurement_agent.store import CaseStore

    client = TestClient(create_app(store=CaseStore(tmp_path), config=load_buyer_config()))
    assert client.get("/api/jobs/nope").status_code == 404
