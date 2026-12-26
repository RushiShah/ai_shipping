"""The only things the assistant can do. Every tool reads, under the caller's own permissions
and project scope, and returns statements that point at the records they came from."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta
from decimal import Decimal
from typing import Any, NamedTuple
from uuid import UUID

from pydantic import Field
from sqlalchemy import case, func, or_, select

from app.carriers.models import Carrier
from app.dashboard import service as dashboard
from app.dashboard.schemas import OnTime
from app.documents import service as documents
from app.documents.models import Document, DocumentSet
from app.identity.deps import Context
from app.identity.schemas import Schema
from app.invoices.models import FreightFlag, FreightInvoice
from app.knowledge import service as knowledge
from app.operations import service as cases
from app.pagination import PageParams, paginate
from app.performance import compare, metrics
from app.performance.schemas import CompareIn
from app.pricing.rules import LB_KG
from app.risk import queries as risk
from app.shipments import repository as repo
from app.shipments import service as shipments
from app.shipments import status
from app.shipments.models import Shipment, ShipmentCost, ShipmentPackage
from app.tracking.models import ShipmentEvent

SHOWN = 10  # records listed before "and N more"


@dataclass
class Link:
    type: str  # shipment | invoice | document | carrier | exception | article
    id: str
    label: str


@dataclass
class Statement:
    kind: str  # fact | calculated | prediction | recommendation | missing
    text: str
    links: list[Link]


@dataclass
class Result:
    statements: list[Statement]
    focus: str | None = None  # the shipment a follow-up question would mean
    needs: tuple[str, ...] = ()  # permissions beyond the tool's that shaped what it found


def say(kind: str, text: str, *links: Link) -> Statement:
    return Statement(kind, text, list(links))


def _shipment_link(shipment_id: UUID, reference: str) -> Link:
    return Link("shipment", str(shipment_id), reference)


def _more(total: int, shown: int) -> list[Statement]:
    hidden = total - shown
    return [say("missing", f"{hidden} more are not listed here.")] if hidden > 0 else []


def _words(value: str) -> str:
    return value.replace("_", " ")


# Arguments


class NoArgs(Schema):
    pass


class ReferenceArgs(Schema):
    reference: str = Field(max_length=64)


class OptionalReference(Schema):
    reference: str | None = Field(None, max_length=64)


class PlaceArgs(Schema):
    origin: str | None = Field(None, max_length=100)
    destination: str | None = Field(None, max_length=100)


class SearchArgs(PlaceArgs):
    flag: str | None = Field(
        None, pattern="^(delayed|at_risk|stale|in_transit|pending_pickup|exception)$"
    )


class SummaryArgs(Schema):
    days: int | None = Field(None, ge=1, le=366)


# Lookups

_COUNTRIES = {
    "india": "IN", "netherlands": "NL", "uae": "AE", "united arab emirates": "AE",
    "usa": "US", "us": "US", "united states": "US", "america": "US", "uk": "GB",
    "united kingdom": "GB", "britain": "GB", "germany": "DE", "france": "FR",
    "china": "CN", "singapore": "SG", "saudi arabia": "SA", "belgium": "BE",
    "spain": "ES", "italy": "IT", "poland": "PL", "canada": "CA", "japan": "JP",
}  # fmt: skip


def country_of(context: Context, place: str) -> str | None:
    """A country code from a code, a country name, or a city the shipments know."""
    place = place.strip()
    if len(place) == 2 and place.isupper():
        return place
    if code := _COUNTRIES.get(place.lower()):
        return code
    for city, country in (
        (Shipment.origin_city, Shipment.origin_country),
        (Shipment.destination_city, Shipment.destination_country),
    ):
        found = context.db.scalar(
            repo.visible(context)
            .where(func.lower(city) == place.lower())
            .with_only_columns(country)
            .limit(1)
        )
        if found:
            return found
    return None


def find_shipment(context: Context, reference: str) -> Shipment | None:
    wanted = reference.strip().lower()
    found = context.db.scalars(
        repo.visible(context)
        .where(
            or_(
                func.lower(Shipment.reference) == wanted,
                func.lower(Shipment.tracking_number) == wanted,
            )
        )
        .order_by((func.lower(Shipment.reference) == wanted).desc())
        .limit(1)
    )
    return found.first()


def _unknown(reference: str) -> Result:
    return Result([say("missing", f"No shipment you can see is called {reference}.")])


# Tools


def shipment_status(context: Context, args: ReferenceArgs) -> Result:
    shipment = find_shipment(context, args.reference)
    if shipment is None:
        return _unknown(args.reference)
    link = _shipment_link(shipment.id, shipment.reference)
    carrier = context.db.get(Carrier, shipment.carrier_id) if shipment.carrier_id else None
    out = [
        say(
            "fact",
            f"{shipment.reference} is {_words(shipment.status)}, from {shipment.origin_city} "
            f"({shipment.origin_country}) to {shipment.destination_city} "
            f"({shipment.destination_country}), "
            f"{f'with {carrier.name}' if carrier else 'with no carrier set'}.",
            link,
        )
    ]
    event = context.db.scalars(
        select(ShipmentEvent)
        .where(ShipmentEvent.shipment_id == shipment.id)
        .order_by(ShipmentEvent.event_time.desc())
        .limit(1)
    ).first()
    if event:
        where = f" in {event.city}" if event.city else ""
        out.append(
            say(
                "fact",
                f"Last tracking event: {_words(event.code)}{where} on "
                f"{event.event_time:%d %b %Y %H:%M} UTC (source: {event.source}).",
                link,
            )
        )
        if shipment.status not in status.FINAL:
            days = (datetime.now(UTC) - event.event_time).days
            out.append(say("calculated", f"{days} days since that event.", link))
    else:
        out.append(say("missing", "There are no tracking events for this shipment.", link))
    if shipment.actual_delivery:
        out.append(say("fact", f"Delivered on {shipment.actual_delivery:%d %b %Y}.", link))
    elif shipment.estimated_delivery:
        due = shipment.estimated_delivery
        out.append(say("prediction", f"Estimated delivery {due:%d %b %Y}.", link))
    else:
        out.append(say("missing", "There is no delivery estimate.", link))
    found = risk.current(shipment)
    if found and shipment.status not in status.FINAL:
        out.append(say("prediction", f"Delay risk is {found.level} ({found.score} of 100).", link))
        out += [say("fact", factor.text, link) for factor in found.factors]
    return Result(out, shipment.reference)


def shipment_search(context: Context, args: SearchArgs) -> Result:
    filters = repo.ShipmentFilters(flag=args.flag)
    missing = []
    for name in ("origin", "destination"):
        place = getattr(args, name)
        if place:
            code = country_of(context, place)
            city = None if code and (len(place) == 2 or place.lower() in _COUNTRIES) else place
            if not code:
                missing.append(say("missing", f"No shipment mentions a place called {place}."))
            setattr(filters, name, city or code)
    statement = shipments.list_query(context, filters)
    rows, total = paginate(context.db, statement, PageParams(1, SHOWN))
    described = _words(args.flag) if args.flag else "matching"
    out = missing + [say("calculated", f"{total} {described} shipments.")]
    for row in rows:
        found = shipments.row_out(row)
        out.append(
            say(
                "fact",
                f"{found.reference}: {_words(found.status)}, {found.origin_city} to "
                f"{found.destination_city}.",
                _shipment_link(found.id, found.reference),
            )
        )
    focus = shipments.row_out(rows[0]).reference if total == 1 else None
    return Result(out + _more(total, len(rows)), focus)


def delay_risk(context: Context, args: NoArgs) -> Result:
    page = risk.risk_list(context, None, None, PageParams(1, SHOWN))
    if not page.total:
        return Result([say("calculated", "No open shipment is flagged as at risk or stale.")])
    out = [say("calculated", f"{page.total} shipments are at risk or have stale tracking.")]
    for row in page.items:
        out.append(
            say(
                "prediction",
                f"{row.reference}: {row.level} risk ({row.score} of 100). {row.main_reason}",
                _shipment_link(row.id, row.reference),
            )
        )
    first = page.items[0]
    out.append(
        say(
            "recommendation",
            f"Look at {first.reference} first: it has the highest score.",
            _shipment_link(first.id, first.reference),
        )
    )
    return Result(out + _more(page.total, len(page.items)))


def _route_filters(context: Context, args: PlaceArgs) -> tuple[dict[str, str], list[Statement]]:
    found, missing = {}, []
    for name in ("origin", "destination"):
        if place := getattr(args, name):
            if code := country_of(context, place):
                found[f"{name}_country"] = code
            else:
                missing.append(say("missing", f"No shipment mentions a place called {place}."))
    return found, missing


def carrier_performance(context: Context, args: PlaceArgs) -> Result:
    route, missing = _route_filters(context, args)
    if missing:
        return Result(missing)
    filters = metrics.Filters(
        origin_country=route.get("origin_country"),
        destination_country=route.get("destination_country"),
    )
    start, end = filters.period()
    groups = metrics.figures(context, filters, "carrier")
    where = " to ".join(route.values()) if route else "all routes"
    out = [say("fact", f"Shipments picked up {start:%d %b %Y} to {end:%d %b %Y}, {where}.")]
    if not groups:
        return Result(out + [say("missing", "No carrier shipments in that period.")])
    for group in sorted(groups, key=lambda g: -(g.on_time.value or -1)):
        link = Link("carrier", str(group.carrier_id), group.carrier_name)
        if group.on_time.value is None:
            out.append(
                say(
                    "missing",
                    f"{group.carrier_name}: only {group.on_time.count} measurable deliveries, "
                    "too few for an on-time figure.",
                    link,
                )
            )
        else:
            out.append(
                say(
                    "calculated",
                    f"{group.carrier_name}: {group.on_time.value:.0%} on time over "
                    f"{group.on_time.count} deliveries.",
                    link,
                )
            )
    return Result(out)


def carrier_compare(context: Context, args: ReferenceArgs) -> Result:
    shipment = find_shipment(context, args.reference)
    if shipment is None:
        return _unknown(args.reference)
    link = _shipment_link(shipment.id, shipment.reference)
    found = compare.compare(
        context,
        CompareIn(shipment_id=shipment.id, arrive_by=shipment.estimated_delivery),
    )
    out = []
    for option in found.options[:SHOWN]:
        carrier = Link("carrier", str(option.carrier_id), option.carrier_name)
        name = f"{option.carrier_name} {option.service_name}"
        price = (
            f"{option.currency} {option.total}" if option.total is not None else "no agreed price"
        )
        out.append(
            say(
                "calculated" if option.total is not None else "missing",
                f"{name}: {price}, {option.transit_days} days"
                f"{'' if option.meets_date is not False else ', misses the estimated date'}.",
                carrier,
                link,
            )
        )
    if not out:
        out.append(say("missing", "No carrier offers this mode.", link))
    out += [say("recommendation", text, link) for text in found.explanation]
    if found.demo_rates:
        out.append(say("missing", "These prices come from demo rate cards, not real ones."))
    return Result(out, shipment.reference)


def route_costs(context: Context, args: NoArgs) -> Result:
    kilos = (
        select(
            ShipmentPackage.shipment_id,
            func.sum(
                ShipmentPackage.count
                * ShipmentPackage.weight
                * case((ShipmentPackage.weight_unit == "lb", LB_KG), else_=1)
            ).label("kg"),
        )
        .where(ShipmentPackage.organization_id == context.org_id)
        .group_by(ShipmentPackage.shipment_id)
        .subquery()
    )
    rows = context.db.execute(
        repo.visible(context)
        .join(ShipmentCost, ShipmentCost.shipment_id == Shipment.id)
        .join(kilos, kilos.c.shipment_id == Shipment.id)
        .where(ShipmentCost.kind == "actual", kilos.c.kg > 0)
        .with_only_columns(
            Shipment.origin_country,
            Shipment.destination_country,
            ShipmentCost.currency,
            func.sum(ShipmentCost.amount) / func.sum(kilos.c.kg),
            func.count(),
        )
        .group_by(Shipment.origin_country, Shipment.destination_country, ShipmentCost.currency)
        .order_by(
            ShipmentCost.currency, (func.sum(ShipmentCost.amount) / func.sum(kilos.c.kg)).desc()
        )
        .limit(SHOWN)
    ).all()
    if not rows:
        return Result([say("missing", "No shipment has both an actual cost and a weight.")])
    out = [
        say(
            "calculated",
            f"{origin} to {destination}: {currency} "
            f"{Decimal(per_kg).quantize(Decimal('0.01'))} per kg over {count} shipments.",
        )
        for origin, destination, currency, per_kg, count in rows
    ]
    out.append(say("missing", "Currencies are listed separately and are not converted."))
    return Result(out)


def invoice_findings(context: Context, args: OptionalReference) -> Result:
    statement = (
        select(FreightInvoice, Carrier.name, FreightFlag)
        .join(Carrier, Carrier.id == FreightInvoice.carrier_id)
        .join(
            FreightFlag,
            (FreightFlag.invoice_id == FreightInvoice.id) & (FreightFlag.run == FreightInvoice.run),
        )
        .join(Document, Document.id == FreightInvoice.document_id)
        .where(FreightInvoice.organization_id == context.org_id, Document.status == "confirmed")
        .order_by(FreightInvoice.created_at.desc(), FreightFlag.position)
    )
    if args.reference:
        shipment = find_shipment(context, args.reference)
        if shipment is None:
            return _unknown(args.reference)
        statement = statement.where(FreightFlag.shipment_id == shipment.id)
    else:
        statement = statement.where(FreightInvoice.status != "approved")
    rows, total = paginate(context.db, statement, PageParams(1, SHOWN))
    if not total:
        return Result([say("calculated", "No open invoice finding.")])
    out = [say("calculated", f"{total} invoice findings.")]
    for invoice, carrier, flag in rows:
        link = Link("invoice", str(invoice.document_id), invoice.invoice_number)
        out.append(
            say(
                "fact",
                f"Invoice {invoice.invoice_number} from {carrier} "
                f"({_words(invoice.status)}): {flag.message}",
                link,
            )
        )
    return Result(out + _more(total, len(rows)))


def document_problems(context: Context, args: NoArgs) -> Result:
    statement = (
        documents.list_query(context)
        .where(Document.status.in_(("failed", "needs_review")))
        .order_by(Document.uploaded_at.desc(), Document.id)
    )
    rows, total = paginate(context.db, statement, PageParams(1, SHOWN))
    out = [say("calculated", f"{total} documents are waiting for a person.")]
    for document, _ in rows:
        reason = document.error or "read, waiting to be checked and confirmed"
        out.append(
            say(
                "fact",
                f"{document.filename}: {reason}.",
                Link("document", str(document.id), document.filename),
            )
        )
    incomplete = context.db.scalar(
        select(func.count()).select_from(
            documents.visible_sets(context).where(DocumentSet.shipment_id.is_(None)).subquery()
        )
    )
    out.append(say("calculated", f"{incomplete} document sets are not linked to a shipment."))
    return Result(out + _more(total, len(rows)))


def open_exceptions(context: Context, args: NoArgs) -> Result:
    rows, total = paginate(context.db, cases.open_cases(context), PageParams(1, SHOWN))
    out = [say("calculated", f"{total} exceptions are unresolved.")]
    now = datetime.now(UTC)
    for (item,) in rows:
        overdue = ", overdue" if item.due_at < now else ""
        out.append(
            say(
                "fact",
                f"{item.title} ({item.severity}, {_words(item.status)}{overdue}).",
                Link("exception", str(item.id), "open the case"),
            )
        )
    if total:
        first = rows[0][0]
        out.append(
            say(
                "recommendation",
                f"Start with “{first.title}”: it is due first.",
                Link("exception", str(first.id), "open the case"),
            )
        )
    needs = ("invoices:view",) if "invoices:view" in context.permissions else ()
    return Result(out + _more(total, len(rows)), needs=needs)


def operations_summary(context: Context, args: SummaryArgs) -> Result:
    # The state of everything on record now, and what happened in the period asked about.
    found = dashboard.build(context, repo.ShipmentFilters())
    counts, on_time = found.counts, found.on_time
    out = []
    if args.days:
        since = repo.today() - timedelta(days=args.days - 1)
        recent = Shipment.actual_delivery >= since
        created, delivered, measurable, in_time = context.db.execute(
            repo.visible(context).with_only_columns(
                func.count().filter(Shipment.created_at >= datetime.combine(since, time(), UTC)),
                func.count().filter(recent),
                func.count().filter(repo.MEASURABLE, recent),
                func.count().filter(repo.ON_TIME, recent),
            )
        ).one()
        out.append(
            say(
                "calculated",
                f"{created} shipments created and {delivered} delivered in the last "
                f"{args.days} days.",
            )
        )
        on_time = OnTime(
            rate=in_time / measurable if measurable else None,
            on_time=in_time,
            delivered=measurable,
        )
    out += [
        say("calculated", f"{counts.total} shipments on record."),
        say(
            "calculated",
            f"{counts.in_transit} in transit, {counts.delivered} delivered, "
            f"{counts.pending_pickup} awaiting pickup.",
        ),
        say(
            "calculated",
            f"{counts.delayed} delayed, {counts.at_risk} at risk, {counts.stale} with stale "
            f"tracking, {counts.exception} in exception.",
        ),
    ]
    if on_time.rate is None:
        out.append(say("missing", "No measurable delivery, so there is no on-time rate."))
    else:
        out.append(
            say(
                "calculated",
                f"{on_time.rate:.0%} delivered on time ({on_time.on_time} of {on_time.delivered}).",
            )
        )
    months = sorted({c.month for c in found.costs})[-3:]
    for cost in (c for c in found.costs if c.month in months):
        out.append(say("calculated", f"Actual cost {cost.month}: {cost.currency} {cost.amount}."))
    if counts.delayed or counts.at_risk:
        out.append(say("recommendation", "Review the delayed and at-risk shipments first."))
    return Result(out)


class QuestionArgs(Schema):
    question: str = Field(max_length=1000)


def find_procedures(context: Context, args: QuestionArgs) -> Result:
    found = knowledge.search(context, args.question, limit=3)
    if not found:
        return Result([say("missing", "No approved procedure covers this.")])
    return Result(
        [say("fact", f"{a.title}: {a.excerpt}", Link("article", str(a.id), a.title)) for a in found]
    )


class Tool(NamedTuple):
    agent: str
    title: str
    source: str
    permissions: tuple[str, ...]
    args: type[Schema]
    run: Callable[[Context, Any], Result]
    everywhere: bool = False  # needs access to all projects


_SHIPMENTS = "Shipment records and tracking events"

REGISTRY: dict[str, Tool] = {
    "shipment_status": Tool(
        "Tracking Agent", "Shipment status", _SHIPMENTS, ("shipments:view",),
        ReferenceArgs, shipment_status,
    ),
    "shipment_search": Tool(
        "Tracking Agent", "Shipments", _SHIPMENTS, ("shipments:view",),
        SearchArgs, shipment_search,
    ),
    "delay_risk": Tool(
        "Delay Risk Agent", "Delay risk", "Delay-risk rules", ("shipments:view",),
        NoArgs, delay_risk,
    ),
    "carrier_performance": Tool(
        "Carrier Intelligence Agent", "Carrier performance", "Delivery history",
        ("carriers:view", "shipments:view"), PlaceArgs, carrier_performance,
    ),
    "carrier_compare": Tool(
        "Carrier Intelligence Agent", "Carrier comparison", "Rate cards and delivery history",
        ("carriers:view", "shipments:view"), ReferenceArgs, carrier_compare,
    ),
    "route_costs": Tool(
        "Cost Optimization Agent", "Cost by route", "Actual shipment costs",
        ("shipments:view",), NoArgs, route_costs,
    ),
    "invoice_findings": Tool(
        "Invoice Audit Agent", "Invoice findings", "Freight invoice checks",
        ("invoices:view",), OptionalReference, invoice_findings, everywhere=True,
    ),
    "document_problems": Tool(
        "Document Agent", "Documents needing attention", "Uploaded documents",
        ("documents:view",), NoArgs, document_problems,
    ),
    "open_exceptions": Tool(
        "Exception Resolution Agent", "Unresolved exceptions", "Exception cases",
        ("exceptions:view",), NoArgs, open_exceptions,
    ),
    "find_procedures": Tool(
        "Knowledge Agent", "Approved procedures", "Procedure documents",
        ("knowledge:view",), QuestionArgs, find_procedures,
    ),
    "operations_summary": Tool(
        "Reporting Agent", "Operations summary", "Control Tower figures",
        ("dashboard:view", "shipments:view"), SummaryArgs, operations_summary,
    ),
}  # fmt: skip


def allowed(context: Context, tool: Tool) -> bool:
    return set(tool.permissions) <= context.permissions and not (
        tool.everywhere and context.project_ids is not None
    )
