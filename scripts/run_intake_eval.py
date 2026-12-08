"""Intake eval: runs the real LLM over resources/examples and scores it against the ground truth.

Usage: uv run python scripts/run_intake_eval.py [--cases C001 C013 ...]
Only the main input of each case is used (follow-ups are out of scope for Phase 1).
Writes output/intake_eval_<timestamp>.json and prints a summary.
"""

import argparse
import json
from datetime import datetime
from pathlib import Path

from procurement_agent.llm.client import ClaudeLLM, model_name
from procurement_agent.models import NextAction, PurchaseRequest
from procurement_agent.rules.next_action import decide_next_action
from procurement_agent.rules.units import normalize_unit
from procurement_agent.tools.intake import extract_purchase_request, parse_inbound_message

EXAMPLES_DIR = Path("resources/examples")
OUTPUT_DIR = Path("output")

STATUS_MAP = {
    "Approved": "APPROVED",
    "Pending approval": "PENDING",
    "Draft": "DRAFT",
    "Cancelled": "CANCELLED",
}
ACTION_MAP = {
    "RFQ": NextAction.RFQ,
    "Contract release": NextAction.CONTRACT_RELEASE,
    "Hold for approval": NextAction.HOLD_FOR_APPROVAL,
    "Do not source": NextAction.DO_NOT_SOURCE,
}


def expected_action(label: str) -> NextAction:
    return NextAction.CLARIFY if label.startswith("Clarify") else ACTION_MAP[label]


def _text(value) -> str | None:
    return " ".join(str(value).split()).casefold() if value not in (None, "") else None


def predicted_fields(request: PurchaseRequest) -> dict:
    item = request.items[0]
    return {
        "Request ID": request.request_id,
        "Requested on": request.requested_on.isoformat() if request.requested_on else None,
        "Department": request.department,
        "Requester": request.requester,
        "Delivery site": request.delivery_site,
        "Cost center": request.cost_center,
        "Status": request.requisition_approval.value,
        "Priority": request.priority.value,
        "Item / service": item.description,
        "Quantity": item.quantity,
        "UOM": item.unit.value if item.unit else None,
        "Required by": request.required_by.isoformat() if request.required_by else None,
        "Specification": item.specifications,
        "Business reason": request.business_reason,
        "Contract reference": request.contract_reference,
    }


def normalize_expected(expected: dict) -> dict:
    normalized = dict(expected)
    normalized["Status"] = STATUS_MAP.get(expected["Status"], expected["Status"])
    normalized["Priority"] = (expected["Priority"] or "UNKNOWN").upper()
    unit = normalize_unit(expected["UOM"])
    normalized["UOM"] = unit.value if unit else expected["UOM"]
    return normalized


def native_request_ids(doc_text: str) -> set[str]:
    """IDs the document itself uses. SAP exports only carry BANFN (the PR number is only in the
    file name), so BANFN also counts as a correct Request ID."""
    try:
        record = json.loads(doc_text).get("record", {})
    except (json.JSONDecodeError, AttributeError):
        return set()
    return {str(record["BANFN"])} if "BANFN" in record else set()


def field_matches(field: str, expected, predicted) -> bool:
    if field == "Quantity":
        return expected == predicted or (
            expected is not None and predicted is not None and float(expected) == predicted
        )
    return _text(expected) == _text(predicted)


def run_case(case: dict, llm: ClaudeLLM) -> dict:
    doc = parse_inbound_message(EXAMPLES_DIR / case["file"])
    try:
        request = extract_purchase_request(doc, llm)
    except Exception as error:  # report and keep going: one failure must not stop the eval
        return {"case_id": case["case_id"], "error": f"{type(error).__name__}: {error}"}

    decision = decide_next_action(request)
    expected = normalize_expected(case["expected"])
    predicted = predicted_fields(request)
    fields = {
        name: {
            "expected": expected[name],
            "predicted": predicted[name],
            "match": field_matches(name, expected[name], predicted[name]),
        }
        for name in predicted
    }
    if predicted["Request ID"] in native_request_ids(doc.text):
        fields["Request ID"]["match"] = True
    want = expected_action(case["recommended_next_action"])
    return {
        "case_id": case["case_id"],
        "action": {
            "expected": want.value,
            "predicted": decision.action.value,
            "match": want == decision.action,
            "reasons": decision.reasons,
            "suggestions": request.spec_suggestions,
            "expected_unresolved": case["missing_or_unresolved"],
        },
        "fields": fields,
    }


def summarize(results: list[dict]) -> dict:
    scored = [r for r in results if "error" not in r]
    summary = {
        "model": model_name(),
        "cases": len(results),
        "errors": [r["case_id"] for r in results if "error" in r],
        "action_accuracy": sum(r["action"]["match"] for r in scored) / len(results),
        "field_accuracy": {},
    }
    for field in scored[0]["fields"] if scored else []:
        hits = sum(r["fields"][field]["match"] for r in scored)
        summary["field_accuracy"][field] = hits / len(results)
    return summary


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--cases", nargs="*", help="Case IDs to run (default: all)")
    args = parser.parse_args()

    cases = json.loads((EXAMPLES_DIR / "evaluation/ground_truth.json").read_text())
    if args.cases:
        cases = [c for c in cases if c["case_id"] in args.cases]

    llm = ClaudeLLM()
    results = []
    for case in cases:
        result = run_case(case, llm)
        results.append(result)
        status = "ERROR" if "error" in result else ("ok" if result["action"]["match"] else "MISS")
        print(f"{case['case_id']}: {status}")

    summary = summarize(results)
    OUTPUT_DIR.mkdir(exist_ok=True)
    out = OUTPUT_DIR / f"intake_eval_{datetime.now():%Y%m%d_%H%M%S}.json"
    out.write_text(json.dumps({"summary": summary, "results": results}, indent=2, default=str))

    print(f"\nModel: {summary['model']} | cases: {summary['cases']}")
    print(f"Errors: {summary['errors']}")
    print(f"Action accuracy: {summary['action_accuracy']:.0%}")
    for field, accuracy in summary["field_accuracy"].items():
        print(f"  {field:20} {accuracy:.0%}")
    print("\nAction misses:")
    for r in results:
        if "error" not in r and not r["action"]["match"]:
            a = r["action"]
            print(f"  {r['case_id']}: expected {a['expected']}, got {a['predicted']}")
            print(f"    reasons: {a['reasons']}")
    print(f"\nFull report: {out}")


def _main_with_cost() -> None:
    """Tag every LLM call of this run and print what the run cost."""
    from procurement_agent.llm.usage import default_usage_log, summarize, usage_scope

    run = "eval:intake:" + datetime.now().strftime("%Y%m%d_%H%M%S")
    with usage_scope(run=run):
        main()
    cost = summarize(default_usage_log().read(), run=run)
    print(f"AI cost of this run ({run}): ${cost['cost_usd']:.4f} in {cost['calls']} calls")


if __name__ == "__main__":
    _main_with_cost()
