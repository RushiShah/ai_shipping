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


def _pdf(report: ReportOut) -> bytes:
    styles = getSampleStyleSheet()
    cell = styles["BodyText"].clone("cell", fontSize=7, leading=9)

    def text(value: str, style=cell) -> Paragraph:
        return Paragraph(escape(value), style)

    out = io.BytesIO()
    page = SimpleDocTemplate(out, pagesize=landscape(A4), title=report.title)
    story: list[Flowable] = [text(report.title, styles["Title"])]
    story += [text(line, styles["BodyText"]) for line in _about(report)]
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
