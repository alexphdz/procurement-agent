"""Phase 11: corrections, duplicates and cancellations of an existing request."""

from datetime import UTC, date, datetime

import pytest

from procurement_agent.config import load_buyer_config
from procurement_agent.llm.client import LLMTurn, ToolCallRequest
from procurement_agent.models import InboundDocument, NextAction, PurchaseRequest
from procurement_agent.models.follow_up import ExtractedChange, ExtractedFollowUp, FollowUpStatus
from procurement_agent.models.rfq import Case, CaseState
from procurement_agent.rules.next_action import decide_next_action
from procurement_agent.store import CaseStore
from procurement_agent.workflow.follow_ups import handle_follow_up, route_document

TODAY = date(2026, 12, 4)


def _turn(name, **tool_input) -> LLMTurn:
    call = ToolCallRequest(id=f"id-{name}", name=name, input=tool_input)
    return LLMTurn(
        content=[{"type": "tool_use", "id": call.id, "name": name, "input": tool_input}],
        tool_calls=[call],
        stop_reason="tool_use",
    )


class FakeLLM:
    """Classifies follow-ups with a fixed answer; plays the RFQ agent when asked to re-draft."""

    def __init__(self, follow_up: ExtractedFollowUp):
        self.follow_up = follow_up
        self.user_text = None
        self.turns = [
            _turn("search_suppliers", category="food_ingredients"),
            _turn("draft_rfq", supplier_ids=["SUP-003", "SUP-004"], message_body="Estimados..."),
            _turn("submit_rfq_for_approval"),
        ]

    def extract(self, system_prompt, user_text, output_model):
        self.user_text = user_text
        return self.follow_up

    def run_turn(self, system_prompt, messages, tools):
        return self.turns.pop(0) if self.turns else LLMTurn(content=[], text="Done.")


def _follow_up(kind="CORRECTION", changes=(), summary="Quantity increased to 6,000 kg"):
    return ExtractedFollowUp(
        kind=kind, changes=[ExtractedChange(**c) for c in changes], summary=summary
    )


QTY_6000 = {"field": "quantity", "item": 1, "value": "6,000"}
CORRECTION_TEXT = (
    "Correction to PR-26-4202: please increase sugar to 6,000 kg. "
    "Same delivery date and specification."
)


@pytest.fixture
def store(tmp_path):
    return CaseStore(tmp_path)


def _case(store, state=CaseState.INTAKE_DONE) -> Case:
    request = PurchaseRequest.model_validate(
        {
            "source_format": "txt",
            "request_id": "PR-26-4202",
            "requisition_approval": "APPROVED",
            "delivery_site": "Puebla / WH01",
            "required_by": "2026-12-18",
            "items": [{"description": "Refined sugar", "quantity": 5000, "unit": "KG"}],
        }
    )
    case = Case(
        case_id="PR-26-4202",
        created_at=datetime(2026, 12, 3, tzinfo=UTC),
        purchase_request=request,
        decision=decide_next_action(request),
        state=state,
    )
    store.save(case)
    return case


def _doc(text=CORRECTION_TEXT):
    return InboundDocument(source_format="txt", file_name="quantity_update.txt", text=text)


def _handle(store, follow_up, text=CORRECTION_TEXT):
    return handle_follow_up(
        "PR-26-4202", _doc(text), FakeLLM(follow_up), store, load_buyer_config(), TODAY
    )


# --- Before the RFQ is sent: applied --------------------------------------------------------


def test_correction_before_sending_updates_the_request_and_keeps_history(store):
    _case(store)
    record = _handle(store, _follow_up(changes=[QTY_6000]))
    case = store.load("PR-26-4202")
    assert record.status == FollowUpStatus.APPLIED
    assert case.purchase_request.items[0].quantity == 6000
    assert case.request_history[0].items[0].quantity == 5000
    assert record.changes == [{"field": "quantity", "item": 1, "old": 5000.0, "new": 6000.0}]
    assert store.read_audit("PR-26-4202")[-1].event in (
        "follow_up_applied",
        "rfq_awaiting_buyer_approval",
    )


def test_correction_discards_a_pending_draft_and_the_agent_redrafts(store):
    case = _case(store, state=CaseState.RFQ_PENDING_APPROVAL)
    case.rfq_versions = []  # an existing draft would be here; it must be discarded
    store.save(case)
    _handle(store, _follow_up(changes=[QTY_6000]))
    case = store.load("PR-26-4202")
    assert case.state == CaseState.RFQ_PENDING_APPROVAL  # re-drafted, waiting for approval again
    assert case.current_rfq.items[0].quantity == 6000
    assert case.approval is None


def test_cancellation_before_sending_closes_the_case(store):
    _case(store, state=CaseState.RFQ_PENDING_APPROVAL)
    record = _handle(
        store,
        _follow_up(kind="CANCELLATION", summary="Request cancelled"),
        text="PR-26-4202 is cancelled, the project was postponed.",
    )
    case = store.load("PR-26-4202")
    assert record.status == FollowUpStatus.APPLIED
    assert case.decision.action == NextAction.DO_NOT_SOURCE
    assert case.state == CaseState.INTAKE_DONE and case.rfq_versions == []


# --- After the RFQ is sent: buyer alerted, nothing changes ------------------------------------


@pytest.mark.parametrize("kind", ["CORRECTION", "CANCELLATION"])
def test_after_sending_nothing_changes_and_the_buyer_is_alerted(store, kind):
    _case(store, state=CaseState.RFQ_SENT)
    record = _handle(
        store, _follow_up(kind=kind, changes=[QTY_6000] if kind == "CORRECTION" else [])
    )
    case = store.load("PR-26-4202")
    assert record.status == FollowUpStatus.NEEDS_BUYER
    assert case.purchase_request.items[0].quantity == 5000
    assert case.state == CaseState.RFQ_SENT
    assert "already sent" in case.notifications[-1].message


# --- Duplicates, grounding, invalid changes --------------------------------------------------


def test_duplicate_is_recorded_and_changes_nothing(store):
    _case(store)
    record = _handle(
        store,
        _follow_up(kind="DUPLICATE", summary="Resent, same request"),
        text="Hi, resending PR-26-4202 in case it got lost. Same 5,000 KG.",
    )
    case = store.load("PR-26-4202")
    assert record.status == FollowUpStatus.RECORDED
    assert case.purchase_request.items[0].quantity == 5000 and case.follow_ups == [record]


def test_a_quantity_not_written_in_the_message_is_not_applied(store):
    _case(store)
    record = _handle(store, _follow_up(changes=[{"field": "quantity", "item": 1, "value": "9000"}]))
    assert store.load("PR-26-4202").purchase_request.items[0].quantity == 5000
    assert record.status == FollowUpStatus.NEEDS_BUYER
    assert "not written" in record.rejected_changes[0]


def test_change_to_an_unknown_item_is_rejected(store):
    _case(store)
    record = _handle(
        store, _follow_up(changes=[{"field": "quantity", "item": 3, "value": "6,000"}])
    )
    assert "item 3" in record.rejected_changes[0]


def test_date_and_site_corrections(store):
    _case(store)
    changes = [
        {"field": "required_by", "item": 0, "value": "2026-12-22"},
        {"field": "delivery_site", "item": 0, "value": "Puebla / WH02"},
    ]
    _handle(
        store,
        _follow_up(changes=changes),
        text="PR-26-4202: deliver to Puebla / WH02 by 2026-12-22",
    )
    request = store.load("PR-26-4202").purchase_request
    assert (str(request.required_by), request.delivery_site) == ("2026-12-22", "Puebla / WH02")


def test_llm_sees_the_case_and_the_message_as_untrusted_data(store):
    _case(store)
    llm = FakeLLM(_follow_up(kind="DUPLICATE"))
    handle_follow_up("PR-26-4202", _doc(), llm, store, load_buyer_config(), TODAY)
    assert "5000 KG Refined sugar" in llm.user_text
    assert "<untrusted_document>" in llm.user_text


# --- Routing ---------------------------------------------------------------------------------


def test_routing_sends_known_references_to_follow_up_and_others_to_intake(store):
    _case(store)
    llm = FakeLLM(_follow_up(kind="DUPLICATE"))
    outcome = route_document(_doc(), llm, store, load_buyer_config(), TODAY, source="test")
    assert outcome.follow_up is not None and outcome.case.case_id == "PR-26-4202"
    assert len(store.list_cases()) == 1
