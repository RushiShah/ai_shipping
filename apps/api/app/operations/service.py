"""Exception cases: opening, working and closing them, with a full history."""

import json
from datetime import UTC, datetime
from hashlib import sha256
from uuid import UUID

from sqlalchemy import Select, and_, or_, select

from app.audit import service as audit
from app.documents import service as documents
from app.documents import sets
from app.documents.models import DocumentSet
from app.errors import AppError
from app.identity.deps import Context
from app.identity.models import Membership, User
from app.operations import detection
from app.operations.models import ExceptionEvent, ShipmentException
from app.operations.schemas import (
    CaseDetail,
    CaseEventOut,
    CaseIn,
    CaseOut,
    CaseUpdateIn,
    InvestigationOut,
    Recommendation,
    Ref,
)
from app.pagination import Page, PageParams, paginate
from app.shipments import repository as repo
from app.shipments import service as shipments
from app.shipments.models import Shipment

CLOSED = ("resolved", "dismissed")


def visible(context: Context) -> Select:
    statement = select(ShipmentException).where(ShipmentException.organization_id == context.org_id)
    if context.project_ids is not None:
        statement = statement.where(ShipmentException.project_id.in_(context.project_ids))
    if "invoices:view" not in context.permissions:
        statement = statement.where(ShipmentException.invoice_document_id.is_(None))
    return statement


def load(context: Context, case_id: UUID, *, lock: bool = False) -> ShipmentException:
    statement = visible(context).where(ShipmentException.id == case_id)
    if lock:
        statement = statement.with_for_update().execution_options(populate_existing=True)
    case = context.db.scalar(statement)
    if case is None:
        raise AppError(404, "not_found", "Exception not found")
    return case


def note(context: Context, case: ShipmentException, kind: str, text: str) -> None:
    context.db.add(
        ExceptionEvent(
            organization_id=context.org_id,
            exception_id=case.id,
            kind=kind,
            text=text[:2000],
            user_id=context.user.id,
        )
    )


def _names(context: Context, ids) -> dict[UUID, str]:
    wanted = [i for i in ids if i]
    return dict(
        context.db.execute(select(User.id, User.full_name).where(User.id.in_(wanted))).all()
    )


def _out(context: Context, cases: list[ShipmentException]) -> list[CaseOut]:
    owners = _names(context, (c.owner_id for c in cases))
    references = dict(
        context.db.execute(
            select(Shipment.id, Shipment.reference).where(
                Shipment.id.in_([c.shipment_id for c in cases if c.shipment_id])
            )
        ).all()
    )
    now = datetime.now(UTC)
    return [
        CaseOut(
            id=c.id,
            category=c.category,
            severity=c.severity,
            status=c.status,
            title=c.title,
            owner_name=owners.get(c.owner_id) if c.owner_id else None,
            due_at=c.due_at,
            overdue=c.status not in CLOSED and c.due_at < now,
            source=c.source,
            opened_at=c.opened_at,
            shipment=Ref(id=c.shipment_id, reference=references[c.shipment_id])
            if c.shipment_id
            else None,
            invoice_document_id=c.invoice_document_id,
            document_set_id=c.document_set_id,
        )
        for c in cases
    ]


def listing(
    context: Context,
    status: str | None,
    severity: str | None,
    category: str | None,
    mine: bool,
    params: PageParams,
) -> Page[CaseOut]:
    statement = visible(context)
    if status:
        statement = statement.where(ShipmentException.status == status)
    if severity:
        statement = statement.where(ShipmentException.severity == severity)
    if category:
        statement = statement.where(ShipmentException.category == category)
    if mine:
        statement = statement.where(ShipmentException.owner_id == context.user.id)
    statement = statement.order_by(
        ShipmentException.resolved_at.is_not(None),
        ShipmentException.due_at,
        ShipmentException.id,
    )
    rows, total = paginate(context.db, statement, params)
    return Page(
        items=_out(context, [case for (case,) in rows]),
        total=total,
        page=params.page,
        page_size=params.page_size,
    )


def detail(context: Context, case_id: UUID) -> CaseDetail:
    context.db.flush()
    case = load(context, case_id)
    events = context.db.scalars(
        select(ExceptionEvent)
        .where(ExceptionEvent.exception_id == case.id)
        .order_by(ExceptionEvent.at)
    ).all()
    names = _names(context, (e.user_id for e in events))
    hours = None
    if case.resolved_at:
        hours = round((case.resolved_at - case.opened_at).total_seconds() / 3600, 1)
    return CaseDetail(
        **_out(context, [case])[0].model_dump(),
        detail=case.detail,
        owner_id=case.owner_id,
        resolution=case.resolution,
        resolved_at=case.resolved_at,
        hours_to_resolve=hours,
        version=case.version,
        history=[
            CaseEventOut(
                kind=e.kind,
                text=e.text,
                by=names.get(e.user_id) if e.user_id else "System",
                at=e.at,
            )
            for e in events
        ],
    )


def _finish(context: Context, case_id: UUID) -> CaseDetail:
    out = detail(context, case_id)
    context.db.commit()
    return out


def create(context: Context, body: CaseIn) -> CaseDetail:
    project_id = None
    if body.shipment_id:
        project_id = shipments.load(context, body.shipment_id).project_id
    elif context.project_ids is not None:
        raise AppError(403, "forbidden", "Choose a shipment from your projects")
    case = ShipmentException(
        organization_id=context.org_id,
        project_id=project_id,
        source="manual",
        due_at=detection.due_at(body.severity, datetime.now(UTC)),
        **body.model_dump(),
    )
    context.db.add(case)
    context.db.flush()
    note(context, case, "created", "Opened by hand")
    audit.log(context, "create", "exception", case.id)
    return _finish(context, case.id)


def _nothing_newer(context: Context, case: ShipmentException) -> None:
    """One open case for one detected problem: an old one is not reopened beside a new one."""
    if case.dedupe_key is None:
        return
    same = ShipmentException.dedupe_key == case.dedupe_key
    if case.category == "document_mismatch":  # its key changes with what disagrees
        same = and_(
            ShipmentException.category == case.category,
            ShipmentException.document_set_id == case.document_set_id,
        )
    other = context.db.scalar(
        select(ShipmentException.id).where(
            ShipmentException.organization_id == context.org_id,
            same,
            ShipmentException.resolved_at.is_(None),
            ShipmentException.id != case.id,
        )
    )
    if other:
        raise AppError(409, "already_open", "A newer case for this problem is already open")


def update(context: Context, case_id: UUID, body: CaseUpdateIn) -> CaseDetail:
    case = load(context, case_id, lock=True)
    if case.version != body.version:
        raise AppError(
            409, "version_conflict", "This case changed since you opened it. Reload and try again"
        )
    changes = body.model_dump(exclude_unset=True, exclude={"version"})
    if "owner_id" in changes and changes["owner_id"] != case.owner_id:
        owner = changes["owner_id"]
        if owner is not None:
            member = context.db.scalar(
                select(Membership.id).where(
                    Membership.organization_id == context.org_id,
                    Membership.user_id == owner,
                    Membership.is_active,
                )
            )
            if member is None:
                raise AppError(404, "not_found", "That person is not a member here")
        case.owner_id = owner
        named = _names(context, [owner]).get(owner) if owner else None
        note(context, case, "owner", f"Assigned to {named}" if named else "Unassigned")
    if changes.get("severity") and changes["severity"] != case.severity:
        note(context, case, "severity", f"Severity {case.severity} → {changes['severity']}")
        case.severity = changes["severity"]
    if changes.get("due_at"):
        case.due_at = changes["due_at"]
        note(context, case, "due", f"Due {case.due_at:%d %b %Y %H:%M}")
    if changes.get("resolution") is not None:
        case.resolution = changes["resolution"]
    if changes.get("status") and changes["status"] != case.status:
        target = changes["status"]
        if target in CLOSED:
            if not case.resolution:
                raise AppError(422, "resolution_required", "Say how it was resolved")
            case.resolved_at = datetime.now(UTC)
        else:
            _nothing_newer(context, case)
            case.resolved_at = None
        note(
            context,
            case,
            "status",
            f"Status {case.status} → {target}"
            + (f": {case.resolution}" if target in CLOSED else ""),
        )
        case.status = target
    case.version += 1
    audit.log(context, "update", "exception", case.id)
    return _finish(context, case.id)


def comment(context: Context, case_id: UUID, text: str) -> CaseDetail:
    case = load(context, case_id, lock=True)
    note(context, case, "comment", text)
    audit.log(context, "comment", "exception", case.id)
    return _finish(context, case.id)


def detect_now(context: Context) -> int:
    """Run detection for the whole organization, documents included."""
    if context.project_ids is not None:
        raise AppError(403, "forbidden", "Detection needs access to all projects")
    opened = detection.detect(context.db, context.org_id)
    linked = context.db.scalars(
        documents.visible_sets(context).where(DocumentSet.shipment_id.is_not(None))
    ).all()
    earlier = context.db.scalars(
        visible(context).where(ShipmentException.category == "document_mismatch")
    ).all()
    still_open = {c.document_set_id for c in earlier if c.resolved_at is None}
    seen = {c.dedupe_key for c in earlier}
    for found in linked:
        if found.id in still_open:
            continue
        differences = sets.out(context, found).differences
        if not differences:
            continue
        # The key names what disagrees: a closed case stays closed until that changes.
        said = json.dumps([d.model_dump(mode="json") for d in differences], sort_keys=True)
        key = f"document_mismatch:{found.id}:{sha256(said.encode()).hexdigest()[:16]}"
        if key in seen:
            continue
        case = ShipmentException(
            organization_id=context.org_id,
            category="document_mismatch",
            severity="medium",
            title="Documents disagree with each other or with the shipment",
            due_at=detection.due_at("medium", datetime.now(UTC)),
            source="detection",
            dedupe_key=key,
            document_set_id=found.id,
            shipment_id=found.shipment_id,
            project_id=found.project_id,
        )
        context.db.add(case)
        context.db.flush()
        note(context, case, "created", "Opened by detection")
        opened += 1
    audit.log(context, "detect", "exception", None, after={"opened": opened})
    context.db.commit()
    return opened


def investigate(context: Context, case_id: UUID) -> InvestigationOut:
    """The evidence on record and what could be done. Recommendations follow fixed rules."""
    from app.assistant import tools  # the tools read cases, so they are imported here
    from app.operations.actions import ACTIONS

    case = load(context, case_id)
    evidence: list[tools.Statement] = []
    shipment = None
    if case.shipment_id and "shipments:view" in context.permissions:
        shipment = context.db.scalar(repo.visible(context).where(Shipment.id == case.shipment_id))
        if shipment is not None:
            found = tools.shipment_status(
                context, tools.ReferenceArgs(reference=shipment.reference)
            )
            evidence += found.statements
    if case.invoice_document_id:
        link = tools.Link("invoice", str(case.invoice_document_id), "the invoice")
        evidence.append(tools.say("fact", case.title, link))
    if not evidence:
        evidence.append(tools.say("missing", "No records are linked to this case."))

    wanted: list[tuple[str, str, UUID]] = []
    if shipment is not None:
        if case.category in ("delivery_delay", "customs_hold", "failed_delivery", "damaged"):
            wanted.append(("notify_customer", "The customer should hear it first", shipment.id))
        if shipment.carrier_id and case.category in (
            "no_movement", "carrier_failure", "lost", "damaged", "failed_delivery",
        ):  # fmt: skip
            wanted.append(
                ("carrier_support_case", "Only the carrier can say where it is", shipment.id)
            )
        if shipment.status in ("ready_for_dispatch", "booked", "pickup_scheduled") and (
            case.category in ("delivery_delay", "missed_pickup", "carrier_failure")
        ):
            wanted.append(
                (
                    "reassign_carrier",
                    "It has not been collected, so it can still move",
                    shipment.id,
                )
            )
    if case.invoice_document_id:
        wanted.append(("prepare_dispute", "Put the findings in writing", case.invoice_document_id))
    if case.status not in (*CLOSED, "escalated") and (
        case.severity in ("high", "critical")
        or case.due_at < datetime.now(UTC)
        or case.category == "delivery_delay"
    ):
        wanted.append(("escalate_exception", "Its severity or age calls for attention", case.id))

    recommendations = [
        Recommendation(action=name, label=ACTIONS[name].label, reason=reason, subject_id=subject)
        for name, reason, subject in wanted
    ]
    return InvestigationOut(
        summary=f"{case.title}. Severity {case.severity}, {case.status.replace('_', ' ')}.",
        evidence=[vars(s) | {"links": [vars(link) for link in s.links]} for s in evidence],
        recommendations=recommendations,
        generated_by="Fixed rules over the linked records (no language model)",
    )


def open_cases(context: Context):
    """Unresolved cases the caller may see, most urgent first."""
    return (
        visible(context)
        .where(or_(ShipmentException.resolved_at.is_(None)))
        .order_by(ShipmentException.due_at, ShipmentException.id)
    )
