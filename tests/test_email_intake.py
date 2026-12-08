"""Phase 7: an email to the buyer address from an allowed requester starts the whole flow."""

from datetime import UTC, datetime
from itertools import count

import pytest

from procurement_agent.config import BuyerConfig, load_buyer_config
from procurement_agent.llm.client import LLMTurn, ToolCallRequest
from procurement_agent.mail.inbound import handle_inbound, read_inbox
from procurement_agent.mail.senders import record_sent_message_id
from procurement_agent.models.extraction import ExtractedItem, ExtractedRequest
from procurement_agent.models.follow_up import ExtractedFollowUp
from procurement_agent.models.questions import QuestionsDraft
from procurement_agent.models.rfq import CaseState
from procurement_agent.store import CaseStore

_ids = count(1)
NOW = datetime(2026, 12, 8, 10, tzinfo=UTC)


def _config(**email) -> BuyerConfig:
    data = load_buyer_config().model_dump(mode="json")
    data["email"] |= {
        "allowed_requesters": ["codeandalex@gmail.com", "@demo-manufacturing.example"]
    }
    data["email"] |= email
    return BuyerConfig.model_validate(data)


def _form(sender="codeandalex@gmail.com", recipient="pa-alexis@quoly.app", **extra):
    return {
        "recipient": recipient,
        "sender": sender,
        "from": f"Warehouse <{sender}>",
        "subject": "Solicitud PR-26-9101 guantes",
        "body-plain": "Necesitamos 40 cajas de guantes de nitrilo talla M para "
        "Monterrey / Plant 02 antes del 2026-12-20. Aprobado. Centro de costo ALM-200.",
        "Message-Id": f"<req-{next(_ids)}@mail.gmail.com>",
        **extra,
    }


def _turn(name, **tool_input) -> LLMTurn:
    call = ToolCallRequest(id=f"id-{name}", name=name, input=tool_input)
    return LLMTurn(
        content=[{"type": "tool_use", "id": call.id, "name": name, "input": tool_input}],
        tool_calls=[call],
        stop_reason="tool_use",
    )


class FakeLLM:
    def __init__(self, request_id="PR-26-9101"):
        self.request_id = request_id
        self.extract_calls = 0
        self.turns = [
            _turn("search_suppliers", category="safety_ppe"),
            _turn("draft_rfq", supplier_ids=["SUP-026", "SUP-029"], message_body="Estimados..."),
            _turn("submit_rfq_for_approval"),
        ]

    def extract(self, system_prompt, user_text, output_model):
        if output_model is QuestionsDraft:  # an incomplete request: questions drafted too
            return QuestionsDraft(subject="Info", intro="Hola", closing="Gracias")
        self.extract_calls += 1
        self.last_text = user_text
        if output_model is ExtractedFollowUp:
            return ExtractedFollowUp(kind="DUPLICATE", changes=[], summary="Same request resent")
        return ExtractedRequest(
            request_id=self.request_id,
            requested_on="",
            department="Warehouse",
            requester="",
            delivery_site="Monterrey / Plant 02",
            cost_center="ALM-200",
            requisition_approval="APPROVED",
            priority="NORMAL",
            business_reason="",
            contract_reference="",
            items=[
                ExtractedItem(
                    description="Nitrile gloves",
                    quantity="40",
                    unit_text="cajas",
                    specifications="size M",
                )
            ],
            required_by="2026-12-20",
            spec_gaps=[],
            spec_suggestions=[],
        )

    def run_turn(self, system_prompt, messages, tools):
        return self.turns.pop(0) if self.turns else LLMTurn(content=[], text="Done.")


@pytest.fixture
def store(tmp_path):
    return CaseStore(tmp_path)


def _status(store):
    return read_inbox(store, "pa-alexis")[-1]


def test_request_from_allowed_sender_runs_until_the_approval_gate(store):
    llm = FakeLLM()
    result = handle_inbound(_form(), store, _config(), llm, NOW)
    assert result.status == "request"
    case = store.load("PR-26-9101")
    assert case.state == CaseState.RFQ_PENDING_APPROVAL
    assert "Necesitamos 40 cajas" in case.inbound.text  # the email is the inbound document
    assert case.inbound.metadata["from"] == "codeandalex@gmail.com"
    assert _status(store)["status"] == "request" and "PR-26-9101" in _status(store)["detail"]


def test_whole_domain_can_be_allowed(store):
    result = handle_inbound(
        _form(sender="ana+wh@demo-manufacturing.example"), store, _config(), FakeLLM(), NOW
    )
    assert result.status == "request"


def test_unknown_sender_is_stored_but_not_processed(store):
    llm = FakeLLM()
    result = handle_inbound(_form(sender="stranger@evil.example"), store, _config(), llm, NOW)
    assert result.status == "ignored_sender"
    assert llm.extract_calls == 0 and store.list_cases() == []
    assert _status(store)["status"] == "ignored_sender"


def test_reply_to_one_of_our_emails_is_not_a_request(store):
    record_sent_message_id("<20261208.abc@quoly.app>", store)
    llm = FakeLLM()
    result = handle_inbound(
        _form(**{"In-Reply-To": "<20261208.abc@quoly.app>"}), store, _config(), llm, NOW
    )
    assert result.status == "reply"
    assert llm.extract_calls == 0 and store.list_cases() == []


def test_a_second_email_about_the_same_request_is_a_follow_up_not_a_new_case(store):
    handle_inbound(_form(), store, _config(), FakeLLM(), NOW)
    result = handle_inbound(_form(), store, _config(), FakeLLM(), NOW)  # new Message-Id, same PR
    assert result.status == "follow_up"
    assert "PR-26-9101" in result.detail and "DUPLICATE" in result.detail
    assert len(store.list_cases()) == 1


def test_without_allowed_requesters_nothing_is_processed(store):
    llm = FakeLLM()
    result = handle_inbound(_form(), store, _config(allowed_requesters=[]), llm, NOW)
    assert result.status == "ignored_sender" and llm.extract_calls == 0


def test_supplier_replies_with_token_still_go_to_quotes(store):
    # A token reply must never be treated as a new request, even from an allowed requester.
    result = handle_inbound(
        _form(recipient="pa-alexis+unknowntok@quoly.app"), store, _config(), FakeLLM(), NOW
    )
    assert result.status == "rejected"  # unknown token → quote path, not intake
    assert store.list_cases() == []


def test_a_message_can_be_reprocessed_after_allowing_its_sender(store):
    from procurement_agent.mail.inbound import reprocess_message

    form = _form(sender="new.requester@gmail.com")
    assert handle_inbound(form, store, _config(), FakeLLM(), NOW).status == "ignored_sender"
    allowed = _config(allowed_requesters=["new.requester@gmail.com"])
    result = reprocess_message(form["Message-Id"], store, allowed, FakeLLM())
    assert result.status == "request"
    assert store.load("PR-26-9101").state == CaseState.RFQ_PENDING_APPROVAL
    with pytest.raises(ValueError, match="only"):
        reprocess_message(form["Message-Id"], store, allowed, FakeLLM())  # already a request


def test_request_in_an_xlsx_attachment_reaches_the_intake(store):
    import io

    import openpyxl

    from procurement_agent.mail.attachments import RawAttachment

    book = openpyxl.Workbook()
    book.active.append(["Item", "Quantity"])
    book.active.append(["Safety glasses", 30])
    buffer = io.BytesIO()
    book.save(buffer)
    xlsx = RawAttachment("request.xlsx", "application/octet-stream", buffer.getvalue())

    llm = FakeLLM()
    form = _form(**{"body-plain": "See the attached request."})
    result = handle_inbound(form, store, _config(), llm, NOW, collect_attachments=lambda: [xlsx])
    assert result.status == "request"
    assert "Safety glasses | 30" in llm.last_text  # attachment text went to extraction
    assert "Safety glasses | 30" in store.load("PR-26-9101").inbound.text


def test_email_without_a_readable_request_is_marked_not_lost(store):
    from procurement_agent.llm.client import LLMOutputError

    class NoRequestLLM(FakeLLM):
        def extract(self, system_prompt, user_text, output_model):
            raise LLMOutputError("no items")

    result = handle_inbound(
        _form(**{"body-plain": "Adjunto la solicitud."}), store, _config(), NoRequestLLM(), NOW
    )
    assert result.status == "unreadable_request"
    assert _status(store)["status"] == "unreadable_request"
    assert store.list_cases() == []


def test_unexpected_errors_are_recorded_in_the_inbox(store):
    class BrokenLLM(FakeLLM):
        def run_turn(self, system_prompt, messages, tools):
            raise RuntimeError("model unavailable")

    result = handle_inbound(_form(), store, _config(), BrokenLLM(), NOW)
    assert result.status == "failed" and "model unavailable" in result.detail
    assert _status(store)["status"] == "failed"
