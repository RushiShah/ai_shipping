from uuid import UUID

from fastapi import APIRouter, Depends

from app.documents import sets
from app.documents.schemas import LinkIn, SetOut, ShipmentDraft, ShipmentFromSetIn
from app.identity.deps import Context, require
from app.shipments.schemas import ShipmentDetail

router = APIRouter(tags=["document sets"])


@router.get("/document-sets/{set_id}")
def get_set(set_id: UUID, context: Context = Depends(require("documents:view"))) -> SetOut:
    return sets.get(context, set_id)


@router.get("/document-sets/{set_id}/shipment-draft")
def shipment_draft(
    set_id: UUID,
    context: Context = Depends(require("documents:view")),
    _: Context = Depends(require("shipments:create")),
) -> ShipmentDraft:
    return sets.draft(context, set_id)


@router.post("/document-sets/{set_id}/shipment", status_code=201)
def create_from_set(
    set_id: UUID,
    body: ShipmentFromSetIn,
    context: Context = Depends(require("shipments:create")),
    _: Context = Depends(require("documents:view")),
) -> ShipmentDetail:
    return sets.create_shipment(context, set_id, body)


@router.put("/document-sets/{set_id}/shipment-link")
def attach_shipment(
    set_id: UUID,
    body: LinkIn,
    context: Context = Depends(require("documents:update")),
    _: Context = Depends(require("shipments:view")),
) -> SetOut:
    return sets.attach(context, set_id, body.shipment_id)


@router.delete("/document-sets/{set_id}/shipment-link")
def detach_shipment(
    set_id: UUID, context: Context = Depends(require("documents:update"))
) -> SetOut:
    return sets.detach(context, set_id)


@router.get("/shipments/{shipment_id}/documents")
def shipment_documents(
    shipment_id: UUID,
    context: Context = Depends(require("documents:view")),
    _: Context = Depends(require("shipments:view")),
) -> list[SetOut]:
    return sets.for_shipment(context, shipment_id)
