from datetime import date
from decimal import Decimal

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy.exc import IntegrityError, ProgrammingError

from app.carriers.models import Carrier
from app.db import SessionLocal, set_context
from app.documents.models import Document
from app.invoices import models
from tests.test_rls_risk import count

TABLES = (
    "freight_invoices",
    "freight_sections",
    "freight_lines",
    "freight_flags",
    "freight_actions",
)


def a_document(org_id, **extra) -> Document:
    return Document(
        organization_id=org_id,
        filename="f.pdf",
        content_type="application/pdf",
        size_bytes=1,
        sha256="x",
        storage_key="k",
        **{"doc_type": "freight_invoice", **extra},
    )


def add_invoice(org) -> models.FreightInvoice:
    """One row in each of the five tables."""
    with SessionLocal() as db:
        set_context(db, org_id=org.id)
        carrier = Carrier(organization_id=org.id, name="C", code="C1", modes=["road"])
        document = a_document(org.id)
        db.add_all([carrier, document])
        db.flush()
        invoice = models.FreightInvoice(
            organization_id=org.id,
            document_id=document.id,
            carrier_id=carrier.id,
            invoice_number="F-1",
            number_key="f1",
            carrier_name="C",
            invoice_date=date(2026, 3, 1),
            currency="USD",
            total=Decimal("10.00"),
        )
        db.add(invoice)
        db.flush()
        own = {"organization_id": org.id, "invoice_id": invoice.id}
        section = models.FreightSection(**own, row_id="r1", position=0)
        db.add(section)
        db.flush()
        db.add_all(
            [
                models.FreightLine(
                    **own,
                    section_id=section.id,
                    row_id="c1",
                    position=0,
                    name="Freight",
                    charge_key="freight",
                    kind="freight",
                    amount=Decimal("10.00"),
                ),
                models.FreightFlag(**own, run=1, kind="not_tied", message="m"),
                models.FreightAction(**own, action="confirmed"),
            ]
        )
        db.commit()
        return invoice


def test_invoices_are_invisible_without_the_organization_context(two_orgs):
    a, b = two_orgs
    add_invoice(a)
    for org_id, expected in ((a.id, 1), (b.id, 0), (None, 0)):
        with SessionLocal() as db:
            if org_id:
                set_context(db, org_id=org_id)
            for table in TABLES:
                assert count(db, table) == expected, table


def test_rows_cannot_be_written_into_another_organization(two_orgs):
    a, b = two_orgs
    invoice = add_invoice(a)
    with SessionLocal() as db:
        set_context(db, org_id=b.id)
        db.add(models.FreightAction(organization_id=a.id, invoice_id=invoice.id, action="x"))
        with pytest.raises(ProgrammingError):
            db.commit()
    with SessionLocal() as db:
        set_context(db, org_id=b.id)
        db.add(models.FreightAction(organization_id=b.id, invoice_id=invoice.id, action="x"))
        with pytest.raises(IntegrityError):
            db.commit()


@pytest.mark.parametrize(
    "extra",
    [{"doc_type": None}, {"doc_type": "packing_list"}],
)
def test_only_freight_invoices_go_without_a_set(two_orgs, extra):
    a, _ = two_orgs
    with SessionLocal() as db:
        set_context(db, org_id=a.id)
        db.add(a_document(a.id, **extra))
        with pytest.raises(IntegrityError):
            db.commit()


def test_the_migration_can_be_undone_and_redone(two_orgs):
    add_invoice(two_orgs[0])
    config = Config("alembic.ini")
    command.downgrade(config, "0006")
    command.upgrade(config, "head")
    add_invoice(two_orgs[1])
