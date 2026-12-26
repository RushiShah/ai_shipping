from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import Select, delete, select
from sqlalchemy.exc import IntegrityError

from app.audit import service as audit
from app.carriers.models import Carrier, CarrierService
from app.errors import AppError
from app.identity.deps import Context
from app.identity.models import Organization, Project, User
from app.operations import scope as operations
from app.pricing import service as pricing
from app.risk import queries as risk_queries
from app.risk import service as risk
from app.shipments import repository as repo
from app.shipments import status
from app.shipments.models import (
    Shipment,
    ShipmentAddress,
    ShipmentCost,
    ShipmentEstimate,
    ShipmentItem,
    ShipmentNote,
    ShipmentPackage,
    ShipmentParty,
    StatusHistory,
)
from app.shipments.schemas import (
    AddressIn,
    CostIn,
    CostsIn,
    EstimateOut,
    EventOut,
    HistoryOut,
    ItemIn,
    NoteOut,
    PackageIn,
    PartyIn,
    ShipmentDetail,
    ShipmentIn,
    ShipmentOut,
    ShipmentUpdateIn,
    StatusChangeIn,
)
from app.tracking import service as tracking
from app.tracking.models import ShipmentEvent
from app.tracking.schemas import EventIn

CHILDREN: dict[str, Any] = {
    "parties": ShipmentParty,
    "addresses": ShipmentAddress,
    "items": ShipmentItem,
    "packages": ShipmentPackage,
}


def list_query(context: Context, filters: repo.ShipmentFilters) -> Select:
    on = repo.today()
    statement = (
        repo.visible(context)
        .join(Project, Project.id == Shipment.project_id)
        .outerjoin(Carrier, Carrier.id == Shipment.carrier_id)
        .add_columns(
            Project.name,
            Carrier.name,
            repo.delayed(on).label("is_delayed"),
            repo.at_risk(on).label("is_at_risk"),
        )
        .order_by(Shipment.created_at.desc(), Shipment.reference)
    )
    return repo.apply_filters(statement, filters, on)


def row_out(row) -> ShipmentOut:
    shipment, project_name, carrier_name, is_delayed, is_at_risk = row
    values = {
        name: getattr(shipment, name)
        for name in ShipmentOut.model_fields
        if hasattr(shipment, name)
    }
    return ShipmentOut(
        **values,
        project_name=project_name,
        carrier_name=carrier_name,
        is_delayed=is_delayed,
        is_at_risk=is_at_risk,
    )


def load(context: Context, shipment_id: UUID, *, lock: bool = False) -> Shipment:
    statement = repo.visible(context).where(Shipment.id == shipment_id)
    if lock:
        statement = statement.with_for_update().execution_options(populate_existing=True)
    shipment = context.db.scalar(statement)
    if shipment is None:
        raise AppError(404, "not_found", "Shipment not found")
    return shipment


def _rows(context: Context, model, shipment_id: UUID, *order):
    return context.db.scalars(
        select(model).where(model.shipment_id == shipment_id).order_by(*order)
    ).all()


def _price_fields(context: Context, shipment: Shipment, missing: str | None) -> dict:
    if "carriers:view" not in context.permissions:  # prices reveal the rates
        return {"price": None, "price_history": [], "price_missing": None}
    found = pricing.history(context.db, shipment.id)
    current = found[0] if found else None
    # A saved price that no longer describes the shipment is only history.
    if current and pricing.is_superseded(context.db, shipment.id):
        current = None
    waiting = pricing.awaiting_pickup(context.db, shipment)
    if waiting or current is None:
        now = pricing.missing_reason(context.db, shipment)
        if now and waiting:
            current = None
        missing = missing or now
    return {"price": current, "price_history": found, "price_missing": missing}


def detail(
    context: Context,
    shipment_id: UUID,
    warnings: list[str] | None = None,
    price_missing: str | None = None,
) -> ShipmentDetail:
    db = context.db
    db.flush()
    row = db.execute(
        list_query(context, repo.ShipmentFilters()).where(Shipment.id == shipment_id)
    ).one_or_none()
    if row is None:
        raise AppError(404, "not_found", "Shipment not found")
    shipment: Shipment = row[0]
    sid = shipment.id
    notes = db.execute(
        select(ShipmentNote, User.full_name)
        .outerjoin(User, User.id == ShipmentNote.author_id)
        .where(ShipmentNote.shipment_id == sid)
        .order_by(ShipmentNote.created_at)
    ).all()

    def children(model, schema, *order):
        return [
            schema(**{k: getattr(item, k) for k in schema.model_fields})
            for item in _rows(context, model, sid, *order)
        ]

    return ShipmentDetail(
        **row_out(row).model_dump(),
        carrier_service_id=shipment.carrier_service_id,
        carrier_service_name=db.scalar(
            select(CarrierService.name).where(CarrierService.id == shipment.carrier_service_id)
        ),
        declared_value=shipment.declared_value,
        declared_currency=shipment.declared_currency,
        parties=children(ShipmentParty, PartyIn, ShipmentParty.role),
        addresses=children(ShipmentAddress, AddressIn, ShipmentAddress.kind),
        items=children(ShipmentItem, ItemIn, ShipmentItem.description),
        packages=children(ShipmentPackage, PackageIn, ShipmentPackage.weight),
        notes=[
            NoteOut(id=n.id, author_name=name, body=n.body, created_at=n.created_at)
            for n, name in notes
        ],
        costs=children(ShipmentCost, CostIn, ShipmentCost.kind, ShipmentCost.currency),
        estimates=[
            EstimateOut.model_validate(e)
            for e in _rows(context, ShipmentEstimate, sid, ShipmentEstimate.set_at)
        ],
        events=[
            EventOut.model_validate(e)
            for e in _rows(
                context, ShipmentEvent, sid, ShipmentEvent.event_time, ShipmentEvent.received_at
            )
        ],
        history=[
            HistoryOut.model_validate(h)
            for h in _rows(context, StatusHistory, sid, StatusHistory.changed_at)
        ],
        allowed_transitions=sorted(status.TRANSITIONS[shipment.status]),
        warnings=warnings or [],
        risk=risk_queries.current(shipment),
        timeline=risk_queries.timeline(context, shipment),
        assessments=risk_queries.assessments(context, shipment),
        **_price_fields(context, shipment, price_missing),
    )


def _check_references(context: Context, shipment: Shipment) -> None:
    db = context.db
    project = db.scalar(
        select(Project).where(
            Project.organization_id == context.org_id, Project.id == shipment.project_id
        )
    )
    in_scope = context.project_ids is None or shipment.project_id in context.project_ids
    if project is None or not in_scope:
        raise AppError(404, "not_found", "Project not found")
    if (
        shipment.carrier_id
        and db.scalar(
            select(Carrier.id).where(
                Carrier.organization_id == context.org_id, Carrier.id == shipment.carrier_id
            )
        )
        is None
    ):
        raise AppError(404, "not_found", "Carrier not found")
    if (
        shipment.carrier_service_id
        and db.scalar(
            select(CarrierService.id).where(
                CarrierService.id == shipment.carrier_service_id,
                CarrierService.carrier_id == shipment.carrier_id,
            )
        )
        is None
    ):
        raise AppError(422, "invalid_service", "That service does not belong to the carrier")


def _check_duplicates(context: Context, shipment: Shipment) -> list[str]:
    db = context.db
    with db.no_autoflush:
        same_reference = db.scalar(
            select(Shipment.id).where(
                Shipment.organization_id == context.org_id,
                Shipment.reference == shipment.reference,
                Shipment.id != shipment.id,
            )
        )
        if same_reference:
            raise AppError(409, "duplicate_reference", "That shipment reference is already used")
        if not (shipment.carrier_id and shipment.tracking_number):
            return []
        same_tracking = db.scalar(
            select(Shipment.id)
            .where(
                Shipment.organization_id == context.org_id,
                Shipment.carrier_id == shipment.carrier_id,
                Shipment.tracking_number == shipment.tracking_number,
                Shipment.id != shipment.id,
                Shipment.deleted_at.is_(None),
            )
            .limit(1)
        )
        if not same_tracking:
            return []
        message = "Another shipment already uses this tracking number with this carrier"
        organization = db.get_one(Organization, context.org_id)
        if organization.settings.get("duplicate_tracking") == "block":
            raise AppError(409, "duplicate_tracking", message)
        return [message]


def _flush(context: Context) -> None:
    try:
        context.db.flush()
    except IntegrityError as error:  # two creations of one reference at the same moment
        raise AppError(409, "duplicate_reference", "That reference is already used") from error


def _write_children(context: Context, shipment: Shipment, data) -> None:
    for name, model in CHILDREN.items():
        values = getattr(data, name)
        if values is None:
            continue
        context.db.execute(delete(model).where(model.shipment_id == shipment.id))
        context.db.add_all(
            model(organization_id=context.org_id, shipment_id=shipment.id, **v.model_dump())
            for v in values
        )


def _add_estimate(context: Context, shipment: Shipment, source: str) -> None:
    if shipment.estimated_delivery:
        context.db.add(
            ShipmentEstimate(
                organization_id=context.org_id,
                shipment_id=shipment.id,
                estimated_delivery=shipment.estimated_delivery,
                source=source,
            )
        )


def _snapshot(shipment: Shipment) -> dict:
    return {
        name: str(value) if value is not None else None
        for name in (
            "reference",
            "tracking_number",
            "project_id",
            "mode",
            "service_level",
            "status",
            "carrier_id",
            "origin_city",
            "origin_country",
            "destination_city",
            "destination_country",
            "planned_pickup",
            "estimated_delivery",
            "declared_value",
            "declared_currency",
        )
        for value in [getattr(shipment, name)]
    }


def add_shipment(context: Context, data: ShipmentIn, *, origin: str) -> tuple[Shipment, list[str]]:
    """Create a draft in the caller's transaction. Used by the API and CSV import."""
    values = data.model_dump(exclude=set(CHILDREN))
    shipment = Shipment(
        organization_id=context.org_id, status="draft", data_origin=origin, **values
    )
    _check_references(context, shipment)
    warnings = _check_duplicates(context, shipment)
    context.db.add(shipment)
    _flush(context)
    _write_children(context, shipment, data)
    _add_estimate(context, shipment, origin)
    pricing.reprice(context.db, shipment, reason="auto", actor_id=context.user.id)
    context.db.add(
        StatusHistory(
            organization_id=context.org_id,
            shipment_id=shipment.id,
            from_status=None,
            to_status="draft",
            changed_at=datetime.now(UTC),
            changed_by=context.user.id,
            source=origin,
        )
    )
    audit.log(context, "create", "shipment", shipment.id, after=_snapshot(shipment))
    return shipment, warnings


def create(context: Context, data: ShipmentIn) -> ShipmentDetail:
    shipment, warnings = add_shipment(context, data, origin="manual")
    out = detail(context, shipment.id, warnings)
    context.db.commit()
    return out


def _check_version(shipment: Shipment, version: int) -> None:
    if shipment.version != version:
        raise AppError(
            409,
            "version_conflict",
            "This shipment changed since you opened it. Reload and try again",
        )


def _risk_inputs(shipment: Shipment) -> tuple:
    """The fields a person can edit that the delay-risk rules read."""
    return (
        shipment.mode,
        shipment.project_id,
        shipment.planned_pickup,
        shipment.estimated_delivery,
        shipment.carrier_id,
        shipment.carrier_service_id,
    )


def _price_inputs(context: Context, shipment: Shipment) -> tuple:
    return (
        shipment.carrier_service_id,
        shipment.origin_country,
        shipment.destination_country,
        shipment.planned_pickup,
        pricing.packages_of(context.db, shipment.id),
    )


def update(context: Context, shipment_id: UUID, data: ShipmentUpdateIn) -> ShipmentDetail:
    shipment_id, warnings = apply_update(context, shipment_id, data)
    out = detail(context, shipment_id, warnings)
    context.db.commit()
    return out


def apply_update(context: Context, shipment_id: UUID, data: ShipmentUpdateIn) -> tuple:
    """Change the shipment without committing. Returns its id and any warnings."""
    shipment = load(context, shipment_id, lock=True)
    _check_version(shipment, data.version)
    before = _snapshot(shipment)
    estimate = shipment.estimated_delivery
    carrier = shipment.carrier_id
    project = shipment.project_id
    basis = _risk_inputs(shipment)
    priced_from = _price_inputs(context, shipment)
    for name, value in data.model_dump(exclude_unset=True, exclude={"version", *CHILDREN}).items():
        setattr(shipment, name, value)
    # A service belongs to one carrier: it cannot follow the shipment to another.
    if shipment.carrier_id != carrier and "carrier_service_id" not in data.model_fields_set:
        shipment.carrier_service_id = None
    if shipment.declared_value is not None and not shipment.declared_currency:
        raise AppError(422, "validation_error", "A declared value needs a currency")
    with context.db.no_autoflush:
        _check_references(context, shipment)
        warnings = _check_duplicates(context, shipment)
    shipment.version += 1
    shipment.updated_at = datetime.now(UTC)
    _flush(context)
    _write_children(context, shipment, data)
    if shipment.project_id != project:
        operations.move_shipment(context.db, shipment.id, shipment.project_id)
    if shipment.estimated_delivery != estimate:
        _add_estimate(context, shipment, "manual")
    if pricing.awaiting_pickup(context.db, shipment) and (
        _price_inputs(context, shipment) != priced_from
    ):
        pricing.reprice(context.db, shipment, reason="auto", actor_id=context.user.id)
    if _risk_inputs(shipment) != basis:
        risk.assess_safely(context.db, shipment, datetime.now(UTC), "edit")
    audit.log(context, "update", "shipment", shipment.id, before, _snapshot(shipment))
    return shipment.id, warnings


def recalculate_price(context: Context, shipment_id: UUID) -> ShipmentDetail:
    shipment = load(context, shipment_id, lock=True)
    missing = pricing.reprice(context.db, shipment, reason="manual", actor_id=context.user.id)
    audit.log(context, "recalculate_price", "shipment", shipment.id, after={"missing": missing})
    out = detail(context, shipment.id, price_missing=missing)
    context.db.commit()
    return out


def change_status(context: Context, shipment_id: UUID, data: StatusChangeIn) -> ShipmentDetail:
    shipment = load(context, shipment_id, lock=True)
    if data.to == "cancelled" and "shipments:cancel" not in context.permissions:
        raise AppError(403, "forbidden", "You do not have permission to cancel shipments")
    _check_version(shipment, data.version)
    previous = shipment.status
    if data.to not in status.TRANSITIONS or not status.can_transition(previous, data.to):
        raise AppError(
            409,
            "invalid_transition",
            f"A shipment cannot move from {previous} to {data.to}".replace("_", " "),
        )
    now = datetime.now(UTC)
    # A person's explicit change applies even if a source reported a later time.
    shipment.status_event_time = None
    tracking.ingest(
        context.db,
        shipment,
        EventIn(
            code=status.event_code(data.to),
            event_time=now,
            source="manual",
            description=data.description,
            city=data.city,
            country=data.country,
        ),
        context.user.id,
    )
    audit.log(
        context, "status_change", "shipment", shipment.id, {"status": previous}, {"status": data.to}
    )
    out = detail(context, shipment.id)
    context.db.commit()
    return out


def remove(context: Context, shipment_id: UUID) -> None:
    shipment = load(context, shipment_id, lock=True)
    if shipment.status != "draft":
        raise AppError(409, "not_a_draft", "Only drafts can be deleted. Cancel it instead")
    shipment.deleted_at = datetime.now(UTC)
    audit.log(context, "delete", "shipment", shipment.id, before=_snapshot(shipment))
    context.db.commit()


def add_note(context: Context, shipment_id: UUID, body: str) -> NoteOut:
    shipment = load(context, shipment_id)
    note = ShipmentNote(
        organization_id=context.org_id,
        shipment_id=shipment.id,
        author_id=context.user.id,
        body=body,
    )
    context.db.add(note)
    context.db.flush()
    context.db.refresh(note)
    audit.log(context, "add_note", "shipment", shipment.id, after={"note": body})
    out = NoteOut(
        id=note.id, author_name=context.user.full_name, body=body, created_at=note.created_at
    )
    context.db.commit()
    return out


def set_costs(context: Context, shipment_id: UUID, data: CostsIn) -> ShipmentDetail:
    shipment = load(context, shipment_id, lock=True)
    _check_version(shipment, data.version)
    shipment.version += 1
    before = [
        {"kind": c.kind, "amount": str(c.amount), "currency": c.currency}
        for c in _rows(context, ShipmentCost, shipment.id, ShipmentCost.kind)
    ]
    # A figure recorded from invoices and saved back unchanged stays theirs to update.
    recorded = {
        (c.kind, c.currency, c.amount)
        for c in _rows(context, ShipmentCost, shipment.id, ShipmentCost.kind)
        if c.source == "invoice"
    }
    context.db.execute(delete(ShipmentCost).where(ShipmentCost.shipment_id == shipment.id))
    context.db.add_all(
        ShipmentCost(
            organization_id=context.org_id,
            shipment_id=shipment.id,
            source="invoice" if (c.kind, c.currency, c.amount) in recorded else "manual",
            **c.model_dump(),
        )
        for c in data.costs
    )
    audit.log(
        context,
        "update_costs",
        "shipment",
        shipment.id,
        {"costs": before},
        {"costs": data.model_dump(mode="json")["costs"]},
    )
    out = detail(context, shipment.id)
    context.db.commit()
    return out
