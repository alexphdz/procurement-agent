"""Intake tools (Phase 1): inbound file → text → PurchaseRequest."""

import email
import io
from email import policy
from email.message import EmailMessage
from pathlib import Path

import openpyxl
import pdfplumber
from pydantic import ValidationError

from procurement_agent.llm.client import LLM, LLMOutputError, load_prompt
from procurement_agent.models import InboundDocument, LineItem, PurchaseRequest, SourceFormat
from procurement_agent.models.extraction import ExtractedRequest
from procurement_agent.rules.guards import clean_for_prompt, find_injection_markers, number_in_text
from procurement_agent.rules.parsing import blank_to_none, parse_date, parse_number
from procurement_agent.rules.units import normalize_unit

EMAIL_HEADERS = ("from", "to", "date", "subject", "message-id")


class UnsupportedFormatError(ValueError):
    pass


class EmptyDocumentError(ValueError):
    pass


class ExtractionError(RuntimeError):
    """The LLM could not produce a valid request after the allowed attempts."""


MAX_EXTRACTION_ATTEMPTS = 2
MAX_DOCUMENT_CHARS = 60_000  # bounded text given to the model  # 1 try + 1 retry; then fail loudly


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
        text = pdf_to_text(path.read_bytes())
    else:
        text = xlsx_to_text(path.read_bytes())

    if not text.strip():
        raise EmptyDocumentError(f"No text could be extracted from {path.name}")
    return InboundDocument(
        source_format=source_format, file_name=path.name, text=text, metadata=metadata
    )


def pdf_to_text(data: bytes) -> str:
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        return "\n".join(page.extract_text() or "" for page in pdf.pages)


def xlsx_to_text(data: bytes) -> str:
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
            parts.append(pdf_to_text(attachment.get_payload(decode=True)))
    if attachments:
        metadata["attachments"] = ", ".join(attachments)
    return "\n".join(parts), metadata


def extract_purchase_request(doc: InboundDocument, llm: LLM) -> PurchaseRequest:
    """Text → PurchaseRequest. The LLM extracts; code normalizes and validates.

    Invalid output is retried once, then raises ExtractionError. Never corrected silently.
    """
    system_prompt = load_prompt("extract_purchase_request")
    user_text = (
        f"Document ({doc.source_format}, file {doc.file_name}):\n"
        f"<untrusted_document>\n{clean_for_prompt(doc.text, MAX_DOCUMENT_CHARS)}\n"
        "</untrusted_document>"
    )

    errors = []
    for _ in range(MAX_EXTRACTION_ATTEMPTS):
        try:
            extracted = llm.extract(system_prompt, user_text, ExtractedRequest)
            return _ground(_to_purchase_request(extracted, doc.source_format), doc.text)
        except (LLMOutputError, ValidationError) as error:
            errors.append(error)
    raise ExtractionError(f"Extraction failed for {doc.file_name}: {errors[-1]}") from errors[-1]


def _ground(request: PurchaseRequest, source: str) -> PurchaseRequest:
    """Code checks on the source text: a quantity that is not written there is dropped (it becomes
    missing → CLARIFY), and text addressed to the AI is flagged for the buyer."""
    flags = [f"suspicious text: {marker}" for marker in find_injection_markers(source)]
    items = []
    for number, item in enumerate(request.items, start=1):
        if item.quantity is not None and not number_in_text(item.quantity, source):
            flags.append(
                f"quantity of item {number} ({item.quantity:g}) is not written in the request"
            )
            item = item.model_copy(update={"quantity": None})
        items.append(item)
    return request.model_copy(update={"items": items, "security_flags": flags})


def _to_purchase_request(
    extracted: ExtractedRequest, source_format: SourceFormat
) -> PurchaseRequest:
    """Deterministic step: "" → None, unit aliases → Unit, text → number/date. Unknown → None."""
    items = [
        LineItem(
            description=item.description,
            quantity=parse_number(item.quantity),
            unit=normalize_unit(item.unit_text),
            specifications=blank_to_none(item.specifications),
        )
        for item in extracted.items
    ]
    return PurchaseRequest(
        source_format=source_format,
        request_id=blank_to_none(extracted.request_id),
        requested_on=parse_date(extracted.requested_on),
        department=blank_to_none(extracted.department),
        requester=blank_to_none(extracted.requester),
        delivery_site=blank_to_none(extracted.delivery_site),
        cost_center=blank_to_none(extracted.cost_center),
        requisition_approval=extracted.requisition_approval,
        priority=extracted.priority,
        business_reason=blank_to_none(extracted.business_reason),
        contract_reference=blank_to_none(extracted.contract_reference),
        items=items,
        required_by=parse_date(extracted.required_by),
        spec_gaps=[gap for gap in extracted.spec_gaps if gap.strip()],
        spec_suggestions=[tip for tip in extracted.spec_suggestions if tip.strip()],
    )
