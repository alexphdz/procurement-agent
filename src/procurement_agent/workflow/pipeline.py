"""The automatic flow, as one call: intake → (if RFQ) agent drafts and submits for approval.
And the step after the human gate: approval → send. Used by the CLI and the sandbox."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from procurement_agent.agent.rfq_agent import AgentError, run_rfq_agent
from procurement_agent.config import BuyerConfig
from procurement_agent.llm.client import LLM, AgentLLM
from procurement_agent.models import NextAction
from procurement_agent.models.rfq import Case, ToolCall
from procurement_agent.store import CaseStore
from procurement_agent.tools.rfq import send_rfq
from procurement_agent.workflow.approvals import approve_rfq
from procurement_agent.workflow.intake import intake_file


@dataclass
class PipelineResult:
    case: Case
    error: str | None = None  # the agent stopped without finishing (case stays RFQ_DRAFTING)


def run_pipeline(
    path: Path,
    llm: LLM | AgentLLM,
    store: CaseStore,
    config: BuyerConfig,
    today: date,
    replace: bool = False,
    on_step: Callable[[str], None] = lambda step: None,
    on_tool_call: Callable[[ToolCall], None] = lambda call: None,
) -> PipelineResult:
    """Everything the agent does on its own for one request, up to the human approval gate."""
    case = intake_file(path, llm, store, replace=replace, on_step=on_step)
    if case.decision.action != NextAction.RFQ:
        return PipelineResult(case)
    on_step("agent")
    try:
        case = run_rfq_agent(case, llm, store, config, today, on_step=on_tool_call)
    except AgentError as error:
        return PipelineResult(store.load(case.case_id), error=str(error))
    return PipelineResult(case)


def approve_and_send(case: Case, approver: str, store: CaseStore) -> list[Path]:
    """Human approval, then the system sends the exact approved content."""
    approve_rfq(case, approver, store)
    return send_rfq(case, store)
