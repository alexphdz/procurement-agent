"""`procure` command line: run the flow step by step and inspect every stage.

Runtime data goes to ./runtime (override with PROCURE_RUNTIME_DIR).
"""

import argparse
import json
import sys
from pathlib import Path

from procurement_agent.models.rfq import Case
from procurement_agent.store import CaseNotFoundError, CaseStore, open_store
from procurement_agent.workflow.status import next_step


def _store() -> CaseStore:
    return open_store()  # PostgreSQL when DATABASE_URL is set, else runtime/ files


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
    print(f"Requisition: {request.requisition_approval} (approval on the requester side)")
    print(f"Priority:    {request.priority}")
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
    for flag in request.security_flags:
        print(f"Security:    ⚠ {flag}")
    if request.spec_suggestions:
        print(f"Suggestions: {'; '.join(request.spec_suggestions)}   (advisory)")
    if case.agent_trajectory:
        print("\nAgent steps:")
        for call in case.agent_trajectory:
            _print_tool_call(call)
        if case.agent_note:
            print(f"  Agent: {case.agent_note}")
    rfq = case.current_rfq
    if rfq:
        print(f"\nRFQ:         {rfq.rfq_id}  (version {len(case.rfq_versions)}, by {rfq.author})")
        print(f"Suppliers:   {', '.join(rfq.supplier_ids)}")
        print(f"Delivery:    {rfq.incoterm.rule} {rfq.incoterm.named_place}")
        print(f"Currency:    {rfq.currency}")
        print(f"Reply by:    {rfq.response_deadline}   Hash: {rfq.content_hash()[:12]}")
        print("Message:     " + rfq.message_body.replace("\n", "\n             "))
    if case.approval:
        a = case.approval
        print(
            f"\n{a.decision} by {a.decided_by} at {a.decided_at:%Y-%m-%d %H:%M} "
            f"(hash {a.content_hash[:12]}){'  — ' + a.comment if a.comment else ''}"
        )
    print(f"\nNext step:   {next_step(case)}")


def cmd_parse(args: argparse.Namespace) -> None:
    from procurement_agent.tools.intake import parse_inbound_message

    doc = parse_inbound_message(Path(args.file))
    print(f"Format: {doc.source_format}   File: {doc.file_name}")
    for key, value in doc.metadata.items():
        print(f"{key}: {value}")
    print("\n--- Text sent to the LLM ---")
    print(doc.text)


def cmd_intake(args: argparse.Namespace) -> None:
    from procurement_agent.llm.client import ClaudeLLM, model_name
    from procurement_agent.workflow.intake import intake_file

    print(f"Parsing {args.file} and extracting with {model_name()}...\n")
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


def _print_tool_call(call) -> None:
    mark = "✗" if call.is_error else "✓"
    print(f"  {mark} {call.tool}({json.dumps(call.input, ensure_ascii=False)[:90]})")


def cmd_run(args: argparse.Namespace) -> None:
    """The whole automatic flow for one file, up to the human approval gate."""
    from datetime import date

    from procurement_agent.config import load_buyer_config
    from procurement_agent.llm.client import ClaudeLLM, model_name
    from procurement_agent.workflow.pipeline import run_pipeline

    print(f"Running the agent ({model_name()}) on {args.file}...")
    if not args.replace:  # like an email: a document about an existing case is a follow-up
        from procurement_agent.tools.intake import parse_inbound_message
        from procurement_agent.workflow.follow_ups import route_document

        outcome = route_document(
            parse_inbound_message(Path(args.file)),
            ClaudeLLM(),
            _store(),
            load_buyer_config(),
            date.today(),
            source=args.file,
        )
        if outcome.follow_up is not None:
            record = outcome.follow_up
            print(f"Follow-up of {outcome.case.case_id}: {record.kind} → {record.status}")
            print(f"  {record.summary}")
            for change in record.changes:
                print(
                    f"  changed {change['field']} (item {change['item']}): "
                    f"{change['old']} → {change['new']}"
                )
            for rejected in record.rejected_changes:
                print(f"  not applied: {rejected}")
            if record.detail:
                print(f"  {record.detail}")
            print()
        _print_case(outcome.case)
        if outcome.error:
            print(f"\nAgent error: {outcome.error}")
        return
    result = run_pipeline(
        Path(args.file),
        ClaudeLLM(),
        _store(),
        load_buyer_config(),
        date.today(),
        replace=args.replace,
        on_step=lambda step: print(f"- {step}"),
        on_tool_call=_print_tool_call,
    )
    print()
    _print_case(result.case)
    if result.error:
        print(f"\nAgent error: {result.error}")


def cmd_draft_rfq(args: argparse.Namespace) -> None:
    """Run the RFQ agent on an existing case (state INTAKE_DONE, action RFQ)."""
    from datetime import date

    from procurement_agent.agent.rfq_agent import run_rfq_agent
    from procurement_agent.config import load_buyer_config
    from procurement_agent.llm.client import ClaudeLLM

    store = _store()
    case = run_rfq_agent(
        store.load(args.case_id),
        ClaudeLLM(),
        store,
        load_buyer_config(),
        date.today(),
        on_step=_print_tool_call,
    )
    print()
    _print_case(case)


def cmd_simulate_replies(args: argparse.Namespace) -> None:
    """The simulated suppliers answer a sent RFQ through the real webhook."""
    from procurement_agent.config import load_buyer_config
    from procurement_agent.llm.client import ClaudeLLM
    from procurement_agent.simulation.suppliers import simulate_replies

    def show(reply) -> None:
        f = reply.facts
        outcome = "no reply" if reply.receipt is None else reply.receipt.quote.status
        print(f"  {f.supplier_id}  quirk={f.quirk:<15} {f.received_at:%Y-%m-%d %H:%M}  {outcome}")

    print("Simulated suppliers replying:")
    simulate_replies(
        args.case_id, ClaudeLLM(), _store(), load_buyer_config(), seed=args.seed, on_reply=show
    )
    print()
    cmd_quotes(args)


def cmd_quotes(args: argparse.Namespace) -> None:
    from procurement_agent.config import load_buyer_config
    from procurement_agent.rules.reception import quote_status

    case = _store().load(args.case_id)
    rfq = case.current_rfq
    if rfq is None or not case.quotes:
        print("No quotes yet.")
        return
    latest = max(q.received_at for q in case.quotes)
    status = quote_status(case, load_buyer_config(), latest)
    print(
        f"State: {case.state}   received {status.received}/{status.invited}, "
        f"valid {status.valid}, min {status.min_quotes}, deadline {status.deadline}\n"
    )
    for quote in case.current_quotes():
        print(f"== {quote.supplier_id}  {quote.status}  received {quote.received_at:%Y-%m-%d}")
        for item in quote.items:
            desc = rfq.items[item.rfq_item - 1].description
            unit_price = f"{item.unit_price:.2f}" if item.unit_price is not None else "?"
            print(
                f"   item {item.rfq_item} {desc}: {item.price} per {item.price_per_quantity:g} "
                f"{item.unit or '(unit not stated)'} → unit price {unit_price}"
            )
        incoterm = f"{quote.incoterm.rule} {quote.incoterm.named_place}" if quote.incoterm else "-"
        print(
            f"   currency {quote.currency or quote.currency_raw or '-'} | {incoterm} | "
            f"lead {quote.lead_time_days} d | valid until {quote.valid_until} | "
            f"{quote.payment_terms}"
        )
        for cost in quote.cost_lines:
            print(f"   + {cost.kind} {cost.amount} ({cost.description})")
        for issue in quote.issues:
            print(f"   ! {issue.flag}: {issue.detail}")


def cmd_compare(args: argparse.Namespace) -> None:
    case = _store().load(args.case_id)
    comparison = case.comparison
    if comparison is None:
        print("No comparison yet (it starts with the first valid quote).")
        return
    print(
        f"Comparison {comparison.status} · totals in {comparison.currency} · "
        f"weights {comparison.weights}\n"
    )
    print(f"{'RANK':<5} {'SUPPLIER':<38} {'TOTAL':>12} {'LEAD':>5} {'ON TIME':>8} {'SCORE':>6}")
    for row in comparison.ranked:
        print(
            f"{row.rank:<5} {row.supplier_name:<38} {row.total:>12,.2f} "
            f"{row.lead_time_days if row.lead_time_days is not None else '-':>5} "
            f"{str(row.on_time):>8} {row.score:>6.3f}"
        )
    for row in comparison.not_comparable:
        reasons = "; ".join(f"{i.flag}: {i.detail}" for i in row.reasons)
        print(f"  ✗ {row.supplier_name}: {reasons}")
    print(f"\n{comparison.summary}")
    for file in comparison.report_files:
        print(f"Report: {file}")


def _print_po(case) -> None:
    from procurement_agent.tools.purchase_order import render_po_message

    if case.selection:
        s = case.selection
        rank = f"rank {s.rank}" if s.rank else "not comparable"
        print(
            f"Selected: {s.supplier_id} ({rank}) by {s.selected_by}"
            f"{' — ' + s.reason if s.reason else ''}"
        )
    po = case.current_po
    if po is None:
        print("No purchase order yet.")
        return
    print(
        f"\n{po.po_number} · version {len(case.po_versions)} by {po.author} · "
        f"hash {po.content_hash()[:12]}"
    )
    for warning in po.warnings:
        print(f"  ! {warning.flag}: {warning.detail}")
    print("\n" + render_po_message(po))
    if case.po_approval:
        a = case.po_approval
        print(f"Buyer PO approval: {a.decision} by {a.decided_by} at {a.decided_at:%Y-%m-%d %H:%M}")
    print(f"State: {case.state}")


def cmd_select(args: argparse.Namespace) -> None:
    """Human choice of supplier; the system then drafts the purchase order."""
    from procurement_agent.llm.client import ClaudeLLM
    from procurement_agent.workflow.purchase_order import select_and_draft

    store = _store()
    case = select_and_draft(
        store.load(args.case_id), args.supplier_id, args.by, args.reason, ClaudeLLM(), store
    )
    _print_po(case)


def cmd_po(args: argparse.Namespace) -> None:
    _print_po(_store().load(args.case_id))


def cmd_approve_po(args: argparse.Namespace) -> None:
    from procurement_agent.workflow.purchase_order import approve_and_send_po

    store = _store()
    case = store.load(args.case_id)
    for path in approve_and_send_po(case, args.by, store):
        print(f"Document → {path}")
    print(f"Sent → {store.outbox_dir / case.current_po.po_number}")
    print(f"State: {case.state}")


def cmd_reject_po(args: argparse.Namespace) -> None:
    from procurement_agent.workflow.purchase_order import reject_po

    store = _store()
    case = reject_po(store.load(args.case_id), args.by, store, args.comment)
    print(f"State: {case.state}")


def cmd_reprocess(args: argparse.Namespace) -> None:
    from procurement_agent.config import load_buyer_config
    from procurement_agent.llm.client import ClaudeLLM
    from procurement_agent.mail.inbound import reprocess_message

    result = reprocess_message(args.message_id, _store(), load_buyer_config(), ClaudeLLM())
    print(f"{result.status}: {result.detail}")


def cmd_costs(args: argparse.Namespace) -> None:
    """AI cost: totals per purpose and model, for everything, one case or one run."""
    from procurement_agent.llm.usage import summarize

    records = _store().usage_log().read()
    summary = summarize(records, case_id=args.case, run=args.run)
    scope = f"case {args.case}" if args.case else (f"run {args.run}" if args.run else "all calls")
    print(
        f"AI cost — {scope}: {summary['calls']} calls, "
        f"{summary['input_tokens']:,} in / {summary['output_tokens']:,} out tokens, "
        f"${summary['cost_usd']:.4f} USD"
    )
    if summary["unpriced_calls"]:
        print(f"  ⚠ {summary['unpriced_calls']} calls without a configured price (not counted)")
    for title, key in (("By purpose", "by_purpose"), ("By model", "by_model")):
        print(f"\n{title}:")
        for name, row in summary[key].items():
            print(f"  {name:<28} {row['calls']:>4} calls  ${row['cost_usd']:.4f}")
    if not args.case and not args.run:
        cases: dict[str, float] = {}
        for record in records:
            if record.get("case_id"):
                cases[record["case_id"]] = cases.get(record["case_id"], 0) + (
                    record["cost_usd"] or 0
                )
        if cases:
            print("\nBy case:")
            for case_id, cost in sorted(cases.items(), key=lambda item: -item[1]):
                print(f"  {case_id:<28} ${cost:.4f}")


def cmd_edit(args: argparse.Namespace) -> None:
    from procurement_agent.workflow.approvals import edit_rfq

    store = _store()
    case = store.load(args.case_id)
    body = Path(args.body_file).read_text(encoding="utf-8") if args.body_file else args.body
    edit_rfq(case, args.by, store, message_body=body, supplier_ids=args.suppliers)
    _print_case(case)


def cmd_approve(args: argparse.Namespace) -> None:
    """Human approval; the system then sends the exact approved RFQ (simulated)."""
    from procurement_agent.workflow.pipeline import approve_and_send

    store = _store()
    case = store.load(args.case_id)
    for path in approve_and_send(case, args.by, store):
        print(f"Sent → {path}")
    print()
    _print_case(case)


def cmd_reject(args: argparse.Namespace) -> None:
    from procurement_agent.workflow.approvals import reject_rfq

    store = _store()
    _print_case(reject_rfq(store.load(args.case_id), args.by, store, args.comment))


def cmd_outbox(args: argparse.Namespace) -> None:
    store = _store()
    case = store.load(args.case_id)
    folder = store.outbox_dir / f"RFQ-{case.case_id}"
    if not folder.exists():
        print("Nothing sent yet.")
        return
    for path in sorted(folder.glob("*.txt")):
        print(f"===== {path.name}\n{path.read_text(encoding='utf-8')}")


def cmd_serve(args: argparse.Namespace) -> None:
    """Webhook server for real email (Mailgun forwards inbound mail to it)."""
    import uvicorn

    from procurement_agent.server import INBOUND_PATH

    print(f"Buyer app: http://localhost:{args.port}/app")
    print(f"Webhook:   http://{args.host}:{args.port}{INBOUND_PATH}")
    print(
        f"Real email: expose it with `ngrok http {args.port}` and use "
        f"https://<tunnel host>{INBOUND_PATH} in the Mailgun forwarding rule.\n"
    )
    uvicorn.run("procurement_agent.server:app", host=args.host, port=args.port)


def cmd_request_changes(args: argparse.Namespace) -> None:
    """Instead of approving the RFQ or PO draft, ask for changes; the agent redoes it."""
    from datetime import date

    from procurement_agent.config import load_buyer_config
    from procurement_agent.llm.client import ClaudeLLM
    from procurement_agent.models.rfq import CaseState
    from procurement_agent.workflow.changes import request_po_changes, request_rfq_changes

    store = _store()
    case = store.load(args.case_id)
    if case.state == CaseState.PO_PENDING_APPROVAL:
        case = request_po_changes(case, args.comment, args.by, ClaudeLLM(), store)
    else:
        case = request_rfq_changes(
            case,
            args.comment,
            args.by,
            ClaudeLLM(),
            store,
            load_buyer_config(),
            date.today(),
            on_step=_print_tool_call,
        )
    print(f"{case.case_id} → {case.state}")
    print(f"Agent: {case.change_requests[-1].note}")


def cmd_memory(args: argparse.Namespace) -> None:
    """Purchase memory (Phase 20): import history, demo data, search, backfill from cases."""
    from procurement_agent.memory import history

    store = _store()
    if args.action == "stats":
        print(f"Price records by source: {store.count_prices() or 'none'}")
    elif args.action == "demo":
        print(f"Demo history (source 'demo') added: {history.load_demo_history(store)} records")
    elif args.action == "backfill":
        added = sum(history.record_case_prices(case, store) for case in store.list_cases())
        print(f"Recorded from existing cases: {added} price records")
    elif args.action == "import":
        if not args.text:
            raise SystemExit("procure memory import <file.csv|file.xlsx>")
        path = Path(args.text)
        preview = history.preview_history_import(path.read_bytes(), path.name)
        for row in preview["rows"]:
            if row["action"] == "reject":
                print(f"  row {row['row']}: rejected — {row['reason']}")
        print(
            f"Added {history.apply_history_import(preview, store)} records "
            f"({preview['summary']['reject']} rejected)"
        )
    elif args.action == "search":
        result = history.find_similar(args.text or "", "", args.unit, args.currency, store)
        s = result["stats"]
        if s["n"]:
            print(
                f"{s['n']} comparable past prices ({result['unit']}, {result['currency']}): "
                f"median {s['median']:,.2f} · min {s['min']:,.2f} · max {s['max']:,.2f} · "
                f"last {s['last']['unit_price']:,.2f} ({s['last']['date']}, "
                f"{s['last']['supplier']})"
            )
        for m in result["matches"]:
            print(
                f"  {m['date']}  {m['unit_price']:>12,.2f} {m['currency']}/{m['unit']:<5} "
                f"{m['supplier'][:28]:<28} {m['description'][:40]} ({m['source']}, "
                f"sim {m['similarity']})"
            )
        if result["not_comparable"]:
            print(f"  ({result['not_comparable']} in another unit or currency: not compared)")


def cmd_db(args: argparse.Namespace) -> None:
    """Database (Phase 18): migrate the schema, import runtime/ data, show what is stored."""
    from procurement_agent.db.engine import database_url, organization_id

    url = database_url()
    if not url:
        raise SystemExit("DATABASE_URL is not set (see .env.example; docker compose up -d db)")
    if args.action == "migrate":
        from alembic import command
        from alembic.config import Config

        root = Path(__file__).resolve().parents[2]
        config = Config(str(root / "alembic.ini"))
        config.set_main_option("script_location", str(root / "src/procurement_agent/db/migrations"))
        command.upgrade(config, "head")
        print("Schema up to date.")
        return
    from procurement_agent.db.store import PgCaseStore

    runtime = open_store().root  # the runtime/ folder (PROCURE_RUNTIME_DIR or the default)
    store = PgCaseStore(runtime, url, organization=organization_id())
    if args.action == "import-runtime":
        from procurement_agent.db.importer import import_runtime

        counts = import_runtime(runtime, store)
        print("Imported (again = no duplicates):")
        for name, count in counts.items():
            print(f"  {name:<14} {count}")
        return
    print(f"Organization {store.org} on {url.split('@')[-1]}")
    print(f"  cases          {len(store.list_cases())}")
    print(f"  audit events   {len(store.read_audit())}")
    emails = store.read_emails()
    print(
        f"  emails in/out  {sum(e['direction'] == 'in' for e in emails)} / "
        f"{sum(e['direction'] == 'out' for e in emails)}"
    )
    print(f"  chat messages  {len(store.chat().messages())}")
    print(f"  AI calls       {len(store.usage_log().read())}")


def cmd_org(args: argparse.Namespace) -> None:
    """Companies and members (V1-04). Companies are created here only (no public sign-up)."""
    import json
    from datetime import UTC, datetime

    from procurement_agent import auth
    from procurement_agent.accounts import AccountError, Member, Role, open_accounts
    from procurement_agent.config import BuyerConfig

    accounts = open_accounts()
    try:
        if args.action == "list":
            for org in accounts.organizations():
                members = accounts.members(org.id)
                print(f"{org.id:<16} {org.name}  mailbox={org.mailbox or '-'}  "
                      f"settings={'own' if org.settings else 'default file'}")  # fmt: skip
                for m in members:
                    print(f"    {m.id:>4} {m.email:<36} {m.name:<20} {m.role}"
                          f"{'' if m.active else '  (inactive)'}")  # fmt: skip
            return
        if args.action == "create":
            if not (args.org and args.name and args.admin_email and args.admin_name):
                raise SystemExit("create needs: ORG --name --admin-email --admin-name [--mailbox]")
            org, admin = auth.create_organization(
                accounts, args.org, args.name, args.mailbox, args.admin_email, args.admin_name
            )
            print(
                f"Company {org.id} ({org.name}), mailbox {org.mailbox or '-'}; admin {admin.email}"
            )
            return
        if args.action == "settings":
            org = accounts.organization(args.org or "")
            if org is None or not args.file:
                raise SystemExit(
                    "settings needs: ORG --file path/to/buyer.json (company must exist)"
                )
            data = json.loads(Path(args.file).read_text(encoding="utf-8"))
            BuyerConfig.model_validate(data)  # refuse invalid settings before saving
            accounts.save_organization(org.model_copy(update={"settings": data}))
            print(f"Settings of {org.id} saved from {args.file}")
            return
        if args.action == "add-member":
            if not (args.org and args.email and args.member_name):
                raise SystemExit("add-member needs: ORG --email --member-name [--role buyer|admin]")
            member = accounts.save_member(
                Member(
                    id="",
                    organization_id=args.org,
                    email=args.email,
                    name=args.member_name,
                    role=Role(args.role),
                )  # fmt: skip
            )
            print(f"Member {member.email} ({member.role}) added to {args.org}")
            return
        if args.action == "link":
            if not args.email:
                raise SystemExit("link needs: --email")
            links = []
            auth.request_login_link(
                args.email, accounts, datetime.now(UTC), lambda e, link, c: links.append(link)
            )
            print(links[0] if links else "No active member with that email (or hourly limit)")
    except AccountError as error:
        raise SystemExit(str(error)) from error


def cmd_notify(args: argparse.Namespace) -> None:
    """Buyer notifications (V1-05): send a test email to the company's members, or list them."""
    from procurement_agent import notify
    from procurement_agent.config import load_buyer_config

    store = _store()
    if args.action == "list":
        for r in notify.records(store)[: args.limit]:
            print(f"{r['at'][:16]}  {r['status']:<7} x{r['attempts']}  {r['subject']}"
                  f"{'  ← ' + r['error'] if r['error'] else ''}")  # fmt: skip
        return
    to = notify.recipients(load_buyer_config())
    if not to:
        raise SystemExit("No active members in this company (procure org list)")
    notify.send_email(to, "Test notification", "Notifications work for this company.\n", store)
    print(f"Test notification sent to {', '.join(to)}")


def cmd_invite(args: argparse.Namespace) -> None:
    """Invite more suppliers to a sent RFQ (the command is the buyer's approval)."""
    from datetime import date

    from procurement_agent.config import load_buyer_config
    from procurement_agent.workflow.invitations import candidate_suppliers, invite_suppliers

    store, config = _store(), load_buyer_config()
    case = store.load(args.case_id)
    if not args.supplier_ids:
        print(f"Suppliers that could be invited to {case.case_id}:")
        for s in candidate_suppliers(case, config):
            print(f"  {s.id:<10} {s.name} ({s.city}, {s.country})")
        return
    case = invite_suppliers(case, args.supplier_ids, args.by, store, config, date.today())
    print(
        f"Invited {', '.join(args.supplier_ids)} → {case.state}, "
        f"answer by {case.current_rfq.response_deadline}"
    )


def cmd_check_deadlines(args: argparse.Namespace) -> None:
    """Close quote reception of every case whose RFQ response deadline has passed."""
    from datetime import UTC, datetime

    from procurement_agent.config import load_buyer_config
    from procurement_agent.workflow.deadlines import check_deadlines

    result = check_deadlines(_store(), load_buyer_config(), datetime.now(UTC))
    print(f"Checked {result.checked} cases receiving quotes; closed: {result.closed or 'none'}")
    for case_id, error in result.errors.items():
        print(f"  error in {case_id}: {error}")


def cmd_inbox(args: argparse.Namespace) -> None:
    from procurement_agent.mail.inbound import read_inbox

    records = read_inbox(_store(), args.mailbox)
    if not records:
        print("Inbox is empty.")
        return
    for record in records:
        payload = record["payload"]
        print(
            f"{payload['received_at'][:16]}  {record['mailbox']:<12} {record['status']:<8} "
            f"from {payload['from_email']} to {payload.get('recipient') or payload['to']}"
        )
        print(f"    {payload['subject']}" + (f"  — {record['detail']}" if record["detail"] else ""))
        for attachment in payload.get("attachments", []):
            state = attachment.get("note") or f"read, {len(attachment.get('text', ''))} chars"
            print(f"    📎 {attachment['name']} ({state})")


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

    p = sub.add_parser(
        "run", help="Whole automatic flow for a file: intake → agent → approval gate"
    )
    p.add_argument("file")
    p.add_argument("--replace", action="store_true", help="Replace an existing case for it")
    p.set_defaults(func=cmd_run)

    p = sub.add_parser("draft-rfq", help="Run the RFQ agent on an existing case")
    p.add_argument("case_id")
    p.set_defaults(func=cmd_draft_rfq)

    p = sub.add_parser("edit", help="Human edit of a pending RFQ (keeps the agent's version)")
    p.add_argument("case_id")
    p.add_argument("--by", required=True, help="Your name")
    p.add_argument("--body", help="New message text")
    p.add_argument("--body-file", help="Read the new message text from a file")
    p.add_argument("--suppliers", nargs="+", help="New supplier list")
    p.set_defaults(func=cmd_edit)

    p = sub.add_parser("approve", help="Approve the pending RFQ (human only); it is then sent")
    p.add_argument("case_id")
    p.add_argument("--by", required=True, help="Your name (required)")
    p.set_defaults(func=cmd_approve)

    p = sub.add_parser("reject", help="Reject the pending RFQ (closes the case)")
    p.add_argument("case_id")
    p.add_argument("--by", required=True, help="Your name (required)")
    p.add_argument("--comment")
    p.set_defaults(func=cmd_reject)

    p = sub.add_parser("simulate-replies", help="Simulated suppliers answer a sent RFQ")
    p.add_argument("case_id")
    p.add_argument("--seed", type=int, default=0, help="Change it to get different replies")
    p.set_defaults(func=cmd_simulate_replies)

    p = sub.add_parser("quotes", help="Show the quotes received for a case")
    p.add_argument("case_id")
    p.set_defaults(func=cmd_quotes)

    p = sub.add_parser("compare", help="Show the quote comparison and its report files")
    p.add_argument("case_id")
    p.set_defaults(func=cmd_compare)

    p = sub.add_parser("select", help="Choose the supplier (human); the PO is then drafted")
    p.add_argument("case_id")
    p.add_argument("supplier_id")
    p.add_argument("--by", required=True, help="Your name")
    p.add_argument("--reason", help="Required unless you choose rank 1")
    p.set_defaults(func=cmd_select)

    p = sub.add_parser("po", help="Show the purchase order")
    p.add_argument("case_id")
    p.set_defaults(func=cmd_po)

    p = sub.add_parser("approve-po", help="Approve the PO (human only); it is then sent")
    p.add_argument("case_id")
    p.add_argument("--by", required=True)
    p.set_defaults(func=cmd_approve_po)

    p = sub.add_parser("reject-po", help="Reject the PO (closes the case)")
    p.add_argument("case_id")
    p.add_argument("--by", required=True)
    p.add_argument("--comment")
    p.set_defaults(func=cmd_reject_po)

    p = sub.add_parser("reprocess", help="Process a stored inbound email again (by Message-Id)")
    p.add_argument("message_id", help="Message-Id or a unique part of it")
    p.set_defaults(func=cmd_reprocess)

    p = sub.add_parser("memory", help="Purchase memory: stats | demo | backfill | import | search")
    p.add_argument("action", choices=["stats", "demo", "backfill", "import", "search"])
    p.add_argument("text", nargs="?", help="file to import, or the item to search")
    p.add_argument("--unit")
    p.add_argument("--currency")
    p.set_defaults(func=cmd_memory)

    p = sub.add_parser("db", help="Database: migrate | import-runtime | status")
    p.add_argument("action", choices=["migrate", "import-runtime", "status"])
    p.set_defaults(func=cmd_db)

    p = sub.add_parser(
        "org", help="Companies and members: list | create | settings | add-member | link"
    )
    p.add_argument("action", choices=["list", "create", "settings", "add-member", "link"])
    p.add_argument("org", nargs="?", help="Company id, e.g. acme")
    p.add_argument("--name", help="Company name")
    p.add_argument("--mailbox", help="Inbound mailbox, e.g. pa-acme")
    p.add_argument("--admin-email")
    p.add_argument("--admin-name")
    p.add_argument("--file", help="Settings JSON (same shape as config/buyer.json)")
    p.add_argument("--email", help="Member email (add-member, link)")
    p.add_argument("--member-name")
    p.add_argument("--role", choices=["buyer", "admin"], default="buyer")
    p.set_defaults(func=cmd_org)

    p = sub.add_parser("notify", help="Buyer notifications: test | list")
    p.add_argument("action", choices=["test", "list"])
    p.add_argument("--limit", type=int, default=20)
    p.set_defaults(func=cmd_notify)

    p = sub.add_parser("request-changes", help="Ask for changes on the RFQ or PO draft")
    p.add_argument("case_id")
    p.add_argument("comment")
    p.add_argument("--by", required=True, help="Your name")
    p.set_defaults(func=cmd_request_changes)

    p = sub.add_parser("invite", help="Invite more suppliers to a sent RFQ (no IDs: list them)")
    p.add_argument("case_id")
    p.add_argument("supplier_ids", nargs="*")
    p.add_argument("--by", required=False, default="", help="Your name (the approval)")
    p.set_defaults(func=cmd_invite)

    p = sub.add_parser("check-deadlines", help="Close quote reception of overdue RFQs")
    p.set_defaults(func=cmd_check_deadlines)

    p = sub.add_parser("costs", help="AI cost per case, purpose and model")
    p.add_argument("--case", help="Only this case")
    p.add_argument("--run", help="Only this run, e.g. eval:quote")
    p.set_defaults(func=cmd_costs)

    p = sub.add_parser("outbox", help="Show the messages sent for a case")
    p.add_argument("case_id")
    p.set_defaults(func=cmd_outbox)

    p = sub.add_parser("serve", help="Run the webhook server for real email (Mailgun)")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8000)
    p.set_defaults(func=cmd_serve)

    p = sub.add_parser("inbox", help="List inbound emails stored in our mailboxes")
    p.add_argument("--mailbox", help="Only this mailbox (e.g. pa-alexis)")
    p.set_defaults(func=cmd_inbox)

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
