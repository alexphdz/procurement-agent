"""Inbound email attachments: collect them (multipart files or Mailgun store URLs), apply
limits, save the raw files, and convert supported ones to text for the extraction prompts."""

import json
import os
import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import httpx
from dotenv import load_dotenv

from procurement_agent.models.quote import Attachment
from procurement_agent.tools.intake import pdf_to_text, xlsx_to_text

MAX_ATTACHMENTS = 5
MAX_BYTES = 10 * 1024 * 1024
TEXT_EXTENSIONS = {".txt", ".csv", ".json"}


@dataclass
class RawAttachment:
    name: str
    content_type: str
    data: bytes | None  # None when it could not be obtained
    note: str | None = None


def attachment_to_text(name: str, content_type: str, data: bytes) -> tuple[str, str | None]:
    """(text, note). Never raises: an unreadable file gives ("", reason)."""
    extension = Path(name).suffix.lower()
    try:
        if extension == ".pdf" or content_type == "application/pdf":
            return pdf_to_text(data), None
        if extension == ".xlsx":
            return xlsx_to_text(data), None
        if extension in TEXT_EXTENSIONS or content_type.startswith("text/"):
            return data.decode("utf-8", errors="replace"), None
    except Exception as error:  # a corrupt file must not stop the email
        return "", f"could not be read ({type(error).__name__})"
    return "", f"not readable ({content_type or extension or 'unknown type'})"


def from_multipart(files: list[tuple[str, str, bytes]]) -> list[RawAttachment]:
    """Route forward(): files arrive in the request as attachment-1..N."""
    return [RawAttachment(name, content_type or "", data) for name, content_type, data in files]


class MailgunFetcher:
    """Downloads stored-message attachments (Store message action) with the API key."""

    def __init__(self, api_key: str, client: httpx.Client | None = None):
        self.api_key = api_key
        self.client = client or httpx.Client(timeout=30, follow_redirects=True)

    @classmethod
    def from_env(cls) -> "MailgunFetcher":
        load_dotenv()
        return cls(os.environ.get("MAILGUN_API_KEY", ""))

    def __call__(self, url: str) -> bytes:
        response = self.client.get(url, auth=("api", self.api_key))
        response.raise_for_status()
        return response.content


def from_store_notification(
    listing: str, fetch: Callable[[str], bytes] | None
) -> list[RawAttachment]:
    """Store message action: `attachments` is a JSON list of {url, content-type, name|filename}."""
    try:
        entries = json.loads(listing) if listing else []
    except json.JSONDecodeError:
        return []
    raws = []
    for entry in entries if isinstance(entries, list) else []:
        name = entry.get("name") or entry.get("filename") or "attachment"
        content_type = entry.get("content-type", "")
        try:
            raws.append(RawAttachment(name, content_type, fetch(entry["url"])))
        except Exception as error:  # noted, never blocks the email
            raws.append(
                RawAttachment(
                    name, content_type, None, note=f"download failed ({type(error).__name__})"
                )
            )
    return raws


def build_attachments(raws: list[RawAttachment], folder: Path) -> list[Attachment]:
    """Apply limits, save raw files under `folder`, convert supported ones to text."""
    attachments = []
    readable = 0
    for raw in raws:
        name = _safe_name(raw.name)
        size = len(raw.data) if raw.data is not None else 0
        if raw.data is None:
            note = raw.note or "not available"
        elif size > MAX_BYTES:
            note = f"too large ({size} bytes, max {MAX_BYTES})"
        elif readable >= MAX_ATTACHMENTS:
            note = f"over the limit of {MAX_ATTACHMENTS} attachments"
        else:
            note = None
        text = ""
        if note is None:
            readable += 1
            folder.mkdir(parents=True, exist_ok=True)
            (folder / name).write_bytes(raw.data)
            text, note = attachment_to_text(name, raw.content_type, raw.data)
        attachments.append(
            Attachment(
                name=name,
                content_type=raw.content_type or "unknown",
                text=text,
                size=size,
                note=note,
            )
        )
    return attachments


def _safe_name(name: str) -> str:
    """File name only, no path parts, safe characters."""
    base = Path(name.replace("\\", "/")).name or "attachment"
    return re.sub(r"[^A-Za-z0-9._ -]+", "_", base).strip() or "attachment"
