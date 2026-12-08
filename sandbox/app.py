"""Sandbox UI: watch the agent work on a request, stage by stage. See sandbox/SPEC.md.

Run: uv run streamlit run sandbox/app.py
Observation only: the user picks a request and presses Run; the agent does the rest.
Only stages the agent can already perform are shown. No business logic here.
"""

import os
from datetime import date, datetime
from pathlib import Path

import streamlit as st

from procurement_agent.config import EmailMode, load_buyer_config
from procurement_agent.llm.client import ClaudeLLM, model_name
from procurement_agent.llm.usage import UsageLog, summarize
from procurement_agent.mail.addresses import buyer_address, effective_supplier_email
from procurement_agent.mail.inbound import read_inbox
from procurement_agent.models import NextAction
from procurement_agent.models.rfq import Case, CaseState
from procurement_agent.rules.reception import quote_status
from procurement_agent.simulation.suppliers import load_facts, simulate_replies
from procurement_agent.store import DEFAULT_RUNTIME_DIR, CaseNotFoundError, CaseStore
from procurement_agent.tools.purchase_order import render_po_message
from procurement_agent.tools.rfq import render_rfq_message
from procurement_agent.tools.suppliers import load_suppliers
from procurement_agent.workflow.approvals import reject_rfq
from procurement_agent.workflow.pipeline import approve_and_send, run_pipeline
from procurement_agent.workflow.purchase_order import (
    approve_and_send_po,
    reject_po,
    select_and_draft,
)

ROOT = Path(__file__).resolve().parents[1]
DEMO_DIR = ROOT / "demo" / "requests"
BENCHMARK_DIR = ROOT / "resources" / "examples" / "inputs"
SUPPORTED = {".txt", ".eml", ".pdf", ".xlsx", ".json"}
SANDBOX_INBOX_ADDRESS = "purchasing@demo-manufacturing.example"

ACTION_COLORS = {
    "RFQ": "green",
    "CONTRACT_RELEASE": "blue",
    "HOLD_FOR_APPROVAL": "orange",
    "CLARIFY": "orange",
    "DO_NOT_SOURCE": "gray",
}
SENT_STATES = (
    CaseState.RFQ_SENT,
    CaseState.RECEIVING_QUOTES,
    CaseState.QUOTES_CLOSED,
    CaseState.QUOTES_INSUFFICIENT,
    CaseState.COMPARISON_READY,
    CaseState.SUPPLIER_SELECTED,
    CaseState.PO_PENDING_APPROVAL,
    CaseState.PO_APPROVED,
    CaseState.PO_REJECTED,
    CaseState.PO_SENT,
)
PO_STATES = SENT_STATES[5:]
MIME = {
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "pdf": "application/pdf",
}
# Plain-language meaning of each audit event.
AUDIT_EVENTS = {
    "case_created": "Request received, read and decided (case created).",
    "case_deleted": "Case deleted (re-run or manual delete).",
    "rfq_drafting_started": "Request is RFQ-ready: the agent starts working.",
    "suppliers_searched": "The agent searched suppliers.",
    "rfq_drafted": "The agent drafted the RFQ.",
    "rfq_awaiting_buyer_approval": "The agent passed the RFQ to the buyer for review. "
    "Nothing was sent.",
    "agent_failed": "The agent stopped without finishing.",
    "rfq_edited": "The buyer edited the RFQ (the agent's version is kept).",
    "rfq_approved": "The buyer approved the RFQ.",
    "rfq_rejected": "The buyer rejected the RFQ.",
    "rfq_sent": "The system sent the approved RFQ to the suppliers.",
    "quote_received": "A supplier reply arrived, was matched to this RFQ and read.",
    "quote_rejected": "A message could not be matched to an RFQ/invited supplier.",
    "reception_closed": "Quote reception closed: ready to compare.",
    "reception_insufficient": "Deadline passed with too few valid quotes.",
    "comparison_ready": "Final comparison computed, reports written, buyer notified.",
    "supplier_selected": "The buyer chose the supplier.",
    "po_drafted": "The purchase order was drafted (content by code, cover text by the LLM).",
    "po_edited": "The buyer edited the PO message (the system's version is kept).",
    "po_approved": "The buyer approved the purchase order.",
    "po_rejected": "The buyer rejected the purchase order.",
    "po_sent": "The system sent the approved purchase order and wrote its documents.",
}
STEP_LABELS = {
    "parse": "Reading the document",
    "extract": f"Extracting the request with {model_name()}",
    "decide": "Deciding the next action",
    "store": "Saving the case",
    "agent": "RFQ agent working (searching suppliers, drafting, submitting)",
}
# Where the automatic flow ends for requests that do not go to RFQ.
FLOW_END = {
    NextAction.CLARIFY: "Flow ends: the requester must answer the questions above.",
    NextAction.HOLD_FOR_APPROVAL: "Flow ends: the request needs internal approval first.",
    NextAction.CONTRACT_RELEASE: "Flow ends: release against the existing contract (no RFQ).",
    NextAction.DO_NOT_SOURCE: "Flow ends: the request is cancelled.",
}


@st.cache_resource
def get_llm() -> ClaudeLLM:
    return ClaudeLLM()


def get_store() -> CaseStore:
    return CaseStore(Path(os.environ.get("PROCURE_RUNTIME_DIR", DEFAULT_RUNTIME_DIR)))


def inbox_dir() -> Path:
    path = get_store().root / "sandbox_inbox"
    path.mkdir(parents=True, exist_ok=True)
    return path


# --- Input (sidebar) --------------------------------------------------------------------------


def files_in(folder: Path) -> list[Path]:
    if not folder.exists():
        return []
    return sorted(p for p in folder.rglob("*") if p.suffix.lower() in SUPPORTED)


def write_email(sender: str, subject: str, body: str) -> Path:
    path = inbox_dir() / f"email-{datetime.now():%Y%m%d-%H%M%S}.txt"
    path.write_text(
        f"From: {sender}\nTo: {SANDBOX_INBOX_ADDRESS}\nSubject: {subject}\n\n{body}\n",
        encoding="utf-8",
    )
    return path


def pick_request() -> Path | None:
    sources = ["Demo requests", "Write an email", "Upload a file"]
    if BENCHMARK_DIR.exists():
        sources.insert(1, "Benchmark inputs")
    source = st.sidebar.radio("Request", sources)
    if source == "Demo requests":
        return st.sidebar.selectbox("File", files_in(DEMO_DIR), format_func=lambda p: p.name)
    if source == "Benchmark inputs":
        return st.sidebar.selectbox(
            "File", files_in(BENCHMARK_DIR), format_func=lambda p: f"{p.parent.name}/{p.name}"
        )
    if source == "Write an email":
        sender = st.sidebar.text_input("From", "warehouse@demo-manufacturing.example")
        subject = st.sidebar.text_input("Subject", "Purchase request")
        body = st.sidebar.text_area("Body", height=180)
        return ("email", sender, subject, body) if body.strip() else None
    upload = st.sidebar.file_uploader("File", type=[s.lstrip(".") for s in SUPPORTED])
    if upload is None:
        return None
    path = inbox_dir() / upload.name
    path.write_bytes(upload.getvalue())
    return path


def run(choice) -> None:
    path = write_email(*choice[1:]) if isinstance(choice, tuple) else choice
    with st.status("Agent working...", expanded=True) as status:
        try:
            result = run_pipeline(
                path,
                get_llm(),
                get_store(),
                load_buyer_config(),
                date.today(),
                replace=True,
                on_step=lambda step: st.write(f"• {STEP_LABELS[step]}"),
                on_tool_call=lambda call: st.write(
                    f"  {'✗' if call.is_error else '✓'} `{call.tool}`"
                ),
            )
        except Exception as error:  # show any failure of the run instead of a stack trace
            status.update(label=f"Failed: {type(error).__name__}", state="error")
            st.session_state.flash = f"{type(error).__name__}: {error}"
            return
        state = "error" if result.error else "complete"
        status.update(label=f"Stopped at: {result.case.state}", state=state, expanded=False)
    st.session_state.case_id = result.case.case_id


# --- Stages -----------------------------------------------------------------------------------


def stage(title: str, raw=None, key: str = ""):
    """A bordered card with a 'Raw' toggle showing the stored data of that stage."""
    box = st.container(border=True)
    header, toggle = box.columns([5, 1])
    header.markdown(f"**{title}**")
    if raw is not None and toggle.toggle("Raw", key=f"raw-{key}"):
        box.json(raw)
    return box


def render_received(case: Case) -> None:
    doc = case.inbound
    box = stage("1. Received", key="received")
    box.markdown(f"📄 `{doc.file_name}` · format **{doc.source_format}**")
    for field in ("from", "to", "date", "subject", "attachments"):
        if field in doc.metadata:
            box.markdown(f"**{field.title()}:** {doc.metadata[field]}")


def render_parsed(case: Case) -> None:
    doc = case.inbound
    box = stage("2. Read (text given to the LLM)", raw=doc.model_dump(), key="parsed")
    box.code(doc.text, language=None)


def render_extracted(case: Case) -> None:
    request = case.purchase_request
    box = stage(
        f"3. Extracted by {model_name()}", raw=request.model_dump(mode="json"), key="extracted"
    )
    left, right = box.columns(2)
    left.markdown(
        f"**Request ID:** {request.request_id or '—'}  \n"
        f"**Department:** {request.department or '—'}  \n"
        f"**Requester:** {request.requester or '—'}  \n"
        f"**Cost center:** {request.cost_center or '—'}"
    )
    right.markdown(
        f"**Delivery site:** {request.delivery_site or '—'}  \n"
        f"**Required by:** {request.required_by or '—'}  \n"
        f"**Requisition approval (requester side):** {request.requisition_approval}  \n"
        f"**Priority:** {request.priority}  \n"
        f"**Contract:** {request.contract_reference or '—'}"
    )
    box.dataframe(
        [
            {
                "Description": i.description,
                "Quantity": i.quantity,
                "Unit": i.unit,
                "Specifications": i.specifications,
            }
            for i in request.items
        ],
        hide_index=True,
        width="stretch",
    )
    for flag in request.security_flags:
        box.error(f"⚠ Security check: {flag}")
    if request.missing_fields:
        box.error("Missing: " + ", ".join(request.missing_fields))
    for gap in request.spec_gaps:
        box.warning(f"Spec gap (blocking): {gap}")
    for tip in request.spec_suggestions:
        box.caption(f"💡 Suggestion for the buyer (advisory): {tip}")


def render_follow_ups(case: Case) -> None:
    raw = {
        "follow_ups": [f.model_dump(mode="json") for f in case.follow_ups],
        "previous_request_versions": [r.model_dump(mode="json") for r in case.request_history],
    }
    box = stage("4b. Follow-ups (corrections, duplicates, cancellations)", raw=raw, key="follow")
    colors = {"APPLIED": "green", "NEEDS_BUYER": "orange", "RECORDED": "gray"}
    for record in case.follow_ups:
        box.markdown(
            f"`{record.at:%Y-%m-%d %H:%M}` **{record.kind}** · "
            f":{colors.get(record.status, 'gray')}[{record.status}] · {record.summary}"
        )
        for change in record.changes:
            box.markdown(
                f"- {change['field']} (item {change['item']}): "
                f"{change['old']} → **{change['new']}**"
            )
        for rejected in record.rejected_changes:
            box.caption(f"not applied: {rejected}")
        if record.detail:
            box.caption(record.detail)


def render_decision(case: Case) -> None:
    decision = case.decision
    box = stage("4. Decision (rule in code)", raw=decision.model_dump(mode="json"), key="decision")
    box.markdown(f"### :{ACTION_COLORS.get(decision.action, 'gray')}[{decision.action}]")
    for reason in decision.reasons:
        box.markdown(f"- {reason}")
    if not decision.reasons:
        box.caption("No blocking reasons.")


def case_view(case: Case) -> None:
    st.header(f"Case {case.case_id}")
    cost = summarize(UsageLog(get_store().root / "usage.jsonl").read(), case_id=case.case_id)
    if cost["calls"]:
        st.caption(
            f"🤖 AI cost of this case: **${cost['cost_usd']:.4f}** · {cost['calls']} calls · "
            + " · ".join(
                f"{name} ${row['cost_usd']:.4f}" for name, row in cost["by_purpose"].items()
            )
        )
    if case.notifications:
        st.success(f"🔔 {case.notifications[-1].message}")
    render_received(case)
    render_parsed(case)
    render_extracted(case)
    render_decision(case)
    if case.follow_ups:
        render_follow_ups(case)
    if case.decision.action != NextAction.RFQ:
        st.info(FLOW_END[case.decision.action])
    else:
        render_agent(case)
        if case.current_rfq:
            render_rfq(case)
        if case.state not in (CaseState.INTAKE_DONE, CaseState.RFQ_DRAFTING):
            render_approval(case)
        if case.state in SENT_STATES:
            render_sent(case)
        if case.state in SENT_STATES:
            render_quotes(case)
        if case.comparison is not None:
            render_comparison(case)
        if case.state == CaseState.COMPARISON_READY or case.selection:
            render_selection(case)
        if case.current_po:
            render_po(case)
            render_po_approval(case)
        if case.state == CaseState.PO_SENT:
            render_po_sent(case)
    with st.expander("Audit trail (raw)"):
        for event in get_store().read_audit(case.case_id):
            meaning = AUDIT_EVENTS.get(event.event, "")
            st.markdown(f"`{event.at:%H:%M:%S}` **{event.event}** · {event.actor} — {meaning}")
            if event.details:
                st.json(event.details, expanded=False)


def render_agent(case: Case) -> None:
    raw = [c.model_dump(mode="json") for c in case.agent_trajectory]
    box = stage("5. RFQ agent: what it did (tool calls)", raw=raw, key="agent")
    for number, call in enumerate(case.agent_trajectory, start=1):
        mark = ":red[✗ error]" if call.is_error else ":green[✓]"
        with box.expander(f"{number}. {call.tool}  {mark}", expanded=False):
            st.markdown("**Agent asked:**")
            st.json(call.input)
            st.markdown("**Code answered:**")
            if call.is_error:
                st.error(call.output)
            else:
                st.json(call.output)
    if case.agent_note:
        box.markdown(f"🤖 *{case.agent_note}*")
    if case.state == CaseState.RFQ_DRAFTING:
        box.error("The agent stopped without submitting the RFQ for approval.")


def render_rfq(case: Case) -> None:
    rfq = case.current_rfq
    box = stage(
        "6. RFQ draft", raw=[v.model_dump(mode="json") for v in case.rfq_versions], key="rfq"
    )
    suppliers = {s.id: s for s in load_suppliers()}
    box.markdown(
        f"**{rfq.rfq_id}** · by **{rfq.author}** · hash `{rfq.content_hash()[:12]}` · "
        f"invited: {', '.join(f'{i} ({suppliers[i].name})' for i in rfq.supplier_ids)}"
    )
    settings = load_buyer_config().email
    first = suppliers[rfq.supplier_ids[0]]
    to = effective_supplier_email(first, list(suppliers), settings)
    box.caption(f"What {first.name} will receive (from {buyer_address(settings)}):")
    box.code(render_rfq_message(rfq, first, to_address=to), language=None)


def render_approval(case: Case) -> None:
    raw = case.approval.model_dump(mode="json") if case.approval else None
    box = stage("7. Your approval as buyer", raw=raw, key="approval")
    box.caption(
        "Authorizes sending this RFQ to the suppliers. Different from the requisition approval "
        "in stage 3, which came from the requester's side."
    )
    if case.approval:
        a = case.approval
        color = "green" if a.decision == "APPROVED" else "red"
        box.markdown(
            f":{color}[**{a.decision}**] by **{a.decided_by}** at {a.decided_at:%Y-%m-%d %H:%M}"
            f" · hash `{a.content_hash[:12]}`" + (f" · {a.comment}" if a.comment else "")
        )
        return
    box.markdown("⏸ **The agent is waiting for your approval.** Nothing is sent until you approve.")
    name = box.text_input("Your name", key="approver")
    col1, col2 = box.columns(2)
    col1.button(
        "✅ Approve and send",
        type="primary",
        on_click=decide,
        args=(approve_and_send, case.case_id, name),
    )
    comment = col2.text_input("Rejection comment", key="reject_comment")
    col2.button("❌ Reject", on_click=decide, args=(reject_rfq, case.case_id, name, comment))


def real_email() -> bool:
    """mailgun mode: real emails out, real replies in (no supplier simulator)."""
    return load_buyer_config().email.mode == EmailMode.MAILGUN


def decide(action, case_id: str, name: str, *extra) -> None:
    store = get_store()
    try:
        action(store.load(case_id), name, store, *extra)
    except ValueError as error:  # RfqError and other refusals
        st.session_state.flash = f"Refused: {error}"
        return
    if action is approve_and_send and not real_email():
        st.session_state.simulate = case_id  # simulated suppliers answer on the next run


def run_supplier_simulation(case_id: str) -> None:
    """Simulated suppliers (outside world) answer through the real webhook, live."""
    names = {s.id: s.name for s in load_suppliers()}
    with st.status("Suppliers are replying (simulated)...", expanded=True) as status:

        def show(reply) -> None:
            who = names[reply.facts.supplier_id]
            if reply.receipt is None:
                st.write(f"• {who}: no reply")
            else:
                flags = ", ".join(i.flag for i in reply.receipt.quote.issues) or "no issues"
                st.write(f"• {who}: quote received and read by {model_name()} ({flags})")

        simulate_replies(case_id, get_llm(), get_store(), load_buyer_config(), on_reply=show)
        state = get_store().load(case_id).state
        status.update(label=f"Reception: {state}", state="complete", expanded=False)


def render_sent(case: Case) -> None:
    folder = get_store().outbox_dir / f"RFQ-{case.case_id}"
    box = stage("8. Sent to suppliers (simulated)", key="sent")
    for path in sorted(folder.glob("*.txt")):
        with box.expander(path.name):
            st.code(path.read_text(encoding="utf-8"), language=None)


def render_quotes(case: Case) -> None:
    origin = "real email" if real_email() else "suppliers simulated"
    box = stage(f"9. Quotes received ({origin})", key="quotes")
    rfq = case.current_rfq
    if real_email() and case.state in (CaseState.RFQ_SENT, CaseState.RECEIVING_QUOTES):
        box.info("Waiting for real supplier replies. Press 🔄 Refresh after replying.")
        box.button("🔄 Refresh", key="refresh-quotes")
    if not case.quotes and case.state == CaseState.RFQ_SENT:
        if not real_email():
            box.caption("Waiting for supplier replies.")
        return
    latest = max((q.received_at for q in case.quotes), default=None)
    if latest:
        status = quote_status(case, load_buyer_config(), latest)
        box.markdown(
            f"**Reception: {case.state}** · received {status.received}/{status.invited} · "
            f"valid {status.valid} (minimum {status.min_quotes}) · deadline {status.deadline}"
        )
    elif case.state == CaseState.QUOTES_INSUFFICIENT:
        box.markdown(f"**Reception: {case.state}** · no supplier replied before the deadline")
    names = {s.id: s.name for s in load_suppliers()}
    facts = {f.supplier_id: f for f in load_facts(case.case_id, get_store())}
    quotes = {q.supplier_id: q for q in case.current_quotes()}
    for supplier_id in rfq.supplier_ids:
        quote = quotes.get(supplier_id)
        if quote is None:
            box.markdown(f"**{names[supplier_id]}** — :gray[no reply]")
            continue
        flags = " ".join(f":orange[{i.flag}]" for i in quote.issues) or ":green[no issues]"
        with box.expander(f"{names[supplier_id]} · {quote.status} · {flags}"):
            st.markdown("**📨 Email received**")
            st.code(f"Subject: {quote.payload.subject}\n\n{quote.payload.body}", language=None)
            for attachment in quote.payload.attachments:
                state = attachment.note or "read"
                st.markdown(f"📎 **{attachment.name}** · {attachment.content_type} · {state}")
                if attachment.text:
                    with st.expander(f"Text read from {attachment.name}"):
                        st.code(attachment.text, language=None)
            st.markdown(f"**Read by {model_name()}**")
            st.dataframe(
                [
                    {
                        "RFQ item": rfq.items[i.rfq_item - 1].description,
                        "Price as written": i.price,
                        "Covers units": i.price_per_quantity,
                        "Unit": i.unit or "(not stated)",
                        "Unit price": i.unit_price,
                    }
                    for i in quote.items
                ],
                hide_index=True,
                width="stretch",
            )
            incoterm = (
                f"{quote.incoterm.rule} {quote.incoterm.named_place}" if quote.incoterm else "—"
            )
            st.markdown(
                f"Currency **{quote.currency or quote.currency_raw or '—'}** · {incoterm} · "
                f"lead time **{quote.lead_time_days} d** · valid until {quote.valid_until} · "
                f"payment: {quote.payment_terms or '—'}"
            )
            for cost in quote.cost_lines:
                st.markdown(f"+ {cost.kind}: {cost.amount} ({cost.description})")
            for issue in quote.issues:
                st.warning(f"{issue.flag}: {issue.detail}")
            if quote.error:
                st.error(f"Extraction failed: {quote.error}")
            if st.toggle("Raw quote", key=f"raw-quote-{supplier_id}"):
                st.json(quote.model_dump(mode="json"))
            if supplier_id in facts and st.toggle(
                "Simulator facts (ground truth)", key=f"facts-{supplier_id}"
            ):
                st.json(facts[supplier_id].model_dump(mode="json"))


def render_comparison(case: Case) -> None:
    comparison = case.comparison
    box = stage(
        f"10. Comparison ({comparison.status}, computed by code)",
        raw=comparison.model_dump(mode="json"),
        key="comparison",
    )
    weights = comparison.weights
    box.caption(
        f"Score = price {weights['price']:.0%} (lowest total / total) + lead time "
        f"{weights['lead_time']:.0%} (shortest / lead). Totals in {comparison.currency}, with "
        "RFQ quantities and extra costs. The ranking is a recommendation: the buyer chooses."
    )
    box.info(comparison.summary)
    if comparison.ranked:
        box.markdown("**Ranking**")
        box.dataframe(
            [
                {
                    "Rank": r.rank,
                    "Supplier": r.supplier_name,
                    "Total": r.total,
                    "Extra costs": r.extra_costs,
                    "Lead time (days)": r.lead_time_days,
                    "On time": r.on_time,
                    "Price score": r.price_score,
                    "Lead score": r.lead_score,
                    "Score": r.score,
                    "Warnings": ", ".join(w.flag for w in r.warnings),
                }
                for r in comparison.ranked
            ],
            hide_index=True,
            width="stretch",
        )
    if comparison.not_comparable:
        box.markdown("**Not comparable** (shown, outside the ranking)")
        box.dataframe(
            [
                {
                    "Supplier": r.supplier_name,
                    "Total as quoted": r.total,
                    "Currency": r.currency,
                    "Reasons": "; ".join(f"{i.flag}: {i.detail}" for i in r.reasons),
                }
                for r in comparison.not_comparable
            ],
            hide_index=True,
            width="stretch",
        )
    if not comparison.report_files:
        box.caption("Reports are written when the comparison is FINAL.")
    columns = box.columns(max(1, len(comparison.report_files)))
    for column, file in zip(columns, comparison.report_files, strict=False):
        path = Path(file)
        if path.exists():
            extension = path.suffix.lstrip(".").lower()
            column.download_button(
                f"⬇ {extension.upper()}",
                data=path.read_bytes(),
                file_name=path.name,
                mime=MIME.get(extension, "application/octet-stream"),
                key=f"download-{extension}",
            )


def render_selection(case: Case) -> None:
    box = stage(
        "11. Your choice of supplier",
        key="selection",
        raw=case.selection.model_dump(mode="json") if case.selection else None,
    )
    if case.selection:
        s = case.selection
        rank = f"rank #{s.rank}" if s.rank else "not comparable"
        box.markdown(
            f"Chosen **{s.supplier_id}** ({rank}) by **{s.selected_by}** at "
            f"{s.selected_at:%Y-%m-%d %H:%M}" + (f" — *{s.reason}*" if s.reason else "")
        )
        return
    box.markdown("⏸ **Waiting for your choice.** Nothing happens until you choose.")
    rows = case.comparison.ranked + case.comparison.not_comparable
    labels = {
        r.supplier_id: (
            f"#{r.rank} · {r.supplier_name} · {r.total:,.2f} {r.currency}"
            if r.rank
            else f"not comparable · {r.supplier_name}"
        )
        for r in rows
    }
    supplier = box.selectbox("Supplier", list(labels), format_func=labels.get, key="choice")
    name = box.text_input("Your name", key="chooser")
    reason = box.text_input("Reason (required unless you choose #1)", key="choice_reason")
    if box.button("Choose and draft the purchase order", type="primary"):
        st.session_state.select = (case.case_id, supplier, name, reason)
        st.rerun()


def run_selection(case_id: str, supplier: str, name: str, reason: str) -> None:
    store = get_store()
    with st.status(f"Drafting the purchase order with {model_name()}...") as status:
        try:
            select_and_draft(store.load(case_id), supplier, name, reason, get_llm(), store)
        except ValueError as error:
            status.update(label="Refused", state="error")
            st.session_state.flash = f"Refused: {error}"
            return
        status.update(label="Purchase order drafted", state="complete")


def render_po(case: Case) -> None:
    po = case.current_po
    box = stage(
        "12. Purchase order (content by code, cover text by the LLM)",
        key="po",
        raw=[v.model_dump(mode="json") for v in case.po_versions],
    )
    box.markdown(f"**{po.po_number}** · by **{po.author}** · hash `{po.content_hash()[:12]}`")
    for warning in po.warnings:
        box.warning(f"Chosen quote was not comparable — {warning.flag}: {warning.detail}")
    box.dataframe(
        [
            {
                "#": line.rfq_item,
                "Description": line.description,
                "Quantity": line.quantity,
                "Unit": line.unit,
                "Unit price": line.unit_price,
                "Line total": line.line_total,
            }
            for line in po.lines
        ],
        hide_index=True,
        width="stretch",
    )
    box.caption(f"What {po.supplier_name} will receive:")
    box.code(render_po_message(po), language=None)


def render_po_approval(case: Case) -> None:
    box = stage(
        "13. Your approval of the purchase order",
        key="po_approval",
        raw=case.po_approval.model_dump(mode="json") if case.po_approval else None,
    )
    if case.po_approval:
        a = case.po_approval
        color = "green" if a.decision == "APPROVED" else "red"
        box.markdown(
            f":{color}[**{a.decision}**] by **{a.decided_by}** at "
            f"{a.decided_at:%Y-%m-%d %H:%M} · hash `{a.content_hash[:12]}`"
            + (f" · {a.comment}" if a.comment else "")
        )
        return
    box.markdown("⏸ **Waiting for your approval.** The PO is not sent until you approve.")
    name = box.text_input("Your name", key="po_approver")
    col1, col2 = box.columns(2)
    col1.button(
        "✅ Approve and send PO",
        type="primary",
        on_click=decide,
        args=(approve_and_send_po, case.case_id, name),
    )
    comment = col2.text_input("Rejection comment", key="po_reject_comment")
    col2.button("❌ Reject PO", on_click=decide, args=(reject_po, case.case_id, name, comment))


def render_po_sent(case: Case) -> None:
    po = case.current_po
    box = stage("14. Purchase order sent (simulated)", key="po_sent")
    email = get_store().outbox_dir / po.po_number / f"{po.supplier_id}.txt"
    if email.exists():
        with box.expander(email.name):
            st.code(email.read_text(encoding="utf-8"), language=None)
    documents = sorted((get_store().root / "reports" / case.case_id).glob(f"{po.po_number}.*"))
    for column, path in zip(box.columns(max(1, len(documents))), documents, strict=False):
        extension = path.suffix.lstrip(".").lower()
        column.download_button(
            f"⬇ PO {extension.upper()}",
            data=path.read_bytes(),
            file_name=path.name,
            mime=MIME.get(extension, "application/octet-stream"),
            key=f"po-download-{extension}",
        )


# --- Main -------------------------------------------------------------------------------------

st.set_page_config(page_title="Procurement sandbox", page_icon="📦", layout="wide")
st.sidebar.title("Procurement sandbox")
st.sidebar.caption(
    f"Watch the agent work. Model: `{model_name()}`. Re-running a request replaces it."
)
settings = load_buyer_config().email
mode_label = "📧 REAL email (Mailgun)" if real_email() else "🧪 simulated email"
st.sidebar.markdown(f"**{mode_label}** · buyer `{buyer_address(settings)}`")
with st.sidebar.expander(f"Inbox of {buyer_address(settings)}"):
    messages = read_inbox(get_store(), settings.buyer_mailbox)
    if not messages:
        st.caption("Empty.")
    for message in reversed(messages[-20:]):
        payload = message["payload"]
        st.markdown(
            f"**{payload['subject']}**  \n{payload['from_email']} · "
            f"`{message.get('status', '')}` {message.get('detail') or ''}"
        )
    st.button("🔄 Refresh inbox", key="refresh-inbox")
with st.sidebar.expander("Cases (incl. requests received by email)"):
    for listed in reversed(get_store().list_cases()[-15:]):
        by_email = listed.inbound is not None and listed.inbound.file_name.startswith("email ")
        label = f"{'📧 ' if by_email else ''}{listed.case_id} · {listed.state}"
        if st.button(label, key=f"open-{listed.case_id}", width="stretch"):
            st.session_state.case_id = listed.case_id
choice = pick_request()
if isinstance(choice, Path):
    with st.sidebar.expander("Preview"):
        if choice.suffix.lower() in {".txt", ".eml", ".json"}:
            st.code(choice.read_text(encoding="utf-8", errors="replace"), language=None)
        else:
            st.caption(f"{choice.suffix} file: its text appears in stage 2 after the run.")
if st.sidebar.button("▶ Run agent", type="primary", disabled=choice is None, width="stretch"):
    run(choice)

if st.session_state.get("simulate"):
    run_supplier_simulation(st.session_state.pop("simulate"))
if st.session_state.get("select"):
    run_selection(*st.session_state.pop("select"))

flash = st.session_state.pop("flash", None)
if flash:
    st.error(flash)
case_id = st.session_state.get("case_id")
if case_id is None:
    st.markdown("### Pick a request in the sidebar and press **▶ Run agent**.")
else:
    try:
        case_view(get_store().load(case_id))
    except CaseNotFoundError:
        st.warning(f"Case {case_id} no longer exists.")
