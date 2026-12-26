"""A report as a CSV, Excel or PDF file. Cells are text, and never formulas."""

import io
from xml.sax.saxutils import escape

from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Flowable, Paragraph, SimpleDocTemplate, Spacer
from reportlab.platypus import Table as PdfTable

from app.importexport.csv_io import safe_cell, write_csv
from app.reports.schemas import ReportOut

TYPES = {
    "csv": "text/csv; charset=utf-8",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "pdf": "application/pdf",
}


def _about(report: ReportOut) -> list[str]:
    filters = ", ".join(f"{k} {v}" for k, v in report.filters.items()) or "none"
    lines = [
        *report.summary,
        f"Filters: {filters}.",
        f"Made {report.generated_at:%Y-%m-%d %H:%M} UTC by {report.generated_by}.",
    ]
    if report.truncated:
        lines.append(f"Only the first {report.total} rows are included. Narrow the filters.")
    return lines


def _csv(report: ReportOut) -> bytes:
    rows: list[list[object]] = [[*report.columns]]
    rows += [[*r] for r in report.rows]
    if report.truncated:
        rows.append([report.summary[0]])
    return write_csv(rows)


def _xlsx(report: ReportOut) -> bytes:
    book = Workbook()
    sheet = book.worksheets[0]
    sheet.title = "Report"

    def clean(value: str) -> str:
        return safe_cell(ILLEGAL_CHARACTERS_RE.sub("", value))

    for row in [report.columns, *report.rows]:
        sheet.append([clean(v) for v in row])
    about = book.create_sheet("About")
    for line in [report.title, *_about(report)]:
        about.append([clean(line)])
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def _drawable(value: str) -> bool:
    """The built-in PDF fonts hold Western European letters only."""
    try:
        value.encode("cp1252")
    except UnicodeEncodeError:
        return False
    return True


def _pdf(report: ReportOut) -> bytes:
    styles = getSampleStyleSheet()
    cell = styles["BodyText"].clone("cell", fontSize=7, leading=9)

    everything = [*_about(report), *(v for row in report.rows for v in row)]
    unreadable = not all(_drawable(v) for v in everything)

    def text(value: str, style=cell) -> Paragraph:
        shown = value.encode("cp1252", "replace").decode("cp1252")
        return Paragraph(escape(shown), style)

    out = io.BytesIO()
    subject = "cannot-show: some characters" if unreadable else report.title
    page = SimpleDocTemplate(out, pagesize=landscape(A4), title=report.title, subject=subject)
    story: list[Flowable] = [text(report.title, styles["Title"])]
    story += [text(line, styles["BodyText"]) for line in _about(report)]
    if unreadable:
        note = "Some characters cannot be shown in a PDF and appear as ?. CSV and Excel keep them."
        story.append(text(note, styles["BodyText"]))
    story.append(Spacer(1, 12))
    if report.rows:
        table = PdfTable(
            [[text(v) for v in row] for row in [report.columns, *report.rows]], repeatRows=1
        )
        table.setStyle(
            [
                ("GRID", (0, 0), (-1, -1), 0.25, colors.grey),
                ("BACKGROUND", (0, 0), (-1, 0), colors.lightgrey),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ]
        )
        story.append(table)
    page.build(story)
    return out.getvalue()


RENDER = {"csv": _csv, "xlsx": _xlsx, "pdf": _pdf}
