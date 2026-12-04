"""RFQ agent: a hand-written tool-use loop, so every step is visible and state-gated.

Each turn: send the conversation + the tools allowed in the case's CURRENT state → the model
asks for tools → code executes them (registry) → results go back → repeat until it submits.
"""

import json
from collections.abc import Callable
from datetime import date

from procurement_agent.config import BuyerConfig
from procurement_agent.llm.client import AgentLLM, load_prompt
from procurement_agent.models.rfq import Case, CaseState, ToolCall
from procurement_agent.store import CaseStore
from procurement_agent.tools import registry
from procurement_agent.tools.registry import ToolContext
from procurement_agent.tools.rfq import save_with_audit, start_rfq_drafting

MAX_STEPS = 8  # model turns; a normal run needs 3–4


class AgentError(RuntimeError):
    """The agent stopped without finishing its job. The case stays in RFQ_DRAFTING."""


def run_rfq_agent(
    case: Case,
    llm: AgentLLM,
    store: CaseStore,
    config: BuyerConfig,
    today: date,
    on_step: Callable[[ToolCall], None] = lambda call: None,
) -> Case:
    if case.state == CaseState.INTAKE_DONE:
        start_rfq_drafting(case, store, config)  # refuses non-RFQ requests and unknown sites
    ctx = ToolContext(store=store, config=config, today=today)
    system_prompt = load_prompt("rfq_agent")
    messages: list[dict] = [{"role": "user", "content": _brief(case, config)}]

    for _ in range(MAX_STEPS):
        turn = llm.run_turn(system_prompt, messages, registry.api_tools(case.state))
        if not turn.tool_calls:
            case.agent_note = turn.text.strip() or None
            break
        messages.append({"role": "assistant", "content": turn.content})
        results = []
        for request in turn.tool_calls:
            outcome = registry.execute(request.name, request.input, case, ctx)
            call = ToolCall(
                tool=request.name,
                input=request.input,
                output=outcome.output,
                is_error=outcome.is_error,
            )
            case.agent_trajectory.append(call)
            store.save(case)
            on_step(call)
            results.append(
                {
                    "type": "tool_result",
                    "tool_use_id": request.id,
                    "content": json.dumps(outcome.output, default=str)
                    if not outcome.is_error
                    else outcome.output,
                    "is_error": outcome.is_error,
                }
            )
        messages.append({"role": "user", "content": results})
    else:
        _fail(case, store, f"Agent exceeded {MAX_STEPS} steps without finishing")

    if case.state == CaseState.RFQ_DRAFTING:
        _fail(case, store, "Agent stopped without submitting the RFQ for approval")
    store.save(case)
    return case


def _fail(case: Case, store: CaseStore, reason: str) -> None:
    save_with_audit(case, store, "agent", "agent_failed", reason=reason, note=case.agent_note)
    raise AgentError(f"{reason}. Agent said: {case.agent_note or '(nothing)'}")


def _brief(case: Case, config: BuyerConfig) -> str:
    """What the agent knows about the request. RFQ data itself is filled in by code later."""
    request = case.purchase_request
    items = "\n".join(
        f"- {item.quantity:g} {item.unit} {item.description}"
        + (f" (specifications: {item.specifications})" if item.specifications else "")
        for item in request.items
    )
    suggestions = "\n".join(f"- {s}" for s in request.spec_suggestions) or "- none"
    return (
        f"Purchase request {request.request_id or case.case_id}\n"
        f"Delivery site: {request.delivery_site} "
        f"(country {config.site_country(request.delivery_site)})\n"
        f"Required by: {request.required_by}\n"
        f"Items:\n{items}\n"
        f"Details for the buyer to confirm (suggestions):\n{suggestions}\n"
        f"Invite between {config.min_suppliers_per_rfq} and {config.max_suppliers_per_rfq} "
        f"suppliers."
    )
