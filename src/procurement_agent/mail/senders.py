"""Outgoing email: one path for every RFQ/PO email. Simulated mode only records it in the
outbox; Mailgun mode also delivers it, and only to allowed recipients (test phase)."""

import mimetypes
import os
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal, Protocol

import httpx
from dotenv import load_dotenv
from pydantic import BaseModel, Field

from procurement_agent.config import EmailMode, EmailSettings
from procurement_agent.store import CaseStore

OUTBOX_FOLDER = {
    "rfq": "RFQ",
    "po": "PO",
    "questions": "Q",
}  # runtime/outbox/<RFQ|PO>-<case_id>/<supplier>.txt


class EmailBlocked(RuntimeError):
    """A recipient is not in the allowlist: nothing was sent."""


class EmailSendError(RuntimeError):
    """The email provider refused or failed: the email was not sent."""


class OutgoingEmail(BaseModel):
    from_address: str
    from_name: str
    to: list[str]
    reply_to: str | None = None
    subject: str
    text: str
    kind: Literal["rfq", "po", "questions", "login"]
    case_id: str
    supplier_id: str
    attachments: list[Path] = Field(default_factory=list)  # files sent with the email

    @property
    def from_header(self) -> str:
        return f"{self.from_name} <{self.from_address}>"


class EmailSender(Protocol):
    def send(self, email: OutgoingEmail) -> str: ...


@dataclass
class DeliveryResult:
    recorded_path: Path
    sent: bool  # False in simulated mode
    message_id: str | None = None


class MailgunSender:
    """Sends through the Mailgun HTTP API (POST /v3/<domain>/messages)."""

    def __init__(
        self, api_key: str, domain: str, api_base: str, client: httpx.Client | None = None
    ):
        self.api_key, self.domain = api_key, domain
        self.api_base = api_base.rstrip("/")
        self.client = client or httpx.Client(timeout=30)

    @classmethod
    def from_env(cls) -> "MailgunSender":
        load_dotenv()
        names = ("MAILGUN_API_KEY", "MAILGUN_DOMAIN", "MAILGUN_API_BASE")
        values = {name: os.environ.get(name, "").strip() for name in names}
        missing = [name for name, value in values.items() if not value]
        if missing:
            raise RuntimeError(f"Missing in .env: {', '.join(missing)} (see docs/email-setup.md)")
        return cls(*values.values())

    def send(self, email: OutgoingEmail) -> str:
        data: dict[str, str | list[str]] = {
            "from": email.from_header,
            "to": email.to,
            "subject": email.subject,
            "text": email.text,
        }
        if email.reply_to:
            data["h:Reply-To"] = email.reply_to
        files = [("attachment", (a.name, a.read_bytes(), _mime(a))) for a in email.attachments]
        response = self.client.post(
            f"{self.api_base}/v3/{self.domain}/messages",
            auth=("api", self.api_key),
            data=data,
            files=files or None,
        )
        if response.status_code >= 300:
            raise EmailSendError(f"Mailgun answered {response.status_code}: {response.text}")
        return response.json().get("id", "")


def check_allowed(recipients: list[str], settings: EmailSettings, internal: bool = False) -> None:
    """Mailgun mode only: every recipient must be allowed (exact address, case-insensitive).
    `internal` (questions to a requester): our allowed requesters are allowed too."""
    if settings.mode != EmailMode.MAILGUN:
        return
    addresses = [*settings.allowed_recipients, *(settings.allowed_requesters if internal else [])]
    allowed = {a.casefold() for a in addresses if "@" in a}
    blocked = [r.casefold() for r in recipients if r.casefold() not in allowed]
    if blocked:
        raise EmailBlocked(f"Recipients not in allowed_recipients: {blocked}")


def deliver(
    email: OutgoingEmail,
    settings: EmailSettings,
    store: CaseStore,
    sender: EmailSender | None = None,
) -> DeliveryResult:
    """Send (Mailgun mode) and record in the outbox. The outbox holds only what was sent:
    a blocked or failed email is not recorded."""
    message_id = None
    if settings.mode == EmailMode.MAILGUN:
        check_allowed(email.to, settings, internal=email.kind == "questions")
        message_id = (sender or MailgunSender.from_env()).send(email)
        record_sent_message_id(message_id, store)
    path = record_email(email, store)
    store.log_email(  # every email kept internally (Phase 18)
        "out",
        message_id or f"{email.kind}:{email.case_id}:{email.supplier_id}:{path.stat().st_mtime_ns}",
        at=datetime.now(UTC),
        from_address=email.from_address,
        to_addresses=email.to,
        subject=email.subject,
        body=email.text,
        kind=email.kind,
        case_id=email.case_id,
        supplier_id=email.supplier_id,
        headers={"reply_to": email.reply_to} if email.reply_to else {},
        attachments=[{"name": a.name, "path": str(a)} for a in email.attachments],
        status="sent" if message_id else "recorded",
    )
    return DeliveryResult(recorded_path=path, sent=message_id is not None, message_id=message_id)


def _sent_ids_path(store: CaseStore) -> Path:
    return store.root / "mail" / "sent_message_ids.txt"


def record_sent_message_id(message_id: str, store: CaseStore) -> None:
    """Remember every Message-Id we sent, so replies to our emails can be recognized."""
    if not message_id:
        return
    path = _sent_ids_path(store)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as sent:
        sent.write(message_id.strip() + "\n")


def was_sent_by_us(message_id: str | None, store: CaseStore) -> bool:
    path = _sent_ids_path(store)
    if not message_id or not path.exists():
        return False
    return message_id.strip() in path.read_text(encoding="utf-8").split()


def record_email(email: OutgoingEmail, store: CaseStore) -> Path:
    folder = store.outbox_dir / f"{OUTBOX_FOLDER[email.kind]}-{email.case_id}"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{email.supplier_id}.txt"
    headers = [f"From: {email.from_header}", f"To: {', '.join(email.to)}"]
    if email.reply_to:
        headers.append(f"Reply-To: {email.reply_to}")
    headers.append(f"Subject: {email.subject}")
    if email.attachments:
        headers.append(f"Attachments: {', '.join(a.name for a in email.attachments)}")
    path.write_text("\n".join(headers) + "\n\n" + email.text, encoding="utf-8")
    return path


def _mime(path: Path) -> str:
    return mimetypes.guess_type(path.name)[0] or "application/octet-stream"
