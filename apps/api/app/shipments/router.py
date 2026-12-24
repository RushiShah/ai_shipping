from datetime import date
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from app.identity.deps import Context, require
from app.pagination import Page, PageParams, page_params, paginate
from app.shipments import service
from app.shipments.repository import ShipmentFilters
from app.shipments.schemas import (
    CostsIn,
    NoteIn,
    NoteOut,
    ShipmentDetail,
    ShipmentIn,
    ShipmentOut,
    ShipmentUpdateIn,
    StatusChangeIn,
)
from app.types import Mode

router = APIRouter(prefix="/shipments", tags=["shipments"])

Flag = Literal["delayed", "at_risk", "stale", "in_transit", "pending_pickup", "exception"]


def filter_params(
    created_from: date | None = None,
    created_to: date | None = None,
    project_id: UUID | None = None,
    origin: str | None = Query(None, max_length=100),
    destination: str | None = Query(None, max_length=100),
    carrier_id: UUID | None = None,
    status: list[str] = Query([]),
    mode: Mode | None = None,
    q: str | None = Query(None, max_length=64),
    flag: Flag | None = None,
) -> ShipmentFilters:
    return ShipmentFilters(
        created_from, created_to, project_id, origin, destination, carrier_id, status, mode, q, flag
    )


@router.get("")
def list_shipments(
    context: Context = Depends(require("shipments:view")),
    filters: ShipmentFilters = Depends(filter_params),
    params: PageParams = Depends(page_params),
) -> Page[ShipmentOut]:
    rows, total = paginate(context.db, service.list_query(context, filters), params)
    return Page(
        items=[service.row_out(r) for r in rows],
        total=total,
        page=params.page,
        page_size=params.page_size,
    )


@router.post("", status_code=201)
def create_shipment(
    body: ShipmentIn, context: Context = Depends(require("shipments:create"))
) -> ShipmentDetail:
    return service.create(context, body)


@router.get("/{shipment_id}")
def get_shipment(
    shipment_id: UUID, context: Context = Depends(require("shipments:view"))
) -> ShipmentDetail:
    return service.detail(context, shipment_id)


@router.patch("/{shipment_id}")
def update_shipment(
    shipment_id: UUID,
    body: ShipmentUpdateIn,
    context: Context = Depends(require("shipments:update")),
) -> ShipmentDetail:
    return service.update(context, shipment_id, body)


@router.delete("/{shipment_id}", status_code=204)
def delete_shipment(
    shipment_id: UUID, context: Context = Depends(require("shipments:delete"))
) -> None:
    service.remove(context, shipment_id)


@router.post("/{shipment_id}/price")
def recalculate_price(
    shipment_id: UUID, context: Context = Depends(require("shipments:update"))
) -> ShipmentDetail:
    return service.recalculate_price(context, shipment_id)


@router.post("/{shipment_id}/status")
def change_status(
    shipment_id: UUID,
    body: StatusChangeIn,
    context: Context = Depends(require("shipments:update")),
) -> ShipmentDetail:
    return service.change_status(context, shipment_id, body)


@router.post("/{shipment_id}/notes", status_code=201)
def add_note(
    shipment_id: UUID, body: NoteIn, context: Context = Depends(require("shipments:update"))
) -> NoteOut:
    return service.add_note(context, shipment_id, body.body)


@router.put("/{shipment_id}/costs")
def set_costs(
    shipment_id: UUID, body: CostsIn, context: Context = Depends(require("shipments:update"))
) -> ShipmentDetail:
    return service.set_costs(context, shipment_id, body)
