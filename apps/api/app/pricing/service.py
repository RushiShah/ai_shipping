from datetime import date
from decimal import Decimal
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.audit import service as audit
from app.carriers.models import CarrierService
from app.carriers.service import get_carrier
from app.errors import AppError
from app.identity.deps import Context
from app.pricing import rules
from app.pricing.models import RateCard, ShipmentPrice
from app.pricing.schemas import PriceOut, RateCardIn, RateCardOut
from app.shipments import status
from app.shipments.models import Shipment, ShipmentPackage, StatusHistory
from app.shipments.repository import today


def to_card(row: RateCard) -> rules.Card:
    return rules.Card(
        currency=row.currency,
        minimum_charge=row.minimum_charge,
        divisor=row.divisor,
        bands=[
            rules.Band(
                None if b["up_to_kg"] is None else Decimal(b["up_to_kg"]), Decimal(b["per_kg"])
            )
            for b in row.bands
        ],
        surcharges=[
            rules.Surcharge(s["name"], s["kind"], Decimal(s["value"]), s["always"])
            for s in row.surcharges
        ],
    )


def card_for(
    db: Session, org_id: UUID, service_id: UUID, origin: str, destination: str, on: date
) -> RateCard | None:
    return db.scalar(
        select(RateCard).where(
            RateCard.organization_id == org_id,
            RateCard.carrier_service_id == service_id,
            RateCard.origin_country == origin,
            RateCard.destination_country == destination,
            RateCard.valid_from <= on,
            RateCard.valid_to >= on,
        )
    )


def last_priced(db: Session, card_ids: list[UUID]) -> dict[UUID, date]:
    return dict(
        db.execute(
            select(ShipmentPrice.rate_card_id, func.max(ShipmentPrice.priced_on))
            .where(ShipmentPrice.rate_card_id.in_(card_ids))
            .group_by(ShipmentPrice.rate_card_id)
        ).all()
    )


def cards_out(db: Session, cards: list[RateCard]) -> list[RateCardOut]:
    services = {
        s.id: s
        for s in db.scalars(
            select(CarrierService).where(
                CarrierService.id.in_([c.carrier_service_id for c in cards])
            )
        )
    }
    priced = last_priced(db, [c.id for c in cards])
    return [
        RateCardOut.model_validate(
            {
                **{
                    name: getattr(card, name)
                    for name in RateCardOut.model_fields
                    if hasattr(card, name)
                },
                "carrier_id": services[card.carrier_service_id].carrier_id,
                "service_name": services[card.carrier_service_id].name,
                "used": card.id in priced,
                "last_priced_on": priced.get(card.id),
                "is_demo": card.data_origin == "seed",
            }
        )
        for card in cards
    ]


def list_cards(context: Context, carrier_id: UUID) -> list[RateCardOut]:
    carrier = get_carrier(context, carrier_id)
    cards = context.db.scalars(
        select(RateCard)
        .join(CarrierService, CarrierService.id == RateCard.carrier_service_id)
        .where(RateCard.organization_id == context.org_id, CarrierService.carrier_id == carrier.id)
        .order_by(
            CarrierService.name,
            RateCard.origin_country,
            RateCard.destination_country,
            RateCard.valid_from.desc(),
        )
    ).all()
    return cards_out(context.db, list(cards))


def lock_service(context: Context, service_id: UUID) -> CarrierService:
    """Held while a card is written, so two cards cannot both pass the overlap check."""
    service = context.db.scalar(
        select(CarrierService)
        .where(CarrierService.organization_id == context.org_id, CarrierService.id == service_id)
        .with_for_update()
    )
    if service is None:
        raise AppError(404, "not_found", "Service not found")
    return service


def _check_overlap(context: Context, card: RateCard | RateCardIn, end: date, own: UUID | None):
    statement = select(RateCard.id).where(
        RateCard.organization_id == context.org_id,
        RateCard.carrier_service_id == card.carrier_service_id,
        RateCard.origin_country == card.origin_country,
        RateCard.destination_country == card.destination_country,
        RateCard.valid_from <= end,
        RateCard.valid_to >= card.valid_from,
    )
    if own:
        statement = statement.where(RateCard.id != own)
    if context.db.scalar(statement.limit(1)):
        raise AppError(
            409, "overlapping_card", "Another card for this service and route covers those dates"
        )


def _values(data: RateCardIn, service: CarrierService) -> dict:
    values = data.model_dump(exclude={"bands", "surcharges", "divisor"})
    values |= data.model_dump(mode="json", include={"bands", "surcharges"})
    values["divisor"] = data.divisor or rules.DEFAULT_DIVISOR[service.mode]
    return values


def _out(context: Context, card: RateCard) -> RateCardOut:
    return cards_out(context.db, [card])[0]


def add_card(context: Context, data: RateCardIn, *, origin: str = "manual") -> RateCard:
    """Check and add without committing."""
    service = lock_service(context, data.carrier_service_id)
    _check_overlap(context, data, data.valid_to, None)
    card = RateCard(organization_id=context.org_id, data_origin=origin, **_values(data, service))
    context.db.add(card)
    context.db.flush()
    context.db.refresh(card)  # amounts as the database holds them
    audit.log(
        context, "create", "rate_card", card.id, after=_out(context, card).model_dump(mode="json")
    )
    return card


def create(context: Context, data: RateCardIn) -> RateCardOut:
    out = _out(context, add_card(context, data))
    context.db.commit()
    return out


def _locked(context: Context, card_id: UUID) -> tuple[RateCard, date | None]:
    """The card, locked against being used while it changes, and when it was last used."""
    card = context.db.scalar(
        select(RateCard)
        .where(RateCard.organization_id == context.org_id, RateCard.id == card_id)
        .with_for_update()
    )
    if card is None:
        raise AppError(404, "not_found", "Rate card not found")
    return card, last_priced(context.db, [card.id]).get(card.id)


def _in_use() -> AppError:
    return AppError(
        409, "card_in_use", "This card has priced shipments. Only its end date can be moved"
    )


def replace(context: Context, card_id: UUID, data: RateCardIn) -> RateCardOut:
    service = lock_service(context, data.carrier_service_id)
    card, used_on = _locked(context, card_id)
    if used_on:
        raise _in_use()
    _check_overlap(context, data, data.valid_to, card.id)
    before = _out(context, card).model_dump(mode="json")
    for name, value in _values(data, service).items():
        setattr(card, name, value)
    card.data_origin = "manual"
    context.db.flush()
    context.db.refresh(card)
    out = _out(context, card)
    audit.log(context, "update", "rate_card", card.id, before, out.model_dump(mode="json"))
    context.db.commit()
    return out


def set_end(context: Context, card_id: UUID, end: date) -> RateCardOut:
    service_id = context.db.scalar(
        select(RateCard.carrier_service_id).where(
            RateCard.organization_id == context.org_id, RateCard.id == card_id
        )
    )
    if service_id:
        lock_service(context, service_id)  # service before card, as when a card is replaced
    card, used_on = _locked(context, card_id)
    if end < card.valid_from:
        raise AppError(422, "invalid_card", "The end date is before the start date")
    if used_on and end < used_on:
        raise AppError(409, "card_in_use", f"This card priced a shipment on {used_on}")
    _check_overlap(context, card, end, card.id)
    before = {"valid_to": card.valid_to.isoformat()}
    card.valid_to = end
    context.db.flush()
    out = _out(context, card)
    audit.log(context, "update", "rate_card", card.id, before, {"valid_to": end.isoformat()})
    context.db.commit()
    return out


def delete(context: Context, card_id: UUID) -> None:
    card, used_on = _locked(context, card_id)
    if used_on:
        raise _in_use()
    audit.log(
        context, "delete", "rate_card", card.id, before=_out(context, card).model_dump(mode="json")
    )
    context.db.delete(card)
    context.db.commit()


# The expected price of one shipment.

MAX_TOTAL = Decimal("999999999999.99")  # what the price column holds
# Until the goods are collected, the expected price follows the shipment.
_BEFORE_PICKUP = ("draft", *status.PENDING_PICKUP)


def awaiting_pickup(db: Session, shipment: Shipment) -> bool:
    if shipment.status in _BEFORE_PICKUP:
        return True
    # An exception can be raised before the goods are collected.
    return shipment.status == "exception" and not db.scalar(
        select(StatusHistory.id)
        .where(
            StatusHistory.shipment_id == shipment.id,
            StatusHistory.to_status.in_(("picked_up", "in_transit")),
        )
        .limit(1)
    )


def packages_of(db: Session, shipment_id: UUID) -> list[rules.Package]:
    rows = db.scalars(
        select(ShipmentPackage)
        .where(ShipmentPackage.shipment_id == shipment_id)
        .order_by(ShipmentPackage.weight, ShipmentPackage.count, ShipmentPackage.length)
    )
    return [
        rules.Package(
            p.count, p.weight, p.weight_unit, p.length, p.width, p.height, p.dimension_unit
        )
        for p in rows
    ]


def _find(
    db: Session, shipment: Shipment
) -> tuple[RateCard | None, list[rules.Package], str | None]:
    """The card and packages to price with, or why there is no price."""
    if shipment.carrier_service_id is None:
        return None, [], "no_service"
    packages = packages_of(db, shipment.id)
    if not packages:
        return None, [], "no_packages"
    card = card_for(
        db,
        shipment.organization_id,
        shipment.carrier_service_id,
        shipment.origin_country,
        shipment.destination_country,
        shipment.planned_pickup or today(),
    )
    if card is None:
        return None, packages, "no_rate_card"
    price = rules.price(to_card(card), packages)
    assert price is not None  # there are packages
    if price.total > MAX_TOTAL:
        return None, packages, "too_large"
    return card, packages, None


def missing_reason(db: Session, shipment: Shipment) -> str | None:
    return _find(db, shipment)[2]


def is_superseded(db: Session, shipment_id: UUID) -> bool:
    latest = latest_price(db, shipment_id)
    return latest is not None and latest.superseded


def latest_price(db: Session, shipment_id: UUID) -> ShipmentPrice | None:
    """The newest saved price, whether or not it still applies."""
    return db.scalar(
        select(ShipmentPrice)
        .where(ShipmentPrice.shipment_id == shipment_id)
        .order_by(ShipmentPrice.created_at.desc())
        .limit(1)
    )


def reprice(db: Session, shipment: Shipment, *, reason: str, actor_id: UUID | None) -> str | None:
    """Save the price if it differs from the last one. Returns why there is none."""
    db.flush()
    card, packages, missing = _find(db, shipment)
    if card is None:
        latest = latest_price(db, shipment.id)
        if latest and awaiting_pickup(db, shipment):
            latest.superseded = True
        return missing
    # Keep the card from being changed or deleted until the price that names it is saved.
    db.execute(
        select(RateCard.id).where(RateCard.id == card.id).with_for_update(read=True, key_share=True)
    )
    row = price_row(shipment, card, packages, reason=reason, actor_id=actor_id)
    latest = latest_price(db, shipment.id)
    if (
        latest
        and not latest.superseded
        and (latest.rate_card_id, latest.basis, latest.lines, latest.total, latest.currency)
        == (row.rate_card_id, row.basis, row.lines, row.total, row.currency)
        # Without a pickup date the day moves on by itself; that is not a new price.
        and (shipment.planned_pickup is None or latest.priced_on == row.priced_on)
    ):
        return None
    db.add(row)
    db.flush()
    return None


def price_row(
    shipment: Shipment,
    card: RateCard,
    packages: list[rules.Package],
    *,
    reason: str,
    actor_id: UUID | None,
) -> ShipmentPrice:
    """The record of one price: what it was worked out from and what it came to."""
    price = rules.price(to_card(card), packages)
    assert price is not None  # there are packages
    basis = {
        "packages": [
            {k: None if v is None else str(v) for k, v in vars(p).items()} for p in packages
        ],
        "actual_kg": str(price.actual_kg),
        "volume_kg": str(price.volume_kg),
        "chargeable_kg": str(price.chargeable_kg),
        "rate_per_kg": str(price.rate_per_kg),
        "minimum_applied": price.minimum_applied,
        "missing_dimensions": price.missing_dimensions,
    }
    return ShipmentPrice(
        organization_id=shipment.organization_id,
        shipment_id=shipment.id,
        rate_card_id=card.id,
        priced_on=shipment.planned_pickup or today(),
        basis=basis,
        lines=[{"code": x.code, "label": x.label, "amount": str(x.amount)} for x in price.lines],
        total=price.total,
        currency=price.currency,
        reason=reason,
        created_by=actor_id,
    )


def history(db: Session, shipment_id: UUID) -> list[PriceOut]:
    """Saved prices, newest first."""
    rows = db.execute(
        select(ShipmentPrice, RateCard.data_origin)
        .join(RateCard, RateCard.id == ShipmentPrice.rate_card_id)
        .where(ShipmentPrice.shipment_id == shipment_id)
        .order_by(ShipmentPrice.created_at.desc())
    ).all()
    return [
        PriceOut.model_validate(
            {
                **{k: v for k, v in row.basis.items() if k != "packages"},
                **{
                    name: getattr(row, name) for name in PriceOut.model_fields if hasattr(row, name)
                },
                "is_demo": origin == "seed",
            }
        )
        for row, origin in rows
    ]
