"""DOCX renderer (python-docx): title, summary sentence, one heading + table per table."""

from pathlib import Path

from docx import Document
from docx.enum.section import WD_ORIENT
from docx.shared import Pt

from procurement_agent.reports.comparison_report import ReportTables, format_cell


def render(tables: ReportTables, path: Path) -> None:
    document = Document()
    section = document.sections[0]
    section.orientation = WD_ORIENT.LANDSCAPE
    section.page_width, section.page_height = section.page_height, section.page_width
    document.add_heading(tables.title, level=1)
    document.add_paragraph(tables.summary_text)
    for table in (tables.summary, tables.item_prices, tables.rfq):
        document.add_heading(table.title, level=2)
        grid = document.add_table(rows=1, cols=len(table.header))
        grid.style = "Table Grid"
        for cell, text in zip(grid.rows[0].cells, table.header, strict=True):
            cell.text = text
            cell.paragraphs[0].runs[0].font.bold = True
        for row in table.rows:
            for cell, value in zip(grid.add_row().cells, row, strict=True):
                cell.text = format_cell(value)
        for row in grid.rows:
            for cell in row.cells:
                for run in cell.paragraphs[0].runs:
                    run.font.size = Pt(8)
    document.save(path)
