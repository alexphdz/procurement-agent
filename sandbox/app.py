"""Sandbox UI: watch the agent work on a request, stage by stage. See sandbox/SPEC.md.

Run: uv run streamlit run sandbox/app.py
Observation only: the user picks a request and presses Run; the agent does the rest.
Only stages the agent can already perform are shown. No business logic here.
"""

import os
from datetime import date, datetime
from pathlib import Path

import streamlit as st

from procurement_agent.config import load_buyer_config
from procurement_agent.llm.client import MODEL, ClaudeLLM
from procurement_agent.models import NextAction
from procurement_agent.models.rfq import Case, CaseState
from procurement_agent.store import DEFAULT_RUNTIME_DIR, CaseNotFoundError, CaseStore
from procurement_agent.tools.rfq import RfqError, render_rfq_message
from procurement_agent.tools.suppliers import load_suppliers
from procurement_agent.workflow.approvals import reject_rfq
from procurement_agent.workflow.pipeline import approve_and_send, run_pipeline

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
}
STEP_LABELS = {
    "parse": "Reading the document",
    "extract": f"Extracting the request with {MODEL}",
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
            st.error(str(error))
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
    for field in ("from", "to", "date", "subject"):
        if field in doc.metadata:
            box.markdown(f"**{field.title()}:** {doc.metadata[field]}")


def render_parsed(case: Case) -> None:
    doc = case.inbound
    box = stage("2. Read (text given to the LLM)", raw=doc.model_dump(), key="parsed")
    box.code(doc.text, language=None)


def render_extracted(case: Case) -> None:
    request = case.purchase_request
    box = stage(f"3. Extracted by {MODEL}", raw=request.model_dump(mode="json"), key="extracted")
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
    if request.missing_fields:
        box.error("Missing: " + ", ".join(request.missing_fields))
    for gap in request.spec_gaps:
        box.warning(f"Spec gap (blocking): {gap}")
    for tip in request.spec_suggestions:
        box.caption(f"💡 Suggestion for the buyer (advisory): {tip}")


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
    render_received(case)
    render_parsed(case)
    render_extracted(case)
    render_decision(case)
    if case.decision.action != NextAction.RFQ:
        st.info(FLOW_END[case.decision.action])
    else:
        render_agent(case)
        if case.current_rfq:
            render_rfq(case)
        if case.state in (
            CaseState.RFQ_PENDING_APPROVAL,
            CaseState.RFQ_APPROVED,
            CaseState.RFQ_REJECTED,
            CaseState.RFQ_SENT,
        ):
            render_approval(case)
        if case.state == CaseState.RFQ_SENT:
            render_sent(case)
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
    box.caption(f"What {suppliers[rfq.supplier_ids[0]].name} will receive:")
    box.code(render_rfq_message(rfq, suppliers[rfq.supplier_ids[0]]), language=None)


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


def decide(action, case_id: str, name: str, *extra) -> None:
    store = get_store()
    try:
        action(store.load(case_id), name, store, *extra)
    except RfqError as error:
        st.session_state.flash = f"Refused: {error}"


def render_sent(case: Case) -> None:
    folder = get_store().outbox_dir / f"RFQ-{case.case_id}"
    box = stage("8. Sent to suppliers (simulated)", key="sent")
    for path in sorted(folder.glob("*.txt")):
        with box.expander(path.name):
            st.code(path.read_text(encoding="utf-8"), language=None)


# --- Main -------------------------------------------------------------------------------------

st.set_page_config(page_title="Procurement sandbox", page_icon="📦", layout="wide")
st.sidebar.title("Procurement sandbox")
st.sidebar.caption(f"Watch the agent work. Model: `{MODEL}`. Re-running a request replaces it.")
choice = pick_request()
if isinstance(choice, Path):
    with st.sidebar.expander("Preview"):
        if choice.suffix.lower() in {".txt", ".eml", ".json"}:
            st.code(choice.read_text(encoding="utf-8", errors="replace"), language=None)
        else:
            st.caption(f"{choice.suffix} file: its text appears in stage 2 after the run.")
if st.sidebar.button("▶ Run agent", type="primary", disabled=choice is None, width="stretch"):
    run(choice)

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
