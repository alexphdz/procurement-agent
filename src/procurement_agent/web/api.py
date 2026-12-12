"""Buyer UI backend: JSON endpoints under /api and the page under /app.

Reads come straight from the store. Human gates (approve, reject, choose) are decided in the
request with the same workflow functions and rules as the CLI; refusals come back as 409 with
the reason. Slow work (reading a request, the agent, sending, drafting the PO, simulated
suppliers) runs in background jobs that the board shows live."""

import re
import uuid
from collections.abc import Callable
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from fastapi import APIRouter, BackgroundTasks, FastAPI, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, PlainTextResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from procurement_agent.config import BuyerConfig, EmailMode
from procurement_agent.llm.client import LLM
from procurement_agent.llm.usage import summarize
from procurement_agent.mail.addresses import buyer_address
from procurement_agent.models import InboundDocument, NextAction
from procurement_agent.models.rfq import Case, ToolCall
from procurement_agent.rules.follow_ups import BEFORE_RFQ_SENT
from procurement_agent.store import CaseStore
from procurement_agent.tenancy import bound, current_member
from procurement_agent.tools.rfq import RfqError
from procurement_agent.tools.suppliers import load_suppliers
from procurement_agent.web import views
from procurement_agent.workflow.invitations import INVITABLE
from procurement_agent.workflow.jobs import Job, JobTracker, busy_cases
from procurement_agent.workflow.quotes import CLOSED, RECEIVING

UI_DIST = Path(__file__).resolve().parents[3] / "frontend" / "dist"
UPLOAD_TYPES = {".txt", ".eml", ".pdf", ".xlsx", ".json"}
QUOTABLE = RECEIVING + CLOSED  # the buyer may add a quote until a supplier is chosen (V1-01)
TOOL_WORDS = {
    "search_suppliers": "Agent: searching suppliers",
    "draft_rfq": "Agent: drafting the RFQ",
    "submit_rfq_for_approval": "Agent: submitting for your approval",
}


class Decision(BaseModel):
    reason: str | None = None


class Choice(BaseModel):
    supplier_id: str
    reason: str | None = None


class NewSupplier(BaseModel):
    name: str
    email: str
    country: str
    category: str
    city: str = ""


class Comment(BaseModel):
    comment: str = ""


class ChatInput(BaseModel):
    text: str
    focus: str | None = None


class ChatFocus(BaseModel):
    focus: str | None = None


class Recipient(BaseModel):
    to: str | None = None


class Invitation(BaseModel):
    supplier_ids: list[str] = []
    new_suppliers: list[NewSupplier] = []


def install(
    app: FastAPI,
    get_store: Callable[[], CaseStore],
    get_config: Callable[[], BuyerConfig],
    get_llm: Callable[[], LLM],
    today: Callable[[], date] = date.today,
) -> None:
    api = APIRouter(prefix="/api")

    def buyer(config: BuyerConfig) -> str:
        """Who takes a decision: the signed-in member (V1-04), else the configured buyer."""
        member = current_member()
        if member is not None:
            return member.name
        return config.email.buyer_display_name.split(" — ")[0].strip()

    def idle(store: CaseStore, case_id: str) -> None:
        """Human decisions wait until the agent/background work on the case has finished."""
        labels, _ = working(store)
        if case_id in labels:
            raise HTTPException(
                409,
                f"The agent is still working on {case_id} "
                f"({labels[case_id]}): try again in a moment",
            )

    def load(store: CaseStore, case_id: str) -> Case:
        if not store.exists(case_id):
            raise HTTPException(404, f"Case {case_id} not found")
        return store.load(case_id)

    def working(store: CaseStore) -> tuple[dict[str, str], list[Job]]:
        """case_id → what is happening now; plus jobs not yet attached to a case."""
        labels = {case_id: "Processing" for case_id in busy_cases(store)}
        incoming = []
        for job in JobTracker(store).active():
            if job.case_id:
                labels[job.case_id] = job.label
            else:
                incoming.append(job)
        return labels, incoming

    # --- Reads ----------------------------------------------------------------------------

    @api.get("/board")
    def board() -> dict[str, Any]:
        store, config, now = get_store(), get_config(), datetime.now(UTC)
        labels, incoming = working(store)
        cards = [views.card(c, today(), labels.get(c.case_id)) for c in store.list_cases()]
        cards.sort(key=lambda c: c["created_at"], reverse=True)
        events = [e for e in store.read_audit() if e.event != "case_deleted"]
        last = {e.case_id: e.at.isoformat() for e in events}  # events are in time order
        for c in cards:
            c["updated_at"] = max(last.get(c["case_id"], c["created_at"]), c["created_at"])
        usage = [r for r in store.usage_log().read() if views.is_today(r["at"], now)]
        return {
            "columns": [{"key": k, "label": label} for k, label in views.COLUMNS],
            "cards": cards,
            "needs_you": [c for c in reversed(cards) if c["action"]],
            "incoming": [
                {"id": j.id, "label": j.label, "started_at": j.started_at} for j in incoming
            ],
            "activity": [views.describe(e) for e in reversed(events[-40:])],
            "mode": str(config.email.mode),
            "buyer": buyer(config),
            "buyer_address": buyer_address(config.email),
            "ai_cost_today": summarize(usage)["cost_usd"],
        }

    @api.get("/cases/{case_id}")
    def case_detail(case_id: str) -> dict[str, Any]:
        store = get_store()
        case = load(store, case_id)
        labels, _ = working(store)
        busy = labels.get(case_id)
        directory = load_suppliers()
        suppliers = {s.id: s.name for s in directory}
        folder = store.root / "reports" / case_id
        files = sorted(p.name for p in folder.iterdir() if p.is_file()) if folder.exists() else []
        return {
            **_outgoing(case, directory, get_config()),
            "min_quotes": get_config().min_quotes,
            "card": views.card(case, today(), busy),
            "steps": views.steps(case, busy is not None),
            "case": case.model_dump(mode="json"),
            "suppliers": suppliers,
            "timeline": [views.describe(e) for e in store.read_audit(case_id)],
            "cost": summarize(store.usage_log().read(), case_id=case_id),
            "files": files,
            "po_formats": [str(f) for f in get_config().purchase_order_formats],
            "can_invite": case.state in INVITABLE,
            "can_correct": case.state in BEFORE_RFQ_SENT,
            "can_add_quote": case.state in QUOTABLE,
            "can_close_reception": case.state in RECEIVING,
        }

    @api.get("/cases/{case_id}/files/{name}")
    def case_file(case_id: str, name: str) -> FileResponse:
        folder = (get_store().root / "reports" / case_id).resolve()
        path = (folder / name).resolve()
        if path.parent != folder or not path.is_file():
            raise HTTPException(404, "File not found")
        return FileResponse(path, filename=name)

    @api.get("/cases/{case_id}/po-draft")
    def po_draft(case_id: str, format: str = "PDF") -> Response:
        """The PO under review as a watermarked draft (only while waiting for approval)."""
        from procurement_agent.models.comparison import ReportFormat
        from procurement_agent.models.rfq import CaseState
        from procurement_agent.reports.purchase_order_report import render_purchase_order_draft

        case = load(get_store(), case_id)
        try:
            report_format = ReportFormat(format.upper())
        except ValueError as error:
            raise HTTPException(400, f"Unknown format {format}") from error
        if case.state != CaseState.PO_PENDING_APPROVAL:
            raise HTTPException(409, "There is no draft: the PO is not waiting for approval")
        data, name = render_purchase_order_draft(case.current_po, report_format)
        media = {
            "PDF": "application/pdf",
            "DOCX": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            "XLSX": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        }
        return Response(
            data,
            media_type=media[str(report_format)],
            headers={"Content-Disposition": f'attachment; filename="{name}"'},
        )

    # --- New request ----------------------------------------------------------------------

    @api.post("/requests")
    async def new_request(
        background: BackgroundTasks,
        text: str = Form(default=""),
        file: UploadFile | None = None,
        approved_by: str = Form(default=""),
    ) -> dict[str, str]:
        store = get_store()
        read = _with_approval(await _document(store, text, file), approved_by, buyer(get_config()))
        source = file.filename if file is not None and file.filename else "pasted text"
        tracker = JobTracker(store)
        job = Job(label=f"Reading {source}")
        background.add_task(bound(_run_request), tracker, job, read, source)
        tracker.write(job)  # visible on the board right away
        return {"job_id": job.id}

    def _run_request(tracker: JobTracker, job: Job, read, source: str) -> None:
        from procurement_agent.workflow.follow_ups import route_document

        store, config = tracker.store, get_config()
        with _resume(tracker, job):

            def on_case(case: Case) -> None:
                tracker.update(job, label="The agent is working on it", case_id=case.case_id)

            def on_tool(call: ToolCall) -> None:
                tracker.update(job, label=TOOL_WORDS.get(call.tool, f"Agent: {call.tool}"))

            outcome = route_document(
                read(),
                get_llm(),
                store,
                config,
                today(),
                source=f"UI: {source}",
                on_case=on_case,
                on_tool_call=on_tool,
            )
            record = outcome.follow_up
            tracker.finish(
                job,
                {
                    "case_id": outcome.case.case_id,
                    "created": record is None,
                    "follow_up": None
                    if record is None
                    else {
                        "kind": record.kind,
                        "status": record.status,
                        "summary": record.summary,
                        "case_state": outcome.case.state,
                    },
                },
            )

    # --- Human gates ----------------------------------------------------------------------

    @api.post("/cases/{case_id}/approve-rfq")
    def approve_rfq(case_id: str, background: BackgroundTasks) -> dict[str, str]:
        from procurement_agent.workflow.approvals import approve_rfq as approve

        store, config = get_store(), get_config()
        idle(store, case_id)
        _gate(lambda: approve(load(store, case_id), buyer(config), store))
        _background(
            background,
            store,
            case_id,
            "Sending the RFQ",
            lambda job, t: _send_rfq(case_id, store, config, job, t),
        )
        return {"status": "approved"}

    def _send_rfq(case_id, store, config, job, tracker) -> None:
        from procurement_agent.tools.rfq import send_rfq

        send_rfq(store.load(case_id), store, config)
        if config.email.mode == EmailMode.SIMULATED:  # demo: suppliers reply by themselves
            _simulate(case_id, store, config, job, tracker)

    def _simulate(case_id, store, config, job, tracker, only=None) -> None:
        from procurement_agent.simulation.suppliers import simulate_replies

        suppliers = {s.id: s.name for s in load_suppliers()}
        tracker.update(job, label="Suppliers are replying (simulated)")
        simulate_replies(
            case_id,
            get_llm(),
            store,
            config,
            supplier_ids=only,
            on_reply=lambda r: tracker.update(
                job,
                label=f"{suppliers.get(r.facts.supplier_id, 'Supplier')}"
                f" {'replied' if r.payload else 'did not reply'}",
            ),
        )

    @api.get("/cases/{case_id}/candidates")
    def candidates(case_id: str) -> dict[str, Any]:
        """Who else could be invited (Phase 14), and the categories for a new supplier."""
        from procurement_agent.models import SupplierCategory
        from procurement_agent.workflow.invitations import candidate_suppliers, rfq_categories

        case = load(get_store(), case_id)
        if case.state not in INVITABLE:
            return {"allowed": False, "suppliers": [], "categories": []}
        main = rfq_categories(case)  # the RFQ's category first in the new-supplier form
        categories = main + sorted(str(c) for c in SupplierCategory if str(c) not in main)
        return {
            "allowed": True,
            "suppliers": [
                {
                    "id": s.id,
                    "name": s.name,
                    "city": s.city,
                    "country": s.country,
                    "lead_time_days": s.lead_time_days,
                    "added_by_buyer": s.id.startswith("SUP-A"),
                }
                for s in candidate_suppliers(case, get_config())
            ],
            "categories": categories,
        }

    @api.post("/cases/{case_id}/invite")
    def invite(case_id: str, body: Invitation, background: BackgroundTasks) -> dict[str, Any]:
        """The buyer's "Approve and send": new suppliers get the same RFQ; reception reopens."""
        from procurement_agent.tools.suppliers import add_supplier
        from procurement_agent.workflow.invitations import invite_suppliers

        store, config = get_store(), get_config()
        idle(store, case_id)
        ids = list(body.supplier_ids)
        for new in body.new_suppliers:
            try:
                ids.append(
                    add_supplier(new.name, new.email, new.country, new.category, new.city).id
                )
            except ValueError as error:
                raise HTTPException(409, str(error)) from error
        _gate(
            lambda: invite_suppliers(
                load(store, case_id), ids, buyer(config), store, config, today()
            )
        )
        if config.email.mode == EmailMode.SIMULATED:  # demo: the new suppliers reply by themselves
            _background(
                background,
                store,
                case_id,
                "New suppliers are replying (simulated)",
                lambda job, t: _simulate(case_id, store, config, job, t, ids),
            )
        return {"status": "invited", "supplier_ids": ids}

    @api.get("/jobs/{job_id}")
    def job_status(job_id: str) -> dict[str, Any]:
        status = JobTracker(get_store()).status(job_id)
        if status is None:
            raise HTTPException(404, "Unknown job")
        return status

    @api.post("/cases/{case_id}/close-reception")
    def close_reception(case_id: str) -> dict[str, str]:
        """The buyer stops waiting for the remaining suppliers (V1-03)."""
        from procurement_agent.workflow.quotes import close_reception_now

        store, config = get_store(), get_config()
        idle(store, case_id)
        load(store, case_id)
        _gate(lambda: close_reception_now(case_id, buyer(config), store, config, datetime.now(UTC)))
        return {"status": "closed"}

    # --- Quotes received outside the flow (V1-01) ---------------------------------------------

    @api.post("/cases/{case_id}/quotes")
    async def add_quote(
        case_id: str,
        background: BackgroundTasks,
        supplier_id: str = Form(...),
        text: str = Form(default=""),
        file: UploadFile | None = None,
    ) -> dict[str, str]:
        """A quote the supplier gave by phone, WhatsApp or to the buyer's own mailbox."""
        from procurement_agent.models.quote import Attachment, QuoteSource, WebhookPayload
        from procurement_agent.workflow.quotes import add_buyer_quote, check_buyer_quote

        store, config = get_store(), get_config()
        has_file = file is not None and bool(file.filename)
        if not text.strip() and not has_file:
            raise HTTPException(400, "Write the quote text or attach a file")
        idle(store, case_id)
        _gate(lambda: check_buyer_quote(load(store, case_id), supplier_id))
        read = await _document(store, "", file) if has_file else None
        name = next((s.name for s in load_suppliers() if s.id == supplier_id), supplier_id)

        def work(job: Job, tracker: JobTracker) -> None:
            attachments = []
            if read is not None:
                doc = read()
                size = len(doc.text)
                attachments.append(Attachment(name=file.filename, text=doc.text, size=size))
            payload = WebhookPayload(
                from_email=buyer_address(config.email),
                to=buyer_address(config.email),
                subject=f"Quote from {name} added by {buyer(config)}",
                body=text,
                attachments=attachments,
                received_at=datetime.now(UTC),
            )
            add_buyer_quote(
                case_id,
                supplier_id,
                payload,
                QuoteSource.ENTERED,
                buyer(config),
                get_llm(),
                store,
                config,
                datetime.now(UTC),
            )

        _background(background, store, case_id, f"Reading the quote from {name}", work)
        return {"status": "reading"}

    # --- Request changes and corrections (Phase 15) ------------------------------------------

    @api.post("/cases/{case_id}/request-rfq-changes")
    def rfq_changes(case_id: str, body: Comment, background: BackgroundTasks) -> dict[str, str]:
        from procurement_agent.models.rfq import CaseState
        from procurement_agent.tools.rfq import require_state
        from procurement_agent.workflow.changes import request_rfq_changes

        store, config = get_store(), get_config()
        idle(store, case_id)
        case = load(store, case_id)
        _gate(lambda: (require_state(case, CaseState.RFQ_PENDING_APPROVAL), _need(body.comment)))
        _background(
            background,
            store,
            case_id,
            "The agent is redoing the RFQ",
            lambda job, t: request_rfq_changes(
                store.load(case_id),
                body.comment,
                buyer(config),
                get_llm(),
                store,
                config,
                today(),
                on_step=lambda call: t.update(job, label=TOOL_WORDS.get(call.tool, call.tool)),
            ),
        )
        return {"status": "redrafting"}

    @api.post("/cases/{case_id}/request-po-changes")
    def po_changes(case_id: str, body: Comment, background: BackgroundTasks) -> dict[str, str]:
        from procurement_agent.models.rfq import CaseState
        from procurement_agent.tools.rfq import require_state
        from procurement_agent.workflow.changes import request_po_changes

        store, config = get_store(), get_config()
        idle(store, case_id)
        case = load(store, case_id)
        _gate(lambda: (require_state(case, CaseState.PO_PENDING_APPROVAL), _need(body.comment)))
        _background(
            background,
            store,
            case_id,
            "Rewriting the PO message",
            lambda job, t: request_po_changes(
                store.load(case_id), body.comment, buyer(config), get_llm(), store
            ),
        )
        return {"status": "redrafting"}

    @api.post("/cases/{case_id}/choose-another-supplier")
    def another_supplier(case_id: str) -> dict[str, str]:
        from procurement_agent.workflow.changes import choose_another_supplier

        store, config = get_store(), get_config()
        idle(store, case_id)
        _gate(lambda: choose_another_supplier(load(store, case_id), buyer(config), store))
        return {"status": "back to comparison"}

    @api.post("/cases/{case_id}/correct")
    def correct(case_id: str, body: dict, background: BackgroundTasks) -> dict[str, str]:
        """The buyer edits the request (before the RFQ is sent); the agent redrafts."""
        from procurement_agent.workflow.corrections import (
            RequestEdit,
            check_correction,
            correct_request,
        )

        store, config = get_store(), get_config()
        idle(store, case_id)
        try:
            edit = RequestEdit.model_validate(body)
        except ValueError as error:
            raise HTTPException(400, "Invalid correction") from error
        _gate(lambda: check_correction(load(store, case_id), edit))
        _background(
            background,
            store,
            case_id,
            "Applying your correction",
            lambda job, t: correct_request(
                store.load(case_id), edit, buyer(config), get_llm(), store, config, today()
            ),
        )
        return {"status": "correcting"}

    @api.post("/cases/{case_id}/correct-document")
    async def correct_document(
        case_id: str,
        background: BackgroundTasks,
        text: str = Form(default=""),
        file: UploadFile | None = None,
    ) -> dict[str, str]:
        """A corrected document, read as a follow-up of THIS case."""
        from procurement_agent.workflow.corrections import (
            _correctable,
            correct_request_from_document,
        )

        store, config = get_store(), get_config()
        _gate(lambda: _correctable(load(store, case_id)))
        read = await _document(store, text, file)
        _background(
            background,
            store,
            case_id,
            "Reading the corrected document",
            lambda job, t: correct_request_from_document(
                store.load(case_id), read(), buyer(config), get_llm(), store, config, today()
            ),
        )
        return {"status": "correcting"}

    # --- Questions to the requester (Phase 16) ------------------------------------------------

    @api.post("/cases/{case_id}/send-questions")
    def questions_send(case_id: str, body: Recipient) -> dict[str, str]:
        """The buyer's "Approve and send" of the questions (exact content approved)."""
        from procurement_agent.workflow.questions import send_questions

        store, config = get_store(), get_config()
        idle(store, case_id)
        _gate(
            lambda: send_questions(load(store, case_id), buyer(config), store, config, to=body.to)
        )
        return {"status": "sent"}

    @api.post("/cases/{case_id}/draft-questions")
    def questions_draft(case_id: str, background: BackgroundTasks) -> dict[str, str]:
        from procurement_agent.workflow.questions import draft_questions

        store, config = get_store(), get_config()
        case = load(store, case_id)
        if case.decision.action != NextAction.CLARIFY:
            raise HTTPException(409, "This case is not missing information")
        _background(
            background,
            store,
            case_id,
            "Drafting the questions",
            lambda job, t: draft_questions(store.load(case_id), get_llm(), store, config),
        )
        return {"status": "drafting"}

    @api.post("/cases/{case_id}/reject-rfq")
    def reject_rfq(case_id: str, body: Decision) -> dict[str, str]:
        from procurement_agent.workflow.approvals import reject_rfq as reject

        store, config = get_store(), get_config()
        idle(store, case_id)
        _gate(lambda: reject(load(store, case_id), buyer(config), store, body.reason))
        return {"status": "rejected"}

    @api.post("/cases/{case_id}/choose")
    def choose(case_id: str, body: Choice, background: BackgroundTasks) -> dict[str, str]:
        from procurement_agent.workflow.purchase_order import draft_purchase_order
        from procurement_agent.workflow.selection import select_supplier

        store, config = get_store(), get_config()
        idle(store, case_id)
        _gate(
            lambda: select_supplier(
                load(store, case_id), body.supplier_id, buyer(config), body.reason, store
            )
        )
        _background(
            background,
            store,
            case_id,
            "Drafting the purchase order",
            lambda job, t: draft_purchase_order(store.load(case_id), get_llm(), store),
        )
        return {"status": "chosen"}

    @api.post("/cases/{case_id}/approve-po")
    def approve_po(case_id: str, background: BackgroundTasks) -> dict[str, str]:
        from procurement_agent.tools.purchase_order import send_purchase_order
        from procurement_agent.workflow.purchase_order import approve_po as approve

        store, config = get_store(), get_config()
        idle(store, case_id)
        _gate(lambda: approve(load(store, case_id), buyer(config), store))
        _background(
            background,
            store,
            case_id,
            "Sending the purchase order",
            lambda job, t: send_purchase_order(store.load(case_id), store, config),
        )
        return {"status": "approved"}

    @api.post("/cases/{case_id}/reject-po")
    def reject_po(case_id: str, body: Decision) -> dict[str, str]:
        from procurement_agent.workflow.purchase_order import reject_po as reject

        store, config = get_store(), get_config()
        idle(store, case_id)
        _gate(lambda: reject(load(store, case_id), buyer(config), store, body.reason))
        return {"status": "rejected"}

    # --- Supplier directory (Phase 19) ---------------------------------------------------------

    @api.get("/suppliers")
    def suppliers_list() -> dict[str, Any]:
        from procurement_agent.models import SupplierCategory

        return {
            "suppliers": [
                s.model_dump(mode="json")
                for s in sorted(load_suppliers(), key=lambda s: s.name.casefold())
            ],
            "categories": [c.value for c in SupplierCategory],
        }

    @api.get("/suppliers/template.csv", include_in_schema=False)
    def suppliers_template() -> Response:
        from procurement_agent.tools.supplier_import import TEMPLATE

        return Response(
            TEMPLATE,
            media_type="text/csv",
            headers={"Content-Disposition": 'attachment; filename="suppliers.csv"'},
        )

    @api.patch("/suppliers/{supplier_id}")
    def supplier_edit(supplier_id: str, body: dict) -> dict[str, Any]:
        from pydantic import ValidationError

        from procurement_agent.models import Supplier

        current = next((s for s in load_suppliers() if s.id == supplier_id), None)
        if current is None:
            raise HTTPException(404, f"Supplier {supplier_id} not found")
        editable = {
            "name",
            "email",
            "city",
            "categories",
            "serves_countries",
            "lead_time_days",
            "currency",
            "default_incoterm",
            "active",
        }
        try:
            updated = Supplier.model_validate(
                {
                    **current.model_dump(mode="json"),
                    **{k: v for k, v in body.items() if k in editable},
                }
            )
        except ValidationError as error:
            fields = ", ".join(str(e["loc"][0]) for e in error.errors())
            raise HTTPException(409, f"Invalid {fields}") from error
        get_store().save_supplier(updated, source="manual")
        return updated.model_dump(mode="json")

    @api.post("/suppliers/import/preview")
    async def suppliers_preview(file: UploadFile) -> dict[str, Any]:
        import json

        from procurement_agent.tools.supplier_import import preview_import

        try:
            preview = preview_import(await file.read(), file.filename or "", get_config())
        except ValueError as error:
            raise HTTPException(400, str(error)) from error
        folder = get_store().root / "imports"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"{preview['token']}.json").write_text(json.dumps(preview), "utf-8")
        return preview

    @api.post("/suppliers/import/apply")
    def suppliers_apply(body: dict) -> dict[str, int]:
        import json

        from procurement_agent.tools.supplier_import import apply_import

        token = re.sub(r"[^a-f0-9]", "", str(body.get("token", "")))
        path = get_store().root / "imports" / f"{token}.json"
        if not token or not path.exists():
            raise HTTPException(404, "Preview not found: upload the file again")
        counts = apply_import(json.loads(path.read_text("utf-8")))
        path.unlink()
        return counts

    # --- Purchase memory (Phase 20) -------------------------------------------------------------

    @api.get("/memory/search")
    def memory_search(q: str, specs: str = "", unit: str = "", currency: str = "") -> dict:
        from procurement_agent.memory.history import find_similar

        if not q.strip():
            raise HTTPException(400, "Describe the item to search")
        return find_similar(q, specs, unit or None, currency or None, get_store(), limit=15)

    @api.get("/memory/stats")
    def memory_stats() -> dict[str, Any]:
        return {"by_source": get_store().count_prices()}

    @api.post("/memory/import/preview")
    async def memory_preview(file: UploadFile) -> dict[str, Any]:
        import json

        from procurement_agent.memory.history import preview_history_import

        try:
            preview = preview_history_import(await file.read(), file.filename or "")
        except ValueError as error:
            raise HTTPException(400, str(error)) from error
        folder = get_store().root / "imports"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"history-{preview['token']}.json").write_text(json.dumps(preview), "utf-8")
        return preview

    @api.post("/memory/import/apply")
    def memory_apply(body: dict) -> dict[str, int]:
        import json

        from procurement_agent.memory.history import apply_history_import

        token = re.sub(r"[^a-f0-9]", "", str(body.get("token", "")))
        path = get_store().root / "imports" / f"history-{token}.json"
        if not token or not path.exists():
            raise HTTPException(404, "Preview not found: upload the file again")
        added = apply_history_import(json.loads(path.read_text("utf-8")), get_store())
        path.unlink()
        return {"added": added}

    @api.post("/memory/demo")
    def memory_demo() -> dict[str, int]:
        """A synthetic history clearly labelled "demo" (for testing until real data arrives)."""
        from procurement_agent.memory.history import load_demo_history

        return {"added": load_demo_history(get_store())}

    # --- Chat with the central agent (Phase 17) -----------------------------------------------

    @api.get("/chat")
    def chat_history(focus: str = "") -> dict[str, Any]:
        """The conversation about one case (`focus`) or about all cases (no focus)."""
        from procurement_agent.chat.store import RECENT, conversation

        chat = get_store().chat()
        messages = conversation(chat.messages(RECENT), focus or None)[-80:]
        return {
            "messages": [m.model_dump(mode="json") for m in messages],
            "thinking": chat.thinking(),
        }

    @api.post("/chat/new")
    def chat_new(body: ChatFocus) -> dict[str, str]:
        """Start over: earlier messages of this conversation are no longer shown nor given to the
        agent (they stay stored)."""
        from procurement_agent.chat.store import NEW_CONVERSATION

        chat = get_store().chat()
        if chat.thinking():
            raise HTTPException(409, "The agent is still answering your previous message")
        chat.add("system", NEW_CONVERSATION, focus=body.focus or None)
        return {"status": "new"}

    @api.post("/chat")
    def chat_send(body: ChatInput, background: BackgroundTasks) -> dict[str, str]:
        """The answer is prepared in the background; the page polls the history."""
        from procurement_agent.chat.agent import run_chat_turn

        store, config = get_store(), get_config()
        chat = store.chat()
        if not body.text.strip():
            raise HTTPException(400, "Write a message")
        if chat.thinking():
            raise HTTPException(409, "The agent is still answering your previous message")
        chat.set_thinking(True)

        def answer() -> None:
            try:
                run_chat_turn(
                    body.text.strip(), body.focus or None, get_llm(), store, config, today()
                )
            except Exception as error:  # shown in the chat, never lost
                chat.add(
                    "system",
                    f"✗ The agent could not answer: {str(error)[:200]}",
                    focus=body.focus or None,
                )
            finally:
                chat.set_thinking(False)

        background.add_task(bound(answer))
        return {"status": "thinking"}

    @api.post("/chat/proposals/{proposal_id}/confirm")
    def chat_confirm(
        proposal_id: str, background: BackgroundTasks, decided: dict | None = None
    ) -> dict[str, str]:
        """Confirm a proposal, or make the decision of a decision card (`decided`: the buyer's
        input such as supplier_id, reason, to)."""
        from procurement_agent.chat.actions import confirm_proposal, run_proposal

        store, config = get_store(), get_config()
        chat = store.chat()
        proposal = None

        def confirm() -> None:
            nonlocal proposal
            proposal = confirm_proposal(proposal_id, chat, store, decided or {})

        _gate(confirm)
        _background(
            background,
            store,
            proposal.case_id,
            f"Chat: {proposal.action.replace('_', ' ')}",
            lambda job, t: run_proposal(
                proposal_id, buyer(config), chat, store, config, get_llm(), today()
            ),
        )
        return {"status": "running"}

    @api.post("/chat/proposals/{proposal_id}/cancel")
    def chat_cancel(proposal_id: str) -> dict[str, str]:
        from procurement_agent.models.chat import ProposalStatus

        chat = get_store().chat()
        proposal = chat.proposal(proposal_id)
        if proposal is None or proposal.status != ProposalStatus.PENDING:
            raise HTTPException(409, "This proposal is no longer pending")
        chat.set_status(proposal_id, ProposalStatus.CANCELLED)
        return {"status": "cancelled"}

    app.include_router(api)

    @app.get("/", include_in_schema=False)
    @app.get("/app", include_in_schema=False)
    def page() -> RedirectResponse:
        """The buyer UI lives at /ui. Old links (/app#/cases/…) keep working: the browser keeps
        the #fragment across the redirect and the routes are the same."""
        return RedirectResponse("/ui/", status_code=307)

    @app.get("/robots.txt", include_in_schema=False)
    def robots() -> PlainTextResponse:
        """A private app: crawlers may read the pages only to see that they are noindex."""
        return PlainTextResponse("User-agent: *\nDisallow: /api/\n")

    app.add_middleware(NoIndexMiddleware)
    mount_official_ui(app, UI_DIST)


NOINDEX = (b"x-robots-tag", b"noindex, nofollow")


class NoIndexMiddleware:
    """Pure ASGI: every response says `X-Robots-Tag: noindex, nofollow`. Sign-in, cases and the
    API never belong in search results; a public site, when there is one, lives elsewhere."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def tagged(message):
            if message["type"] == "http.response.start":
                message["headers"] = [*message.get("headers", []), NOINDEX]
            await send(message)

        await self.app(scope, receive, tagged)


def _outgoing(case: Case, directory: list, config: BuyerConfig) -> dict[str, Any]:
    """What really goes out (UI-03): each supplier's address as sent and the rendered emails,
    so the buyer approves the exact content, not only the agent's message."""
    from procurement_agent.mail.addresses import effective_supplier_email
    from procurement_agent.tools.purchase_order import po_subject, render_po_body
    from procurement_agent.tools.rfq import render_rfq_body, rfq_subject

    by_id = {s.id: s for s in directory}
    all_ids = [s.id for s in directory]
    rfq, po = case.current_rfq, case.current_po
    wanted = set(rfq.supplier_ids if rfq else []) | {q.supplier_id for q in case.quotes}
    info = {
        sid: {
            "name": s.name,
            "email": effective_supplier_email(s, all_ids, config.email),
            "city": s.city,
            "country": s.country,
        }
        for sid in sorted(wanted)
        if (s := by_id.get(sid)) is not None
    }
    return {
        "supplier_info": info,
        "outgoing": {
            "rfq": {
                "subjects": {s: rfq_subject(rfq, by_id[s]) for s in rfq.supplier_ids if s in by_id},
                "body": render_rfq_body(rfq),
            }
            if rfq
            else None,
            "po": {
                "to": info.get(po.supplier_id, {}).get("email", po.supplier_email),
                "subject": po_subject(po),
                "body": render_po_body(po),
            }
            if po
            else None,
        },
    }


def mount_official_ui(app: FastAPI, dist: Path) -> None:
    """The buyer UI (frontend/, React) built with `npm run build`, served at /ui. Without a build,
    /ui says how to make one."""
    if (dist / "index.html").is_file():
        app.mount("/ui", StaticFiles(directory=dist, html=True), name="ui")
        return

    @app.get("/ui/", include_in_schema=False)
    def no_build() -> PlainTextResponse:
        return PlainTextResponse(
            "The buyer UI is not built. Run: npm --prefix frontend install && "
            "npm --prefix frontend run build",
            status_code=503,
        )


async def _document(store: CaseStore, text: str, file: UploadFile | None):
    """An uploaded file (saved under runtime/uploads) or pasted text → a reader for later."""
    if file is not None and file.filename:
        suffix = Path(file.filename).suffix.lower()
        if suffix not in UPLOAD_TYPES:
            raise HTTPException(400, f"Unsupported file type {suffix or '(none)'}")
        folder = store.root / "uploads"
        folder.mkdir(parents=True, exist_ok=True)
        safe = re.sub(r"[^A-Za-z0-9._-]", "_", Path(file.filename).name)
        path = folder / f"{uuid.uuid4().hex[:8]}_{safe}"
        path.write_bytes(await file.read())
        return lambda: _parse(path)
    if text.strip():
        doc = InboundDocument(source_format="txt", file_name="pasted text", text=text)
        return lambda: doc
    raise HTTPException(400, "Attach a file or paste the text")


def _with_approval(read: Callable[[], InboundDocument], approved_by: str, by: str):
    """The buyer says who approved the purchase when creating the request: it becomes an explicit
    line of the document, so the agent reads it like any written approval (and it is on record)."""
    approved_by = approved_by.strip()[:200]
    if not approved_by:
        return read

    def with_line() -> InboundDocument:
        doc = read()
        line = f"Requisition approval: APPROVED by {approved_by} (stated by {by} in the app)."
        return doc.model_copy(update={"text": f"{doc.text}\n\n{line}"})

    return with_line


def _need(comment: str) -> None:
    if not comment.strip():
        raise RfqError("A comment is required: say what to change")


def _parse(path: Path) -> InboundDocument:
    from procurement_agent.tools.intake import parse_inbound_message

    return parse_inbound_message(path)


def _gate(action: Callable[[], Any]) -> None:
    """A human decision: a refusal by the rules is a 409 with the reason, not a server error."""
    try:
        action()
    except RfqError as error:
        raise HTTPException(409, str(error)) from error


def _background(
    background: BackgroundTasks,
    store: CaseStore,
    case_id: str,
    label: str,
    work: Callable[[Job, JobTracker], Any],
) -> None:
    tracker = JobTracker(store)
    job = Job(label=label, case_id=case_id)
    tracker.write(job)  # the case shows "working" as soon as the buyer clicks

    def run() -> None:
        with _resume(tracker, job):
            work(job, tracker)

    background.add_task(bound(run))


class _resume:
    """Like JobTracker.track for a job already written: failures go to the audit (and the
    activity feed) instead of being lost in a background thread."""

    def __init__(self, tracker: JobTracker, job: Job):
        self.tracker, self.job = tracker, job

    def __enter__(self) -> Job:
        return self.job

    def __exit__(self, kind, error, traceback) -> bool:
        from procurement_agent.models.rfq import AuditEvent

        (self.tracker.folder / f"{self.job.id}.json").unlink(missing_ok=True)
        if error is not None:
            self.tracker.finish(self.job, {"error": str(error).splitlines()[0][:300]})
            self.tracker.store.append_audit(
                AuditEvent(
                    case_id=self.job.case_id or "system",
                    actor="system",
                    event="job_failed",
                    details={"job": self.job.label, "error": str(error).splitlines()[0][:300]},
                )
            )
        return True  # handled: recorded for the buyer
