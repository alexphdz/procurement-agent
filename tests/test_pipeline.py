from datetime import date

import pytest

from procurement_agent.config import load_buyer_config
from procurement_agent.llm.client import LLMTurn, ToolCallRequest
from procurement_agent.models.extraction import ExtractedItem, ExtractedRequest
from procurement_agent.models.rfq import CaseState
from procurement_agent.store import CaseStore
from procurement_agent.workflow.pipeline import approve_and_send, run_pipeline

TODAY = date(2026, 12, 4)


def _extracted(**overrides) -> ExtractedRequest:
    data = {
        "request_id": "PR-26-9001",
        "requested_on": "",
        "department": "Warehouse",
        "requester": "",
        "delivery_site": "Monterrey / Plant 02",
        "cost_center": "",
        "requisition_approval": "APPROVED",
        "priority": "NORMAL",
        "business_reason": "",
        "contract_reference": "",
        "items": [
            ExtractedItem(
                description="Nitrile gloves", quantity="40", unit_text="box", specifications=""
            )
        ],
        "required_by": "2026-12-20",
        "spec_gaps": [],
        "spec_suggestions": [],
    }
    return ExtractedRequest.model_validate({**data, **overrides})


def _turn(name, **tool_input) -> LLMTurn:
    call = ToolCallRequest(id=f"id-{name}", name=name, input=tool_input)
    return LLMTurn(
        content=[{"type": "tool_use", "id": call.id, "name": name, "input": tool_input}],
        tool_calls=[call],
        stop_reason="tool_use",
    )


class FakeLLM:
    def __init__(self, extracted, turns=()):
        self.extracted, self.turns = extracted, list(turns)

    def extract(self, system_prompt, user_text, output_model):
        return self.extracted

    def run_turn(self, system_prompt, messages, tools):
        return self.turns.pop(0) if self.turns else LLMTurn(content=[], text="Done.")


AGENT_TURNS = [
    _turn("search_suppliers", category="safety_ppe"),
    _turn("draft_rfq", supplier_ids=["SUP-026", "SUP-029"], message_body="Estimados..."),
    _turn("submit_rfq_for_approval"),
]


@pytest.fixture
def request_file(tmp_path):
    path = tmp_path / "request.txt"
    path.write_text("Need 40 boxes of gloves", encoding="utf-8")
    return path


def _run(request_file, store, llm, **kwargs):
    return run_pipeline(request_file, llm, store, load_buyer_config(), TODAY, **kwargs)


def test_rfq_request_runs_until_the_approval_gate(tmp_path, request_file):
    steps, calls = [], []
    result = _run(
        request_file,
        CaseStore(tmp_path),
        FakeLLM(_extracted(), AGENT_TURNS),
        on_step=steps.append,
        on_tool_call=lambda c: calls.append(c.tool),
    )
    assert result.error is None
    assert result.case.state == CaseState.RFQ_PENDING_APPROVAL
    assert steps == ["parse", "extract", "decide", "store", "agent"]
    assert calls == ["search_suppliers", "draft_rfq", "submit_rfq_for_approval"]


def test_non_rfq_request_stops_after_intake(tmp_path, request_file):
    result = _run(
        request_file,
        CaseStore(tmp_path),
        FakeLLM(_extracted(requisition_approval="CANCELLED"), AGENT_TURNS),
    )
    assert result.case.state == CaseState.INTAKE_DONE
    assert result.case.agent_trajectory == []


def test_agent_failure_is_reported_not_raised(tmp_path, request_file):
    result = _run(request_file, CaseStore(tmp_path), FakeLLM(_extracted(), AGENT_TURNS[:1]))
    assert result.case.state == CaseState.RFQ_DRAFTING
    assert "without submitting" in result.error


def test_approve_and_send(tmp_path, request_file):
    store = CaseStore(tmp_path)
    case = _run(request_file, store, FakeLLM(_extracted(), AGENT_TURNS)).case
    paths = approve_and_send(case, "Alexis", store)
    assert case.state == CaseState.RFQ_SENT
    assert len(paths) == 2
