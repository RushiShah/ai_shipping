from fastapi import APIRouter, Depends

from app.dashboard import service
from app.dashboard.schemas import Dashboard
from app.identity.deps import Context, require
from app.shipments.repository import ShipmentFilters
from app.shipments.router import filter_params

router = APIRouter(tags=["dashboard"])


@router.get("/dashboard")
def get_dashboard(
    context: Context = Depends(require("dashboard:view")),
    filters: ShipmentFilters = Depends(filter_params),
) -> Dashboard:
    return service.build(context, filters)
