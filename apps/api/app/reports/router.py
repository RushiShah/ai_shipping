from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Response
from sqlalchemy import select

from app.audit import service as audit
from app.errors import AppError
from app.identity.deps import Context, current_context, require
from app.identity.models import User
from app.pagination import Page, PageParams, page_params, paginate
from app.reports import files
from app.reports.builders import REPORTS
from app.reports.models import ReportRun
from app.reports.schemas import Filters, Format, Kind, ReportOut, RunOut

router = APIRouter(prefix="/reports", tags=["reports"])

# A PDF of many thousands of rows would hold a request for minutes.
MAX_PDF_ROWS = 2000


def _build(context: Context, kind: str, filters: Filters) -> ReportOut:
    report = REPORTS[kind]
    if report.permission not in context.permissions:
        raise AppError(403, "forbidden", "You do not have permission to see this report")
    given = filters.model_dump(exclude_none=True, mode="json")
    if unusable := sorted(set(given) - report.filters):
        raise AppError(
            422, "validation_error", f"This report cannot be filtered by {', '.join(unusable)}"
        )
    table = report.build(context, filters)
    if table.truncated:  # first, because the totals below it cover only these rows
        table.summary.insert(
            0,
            f"Only the first {len(table.rows)} rows are included, and the figures cover only "
            "those. Narrow the filters.",
        )
    return ReportOut(
        kind=kind,
        title=report.title,
        columns=table.columns,
        rows=table.rows,
        total=len(table.rows),
        truncated=table.truncated,
        summary=table.summary,
        filters={k: str(v) for k, v in given.items()},
        generated_at=datetime.now(UTC),
        generated_by=context.user.full_name,
    )


@router.get("/history")
def history(
    context: Context = Depends(current_context), params: PageParams = Depends(page_params)
) -> Page[RunOut]:
    statement = (
        select(ReportRun, User.full_name)
        .join(User, User.id == ReportRun.user_id)
        .where(ReportRun.organization_id == context.org_id)
        .order_by(ReportRun.created_at.desc(), ReportRun.id)
    )
    if "audit:view" not in context.permissions:  # otherwise only your own
        statement = statement.where(ReportRun.user_id == context.user.id)
    rows, total = paginate(context.db, statement, params)
    return Page(
        items=[
            RunOut(
                id=run.id,
                kind=run.kind,
                format=run.format,
                filters=run.filters,
                row_count=run.row_count,
                created_at=run.created_at,
                by=name,
            )
            for run, name in rows
        ],
        total=total,
        page=params.page,
        page_size=params.page_size,
    )


@router.get("/{kind}")
def view_report(
    kind: Kind, filters: Filters = Depends(), context: Context = Depends(current_context)
) -> ReportOut:
    return _build(context, kind, filters)


@router.get("/{kind}/file", response_class=Response)
def report_file(
    kind: Kind,
    format: Format = "csv",
    filters: Filters = Depends(),
    context: Context = Depends(require("reports:export")),
) -> Response:
    report = _build(context, kind, filters)
    if format == "pdf" and report.total > MAX_PDF_ROWS:
        raise AppError(
            422, "too_many_rows", f"A PDF holds {MAX_PDF_ROWS} rows. Use CSV or Excel instead"
        )
    content = files.RENDER[format](report)
    run = ReportRun(
        organization_id=context.org_id,
        kind=kind,
        format=format,
        filters=report.filters,
        row_count=report.total,
        user_id=context.user.id,
    )
    context.db.add(run)
    context.db.flush()
    audit.log(context, "export_report", "report", run.id, after={"kind": kind, "format": format})
    context.db.commit()
    name = f"{kind}-{report.generated_at:%Y%m%d-%H%M}.{format}"
    return Response(
        content,
        media_type=files.TYPES[format],
        headers={"content-disposition": f'attachment; filename="{name}"'},
    )
