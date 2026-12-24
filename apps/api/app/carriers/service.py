from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.audit import service as audit
from app.carriers.models import Carrier, CarrierService
from app.carriers.schemas import (
    CarrierIn,
    CarrierOut,
    CarrierUpdateIn,
    ServiceIn,
    ServiceOut,
    ServiceUpdateIn,
)
from app.errors import AppError
from app.identity.deps import Context
from app.pricing.models import RateCard, ShipmentPrice
from app.shipments.models import Shipment


def get_carrier(context: Context, carrier_id: UUID) -> Carrier:
    carrier = context.db.scalar(
        select(Carrier).where(Carrier.organization_id == context.org_id, Carrier.id == carrier_id)
    )
    if carrier is None:
        raise AppError(404, "not_found", "Carrier not found")
    return carrier


def carriers_out(db: Session, carriers: list[Carrier]) -> list[CarrierOut]:
    services = db.scalars(
        select(CarrierService)
        .where(CarrierService.carrier_id.in_([c.id for c in carriers]))
        .order_by(CarrierService.name)
    ).all()
    result = []
    for carrier in carriers:
        out = CarrierOut.model_validate(carrier)
        out.services = [
            ServiceOut.model_validate(s) for s in services if s.carrier_id == carrier.id
        ]
        result.append(out)
    return result


def _out(context: Context, carrier: Carrier) -> CarrierOut:
    return carriers_out(context.db, [carrier])[0]


def create(context: Context, data: CarrierIn) -> CarrierOut:
    taken = context.db.scalar(
        select(Carrier.id).where(
            Carrier.organization_id == context.org_id,
            func.lower(Carrier.code) == data.code.lower(),
        )
    )
    if taken:
        raise AppError(409, "duplicate_code", "A carrier with that code already exists")
    carrier = Carrier(organization_id=context.org_id, **data.model_dump())
    context.db.add(carrier)
    context.db.flush()
    out = _out(context, carrier)
    audit.log(context, "create", "carrier", carrier.id, after=out.model_dump(mode="json"))
    context.db.commit()
    return out


def update(context: Context, carrier_id: UUID, data: CarrierUpdateIn) -> CarrierOut:
    carrier = get_carrier(context, carrier_id)
    before = _out(context, carrier).model_dump(mode="json")
    for key, value in data.model_dump(exclude_none=True).items():
        setattr(carrier, key, value)
    out = _out(context, carrier)
    audit.log(context, "update", "carrier", carrier.id, before, out.model_dump(mode="json"))
    context.db.commit()
    return out


def _keep_priced(context: Context, *conditions) -> None:
    """A card that has priced a shipment is part of its record."""
    used = context.db.scalar(
        select(ShipmentPrice.id)
        .join(RateCard, RateCard.id == ShipmentPrice.rate_card_id)
        .join(CarrierService, CarrierService.id == RateCard.carrier_service_id)
        .where(*conditions)
        .limit(1)
    )
    if used:
        raise AppError(
            409, "card_in_use", "Its rate cards have priced shipments. Deactivate it instead"
        )


def _log_removed_cards(context: Context, *conditions) -> None:
    """Deleting a service or carrier takes its unused rate cards with it."""
    cards = context.db.scalars(
        select(RateCard)
        .join(CarrierService, CarrierService.id == RateCard.carrier_service_id)
        .where(RateCard.organization_id == context.org_id, *conditions)
    )
    for card in cards:
        before: dict[str, object] = {
            name: str(getattr(card, name))
            for name in (
                "carrier_service_id",
                "origin_country",
                "destination_country",
                "currency",
                "valid_from",
                "valid_to",
                "minimum_charge",
                "divisor",
            )
        }
        before |= {"bands": card.bands, "surcharges": card.surcharges}
        audit.log(context, "delete", "rate_card", card.id, before=before)


def delete(context: Context, carrier_id: UUID) -> None:
    carrier = get_carrier(context, carrier_id)
    used = context.db.scalar(select(Shipment.id).where(Shipment.carrier_id == carrier.id).limit(1))
    if used:
        raise AppError(409, "carrier_in_use", "Shipments use this carrier. Deactivate it instead")
    _keep_priced(context, CarrierService.carrier_id == carrier.id)
    _log_removed_cards(context, CarrierService.carrier_id == carrier.id)
    audit.log(
        context,
        "delete",
        "carrier",
        carrier.id,
        before=_out(context, carrier).model_dump(mode="json"),
    )
    context.db.delete(carrier)
    context.db.commit()


def add_service(context: Context, carrier_id: UUID, data: ServiceIn) -> ServiceOut:
    carrier = get_carrier(context, carrier_id)
    taken = context.db.scalar(
        select(CarrierService.id).where(
            CarrierService.carrier_id == carrier.id,
            func.lower(CarrierService.name) == data.name.lower(),
        )
    )
    if taken:
        raise AppError(409, "duplicate_name", "This carrier already has a service with that name")
    service = CarrierService(
        organization_id=context.org_id, carrier_id=carrier.id, **data.model_dump()
    )
    context.db.add(service)
    context.db.flush()
    out = ServiceOut.model_validate(service)
    audit.log(
        context,
        "update",
        "carrier",
        carrier.id,
        after={"added_service": out.model_dump(mode="json")},
    )
    context.db.commit()
    return out


def _get_service(
    context: Context, carrier_id: UUID, service_id: UUID
) -> tuple[Carrier, CarrierService]:
    carrier = get_carrier(context, carrier_id)
    service = context.db.scalar(
        select(CarrierService).where(
            CarrierService.carrier_id == carrier.id, CarrierService.id == service_id
        )
    )
    if service is None:
        raise AppError(404, "not_found", "Service not found")
    return carrier, service


def set_service_active(
    context: Context, carrier_id: UUID, service_id: UUID, data: ServiceUpdateIn
) -> ServiceOut:
    carrier, service = _get_service(context, carrier_id, service_id)
    before = {"service": service.name, "is_active": service.is_active}
    service.is_active = data.is_active
    context.db.flush()
    out = ServiceOut.model_validate(service)
    audit.log(
        context,
        "update",
        "carrier",
        carrier.id,
        before,
        {"service": service.name, "is_active": service.is_active},
    )
    context.db.commit()
    return out


def delete_service(context: Context, carrier_id: UUID, service_id: UUID) -> None:
    carrier, service = _get_service(context, carrier_id, service_id)
    if context.db.scalar(
        select(Shipment.id).where(Shipment.carrier_service_id == service.id).limit(1)
    ):
        raise AppError(409, "carrier_in_use", "Shipments use this service")
    _keep_priced(context, CarrierService.id == service.id)
    _log_removed_cards(context, CarrierService.id == service.id)
    audit.log(context, "update", "carrier", carrier.id, before={"removed_service": service.name})
    context.db.delete(service)
    context.db.commit()
