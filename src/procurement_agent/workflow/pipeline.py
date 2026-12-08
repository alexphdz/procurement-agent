"""The automatic flow, as one call: intake → (if RFQ) agent drafts and submits for approval.
And the step after the human gate: approval → send. Used by the CLI and the sandbox."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from procurement_agent.agent.rfq_agent import AgentError, run_rfq_agent
from procurement_agent.config import BuyerConfig
from procurement_agent.llm.client import LLM, AgentLLM
from procurement_agent.models import InboundDocument, NextAction
from procurement_agent.models.rfq import Case, ToolCall
from procurement_agent.store import CaseStore
from procurement_agent.tools.rfq import send_rfq
from procurement_agent.workflow.approvals import approve_rfq
from procurement_agent.workflow.intake import intake_document, intake_file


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
    return _continue_with_agent(case, llm, store, config, today, on_step, on_tool_call)


def run_document_pipeline(
    doc: InboundDocument,
    llm: LLM | AgentLLM,
    store: CaseStore,
    config: BuyerConfig,
    today: date,
    source: str = "",
    on_case: Callable[[Case], None] = lambda case: None,
    on_tool_call: Callable[[ToolCall], None] = lambda call: None,
) -> PipelineResult:
    """Same as run_pipeline, for a document that did not come from a file (an email).
    `on_case` is called once the case exists (before the agent starts)."""
    case = intake_document(doc, llm, store, source=source)
    on_case(case)
    return _continue_with_agent(case, llm, store, config, today, on_tool_call=on_tool_call)


def _continue_with_agent(
    case: Case,
    llm: LLM | AgentLLM,
    store: CaseStore,
    config: BuyerConfig,
    today: date,
    on_step: Callable[[str], None] = lambda step: None,
    on_tool_call: Callable[[ToolCall], None] = lambda call: None,
) -> PipelineResult:
    if case.decision.action == NextAction.CLARIFY:
        draft_questions_safely(case, llm, store, config)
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


def draft_questions_safely(case: Case, llm, store: CaseStore, config: BuyerConfig) -> None:
    """Draft the questions to the requester; a failure is recorded, never blocks the case."""
    from procurement_agent.tools.rfq import save_with_audit
    from procurement_agent.workflow.questions import draft_questions

    try:
        draft_questions(case, llm, store, config)
    except Exception as error:  # the buyer can still correct the request by hand
        save_with_audit(case, store, "system", "questions_draft_failed", error=str(error)[:300])
