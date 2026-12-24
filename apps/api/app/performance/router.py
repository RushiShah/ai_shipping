from datetime import date
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from app.identity.deps import Context, require
from app.pagination import Page, PageParams, page_params, paginate
from app.performance import compare, metrics
from app.performance.schemas import CompareIn, CompareOut, PerformanceOut
from app.shipments import service as shipments
from app.shipments.models import Shipment
from app.shipments.repository import ShipmentFilters
from app.shipments.schemas import ShipmentOut
from app.types import Mode

# Figures are made of shipments, so seeing them takes both permissions.
router = APIRouter(
    prefix="/performance",
    tags=["performance"],
    dependencies=[Depends(require("carriers:view"))],
)

Metric = Literal["on_time", "transit_days", "delay_rate", "exception_rate", "average_cost"]


def filter_params(
    origin_country: str | None = Query(None, min_length=2, max_length=2),
    destination_country: str | None = Query(None, min_length=2, max_length=2),
    mode: Mode | None = None,
    carrier_id: UUID | None = None,
    carrier_service_id: UUID | None = None,
    start: date | None = None,
    end: date | None = None,
) -> metrics.Filters:
    return metrics.Filters(
        origin_country=origin_country.upper() if origin_country else None,
        destination_country=destination_country.upper() if destination_country else None,
        mode=mode,
        carrier_id=carrier_id,
        carrier_service_id=carrier_service_id,
        start=start,
        end=end,
    )


@router.get("")
def get_performance(
    context: Context = Depends(require("shipments:view")),
    filters: metrics.Filters = Depends(filter_params),
    group: Literal["carrier", "service"] = "carrier",
) -> PerformanceOut:
    start, end = filters.period()
    previous = filters.previous()
    return PerformanceOut(
        start=start,
        end=end,
        previous_start=previous.start,
        previous_end=previous.end,
        groups=metrics.figures(context, filters, group),
        underperforming=metrics.underperforming(context, filters),
    )


@router.get("/shipments")
def get_figure_shipments(
    metric: Metric,
    currency: str | None = Query(None, min_length=3, max_length=3),
    context: Context = Depends(require("shipments:view")),
    filters: metrics.Filters = Depends(filter_params),
    params: PageParams = Depends(page_params),
) -> Page[ShipmentOut]:
    counted = metrics.shipments_query(context, filters, metric, currency).with_only_columns(
        Shipment.id
    )
    statement = shipments.list_query(context, ShipmentFilters()).where(Shipment.id.in_(counted))
    rows, total = paginate(context.db, statement, params)
    return Page(
        items=[shipments.row_out(r) for r in rows],
        total=total,
        page=params.page,
        page_size=params.page_size,
    )


compare_router = APIRouter(
    prefix="/compare",
    tags=["performance"],
    dependencies=[Depends(require("carriers:view"))],
)


@compare_router.post("")
def compare_carriers(
    body: CompareIn, context: Context = Depends(require("shipments:view"))
) -> CompareOut:
    return compare.compare(context, body)
