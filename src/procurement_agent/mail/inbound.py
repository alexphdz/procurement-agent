"""Inbound email from Mailgun: signature check, parsing, the buyer's inbox, dispatch.

Order (the cheap, security-relevant steps run before anything is stored or processed):
signature → not ours? (dropped, not stored) → duplicate Message-Id? → store in inbox → process.
"""

import hashlib
import hmac
import json
import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from email.utils import parseaddr
from pathlib import Path

from procurement_agent.config import BuyerConfig
from procurement_agent.llm.client import LLM
from procurement_agent.mail.addresses import base_address, parse_recipient
from procurement_agent.mail.attachments import RawAttachment, build_attachments
from procurement_agent.models import InboundDocument, SourceFormat
from procurement_agent.models.quote import Attachment, WebhookPayload
from procurement_agent.store import CaseStore

MAX_SIGNATURE_AGE_SECONDS = 300


class InvalidSignature(ValueError):
    """The request did not come from Mailgun (bad, old or replayed signature)."""


@dataclass
class InboundResult:
    status: str  # ignored_not_ours | duplicate | stored | quote | rejected
    detail: str = ""
    payload: WebhookPayload | None = None
    mailbox: str | None = None
    token: str | None = None
    path: Path | None = None


def verify_mailgun_signature(
    timestamp: str, token: str, signature: str, signing_key: str, now: datetime, seen_tokens: Path
) -> None:
    """HMAC-SHA256(signing_key, timestamp + token) must equal signature; the timestamp must be
    within 5 minutes of now; a token can be used once (replay protection)."""
    if not (timestamp and token and signature and signing_key):
        raise InvalidSignature("Missing signature fields or signing key")
    expected = hmac.new(
        signing_key.encode(), f"{timestamp}{token}".encode(), hashlib.sha256
    ).hexdigest()
    if not hmac.compare_digest(expected, signature):
        raise InvalidSignature("Signature does not match")
    try:
        age = abs(now.timestamp() - int(timestamp))
    except ValueError:
        raise InvalidSignature("Invalid timestamp") from None
    if age > MAX_SIGNATURE_AGE_SECONDS:
        raise InvalidSignature("Timestamp outside the 5-minute window (too old or too new)")
    seen_tokens.parent.mkdir(parents=True, exist_ok=True)
    seen = set(seen_tokens.read_text().split()) if seen_tokens.exists() else set()
    if token in seen:
        raise InvalidSignature("Token already used (replay)")
    with seen_tokens.open("a") as file:
        file.write(token + "\n")


def seen_tokens_path(store: CaseStore) -> Path:
    return store.root / "mail" / "seen_tokens.txt"


def payload_from_mailgun_form(form: dict, received_at: datetime) -> WebhookPayload:
    """Mailgun 'forward' fields → WebhookPayload. Binary attachments are skipped for now."""
    sender = parseaddr(form.get("from", ""))[1] or form.get("sender", "")
    attachments = [
        Attachment(name=str(name), content_type="text/plain", text=str(text))
        for name, text in form.get("text_attachments", {}).items()
    ]
    return WebhookPayload(
        from_email=sender,
        to=form.get("To") or form.get("recipient", ""),
        subject=form.get("subject", ""),
        body=form.get("body-plain") or form.get("stripped-text", ""),
        attachments=attachments,
        received_at=received_at,
        recipient=form.get("recipient"),
        message_id=form.get("Message-Id") or form.get("message-id"),
        in_reply_to=form.get("In-Reply-To") or form.get("in-reply-to"),
    )


def inbox_dir(store: CaseStore, mailbox: str) -> Path:
    return store.root / "inbox" / mailbox


def _message_key(payload: WebhookPayload) -> str:
    return _safe(payload.message_id or f"{payload.received_at.timestamp()}-{payload.from_email}")


def store_inbound(payload: WebhookPayload, mailbox: str, store: CaseStore) -> Path | None:
    """Save the message in the mailbox's inbox. Same Message-Id already stored → None."""
    folder = inbox_dir(store, mailbox)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{_message_key(payload)}.json"
    if path.exists():
        return None
    record = {"status": "stored", "detail": "", "payload": payload.model_dump(mode="json")}
    path.write_text(json.dumps(record, indent=2, ensure_ascii=False), encoding="utf-8")
    store.log_email(  # every email kept internally (Phase 18)
        "in",
        _message_key(payload),
        at=payload.received_at,
        from_address=payload.from_email,
        to_addresses=[payload.recipient or payload.to],
        subject=payload.subject,
        body=payload.body,
        kind="inbound",
        headers={"message_id": payload.message_id, "in_reply_to": payload.in_reply_to},
        attachments=[
            {"name": a.name, "type": a.content_type, "size": a.size, "note": a.note}
            for a in payload.attachments
        ],
    )
    return path


def read_inbox(store: CaseStore, mailbox: str | None = None) -> list[dict]:
    """Every stored message (newest last), with its mailbox, status and payload."""
    root = store.root / "inbox"
    if not root.exists():
        return []
    folders = [root / mailbox] if mailbox else sorted(p for p in root.iterdir() if p.is_dir())
    records = []
    for folder in folders:
        for path in folder.glob("*.json"):
            record = json.loads(path.read_text(encoding="utf-8"))
            records.append({"mailbox": folder.name, **record})
    return sorted(records, key=lambda r: r["payload"]["received_at"])


def accept_inbound(
    form: dict,
    store: CaseStore,
    config: BuyerConfig,
    now: datetime,
    collect_attachments: Callable[[], list[RawAttachment]] | None = None,
) -> InboundResult:
    """The fast part (no LLM): route, dedup, attachments, store. Signature is checked by the
    caller. Attachments are collected (downloaded) only for our, non-duplicate messages."""
    payload = payload_from_mailgun_form(form, now)
    parsed = parse_recipient(payload.recipient or "", config.email)
    if parsed is None:
        return InboundResult("ignored_not_ours", "Recipient is not one of our addresses")
    mailbox, token = parsed
    if (inbox_dir(store, mailbox) / f"{_message_key(payload)}.json").exists():
        return InboundResult("duplicate", f"Message {payload.message_id} already received")
    if collect_attachments is not None:
        folder = inbox_dir(store, mailbox) / "attachments" / _message_key(payload)
        files = build_attachments(collect_attachments(), folder)
        payload = payload.model_copy(update={"attachments": [*payload.attachments, *files]})
    path = store_inbound(payload, mailbox, store)
    if path is None:
        return InboundResult("duplicate", f"Message {payload.message_id} already received")
    return InboundResult("stored", "", payload, mailbox, token, path)


def process_inbound(result: InboundResult, store: CaseStore, config: BuyerConfig, llm: LLM) -> None:
    """The slow part. A reply address (with token) goes to the quote workflow; a plain email to
    the buyer address from an allowed requester starts the purchase-request pipeline."""

    from procurement_agent.workflow.jobs import JobTracker

    if result.status != "stored":
        return
    tracker = JobTracker(store)  # the buyer UI shows the email being processed
    try:
        with tracker.track(f"Reading email from {result.payload.from_email}") as job:

            def on_case(case) -> None:
                tracker.update(job, label="Working on the request", case_id=case.case_id)

            _process(result, store, config, llm, on_case)
    except Exception as error:  # never lose a message silently: the reason goes to the inbox
        result.status = "failed"
        result.detail = f"{type(error).__name__}: {error}"
        _update_status(result, store)


def _process(
    result: InboundResult,
    store: CaseStore,
    config: BuyerConfig,
    llm: LLM,
    on_case: Callable = lambda case: None,
) -> None:
    from procurement_agent.workflow.quotes import receive_quote_webhook

    if result.token is None:
        if result.mailbox == config.email.buyer_mailbox.casefold():
            _process_buyer_message(result, store, config, llm, on_case)
        return
    from procurement_agent.workflow.questions import find_questions_case, receive_requester_answer

    asked = find_questions_case(store, result.token)
    if asked is not None:  # the requester answers our questions (Phase 16)
        on_case(asked)
        answer = receive_requester_answer(
            result.payload, result.token, llm, store, config, result.payload.received_at.date()
        )
        result.status = "answer" if answer.applied else "rejected"
        result.detail = f"Case {answer.case_id}: {answer.detail}"
        _update_status(result, store)
        return
    receipt = receive_quote_webhook(
        result.payload, llm, store, config, now=result.payload.received_at
    )
    if receipt.rejected_reason:
        result.status, result.detail = "rejected", receipt.rejected_reason
    else:
        result.status = "quote"
        result.detail = f"{receipt.quote.quote_id} ({receipt.quote.status})"
    _update_status(result, store)


def handle_inbound(
    form: dict,
    store: CaseStore,
    config: BuyerConfig,
    llm: LLM,
    now: datetime,
    collect_attachments: Callable[[], list[RawAttachment]] | None = None,
) -> InboundResult:
    """accept + process in one call (CLI, tests). The server splits them (fast 200)."""
    result = accept_inbound(form, store, config, now, collect_attachments)
    process_inbound(result, store, config, llm)
    return result


def _update_status(result: InboundResult, store: CaseStore | None = None) -> None:
    record = json.loads(result.path.read_text(encoding="utf-8"))
    record["status"], record["detail"] = result.status, result.detail
    result.path.write_text(json.dumps(record, indent=2, ensure_ascii=False), encoding="utf-8")
    if store is not None and result.payload is not None:
        case_id = re.search(r"Case (\S+?)[:\s]", result.detail or "")
        store.update_email(
            "in",
            _message_key(result.payload),
            status=result.status,
            detail=result.detail,
            kind=result.status,
            case_id=case_id.group(1) if case_id else None,
        )


def _safe(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", text).strip("._")[:150] or "message"


def is_allowed_requester(address: str, settings) -> bool:
    """Exact address or whole domain ("@demo.com"), compared without +tags."""
    sender = base_address(address)
    for allowed in settings.allowed_requesters:
        allowed = allowed.strip().casefold()
        if allowed.startswith("@") and sender.endswith(allowed):
            return True
        if base_address(allowed) == sender:
            return True
    return False


def document_from_payload(payload: WebhookPayload) -> InboundDocument:
    """The email as a purchase request document: headers, body and text attachments.
    A forwarded request belongs to its original sender; the forwarder is kept apart (V1-02)."""
    from procurement_agent.mail.forwarded import forwarded_sender

    original = forwarded_sender(payload.body, payload.subject)
    headers = {
        "from": original or payload.from_email,
        "to": payload.recipient or payload.to,
        "subject": payload.subject,
        "date": payload.received_at.isoformat(),
    }
    if original and base_address(original) != base_address(payload.from_email):
        headers["forwarded_by"] = payload.from_email
    if payload.message_id:
        headers["message_id"] = payload.message_id
    if payload.attachments:
        headers["attachments"] = ", ".join(
            f"{a.name} ({a.note})" if a.note else a.name for a in payload.attachments
        )
    shown = ("from", "forwarded_by", "to", "subject", "date")
    text = "\n".join(
        f"{k.replace('_', ' ').title()}: {v}" for k, v in headers.items() if k in shown
    )
    text += f"\n\n{payload.body}"
    for attachment in payload.attachments:
        if attachment.text:
            text += f"\n\n--- Attachment: {attachment.name} ---\n{attachment.text}"
    return InboundDocument(
        source_format=SourceFormat.EML,
        file_name=f"email {payload.message_id or payload.received_at.isoformat()}",
        text=text,
        metadata=headers,
    )


def _process_buyer_message(
    result: InboundResult,
    store: CaseStore,
    config: BuyerConfig,
    llm: LLM,
    on_case: Callable = lambda case: None,
) -> None:
    from procurement_agent.mail.senders import was_sent_by_us
    from procurement_agent.tools.intake import ExtractionError
    from procurement_agent.workflow.follow_ups import route_document
    from procurement_agent.workflow.intake import CaseExistsError

    payload = result.payload
    if _forwarded_quote(result, store, config, llm, on_case):
        return
    if was_sent_by_us(payload.in_reply_to, store):
        result.status, result.detail = "reply", f"Reply to our email {payload.in_reply_to}"
    elif not is_allowed_requester(payload.from_email, config.email):
        result.status = "ignored_sender"
        result.detail = f"{payload.from_email} is not an allowed requester"
    else:
        try:
            outcome = route_document(  # a message about an existing case is a follow-up
                document_from_payload(payload),
                llm,
                store,
                config,
                today=payload.received_at.date(),
                source=f"email from {payload.from_email}",
                on_case=on_case,
            )
        except CaseExistsError as error:
            result.status, result.detail = (
                "duplicate_request",
                f"Case {error.case_id} already exists",
            )
        except ExtractionError as error:
            result.status = "unreadable_request"
            reason = str(error.__cause__ or error).splitlines()[0]
            result.detail = f"No purchase request could be read from it ({reason})"
        else:
            case = outcome.case
            if outcome.follow_up is not None:
                record = outcome.follow_up
                result.status = "follow_up"
                result.detail = (
                    f"Case {case.case_id}: {record.kind} → {record.status}. {record.summary}"
                )
                _update_status(result, store)
                return
            result.status = "request"
            result.detail = f"Case {case.case_id}: {case.decision.action} → {case.state}"
            if outcome.error:
                result.detail += f" (agent: {outcome.error})"
    _update_status(result, store)


def _forwarded_quote(
    result: InboundResult, store: CaseStore, config: BuyerConfig, llm: LLM, on_case: Callable
) -> bool:
    """A buyer forwarding a supplier's reply that mentions one of our RFQs (V1-01). Only the
    buyer's own addresses are trusted: anyone else could forge a quote this way."""
    from procurement_agent.mail.forwarded import is_buyer_address, match_forwarded_quote, rfq_ids
    from procurement_agent.models.quote import QuoteSource
    from procurement_agent.tools.quotes import QuoteRejected
    from procurement_agent.tools.rfq import RfqError
    from procurement_agent.workflow.quotes import add_buyer_quote

    payload = result.payload
    if not is_buyer_address(payload.from_email, config.email) or not rfq_ids(payload):
        return False
    try:
        case, supplier = match_forwarded_quote(payload, store, config.email)
        on_case(case)
        case = add_buyer_quote(
            case.case_id,
            supplier.id,
            payload,
            QuoteSource.FORWARDED,
            payload.from_email,
            llm,
            store,
            config,
            payload.received_at,
        )
    except (QuoteRejected, RfqError) as error:
        result.status, result.detail = "rejected", str(error)
    else:
        quote = case.quotes[-1]
        result.status = "quote"
        result.detail = f"Case {case.case_id}: forwarded {quote.quote_id} ({quote.status})"
    _update_status(result, store)
    return True


REPROCESSABLE = {"ignored_sender", "rejected", "failed", "unreadable_request", "stored"}


def reprocess_message(
    message_id: str, store: CaseStore, config: BuyerConfig, llm: LLM, mailbox: str | None = None
) -> InboundResult:
    """Run a stored message through processing again (e.g. after allowing its sender)."""
    for path in sorted((store.root / "inbox").glob(f"{mailbox or '*'}/*.json")):
        record = json.loads(path.read_text(encoding="utf-8"))
        payload = WebhookPayload.model_validate(record["payload"])
        if message_id not in (payload.message_id or ""):
            continue
        if record.get("status") not in REPROCESSABLE:
            raise ValueError(
                f"Message is {record.get('status')}: only {sorted(REPROCESSABLE)} "
                "can be reprocessed"
            )
        parsed = parse_recipient(payload.recipient or "", config.email)
        if parsed is None:
            raise ValueError("Recipient is not one of our addresses")
        result = InboundResult("stored", "", payload, parsed[0], parsed[1], path)
        process_inbound(result, store, config, llm)
        return result
    raise ValueError(f"No stored message matches {message_id!r}")
