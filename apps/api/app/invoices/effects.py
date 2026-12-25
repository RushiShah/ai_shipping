"""What invoices show elsewhere: shipment costs, the list, the export and the shipment page."""

from decimal import Decimal
from uuid import UUID

from sqlalchemy import Select, case, func, select

from app.carriers.models import Carrier
from app.documents.models import Document
from app.errors import AppError
from app.identity.deps import Context
from app.importexport import csv_io
from app.invoices import service
from app.invoices.models import FreightFlag, FreightInvoice, FreightLine, FreightSection
from app.invoices.schemas import InvoiceRow, ShipmentInvoiceOut
from app.pagination import Page, PageParams, paginate
from app.shipments import service as shipments
from app.shipments.models import Shipment, ShipmentCost


def record_actual(context: Context, invoice: FreightInvoice) -> None:
    """Set each billed shipment's actual cost to what approved invoices bill it, without tax.
    A figure a person entered is left alone."""
    context.db.flush()
    billed = sorted({s.shipment_id for s in service.sections_of(context, invoice) if s.shipment_id})
    for shipment_id in billed:  # in a fixed order, so two approvals cannot deadlock
        # Not a full lock: rows that only point at the shipment can still be written.
        shipment = context.db.scalar(
            select(Shipment)
            .where(Shipment.id == shipment_id)
            .with_for_update(key_share=True)
            .execution_options(populate_existing=True)
        )
        assert shipment is not None  # an approved section's shipment passed the checks
        total = context.db.scalar(
            select(func.sum(FreightLine.amount))
            .join(FreightSection, FreightSection.id == FreightLine.section_id)
            .join(FreightInvoice, FreightInvoice.id == FreightSection.invoice_id)
            .where(
                FreightSection.shipment_id == shipment_id,
                FreightInvoice.status == "approved",
                FreightInvoice.currency == invoice.currency,
            )
        )
        if total is None:
            continue
        cost = context.db.scalar(
            select(ShipmentCost)
            .where(
                ShipmentCost.shipment_id == shipment_id,
                ShipmentCost.kind == "actual",
                ShipmentCost.currency == invoice.currency,
            )
            .execution_options(populate_existing=True)
        )
        if cost is None:
            shipment.version += 1  # a costs form opened before this is now out of date
            context.db.add(
                ShipmentCost(
                    organization_id=context.org_id,
                    shipment_id=shipment_id,
                    kind="actual",
                    currency=invoice.currency,
                    amount=total,
                    source="invoice",
                )
            )
        elif cost.source == "invoice" and cost.amount != total:
            shipment.version += 1
            cost.amount = total
    context.db.flush()


def _status():
    """The file's state until it is confirmed, then the invoice's."""
    return case(
        (Document.status != "confirmed", Document.status),
        else_=func.coalesce(FreightInvoice.status, Document.status),
    )


def _query(context: Context, status: str | None, carrier_id: UUID | None) -> Select:
    flags = (
        select(func.count())
        .where(FreightFlag.invoice_id == FreightInvoice.id, FreightFlag.run == FreightInvoice.run)
        .correlate(FreightInvoice)
        .scalar_subquery()
    )
    statement = (
        service.of_files(context)
        .outerjoin(FreightInvoice, FreightInvoice.document_id == Document.id)
        .outerjoin(Carrier, Carrier.id == FreightInvoice.carrier_id)
        .add_columns(FreightInvoice, Carrier.name, _status(), flags)
    )
    if status:
        statement = statement.where(_status() == status)
    if carrier_id:
        statement = statement.where(FreightInvoice.carrier_id == carrier_id)
    return statement.order_by(Document.uploaded_at.desc(), Document.id)


def _row(document: Document, invoice, carrier: str | None, status: str, flags: int) -> InvoiceRow:
    data = document.data or {}
    total = invoice.total if invoice else data.get("total")
    return InvoiceRow(
        id=document.id,
        filename=document.filename,
        invoice_number=invoice.invoice_number if invoice else data.get("invoice_number"),
        carrier_name=carrier or data.get("carrier_name"),
        total=None if total is None else Decimal(total),
        currency=invoice.currency if invoice else data.get("currency"),
        status=status,
        flag_count=flags or 0,
        uploaded_at=document.uploaded_at,
    )


def list_invoices(
    context: Context, status: str | None, carrier_id: UUID | None, params: PageParams
) -> Page[InvoiceRow]:
    rows, total = paginate(context.db, _query(context, status, carrier_id), params)
    return Page(
        items=[_row(*row) for row in rows],
        total=total,
        page=params.page,
        page_size=params.page_size,
    )


HEADINGS = (
    "invoice number",
    "carrier",
    "status",
    "shipment",
    "flag",
    "billed",
    "expected",
    "currency",
    "judgement",
    "note",
)


def export(context: Context, status: str | None, carrier_id: UUID | None) -> bytes:
    """One row for each thing the checks found."""
    found = (
        _query(context, status, carrier_id)
        .join(
            FreightFlag,
            (FreightFlag.invoice_id == FreightInvoice.id) & (FreightFlag.run == FreightInvoice.run),
        )
        .outerjoin(Shipment, Shipment.id == FreightFlag.shipment_id)
        .add_columns(FreightFlag, Shipment.reference)
        .order_by(FreightFlag.position)
        .limit(csv_io.MAX_EXPORT + 1)
    )
    rows = context.db.execute(found).all()
    if len(rows) > csv_io.MAX_EXPORT:
        raise AppError(
            422, "too_many_rows", f"Narrow the filters: the limit is {csv_io.MAX_EXPORT} rows"
        )

    def money(value: Decimal | None) -> str:
        return "" if value is None else f"{value:.2f}"

    table: list[list[object]] = [list(HEADINGS)]
    for _, invoice, carrier, state, _, flag, reference in rows:
        kg = flag.kind == "weight_above"
        table.append(
            [
                invoice.invoice_number,
                carrier,
                state,
                reference,
                flag.kind,
                f"{flag.billed} kg" if kg else money(flag.billed),
                f"{flag.expected} kg" if kg else money(flag.expected),
                invoice.currency,
                flag.judgement,
                flag.note,
            ]
        )
    return csv_io.write_csv(table)


def for_shipment(context: Context, shipment_id: UUID) -> list[ShipmentInvoiceOut]:
    shipment = shipments.load(context, shipment_id)
    rows = context.db.execute(
        select(
            Document.id,
            FreightInvoice.invoice_number,
            _status(),
            func.coalesce(func.sum(FreightLine.amount), 0),
            FreightInvoice.currency,
        )
        .select_from(FreightSection)
        .join(FreightInvoice, FreightInvoice.id == FreightSection.invoice_id)
        .join(Document, Document.id == FreightInvoice.document_id)
        .outerjoin(FreightLine, FreightLine.section_id == FreightSection.id)
        .where(
            FreightSection.shipment_id == shipment.id,
            FreightSection.organization_id == context.org_id,
        )
        .group_by(Document.id, FreightInvoice.id)
        .order_by(FreightInvoice.created_at)
    )
    return [
        ShipmentInvoiceOut(
            id=i, invoice_number=number, status=state, amount=amount, currency=currency
        )
        for i, number, state, amount, currency in rows
    ]
