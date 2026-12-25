"""Seeded carrier invoices, one in each state and between them every kind of flag.

They bill fixed shipments of one invented carrier, so their figures and those of the two
uploadable sample files do not depend on anything else in the demo data.
"""

from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from hashlib import sha256
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.carriers.models import Carrier, CarrierService
from app.demo import logistics
from app.documents import fields, files, samples
from app.documents.extraction import MockExtractor
from app.documents.models import Document, DocumentExtraction
from app.identity import repository as identity
from app.identity.deps import Context
from app.identity.models import Project, User
from app.identity.permissions import ROLE_TEMPLATES
from app.invoices import review, service
from app.pricing import service as pricing
from app.pricing.schemas import RateCardIn
from app.shipments import service as shipments
from app.shipments.models import Shipment, StatusHistory
from app.shipments.repository import today
from app.shipments.schemas import ShipmentIn

# Only the demo organization that has these users gets invoices.
FINANCE, ADMIN = "finance@northwind.example", "org_admin@northwind.example"
CODE = "NTC"
# Billed by the two sample files a person can upload, so no seeded invoice bills them.
UPLOADABLE = (1, 2)


def _tracking(number: int) -> str:
    return f"{CODE}{number:09d}"


def _context(db: Session, org_id: UUID, email: str, template: str) -> Context | None:
    user = db.scalar(select(User).where(User.email == email))
    membership = identity.membership_for(db, org_id, user.id) if user else None
    if user is None or membership is None:
        return None
    return Context(db, user, org_id, membership, ROLE_TEMPLATES[template], None)


def _carrier(context: Context) -> tuple[Carrier, CarrierService]:
    db = context.db
    carrier = Carrier(
        organization_id=context.org_id,
        name=samples.CARRIER,
        code=CODE,
        modes=["road"],
        data_origin="seed",
    )
    db.add(carrier)
    db.flush()
    road = CarrierService(
        organization_id=context.org_id,
        carrier_id=carrier.id,
        name="Contract Road",
        mode="road",
        service_level="standard",
        transit_days=5,
    )
    db.add(road)
    db.flush()
    pricing.add_card(
        context,
        RateCardIn(
            carrier_service_id=road.id,
            origin_country="IN",
            destination_country="NL",
            currency="USD",
            valid_from=today() - timedelta(days=365),
            valid_to=today() + timedelta(days=365),
            minimum_charge=Decimal("50"),
            bands=[{"up_to_kg": None, "per_kg": "5.00"}],
            surcharges=[
                {"name": "Fuel", "kind": "percent", "value": "10", "always": True},
                {"name": "Remote area", "kind": "fixed", "value": "25", "always": False},
            ],
        ),
        origin="seed",
    )
    return carrier, road


def _history(context: Context, shipment: Shipment, scenario: str, delivered: date) -> None:
    """Give the shipment the past its status implies: a day between steps, ending on the day
    it was delivered."""
    steps = ["draft", *logistics.PATHS[scenario]]
    end = datetime.combine(delivered, time(14), UTC)
    context.db.execute(delete(StatusHistory).where(StatusHistory.shipment_id == shipment.id))
    previous = None
    for days_before, to in zip(range(len(steps) - 1, -1, -1), steps, strict=True):
        context.db.add(
            StatusHistory(
                organization_id=context.org_id,
                shipment_id=shipment.id,
                from_status=previous,
                to_status=to,
                changed_at=end - timedelta(days=days_before),
                source="seed",
            )
        )
        previous = to
    shipment.created_at = end - timedelta(days=len(steps) - 1)
    shipment.status = steps[-1]
    shipment.actual_delivery = delivered if steps[-1] == "delivered" else None


def _shipments(context: Context, carrier: Carrier, road: CarrierService) -> None:
    """Numbers 1 to 5 were delivered, 6 was cancelled, 7 names no carrier and has no price."""
    project_id = context.db.scalar(
        select(Project.id)
        .where(Project.organization_id == context.org_id)
        .order_by(Project.name)
        .limit(1)
    )
    delivered = today() - timedelta(days=10)
    for number in range(1, 8):
        ours = number != 7
        shipment, _ = shipments.add_shipment(
            context,
            ShipmentIn(
                project_id=project_id,
                reference=f"NW-INV-{number:03d}",
                tracking_number=_tracking(number),
                mode="road",
                carrier_id=carrier.id if ours else None,
                carrier_service_id=road.id if ours else None,
                origin_city="Pune",
                origin_country="IN",
                destination_city="Rotterdam",
                destination_country="NL",
                planned_pickup=delivered - timedelta(days=5),
                estimated_delivery=delivered,
                packages=[{"count": 1, "weight": "100", "weight_unit": "kg"}],
            ),
            origin="seed",
        )
        _history(context, shipment, "cancelled" if number == 6 else "delivered", delivered)
    context.db.flush()


def _invoice(
    number: str,
    billed: list[tuple],
    loose: tuple[tuple[str, str], ...] = (),
    total: str | None = None,
) -> dict:
    """`billed`: (shipment number, weight, [(charge, amount), ...]) for each section."""
    sections: list[dict] = []
    charges: list[tuple[str | None, str, str]] = []
    for index, (shipment, weight, lines) in enumerate(billed, start=1):
        sections.append(samples.billed_shipment(f"s{index}", _tracking(shipment), weight))
        charges += [(f"s{index}", name, amount) for name, amount in lines]
    charges += [(None, name, amount) for name, amount in loose]
    rows = [samples.charge(f"c{i}", *line) for i, line in enumerate(charges, start=1)]
    added = sum(Decimal(row["amount"]) for row in rows)
    return samples.freight_invoice(
        number, sections, rows, tax="0.00", total=total or f"{added:.2f}"
    )


AGREED = [("Freight", "500.00"), ("Fuel", "50.00")]

# (file name, invoice, what happens to it after it is confirmed). Order matters: the last one
# repeats the first's number and charges.
SEEDED = (
    ("seed-freight-approved.pdf", _invoice("NTC-1001", [(3, "100", AGREED)]), "approve"),
    (
        "seed-freight-disputed.pdf",
        _invoice("NTC-1002", [(4, "130", [("Freight", "650.00"), ("Fuel", "80.00")])]),
        "dispute",
    ),
    (
        "seed-freight-recommended.pdf",
        _invoice(
            "NTC-1003",
            [
                (
                    5,
                    "100",
                    [
                        *AGREED,
                        ("Remote area", "25.00"),
                        ("Congestion", "40.00"),
                        ("Congestion", "40.00"),
                    ],
                ),
                (6, "100", AGREED),
                (7, "100", [("Freight", "500.00")]),
            ],
        ),
        "recommend",
    ),
    (
        "seed-freight-open.pdf",
        _invoice(
            "NTC-1001",
            [(3, "100", AGREED), (999999999, "40", [("Freight", "200.00")])],
            loose=(("Handling", "15.00"),),
            total="900.00",
        ),
        None,
    ),
)


def _add(context: Context, name: str, data: dict) -> Document:
    """A file as if uploaded and read."""
    content = samples.render(name, data)
    document = Document(
        organization_id=context.org_id,
        set_id=None,
        doc_type=samples.FREIGHT,
        filename=name,
        content_type="application/pdf",
        size_bytes=len(content),
        sha256=sha256(content).hexdigest(),
        storage_key=files.save(context.org_id, content),
        status="needs_review",
        data=fields.clean(samples.FREIGHT, data),
    )
    context.db.add(document)
    context.db.flush()
    context.db.add(
        DocumentExtraction(
            organization_id=context.org_id,
            document_id=document.id,
            attempt=1,
            extractor=MockExtractor.name,
            doc_type=samples.FREIGHT,
            data=data,
            confidence={},
            pages={},
        )
    )
    return document


def seed(db: Session, org_id: UUID) -> None:
    finance = _context(db, org_id, FINANCE, "finance")
    admin = _context(db, org_id, ADMIN, "org_admin")
    if finance is None or admin is None:
        return
    if db.scalar(select(Carrier.id).where(Carrier.organization_id == org_id, Carrier.code == CODE)):
        return
    _shipments(admin, *_carrier(admin))
    for name, data, outcome in SEEDED:
        document = _add(finance, name, data)
        invoice = service.apply_confirm(finance, document, None)
        if outcome is None:
            continue
        note = "Agreed with the carrier" if outcome != "dispute" else "Billed above our agreement"
        for flag in service.flags_of(finance, invoice):
            review.apply_judgement(finance, invoice, flag, "valid", None)
        action = "dispute" if outcome == "dispute" else "approve"
        review.apply_recommendation(finance, invoice, action, note)
        if outcome != "recommend":
            db.flush()
            review.apply_decision(admin, document, invoice)


def clear(db: Session, org_id: UUID) -> list[str]:
    """Remove every freight invoice. Returns the storage keys, to delete once committed."""
    theirs = (Document.organization_id == org_id, Document.set_id.is_(None))
    keys = list(db.scalars(select(Document.storage_key).where(*theirs)))
    db.execute(delete(Document).where(*theirs))
    return keys
