"""Comparison report renderers: one file per configured format, same content in every format."""

from datetime import UTC, date, datetime

import docx
import openpyxl
import pdfplumber
import pytest

from procurement_agent.config import BuyerConfig, load_buyer_config
from procurement_agent.models import ActionDecision, NextAction, PurchaseRequest
from procurement_agent.models.comparison import Comparison, ComparisonRow, ComparisonStatus
from procurement_agent.models.quote import QuoteIssue
from procurement_agent.models.rfq import Case, CaseState, Rfq
from procurement_agent.reports.comparison_report import (
    build_report_tables,
    write_comparison_reports,
)

RFQ = Rfq.model_validate(
    {
        "rfq_id": "RFQ-PR-26-9001",
        "case_id": "PR-26-9001",
        "supplier_ids": ["SUP-026", "SUP-029", "SUP-001"],
        "items": [
            {"description": "Guantes de nitrilo talla M", "quantity": 40, "unit": "BOX"},
            {"description": "Safety glasses", "quantity": 10, "unit": "EA"},
        ],
        "required_by": "2026-12-20",
        "delivery_site": "Monterrey / Plant 02",
        "incoterm": {"rule": "DAP", "named_place": "Monterrey / Plant 02"},
        "currency": "MXN",
        "response_deadline": "2026-12-09",
        "message_body": "Hola",
        "author": "agent",
    }
)


def _case() -> Case:
    request = PurchaseRequest.model_validate(
        {
            "source_format": "txt",
            "requisition_approval": "APPROVED",
            "items": [{"description": "x", "quantity": 1, "unit": "EA"}],
            "required_by": "2026-12-20",
        }
    )
    return Case(
        case_id="PR-26-9001",
        created_at=datetime(2026, 12, 4, tzinfo=UTC),
        purchase_request=request,
        decision=ActionDecision(action=NextAction.RFQ),
        state=CaseState.QUOTES_CLOSED,
        rfq_versions=[RFQ],
    )


def _row(supplier_id, name, rank, total, **overrides) -> ComparisonRow:
    data = {
        "supplier_id": supplier_id,
        "supplier_name": name,
        "quote_id": f"Q-{supplier_id}",
        "comparable": rank is not None,
        "item_unit_prices": [250.0, 120.0],
        "items_subtotal": total,
        "extra_costs": 0,
        "total": total,
        "currency": "MXN",
        "incoterm": "DAP Monterrey / Plant 02",
        "lead_time_days": 5,
        "on_time": True,
        "valid_until": date(2026, 12, 31),
        "payment_terms": "30 días",
        "price_score": 1.0,
        "lead_score": 1.0,
        "score": 0.95,
        "rank": rank,
    }
    return ComparisonRow.model_validate({**data, **overrides})


SUMMARY = "2 comparable quotes. Best: Ferretería Industrial Central → 11,200.00 MXN ≤ date — ok."


def _comparison(
    rows=None,
    summary=SUMMARY,
) -> Comparison:
    if rows is None:
        rows = [
            _row("SUP-026", "Ferretería Industrial Central", 1, 11200.0),
            _row("SUP-029", "Protección Industrial Regiomontana", 2, 12345.5, score=0.81),
            _row(
                "SUP-001",
                "Aceros del Norte",
                None,
                9000.0,
                currency="USD",
                score=None,
                reasons=[
                    QuoteIssue(flag="CURRENCY_MISMATCH", detail="Quoted in USD, RFQ asks for MXN")
                ],
            ),
        ]
    return Comparison(
        case_id="PR-26-9001",
        rfq_id="RFQ-PR-26-9001",
        status=ComparisonStatus.FINAL,
        created_at=datetime(2026, 12, 10, tzinfo=UTC),
        currency="MXN",
        weights={"price": 0.7, "lead_time": 0.3},
        rows=rows,
        summary=summary,
    )


def _config(formats):
    data = load_buyer_config().model_dump(mode="json")
    return BuyerConfig.model_validate({**data, "comparison_formats": formats})


@pytest.mark.parametrize(
    ("formats", "suffixes"),
    [
        (["XLSX"], [".xlsx"]),
        (["XLSX", "DOCX", "PDF"], [".xlsx", ".docx", ".pdf"]),
        (["PDF"], [".pdf"]),
    ],
)
def test_only_configured_formats_are_written(tmp_path, formats, suffixes):
    paths = write_comparison_reports(_comparison(), _case(), _config(formats), tmp_path / "reports")
    assert [p.suffix for p in paths] == suffixes
    assert all(p.exists() and p.name.startswith("comparison_RFQ-PR-26-9001") for p in paths)
    assert sorted(p.name for p in (tmp_path / "reports").iterdir()) == sorted(p.name for p in paths)


def test_tables_are_format_neutral_and_ranked_first():
    tables = build_report_tables(_comparison(), _case())
    names = [row[1] for row in tables.summary.rows]
    assert names == [
        "Ferretería Industrial Central",
        "Protección Industrial Regiomontana",
        "Aceros del Norte",
    ]
    assert tables.item_prices.header[0] == "RFQ item"
    assert any("Monterrey / Plant 02" in str(cell) for row in tables.rfq.rows for cell in row)


def test_xlsx_content(tmp_path):
    (path,) = write_comparison_reports(_comparison(), _case(), _config(["XLSX"]), tmp_path)
    book = openpyxl.load_workbook(path)
    assert book.sheetnames == ["Summary", "Item prices", "RFQ"]
    values = [[c.value for c in row] for row in book["Summary"].iter_rows()]
    flat = [str(v) for row in values for v in row if v is not None]
    assert flat.index("Ferretería Industrial Central") < flat.index(
        "Protección Industrial Regiomontana"
    )
    assert 11200.0 in [v for row in values for v in row]  # numbers stay numbers
    assert any("Quoted in USD" in s for s in flat)


def test_docx_content(tmp_path):
    (path,) = write_comparison_reports(_comparison(), _case(), _config(["DOCX"]), tmp_path)
    document = docx.Document(path)
    text = "\n".join(p.text for p in document.paragraphs)
    cells = " ".join(c.text for t in document.tables for row in t.rows for c in row.cells)
    assert "2 comparable quotes" in text
    assert "Ferretería Industrial Central" in cells and "Aceros del Norte" in cells
    assert "11,200.00" in cells


def test_pdf_content_and_special_characters(tmp_path):
    (path,) = write_comparison_reports(_comparison(), _case(), _config(["PDF"]), tmp_path)
    data = path.read_bytes()
    assert data.startswith(b"%PDF") and len(data) > 1000
    with pdfplumber.open(path) as pdf:
        text = "\n".join(page.extract_text() or "" for page in pdf.pages)
    assert "Ferretería Industrial Central" in text
    assert "->" in text  # "→" replaced, not crashed


def test_empty_comparison_still_renders(tmp_path):
    rows = [
        _row(
            "SUP-001",
            "Aceros del Norte",
            None,
            None,
            score=None,
            reasons=[QuoteIssue(flag="INCOMPLETE", detail="No price for items [2]")],
        )
    ]
    comparison = _comparison(rows=rows, summary="No comparable quote.")
    paths = write_comparison_reports(
        comparison, _case(), _config(["XLSX", "DOCX", "PDF"]), tmp_path
    )
    assert len(paths) == 3 and all(p.stat().st_size > 0 for p in paths)


def test_close_scores_stay_distinguishable():
    """0.996 and 1.0 must not both print as 1.00: the score column uses a 0-100 scale."""
    from procurement_agent.reports.comparison_report import format_cell

    assert format_cell(round(0.996 * 100, 1)) != format_cell(round(1.0 * 100, 1))
