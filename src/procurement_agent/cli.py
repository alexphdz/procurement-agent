"""`procure` command line: run the flow step by step and inspect every stage.

Runtime data goes to ./runtime (override with PROCURE_RUNTIME_DIR).
"""

import argparse
import os
import sys
from pathlib import Path

from procurement_agent.models import NextAction
from procurement_agent.models.rfq import Case, CaseState
from procurement_agent.store import DEFAULT_RUNTIME_DIR, CaseNotFoundError, CaseStore

# What the user can do next, per state (and per intake action for INTAKE_DONE).
NEXT_STEP_BY_ACTION = {
    NextAction.RFQ: "procure draft-rfq {id}   (agent drafts the RFQ — coming in Phase 2, task 6)",
    NextAction.CLARIFY: "Ask the requester for the items listed above (sending is in the backlog).",
    NextAction.HOLD_FOR_APPROVAL: "Wait for internal approval of the request; nothing to send.",
    NextAction.CONTRACT_RELEASE: "Release against the contract (backlog); no RFQ needed.",
    NextAction.DO_NOT_SOURCE: "Nothing to do: the request is cancelled.",
}
NEXT_STEP_BY_STATE = {
    CaseState.RFQ_DRAFTING: "The agent is drafting (or stopped with an error): procure show {id}",
    CaseState.RFQ_PENDING_APPROVAL: "procure approve {id} --by NAME  |  procure reject {id}",
    CaseState.RFQ_APPROVED: "procure send {id}",
    CaseState.RFQ_REJECTED: "Closed (rejected).",
    CaseState.RFQ_SENT: "Waiting for supplier quotes (Phase 3).",
}


def _store() -> CaseStore:
    return CaseStore(Path(os.environ.get("PROCURE_RUNTIME_DIR", DEFAULT_RUNTIME_DIR)))


def _next_step(case: Case) -> str:
    template = (
        NEXT_STEP_BY_ACTION[case.decision.action]
        if case.state == CaseState.INTAKE_DONE
        else NEXT_STEP_BY_STATE[case.state]
    )
    return template.format(id=case.case_id)


def _print_case(case: Case) -> None:
    request = case.purchase_request
    print(f"Case:        {case.case_id}")
    print(f"State:       {case.state}")
    print(f"Action:      {case.decision.action}")
    for reason in case.decision.reasons:
        print(f"             - {reason}")
    print(f"Request ID:  {request.request_id or '-'}")
    print(f"Department:  {request.department or '-'}   Requester: {request.requester or '-'}")
    print(
        f"Site:        {request.delivery_site or '-'}   Cost center: {request.cost_center or '-'}"
    )
    print(f"Approval:    {request.approval_status}   Priority: {request.priority}")
    print(f"Required by: {request.required_by or '-'}")
    print("Items:")
    for index, item in enumerate(request.items, start=1):
        quantity = f"{item.quantity:g}" if item.quantity is not None else "?"
        print(f"  {index}. {quantity} {item.unit or '?'}  {item.description}")
        if item.specifications:
            print(f"     spec: {item.specifications}")
    if request.missing_fields:
        print(f"Missing:     {', '.join(request.missing_fields)}")
    if request.spec_gaps:
        print(f"Spec gaps:   {'; '.join(request.spec_gaps)}   (blocking)")
    if request.spec_suggestions:
        print(f"Suggestions: {'; '.join(request.spec_suggestions)}   (advisory)")
    print(f"\nNext step:   {_next_step(case)}")


def cmd_parse(args: argparse.Namespace) -> None:
    from procurement_agent.tools.intake import parse_inbound_message

    doc = parse_inbound_message(Path(args.file))
    print(f"Format: {doc.source_format}   File: {doc.file_name}")
    for key, value in doc.metadata.items():
        print(f"{key}: {value}")
    print("\n--- Text sent to the LLM ---")
    print(doc.text)


def cmd_intake(args: argparse.Namespace) -> None:
    from procurement_agent.llm.client import MODEL, ClaudeLLM
    from procurement_agent.workflow.intake import intake_file

    print(f"Parsing {args.file} and extracting with {MODEL}...\n")
    case = intake_file(Path(args.file), ClaudeLLM(), _store(), case_id=args.case_id)
    _print_case(case)


def cmd_list(args: argparse.Namespace) -> None:
    cases = _store().list_cases()
    if not cases:
        print("No cases yet. Start with: procure intake <file>")
        return
    print(f"{'CASE':<22} {'STATE':<22} {'ACTION':<18} ITEM")
    for case in cases:
        item = case.purchase_request.items[0].description
        print(f"{case.case_id:<22} {case.state:<22} {case.decision.action:<18} {item[:40]}")


def cmd_show(args: argparse.Namespace) -> None:
    case = _store().load(args.case_id)
    if args.json:
        print(case.model_dump_json(indent=2))
    else:
        _print_case(case)


def cmd_audit(args: argparse.Namespace) -> None:
    events = _store().read_audit(args.case_id)
    if not events:
        print("No audit events.")
    for event in events:
        details = f"  {event.details}" if event.details else ""
        when = f"{event.at:%Y-%m-%d %H:%M:%S}"
        print(f"{when}  {event.case_id:<18} {event.actor:<10} {event.event}{details}")


def cmd_suppliers(args: argparse.Namespace) -> None:
    """Run search_suppliers by hand, with the country and date taken from the case."""
    from datetime import date

    from procurement_agent.config import load_buyer_config
    from procurement_agent.models import SupplierCategory
    from procurement_agent.tools.suppliers import search_suppliers

    if not args.category:
        print("Categories: " + ", ".join(c.value for c in SupplierCategory))
        return
    case = _store().load(args.case_id)
    request = case.purchase_request
    country = load_buyer_config().site_country(request.delivery_site)
    if country is None:
        sys.exit(
            f"Error: unknown delivery site {request.delivery_site!r} (add it to config/buyer.json)"
        )
    today = date.today()
    result = search_suppliers(SupplierCategory(args.category), country, request.required_by, today)
    print(
        f"Search: category={args.category} country={country} "
        f"required_by={request.required_by or '-'} today={today}\n"
    )
    for s in result.suppliers:
        print(f"  {s.id}  {s.name:<38} {s.city:<16} lead {s.lead_time_days}d  {s.currency}")
    if not result.suppliers:
        print("  (no supplier matches)")
    if result.excluded_by_lead_time:
        print(f"\nExcluded (lead time misses the date): {', '.join(result.excluded_by_lead_time)}")


def cmd_delete(args: argparse.Namespace) -> None:
    from procurement_agent.workflow.intake import delete_case

    delete_case(args.case_id, _store(), actor=args.by)
    print(f"Deleted case {args.case_id} (audit history kept).")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="procure", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("parse", help="Show the text extracted from a file (no LLM, no case)")
    p.add_argument("file")
    p.set_defaults(func=cmd_parse)

    p = sub.add_parser("intake", help="Parse + extract (LLM) + decide, and create the case")
    p.add_argument("file")
    p.add_argument("--case-id", help="Override the case ID (default: the request ID)")
    p.set_defaults(func=cmd_intake)

    p = sub.add_parser("list", help="List all cases with their state")
    p.set_defaults(func=cmd_list)

    p = sub.add_parser("show", help="Show a case: request, decision, state, next step")
    p.add_argument("case_id")
    p.add_argument("--json", action="store_true", help="Print the raw stored case")
    p.set_defaults(func=cmd_show)

    p = sub.add_parser("audit", help="Show the audit log (all cases or one)")
    p.add_argument("case_id", nargs="?")
    p.set_defaults(func=cmd_audit)

    p = sub.add_parser("suppliers", help="Search suppliers for a case (what the agent will see)")
    p.add_argument("case_id")
    p.add_argument("--category", help="Supplier category (omit to list the categories)")
    p.set_defaults(func=cmd_suppliers)

    p = sub.add_parser("delete", help="Delete a case to try it again (audit history is kept)")
    p.add_argument("case_id")
    p.add_argument("--by", default="cli-user")
    p.set_defaults(func=cmd_delete)
    return parser


def main(argv: list[str] | None = None) -> None:
    args = build_parser().parse_args(argv)
    try:
        args.func(args)
    except (CaseNotFoundError, ValueError, FileNotFoundError) as error:
        sys.exit(f"Error: {error}")


if __name__ == "__main__":
    main()
