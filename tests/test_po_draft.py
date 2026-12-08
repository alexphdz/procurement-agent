"""Draft PO documents: downloadable before approval, clearly marked as not valid."""

import io

import openpyxl
import pdfplumber
from docx import Document
from fastapi.testclient import TestClient
from test_purchase_order import FakeLLM, _drafted, store  # noqa: F401

from procurement_agent.config import load_buyer_config
from procurement_agent.models.comparison import ReportFormat
from procurement_agent.reports.purchase_order_report import (
    DRAFT_MARK,
    render_purchase_order_draft,
)
from procurement_agent.server import create_app
from procurement_agent.tools.intake import pdf_to_text


def test_draft_pdf_has_the_watermark_and_the_po_content(store):  # noqa: F811
    po = _drafted(store).current_po
    data, name = render_purchase_order_draft(po, ReportFormat.PDF)
    text = pdf_to_text(data)
    assert name == f"{po.po_number}-DRAFT.pdf"
    assert text.startswith("DRAFT") and po.po_number in text
    with pdfplumber.open(io.BytesIO(data)) as pdf:  # the big rotated letters on every page
        for page in pdf.pages:
            mark = sorted(c["text"] for c in page.chars if c["size"] > 50 and c["text"].strip())
            assert mark == sorted(DRAFT_MARK.replace(" ", ""))


def test_draft_docx_and_xlsx_say_draft_at_the_top(store):  # noqa: F811
    po = _drafted(store).current_po
    docx_data, _ = render_purchase_order_draft(po, ReportFormat.DOCX)
    first = Document(io.BytesIO(docx_data)).paragraphs[0].text
    assert first.startswith("DRAFT")
    xlsx_data, _ = render_purchase_order_draft(po, ReportFormat.XLSX)
    sheet = openpyxl.load_workbook(io.BytesIO(xlsx_data)).worksheets[0]
    assert str(sheet["A1"].value).startswith("DRAFT")


def test_draft_is_not_saved_with_the_official_documents(store):  # noqa: F811
    case = _drafted(store)
    render_purchase_order_draft(case.current_po, ReportFormat.PDF)
    folder = store.root / "reports" / case.case_id
    assert not any("PO-" in p.name for p in folder.glob("*")) if folder.exists() else True


def test_ui_downloads_the_current_draft_only_while_it_is_a_draft(store):  # noqa: F811
    case = _drafted(store)
    client = TestClient(
        create_app(store=store, config=load_buyer_config(), llm_factory=lambda: FakeLLM())
    )
    response = client.get(f"/api/cases/{case.case_id}/po-draft?format=PDF")
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/pdf"
    assert "DRAFT" in response.headers["content-disposition"]
    assert client.get(f"/api/cases/{case.case_id}/po-draft?format=EXE").status_code == 400
    client.post(f"/api/cases/{case.case_id}/approve-po")  # sent: the official PO replaces it
    assert client.get(f"/api/cases/{case.case_id}/po-draft?format=PDF").status_code == 409
