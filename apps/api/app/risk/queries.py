"""What the screens read. Every query starts from `visible`, so scope applies."""

from datetime import UTC, datetime
from statistics import median

from sqlalchemy import ColumnElement, exists, func, or_, select
from sqlalchemy.dialects.postgresql import distinct_on

from app.identity.deps import Context
from app.identity.models import Project
from app.pagination import Page, PageParams, paginate
from app.risk import service
from app.risk.models import RiskAssessment
from app.risk.schemas import AssessmentOut, RecordOut, RiskOut, RiskRowOut, StepOut
from app.risk.timeline import expected
from app.shipments import repository as repo
from app.shipments import status
from app.shipments.models import Shipment
from app.tracking.models import ShipmentEvent


def current(shipment: Shipment) -> RiskOut | None:
    if shipment.risk_level is None or shipment.risk is None:
        return None
    window = shipment.risk["window"] or (None, None)
    return RiskOut(
        level=shipment.risk_level,
        score=shipment.risk_score,
        confidence=shipment.risk["confidence"],
        checked_at=shipment.risk_checked_at,
        factors=shipment.risk["factors"],
        window_from=window[0],
        window_to=window[1],
        basis=shipment.risk["basis"],
    )


def timeline(context: Context, shipment: Shipment) -> list[StepOut]:
    if shipment.status == "draft":
        return []
    steps = expected(
        shipment.planned_pickup,
        service.transit_days(context.db, shipment),
        service.events_seen(context.db, shipment.id),
    )
    today = repo.today()
    result = []
    for step in steps:
        # Nothing is still expected of a shipment that is over.
        if step.met_at is None and shipment.status in status.FINAL:
            continue
        state = "done" if step.met_at else "missed" if today > step.due else "due"
        result.append(StepOut(code=step.code, due=step.due, met_at=step.met_at, state=state))
    return result


def assessments(context: Context, shipment: Shipment) -> list[AssessmentOut]:
    rows = context.db.scalars(
        select(RiskAssessment)
        .where(RiskAssessment.shipment_id == shipment.id)
        .order_by(RiskAssessment.assessed_at.desc())
    )
    found = []
    for row in rows:
        values = {name: getattr(row, name) for name in AssessmentOut.model_fields}
        # A carrier's figures belong to the project they were counted in.
        if row.basis.get("project_id") != str(shipment.project_id):
            values["factors"] = [f for f in row.factors if f["code"] != "carrier_record"]
        found.append(AssessmentOut(**values))
    return found


def risk_list(
    context: Context, level: str | None, stale: bool | None, params: PageParams
) -> Page[RiskRowOut]:
    on = repo.today()
    conditions: list[ColumnElement[bool]] = [or_(repo.at_risk(on), Shipment.risk_stale)]
    if level:
        conditions.append(Shipment.risk_level == level)
    if stale is not None:
        conditions.append(Shipment.risk_stale.is_(stale))
    statement = (
        repo.visible(context)
        .join(Project, Project.id == Shipment.project_id)
        .add_columns(Project.name, repo.delayed(on), repo.at_risk(on))
        .where(*conditions)
        .order_by(Shipment.risk_score.desc().nulls_last(), Shipment.reference)
    )
    rows, total = paginate(context.db, statement, params)
    latest = {
        event.shipment_id: event
        for event in context.db.scalars(
            select(ShipmentEvent)
            .where(ShipmentEvent.shipment_id.in_([row[0].id for row in rows]))
            .ext(distinct_on(ShipmentEvent.shipment_id))
            .order_by(ShipmentEvent.shipment_id, ShipmentEvent.event_time.desc())
        )
    }
    items = []
    for shipment, project_name, is_delayed, is_at_risk in rows:
        factors = shipment.risk["factors"]
        main = max(factors, key=lambda f: f["points"], default=None)
        event = latest.get(shipment.id)
        items.append(
            RiskRowOut(
                id=shipment.id,
                reference=shipment.reference,
                project_name=project_name,
                status=shipment.status,
                level=shipment.risk_level,
                score=shipment.risk_score,
                confidence=shipment.risk["confidence"],
                stale=shipment.risk_stale,
                is_delayed=is_delayed,
                is_at_risk=is_at_risk,
                main_reason=main["text"] if main else "",
                last_event_at=event.event_time if event else None,
                last_event_source=event.source if event else None,
                estimated_delivery=shipment.estimated_delivery,
            )
        )
    return Page(items=items, total=total, page=params.page, page_size=params.page_size)


def record(context: Context) -> RecordOut:
    """How finished shipments' warnings compare with what happened.

    Seeded history was delivered before anything watched it, so it is left out. A warning
    counts only if it was made by the due date.
    """
    first_warning = (
        select(func.min(RiskAssessment.assessed_at))
        .where(
            RiskAssessment.shipment_id == Shipment.id,
            RiskAssessment.level.in_(("medium", "high")),
        )
        .scalar_subquery()
    )
    watched = exists().where(
        ShipmentEvent.shipment_id == Shipment.id,
        ShipmentEvent.code == "delivered",
        ShipmentEvent.source != "seed",
    )
    rows = context.db.execute(
        repo.visible(context)
        # Delivered before risk checks existed means nothing was watching.
        .where(repo.MEASURABLE, watched, Shipment.risk_checked_at.is_not(None))
        .with_only_columns(
            func.coalesce(Shipment.estimate_at_pickup, Shipment.estimated_delivery),
            Shipment.actual_delivery,
            first_warning,
        )
    ).all()
    warned = warned_late = late = 0
    notice: list[int] = []
    for due, actual, first in rows:
        was_warned = first is not None and _date(first) <= due
        was_late = actual is not None and actual > due
        warned += was_warned
        late += was_late
        if was_warned and was_late:
            warned_late += 1
            notice.append((due - _date(first)).days)
    return RecordOut(
        warned=warned,
        warned_late=warned_late,
        late=late,
        late_unwarned=late - warned_late,
        median_notice_days=round(median(notice)) if notice else None,
    )


def _date(moment: datetime):
    return moment.astimezone(UTC).date()
