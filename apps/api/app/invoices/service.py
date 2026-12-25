"""Freight invoice files and the records made from them."""

import re
from dataclasses import asdict
from dataclasses import fields as dataclass_fields
from datetime import UTC, date, datetime
from decimal import Decimal
from hashlib import sha256
from uuid import UUID, uuid4

from sqlalchemy import Select, delete, exists, select

from app.audit import service as audit
from app.carriers.models import Carrier
from app.documents import fields, files, samples
from app.documents import service as documents
from app.documents.models import Document
from app.documents.schemas import EditIn
from app.errors import AppError
from app.identity.deps import Context
from app.identity.models import Organization, User
from app.invoices import matching, rules
from app.invoices.models import (
    FreightAction,
    FreightFlag,
    FreightInvoice,
    FreightLine,
    FreightSection,
)
from app.invoices.schemas import (
    ActionOut,
    CarrierRef,
    ConfirmIn,
    FlagOut,
    InvoiceDetail,
    InvoiceUploadOut,
    LineOut,
    MatchIn,
    ReviewIn,
    SectionOut,
    ShipmentRef,
)
from app.pricing import service as pricing
from app.pricing.models import RateCard
from app.pricing.rules import LB_KG
from app.shipments import repository as shipment_repo
from app.shipments.models import Shipment

FROZEN = ("approved", "disputed")
ZERO = Decimal("0.00")


def of_files(context: Context) -> Select:
    """Every freight invoice file of the organization: the files that are in no document set."""
    return select(Document).where(
        Document.organization_id == context.org_id, Document.set_id.is_(None)
    )


def load(context: Context, invoice_id: UUID, *, lock: bool = False) -> Document:
    statement = of_files(context).where(Document.id == invoice_id)
    if lock:
        statement = statement.with_for_update().execution_options(populate_existing=True)
    document = context.db.scalar(statement)
    if document is None:
        raise AppError(404, "not_found", "Invoice not found")
    return document


def record_of(context: Context, document: Document) -> FreightInvoice | None:
    """The invoice made from the file, once it has been confirmed."""
    return context.db.scalar(
        select(FreightInvoice)
        .where(FreightInvoice.document_id == document.id)
        .execution_options(populate_existing=True)
    )


def require_open(invoice: FreightInvoice | None) -> None:
    if invoice is not None and invoice.status in FROZEN:
        raise AppError(409, "frozen", f"This invoice is {invoice.status} and can no longer change")


def lock(context: Context, invoice_id: UUID, version: int) -> Document:
    """The file, locked, if the caller saw its latest state and it may still change."""
    document = load(context, invoice_id, lock=True)
    require_open(record_of(context, document))
    if document.version != version:
        raise AppError(
            409,
            "version_conflict",
            "This invoice changed since you opened it. Reload and try again",
        )
    return document


def record(context: Context, invoice: FreightInvoice, action: str, note: str | None = None) -> None:
    """Note who did it: the history, and who may not approve."""
    context.db.add(
        FreightAction(
            organization_id=context.org_id,
            invoice_id=invoice.id,
            user_id=context.user.id,
            action=action,
            note=note,
        )
    )
    audit.log(context, action, "freight_invoice", invoice.document_id)


def open_record(
    context: Context, invoice_id: UUID, review_version: int
) -> tuple[Document, FreightInvoice]:
    """The confirmed invoice, locked, if the caller saw its latest state and it may change."""
    document = load(context, invoice_id, lock=True)
    invoice = record_of(context, document)
    require_open(invoice)
    if invoice is None or document.status != "confirmed":
        raise AppError(409, "not_ready", "Confirm the invoice's figures first")
    if invoice.version != review_version:
        raise AppError(
            409,
            "version_conflict",
            "This invoice changed since you opened it. Reload and try again",
        )
    return document, invoice


def reopen(invoice: FreightInvoice) -> None:
    """Something it was judged on changed: it goes back to review."""
    invoice.status = "in_review"
    invoice.version += 1
    invoice.recommendation = invoice.recommendation_note = None
    invoice.recommended_by = invoice.recommended_at = None


def sections_of(context: Context, invoice: FreightInvoice) -> list[FreightSection]:
    return list(
        context.db.scalars(
            select(FreightSection)
            .where(FreightSection.invoice_id == invoice.id)
            .order_by(FreightSection.position)
        )
    )


def lines_of(context: Context, invoice: FreightInvoice) -> list[FreightLine]:
    return list(
        context.db.scalars(
            select(FreightLine)
            .where(FreightLine.invoice_id == invoice.id)
            .order_by(FreightLine.position)
        )
    )


def flags_of(context: Context, invoice: FreightInvoice) -> list[FreightFlag]:
    """What the current run of checks found."""
    return list(
        context.db.scalars(
            select(FreightFlag)
            .where(FreightFlag.invoice_id == invoice.id, FreightFlag.run == invoice.run)
            .order_by(FreightFlag.position)
        )
    )


def _shipments(context: Context, sections: list[FreightSection]) -> dict[UUID, Shipment]:
    """The matched shipments that still exist."""
    wanted = [s.shipment_id for s in sections if s.shipment_id]
    found = context.db.scalars(shipment_repo.visible(context).where(Shipment.id.in_(wanted)))
    return {s.id: s for s in found}


def _price_facts(context: Context, shipment_id: UUID) -> rules.PriceFacts | None:
    price = pricing.latest_price(context.db, shipment_id)
    if price is None or price.superseded:
        return None
    card = context.db.get(RateCard, price.rate_card_id)
    surcharges = card.surcharges if card else []
    return rules.PriceFacts(
        id=price.id,
        currency=price.currency,
        chargeable_kg=Decimal(price.basis["chargeable_kg"]),
        lines=[(x["code"], x["label"], Decimal(x["amount"])) for x in price.lines],
        card_surcharges=[(s["name"], bool(s["always"])) for s in surcharges],
    )


def _facts(context: Context, shipment: Shipment) -> rules.ShipmentFacts:
    return rules.ShipmentFacts(
        id=shipment.id,
        reference=shipment.reference,
        carrier_id=shipment.carrier_id,
        cancelled=shipment.status == "cancelled",
        price=_price_facts(context, shipment.id),
    )


def _others(context: Context, invoice: FreightInvoice, shipment_ids: list[UUID]) -> rules.Others:
    """Whether this invoice was sent before, and what invoices not disputed already bill."""
    others = (
        FreightInvoice.organization_id == context.org_id,
        FreightInvoice.id != invoice.id,
    )
    duplicate = context.db.scalar(
        select(
            exists().where(
                *others,
                FreightInvoice.carrier_id == invoice.carrier_id,
                FreightInvoice.number_key == invoice.number_key,
            )
        )
    )
    rows = context.db.execute(
        select(FreightSection.shipment_id, FreightLine.charge_key, FreightInvoice.invoice_number)
        .join(FreightLine, FreightLine.section_id == FreightSection.id)
        .join(FreightInvoice, FreightInvoice.id == FreightSection.invoice_id)
        .where(
            *others,
            FreightInvoice.status != "disputed",
            FreightSection.shipment_id.in_(shipment_ids),
        )
        .order_by(FreightInvoice.created_at.desc())
    )
    billed = {(s, key): number for s, key, number in rows if s is not None}
    return rules.Others(bool(duplicate), billed)


def findings(context: Context, invoice: FreightInvoice) -> list[rules.Finding]:
    """What the checks say now. Stores nothing."""
    context.db.flush()
    sections, lines = sections_of(context, invoice), lines_of(context, invoice)
    found = _shipments(context, sections)
    facts = {shipment_id: _facts(context, s) for shipment_id, s in found.items()}

    def charges(section_id: UUID | None) -> list[rules.Line]:
        return [
            rules.Line(x.row_id, x.name, x.kind, x.amount)
            for x in lines
            if x.section_id == section_id
        ]

    given = rules.Invoice(
        carrier_id=invoice.carrier_id,
        currency=invoice.currency,
        tax=invoice.tax,
        total=invoice.total,
        sections=[
            rules.Section(
                row=s.row_id,
                shipment=facts.get(s.shipment_id) if s.shipment_id else None,
                ambiguous=s.problem == "ambiguous",
                billed_kg=s.billed_kg,
                lines=charges(s.id),
            )
            for s in sections
        ],
        loose=charges(None),
    )
    organization = context.db.get_one(Organization, context.org_id)
    tolerance = Decimal(organization.settings.get("freight_tolerance", "1.00"))
    return rules.check(given, _others(context, invoice, list(facts)), tolerance)


def as_finding(flag: FreightFlag) -> rules.Finding:
    return rules.Finding(**{f.name: getattr(flag, f.name) for f in dataclass_fields(rules.Finding)})


def run_checks(context: Context, invoice: FreightInvoice) -> None:
    """Store a new run of flags. A judgement follows a flag only if nothing about it changed."""
    # One check at a time per carrier, so two copies of an invoice cannot both look first.
    # Not a full lock: saving an invoice already holds the weaker one every reference takes.
    context.db.scalar(
        select(Carrier.id).where(Carrier.id == invoice.carrier_id).with_for_update(key_share=True)
    )
    judged = [(as_finding(f), f) for f in flags_of(context, invoice) if f.judgement]
    current = findings(context, invoice)
    invoice.run += 1
    for position, finding in enumerate(current):
        earlier = next((flag for was, flag in judged if was == finding), None)
        context.db.add(
            FreightFlag(
                organization_id=context.org_id,
                invoice_id=invoice.id,
                run=invoice.run,
                position=position,
                judgement=earlier.judgement if earlier else None,
                note=earlier.note if earlier else None,
                judged_by=earlier.judged_by if earlier else None,
                judged_at=earlier.judged_at if earlier else None,
                **asdict(finding),
            )
        )
    sections = sections_of(context, invoice)
    found = _shipments(context, sections)
    for section in sections:
        price = _price_facts(context, section.shipment_id) if section.shipment_id in found else None
        usable = price is not None and price.currency == invoice.currency
        section.expected = sum((x[2] for x in price.lines), ZERO) if price and usable else None
    context.db.flush()


def _match(context: Context, invoice: FreightInvoice) -> None:
    """Match the sections nobody matched by hand, and drop matches to deleted shipments."""
    sections = sections_of(context, invoice)
    found = _shipments(context, sections)
    for section in sections:
        if section.manual and (section.shipment_id is None or section.shipment_id in found):
            continue
        shipment, ambiguous = matching.find(
            context, invoice.carrier_id, section.tracking_number, section.reference
        )
        section.manual = False
        section.shipment_id = shipment.id if shipment else None
        section.problem = "ambiguous" if ambiguous else None


def _billed_kg(row: dict) -> Decimal | None:
    if row["billed_weight"] is None:
        return None
    return Decimal(row["billed_weight"]) * (LB_KG if row["weight_unit"] == "lb" else 1)


def _rebuild(context: Context, invoice: FreightInvoice, data: dict) -> None:
    """Replace the sections and lines with those just confirmed, keeping matches made by hand
    where a section still names the same shipment."""
    by_hand = {
        (s.row_id, s.tracking_number, s.reference): s.shipment_id
        for s in sections_of(context, invoice)
        if s.manual
    }
    context.db.execute(delete(FreightLine).where(FreightLine.invoice_id == invoice.id))
    context.db.execute(delete(FreightSection).where(FreightSection.invoice_id == invoice.id))
    own = {"organization_id": context.org_id, "invoice_id": invoice.id}
    section_ids: dict[str, UUID] = {}
    for position, row in enumerate(data["shipments"]):
        named = (row["id"], row["tracking_number"], row["reference"])
        section = FreightSection(
            **own,
            id=uuid4(),
            row_id=row["id"],
            position=position,
            tracking_number=row["tracking_number"],
            reference=row["reference"],
            billed_kg=_billed_kg(row),
            manual=named in by_hand,
            shipment_id=by_hand.get(named),
        )
        context.db.add(section)
        section_ids[row["id"]] = section.id
    context.db.flush()
    for position, row in enumerate(data["charges"]):
        context.db.add(
            FreightLine(
                **own,
                section_id=section_ids.get(row["shipment"]),
                row_id=row["id"],
                position=position,
                name=row["name"],
                charge_key=rules.line_key(row["kind"], row["name"]),
                kind=row["kind"],
                amount=Decimal(row["amount"]),
            )
        )
    context.db.flush()


def confirm(context: Context, invoice_id: UUID, body: ConfirmIn) -> InvoiceDetail:
    document = lock(context, invoice_id, body.version)
    apply_confirm(context, document, body.carrier_id)
    return _finish(context, document)


def apply_confirm(context: Context, document: Document, carrier_id: UUID | None) -> FreightInvoice:
    """Make the invoice from a locked file's figures, match and check it. Commits nothing."""
    if document.status != "needs_review":
        raise AppError(409, "not_ready", "There is nothing to confirm on this invoice")
    parts = documents.read_parts(context, document)
    if parts["missing"] or parts["unchecked"]:
        raise AppError(
            409, "incomplete", "Fill in the missing fields and check the doubtful ones first"
        )
    data = document.data
    assert data is not None
    invoice = record_of(context, document)
    # A choice made before stands until the name on the invoice is corrected.
    if not carrier_id and invoice and invoice.carrier_name == data["carrier_name"]:
        carrier_id = invoice.carrier_id
    if carrier_id:
        carrier = context.db.scalar(
            select(Carrier).where(
                Carrier.id == carrier_id, Carrier.organization_id == context.org_id
            )
        )
        if carrier is None:
            raise AppError(404, "not_found", "Carrier not found")
    else:
        carrier = matching.carrier_for(context, data["carrier_name"])
        if carrier is None:
            raise AppError(422, "carrier_required", "Choose which carrier sent this invoice")
    document.status = "confirmed"
    document.confirmed_by, document.confirmed_at = context.user.id, datetime.now(UTC)
    values = {
        "carrier_id": carrier.id,
        "carrier_name": data["carrier_name"],
        "invoice_number": data["invoice_number"],
        "number_key": re.sub(r"[\W_]+", "", data["invoice_number"]).casefold(),
        "invoice_date": date.fromisoformat(data["invoice_date"]),
        "currency": data["currency"],
        "tax": None if data["tax"] is None else Decimal(data["tax"]),
        "total": Decimal(data["total"]),
    }
    if invoice is None:
        invoice = FreightInvoice(
            organization_id=context.org_id,
            document_id=document.id,
            version=1,
            run=0,
            **values,
        )
        context.db.add(invoice)
    else:
        for name, value in values.items():
            setattr(invoice, name, value)
        reopen(invoice)
    context.db.flush()
    _rebuild(context, invoice, data)
    _match(context, invoice)
    record(context, invoice, "confirmed")
    run_checks(context, invoice)
    return invoice


def match(context: Context, invoice_id: UUID, row: str, body: MatchIn) -> InvoiceDetail:
    _, invoice = open_record(context, invoice_id, body.review_version)
    section = next((s for s in sections_of(context, invoice) if s.row_id == row), None)
    if section is None:
        raise AppError(404, "not_found", "The invoice has no such section")
    if body.shipment_id is not None:
        statement = shipment_repo.visible(context).where(Shipment.id == body.shipment_id)
        if context.db.scalar(statement) is None:
            raise AppError(404, "not_found", "Shipment not found")
    section.shipment_id, section.manual, section.problem = body.shipment_id, True, None
    reopen(invoice)
    _match(context, invoice)
    record(context, invoice, "matched")
    run_checks(context, invoice)
    out = detail(context, invoice_id)
    context.db.commit()
    return out


def recheck(context: Context, invoice_id: UUID, body: ReviewIn) -> InvoiceDetail:
    _, invoice = open_record(context, invoice_id, body.review_version)
    reopen(invoice)
    _match(context, invoice)
    record(context, invoice, "rechecked")
    run_checks(context, invoice)
    out = detail(context, invoice_id)
    context.db.commit()
    return out


def _line_out(line: FreightLine) -> LineOut:
    return LineOut(row=line.row_id, name=line.name, kind=line.kind, amount=line.amount)


def _figures(context: Context, invoice: FreightInvoice) -> dict:
    """The confirmed invoice: who sent it, what it bills and what the checks found."""
    carrier = context.db.get_one(Carrier, invoice.carrier_id)
    sections, lines = sections_of(context, invoice), lines_of(context, invoice)
    found = _shipments(context, sections)
    billed: dict[UUID, Decimal] = {
        s.id: sum((x.amount for x in lines if x.section_id == s.id), ZERO) for s in sections
    }
    out, shown = [], set()
    for s in sections:
        shipment = found.get(s.shipment_id) if s.shipment_id else None
        first = shipment is not None and shipment.id not in shown
        expected = s.expected if first else None
        difference = None
        if shipment is not None and first:
            shown.add(shipment.id)
            if expected is not None:
                all_of_it = sum(billed[o.id] for o in sections if o.shipment_id == shipment.id)
                difference = all_of_it - expected
        out.append(
            SectionOut(
                row=s.row_id,
                tracking_number=s.tracking_number,
                reference=s.reference,
                shipment=ShipmentRef(id=shipment.id, reference=shipment.reference)
                if shipment
                else None,
                billed=billed[s.id],
                expected=expected,
                difference=difference,
                lines=[_line_out(x) for x in lines if x.section_id == s.id],
            )
        )
    flags = flags_of(context, invoice)
    names = dict(
        context.db.execute(
            select(User.id, User.full_name).where(User.id.in_([f.judged_by for f in flags]))
        ).all()
    )
    return {
        "carrier": CarrierRef(id=carrier.id, name=carrier.name),
        "invoice_number": invoice.invoice_number,
        "currency": invoice.currency,
        "tax": invoice.tax,
        "total": invoice.total,
        "sections": out,
        "loose": [_line_out(x) for x in lines if x.section_id is None],
        "flags": [
            FlagOut(
                **{name: getattr(f, name) for name in FlagOut.model_fields if name != "judged_by"},
                judged_by=names.get(f.judged_by) if f.judged_by else None,
            )
            for f in flags
        ],
    }


def _actions(context: Context, invoice: FreightInvoice) -> list[ActionOut]:
    rows = context.db.execute(
        select(FreightAction.action, User.full_name, FreightAction.note, FreightAction.at)
        .outerjoin(User, User.id == FreightAction.user_id)
        .where(
            FreightAction.organization_id == context.org_id,
            FreightAction.invoice_id == invoice.id,
        )
        .order_by(FreightAction.at)
    )
    return [ActionOut(action=a, by=by, note=note, at=at) for a, by, note, at in rows]


def _review(context: Context, document: Document, invoice: FreightInvoice) -> dict:
    from app.invoices import review  # review builds on this module

    recommender, decider = review.names(context, invoice.recommended_by, invoice.decided_by)
    disputed = invoice.status == "disputed"
    return {
        "recommendation": invoice.recommendation,
        "recommendation_note": invoice.recommendation_note,
        "recommended_by": recommender,
        "returned_note": invoice.returned_note,
        "decided_by": decider,
        "decided_at": invoice.decided_at,
        "can_decide": review.can_decide(context, document, invoice),
        "dispute_summary": review.dispute_summary(context, invoice) if disputed else None,
        "actions": _actions(context, invoice),
    }


def detail(context: Context, invoice_id: UUID) -> InvoiceDetail:
    context.db.flush()
    document = load(context, invoice_id)
    invoice = record_of(context, document)
    confirmed = invoice is not None and document.status == "confirmed"
    return InvoiceDetail(
        id=document.id,
        filename=document.filename,
        content_type=document.content_type,
        status=invoice.status if invoice and confirmed else document.status,
        error=document.error,
        uploaded_at=document.uploaded_at,
        version=document.version,
        review_version=invoice.version if invoice else None,
        **(_figures(context, invoice) if invoice else {}),
        **(_review(context, document, invoice) if invoice else {}),
        **documents.read_parts(context, document),
    )


def _finish(context: Context, document: Document) -> InvoiceDetail:
    document.version += 1
    out = detail(context, document.id)
    context.db.commit()
    return out


def upload(context: Context, filename: str, content: bytes) -> InvoiceUploadOut:
    name, content_type = documents.check_file(filename, content)
    documents.scan_file(context, name, content)
    digest = sha256(content).hexdigest()
    duplicate = context.db.scalar(
        select(
            exists().where(
                Document.organization_id == context.org_id,
                Document.sha256 == digest,
                Document.set_id.is_(None),
            )
        )
    )
    document = Document(
        organization_id=context.org_id,
        set_id=None,
        doc_type=samples.FREIGHT,
        filename=name,
        content_type=content_type,
        size_bytes=len(content),
        sha256=digest,
        uploaded_by=context.user.id,
    )
    with documents.stored(context, document, content):
        out = InvoiceUploadOut(id=document.id, duplicate=bool(duplicate))
    return out


def file_of(context: Context, invoice_id: UUID) -> tuple[Document, bytes]:
    document = load(context, invoice_id)
    try:
        return document, files.read(document.storage_key)
    except FileNotFoundError:
        raise AppError(404, "file_missing", "The stored file could not be found") from None


def edit(context: Context, invoice_id: UUID, body: EditIn) -> InvoiceDetail:
    document = lock(context, invoice_id, body.version)
    if not documents.apply_edit(context, document, body):
        return detail(context, invoice_id)
    if invoice := record_of(context, document):
        reopen(invoice)
    return _finish(context, document)


def enter_by_hand(context: Context, invoice_id: UUID, version: int) -> InvoiceDetail:
    document = lock(context, invoice_id, version)
    if document.status != "failed":
        raise AppError(409, "not_ready", "Only a file that could not be read is typed in by hand")
    document.data = fields.clean(samples.FREIGHT, {})
    document.status, document.error, document.checked = "needs_review", None, []
    audit.log(context, "enter_by_hand", "document", document.id)
    return _finish(context, document)


def retry(context: Context, invoice_id: UUID, version: int) -> InvoiceDetail:
    document = lock(context, invoice_id, version)
    documents.requeue(context, document)
    return _finish(context, document)


def remove(context: Context, invoice_id: UUID) -> None:
    document = load(context, invoice_id, lock=True)
    require_open(record_of(context, document))
    key = document.storage_key
    audit.log(
        context, "delete", "freight_invoice", document.id, before={"filename": document.filename}
    )
    context.db.execute(delete(Document).where(Document.id == document.id))
    context.db.commit()
    files.remove(key)  # after the commit, so a failed delete keeps the file
