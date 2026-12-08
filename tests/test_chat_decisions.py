# ruff: noqa: F811 (pytest fixtures shared from other test modules)
"""Phase 17b: decision cards in the chat (approve RFQ/PO, choose supplier, send questions) and
case files. The card shows code-built facts; the buyer's click is the decision, bound to the
content shown (a changed draft expires the card)."""

import pytest
from test_chat import REDRAFT, TODAY, ChatLLM, _chat, pending, store  # noqa: F401
from test_comparison_workflow import SUP_026, SUP_029, _receive
from test_comparison_workflow import sent_case as compared_base  # noqa: F401
from test_pipeline import FakeLLM, _extracted, _turn
from test_purchase_order import FakeLLM as PoLLM
from test_purchase_order import _drafted

from procurement_agent.chat.actions import confirm_proposal, run_proposal
from procurement_agent.chat.store import ChatStore
from procurement_agent.config import load_buyer_config
from procurement_agent.models.chat import ProposalStatus
from procurement_agent.models.rfq import CaseState
from procurement_agent.tools.rfq import RfqError
from procurement_agent.workflow.changes import request_rfq_changes


def _card(store, case_id, tool="show_decision_card"):
    _chat(store, ChatLLM([_turn(tool, case_id=case_id)]), "muéstramelo")
    return next(m.proposal for m in reversed(ChatStore(store).messages()) if m.proposal)


def _decide(store, card, llm=None, **decision):
    chat = ChatStore(store)
    confirm_proposal(card.id, chat, store, decision)
    run_proposal(card.id, "Alexis", chat, store, load_buyer_config(), llm, TODAY)
    return store.load(card.case_id)


def test_rfq_card_shows_code_facts_and_the_click_approves_and_sends(store, pending):  # noqa: F811
    card = _card(store, "PR-26-9001")
    assert (card.kind, card.action) == ("decision", "approve_rfq")
    assert [s["id"] for s in card.facts["suppliers"]] == ["SUP-026", "SUP-029"]
    assert card.facts["items"][0]["quantity"] == 40 and card.facts["message"]
    case = _decide(store, card)
    assert case.state == CaseState.RFQ_SENT and case.approval.decided_by == "Alexis"
    assert ChatStore(store).messages()[-1].text.startswith("✓ PR-26-9001")


def test_a_card_expires_if_the_draft_changed_after_it_was_shown(store, pending):  # noqa: F811
    card = _card(store, "PR-26-9001")
    request_rfq_changes(
        store.load("PR-26-9001"),
        "Remove one",
        "Alexis",
        FakeLLM(_extracted(), list(REDRAFT)),
        store,
        load_buyer_config(),
        TODAY,
    )
    with pytest.raises(RfqError, match="changed"):
        confirm_proposal(card.id, ChatStore(store), store, {})
    assert ChatStore(store).proposal(card.id).status == ProposalStatus.EXPIRED
    assert store.load("PR-26-9001").state == CaseState.RFQ_PENDING_APPROVAL  # nothing approved


@pytest.fixture
def compared(store, compared_base):  # noqa: F811
    _receive(store, SUP_026, price="250")
    _receive(store, SUP_029, price="240")  # rank 1
    return store.load("PR-26-9001")


def test_choose_card_needs_the_buyers_reason_for_another_rank(store, compared):
    card = _card(store, "PR-26-9001")
    assert card.action == "choose_supplier"
    assert [r["supplier_id"] for r in card.facts["rows"]][:2] == ["SUP-029", "SUP-026"]
    with pytest.raises(RfqError, match="reason"):
        confirm_proposal(card.id, ChatStore(store), store, {"supplier_id": "SUP-026"})
    llm = PoLLM()
    case = _decide(store, card, llm, supplier_id="SUP-026", reason="Better service history")
    assert case.selection.reason == "Better service history"
    assert case.state == CaseState.PO_PENDING_APPROVAL


def test_po_card_has_the_draft_link_and_the_click_approves_and_sends(store):  # noqa: F811
    case = _drafted(store)
    card = _card(store, case.case_id)
    assert card.action == "approve_po" and card.facts["total"] == case.current_po.total
    assert card.facts["draft_url"].endswith("/po-draft?format=PDF")
    assert _decide(store, card).state == CaseState.PO_SENT


def test_files_card_lists_the_case_documents(store, compared):
    card = _card(store, "PR-26-9001", tool="show_files")
    assert card.kind == "files" and card.facts["files"][0]["name"].endswith(".xlsx")
    assert card.facts["files"][0]["url"].startswith("/api/cases/PR-26-9001/files/")


def test_no_card_when_there_is_nothing_to_decide(store, pending):  # noqa: F811
    case = store.load("PR-26-9001")
    case.state = CaseState.RFQ_SENT
    store.save(case)
    llm = ChatLLM([_turn("show_decision_card", case_id="PR-26-9001")])
    _chat(store, llm, "apruébalo")
    result = llm.calls[1][0][-1]["content"][0]
    assert result["is_error"] and "nothing to decide" in result["content"]


def test_api_decision_with_the_buyers_choice(store, compared):
    from fastapi.testclient import TestClient

    from procurement_agent.server import create_app

    card = _card(store, "PR-26-9001")
    client = TestClient(
        create_app(
            store=store,
            config=load_buyer_config(),
            llm_factory=lambda: PoLLM(),
            today=lambda: TODAY,
        )
    )
    refused = client.post(f"/api/chat/proposals/{card.id}/confirm", json={"supplier_id": "SUP-026"})
    assert refused.status_code == 409 and "reason" in refused.json()["detail"]
    ok = client.post(f"/api/chat/proposals/{card.id}/confirm", json={"supplier_id": "SUP-029"})
    assert ok.status_code == 200
    assert store.load("PR-26-9001").state == CaseState.PO_PENDING_APPROVAL
