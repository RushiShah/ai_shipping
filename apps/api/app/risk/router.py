from fastapi import APIRouter, Depends

from app.identity.deps import Context, require
from app.pagination import Page, PageParams, page_params
from app.risk import queries
from app.risk.schemas import Level, RecordOut, RiskRowOut

router = APIRouter(prefix="/risk", tags=["risk"])


@router.get("")
def list_risk(
    context: Context = Depends(require("shipments:view")),
    level: Level | None = None,
    stale: bool | None = None,
    params: PageParams = Depends(page_params),
) -> Page[RiskRowOut]:
    return queries.risk_list(context, level, stale, params)


@router.get("/record")
def warning_record(context: Context = Depends(require("shipments:view"))) -> RecordOut:
    return queries.record(context)
