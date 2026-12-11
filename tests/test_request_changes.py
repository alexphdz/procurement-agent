"""Phase 15: request changes on a draft (agent redrafts) and correct the request (buyer)."""

from datetime import date

import pytest
from test_pipeline import AGENT_TURNS, FakeLLM, _extracted, _turn
from test_purchase_order import _drafted
from test_purchase_order import store as po_store  # noqa: F401

from procurement_agent.config import load_buyer_config
from procurement_agent.llm.client import LLMTurn
from procurement_agent.models import ApprovalStatus, InboundDocument, NextAction
from procurement_agent.models.follow_up import (
    ExtractedChange,
    ExtractedFollowUp,
    FollowUpStatus,
    PoCoverRevision,
)
from procurement_agent.models.rfq import CaseState
from procurement_agent.store import CaseStore
from procurement_agent.tools.rfq import RfqError
from procurement_agent.workflow.changes import (
    choose_another_supplier,
    request_po_changes,
    request_rfq_changes,
)
from procurement_agent.workflow.corrections import (
    ItemEdit,
    RequestEdit,
    correct_request,
    correct_request_from_document,
)
from procurement_agent.workflow.pipeline import run_pipeline

TODAY = date(2026, 12, 4)


@pytest.fixture
def store(tmp_path):
    return CaseStore(tmp_path)


class AgentLLM(FakeLLM):
    """Plays the agent; remembers the brief it received."""

    def __init__(self, turns, final="Done.", follow_up=None):
        super().__init__(_extracted(), turns)
        self.final, self.follow_up, self.briefs = final, follow_up, []

    def extract(self, system_prompt, user_text, output_model):
        if output_model is ExtractedFollowUp:
            return self.follow_up
        return super().extract(system_prompt, user_text, output_model)

    def run_turn(self, system_prompt, messages, tools):
        if len(messages) == 1:
            self.briefs.append(messages[0]["content"])
        return self.turns.pop(0) if self.turns else LLMTurn(content=[], text=self.final)


def _pending(store):
    path = store.root / "request.txt"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("Need 40 boxes of gloves", encoding="utf-8")
    run_pipeline(path, FakeLLM(_extracted(), list(AGENT_TURNS)), store, load_buyer_config(), TODAY)
    return store.load("PR-26-9001")


REDRAFT = [
    _turn(
        "draft_rfq",
        supplier_ids=["SUP-029", "SUP-030"],
        message_body="Estimados, favor de incluir certificado EN 455.",
    ),
    _turn("submit_rfq_for_approval"),
]


# --- RFQ: request changes -------------------------------------------------------------------


def test_rfq_changes_rerun_the_agent_with_the_comment_and_the_previous_draft(store):
    case = _pending(store)
    llm = AgentLLM(list(REDRAFT), final="Removed SUP-026 and asked for EN 455.")
    case = request_rfq_changes(
        case,
        "Remove Ferretería and ask for EN 455",
        "Alexis",
        llm,
        store,
        load_buyer_config(),
        TODAY,
    )
    assert case.state == CaseState.RFQ_PENDING_APPROVAL and case.approval is None
    assert case.current_rfq.supplier_ids == ["SUP-029", "SUP-030"]
    brief = llm.briefs[0]
    assert "Remove Ferretería and ask for EN 455" in brief  # the buyer's comment
    assert "SUP-026" in brief and "Estimados..." in brief  # the previous draft
    change = case.change_requests[-1]
    assert (change.target, change.by, change.previous_supplier_ids) == (
        "RFQ",
        "Alexis",
        ["SUP-026", "SUP-029"],
    )
    assert change.note == "Removed SUP-026 and asked for EN 455."
    assert store.read_audit("PR-26-9001")[-1].event == "rfq_awaiting_buyer_approval"


def test_the_agent_can_keep_items_and_explain(store):
    case = _pending(store)
    keep = [
        _turn("draft_rfq", supplier_ids=["SUP-026", "SUP-029"], message_body="Estimados..."),
        _turn("submit_rfq_for_approval"),
    ]
    note = "Quantities come from the request: use Correct the request."
    case = request_rfq_changes(
        case,
        "Make it 60 boxes",
        "Alexis",
        AgentLLM(keep, final=note),
        store,
        load_buyer_config(),
        TODAY,
    )
    assert case.current_rfq.items[0].quantity == 40
    assert case.change_requests[-1].note == note


def test_rfq_changes_need_a_comment_and_a_pending_rfq(store):
    case = _pending(store)
    with pytest.raises(RfqError, match="comment"):
        request_rfq_changes(case, "  ", "Alexis", AgentLLM([]), store, load_buyer_config(), TODAY)
    case.state = CaseState.RFQ_SENT
    with pytest.raises(RfqError, match="RFQ_PENDING_APPROVAL"):
        request_rfq_changes(case, "x", "Alexis", AgentLLM([]), store, load_buyer_config(), TODAY)


def test_an_agent_failure_leaves_the_case_drafting_with_the_request_recorded(store):
    case = _pending(store)
    with pytest.raises(Exception, match="without submitting"):
        request_rfq_changes(
            case,
            "Remove one",
            "Alexis",
            AgentLLM([], final="I cannot."),
            store,
            load_buyer_config(),
            TODAY,
        )
    case = store.load("PR-26-9001")
    assert case.state == CaseState.RFQ_DRAFTING and case.change_requests


# --- PO: request changes / another supplier -----------------------------------------------------


class CoverLLM:
    def __init__(self):
        self.briefs = []

    def extract(self, system_prompt, user_text, output_model):
        assert output_model is PoCoverRevision
        self.briefs.append(user_text)
        return PoCoverRevision(
            body="Estimados, favor de entregar en el andén 3.",
            note="Prices come from the quote and were not changed.",
        )


def test_po_changes_only_rewrite_the_cover_message(po_store):  # noqa: F811
    case = _drafted(po_store)
    before = case.current_po
    llm = CoverLLM()
    case = request_po_changes(case, "Mention dock 3 and lower the price", "Alexis", llm, po_store)
    after = case.current_po
    assert after.message_body == "Estimados, favor de entregar en el andén 3."
    assert after.model_dump(exclude={"message_body", "author"}) == before.model_dump(
        exclude={"message_body", "author"}
    )
    assert len(case.po_versions) == 2 and case.po_approval is None
    assert case.state == CaseState.PO_PENDING_APPROVAL
    assert "Mention dock 3" in llm.briefs[0] and before.message_body in llm.briefs[0]
    assert case.change_requests[-1].note.startswith("Prices come from the quote")


def test_choose_another_supplier_goes_back_to_the_comparison(po_store):  # noqa: F811
    case = choose_another_supplier(_drafted(po_store), "Alexis", po_store)
    assert case.state == CaseState.COMPARISON_READY
    assert case.selection is None and case.po_versions == []


# --- Correct the request (buyer) ------------------------------------------------------------------


def test_buyer_edits_the_request_and_the_agent_redrafts(store):
    _pending(store)
    edit = RequestEdit(items=[ItemEdit(item=1, quantity="60")], required_by="2026-12-22")
    case = correct_request(
        store.load("PR-26-9001"),
        edit,
        "Alexis",
        AgentLLM(list(AGENT_TURNS)),
        store,
        load_buyer_config(),
        TODAY,
    )
    assert case.purchase_request.items[0].quantity == 60
    assert str(case.purchase_request.required_by) == "2026-12-22"
    assert case.request_history[-1].items[0].quantity == 40
    assert case.state == CaseState.RFQ_PENDING_APPROVAL  # drafted again: approve again
    assert case.current_rfq.items[0].quantity == 60
    record = case.follow_ups[-1]
    assert record.status == FollowUpStatus.APPLIED and record.source == "Correction by Alexis"


def test_marking_the_requisition_approved_needs_evidence_and_unblocks_the_case(store):
    case = _pending(store)
    case.purchase_request = case.purchase_request.model_copy(
        update={"requisition_approval": ApprovalStatus.PENDING}
    )
    case.decision = case.decision.model_copy(update={"action": NextAction.HOLD_FOR_APPROVAL})
    case.state, case.rfq_versions = CaseState.INTAKE_DONE, []
    store.save(case)
    with pytest.raises(RfqError, match="note"):
        correct_request(
            case,
            RequestEdit(requisition_approval="APPROVED"),
            "Alexis",
            AgentLLM([]),
            store,
            load_buyer_config(),
            TODAY,
        )
    edit = RequestEdit(
        requisition_approval="APPROVED",
        approval_note="Approved by the plant manager, email of 8 Dec",
    )
    case = correct_request(
        store.load("PR-26-9001"),
        edit,
        "Alexis",
        AgentLLM(list(AGENT_TURNS)),
        store,
        load_buyer_config(),
        TODAY,
    )
    assert case.decision.action == NextAction.RFQ
    assert case.state == CaseState.RFQ_PENDING_APPROVAL
    assert "plant manager" in case.follow_ups[-1].detail


@pytest.mark.parametrize(
    ("edit", "match"),
    [
        (RequestEdit(items=[ItemEdit(item=1, quantity="-5")]), "quantity"),
        (RequestEdit(items=[ItemEdit(item=3, quantity="5")]), "item 3"),
        (RequestEdit(required_by="next week"), "date"),
        (RequestEdit(delivery_site="Monterrey", approval_note="Alex"), "APPROVED"),
        (RequestEdit(), "Nothing to change"),
    ],
)
def test_invalid_edits_are_refused_and_nothing_changes(store, edit, match):
    case = _pending(store)
    with pytest.raises(RfqError, match=match):
        correct_request(case, edit, "Alexis", AgentLLM([]), store, load_buyer_config(), TODAY)
    assert store.load("PR-26-9001").purchase_request.items[0].quantity == 40


def test_no_correction_after_the_rfq_is_sent(store):
    case = _pending(store)
    case.state = CaseState.RFQ_SENT
    store.save(case)
    with pytest.raises(RfqError, match="RFQ was already sent"):
        correct_request(
            case,
            RequestEdit(items=[ItemEdit(item=1, quantity="60")]),
            "Alexis",
            AgentLLM([]),
            store,
            load_buyer_config(),
            TODAY,
        )


def test_a_corrected_document_applies_to_this_case_even_without_its_id(store):
    _pending(store)
    follow_up = ExtractedFollowUp(
        kind="CORRECTION",
        summary="Quantity is 60 boxes",
        changes=[ExtractedChange(field="quantity", item=1, value="60")],
    )
    doc = InboundDocument(
        source_format="txt",
        file_name="corrected.txt",
        text="Correction: we need 60 boxes of gloves.",
    )
    record = correct_request_from_document(
        store.load("PR-26-9001"),
        doc,
        "Alexis",
        AgentLLM(list(AGENT_TURNS), follow_up=follow_up),
        store,
        load_buyer_config(),
        TODAY,
    )
    assert record.status == FollowUpStatus.APPLIED
    assert store.load("PR-26-9001").purchase_request.items[0].quantity == 60


# --- API ---------------------------------------------------------------------------------------


def _client(store, llm):
    from fastapi.testclient import TestClient

    from procurement_agent.server import create_app

    return TestClient(
        create_app(
            store=store, config=load_buyer_config(), llm_factory=lambda: llm, today=lambda: TODAY
        )
    )


def test_api_request_rfq_changes(store):
    _pending(store)
    client = _client(store, AgentLLM(list(REDRAFT), final="Removed one supplier."))
    assert (
        client.post("/api/cases/PR-26-9001/request-rfq-changes", json={"comment": ""}).status_code
        == 409
    )
    assert (
        client.post(
            "/api/cases/PR-26-9001/request-rfq-changes", json={"comment": "Remove Ferretería"}
        ).status_code
        == 200
    )
    case = store.load("PR-26-9001")
    assert case.state == CaseState.RFQ_PENDING_APPROVAL and len(case.change_requests) == 1
    detail = client.get("/api/cases/PR-26-9001").json()
    assert detail["can_correct"] and detail["case"]["change_requests"][0]["note"]


def test_api_correct_request_validates_before_starting(store):
    _pending(store)
    client = _client(store, AgentLLM(list(AGENT_TURNS)))
    bad = client.post(
        "/api/cases/PR-26-9001/correct", json={"items": [{"item": 1, "quantity": "0"}]}
    )
    assert bad.status_code == 409 and "quantity" in bad.json()["detail"]
    ok = client.post(
        "/api/cases/PR-26-9001/correct", json={"items": [{"item": 1, "quantity": "60"}]}
    )
    assert ok.status_code == 200
    assert store.load("PR-26-9001").purchase_request.items[0].quantity == 60


def test_api_po_changes_and_another_supplier(po_store):  # noqa: F811
    case = _drafted(po_store)
    client = _client(po_store, CoverLLM())
    assert (
        client.post(
            f"/api/cases/{case.case_id}/request-po-changes", json={"comment": "Mention dock 3"}
        ).status_code
        == 200
    )
    assert len(po_store.load(case.case_id).po_versions) == 2
    assert client.post(f"/api/cases/{case.case_id}/choose-another-supplier").status_code == 200
    assert po_store.load(case.case_id).state == CaseState.COMPARISON_READY


# --- Specification gaps (CLARIFY) -----------------------------------------------------------------


def _clarify_case(store):
    case = _pending(store)
    case.purchase_request = case.purchase_request.model_copy(update={"spec_gaps": ["size TBD"]})
    case.decision = case.decision.model_copy(update={"action": NextAction.CLARIFY})
    case.state, case.rfq_versions = CaseState.INTAKE_DONE, []
    store.save(case)
    return case


def test_answering_a_gap_in_the_specifications_unblocks_a_clarify_case(store):
    case = _clarify_case(store)
    with pytest.raises(RfqError, match="Write the answer"):
        correct_request(
            case,
            RequestEdit(resolved_gaps=["size TBD"], required_by="2026-12-22"),
            "Alexis",
            AgentLLM([]),
            store,
            load_buyer_config(),
            TODAY,
        )
    with pytest.raises(RfqError, match="Not an open"):
        correct_request(
            case,
            RequestEdit(
                items=[ItemEdit(item=1, specifications="Size M")], resolved_gaps=["color TBD"]
            ),
            "Alexis",
            AgentLLM([]),
            store,
            load_buyer_config(),
            TODAY,
        )
    edit = RequestEdit(
        items=[ItemEdit(item=1, specifications="Size M")], resolved_gaps=["size TBD"]
    )
    case = correct_request(
        case, edit, "Alexis", AgentLLM(list(AGENT_TURNS)), store, load_buyer_config(), TODAY
    )
    assert case.purchase_request.spec_gaps == []
    assert case.decision.action == NextAction.RFQ and case.state == CaseState.RFQ_PENDING_APPROVAL


def test_a_requester_answer_by_document_clears_the_gap_only_with_a_spec_change(store):
    _clarify_case(store)
    answer = ExtractedFollowUp(
        kind="CORRECTION",
        summary="Size is M",
        changes=[ExtractedChange(field="specifications", item=1, value="Size M")],
        resolved_gaps=["size TBD", "made-up gap"],
    )
    doc = InboundDocument(source_format="txt", file_name="answer.txt", text="The size is M.")
    correct_request_from_document(
        store.load("PR-26-9001"),
        doc,
        "Alexis",
        AgentLLM(list(AGENT_TURNS), follow_up=answer),
        store,
        load_buyer_config(),
        TODAY,
    )
    case = store.load("PR-26-9001")
    assert case.purchase_request.spec_gaps == [] and case.decision.action == NextAction.RFQ
