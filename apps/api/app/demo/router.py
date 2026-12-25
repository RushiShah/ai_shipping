from datetime import UTC, datetime

from fastapi import APIRouter, Depends
from pydantic import Field
from sqlalchemy import func, select

from app.audit import service as audit
from app.config import settings
from app.demo import documents, freight, knowledge, logistics, operations, seed, simulator
from app.documents import files
from app.errors import AppError
from app.identity.deps import Context, require
from app.identity.models import Organization
from app.identity.repository import lock_organization
from app.identity.schemas import Schema
from app.operations import detection
from app.risk import service as risk
from app.tracking.models import ShipmentEvent

router = APIRouter(prefix="/demo", tags=["demo"])


class SimulateIn(Schema):
    steps: int = Field(1, ge=1, le=20)


class SimulateOut(Schema):
    events: int


def _demo_organization(context: Context = Depends(require("demo:execute"))) -> Context:
    organization = context.db.get_one(Organization, context.org_id)
    if not organization.settings.get("is_demo") or settings.env == "production":
        raise AppError(403, "not_demo", "This is only available for demo organizations")
    if context.project_ids is not None:
        raise AppError(403, "forbidden", "This affects every project")
    lock_organization(context.db, context.org_id)  # one simulation or reset at a time
    return context


@router.post("/simulate")
def simulate(body: SimulateIn, context: Context = Depends(_demo_organization)) -> SimulateOut:
    # Seeding from the history so far makes a run repeatable after a reset.
    so_far = context.db.scalar(
        select(func.count()).select_from(ShipmentEvent).where(ShipmentEvent.source == "simulator")
    )
    events = simulator.advance(context.db, context.org_id, body.steps, so_far or 0)
    # Time has passed for every shipment, not only the ones that reported.
    risk.check_organization(context.db, context.org_id, datetime.now(UTC), "event", commit=False)
    detection.detect(context.db, context.org_id)
    audit.log(context, "simulate", "demo", None, after={"events": events})
    context.db.commit()
    return SimulateOut(events=events)


@router.post("/reset", status_code=204)
def reset(context: Context = Depends(_demo_organization)) -> None:
    # Invoices first: they point at the shipments and carriers about to go.
    operations.clear(context.db, context.org_id)
    old_files = freight.clear(context.db, context.org_id)
    old_files += documents.clear(context.db, context.org_id)
    logistics.clear(context.db, context.org_id)
    organization = context.db.get_one(Organization, context.org_id)
    name = next((n for n in seed.ORGANIZATIONS if seed.demo_org_id(n) == organization.id), "")
    count, prefix = seed.plan_for(name)
    logistics.seed(context.db, context.org_id, count, prefix)
    documents.seed(context.db, context.org_id)
    freight.seed(context.db, context.org_id)
    operations.seed(context.db, context.org_id)
    knowledge.seed(context.db, context.org_id)
    audit.log(context, "reset", "demo", None)
    context.db.commit()
    for key in old_files:  # after the commit, so a failed reset keeps them
        files.remove(key)
