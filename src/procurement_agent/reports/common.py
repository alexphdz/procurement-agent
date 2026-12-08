"""Format-neutral report tables and the renderer registry, shared by every report
(comparison, purchase order). Every renderer receives the same tables, so all formats match."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

from procurement_agent.models.comparison import ReportFormat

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
    tables: list[Table]
    watermark: str | None = None  # e.g. "DRAFT - NOT VALID": drawn across every PDF page


def format_cell(value: Any, empty: str = "—") -> str:
    """Text form of a cell for DOCX/PDF (XLSX keeps native numbers and dates)."""
    if value is None:
        return empty
    if isinstance(value, float):
        return f"{value:,.2f}"
    if isinstance(value, date):
        return value.isoformat()
    return str(value)


def write_report(
    report: ReportTables, formats: Sequence[ReportFormat], folder: Path, stem: str
) -> list[Path]:
    """One file `<stem>.<ext>` per format, in the given order."""
    from procurement_agent.reports import docx, pdf, xlsx

    renderers: dict[ReportFormat, Callable[[ReportTables, Path], None]] = {
        ReportFormat.XLSX: xlsx.render,
        ReportFormat.DOCX: docx.render,
        ReportFormat.PDF: pdf.render,
    }
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    paths = []
    for report_format in formats:
        path = folder / f"{stem}.{str(report_format).lower()}"
        renderers[ReportFormat(report_format)](report, path)
        paths.append(path)
    return paths
