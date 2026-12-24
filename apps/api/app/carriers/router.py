from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy import select

from app.carriers import service
from app.carriers.models import Carrier
from app.carriers.schemas import (
    CarrierIn,
    CarrierOut,
    CarrierUpdateIn,
    ServiceIn,
    ServiceOut,
    ServiceUpdateIn,
)
from app.identity.deps import Context, require
from app.pagination import Page, PageParams, page_params, paginate

router = APIRouter(prefix="/carriers", tags=["carriers"])


@router.get("")
def list_carriers(
    context: Context = Depends(require("carriers:view")),
    params: PageParams = Depends(page_params),
) -> Page[CarrierOut]:
    statement = (
        select(Carrier).where(Carrier.organization_id == context.org_id).order_by(Carrier.name)
    )
    rows, total = paginate(context.db, statement, params)
    items = service.carriers_out(context.db, [carrier for (carrier,) in rows])
    return Page(items=items, total=total, page=params.page, page_size=params.page_size)


@router.post("", status_code=201)
def create_carrier(
    body: CarrierIn, context: Context = Depends(require("carriers:create"))
) -> CarrierOut:
    return service.create(context, body)


@router.get("/{carrier_id}")
def get_carrier(
    carrier_id: UUID, context: Context = Depends(require("carriers:view"))
) -> CarrierOut:
    return service.carriers_out(context.db, [service.get_carrier(context, carrier_id)])[0]


@router.patch("/{carrier_id}")
def update_carrier(
    carrier_id: UUID,
    body: CarrierUpdateIn,
    context: Context = Depends(require("carriers:update")),
) -> CarrierOut:
    return service.update(context, carrier_id, body)


@router.delete("/{carrier_id}", status_code=204)
def delete_carrier(
    carrier_id: UUID, context: Context = Depends(require("carriers:delete"))
) -> None:
    service.delete(context, carrier_id)


@router.post("/{carrier_id}/services", status_code=201)
def add_service(
    carrier_id: UUID, body: ServiceIn, context: Context = Depends(require("carriers:update"))
) -> ServiceOut:
    return service.add_service(context, carrier_id, body)


@router.patch("/{carrier_id}/services/{service_id}")
def update_service(
    carrier_id: UUID,
    service_id: UUID,
    body: ServiceUpdateIn,
    context: Context = Depends(require("carriers:update")),
) -> ServiceOut:
    return service.set_service_active(context, carrier_id, service_id, body)


@router.delete("/{carrier_id}/services/{service_id}", status_code=204)
def delete_service(
    carrier_id: UUID,
    service_id: UUID,
    context: Context = Depends(require("carriers:update")),
) -> None:
    service.delete_service(context, carrier_id, service_id)
