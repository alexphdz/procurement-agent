"""Phase 16: questions to the requester for incomplete requests (approval first, always)."""

from datetime import UTC, date, datetime

import pytest
from test_pipeline import AGENT_TURNS, _extracted

from procurement_agent.config import load_buyer_config
from procurement_agent.llm.client import LLMTurn
from procurement_agent.models import InboundDocument, NextAction
from procurement_agent.models.follow_up import ExtractedChange, ExtractedFollowUp
from procurement_agent.models.questions import QuestionsDraft, QuestionStatus
from procurement_agent.models.quote import WebhookPayload
from procurement_agent.models.rfq import CaseState
from procurement_agent.store import CaseStore
from procurement_agent.tools.rfq import RfqError
from procurement_agent.workflow.intake import intake_document
from procurement_agent.workflow.questions import (
    draft_questions,
    questions_needed,
    receive_requester_answer,
    requester_email,
    send_questions,
)

TODAY = date(2026, 12, 4)
REQUESTER = "codeandalex@gmail.com"


@pytest.fixture
def store(tmp_path):
    return CaseStore(tmp_path)


class FakeLLM:
    def __init__(self, extracted, follow_up=None, turns=()):
        self.extracted, self.follow_up, self.turns, self.briefs = (
            extracted,
            follow_up,
            list(turns),
            [],
        )

    def extract(self, system_prompt, user_text, output_model):
        if output_model is QuestionsDraft:
            self.briefs.append(user_text)
            return QuestionsDraft(
                subject="Información para tu solicitud",
                intro="Hola, para cotizar tu solicitud necesitamos:",
                closing="Gracias. Equipo de Compras",
            )
        if output_model is ExtractedFollowUp:
            return self.follow_up
        return self.extracted

    def run_turn(self, system_prompt, messages, tools):
        return self.turns.pop(0) if self.turns else LLMTurn(content=[], text="Done.")


def _clarify(store, by_email=True):
    """A pump request with open specification gaps (CLARIFY), drafted questions."""
    extracted = _extracted(
        spec_gaps=["flow rate TBD", "head TBD"], spec_suggestions=["motor power"]
    )
    metadata = {"from": REQUESTER, "subject": "Pump"} if by_email else {}
    doc = InboundDocument(
        source_format="eml" if by_email else "txt",
        file_name="pump",
        text="Need 40 pumps, flow rate TBD, head TBD",
        metadata=metadata,
    )
    case = intake_document(doc, FakeLLM(extracted), store)
    assert case.decision.action == NextAction.CLARIFY
    return draft_questions(case, FakeLLM(extracted), store, load_buyer_config())


# --- Drafting ------------------------------------------------------------------------------------


def test_code_lists_every_gap_and_missing_field():
    from procurement_agent.models import PurchaseRequest

    pr = PurchaseRequest.model_validate(
        {
            "source_format": "txt",
            "requisition_approval": "APPROVED",
            "spec_gaps": ["head TBD"],
            "spec_suggestions": ["motor power"],
            "items": [{"description": "Pump", "quantity": None, "unit": "EA"}],
        }
    )
    needed, optional = questions_needed(pr)
    assert any("quantity" in q.lower() and "pump" in q.lower() for q in needed)
    assert any("required" in q.lower() for q in needed) and "head TBD" in " ".join(needed)
    assert optional == ["motor power"]


def test_questions_are_drafted_with_the_exact_list_appended_by_code(store):
    case = _clarify(store)
    q = case.current_questions
    assert q.status == QuestionStatus.DRAFT and q.to == REQUESTER  # from the request email
    assert "flow rate TBD" in q.body and "head TBD" in q.body  # never lost
    assert "motor power" not in q.body  # optional items only when the LLM phrased all of them
    assert q.body.startswith("Hola, para cotizar") and q.body.rstrip().endswith("Compras")
    assert case.case_id in q.subject


def test_requester_email_is_asked_then_remembered(store):
    case = _clarify(store, by_email=False)
    assert case.current_questions.to is None
    with pytest.raises(RfqError, match="email"):
        send_questions(case, "Alexis", store, load_buyer_config())
    case = send_questions(case, "Alexis", store, load_buyer_config(), to=REQUESTER)
    assert case.current_questions.to == REQUESTER
    assert requester_email(case, store) == REQUESTER  # saved for this requester/department


# --- Sending (approval first) --------------------------------------------------------------------


def test_approve_and_send_binds_the_content_and_a_reply_token(store):
    case = send_questions(_clarify(store), "Alexis", store, load_buyer_config())
    q = case.current_questions
    assert q.status == QuestionStatus.SENT and q.approved_by == "Alexis" and q.token
    assert q.approved_hash == q.content_hash()
    sent = (store.outbox_dir / f"Q-{case.case_id}" / "requester.txt").read_text()
    assert f"pa-alexis+{q.token}@quoly.app" in sent and "head TBD" in sent


def test_nothing_is_sent_twice_or_without_a_named_buyer(store):
    case = _clarify(store)
    with pytest.raises(RfqError, match="named person"):
        send_questions(case, " ", store, load_buyer_config())
    case = send_questions(case, "Alexis", store, load_buyer_config())
    with pytest.raises(RfqError, match="DRAFT"):
        send_questions(case, "Alexis", store, load_buyer_config())


# --- The answer ----------------------------------------------------------------------------------


def _answer(store, case, sender=REQUESTER):
    payload = WebhookPayload(
        from_email=sender,
        to="x",
        subject="RE: Información",
        body="Flujo 20 m3/h y carga 35 m.",
        received_at=datetime(2026, 12, 5, tzinfo=UTC),
    )
    follow_up = ExtractedFollowUp(
        kind="CORRECTION",
        summary="Flow 20 m3/h, head 35 m",
        changes=[ExtractedChange(field="specifications", item=1, value="Flow 20 m3/h; head 35 m")],
        resolved_gaps=["flow rate TBD", "head TBD"],
    )
    llm = FakeLLM(_extracted(), follow_up=follow_up, turns=list(AGENT_TURNS))
    return receive_requester_answer(
        payload, case.current_questions.token, llm, store, load_buyer_config(), TODAY
    )


def test_the_answer_unblocks_the_case_and_the_agent_drafts_the_rfq(store):
    case = send_questions(_clarify(store), "Alexis", store, load_buyer_config())
    result = _answer(store, case)
    case = store.load(case.case_id)
    assert result.applied and case.current_questions.status == QuestionStatus.ANSWERED
    assert case.purchase_request.spec_gaps == [] and case.decision.action == NextAction.RFQ
    assert case.state == CaseState.RFQ_PENDING_APPROVAL


def test_an_answer_from_someone_else_is_not_applied(store):
    case = send_questions(_clarify(store), "Alexis", store, load_buyer_config())
    result = _answer(store, case, sender="stranger@example.com")
    assert not result.applied and "not the requester" in result.detail
    assert store.load(case.case_id).decision.action == NextAction.CLARIFY


def test_unknown_token_matches_nothing(store):
    from procurement_agent.workflow.questions import find_questions_case

    assert find_questions_case(store, "nope") is None


def test_a_partial_answer_drafts_new_questions_for_what_is_still_missing(store):
    case = send_questions(_clarify(store), "Alexis", store, load_buyer_config())
    payload = WebhookPayload(
        from_email=REQUESTER,
        to="x",
        subject="RE",
        body="Flujo 20 m3/h.",
        received_at=datetime(2026, 12, 5, tzinfo=UTC),
    )
    follow_up = ExtractedFollowUp(
        kind="CORRECTION",
        summary="Flow 20 m3/h",
        changes=[ExtractedChange(field="specifications", item=1, value="Flow 20 m3/h")],
        resolved_gaps=["flow rate TBD"],
    )
    receive_requester_answer(
        payload,
        case.current_questions.token,
        FakeLLM(_extracted(), follow_up=follow_up),
        store,
        load_buyer_config(),
        TODAY,
    )
    case = store.load(case.case_id)
    assert case.decision.action == NextAction.CLARIFY
    assert case.current_questions.status == QuestionStatus.DRAFT  # new questions to approve
    assert case.current_questions.needed == ["Specification: head TBD"]


def test_the_pipeline_drafts_questions_for_an_incomplete_request(store, tmp_path):
    from procurement_agent.workflow.pipeline import run_pipeline

    path = tmp_path / "pump.txt"
    path.write_text("Need 40 pumps, flow rate TBD", encoding="utf-8")
    extracted = _extracted(spec_gaps=["flow rate TBD"])
    case = run_pipeline(path, FakeLLM(extracted), store, load_buyer_config(), TODAY).case
    assert case.current_questions.status == QuestionStatus.DRAFT


def test_the_answer_by_email_reaches_the_case_through_the_webhook(store, monkeypatch):
    from test_mail_inbound import KEY, _form  # signed Mailgun form

    monkeypatch.setenv("MAILGUN_WEBHOOK_SIGNING_KEY", KEY)
    from procurement_agent.mail.inbound import handle_inbound

    case = send_questions(_clarify(store), "Alexis", store, load_buyer_config())
    follow_up = ExtractedFollowUp(
        kind="CORRECTION",
        summary="Flow and head",
        changes=[ExtractedChange(field="specifications", item=1, value="Flow 20; head 35")],
        resolved_gaps=["flow rate TBD", "head TBD"],
    )
    token = case.current_questions.token
    form = _form(
        sender=REQUESTER,
        recipient=f"pa-alexis+{token}@quoly.app",
        **{"body-plain": "Flujo 20 m3/h, carga 35 m"},
    )
    llm = FakeLLM(_extracted(), follow_up=follow_up, turns=list(AGENT_TURNS))
    result = handle_inbound(form, store, load_buyer_config(), llm, datetime.now(UTC))
    assert result.status == "answer", result.detail
    assert store.load(case.case_id).state == CaseState.RFQ_PENDING_APPROVAL


def test_api_shows_the_action_and_sends_with_the_typed_email(store):
    from fastapi.testclient import TestClient

    from procurement_agent.server import create_app

    case = _clarify(store, by_email=False)
    client = TestClient(
        create_app(store=store, config=load_buyer_config(), llm_factory=lambda: None)
    )
    card = client.get(f"/api/cases/{case.case_id}").json()["card"]
    assert card["action"] == "send_questions"
    refused = client.post(f"/api/cases/{case.case_id}/send-questions", json={})
    assert refused.status_code == 409 and "email" in refused.json()["detail"]
    assert (
        client.post(f"/api/cases/{case.case_id}/send-questions", json={"to": REQUESTER}).status_code
        == 200
    )
    card = client.get(f"/api/cases/{case.case_id}").json()["card"]
    assert card["action"] is None and REQUESTER in card["status"]
