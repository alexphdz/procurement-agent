"""Sandbox UI: watch the agent work step by step. See sandbox/SPEC.md.

Run: uv run streamlit run sandbox/app.py
No business logic here: only calls into procurement_agent (same functions as the CLI).
"""

import os
from datetime import datetime
from pathlib import Path

import streamlit as st

from procurement_agent.llm.client import MODEL, ClaudeLLM
from procurement_agent.models.rfq import Case
from procurement_agent.store import DEFAULT_RUNTIME_DIR, CaseNotFoundError, CaseStore
from procurement_agent.workflow.intake import CaseExistsError, delete_case, intake_file
from procurement_agent.workflow.status import next_step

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

# Stages not built yet: (title, phase where it arrives).
FUTURE_STAGES = [
    ("5. Suppliers", "Phase 2"),
    ("6. RFQ draft", "Phase 2"),
    ("7. Approval", "Phase 2"),
    ("8. Sent to suppliers", "Phase 2"),
    ("9. Quotes received", "Phase 3"),
    ("10. Comparison", "Phase 4"),
    ("11. Purchase order", "Phase 5"),
]


@st.cache_resource
def get_llm() -> ClaudeLLM:
    return ClaudeLLM()


def get_store() -> CaseStore:
    return CaseStore(Path(os.environ.get("PROCURE_RUNTIME_DIR", DEFAULT_RUNTIME_DIR)))


def inbox_dir() -> Path:
    path = get_store().root / "sandbox_inbox"
    path.mkdir(parents=True, exist_ok=True)
    return path


def open_case(case_id: str) -> None:
    st.session_state.view = "case"
    st.session_state.case_id = case_id


# --- Sidebar ----------------------------------------------------------------------------------


def sidebar() -> None:
    st.sidebar.title("Procurement sandbox")
    st.sidebar.caption(f"Model: `{MODEL}` · Data: `{get_store().root.name}/`")
    if st.sidebar.button("➕ New request", width="stretch"):
        st.session_state.view = "new"
    st.sidebar.divider()
    cases = get_store().list_cases()
    if not cases:
        st.sidebar.caption("No cases yet.")
    for case in reversed(cases):
        label = f"{case.case_id} · {case.state} · {case.decision.action}"
        if st.sidebar.button(label, key=f"open-{case.case_id}", width="stretch"):
            open_case(case.case_id)


# --- New request ------------------------------------------------------------------------------


def files_in(folder: Path) -> list[Path]:
    if not folder.exists():
        return []
    return sorted(p for p in folder.rglob("*") if p.suffix.lower() in SUPPORTED)


def write_email(sender: str, subject: str, body: str) -> Path:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    path = inbox_dir() / f"email-{stamp}.txt"
    path.write_text(
        f"From: {sender}\nTo: {SANDBOX_INBOX_ADDRESS}\nSubject: {subject}\n\n{body}\n",
        encoding="utf-8",
    )
    return path


def preview(path: Path) -> None:
    if path.suffix.lower() in {".txt", ".eml", ".json"}:
        st.code(path.read_text(encoding="utf-8", errors="replace"), language=None)
    else:
        st.info(f"{path.suffix} file: its text is shown after parsing (stage 2).")


def new_request_view() -> None:
    st.header("Simulate an incoming request")
    sources = ["Demo requests", "Write an email", "Upload a file"]
    if BENCHMARK_DIR.exists():
        sources.insert(1, "Benchmark inputs")
    source = st.radio("Source", sources, horizontal=True)

    path: Path | None = None
    if source == "Demo requests":
        options = files_in(DEMO_DIR)
        path = st.selectbox("Request", options, format_func=lambda p: p.name)
    elif source == "Benchmark inputs":
        options = files_in(BENCHMARK_DIR)
        path = st.selectbox("Request", options, format_func=lambda p: f"{p.parent.name}/{p.name}")
    elif source == "Write an email":
        sender = st.text_input("From", "warehouse@demo-manufacturing.example")
        subject = st.text_input("Subject", "Purchase request")
        body = st.text_area("Body", height=200, placeholder="We need 40 boxes of nitrile gloves...")
        if body.strip() and st.button("Save email"):
            st.session_state.written = write_email(sender, subject, body)
        path = st.session_state.get("written")
    else:
        upload = st.file_uploader("File", type=[s.lstrip(".") for s in SUPPORTED])
        if upload is not None:
            path = inbox_dir() / upload.name
            path.write_bytes(upload.getvalue())

    if path is None:
        return
    st.subheader("📨 Incoming")
    preview(path)
    if st.button(f"Send to agent (calls {MODEL})", type="primary"):
        try:
            with st.spinner("Parsing, extracting and deciding..."):
                case = intake_file(path, get_llm(), get_store())
        except CaseExistsError as error:
            st.error(str(error))
            existing = error.case_id
            col1, col2 = st.columns(2)
            col1.button("Open existing case", on_click=open_case, args=(existing,))
            col2.button("Delete existing case", on_click=delete_and_stay, args=(existing,))
            return
        except Exception as error:  # show any pipeline error instead of a stack trace
            st.error(f"{type(error).__name__}: {error}")
            return
        open_case(case.case_id)
        st.rerun()


def delete_and_stay(case_id: str) -> None:
    delete_case(case_id, get_store(), actor="sandbox")


# --- Case view --------------------------------------------------------------------------------


def stage(title: str, raw=None, key: str = ""):
    """A bordered card with a 'Raw' toggle. Returns the container for the visual part."""
    box = st.container(border=True)
    header, toggle = box.columns([5, 1])
    header.markdown(f"**{title}**")
    show_raw = raw is not None and toggle.toggle("Raw", key=f"raw-{key}")
    if show_raw:
        box.json(raw)
    return box


def case_view(case_id: str) -> None:
    store = get_store()
    try:
        case = store.load(case_id)
    except CaseNotFoundError:
        st.warning(f"Case {case_id} no longer exists.")
        return

    st.header(f"Case {case.case_id}")
    col1, col2, col3 = st.columns(3)
    col1.metric("State", case.state)
    col2.metric("Action", case.decision.action)
    col3.metric("Created", f"{case.created_at:%Y-%m-%d %H:%M}")
    st.info(f"**Next step:** {next_step(case)}")

    render_received(case)
    render_parsed(case)
    render_extracted(case)
    render_decision(case)
    for title, phase in FUTURE_STAGES:
        st.container(border=True).markdown(f":gray[**{title}** — available in {phase}]")

    with st.expander("Audit trail"):
        for event in store.read_audit(case.case_id):
            st.markdown(f"`{event.at:%Y-%m-%d %H:%M:%S}` **{event.event}** by {event.actor}")
            if event.details:
                st.json(event.details, expanded=False)

    if st.button("🗑 Delete case (audit history is kept)"):
        delete_case(case.case_id, store, actor="sandbox")
        st.session_state.view = "new"
        st.rerun()


def render_received(case: Case) -> None:
    box = stage("1. Received", key="received")
    doc = case.inbound
    if doc is None:
        box.caption("Not stored for this case (created before the sandbox existed).")
        return
    meta = doc.metadata
    box.markdown(f"📄 `{doc.file_name}` · format **{doc.source_format}**")
    for field in ("from", "to", "date", "subject"):
        if field in meta:
            box.markdown(f"**{field.title()}:** {meta[field]}")


def render_parsed(case: Case) -> None:
    doc = case.inbound
    box = stage(
        "2. Parsed (text sent to the LLM)", raw=doc.model_dump() if doc else None, key="parsed"
    )
    if doc:
        box.code(doc.text, language=None)


def render_extracted(case: Case) -> None:
    request = case.purchase_request
    box = stage("3. Extracted request", raw=request.model_dump(mode="json"), key="extracted")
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
        f"**Approval:** {request.approval_status} · **Priority:** {request.priority}  \n"
        f"**Contract:** {request.contract_reference or '—'}"
    )
    box.dataframe(
        [
            {
                "Description": item.description,
                "Quantity": item.quantity,
                "Unit": item.unit,
                "Specifications": item.specifications,
            }
            for item in request.items
        ],
        hide_index=True,
        width="stretch",
    )
    if request.missing_fields:
        box.error("Missing: " + ", ".join(request.missing_fields))
    for gap in request.spec_gaps:
        box.warning(f"Spec gap (blocking): {gap}")
    for tip in request.spec_suggestions:
        box.caption(f"💡 Suggestion (advisory): {tip}")


def render_decision(case: Case) -> None:
    decision = case.decision
    box = stage("4. Decision", raw=decision.model_dump(mode="json"), key="decision")
    color = ACTION_COLORS.get(decision.action, "gray")
    box.markdown(f"### :{color}[{decision.action}]")
    for reason in decision.reasons:
        box.markdown(f"- {reason}")
    if not decision.reasons:
        box.caption("No blocking reasons.")


# --- Main -------------------------------------------------------------------------------------

st.set_page_config(page_title="Procurement sandbox", page_icon="📦", layout="wide")
st.session_state.setdefault("view", "new")
sidebar()
if st.session_state.view == "case" and st.session_state.get("case_id"):
    case_view(st.session_state.case_id)
else:
    new_request_view()
