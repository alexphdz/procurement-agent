"""Follow-up eval: the benchmark's follow-up messages (C002 correction, C029 duplicate) plus a
cancellation, applied to cases built from the ground truth, before and after the RFQ is sent.

Usage: uv run python scripts/run_follow_up_eval.py   (real model; prints the run cost)
"""

import json
import tempfile
from datetime import UTC, date, datetime
from pathlib import Path

from procurement_agent.config import load_buyer_config
from procurement_agent.llm.client import ClaudeLLM, model_name
from procurement_agent.models import InboundDocument, PurchaseRequest
from procurement_agent.models.rfq import Case, CaseState
from procurement_agent.rules.next_action import decide_next_action
from procurement_agent.rules.units import normalize_unit
from procurement_agent.store import CaseStore
from procurement_agent.workflow.follow_ups import handle_follow_up

EXAMPLES = Path("resources/examples")
TODAY = date(2026, 12, 4)
CANCELLATION = (
    "From: planning@example.com\nSubject: RE: Internal request\n\n"
    "Please cancel PR-26-4229, the assembly plan changed and we no longer need it."
)

# (name, case, message file or text, state of the case, expected kind, expected status, check)
SCENARIOS = [
    (
        "C002 correction before the RFQ is sent",
        "C002",
        "inputs/C002/quantity_update.txt",
        CaseState.INTAKE_DONE,
        "CORRECTION",
        "APPLIED",
        lambda c: c.purchase_request.items[0].quantity == 6000,
    ),
    (
        "C002 correction after the RFQ is sent",
        "C002",
        "inputs/C002/quantity_update.txt",
        CaseState.RFQ_SENT,
        "CORRECTION",
        "NEEDS_BUYER",
        lambda c: c.purchase_request.items[0].quantity == 5000,
    ),
    (
        "C029 duplicate",
        "C029",
        "inputs/C029/duplicate.txt",
        CaseState.INTAKE_DONE,
        "DUPLICATE",
        "RECORDED",
        lambda c: c.purchase_request.items[0].quantity == 10000,
    ),
    (
        "C029 cancellation before the RFQ is sent",
        "C029",
        CANCELLATION,
        CaseState.INTAKE_DONE,
        "CANCELLATION",
        "APPLIED",
        lambda c: c.decision.action == "DO_NOT_SOURCE",
    ),
]


def build_case(entry: dict, store: CaseStore, state: CaseState) -> Case:
    e = entry["expected"]
    request = PurchaseRequest(
        source_format="txt",
        request_id=e["Request ID"],
        department=e["Department"],
        delivery_site=e["Delivery site"],
        requisition_approval="APPROVED",
        items=[
            {
                "description": e["Item / service"],
                "quantity": e["Quantity"],
                "unit": normalize_unit(e["UOM"]),
                "specifications": e["Specification"],
            }
        ],
        required_by=e["Required by"],
    )
    case = Case(
        case_id=e["Request ID"],
        created_at=datetime.now(UTC),
        purchase_request=request,
        decision=decide_next_action(request),
        state=state,
    )
    store.save(case)
    return case


def main() -> None:
    truth = {
        c["case_id"]: c for c in json.loads((EXAMPLES / "evaluation/ground_truth.json").read_text())
    }
    llm, config = ClaudeLLM(), load_buyer_config()
    print(f"Model: {model_name()}\n")
    passed = 0
    for name, case_key, message, state, kind, status, check in SCENARIOS:
        store = CaseStore(Path(tempfile.mkdtemp(prefix="followup_")))
        case = build_case(truth[case_key], store, state)
        text = (EXAMPLES / message).read_text() if message.startswith("inputs/") else message
        doc = InboundDocument(source_format="txt", file_name="follow-up.txt", text=text)
        record = handle_follow_up(case.case_id, doc, llm, store, config, TODAY)
        case = store.load(case.case_id)
        ok = record.kind == kind and record.status == status and check(case)
        passed += ok
        print(
            f"{'ok  ' if ok else 'MISS'} {name}\n     → {record.kind} / {record.status}: "
            f"{record.summary} {record.changes or ''} {record.rejected_changes or ''}"
        )
    print(f"\n{passed}/{len(SCENARIOS)} scenarios correct")


def _main_with_cost() -> None:
    from procurement_agent.llm.usage import default_usage_log, summarize, usage_scope

    run = "eval:follow_up:" + datetime.now().strftime("%Y%m%d_%H%M%S")
    with usage_scope(run=run):
        main()
    cost = summarize(default_usage_log().read(), run=run)
    print(f"AI cost of this run ({run}): ${cost['cost_usd']:.4f} in {cost['calls']} calls")


if __name__ == "__main__":
    _main_with_cost()
