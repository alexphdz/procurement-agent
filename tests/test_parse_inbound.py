from email.message import EmailMessage

import openpyxl
import pytest

from procurement_agent.models import SourceFormat
from procurement_agent.tools.intake import (
    EmptyDocumentError,
    UnsupportedFormatError,
    parse_inbound_message,
)


def _minimal_pdf(text: str) -> bytes:
    """Build a one-page PDF with a single line of text (no PDF library needed)."""
    stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode()
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % number + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (
        len(objects) + 1,
        xref,
    )
    return bytes(out)


def test_txt_is_read_as_is(tmp_path):
    path = tmp_path / "request.txt"
    path.write_text("Need 5000 KG of refined sugar", encoding="utf-8")
    doc = parse_inbound_message(path)
    assert doc.source_format == SourceFormat.TXT
    assert doc.text == "Need 5000 KG of refined sugar"
    assert doc.file_name == "request.txt"


def test_json_is_read_as_is(tmp_path):
    path = tmp_path / "erp.json"
    path.write_text('{"BANFN": "100004224", "MENGE": 10000}', encoding="utf-8")
    doc = parse_inbound_message(path)
    assert doc.source_format == SourceFormat.JSON
    assert '"MENGE": 10000' in doc.text


def test_xlsx_rows_keep_label_and_value_together(tmp_path):
    workbook = openpyxl.Workbook()
    sheet = workbook.active
    sheet.title = "Request"
    sheet.append(["Quantity", 12000])
    sheet.append(["UOM", "KG"])
    sheet.append([None, None])
    path = tmp_path / "request.xlsx"
    workbook.save(path)

    doc = parse_inbound_message(path)
    assert doc.source_format == SourceFormat.XLSX
    assert doc.text.splitlines() == ["## Sheet: Request", "Quantity | 12000", "UOM | KG"]


def test_pdf_text_is_extracted(tmp_path):
    path = tmp_path / "request.pdf"
    path.write_bytes(_minimal_pdf("Cold rolled steel sheet 2500 KG"))
    doc = parse_inbound_message(path)
    assert doc.source_format == SourceFormat.PDF
    assert "Cold rolled steel sheet 2500 KG" in doc.text


def test_eml_headers_body_and_pdf_attachment(tmp_path):
    message = EmailMessage()
    message["From"] = "maintenance@example.com"
    message["To"] = "purchasing@example.com"
    message["Subject"] = "Proximity sensor"
    message["Message-ID"] = "<PR-26-4211@example.com>"
    message.set_content("We need 8 EA proximity sensors.")
    message.add_attachment(
        _minimal_pdf("Spec M12 PNP NO 24 VDC"),
        maintype="application",
        subtype="pdf",
        filename="spec.pdf",
    )
    path = tmp_path / "request.eml"
    path.write_bytes(message.as_bytes())

    doc = parse_inbound_message(path)
    assert doc.source_format == SourceFormat.EML
    assert doc.metadata["subject"] == "Proximity sensor"
    assert doc.metadata["message_id"] == "<PR-26-4211@example.com>"
    assert doc.metadata["attachments"] == "spec.pdf"
    assert "Subject: Proximity sensor" in doc.text
    assert "We need 8 EA proximity sensors." in doc.text
    assert "--- Attachment: spec.pdf ---" in doc.text
    assert "Spec M12 PNP NO 24 VDC" in doc.text


def test_unsupported_format_is_rejected(tmp_path):
    path = tmp_path / "request.docx"
    path.write_bytes(b"x")
    with pytest.raises(UnsupportedFormatError):
        parse_inbound_message(path)


def test_empty_document_is_rejected(tmp_path):
    path = tmp_path / "empty.txt"
    path.write_text("   \n", encoding="utf-8")
    with pytest.raises(EmptyDocumentError):
        parse_inbound_message(path)
