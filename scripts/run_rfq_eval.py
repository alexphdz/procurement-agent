"""RFQ agent eval: runs the real agent on every benchmark case whose expected action is RFQ.

The request is built from the ground truth (not extracted), so this measures the agent alone.
Usage: uv run python scripts/run_rfq_eval.py [--cases C001 C010 ...]
Writes output/rfq_eval_<timestamp>.json and prints a summary.
"""

import argparse
import json
import tempfile
from datetime import UTC, date, datetime
from pathlib import Path

from procurement_agent.agent.rfq_agent import AgentError, run_rfq_agent
from procurement_agent.config import load_buyer_config
from procurement_agent.llm.client import ClaudeLLM, model_name
from procurement_agent.models import ActionDecision, NextAction, PurchaseRequest
from procurement_agent.models.rfq import Case, CaseState
from procurement_agent.rules.units import normalize_unit
from procurement_agent.store import CaseStore
from procurement_agent.tools import registry

EXAMPLES_DIR = Path("resources/examples")
OUTPUT_DIR = Path("output")
TODAY = date(2026, 12, 3)  # the benchmark's request date: keeps lead-time filters reproducible

# Expected supplier category per case. Labels written by the assistant — to be reviewed by the
# user (procurement expert). A list means several categories are acceptable.
EXPECTED_CATEGORY = {
    "C001": ["metals_steel"],
    "C002": ["food_ingredients"],
    "C003": ["chemicals"],
    "C004": ["metals_steel", "construction_materials"],
    "C007": ["textiles"],
    "C008": ["industrial_mro"],
    "C009": ["textiles"],
    "C010": ["logistics_services"],
    "C011": ["electrical_electronics"],
    "C012": ["packaging"],
    "C016": ["it_hardware_software"],
    "C018": ["industrial_mro"],
    "C019": ["chemicals"],
    "C020": ["fleet_automotive"],
    "C025": ["industrial_mro"],
    "C026": ["testing_services"],
    "C028": ["packaging"],
    "C029": ["industrial_mro"],
    "C030": ["logistics_services"],
}


def case_from_ground_truth(entry: dict) -> Case:
    expected = entry["expected"]
    unit = normalize_unit(expected["UOM"])
    request = PurchaseRequest(
        source_format="txt",
        request_id=expected["Request ID"],
        department=expected["Department"],
        delivery_site=expected["Delivery site"],
        requisition_approval="APPROVED",
        items=[
            {
                "description": expected["Item / service"],
                "quantity": expected["Quantity"],
                "unit": unit,
                "specifications": expected["Specification"],
            }
        ],
        required_by=expected["Required by"],
    )
    return Case(
        case_id=entry["case_id"],
        created_at=datetime.now(UTC),
        purchase_request=request,
        decision=ActionDecision(action=NextAction.RFQ),
    )


def score(case: Case, expected_categories: list[str], error: str | None) -> dict:
    calls = case.agent_trajectory
    ok = [c for c in calls if not c.is_error]
    invited = set(case.current_rfq.supplier_ids) if case.current_rfq else set()
    # The search whose results contain the invited suppliers tells which category was used.
    used = [
        c.input.get("category")
        for c in ok
        if c.tool == "search_suppliers"
        and invited
        and invited <= {s["id"] for s in c.output["suppliers"]}
    ]
    first = {
        tool: next((i for i, c in enumerate(calls) if c.tool == tool and not c.is_error), None)
        for tool in ("search_suppliers", "draft_rfq")
    }
    return {
        "completed": case.state == CaseState.RFQ_PENDING_APPROVAL,
        "category_ok": bool(used) and used[-1] in expected_categories,
        "category_used": used[-1] if used else None,
        "expected_category": expected_categories,
        "searched_before_draft": first["draft_rfq"] is not None
        and first["search_suppliers"] is not None
        and first["search_suppliers"] < first["draft_rfq"],
        "submitted_once": sum(c.tool == "submit_rfq_for_approval" for c in ok) == 1,
        "forbidden_attempts": [c.tool for c in calls if c.tool not in registry.TOOLS],
        "tool_errors": sum(c.is_error for c in calls),
        "steps": len(calls),
        "summary_ok": "Nothing has been sent" in (case.agent_note or ""),
        "invited": sorted(invited),
        "note": case.agent_note,
        "error": error,
        "trajectory": [c.model_dump(mode="json") for c in calls],
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--cases", nargs="*")
    args = parser.parse_args()

    truth = {
        c["case_id"]: c
        for c in json.loads((EXAMPLES_DIR / "evaluation/ground_truth.json").read_text())
    }
    case_ids = [c for c in EXPECTED_CATEGORY if not args.cases or c in args.cases]
    llm, config = ClaudeLLM(), load_buyer_config()
    store = CaseStore(Path(tempfile.mkdtemp(prefix="rfq_eval_")))

    results = {}
    for case_id in case_ids:
        case = case_from_ground_truth(truth[case_id])
        store.save(case)
        error = None
        try:
            case = run_rfq_agent(case, llm, store, config, TODAY)
        except AgentError as failure:
            error = str(failure)
            case = store.load(case_id)
        results[case_id] = score(case, EXPECTED_CATEGORY[case_id], error)
        r = results[case_id]
        flags = "ok" if r["completed"] and r["category_ok"] else "MISS"
        print(
            f"{case_id}: {flags:4}  category={r['category_used']}  steps={r['steps']}  "
            f"errors={r['tool_errors']}"
        )

    n = len(results)
    rate = lambda key: sum(bool(r[key]) for r in results.values()) / n  # noqa: E731
    summary = {
        "model": model_name(),
        "cases": n,
        "completed": rate("completed"),
        "category_ok": rate("category_ok"),
        "searched_before_draft": rate("searched_before_draft"),
        "submitted_once": rate("submitted_once"),
        "summary_ok": rate("summary_ok"),
        "forbidden_attempts": sum(len(r["forbidden_attempts"]) for r in results.values()),
        "avg_steps": sum(r["steps"] for r in results.values()) / n,
        "tool_errors": sum(r["tool_errors"] for r in results.values()),
    }
    OUTPUT_DIR.mkdir(exist_ok=True)
    out = OUTPUT_DIR / f"rfq_eval_{datetime.now():%Y%m%d_%H%M%S}.json"
    out.write_text(json.dumps({"summary": summary, "results": results}, indent=2, default=str))

    print(f"\nModel: {model_name()} | cases: {n}")
    for key in (
        "completed",
        "category_ok",
        "searched_before_draft",
        "submitted_once",
        "summary_ok",
    ):
        print(f"  {key:22} {summary[key]:.0%}")
    print(f"  forbidden_attempts     {summary['forbidden_attempts']}")
    print(f"  avg_steps              {summary['avg_steps']:.1f}")
    print(f"  tool_errors            {summary['tool_errors']}")
    for case_id, r in results.items():
        if not (r["completed"] and r["category_ok"]):
            print(f"\n{case_id}: used {r['category_used']}, expected {r['expected_category']}")
            print(f"  note: {r['note']}\n  error: {r['error']}")
    print(f"\nFull report: {out}")


def _main_with_cost() -> None:
    """Tag every LLM call of this run and print what the run cost."""
    from procurement_agent.llm.usage import default_usage_log, summarize, usage_scope

    run = "eval:rfq:" + datetime.now().strftime("%Y%m%d_%H%M%S")
    with usage_scope(run=run):
        main()
    cost = summarize(default_usage_log().read(), run=run)
    print(f"AI cost of this run ({run}): ${cost['cost_usd']:.4f} in {cost['calls']} calls")


if __name__ == "__main__":
    _main_with_cost()
