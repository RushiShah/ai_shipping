"""Price every suitable service for one consignment and rank them. Changes nothing."""

from datetime import timedelta

from sqlalchemy import select

from app.carriers.models import Carrier, CarrierService
from app.identity.deps import Context
from app.identity.models import Organization
from app.performance import metrics, ranking
from app.performance.schemas import CompareIn, CompareOption, CompareOut
from app.pricing import rules
from app.pricing import service as pricing
from app.shipments import repository as repo
from app.shipments import service as shipments


def compare(context: Context, data: CompareIn) -> CompareOut:
    db = context.db
    if data.shipment_id:
        shipment = shipments.load(context, data.shipment_id)
        origin, destination = shipment.origin_country, shipment.destination_country
        mode, pickup = shipment.mode, shipment.planned_pickup
        packages = pricing.packages_of(db, shipment.id)
    else:
        assert data.origin_country and data.destination_country and data.mode
        origin, destination = data.origin_country, data.destination_country
        mode, pickup = data.mode, data.pickup_date
        packages = [rules.Package(**p.model_dump()) for p in data.packages or []]
    pickup = pickup or repo.today()
    organization = db.get_one(Organization, context.org_id)
    priority = data.priority or organization.settings.get("carrier_priority", "cost")

    on_time = {
        g.carrier_service_id: g.on_time
        for g in metrics.figures(
            context,
            metrics.Filters(origin_country=origin, destination_country=destination, mode=mode),
            "service",
        )
    }
    services = db.execute(
        select(CarrierService, Carrier.name)
        .join(Carrier, Carrier.id == CarrierService.carrier_id)
        .where(
            Carrier.organization_id == context.org_id,
            Carrier.is_active,
            CarrierService.is_active,
            CarrierService.mode == mode,
        )
    ).all()

    options, details = [], {}
    for service, carrier_name in services:
        card = pricing.card_for(db, context.org_id, service.id, origin, destination, pickup)
        price = rules.price(pricing.to_card(card), packages) if card else None
        figure = on_time.get(service.id)
        arrives = pickup + timedelta(days=service.transit_days)
        options.append(
            ranking.Option(
                service_id=service.id,
                carrier_name=carrier_name,
                service_name=service.name,
                total=price.total if price else None,
                currency=price.currency if price else None,
                transit_days=service.transit_days,
                on_time=figure.value if figure else None,
                on_time_count=figure.count if figure else 0,
                meets_date=None if data.arrive_by is None else arrives <= data.arrive_by,
                has_rate=card is not None,
            )
        )
        details[service.id] = (service.carrier_id, price, bool(card and card.data_origin == "seed"))

    result = ranking.rank(options, priority)
    explanation = list(result.explanation)
    if not packages:
        explanation.append("This shipment has no packages, so nothing can be priced.")
    elif any(price and price.missing_dimensions for _, price, _ in details.values()):
        explanation.append("Some packages have no dimensions, so prices use actual weight only.")

    out = []
    for option in result.ordered:
        carrier_id, price, demo = details[option.service_id]
        out.append(
            CompareOption.model_validate(
                {
                    **vars(option),
                    "carrier_id": carrier_id,
                    "lines": [vars(line) for line in price.lines] if price else [],
                    "chargeable_kg": price.chargeable_kg if price else None,
                    "is_demo": demo,
                }
            )
        )
    return CompareOut(
        priority=priority,
        origin_country=origin,
        destination_country=destination,
        mode=mode,
        pickup_date=pickup,
        options=out,
        suggested=result.suggested,
        explanation=explanation,
        demo_rates=any(o.is_demo for o in out),
    )
