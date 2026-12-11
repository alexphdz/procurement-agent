"""Phase 17: buyer chat with the central agent (read tools, proposals confirmed by the buyer)."""

from datetime import date

import pytest
from test_pipeline import AGENT_TURNS, FakeLLM, _extracted, _turn

from procurement_agent.chat.actions import confirm_proposal, run_proposal
from procurement_agent.chat.agent import run_chat_turn
from procurement_agent.chat.store import ChatStore
from procurement_agent.chat.tools import execute_chat_tool
from procurement_agent.config import load_buyer_config
from procurement_agent.llm.client import LLMTurn
from procurement_agent.models.chat import ProposalStatus
from procurement_agent.models.rfq import CaseState
from procurement_agent.store import CaseStore
from procurement_agent.tools.rfq import RfqError
from procurement_agent.workflow.pipeline import run_pipeline

TODAY = date(2026, 12, 4)


@pytest.fixture
def store(tmp_path):
    return CaseStore(tmp_path)


@pytest.fixture
def pending(store):
    path = store.root / "request.txt"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("Need 40 boxes of gloves", encoding="utf-8")
    run_pipeline(path, FakeLLM(_extracted(), list(AGENT_TURNS)), store, load_buyer_config(), TODAY)
    return store.load("PR-26-9001")


class ChatLLM:
    """Plays the chat agent with scripted turns; records what it was given."""

    def __init__(self, turns, final="Done."):
        self.turns, self.final, self.calls = list(turns), final, []

    def run_turn(self, system_prompt, messages, tools):
        self.calls.append((messages, [t["name"] for t in tools]))
        return self.turns.pop(0) if self.turns else LLMTurn(content=[], text=self.final)

    def extract(self, *args):  # not used by the chat itself
        raise AssertionError("unexpected")


def _chat(store, llm, text, focus=None):
    return run_chat_turn(text, focus, llm, store, load_buyer_config(), TODAY)


# --- Read tools ------------------------------------------------------------------------------


def test_list_cases_says_what_needs_the_buyer(store, pending):
    out = execute_chat_tool("list_cases", {}, store, load_buyer_config(), TODAY, ChatStore(store))
    row = out.output["cases"][0]
    assert row["case_id"] == "PR-26-9001" and row["needs_you"] == "Approve the RFQ"


def test_get_case_is_structured_and_has_no_raw_emails(store, pending):
    out = execute_chat_tool(
        "get_case", {"case_id": "PR-26-9001"}, store, load_buyer_config(), TODAY, ChatStore(store)
    ).output
    assert out["rfq"]["suppliers"][0]["name"] and out["state"] == "RFQ_PENDING_APPROVAL"
    assert "payload" not in str(out) and "body" not in out.get("rfq", {})
    assert "allowed_actions" in out and "propose_rfq_changes" in out["allowed_actions"]


def test_unknown_case_is_an_error_the_agent_can_read(store):
    out = execute_chat_tool(
        "get_case", {"case_id": "PR-NOPE"}, store, load_buyer_config(), TODAY, ChatStore(store)
    )
    assert out.is_error and "not found" in out.output


# --- The conversation ------------------------------------------------------------------------


def test_answer_with_read_tools_is_saved_in_the_history(store, pending):
    llm = ChatLLM([_turn("list_cases")], final="PR-26-9001 waits for your RFQ approval.")
    _chat(store, llm, "¿Qué tengo pendiente?")
    history = ChatStore(store).messages()
    assert [m.role for m in history] == ["buyer", "agent"]
    assert history[-1].text == "PR-26-9001 waits for your RFQ approval."
    assert "approve" not in " ".join(llm.calls[0][1])  # no approval/sending tools exist


def test_focus_is_given_to_the_agent(store, pending):
    llm = ChatLLM([], final="ok")
    _chat(store, llm, "¿Cómo va?", focus="PR-26-9001")
    assert "PR-26-9001" in str(llm.calls[0][0][-1]["content"])
    assert ChatStore(store).messages()[0].focus == "PR-26-9001"


def test_a_proposal_changes_nothing_until_confirmed(store, pending):
    llm = ChatLLM(
        [_turn("propose_rfq_changes", case_id="PR-26-9001", comment="Remove Ferretería")],
        final="Confirm to redo the RFQ.",
    )
    _chat(store, llm, "Quita a Ferretería", focus="PR-26-9001")
    proposal = ChatStore(store).messages()[-2].proposal  # card, then the agent's text
    assert proposal.status == ProposalStatus.PENDING and proposal.case_id == "PR-26-9001"
    assert "Remove Ferretería" in proposal.summary
    assert store.load("PR-26-9001").change_requests == []  # nothing happened yet


def test_an_invalid_proposal_is_refused_at_creation(store, pending):
    llm = ChatLLM([_turn("propose_po_changes", case_id="PR-26-9001", comment="x")])
    _chat(store, llm, "cambia la OC")
    assert not any(m.proposal for m in ChatStore(store).messages())
    tool_result = llm.calls[1][0][-1]["content"][0]
    assert tool_result["is_error"] and "PO_PENDING_APPROVAL" in tool_result["content"]


# --- Confirming ------------------------------------------------------------------------------


def _proposal(store, pending, comment="Remove Ferretería"):
    llm = ChatLLM([_turn("propose_rfq_changes", case_id="PR-26-9001", comment=comment)])
    _chat(store, llm, "Quita a Ferretería", focus="PR-26-9001")
    return next(m.proposal for m in ChatStore(store).messages() if m.proposal)


REDRAFT = [
    _turn("draft_rfq", supplier_ids=["SUP-029", "SUP-030"], message_body="Estimados."),
    _turn("submit_rfq_for_approval"),
]


def test_confirm_runs_the_action_and_posts_the_result(store, pending):
    proposal = _proposal(store, pending)
    chat = ChatStore(store)
    confirm_proposal(proposal.id, chat, store)
    run_proposal(
        proposal.id,
        "Alexis",
        chat,
        store,
        load_buyer_config(),
        FakeLLM(_extracted(), list(REDRAFT)),
        TODAY,
    )
    case = store.load("PR-26-9001")
    assert case.current_rfq.supplier_ids == ["SUP-029", "SUP-030"]
    assert case.change_requests[-1].by == "Alexis"
    last = chat.messages()[-1]
    assert last.role == "system" and last.text.startswith("✓ PR-26-9001")
    assert chat.proposal(proposal.id).status == ProposalStatus.DONE


def test_confirm_after_the_case_moved_on_is_refused(store, pending):
    proposal = _proposal(store, pending)
    case = store.load("PR-26-9001")
    case.state = CaseState.RFQ_SENT
    store.save(case)
    with pytest.raises(RfqError, match="RFQ_PENDING_APPROVAL"):
        confirm_proposal(proposal.id, ChatStore(store), store)


def test_a_cancelled_proposal_cannot_be_confirmed(store, pending):
    proposal = _proposal(store, pending)
    chat = ChatStore(store)
    chat.set_status(proposal.id, ProposalStatus.CANCELLED)
    with pytest.raises(RfqError, match="CANCELLED"):
        confirm_proposal(proposal.id, chat, store)


def test_a_failed_action_is_reported_in_the_chat(store, pending):
    proposal = _proposal(store, pending)
    chat = ChatStore(store)
    confirm_proposal(proposal.id, chat, store)
    run_proposal(
        proposal.id, "Alexis", chat, store, load_buyer_config(), FakeLLM(_extracted(), []), TODAY
    )  # the agent never submits
    assert chat.messages()[-1].text.startswith("✗ PR-26-9001")
    assert chat.proposal(proposal.id).status == ProposalStatus.FAILED


# --- API ---------------------------------------------------------------------------------------


class Both(ChatLLM):
    """Chat turns first, then the RFQ agent's turns when the proposal runs."""

    def __init__(self, chat_turns, agent_turns):
        super().__init__(
            chat_turns + [LLMTurn(content=[], text="Confirm to redo it.")] + agent_turns
        )


def _client(store, llm):
    from fastapi.testclient import TestClient

    from procurement_agent.server import create_app

    return TestClient(
        create_app(
            store=store, config=load_buyer_config(), llm_factory=lambda: llm, today=lambda: TODAY
        )
    )


def test_api_chat_proposal_confirm_and_result(store, pending):
    llm = Both(
        [_turn("propose_rfq_changes", case_id="PR-26-9001", comment="Remove Ferretería")], REDRAFT
    )
    client = _client(store, llm)
    assert (
        client.post(
            "/api/chat", json={"text": "Quita a Ferretería", "focus": "PR-26-9001"}
        ).status_code
        == 200
    )
    history = client.get("/api/chat?focus=PR-26-9001").json()
    assert not history["thinking"]
    assert client.get("/api/chat").json()["messages"] == []  # another conversation
    proposal = next(m["proposal"] for m in history["messages"] if m["proposal"])
    assert client.post(f"/api/chat/proposals/{proposal['id']}/confirm").status_code == 200
    messages = client.get("/api/chat?focus=PR-26-9001").json()["messages"]
    assert messages[-1]["text"].startswith("✓ PR-26-9001")
    assert client.post("/api/chat/new", json={"focus": "PR-26-9001"}).status_code == 200
    assert client.get("/api/chat?focus=PR-26-9001").json()["messages"] == []
    assert client.post(f"/api/chat/proposals/{proposal['id']}/confirm").status_code == 409
    assert client.post(f"/api/chat/proposals/{proposal['id']}/cancel").status_code == 409


def test_api_chat_errors_are_shown_not_lost(store):
    class Broken(ChatLLM):
        def run_turn(self, *args):
            raise RuntimeError("API down")

    client = _client(store, Broken([]))
    client.post("/api/chat", json={"text": "hola"})
    history = client.get("/api/chat").json()
    assert history["messages"][-1]["text"].startswith("✗ The agent could not answer")
    assert not history["thinking"]
    assert client.post("/api/chat", json={"text": " "}).status_code == 400


# --- Conversations (UI-06) ---------------------------------------------------------------------


def test_each_case_has_its_own_conversation_and_the_buyer_can_start_over(store, pending):
    from procurement_agent.chat.store import NEW_CONVERSATION, conversation

    chat = ChatStore(store)
    chat.add("buyer", "about all cases")
    chat.add("buyer", "about the gloves", focus="PR-26-9001")
    llm = ChatLLM([], final="ok")
    _chat(store, llm, "¿Cómo va?", focus="PR-26-9001")
    given = str(llm.calls[0][0])
    assert "about the gloves" in given and "about all cases" not in given

    chat.add("system", NEW_CONVERSATION, focus="PR-26-9001")
    llm = ChatLLM([], final="ok")
    _chat(store, llm, "¿Y ahora?", focus="PR-26-9001")
    assert "about the gloves" not in str(llm.calls[0][0])
    shown = conversation(chat.messages(), "PR-26-9001")
    assert [m.text for m in shown] == ["¿Y ahora?", "ok"]
    assert [m.text for m in conversation(chat.messages(), None)] == ["about all cases"]


def test_old_messages_are_not_given_as_context(store, pending):
    from datetime import timedelta

    from procurement_agent.models.rfq import utc_now

    chat = ChatStore(store)
    chat.add("buyer", "yesterday's question")
    with chat._locked() as messages:
        messages[-1].at = utc_now() - timedelta(days=1)
    llm = ChatLLM([], final="ok")
    _chat(store, llm, "hoy")
    assert "yesterday's question" not in str(llm.calls[0][0])
