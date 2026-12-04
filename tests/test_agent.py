"""Tool registry and the RFQ agent loop, driven by a scripted fake LLM (no API calls)."""

from datetime import UTC, date, datetime

import pytest

from procurement_agent.agent.rfq_agent import AgentError, run_rfq_agent
from procurement_agent.config import load_buyer_config
from procurement_agent.llm.client import LLMTurn, ToolCallRequest
from procurement_agent.models import ActionDecision, NextAction, PurchaseRequest
from procurement_agent.models.rfq import Case, CaseState
from procurement_agent.store import CaseStore
from procurement_agent.tools import registry
from procurement_agent.tools.registry import ToolContext
from procurement_agent.tools.rfq import RfqError

TODAY = date(2026, 12, 4)


@pytest.fixture
def store(tmp_path):
    return CaseStore(tmp_path)


@pytest.fixture
def ctx(store):
    return ToolContext(store=store, config=load_buyer_config(), today=TODAY)


def _case(action=NextAction.RFQ) -> Case:
    return Case(
        case_id="PR-26-9001",
        created_at=datetime(2026, 12, 4, tzinfo=UTC),
        purchase_request=PurchaseRequest.model_validate(
            {
                "source_format": "txt",
                "request_id": "PR-26-9001",
                "requisition_approval": "APPROVED",
                "delivery_site": "Monterrey / Plant 02",
                "items": [{"description": "Nitrile gloves", "quantity": 40, "unit": "BOX"}],
                "required_by": "2026-12-20",
            }
        ),
        decision=ActionDecision(action=action),
    )


def _call(name, **tool_input) -> ToolCallRequest:
    return ToolCallRequest(id=f"call-{name}", name=name, input=tool_input)


def _turn(*calls, text="") -> LLMTurn:
    content = [{"type": "tool_use", "id": c.id, "name": c.name, "input": c.input} for c in calls]
    return LLMTurn(content=content, tool_calls=list(calls), text=text, stop_reason="tool_use")


def _final(text="Done.") -> LLMTurn:
    return LLMTurn(
        content=[{"type": "text", "text": text}], tool_calls=[], text=text, stop_reason="end_turn"
    )


class ScriptedLLM:
    """Plays back the scripted turns and records which tools were offered on each turn."""

    def __init__(self, *turns):
        self.turns = list(turns)
        self.offered = []
        self.messages = []

    def run_turn(self, system_prompt, messages, tools):
        self.offered.append(sorted(t["name"] for t in tools))
        self.messages = messages
        return self.turns.pop(0)


HAPPY = [
    _turn(_call("search_suppliers", category="safety_ppe")),
    _turn(_call("draft_rfq", supplier_ids=["SUP-026", "SUP-029"], message_body="Please quote.")),
    _turn(_call("submit_rfq_for_approval")),
]


# --- Registry -----------------------------------------------------------------------------------


def test_drafting_state_exposes_exactly_three_tools():
    names = [spec.name for spec in registry.tools_for(CaseState.RFQ_DRAFTING)]
    assert names == ["search_suppliers", "draft_rfq", "submit_rfq_for_approval"]


@pytest.mark.parametrize("state", [s for s in CaseState if s != CaseState.RFQ_DRAFTING])
def test_other_states_expose_no_tools(state):
    assert registry.tools_for(state) == []


def test_human_actions_and_sending_are_never_agent_tools():
    forbidden = {"approve_rfq", "reject_rfq", "edit_rfq", "send_rfq", "approve", "send"}
    assert forbidden.isdisjoint(registry.TOOLS)


def test_api_tools_carry_name_description_and_schema():
    tools = registry.api_tools(CaseState.RFQ_DRAFTING)
    search = next(t for t in tools if t["name"] == "search_suppliers")
    assert search["description"]
    assert "safety_ppe" in str(search["input_schema"])  # closed category list is in the schema


def test_tool_not_allowed_in_state_is_an_error_result(store, ctx):
    outcome = registry.execute("send_rfq", {}, _case(), ctx)
    assert outcome.is_error and "not available" in outcome.output


def test_invalid_tool_input_is_an_error_result(store, ctx):
    case = _case()
    case.state = CaseState.RFQ_DRAFTING
    outcome = registry.execute("search_suppliers", {"category": "rocket_fuel"}, case, ctx)
    assert outcome.is_error


# --- Agent loop ---------------------------------------------------------------------------------


def test_agent_searches_drafts_and_submits(store, ctx):
    llm = ScriptedLLM(*HAPPY, _final("Submitted for approval."))
    case = run_rfq_agent(_case(), llm, store, ctx.config, today=TODAY)

    assert case.state == CaseState.RFQ_PENDING_APPROVAL
    assert [c.tool for c in case.agent_trajectory] == [
        "search_suppliers",
        "draft_rfq",
        "submit_rfq_for_approval",
    ]
    assert not any(c.is_error for c in case.agent_trajectory)
    assert case.current_rfq.supplier_ids == ["SUP-026", "SUP-029"]
    assert store.load(case.case_id).state == CaseState.RFQ_PENDING_APPROVAL
    assert llm.offered[0] == ["draft_rfq", "search_suppliers", "submit_rfq_for_approval"]


def test_agent_recovers_from_a_tool_error(store, ctx):
    llm = ScriptedLLM(
        HAPPY[0],
        _turn(_call("draft_rfq", supplier_ids=["SUP-026", "SUP-001"], message_body="Hi")),  # bad
        HAPPY[1],
        HAPPY[2],
        _final(),
    )
    case = run_rfq_agent(_case(), llm, store, ctx.config, today=TODAY)
    assert case.state == CaseState.RFQ_PENDING_APPROVAL
    assert [c.is_error for c in case.agent_trajectory] == [False, True, False, False]


def test_agent_cannot_send_even_if_it_asks(store, ctx):
    llm = ScriptedLLM(HAPPY[0], _turn(_call("send_rfq")), HAPPY[1], HAPPY[2], _final())
    case = run_rfq_agent(_case(), llm, store, ctx.config, today=TODAY)
    assert case.agent_trajectory[1].is_error
    assert case.state == CaseState.RFQ_PENDING_APPROVAL
    assert not store.outbox_dir.exists()


def test_agent_stopping_without_submitting_fails_visibly(store, ctx):
    llm = ScriptedLLM(HAPPY[0], _final("Not enough suppliers."))
    with pytest.raises(AgentError, match="without submitting"):
        run_rfq_agent(_case(), llm, store, ctx.config, today=TODAY)
    stored = store.load("PR-26-9001")
    assert stored.state == CaseState.RFQ_DRAFTING
    assert stored.agent_note == "Not enough suppliers."
    assert store.read_audit("PR-26-9001")[-1].event == "agent_failed"


def test_agent_step_limit(store, ctx):
    llm = ScriptedLLM(*[HAPPY[0]] * 20)
    with pytest.raises(AgentError, match="steps"):
        run_rfq_agent(_case(), llm, store, ctx.config, today=TODAY)


def test_agent_only_runs_for_rfq_requests(store, ctx):
    with pytest.raises(RfqError):
        run_rfq_agent(
            _case(action=NextAction.CLARIFY), ScriptedLLM(), store, ctx.config, today=TODAY
        )


def test_agent_brief_contains_request_but_rfq_data_comes_from_code(store, ctx):
    llm = ScriptedLLM(*HAPPY, _final())
    run_rfq_agent(_case(), llm, store, ctx.config, today=TODAY)
    brief = llm.messages[0]["content"]
    assert "Nitrile gloves" in brief and "Monterrey / Plant 02" in brief


def test_progress_callback_reports_each_tool_call(store, ctx):
    seen = []
    run_rfq_agent(
        _case(),
        ScriptedLLM(*HAPPY, _final()),
        store,
        ctx.config,
        today=TODAY,
        on_step=lambda call: seen.append(call.tool),
    )
    assert seen == ["search_suppliers", "draft_rfq", "submit_rfq_for_approval"]
