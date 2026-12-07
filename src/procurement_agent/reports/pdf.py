"""PDF renderer (fpdf2, core fonts). Core fonts are latin-1 only: text is sanitized so it never
crashes (Spanish accents kept, symbols like → ≤ — replaced by ASCII)."""

from pathlib import Path

from fpdf import FPDF

from procurement_agent.reports.comparison_report import ReportTables, Table, format_cell

REPLACEMENTS = {
    "→": "->",
    "←": "<-",
    "≤": "<=",
    "≥": ">=",
    "—": "-",
    "–": "-",
    "…": "...",
    "“": '"',
    "”": '"',
    "‘": "'",
    "’": "'",
    "•": "-",
    "✓": "v",
    "✗": "x",
    "€": "EUR",
}
MAX_CELL_CHARS = 120


def sanitize(text: str) -> str:
    for char, replacement in REPLACEMENTS.items():
        text = text.replace(char, replacement)
    return text.encode("latin-1", errors="replace").decode("latin-1")


def render(tables: ReportTables, path: Path) -> None:
    pdf = FPDF(orientation="L", format="A4")
    pdf.set_auto_page_break(auto=True, margin=12)
    pdf.add_page()
    pdf.set_font("Helvetica", "B", 14)
    pdf.multi_cell(0, 8, sanitize(tables.title), new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", size=10)
    pdf.multi_cell(0, 6, sanitize(tables.summary_text), new_x="LMARGIN", new_y="NEXT")
    for table in (tables.summary, tables.item_prices, tables.rfq):
        _table(pdf, table)
    pdf.output(str(path))


def _table(pdf: FPDF, table: Table) -> None:
    pdf.ln(4)
    pdf.set_font("Helvetica", "B", 11)
    pdf.cell(0, 7, sanitize(table.title), new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", size=7)
    with pdf.table(text_align="LEFT", line_height=4) as grid:
        header = grid.row()
        for text in table.header:
            header.cell(sanitize(text))
        for row in table.rows:
            line = grid.row()
            for value in row:
                text = sanitize(format_cell(value, empty="-"))
                line.cell(text[:MAX_CELL_CHARS])
