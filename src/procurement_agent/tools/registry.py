"""Tool registry: how the LLM sees each tool, which tools exist in each state, and how a
tool call is executed. This is the ONLY list of tools the agent can ever call.

Human actions (approve, reject, edit) and sending are deliberately absent.
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from typing import Any

from pydantic import BaseModel, Field, ValidationError

from procurement_agent.config import BuyerConfig
from procurement_agent.models import SupplierCategory
from procurement_agent.models.rfq import Case, CaseState
from procurement_agent.store import CaseStore
from procurement_agent.tools.rfq import (
    RfqError,
    draft_rfq,
    search_suppliers_for_case,
    submit_rfq_for_approval,
)


@dataclass(frozen=True)
class ToolContext:
    store: CaseStore
    config: BuyerConfig
    today: date


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    input_model: type[BaseModel]
    handler: Callable[[Case, Any, ToolContext], dict]


@dataclass(frozen=True)
class ToolOutcome:
    output: Any  # dict on success, error message on failure
    is_error: bool = False


# --- Tool inputs: what the LLM is allowed to decide ----------------------------------------------


class SearchSuppliersInput(BaseModel):
    category: SupplierCategory = Field(
        description="The supplier category that best matches the requested items."
    )


class DraftRfqInput(BaseModel):
    supplier_ids: list[str] = Field(
        description="IDs of the suppliers to invite. Only IDs returned by search_suppliers."
    )
    message_body: str = Field(
        description="Short message to the suppliers. Do not repeat items, quantities, dates, "
        "delivery terms or currency: the system appends the exact RFQ details."
    )


class NoInput(BaseModel):
    pass


# --- Handlers: tool input → real function → JSON-able result -------------------------------------


def _search(case: Case, args: SearchSuppliersInput, ctx: ToolContext) -> dict:
    result = search_suppliers_for_case(case, args.category, ctx.store, ctx.config, ctx.today)
    return {
        "country": ctx.config.site_country(case.purchase_request.delivery_site),
        "required_by": str(case.purchase_request.required_by),
        "suppliers": [
            {"id": s.id, "name": s.name, "city": s.city, "lead_time_days": s.lead_time_days}
            for s in result.suppliers
        ],
        "excluded_by_lead_time": result.excluded_by_lead_time,
        "limits": {
            "min_suppliers": ctx.config.min_suppliers_per_rfq,
            "max_suppliers": ctx.config.max_suppliers_per_rfq,
        },
    }


def _draft(case: Case, args: DraftRfqInput, ctx: ToolContext) -> dict:
    rfq = draft_rfq(case, args.supplier_ids, args.message_body, ctx.store, ctx.config, ctx.today)
    return {
        "rfq_id": rfq.rfq_id,
        "supplier_ids": rfq.supplier_ids,
        "currency": rfq.currency,
        "incoterm": f"{rfq.incoterm.rule} {rfq.incoterm.named_place}",
        "response_deadline": str(rfq.response_deadline),
        "next": "Call submit_rfq_for_approval, or draft again to change it.",
    }


def _submit(case: Case, _args: NoInput, ctx: ToolContext) -> dict:
    submit_rfq_for_approval(case, ctx.store)
    return {
        "state": case.state,
        "note": "Draft passed to the buyer for approval. Nothing was sent. You are done.",
    }


TOOLS: dict[str, ToolSpec] = {
    spec.name: spec
    for spec in [
        ToolSpec(
            "search_suppliers",
            "Search active suppliers of one category that deliver to the request's site in time. "
            "Country and required date are taken from the request.",
            SearchSuppliersInput,
            _search,
        ),
        ToolSpec(
            "draft_rfq",
            "Create (or replace) the RFQ draft with the chosen suppliers and your message. "
            "Items, quantities, dates, incoterm and currency are filled in by the system.",
            DraftRfqInput,
            _draft,
        ),
        ToolSpec(
            "submit_rfq_for_approval",
            "Pass the current draft to the buyer for review and approval. Sends nothing to "
            "suppliers. Ends your work on this request.",
            NoInput,
            _submit,
        ),
    ]
}

TOOLS_BY_STATE: dict[CaseState, list[str]] = {
    CaseState.RFQ_DRAFTING: ["search_suppliers", "draft_rfq", "submit_rfq_for_approval"],
}


def tools_for(state: CaseState) -> list[ToolSpec]:
    return [TOOLS[name] for name in TOOLS_BY_STATE.get(state, [])]


def api_tools(state: CaseState) -> list[dict]:
    """Tool definitions sent to the LLM for this state (schema generated from Pydantic)."""
    return [
        {
            "name": spec.name,
            "description": spec.description,
            "input_schema": spec.input_model.model_json_schema(),
        }
        for spec in tools_for(state)
    ]


def execute(name: str, tool_input: dict, case: Case, ctx: ToolContext) -> ToolOutcome:
    """Run one tool call. Problems become error results the LLM can read and correct."""
    allowed = TOOLS_BY_STATE.get(case.state, [])
    if name not in allowed:
        return ToolOutcome(f"Tool {name!r} is not available in state {case.state}", is_error=True)
    spec = TOOLS[name]
    try:
        args = spec.input_model.model_validate(tool_input)
        return ToolOutcome(spec.handler(case, args, ctx))
    except (ValidationError, RfqError) as error:
        return ToolOutcome(f"{type(error).__name__}: {error}", is_error=True)
