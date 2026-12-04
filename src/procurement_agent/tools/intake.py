"""Intake tools (Phase 1): inbound file → text → PurchaseRequest."""

import email
import io
from datetime import date
from email import policy
from email.message import EmailMessage
from pathlib import Path

import openpyxl
import pdfplumber
from pydantic import ValidationError

from procurement_agent.llm.client import LLM, LLMOutputError, load_prompt
from procurement_agent.models import InboundDocument, LineItem, PurchaseRequest, SourceFormat
from procurement_agent.models.extraction import ExtractedRequest
from procurement_agent.rules.units import normalize_unit

EMAIL_HEADERS = ("from", "to", "date", "subject", "message-id")


class UnsupportedFormatError(ValueError):
    pass


class EmptyDocumentError(ValueError):
    pass


class ExtractionError(RuntimeError):
    """The LLM could not produce a valid request after the allowed attempts."""


MAX_EXTRACTION_ATTEMPTS = 2  # 1 try + 1 retry; then fail loudly


def parse_inbound_message(path: Path) -> InboundDocument:
    """Convert an inbound file (txt, eml, pdf, xlsx, json) to plain text. Deterministic, no LLM."""
    path = Path(path)
    suffix = path.suffix.lower().lstrip(".")
    try:
        source_format = SourceFormat(suffix)
    except ValueError:
        raise UnsupportedFormatError(f"Unsupported file type: {path.name}") from None

    metadata: dict[str, str] = {}
    if source_format in (SourceFormat.TXT, SourceFormat.JSON):
        text = path.read_text(encoding="utf-8")
    elif source_format == SourceFormat.EML:
        text, metadata = _email_to_text(path.read_bytes())
    elif source_format == SourceFormat.PDF:
        text = _pdf_to_text(path.read_bytes())
    else:
        text = _xlsx_to_text(path.read_bytes())

    if not text.strip():
        raise EmptyDocumentError(f"No text could be extracted from {path.name}")
    return InboundDocument(
        source_format=source_format, file_name=path.name, text=text, metadata=metadata
    )


def _pdf_to_text(data: bytes) -> str:
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        return "\n".join(page.extract_text() or "" for page in pdf.pages)


def _xlsx_to_text(data: bytes) -> str:
    """One line per non-empty row, cells joined with ' | '. Keeps label/value pairs together."""
    workbook = openpyxl.load_workbook(io.BytesIO(data), data_only=True, read_only=True)
    lines = []
    for sheet in workbook.worksheets:
        lines.append(f"## Sheet: {sheet.title}")
        for row in sheet.iter_rows(values_only=True):
            cells = [str(cell) for cell in row if cell is not None]
            if cells:
                lines.append(" | ".join(cells))
    return "\n".join(lines)


def _email_to_text(data: bytes) -> tuple[str, dict[str, str]]:
    """Headers + plain-text body. PDF attachments are converted and appended."""
    message: EmailMessage = email.message_from_bytes(data, policy=policy.default)
    metadata = {h.replace("-", "_"): str(message[h]) for h in EMAIL_HEADERS if message[h]}
    parts = [f"{h.title()}: {message[h]}" for h in EMAIL_HEADERS if message[h]]

    body = message.get_body(preferencelist=("plain",))
    parts.append("")
    parts.append(body.get_content() if body else "")

    attachments = []
    for attachment in message.iter_attachments():
        name = attachment.get_filename() or "attachment"
        attachments.append(name)
        if attachment.get_content_type() == "application/pdf":
            parts.append(f"\n--- Attachment: {name} ---")
            parts.append(_pdf_to_text(attachment.get_payload(decode=True)))
    if attachments:
        metadata["attachments"] = ", ".join(attachments)
    return "\n".join(parts), metadata


def extract_purchase_request(doc: InboundDocument, llm: LLM) -> PurchaseRequest:
    """Text → PurchaseRequest. The LLM extracts; code normalizes and validates.

    Invalid output is retried once, then raises ExtractionError. Never corrected silently.
    """
    system_prompt = load_prompt("extract_purchase_request")
    user_text = f"Document ({doc.source_format}, file {doc.file_name}):\n\n{doc.text}"

    errors = []
    for _ in range(MAX_EXTRACTION_ATTEMPTS):
        try:
            extracted = llm.extract(system_prompt, user_text, ExtractedRequest)
            return _to_purchase_request(extracted, doc.source_format)
        except (LLMOutputError, ValidationError) as error:
            errors.append(error)
    raise ExtractionError(f"Extraction failed for {doc.file_name}: {errors[-1]}") from errors[-1]


def _to_purchase_request(
    extracted: ExtractedRequest, source_format: SourceFormat
) -> PurchaseRequest:
    """Deterministic step: "" → None, unit aliases → Unit, text → number/date. Unknown → None."""
    items = [
        LineItem(
            description=item.description,
            quantity=_parse_quantity(item.quantity),
            unit=normalize_unit(item.unit_text),
            specifications=_blank_to_none(item.specifications),
        )
        for item in extracted.items
    ]
    return PurchaseRequest(
        source_format=source_format,
        request_id=_blank_to_none(extracted.request_id),
        requested_on=_parse_date(extracted.requested_on),
        department=_blank_to_none(extracted.department),
        requester=_blank_to_none(extracted.requester),
        delivery_site=_blank_to_none(extracted.delivery_site),
        cost_center=_blank_to_none(extracted.cost_center),
        requisition_approval=extracted.requisition_approval,
        priority=extracted.priority,
        business_reason=_blank_to_none(extracted.business_reason),
        contract_reference=_blank_to_none(extracted.contract_reference),
        items=items,
        required_by=_parse_date(extracted.required_by),
        spec_gaps=[gap for gap in extracted.spec_gaps if gap.strip()],
        spec_suggestions=[tip for tip in extracted.spec_suggestions if tip.strip()],
    )


def _blank_to_none(value: str) -> str | None:
    return value.strip() or None


def _parse_quantity(value: str) -> float | None:
    """Plain number or None. "5,000" is accepted; anything else ends up in missing_fields."""
    try:
        return float(value.strip().replace(",", ""))
    except ValueError:
        return None


def _parse_date(value: str) -> date | None:
    """ISO date or None. A non-ISO value ends up in missing_fields instead of being guessed."""
    try:
        return date.fromisoformat(value.strip())
    except ValueError:
        return None
