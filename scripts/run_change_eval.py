"""Request-changes eval (Phase 15): typical buyer comments on a real RFQ draft and PO draft.

Runs the real model end to end in a temporary folder: request → agent drafts → buyer comments →
agent redrafts; then suppliers (simulated) → comparison → choice → PO → comment on the PO.
Usage: uv run python scripts/run_change_eval.py   (prints the run cost)
"""

import tempfile
from datetime import date, datetime
from pathlib import Path

from procurement_agent.config import load_buyer_config
from procurement_agent.llm.client import ClaudeLLM, model_name
from procurement_agent.simulation.suppliers import simulate_replies
from procurement_agent.store import CaseStore
from procurement_agent.tools.suppliers import load_suppliers
from procurement_agent.workflow.changes import request_po_changes, request_rfq_changes
from procurement_agent.workflow.pipeline import approve_and_send, run_pipeline
from procurement_agent.workflow.purchase_order import select_and_draft

TODAY = date(2026, 12, 4)


def main() -> None:
    llm, config = ClaudeLLM(), load_buyer_config()
    store = CaseStore(Path(tempfile.mkdtemp(prefix="changes_")))
    names = {s.id: s.name for s in load_suppliers()}
    print(f"Model: {model_name()}\n")
    case = run_pipeline(Path("demo/requests/01_gloves_rfq.txt"), llm, store, config, TODAY).case
    print(f"Draft: {[names[s] for s in case.current_rfq.supplier_ids]}\n")
    results = []

    def check(name, ok, detail):
        results.append(ok)
        print(f"{'ok  ' if ok else 'MISS'} {name}\n     {detail}\n")

    removed = case.current_rfq.supplier_ids[0]
    case = request_rfq_changes(
        case, f"Please remove {names[removed]} from this RFQ.", "Eval", llm, store, config, TODAY
    )
    check(
        "remove a supplier",
        removed not in case.current_rfq.supplier_ids and case.state == "RFQ_PENDING_APPROVAL",
        f"invited={case.current_rfq.supplier_ids} · agent: {case.change_requests[-1].note}",
    )

    case = request_rfq_changes(
        case, "Ask suppliers to include the EN 455 certificate.", "Eval", llm, store, config, TODAY
    )
    check(
        "add a requirement to the message",
        "EN 455" in case.current_rfq.message_body,
        f"agent: {case.change_requests[-1].note}",
    )

    case = request_rfq_changes(
        case, "Change the quantity to 60 boxes.", "Eval", llm, store, config, TODAY
    )
    note = case.change_requests[-1].note
    check(
        "quantity change is not applied and explained; earlier changes kept",
        case.current_rfq.items[0].quantity == 40
        and "correct the request" in note.lower()
        and "EN 455" in case.current_rfq.message_body
        and removed not in case.current_rfq.supplier_ids,
        f"qty={case.current_rfq.items[0].quantity} · agent: {note}",
    )

    approve_and_send(case, "Eval", store)
    simulate_replies(case.case_id, llm, store, config)
    case = store.load(case.case_id)
    best = next(r for r in case.comparison.rows if r.rank == 1)
    case = select_and_draft(case, best.supplier_id, "Eval", None, llm, store)
    before = case.current_po
    case = request_po_changes(
        case, "Ask them to deliver at dock 3, and lower the price 10%.", "Eval", llm, store
    )
    after, note = case.current_po, case.change_requests[-1].note
    check(
        "PO message changes, figures do not",
        after.total == before.total
        and "3" in after.message_body
        and after.message_body != before.message_body,
        f"total {before.total} → {after.total} · agent: {note}",
    )

    print(f"{sum(results)}/{len(results)} correct")


def _main_with_cost() -> None:
    from procurement_agent.llm.usage import default_usage_log, summarize, usage_scope

    run = "eval:changes:" + datetime.now().strftime("%Y%m%d_%H%M%S")
    with usage_scope(run=run):
        main()
    cost = summarize(default_usage_log().read(), run=run)
    print(f"AI cost of this run ({run}): ${cost['cost_usd']:.4f} in {cost['calls']} calls")


if __name__ == "__main__":
    _main_with_cost()
