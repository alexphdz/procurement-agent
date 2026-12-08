"""Phase 8: email attachments → text (PDF, XLSX, text), limits, Mailgun delivery forms."""

import io
import json

import httpx
import openpyxl
import pytest
from test_parse_inbound import _minimal_pdf  # tests/ is on sys.path (pytest prepend mode)

from procurement_agent.mail.attachments import (
    MAX_ATTACHMENTS,
    MAX_BYTES,
    MailgunFetcher,
    RawAttachment,
    attachment_to_text,
    build_attachments,
    from_multipart,
    from_store_notification,
)


def _xlsx(rows) -> bytes:
    book = openpyxl.Workbook()
    for row in rows:
        book.active.append(row)
    buffer = io.BytesIO()
    book.save(buffer)
    return buffer.getvalue()


# --- Conversion ----------------------------------------------------------------------------------


def test_pdf_text():
    text, note = attachment_to_text("quote.pdf", "application/pdf", _minimal_pdf("Gloves 245 MXN"))
    assert "Gloves 245 MXN" in text and note is None


def test_xlsx_text():
    data = _xlsx([["Item", "Price"], ["Gloves", 245]])
    text, note = attachment_to_text("quote.xlsx", "application/octet-stream", data)
    assert "Gloves | 245" in text and note is None


@pytest.mark.parametrize("name", ["notes.txt", "prices.csv", "po.json"])
def test_plain_text_formats(name):
    text, note = attachment_to_text(name, "text/plain", b"precio: $245 por caja")
    assert "$245" in text and note is None


def test_unsupported_file_is_kept_but_not_read():
    text, note = attachment_to_text("photo.jpg", "image/jpeg", b"\xff\xd8\xff")
    assert text == "" and "not readable" in note


def test_broken_pdf_does_not_raise():
    text, note = attachment_to_text("broken.pdf", "application/pdf", b"not a pdf")
    assert text == "" and "could not be read" in note


# --- Limits and saving -----------------------------------------------------------------------


def test_limits_skip_extra_and_oversized_files(tmp_path):
    raws = [RawAttachment(f"f{i}.txt", "text/plain", b"x") for i in range(MAX_ATTACHMENTS + 1)]
    raws.insert(0, RawAttachment("huge.txt", "text/plain", b"x" * (MAX_BYTES + 1)))
    attachments = build_attachments(raws, tmp_path)
    assert "too large" in attachments[0].note and attachments[0].text == ""
    assert "limit" in attachments[-1].note
    assert sum(a.note is None for a in attachments) == MAX_ATTACHMENTS  # huge one not counted


def test_raw_files_are_saved_with_the_message(tmp_path):
    pdf = _minimal_pdf("Quote")
    attachments = build_attachments(
        [RawAttachment("../quote.pdf", "application/pdf", pdf)], tmp_path
    )
    saved = list(tmp_path.iterdir())
    assert [p.name for p in saved] == ["quote.pdf"]  # safe name, inside the folder
    assert saved[0].read_bytes() == pdf
    assert attachments[0].size == len(pdf)


def test_failed_download_is_noted(tmp_path):
    attachments = build_attachments(
        [RawAttachment("q.pdf", "application/pdf", None, note="download failed")], tmp_path
    )
    assert attachments[0].note == "download failed" and attachments[0].text == ""


# --- Delivery forms ------------------------------------------------------------------------------


def test_multipart_files():
    raws = from_multipart([("quote.pdf", "application/pdf", b"%PDF")])
    assert (raws[0].name, raws[0].content_type, raws[0].data) == (
        "quote.pdf",
        "application/pdf",
        b"%PDF",
    )


def test_store_notification_urls_are_downloaded_with_the_api_key():
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(200, content=b"%PDF-1.4 bytes")

    fetcher = MailgunFetcher("key-123", client=httpx.Client(transport=httpx.MockTransport(handler)))
    listing = json.dumps(
        [
            {
                "url": "https://storage.mailgun.net/v3/domains/q/messages/x/attachments/0",
                "content-type": "application/pdf",
                "name": "quote.pdf",
                "size": 14,
            }
        ]
    )
    raws = from_store_notification(listing, fetcher)
    assert raws[0].name == "quote.pdf" and raws[0].data == b"%PDF-1.4 bytes"
    assert seen[0].headers["authorization"].startswith("Basic ")


def test_store_notification_download_error_is_noted_not_raised():
    fetcher = MailgunFetcher(
        "k", client=httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(404)))
    )
    listing = json.dumps(
        [
            {
                "url": "https://x/attachments/0",
                "content-type": "application/pdf",
                "filename": "quote.pdf",
            }
        ]
    )
    raws = from_store_notification(listing, fetcher)
    assert raws[0].data is None and "download failed" in raws[0].note


def test_empty_or_invalid_listing():
    assert from_store_notification("", None) == []
    assert from_store_notification("[]", None) == []
    assert from_store_notification("not json", None) == []
