"""Comparison report: one format-neutral set of tables, rendered once per configured format.

Every renderer receives the same `ReportTables`, so XLSX, DOCX and PDF show identical content.
"""

from pathlib import Path

from procurement_agent.config import BuyerConfig
from procurement_agent.models.comparison import Comparison, ComparisonRow
from procurement_agent.models.rfq import Case
from procurement_agent.reports.common import ReportTables, Table, write_report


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
            "Vs past purchases",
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
                history_note(r, comparison),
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
        tables=[summary, item_prices, rfq_table],
    )


def write_comparison_reports(
    comparison: Comparison, case: Case, config: BuyerConfig, folder: Path
) -> list[Path]:
    """One file per format in `config.comparison_formats`, in the configured order."""
    tables = build_report_tables(comparison, case)
    stem = f"comparison_{comparison.rfq_id}"
    return write_report(tables, config.comparison_formats, folder, stem)


def _yes_no(value: bool | None) -> str | None:
    return None if value is None else ("Yes" if value else "No")


def _notes(row: ComparisonRow) -> str | None:
    issues = [f"{i.flag}: {i.detail}" for i in row.reasons + row.warnings]
    return "; ".join(issues) or None


def _unit_price(row: ComparisonRow, index: int) -> float | None:
    return row.item_unit_prices[index] if index < len(row.item_unit_prices) else None


def _fmt_number(value: float | None) -> str:
    return "?" if value is None else f"{value:g}"


def history_note(row: ComparisonRow, comparison: Comparison) -> str | None:
    """Per item: this quote vs the median and the last of similar past purchases (Phase 20)."""
    notes = []
    for item in row.history:
        base = next((b for b in comparison.history if b["item"] == item["item"]), None)
        if not base or not base["n"] or item["vs_median_pct"] is None:
            continue
        prefix = f"Item {item['item']}: " if len(comparison.history) > 1 else ""
        notes.append(
            f"{prefix}{item['vs_median_pct']:+.1f}% vs median "
            f"{base['median']:,.2f} {base['currency']}; {item['vs_last_pct']:+.1f}% vs "
            f"last ({base['last_date']}, {base['n']} past)"
        )
    return "; ".join(notes) or None
