"""One builder per report. Each reads under the caller's own permissions and project scope
and returns plain text rows; totals are computed from the same rows."""

from collections import Counter, defaultdict
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal

from sqlalchemy import Select, func, select

from app.carriers.models import Carrier
from app.errors import AppError
from app.identity.deps import Context
from app.invoices.models import FreightFlag, FreightInvoice
from app.operations import service as cases
from app.operations.models import ShipmentException
from app.reports.schemas import Filters
from app.shipments import repository as repo
from app.shipments.models import Shipment, ShipmentCost

MAX_ROWS = 5000


@dataclass
class Table:
    columns: list[str]
    rows: list[list[str]]
    summary: list[str]
    truncated: bool = False


def _text(value) -> str:
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.astimezone(UTC).strftime("%Y-%m-%d %H:%M")
    return value.isoformat() if isinstance(value, date) else str(value)


def _row(*values) -> list[str]:
    return [_text(v) for v in values]


def _words(value: str) -> str:
    return value.replace("_", " ")


def _between(statement: Select, column, filters: Filters) -> Select:
    """Whole days in UTC, both ends included."""
    if filters.date_from:
        statement = statement.where(column >= datetime.combine(filters.date_from, time(), UTC))
    if filters.date_to:
        after = filters.date_to + timedelta(days=1)
        statement = statement.where(column < datetime.combine(after, time(), UTC))
    return statement


def _shipments_query(context: Context, filters: Filters) -> Select:
    statement = _between(repo.visible(context), Shipment.created_at, filters)
    for column, value in (
        (Shipment.project_id, filters.project_id),
        (Shipment.carrier_id, filters.carrier_id),
        (Shipment.status, filters.status),
        (Shipment.mode, filters.mode),
    ):
        if value is not None:
            statement = statement.where(column == value)
    return statement


def _capped(rows: list) -> tuple[list, bool]:
    return rows[:MAX_ROWS], len(rows) > MAX_ROWS


def _carrier_names(context: Context) -> dict:
    return dict(context.db.execute(select(Carrier.id, Carrier.name)).all())


def shipments(context: Context, filters: Filters) -> Table:
    query = _shipments_query(context, filters)
    found, truncated = _capped(
        list(context.db.scalars(query.order_by(Shipment.reference).limit(MAX_ROWS + 1)))
    )
    names = _carrier_names(context)
    rows = [
        _row(
            s.reference,
            _words(s.status),
            s.mode,
            f"{s.origin_city}, {s.origin_country}",
            f"{s.destination_city}, {s.destination_country}",
            names.get(s.carrier_id),
            s.planned_pickup,
            s.estimated_delivery,
            s.actual_delivery,
        )
        for s in found
    ]
    statuses = Counter(_words(s.status) for s in found)
    summary = [f"{len(rows)} shipments."]
    if statuses:
        summary.append(", ".join(f"{n} {name}" for name, n in statuses.most_common()) + ".")
    columns = [
        "Reference", "Status", "Mode", "Origin", "Destination", "Carrier", "Planned pickup",
        "Estimated delivery", "Delivered",
    ]  # fmt: skip
    return Table(columns, rows, summary, truncated)


def carriers(context: Context, filters: Filters) -> Table:
    base = _shipments_query(context, filters).where(Shipment.carrier_id.is_not(None))
    counted = context.db.execute(
        base.with_only_columns(
            Shipment.carrier_id,
            func.count(),
            func.count().filter(Shipment.status == "delivered"),
            func.count().filter(repo.ON_TIME),
            func.count().filter(repo.MEASURABLE),
        ).group_by(Shipment.carrier_id)
    ).all()
    names = _carrier_names(context)
    rows, rates = [], []
    for carrier_id, total, delivered, on_time, measurable in counted:
        name = names.get(carrier_id, "Unknown")
        share = f"{on_time / measurable:.0%}" if measurable else "not measurable"
        rows.append(_row(name, total, delivered, on_time, share))
        if measurable:
            rates.append((on_time / measurable, measurable, name))
    rows.sort()
    summary = [f"{len(rows)} carriers with shipments."]
    if rates:
        rate, measured, name = max(rates)
        summary.append(f"Best on time: {name}, {rate:.0%} of {measured} measurable deliveries.")
    else:
        summary.append("No delivery can be measured against an estimate.")
    return Table(["Carrier", "Shipments", "Delivered", "On time", "On-time rate"], rows, summary)


def costs(context: Context, filters: Filters) -> Table:
    ids = _shipments_query(context, filters).with_only_columns(Shipment.id)
    found, truncated = _capped(
        list(
            context.db.execute(
                select(Shipment, ShipmentCost)
                .join(ShipmentCost, ShipmentCost.shipment_id == Shipment.id)
                .where(Shipment.id.in_(ids))
                .order_by(Shipment.reference, ShipmentCost.kind, ShipmentCost.currency)
                .limit(MAX_ROWS + 1)
            )
        )
    )
    names = _carrier_names(context)
    totals: dict[tuple[str, str], Decimal] = defaultdict(Decimal)
    rows = []
    for shipment, cost in found:
        totals[cost.currency, cost.kind] += cost.amount
        rows.append(
            _row(
                shipment.reference,
                names.get(shipment.carrier_id),
                f"{shipment.origin_city} to {shipment.destination_city}",
                cost.kind,
                cost.amount,
                cost.currency,
            )
        )
    summary = [
        f"Total {kind}: {currency} {amount}." for (currency, kind), amount in sorted(totals.items())
    ] or ["No costs are recorded."]
    columns = ["Reference", "Carrier", "Route", "Kind", "Amount", "Currency"]
    return Table(columns, rows, summary, truncated)


def invoices(context: Context, filters: Filters) -> Table:
    if context.project_ids is not None:  # an invoice can bill shipments of any project
        raise AppError(403, "forbidden", "Invoice reports need access to all projects")
    query = select(FreightInvoice).where(FreightInvoice.organization_id == context.org_id)
    if filters.date_from:
        query = query.where(FreightInvoice.invoice_date >= filters.date_from)
    if filters.date_to:
        query = query.where(FreightInvoice.invoice_date <= filters.date_to)
    if filters.carrier_id:
        query = query.where(FreightInvoice.carrier_id == filters.carrier_id)
    if filters.status:
        query = query.where(FreightInvoice.status == filters.status)
    found, truncated = _capped(
        list(
            context.db.scalars(
                query.order_by(FreightInvoice.invoice_date, FreightInvoice.id).limit(MAX_ROWS + 1)
            )
        )
    )
    flags = dict(
        context.db.execute(
            select(FreightFlag.invoice_id, func.count())
            .join(FreightInvoice, FreightInvoice.id == FreightFlag.invoice_id)
            .where(FreightFlag.run == FreightInvoice.run)
            .group_by(FreightFlag.invoice_id)
        ).all()
    )
    totals: dict[str, Decimal] = defaultdict(Decimal)
    rows = []
    for invoice in found:
        totals[invoice.currency] += invoice.total
        rows.append(
            _row(
                invoice.invoice_number,
                invoice.carrier_name,
                invoice.invoice_date,
                invoice.currency,
                invoice.total,
                _words(invoice.status),
                flags.get(invoice.id, 0),
            )
        )
    summary = [f"{len(rows)} invoices, {sum(flags.get(i.id, 0) for i in found)} findings."]
    summary += [f"Billed {currency} {amount}." for currency, amount in sorted(totals.items())]
    columns = ["Invoice", "Carrier", "Date", "Currency", "Total", "Status", "Findings"]
    return Table(columns, rows, summary, truncated)


def exceptions(context: Context, filters: Filters) -> Table:
    query = _between(cases.visible(context), ShipmentException.opened_at, filters)
    if filters.project_id:
        query = query.where(ShipmentException.project_id == filters.project_id)
    if filters.status:
        query = query.where(ShipmentException.status == filters.status)
    found, truncated = _capped(
        list(
            context.db.scalars(
                query.order_by(ShipmentException.opened_at.desc(), ShipmentException.id).limit(
                    MAX_ROWS + 1
                )
            )
        )
    )
    rows = [
        _row(
            c.title,
            _words(c.category),
            c.severity,
            _words(c.status),
            c.opened_at,
            c.due_at,
            c.resolved_at,
        )
        for c in found
    ]
    now = datetime.now(UTC)
    unresolved = [c for c in found if c.resolved_at is None]
    summary = [
        f"{len(rows)} cases, {len(unresolved)} unresolved, "
        f"{sum(c.due_at < now for c in unresolved)} overdue."
    ]
    columns = ["Case", "Kind", "Severity", "Status", "Opened", "Due", "Resolved"]
    return Table(columns, rows, summary, truncated)


@dataclass(frozen=True)
class Report:
    title: str
    permission: str
    filters: frozenset[str]
    build: Callable[[Context, Filters], Table]


_SHIPMENT_FILTERS = frozenset(Filters.model_fields)

REPORTS: dict[str, Report] = {
    "shipments": Report("Shipment report", "shipments:view", _SHIPMENT_FILTERS, shipments),
    "carriers": Report("Carrier report", "carriers:view", _SHIPMENT_FILTERS, carriers),
    "costs": Report("Cost report", "shipments:view", _SHIPMENT_FILTERS, costs),
    "invoices": Report(
        "Invoice report",
        "invoices:view",
        frozenset({"date_from", "date_to", "carrier_id", "status"}),
        invoices,
    ),
    "exceptions": Report(
        "Exception report",
        "exceptions:view",
        frozenset({"date_from", "date_to", "project_id", "status"}),
        exceptions,
    ),
}
