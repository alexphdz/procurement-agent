"""Chat tools (Phase 17): read tools return structured case data (never raw emails); propose
tools create a proposal card the buyer confirms. No tool approves, sends or changes a case."""

import logging
from dataclasses import dataclass
from datetime import date
from typing import Any

from pydantic import BaseModel, Field, ValidationError

from procurement_agent.chat.actions import ACTIONS, allowed_actions, make_proposal
from procurement_agent.config import BuyerConfig
from procurement_agent.llm.usage import summarize
from procurement_agent.models.rfq import Case
from procurement_agent.store import CaseStore
from procurement_agent.tools.rfq import RfqError
from procurement_agent.tools.suppliers import load_suppliers
from procurement_agent.web import views
from procurement_agent.workflow.jobs import JobTracker, busy_cases

logger = logging.getLogger(__name__)


@dataclass
class ChatToolOutcome:
    output: Any
    is_error: bool = False


class NoInput(BaseModel):
    pass


class CaseInput(BaseModel):
    case_id: str = Field(description="The case ID, e.g. PR-26-9001")


class CostInput(BaseModel):
    case_id: str = Field(default="", description="A case ID, or empty for all cases")


class SimilarInput(BaseModel):
    description: str = Field(description="The item, in the buyer's words (any language)")
    specifications: str = Field(default="", description="Size, grade, standard… if known")
    unit: str = Field(default="", description="Unit to compare prices in (box, kg, EA…)")
    currency: str = Field(default="", description="Currency to compare in (MXN, USD…)")
    case_id: str = Field(default="", description="Exclude this case's own quotes")


class CommentInput(CaseInput):
    comment: str = Field(description="What to change, in the buyer's words")


class InviteInput(CaseInput):
    supplier_ids: list[str] = Field(description="IDs from get_case → invite_candidates")


class ItemEditInput(BaseModel):
    item: int = Field(description="1-based item number")
    quantity: str | None = None
    unit: str | None = None
    specifications: str | None = Field(default=None, description="The full new specification")


class CorrectInput(CaseInput):
    items: list[ItemEditInput] = Field(default_factory=list)
    required_by: str | None = Field(default=None, description="YYYY-MM-DD")
    delivery_site: str | None = None


TOOLS: dict[str, tuple[str, type[BaseModel]]] = {
    "list_cases": (
        "All cases: state, status in words, what needs the buyer, quotes received, "
        "what is running now.",
        NoInput,
    ),
    "get_case": (
        "One case in detail: request, RFQ and suppliers, quotes, comparison ranking "
        "with numbers, PO, follow-ups, questions, invite candidates and the actions "
        "you may propose for it.",
        CaseInput,
    ),
    "find_similar_purchases": (
        "Past prices of items like this one (quotes received, purchase "
        "orders, imported history), newest first, with statistics "
        "computed by code (median, min, max, last) over those in the same "
        "unit and currency. Use it for 'how much did we pay last time', "
        "'is this price good'.",
        SimilarInput,
    ),
    "get_ai_costs": ("AI cost in USD (all cases, or one case) by purpose.", CostInput),
    "show_decision_card": (
        "Show the buyer a card to make the decision the case is waiting for "
        "(approve and send the RFQ, choose the supplier, approve and send the "
        "PO, send questions to the requester). The card shows the exact "
        "content; the BUYER decides by clicking. One card per case.",
        CaseInput,
    ),
    "show_files": (
        "Show the case documents (comparison reports, PO, draft PO) as download links.",
        CaseInput,
    ),
    "propose_rfq_changes": (
        "Propose redoing the RFQ draft with the buyer's comment (case "
        "waiting for RFQ approval). The buyer confirms.",
        CommentInput,
    ),
    "propose_po_changes": (
        "Propose rewriting the PO cover message with the buyer's comment "
        "(prices and terms cannot change). The buyer confirms.",
        CommentInput,
    ),
    "propose_choose_another_supplier": (
        "Propose discarding the PO draft and going back to the comparison. The buyer confirms.",
        CaseInput,
    ),
    "propose_invite_suppliers": (
        "Propose sending the same RFQ to more suppliers (IDs from "
        "invite_candidates). The buyer confirms (approve and send).",
        InviteInput,
    ),
    "propose_correct_request": (
        "Propose correcting the request data (quantities, units, "
        "specifications, date, site) before the RFQ is sent. The buyer "
        "confirms.",
        CorrectInput,
    ),
    "propose_draft_questions": (
        "Propose drafting questions to the requester of an incomplete "
        "request. The buyer confirms (and approves them later).",
        CaseInput,
    ),
}


def api_tools() -> list[dict]:
    return [
        {"name": name, "description": description, "input_schema": model.model_json_schema()}
        for name, (description, model) in TOOLS.items()
    ]


def execute_chat_tool(
    name: str,
    tool_input: dict,
    store: CaseStore,
    config: BuyerConfig,
    today: date,
    chat,
    focus: str | None = None,
) -> ChatToolOutcome:
    if name not in TOOLS:
        return ChatToolOutcome(f"Unknown tool {name}", is_error=True)
    try:
        args = TOOLS[name][1].model_validate(tool_input)
        if name == "list_cases":
            return ChatToolOutcome(_list_cases(store, today))
        if name == "find_similar_purchases":
            from procurement_agent.memory.history import find_similar

            return ChatToolOutcome(
                find_similar(
                    args.description,
                    args.specifications,
                    args.unit or None,
                    args.currency or None,
                    store,
                    exclude_case=args.case_id or None,
                )
            )
        if name == "get_ai_costs":
            records = store.usage_log().read()
            summary = summarize(records, case_id=args.case_id or None)
            return ChatToolOutcome({k: summary[k] for k in ("calls", "cost_usd", "by_purpose")})
        case = _load(store, args.case_id)
        if name == "get_case":
            detail = _case_detail(case, store, today)
            detail["open_cards_in_chat"] = [  # cards shown to the buyer, not decided yet
                f"{m.proposal.kind} {m.proposal.action}: {m.proposal.summary}"
                for m in chat.messages()
                if m.proposal
                and m.proposal.case_id == case.case_id
                and m.proposal.status == "PENDING"
                and m.proposal.kind != "files"
            ]
            return ChatToolOutcome(detail)
        if name in ("show_decision_card", "show_files"):
            from procurement_agent.chat.decisions import decision_card, files_card

            card = decision_card(case) if name == "show_decision_card" else files_card(case, store)
            chat.add("agent", focus=focus, proposal=card)
            return ChatToolOutcome(
                {
                    "card": card.summary,
                    "note": "Shown to the buyer. The buyer decides on the card; do not repeat its "
                    "content, just say what it is for."
                    if card.kind == "decision"
                    else "Download links shown to the buyer.",
                }
            )
        params = args.model_dump(exclude={"case_id"}, exclude_none=True)
        proposal = make_proposal(name, case, params)
        chat.add("agent", focus=focus, proposal=proposal)
        return ChatToolOutcome(
            {
                "proposal_id": proposal.id,
                "summary": proposal.summary,
                "note": "Shown to the buyer as a card with Confirm. Nothing has changed yet.",
            }
        )
    except (ValidationError, RfqError, KeyError) as error:
        return ChatToolOutcome(f"{type(error).__name__}: {error}", is_error=True)
    except Exception as error:  # a bug in a tool must not break the conversation
        logger.exception("Chat tool %s failed", name)
        return ChatToolOutcome(f"The tool failed: {type(error).__name__}", is_error=True)


def _load(store: CaseStore, case_id: str) -> Case:
    case_id = case_id.strip()
    if not store.exists(case_id):
        raise RfqError(f"Case {case_id} not found")
    return store.load(case_id)


def _working(store: CaseStore) -> dict[str, str]:
    labels = {c: "Processing" for c in busy_cases(store)}
    labels.update({j.case_id: j.label for j in JobTracker(store).active() if j.case_id})
    return labels


def _list_cases(store: CaseStore, today: date) -> dict:
    working = _working(store)
    rows = []
    for case in store.list_cases():
        card = views.card(case, today, working.get(case.case_id))
        rfq = case.current_rfq
        rows.append(
            {
                "case_id": case.case_id,
                "title": card["title"],
                "state": card["state"],
                "status": card["status"],
                "needs_you": card["action_label"],
                "attention": card["attention"],
                "working": card["busy_label"],
                "quotes": card["quotes"],
                "response_deadline": str(rfq.response_deadline) if rfq else None,
            }
        )
    return {"today": str(today), "cases": rows}


def _case_detail(case: Case, store: CaseStore, today: date) -> dict:
    working = _working(store).get(case.case_id)
    card = views.card(case, today, working)
    names = {s.id: s.name for s in load_suppliers()}
    r = case.purchase_request
    detail: dict[str, Any] = {
        "case_id": case.case_id,
        "state": str(case.state),
        "status": card["status"],
        "needs_you": card["action_label"],
        "working": working,
        "request": {
            "requester": r.requester,
            "department": r.department,
            "delivery_site": r.delivery_site,
            "required_by": str(r.required_by),
            "requisition_approval": str(r.requisition_approval),
            "items": [
                {
                    "item": n,
                    "description": i.description,
                    "quantity": i.quantity,
                    "unit": i.unit and str(i.unit),
                    "specifications": i.specifications,
                }
                for n, i in enumerate(r.items, 1)
            ],
            "missing": r.missing_fields,
            "spec_gaps": r.spec_gaps,
        },
        "decision": {"action": str(case.decision.action), "reasons": case.decision.reasons},
    }
    if rfq := case.current_rfq:
        detail["rfq"] = {
            "rfq_id": rfq.rfq_id,
            "response_deadline": str(rfq.response_deadline),
            "currency": rfq.currency,
            "incoterm": f"{rfq.incoterm.rule} {rfq.incoterm.named_place}",
            "suppliers": [{"id": s, "name": names.get(s, s)} for s in rfq.supplier_ids],
            "approval": case.approval and f"{case.approval.decision} by {case.approval.decided_by}",
        }
    if case.quotes:
        detail["quotes"] = [
            {
                "supplier": names.get(q.supplier_id, q.supplier_id),
                "status": str(q.status),
                "currency": q.currency,
                "lead_time_days": q.lead_time_days,
                "unit_prices": [i.price for i in q.items],
                "issues": [f"{i.flag}: {i.detail}" for i in q.issues],
            }
            for q in case.current_quotes()
        ]
    if cmp := case.comparison:
        detail["comparison"] = {
            "status": str(cmp.status),
            "summary": cmp.summary,
            "weights": dict(cmp.weights),
            "history_per_item": cmp.history,  # past purchases: median, last… (by code)
            "ranking": [
                {
                    "rank": row.rank,
                    "supplier": row.supplier_name,
                    "total": row.total,
                    "currency": row.currency,
                    "lead_time_days": row.lead_time_days,
                    "on_time": row.on_time,
                    "score_0_100": round(row.score * 100, 1) if row.score is not None else None,
                    "price_score_0_100": round(row.price_score * 100, 1)
                    if row.price_score is not None
                    else None,
                    "lead_score_0_100": round(row.lead_score * 100, 1)
                    if row.lead_score is not None
                    else None,
                    "not_comparable_because": row.reasons,
                    "warnings": row.warnings,
                    "vs_history": row.history,  # % vs median / last purchase, by code
                }
                for row in sorted(cmp.rows, key=lambda x: (x.rank is None, x.rank or 0))
            ],
        }
    if case.selection:
        detail["chosen"] = {
            "supplier": names.get(case.selection.supplier_id),
            "by": case.selection.selected_by,
            "reason": case.selection.reason,
        }
    if po := case.current_po:
        detail["po"] = {
            "po_number": po.po_number,
            "supplier": po.supplier_name,
            "total": po.total,
            "currency": po.currency,
            "warnings": [str(w.detail) for w in po.warnings],
        }
    if case.follow_ups:
        detail["follow_ups"] = [f"{f.kind} ({f.status}): {f.summary}" for f in case.follow_ups]
    if case.change_requests:
        detail["change_requests"] = [
            f"{c.target}: “{c.comment}” → {c.note}" for c in case.change_requests
        ]
    if q := case.current_questions:
        detail["questions_to_requester"] = {"status": str(q.status), "to": q.to, "needed": q.needed}
    allowed = allowed_actions(case)
    if "propose_invite_suppliers" in allowed:
        from procurement_agent.workflow.invitations import candidate_suppliers

        detail["invite_candidates"] = [
            {"id": s.id, "name": s.name, "city": s.city} for s in candidate_suppliers(case)
        ]
    from procurement_agent.chat.decisions import decision_for

    detail["allowed_actions"] = allowed
    detail["decision_waiting"] = decision_for(case)  # use show_decision_card for it
    folder = store.root / "reports" / case.case_id
    detail["documents"] = sorted(p.name for p in folder.iterdir()) if folder.exists() else []
    return detail


assert set(ACTIONS) <= set(TOOLS)
