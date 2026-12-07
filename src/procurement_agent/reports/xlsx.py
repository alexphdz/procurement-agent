"""XLSX renderer (openpyxl): one sheet per table, numbers and dates kept native."""

from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Font

from procurement_agent.reports.comparison_report import ReportTables, Table

MAX_WIDTH = 50


def render(tables: ReportTables, path: Path) -> None:
    book = Workbook()
    book.remove(book.active)
    first = True
    for table in (tables.summary, tables.item_prices, tables.rfq):
        sheet = book.create_sheet(table.title)
        if first:  # title and summary sentence above the ranked table
            sheet.append([tables.title])
            sheet["A1"].font = Font(bold=True, size=13)
            sheet.append([tables.summary_text])
            sheet.append([])
            first = False
        _write_table(sheet, table)
    book.save(path)


def _write_table(sheet, table: Table) -> None:
    sheet.append(table.header)
    header_row = sheet.max_row
    for cell in sheet[header_row]:
        cell.font = Font(bold=True)
    for row in table.rows:
        sheet.append(row)
    for column in sheet.iter_cols(min_row=header_row):
        width = (
            max(len(str(c.value)) for c in column if c.value is not None)
            if any(c.value is not None for c in column)
            else 8
        )
        sheet.column_dimensions[column[0].column_letter].width = min(MAX_WIDTH, width + 2)
    for row in sheet.iter_rows(min_row=header_row + 1):
        for cell in row:
            if isinstance(cell.value, float):
                cell.number_format = "#,##0.00"
