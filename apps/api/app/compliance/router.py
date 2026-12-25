from uuid import UUID

from fastapi import APIRouter, Depends

from app.compliance import service
from app.compliance.schemas import ComplianceOut, ComplianceRow, ReviewIn
from app.identity.deps import Context, require
from app.pagination import Page, PageParams, page_params

router = APIRouter(prefix="/compliance/shipments", tags=["compliance"])

view = require("compliance:view")


@router.get("")
def list_compliance(
    context: Context = Depends(view), params: PageParams = Depends(page_params)
) -> Page[ComplianceRow]:
    return service.listing(context, params)


@router.get("/{shipment_id}")
def get_compliance(shipment_id: UUID, context: Context = Depends(view)) -> ComplianceOut:
    return service.get(context, shipment_id)


@router.post("/{shipment_id}/review")
def review_compliance(
    shipment_id: UUID, body: ReviewIn, context: Context = Depends(require("compliance:review"))
) -> ComplianceOut:
    return service.review(context, shipment_id, body)
