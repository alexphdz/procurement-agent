"""Move today's runtime/ JSON data into PostgreSQL (Phase 18). Idempotent: run it again and
nothing is duplicated; nothing in runtime/ is deleted (files stay where they are)."""

import json
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy.dialects.postgresql import insert as pg_insert

from procurement_agent.db.schema import chat_messages
from procurement_agent.db.store import PgCaseStore
from procurement_agent.models.chat import ChatMessage
from procurement_agent.models.quote import WebhookPayload
from procurement_agent.models.rfq import AuditEvent
from procurement_agent.store import CaseFormatError, CaseStore

OUTBOX_KINDS = {"RFQ": "rfq", "PO": "po", "Q": "questions"}


def import_runtime(root: Path, pg: PgCaseStore) -> dict[str, int]:
    root = Path(root)
    files = CaseStore(root)
    counts = {
        "cases": 0,
        "skipped_cases": 0,
        "audit": 0,
        "usage": 0,
        "chat": 0,
        "emails_in": 0,
        "emails_out": 0,
        "requesters": 0,
    }

    for path in sorted(files.cases_dir.glob("*.json")) if files.cases_dir.exists() else []:
        try:
            pg.save(files.load(path.stem))
            counts["cases"] += 1
        except CaseFormatError:
            counts["skipped_cases"] += 1  # older format, as the app skips it too

    for event in files.read_audit():
        pg.append_audit(event)
        counts["audit"] += 1

    usage = root / "usage.jsonl"
    if usage.exists():
        log = pg.usage_log()
        for line in usage.read_text("utf-8").splitlines():
            if line.strip():
                log.append(json.loads(line))
                counts["usage"] += 1

    chat = root / "chat.json"
    if chat.exists():
        with pg.engine.begin() as db:
            for raw in json.loads(chat.read_text("utf-8")):
                m = ChatMessage.model_validate(raw)
                db.execute(
                    pg_insert(chat_messages)
                    .values(
                        id=m.id,
                        organization_id=pg.org,
                        at=m.at,
                        role=m.role,
                        text=m.text,
                        focus=m.focus,
                        proposal=m.proposal.model_dump(mode="json") if m.proposal else None,
                    )
                    .on_conflict_do_nothing()
                )
                counts["chat"] += 1

    requesters = root / "requesters.json"
    if requesters.exists():
        for key, email in json.loads(requesters.read_text("utf-8")).items():
            pg.save_requester_email(key, email)
            counts["requesters"] += 1

    added = root / "suppliers_added.json"  # suppliers the buyer typed by hand
    if added.exists():
        from procurement_agent.tools.suppliers import load_suppliers, read_supplier_file

        load_suppliers()  # seeds the directory first if it is empty
        for supplier in read_supplier_file(added):
            pg.save_supplier(supplier, source="manual")
        counts["suppliers"] = len(read_supplier_file(added))

    logged = files.read_emails()  # emails the file store logged itself (newer data)
    known = {(r["kind"], r["case_id"], r["supplier_id"]) for r in logged if r["direction"] == "out"}
    counts["emails_in"] = _inbox(root, pg)
    counts["emails_out"] = _outbox(root, pg, skip=known)
    for record in logged:
        record = dict(record, at=datetime.fromisoformat(record["at"]))
        pg.log_email(record.pop("direction"), record.pop("message_key"), **record)
    return counts


def _inbox(root: Path, pg: PgCaseStore) -> int:
    from procurement_agent.mail.inbound import _message_key

    count = 0
    for path in sorted((root / "inbox").glob("*/*.json")):
        record = json.loads(path.read_text("utf-8"))
        payload = WebhookPayload.model_validate(record["payload"])
        pg.log_email(
            "in",
            _message_key(payload),
            at=payload.received_at,
            from_address=payload.from_email,
            to_addresses=[payload.recipient or payload.to],
            subject=payload.subject,
            body=payload.body,
            kind=record.get("status", "inbound"),
            headers={"message_id": payload.message_id, "in_reply_to": payload.in_reply_to},
            attachments=[
                {"name": a.name, "type": a.content_type, "size": a.size}
                for a in payload.attachments
            ],
            status=record.get("status", "stored"),
            detail=record.get("detail", ""),
        )
        count += 1
    return count


def _outbox(root: Path, pg: PgCaseStore, skip: set) -> int:
    """Older emails only exist as outbox files; newer ones are already in the email log."""
    count = 0
    for path in sorted((root / "outbox").glob("*/*.txt")):
        prefix, _, case_id = path.parent.name.partition("-")
        if (OUTBOX_KINDS.get(prefix, prefix.lower()), case_id, path.stem) in skip:
            continue
        head, _, body = path.read_text("utf-8").partition("\n\n")
        headers = dict(line.split(": ", 1) for line in head.splitlines() if ": " in line)
        pg.log_email(
            "out",
            f"file:{path.relative_to(root)}",
            at=datetime.fromtimestamp(path.stat().st_mtime, UTC),
            from_address=headers.get("From", ""),
            to_addresses=[a.strip() for a in headers.get("To", "").split(",") if a.strip()],
            subject=headers.get("Subject", ""),
            body=body,
            kind=OUTBOX_KINDS.get(prefix, prefix.lower()),
            case_id=case_id,
            supplier_id=path.stem,
            status="recorded",
            headers={"reply_to": headers["Reply-To"]} if "Reply-To" in headers else {},
        )
        count += 1
    return count


assert AuditEvent  # (re-exported for type checkers of callers)
