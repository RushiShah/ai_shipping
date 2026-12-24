"""Document sets: comparing their documents, and tying a set to a shipment."""

from dataclasses import asdict
from decimal import Decimal
from uuid import UUID

from sqlalchemy import select

from app.audit import service as audit
from app.documents import checks, service
from app.documents.models import Document, DocumentSet
from app.documents.schemas import (
    DifferenceOut,
    SetOut,
    ShipmentDraft,
    ShipmentFromSetIn,
    ShipmentRef,
)
from app.errors import AppError
from app.identity.deps import Context
from app.shipments import repository as shipment_repo
from app.shipments import service as shipments
from app.shipments.models import Shipment, ShipmentItem, ShipmentPackage, ShipmentParty
from app.shipments.schemas import ShipmentDetail

TYPES = ("commercial_invoice", "packing_list")
NAMES = {"commercial_invoice": "invoice", "packing_list": "packing list"}


def _documents(context: Context, set_id: UUID, *, lock: bool = False) -> list[Document]:
    statement = (
        select(Document)
        .where(Document.set_id == set_id, Document.organization_id == context.org_id)
        .order_by(Document.uploaded_at, Document.id)
    )
    if lock:
        statement = statement.with_for_update().execution_options(populate_existing=True)
    return list(context.db.scalars(statement))


def _only(documents: list[Document], doc_type: str) -> dict | None:
    """The data of the set's one readable document of this type, if there is exactly one."""
    found = [d for d in documents if d.doc_type == doc_type]
    if len(found) != 1 or found[0].status not in ("needs_review", "confirmed"):
        return None
    return found[0].data


def _facts(context: Context, shipment: Shipment) -> checks.ShipmentFacts:
    db = context.db
    parties = {
        p.role: p.name
        for p in db.scalars(select(ShipmentParty).where(ShipmentParty.shipment_id == shipment.id))
    }
    items = db.scalars(select(ShipmentItem).where(ShipmentItem.shipment_id == shipment.id)).all()
    packages = db.scalars(
        select(ShipmentPackage).where(ShipmentPackage.shipment_id == shipment.id)
    ).all()
    weight = sum(
        (p.count * p.weight * (checks.KG_PER_LB if p.weight_unit == "lb" else 1) for p in packages),
        Decimal(0),
    )
    return checks.ShipmentFacts(
        parties.get("consignee"),
        parties.get("shipper"),
        sum(i.quantity for i in items) or None,
        weight or None,
    )


def _differences(
    context: Context, documents: list[Document], shipment: Shipment | None
) -> list[checks.Difference]:
    return checks.compare(
        _only(documents, "commercial_invoice"),
        _only(documents, "packing_list"),
        _facts(context, shipment) if shipment else None,
    )


def _visible_shipment(context: Context, document_set: DocumentSet) -> Shipment | None:
    """The linked shipment, unless it has since moved out of the caller's projects."""
    if document_set.shipment_id is None:
        return None
    return context.db.scalar(
        shipment_repo.visible(context).where(Shipment.id == document_set.shipment_id)
    )


def _blocked(
    context: Context, document_set: DocumentSet, documents: list[Document]
) -> tuple[str, str] | None:
    """Why no shipment can be created, as (code, message)."""
    if service.linked_shipment(context, document_set) is not None:
        return "already_linked", "This set is already linked to a shipment"
    if not documents or any(d.status != "confirmed" for d in documents):
        return "not_confirmed", "Confirm every document first"
    for doc_type, name in NAMES.items():
        if sum(d.doc_type == doc_type for d in documents) > 1:
            return "duplicate_type", f"Remove or move the extra {name} first"
    return None


def _require_creatable(
    context: Context, document_set: DocumentSet, documents: list[Document]
) -> None:
    problem = _blocked(context, document_set, documents)
    if problem:
        raise AppError(409, *problem)


def out(context: Context, document_set: DocumentSet) -> SetOut:
    documents = _documents(context, document_set.id)
    may_see = "shipments:view" in context.permissions
    shipment = _visible_shipment(context, document_set) if may_see else None
    problem = _blocked(context, document_set, documents)
    present = {d.doc_type for d in documents}
    return SetOut(
        id=document_set.id,
        project_id=document_set.project_id,
        shipment=ShipmentRef(id=shipment.id, reference=shipment.reference) if shipment else None,
        link_kind=document_set.link_kind if shipment else None,
        documents=[service.summary(d, document_set.project_id) for d in documents],
        differences=[
            DifferenceOut(**asdict(d)) for d in _differences(context, documents, shipment)
        ],
        missing_types=[t for t in TYPES if t not in present],
        blocked=problem[1] if problem else None,
        notes=[
            f"Not compared: more than one {name} in this set."
            for doc_type, name in NAMES.items()
            if sum(d.doc_type == doc_type for d in documents) > 1
        ],
    )


def get(context: Context, set_id: UUID) -> SetOut:
    return out(context, service.load_set(context, set_id))


def for_shipment(context: Context, shipment_id: UUID) -> list[SetOut]:
    shipment = shipments.load(context, shipment_id)
    found = context.db.scalars(
        service.visible_sets(context)
        .where(DocumentSet.shipment_id == shipment.id)
        .order_by(DocumentSet.created_at)
    )
    return [out(context, document_set) for document_set in found]


def _present(**values) -> dict:
    return {name: value for name, value in values.items() if value}


def draft(context: Context, set_id: UUID) -> ShipmentDraft:
    document_set = service.load_set(context, set_id)
    documents = _documents(context, set_id)
    _require_creatable(context, document_set, documents)
    invoice = _only(documents, "commercial_invoice") or {}
    packing = _only(documents, "packing_list") or {}

    parties, addresses = [], []
    # The invoice names the parties; a packing list alone can still supply them.
    for role, kind, side, other in (
        ("shipper", "pickup", "seller", "shipper_name"),
        ("consignee", "delivery", "buyer", "consignee_name"),
    ):
        name = invoice.get(f"{side}_name") or packing.get(other)
        if name:
            parties.append({"role": role, "name": name})
        line1 = invoice.get(f"{side}_address")
        if line1:
            addresses.append(
                {
                    "kind": kind,
                    "line1": line1,
                    **_present(
                        city=invoice.get(f"{side}_city"), country=invoice.get(f"{side}_country")
                    ),
                }
            )
    items = [
        {
            "description": row["description"],
            "quantity": row["quantity"],
            "unit_value": row["unit_price"],
            "currency": invoice["currency"],
            "country_of_origin": row["country_of_origin"] or "",
        }
        for row in invoice.get("items", [])
    ]
    packages = []
    for row in packing.get("packages", []):
        package = {k: row[k] for k in ("count", "weight", "weight_unit")}
        if row["dimension_unit"]:  # sizes without a unit mean nothing
            package |= {k: row[k] for k in ("length", "width", "height", "dimension_unit")}
        packages.append(package)
    return ShipmentDraft(
        project_id=document_set.project_id,
        origin_city=invoice.get("seller_city"),
        origin_country=invoice.get("seller_country"),
        destination_city=invoice.get("buyer_city"),
        destination_country=invoice.get("buyer_country"),
        declared_value=invoice.get("total_value"),
        declared_currency=invoice.get("currency"),
        parties=parties,
        addresses=addresses,
        items=items,
        packages=packages,
        differences=[DifferenceOut(**asdict(d)) for d in _differences(context, documents, None)],
        versions={d.id: d.version for d in documents},
    )


def create_shipment(context: Context, set_id: UUID, body: ShipmentFromSetIn) -> ShipmentDetail:
    # Locked before checking, so a second request waits and then sees the link.
    document_set = service.load_set(context, set_id, lock=True)
    documents = _documents(context, set_id, lock=True)
    _require_creatable(context, document_set, documents)
    if body.shipment.project_id != document_set.project_id:
        raise AppError(409, "project_mismatch", "The shipment must be in the documents' project")
    if body.versions != {d.id: d.version for d in documents}:
        # Otherwise "I have seen these differences" could refer to differences nobody saw.
        raise AppError(
            409,
            "version_conflict",
            "The documents changed since you opened this form. Reload and try again",
        )
    found = _differences(context, documents, None)
    if found and not body.acknowledged_differences:
        raise AppError(
            409, "differences_not_acknowledged", "Confirm that you have seen the differences"
        )
    shipment, warnings = shipments.add_shipment(context, body.shipment, origin="document")
    document_set.shipment_id, document_set.link_kind = shipment.id, "created"
    audit.log(
        context,
        "create_shipment",
        "document_set",
        document_set.id,
        after={
            "shipment_id": str(shipment.id),
            "documents": [str(d.id) for d in documents],
            "differences": [
                f"{d.field}: {d.left_label} {d.left_value} / {d.right_label} {d.right_value}"
                for d in found
            ],
        },
    )
    result = shipments.detail(context, shipment.id, warnings)
    context.db.commit()
    return result


def attach(context: Context, set_id: UUID, shipment_id: UUID) -> SetOut:
    document_set = service.load_set(context, set_id, lock=True)
    if service.linked_shipment(context, document_set) is not None:
        raise AppError(409, "already_linked", "This set is already linked to a shipment")
    shipment = shipments.load(context, shipment_id)
    if shipment.project_id != document_set.project_id:
        raise AppError(409, "project_mismatch", "The shipment is in a different project")
    document_set.shipment_id, document_set.link_kind = shipment.id, "attached"
    audit.log(
        context, "link", "document_set", document_set.id, after={"shipment_id": str(shipment.id)}
    )
    result = out(context, document_set)
    context.db.commit()
    return result


def detach(context: Context, set_id: UUID) -> SetOut:
    document_set = service.load_set(context, set_id, lock=True)
    if service.linked_shipment(context, document_set) is not None:
        if document_set.link_kind == "created":
            raise AppError(
                409, "link_is_permanent", "This shipment was created from these documents"
            )
        audit.log(
            context,
            "unlink",
            "document_set",
            document_set.id,
            before={"shipment_id": str(document_set.shipment_id)},
        )
    document_set.shipment_id, document_set.link_kind = None, None
    result = out(context, document_set)
    context.db.commit()
    return result
