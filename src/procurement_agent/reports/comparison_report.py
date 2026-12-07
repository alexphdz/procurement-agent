"""Comparison report: one format-neutral set of tables, rendered once per configured format.

Every renderer receives the same `ReportTables`, so XLSX, DOCX and PDF show identical content.
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

from procurement_agent.config import BuyerConfig
from procurement_agent.models.comparison import Comparison, ComparisonRow, ReportFormat
from procurement_agent.models.rfq import Case

Cell = str | int | float | date | None


@dataclass
class Table:
    title: str
    header: list[str]
    rows: list[list[Cell]] = field(default_factory=list)


@dataclass
class ReportTables:
    title: str
    summary_text: str
    summary: Table
    item_prices: Table
    rfq: Table


def build_report_tables(comparison: Comparison, case: Case) -> ReportTables:
    rfq = case.current_rfq
    rows = comparison.ranked + [r for r in comparison.rows if r.rank is None]

    summary = Table(
        title="Summary",
        header=[
            "Rank",
            "Supplier",
            "Comparable",
            "Total",
            "Currency",
            "Incoterm",
            "Lead time (days)",
            "On time",
            "Valid until",
            "Payment terms",
            "Score (0-100)",
            "Notes",
        ],
        rows=[
            [
                r.rank,
                r.supplier_name,
                _yes_no(r.comparable),
                r.total,
                r.currency,
                r.incoterm,
                r.lead_time_days,
                _yes_no(r.on_time),
                r.valid_until,
                r.payment_terms,
                None if r.score is None else round(r.score * 100, 1),
                _notes(r),
            ]
            for r in rows
        ],
    )
    item_prices = Table(
        title="Item prices",
        header=["RFQ item", "Quantity", "Unit"] + [r.supplier_name for r in rows],
        rows=[
            [item.description, item.quantity, str(item.unit) if item.unit else None]
            + [_unit_price(r, index) for r in rows]
            for index, item in enumerate(rfq.items)
        ],
    )
    rfq_table = Table(
        title="RFQ",
        header=["Field", "Value"],
        rows=[
            ["RFQ", rfq.rfq_id],
            ["Case", case.case_id],
            ["Delivery site", rfq.delivery_site],
            ["Incoterm", f"{rfq.incoterm.rule} {rfq.incoterm.named_place}"],
            ["Currency", str(rfq.currency)],
            ["Required by", rfq.required_by],
            ["Response deadline", rfq.response_deadline],
            ["Comparison status", str(comparison.status)],
            ["Weights", ", ".join(f"{k} {v:.0%}" for k, v in comparison.weights.items())],
        ]
        + [
            [f"Item {n}", f"{_fmt_number(item.quantity)} {item.unit or ''} {item.description}"]
            for n, item in enumerate(rfq.items, start=1)
        ],
    )
    return ReportTables(
        title=f"Quote comparison — {rfq.rfq_id}",
        summary_text=comparison.summary,
        summary=summary,
        item_prices=item_prices,
        rfq=rfq_table,
    )


def format_cell(value: Any, empty: str = "—") -> str:
    """Text form of a cell for DOCX/PDF (XLSX keeps native numbers and dates)."""
    if value is None:
        return empty
    if isinstance(value, float):
        return f"{value:,.2f}"
    if isinstance(value, date):
        return value.isoformat()
    return str(value)


def write_comparison_reports(
    comparison: Comparison, case: Case, config: BuyerConfig, folder: Path
) -> list[Path]:
    """One file per format in `config.comparison_formats`, in the configured order."""
    from procurement_agent.reports import docx, pdf, xlsx

    renderers: dict[ReportFormat, Callable[[ReportTables, Path], None]] = {
        ReportFormat.XLSX: xlsx.render,
        ReportFormat.DOCX: docx.render,
        ReportFormat.PDF: pdf.render,
    }
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    tables = build_report_tables(comparison, case)
    paths = []
    for report_format in config.comparison_formats:
        path = folder / f"comparison_{comparison.rfq_id}.{str(report_format).lower()}"
        renderers[report_format](tables, path)
        paths.append(path)
    return paths


def _yes_no(value: bool | None) -> str | None:
    return None if value is None else ("Yes" if value else "No")


def _notes(row: ComparisonRow) -> str | None:
    issues = [f"{i.flag}: {i.detail}" for i in row.reasons + row.warnings]
    return "; ".join(issues) or None


def _unit_price(row: ComparisonRow, index: int) -> float | None:
    return row.item_unit_prices[index] if index < len(row.item_unit_prices) else None


def _fmt_number(value: float | None) -> str:
    return "?" if value is None else f"{value:g}"
