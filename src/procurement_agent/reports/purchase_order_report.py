"""Purchase order documents: the same PO tables rendered in each configured format."""

import tempfile
from collections.abc import Sequence
from pathlib import Path

from procurement_agent.models.comparison import ReportFormat
from procurement_agent.models.purchase_order import PurchaseOrder
from procurement_agent.reports.common import ReportTables, Table, write_report


def build_po_tables(po: PurchaseOrder) -> ReportTables:
    header = Table(
        title="Order",
        header=["Field", "Value"],
        rows=[
            ["PO number", po.po_number],
            ["Supplier", f"{po.supplier_name} ({po.supplier_id})"],
            ["Supplier email", po.supplier_email],
            ["Quote", po.quote_id],
            ["Currency", po.currency],
            ["Incoterm", po.incoterm],
            ["Deliver to", po.delivery_site],
            ["Required by", po.required_by],
            ["Lead time (days)", po.lead_time_days],
            ["Payment terms", po.payment_terms],
            ["Cost center", po.cost_center],
        ],
    )
    lines = Table(
        title="Lines",
        header=["#", "Description", "Quantity", "Unit", "Unit price", "Line total"],
        rows=[
            [
                line.rfq_item,
                line.description,
                line.quantity,
                line.unit and str(line.unit),
                line.unit_price,
                line.line_total,
            ]
            for line in po.lines
        ],
    )
    totals = Table(
        title="Totals",
        header=["Concept", "Amount"],
        rows=[["Subtotal", po.subtotal]]
        + [[f"{cost.kind.title()}: {cost.description}", cost.amount] for cost in po.extra_costs]
        + [[f"Total ({po.currency})", po.total]],
    )
    tables = [header, lines, totals]
    if po.warnings:
        tables.append(
            Table(
                title="Warnings (quote was not comparable)",
                header=["Flag", "Detail"],
                rows=[[str(w.flag), w.detail] for w in po.warnings],
            )
        )
    return ReportTables(
        title=f"Purchase order {po.po_number}", summary_text=po.message_body, tables=tables
    )


def write_purchase_order_documents(
    po: PurchaseOrder, formats: Sequence[ReportFormat], folder: Path
) -> list[Path]:
    return write_report(build_po_tables(po), formats, folder, po.po_number)


DRAFT_MARK = "DRAFT - NOT VALID"


def render_purchase_order_draft(
    po: PurchaseOrder, report_format: ReportFormat
) -> tuple[bytes, str]:
    """The current PO as a draft document for review before approval: generated on demand (never
    stored next to the official documents), watermarked and titled as not valid."""
    tables = build_po_tables(po)
    tables.title = f"DRAFT - {tables.title} (not valid as a purchase order until approved)"
    tables.watermark = DRAFT_MARK
    stem = f"{po.po_number}-DRAFT"
    with tempfile.TemporaryDirectory() as folder:
        [path] = write_report(tables, [report_format], Path(folder), stem)
        return path.read_bytes(), path.name
