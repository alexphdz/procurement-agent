"""Buyer notifications (V1-05). The audit is the single hook: when an event that needs the buyer
is written, every active member of the company gets a short email with a link to the case.
Messages are built by code (no LLM). One email per event (dedup by the event's key); a failure
is recorded and retried by the serve loop, never raised into the case's work."""

import fcntl
import hashlib
import json
import logging
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

from procurement_agent.models.rfq import AuditEvent, Case
from procurement_agent.store import CaseStore

logger = logging.getLogger("uvicorn.error")
MAX_ATTEMPTS = 3

# event → on by default (company settings: notifications.events overrides)
DEFAULT_EVENTS = {
    "rfq_awaiting_buyer_approval": True,
    "questions_drafted": True,
    "comparison_ready": True,
    "reception_insufficient": True,
    "po_drafted": True,
    "follow_up_needs_buyer": True,
    "agent_failed": True,
    "job_failed": True,
    "po_sent": False,
}


def _money(amount, currency) -> str:
    return f"{amount:,.2f} {currency}" if isinstance(amount, int | float) else "—"


MESSAGES: dict[str, Callable[[dict, Case | None], str | None]] = {
    "rfq_awaiting_buyer_approval": lambda d, c: (
        f"RFQ ready for your approval ({len(c.current_rfq.supplier_ids)} suppliers)"
        if c is not None and c.current_rfq
        else "RFQ ready for your approval"
    ),
    "questions_drafted": lambda d, c: (
        "Questions to the requester ready for your approval (missing: "
        f"{', '.join(d.get('needed', [])) or 'details'})"
    ),
    "comparison_ready": lambda d, c: f"Choose a supplier. {d.get('summary', '')}".strip(),
    "reception_insufficient": lambda d, c: (
        f"Quote reception closed with no valid quote ({d.get('received', 0)} replies). "
        "Invite more suppliers or add a quote you received."
        if not d.get("valid")
        else None  # with valid quotes the comparison-ready email says "only N valid"
    ),
    "po_drafted": lambda d, c: (
        f"PO ready for your approval ({d.get('po_number', '')}, "
        f"{_money(d.get('total'), d.get('currency', ''))})"
    ),
    "follow_up_needs_buyer": lambda d, c: (
        f"The requester sent a {str(d.get('kind', 'message')).lower()} that needs your review: "
        f"{d.get('summary', '')}"
    ),
    "agent_failed": lambda d, c: f"The agent could not finish: {d.get('error') or d.get('reason')}",
    "job_failed": lambda d, c: f"The agent could not finish: {d.get('error', '')}",
    "po_sent": lambda d, c: f"PO sent to {d.get('supplier_id') or 'the supplier'}",
}


def event_key(event: AuditEvent) -> str:
    data = event.model_dump(mode="json")
    return hashlib.sha256(json.dumps(data, sort_keys=True, default=str).encode()).hexdigest()


# --- Records (one per event; per company, next to its files) -----------------------------------


def _log_path(store: CaseStore) -> Path:
    return store.root / "notifications" / "log.json"


@contextmanager
def _records(store: CaseStore) -> Iterator[dict]:
    path = _log_path(store)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.with_suffix(".lock").open("w") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        yield data
        path.write_text(json.dumps(data, indent=2, default=str), encoding="utf-8")


def records(store: CaseStore) -> list[dict]:
    path = _log_path(store)
    data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    return sorted(data.values(), key=lambda r: r["at"], reverse=True)


# --- Sending -----------------------------------------------------------------------------------


def send_email(to: list[str], subject: str, text: str, store: CaseStore) -> None:
    """Mailgun mode: a real email (members are internal: no test allowlist). Simulated mode:
    written to notifications/outbox (never to a case's outbox)."""
    from procurement_agent.config import EmailMode, load_buyer_config

    settings = load_buyer_config().email
    if settings.mode == EmailMode.MAILGUN:
        from procurement_agent.mail.senders import MailgunSender, OutgoingEmail

        MailgunSender.from_env().send(
            OutgoingEmail(
                from_address=f"{settings.address_prefix}notify@{settings.address_domain}",
                from_name="Procurement agent",
                to=to,
                subject=subject,
                text=text,
                kind="login",
                case_id="-",
                supplier_id="-",
            )
        )
        return
    folder = store.root / "notifications" / "outbox"
    folder.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    (folder / f"{stamp}.txt").write_text(
        f"To: {', '.join(to)}\nSubject: {subject}\n\n{text}", encoding="utf-8"
    )


def recipients(config) -> list[str]:
    """Active members of the current company, plus the settings' extra addresses."""
    from procurement_agent.accounts import open_accounts
    from procurement_agent.tenancy import current_organization

    members = [m.email for m in open_accounts().members(current_organization()) if m.active]
    return sorted({*members, *config.notifications.extra_to})


def build(event: AuditEvent, store: CaseStore, config) -> tuple[str, str] | None:
    """(subject, text) or None when this event does not notify."""
    builder = MESSAGES.get(event.event)
    if builder is None or not config.notifications.enabled:
        return None
    if not config.notifications.events.get(event.event, DEFAULT_EVENTS.get(event.event, False)):
        return None
    case = store.load(event.case_id) if store.exists(event.case_id) else None
    message = builder(event.details, case)
    if message is None:
        return None
    from procurement_agent.auth import app_base_url

    if case is not None:
        title = case.purchase_request.items[0].description if case.purchase_request.items else ""
        subject = f"{case.case_id} · {title} — {message.split('. ')[0]}"[:180]
        link = f"{app_base_url()}/ui/#/cases/{case.case_id}"
    else:
        subject, link = f"Procurement agent — {message}"[:180], f"{app_base_url()}/ui/#/"
    text = (
        f"{message}\n\nOpen it: {link}\n\n"
        f"— Procurement agent ({config.company_name}). Decisions are taken in the app only.\n"
    )
    return subject, text


def notify_event(event: AuditEvent, store: CaseStore) -> None:
    from procurement_agent.config import load_buyer_config

    config = load_buyer_config()
    built = build(event, store, config)
    if built is None:
        return
    to = recipients(config)
    if not to:
        return
    key = event_key(event)
    with _records(store) as data:
        if key in data:
            return
        data[key] = {
            "key": key,
            "at": datetime.now(UTC).isoformat(),
            "event": event.event,
            "case_id": event.case_id,
            "to": to,
            "subject": built[0],
            "text": built[1],
            "status": "pending",
            "attempts": 0,
            "error": None,
        }
    _attempt(key, store)


def _attempt(key: str, store: CaseStore) -> None:
    with _records(store) as data:
        record = data[key]
        record["attempts"] += 1
    try:
        send_email(record["to"], record["subject"], record["text"], store)
    except Exception as error:  # recorded and retried later, never raised into the case
        logger.warning("notification %s failed: %s", record["subject"], error)
        status, failure = "failed", f"{type(error).__name__}: {error}"[:300]
    else:
        status, failure = "sent", None
    with _records(store) as data:
        data[key] |= {"status": status, "error": failure}


def retry_failed(store: CaseStore) -> int:
    """Called by the serve loop: failed notifications get up to MAX_ATTEMPTS tries in total."""
    due = [
        r["key"] for r in records(store) if r["status"] == "failed" and r["attempts"] < MAX_ATTEMPTS
    ]
    for key in due:
        _attempt(key, store)
    return len(due)


def on_audit(event: AuditEvent, store: CaseStore) -> None:
    """The store calls this after writing an event. Never raises."""
    try:
        notify_event(event, store)
    except Exception:
        logger.exception("notification for %s %s failed", event.case_id, event.event)
