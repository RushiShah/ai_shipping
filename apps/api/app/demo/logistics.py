"""Seeded carriers and shipments. Histories are built through normal event ingestion."""

import random
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.carriers.models import Carrier, CarrierService
from app.demo.data import (
    BUSY_ROUTES,
    CARRIER_LATENESS,
    CARRIERS,
    CITIES,
    COMPANIES,
    GOODS,
    MODE_RATE,
    MODE_ROUTE,
    ROUTE_FACTOR,
    SERVICE_FACTOR,
)
from app.identity.models import Project
from app.pricing import rules
from app.pricing import service as pricing
from app.pricing.models import RateCard
from app.risk import service as risk
from app.shipments import status
from app.shipments.models import (
    Shipment,
    ShipmentCost,
    ShipmentEstimate,
    ShipmentItem,
    ShipmentPackage,
    ShipmentParty,
    StatusHistory,
)
from app.tracking import service as tracking
from app.tracking.schemas import EventIn

_TO_TRANSIT = ["ready_for_dispatch", "booked", "pickup_scheduled", "picked_up", "in_transit"]

# Path of statuses after "draft" that leads to each scenario.
PATHS: dict[str, list[str]] = {
    "draft": [],
    "ready_for_dispatch": _TO_TRANSIT[:1],
    "booked": _TO_TRANSIT[:2],
    "pickup_scheduled": _TO_TRANSIT[:3],
    "in_transit": _TO_TRANSIT,
    "overdue": _TO_TRANSIT,
    "at_facility": [*_TO_TRANSIT, "at_facility"],
    "out_for_delivery": [*_TO_TRANSIT, "at_facility", "out_for_delivery"],
    "delivered": [*_TO_TRANSIT, "at_facility", "out_for_delivery", "delivered"],
    "delivered_late": [*_TO_TRANSIT, "delayed", "out_for_delivery", "delivered"],
    "delayed": [*_TO_TRANSIT, "delayed"],
    "customs_hold": [*_TO_TRANSIT, "customs_hold"],
    "delivery_attempted": [*_TO_TRANSIT, "out_for_delivery", "delivery_attempted"],
    "exception": [*_TO_TRANSIT, "exception"],
    "cancelled": ["ready_for_dispatch", "cancelled"],
    "returned": [*_TO_TRANSIT, "customs_hold", "returned"],
    "lost": [*_TO_TRANSIT, "lost"],
    "damaged": [*_TO_TRANSIT, "damaged"],
    "quiet": _TO_TRANSIT,
    "stuck": [*_TO_TRANSIT, "at_facility"],
}
# Days since the last event, for shipments that have stopped reporting.
_SILENT_FOR = {"quiet": 6, "stuck": 4}
# Older shipments are mostly finished; these weights shape the rest of the set.
_WEIGHTS = {
    "delivered": 55,
    "delivered_late": 10,
    "in_transit": 9,
    "at_facility": 4,
    "out_for_delivery": 3,
    "booked": 3,
    "pickup_scheduled": 3,
    "ready_for_dispatch": 2,
    "draft": 2,
    "delayed": 3,
    "customs_hold": 2,
    "delivery_attempted": 1,
    "exception": 2,
    "cancelled": 1,
    "quiet": 2,
    "stuck": 1,
}
_FINISHED = ("delivered", "delivered_late", "cancelled", "returned", "lost", "damaged")
_PENDING = ("draft", "ready_for_dispatch", "booked", "pickup_scheduled")


def clear(db: Session, org_id: UUID) -> None:
    db.execute(delete(Shipment).where(Shipment.organization_id == org_id))
    db.execute(delete(Carrier).where(Carrier.organization_id == org_id))


def seed(db: Session, org_id: UUID, count: int, prefix: str) -> None:
    """Fill an organization that has no carriers yet. Same inputs give the same shipments."""
    if db.scalar(select(Carrier.id).where(Carrier.organization_id == org_id).limit(1)):
        return
    rng = random.Random(prefix)
    projects = list(
        db.scalars(
            select(Project.id).where(Project.organization_id == org_id).order_by(Project.name)
        )
    )
    carriers = _carriers(db, org_id)
    cards = _rate_cards(db, org_id, carriers)
    scenarios = list(PATHS)  # one of each first, so every state is represented
    for number in range(1, count + 1):
        if number <= len(scenarios):
            scenario = scenarios[number - 1]
        else:
            scenario = rng.choices(list(_WEIGHTS), weights=list(_WEIGHTS.values()))[0]
        reference, project = f"{prefix}-{number:05d}", rng.choice(projects)
        _shipment(db, org_id, rng, reference, scenario, project, carriers, cards)
    risk.check_organization(db, org_id, datetime.now(UTC), "event", commit=False)


def _carriers(db: Session, org_id: UUID) -> list[tuple[Carrier, list[CarrierService]]]:
    result = []
    for name, code, modes, services in CARRIERS:
        carrier = Carrier(
            organization_id=org_id,
            name=name,
            code=code,
            modes=modes,
            data_origin="seed",
            service_regions="IN, AE, SG, DE, GB, US",
        )
        db.add(carrier)
        db.flush()
        rows = [
            CarrierService(
                organization_id=org_id,
                carrier_id=carrier.id,
                name=n,
                mode=m,
                service_level=level,
                transit_days=days,
            )
            for n, m, level, days in services
        ]
        db.add_all(rows)
        db.flush()
        result.append((carrier, rows))
    return result


def _money(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.01"))


def _rate_cards(db: Session, org_id: UUID, carriers) -> dict[tuple, RateCard]:
    """Invented rates for every service on each busy route, valid around today."""
    on = date.today()
    cards = {}
    for _, services in carriers:
        for service in services:
            for route in BUSY_ROUTES:
                rate = (
                    Decimal(MODE_RATE[service.mode])
                    * Decimal(SERVICE_FACTOR[service.name])
                    * Decimal(ROUTE_FACTOR[route])
                )
                cards[service.id, route] = RateCard(
                    organization_id=org_id,
                    carrier_service_id=service.id,
                    origin_country=route[0],
                    destination_country=route[1],
                    currency="USD",
                    valid_from=on - timedelta(days=365),
                    valid_to=on + timedelta(days=365),
                    minimum_charge=_money(rate * 20),
                    divisor=rules.DEFAULT_DIVISOR[service.mode],
                    bands=[
                        {"up_to_kg": "100", "per_kg": str(_money(rate))},
                        {"up_to_kg": "1000", "per_kg": str(_money(rate * Decimal("0.85")))},
                        {"up_to_kg": None, "per_kg": str(_money(rate * Decimal("0.70")))},
                    ],
                    surcharges=[
                        {"name": "Fuel", "kind": "percent", "value": "12", "always": True},
                        {"name": "Documentation", "kind": "fixed", "value": "25", "always": True},
                        {"name": "Remote area", "kind": "fixed", "value": "40", "always": False},
                    ],
                    data_origin="seed",
                )
    db.add_all(cards.values())
    db.flush()
    return cards


def _places(rng, mode: str) -> tuple[tuple[str, str], tuple[str, str]]:
    """Mostly the mode's usual route, sometimes another busy one, otherwise anywhere."""
    draw = rng.random()
    if draw >= 0.8:
        origin, destination = rng.sample(list(CITIES), 2)
        return origin, destination
    route = MODE_ROUTE[mode] if draw < 0.7 else rng.choice(BUSY_ROUTES)
    origin, destination = (rng.choice([c for c in CITIES if c[1] == end]) for end in route)
    return origin, destination


def _shipment(db, org_id, rng, reference, scenario, project_id, carriers, cards) -> None:
    now = datetime.now(UTC)
    carrier, services = rng.choice(carriers)
    service = rng.choice(services)
    if scenario == "delivered" and rng.random() < CARRIER_LATENESS.get(carrier.code, 0):
        scenario = "delivered_late"
    origin, destination = _places(rng, service.mode)
    transit = service.transit_days

    if scenario in _FINISHED:
        age = rng.randint(transit + 6, 180)
    elif scenario in _PENDING:
        age = rng.randint(0, 4)
    elif scenario in _SILENT_FOR:
        age = rng.randint(_SILENT_FOR[scenario] + 4, _SILENT_FOR[scenario] + 8)
    else:
        age = rng.randint(3, max(4, transit))
    created = now - timedelta(days=age, hours=rng.randint(1, 20))
    pickup = (created + timedelta(days=1)).date()
    estimate = pickup + timedelta(days=transit)
    if scenario == "overdue":
        estimate = (now - timedelta(days=rng.randint(1, 4))).date()
    elif scenario in _PENDING:
        # A few are due so soon that they count as at risk.
        estimate = (now + timedelta(days=rng.choice([1, 2, transit + 2]))).date()
        if scenario == "ready_for_dispatch":
            estimate = (now + timedelta(days=1)).date()
    elif scenario not in _FINISHED:
        estimate = (now + timedelta(days=rng.randint(1, max(2, transit // 2)))).date()

    shipment = Shipment(
        organization_id=org_id,
        project_id=project_id,
        reference=reference,
        tracking_number=f"{carrier.code}{rng.randrange(10**9):09d}",
        mode=service.mode,
        service_level=service.service_level,
        status="draft",
        carrier_id=carrier.id,
        carrier_service_id=service.id,
        origin_city=origin[0],
        origin_country=origin[1],
        destination_city=destination[0],
        destination_country=destination[1],
        planned_pickup=pickup,
        estimated_delivery=estimate,
        declared_value=Decimal(rng.randint(500, 90_000)),
        declared_currency="USD",
        data_origin="seed",
        created_at=created,
        updated_at=created,
    )
    db.add(shipment)
    db.flush()
    card = cards.get((service.id, (origin[1], destination[1])))
    _children(db, org_id, rng, shipment, scenario, card)

    path = PATHS[scenario]
    end = now - timedelta(minutes=rng.randint(10, 600))
    if scenario in ("delivered", "delivered_late"):
        lateness = rng.randint(1, 4) if scenario == "delivered_late" else rng.choice([-1, 0, 0])
        due = datetime.combine(estimate, datetime.min.time(), UTC) + timedelta(
            days=lateness, hours=14
        )
        end = min(due, end)
    if scenario in _SILENT_FOR:
        end = now - timedelta(days=_SILENT_FOR[scenario])
    times = _times(path, created, end, delivered=scenario in ("delivered", "delivered_late"))
    for target, at in zip(path, times, strict=True):
        city, country = (
            destination
            if target in ("out_for_delivery", "delivered", "delivery_attempted")
            else origin
        )
        tracking.ingest(
            db,
            shipment,
            EventIn(
                code=status.event_code(target),
                event_time=at,
                source="seed",
                city=city,
                country=country,
                description=target.replace("_", " ").capitalize(),
            ),
            actor_id=None,
            check=False,
        )


def _times(path: list[str], created, end, *, delivered: bool) -> list:
    """When each step happened: collected a day after booking, delivered at the end."""
    if not path:
        return []
    step = max(end - created, timedelta(hours=1)) / (len(path) + 1)
    times = [created + step * index for index in range(1, len(path) + 1)]
    if delivered:
        times[-1] = max(end, times[-1])
    if "picked_up" in path:
        collected = path.index("picked_up") + 1
        pickup = created + timedelta(days=1)
        rest = len(path) - collected
        if rest and pickup < times[-1]:
            last = times[-1]
            times[:collected] = [
                created + (pickup - created) * i / collected for i in range(1, collected + 1)
            ]
            times[collected:] = [pickup + (last - pickup) * i / rest for i in range(1, rest + 1)]
    return times


def _children(db, org_id, rng, shipment: Shipment, scenario: str, card: RateCard | None) -> None:
    ids = {"organization_id": org_id, "shipment_id": shipment.id}
    shipper, consignee = rng.sample(COMPANIES, 2)
    amount = Decimal(rng.randint(80, 4_000))
    count, weight = rng.randint(1, 12), Decimal(rng.randint(5, 250))
    length, width, height = (Decimal(rng.randint(30, 90)) for _ in range(3))
    if card:
        packages = [rules.Package(count, weight, "kg", length, width, height, "cm")]
        row = pricing.price_row(shipment, card, packages, reason="auto", actor_id=None)
        db.add(row)
        amount = row.total
    db.add_all(
        [
            ShipmentParty(**ids, role="shipper", name=shipper),
            ShipmentParty(**ids, role="consignee", name=consignee),
            ShipmentItem(**ids, description=rng.choice(GOODS), quantity=rng.randint(1, 500)),
            ShipmentPackage(
                **ids,
                count=count,
                weight=weight,
                weight_unit="kg",
                length=length,
                width=width,
                height=height,
                dimension_unit="cm",
            ),
            ShipmentEstimate(
                **ids,
                estimated_delivery=shipment.estimated_delivery,
                source="seed",
                set_at=shipment.created_at,
            ),
            StatusHistory(
                **ids,
                from_status=None,
                to_status="draft",
                changed_at=shipment.created_at,
                source="seed",
            ),
            ShipmentCost(**ids, kind="quoted", amount=amount, currency="USD"),
        ]
    )
    if scenario in ("delivered", "delivered_late"):
        actual = amount * Decimal(rng.randint(95, 125)) / 100
        db.add(ShipmentCost(**ids, kind="actual", amount=_money(actual), currency="USD"))
