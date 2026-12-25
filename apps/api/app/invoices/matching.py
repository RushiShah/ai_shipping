"""Which carrier sent an invoice, and which shipment each part of it bills."""

from uuid import UUID

from sqlalchemy import func, select

from app.carriers.models import Carrier
from app.identity.deps import Context
from app.shipments import repository as shipments
from app.shipments.models import Shipment


def carrier_for(context: Context, name: str) -> Carrier | None:
    """By name, then by code, ignoring case. None when nothing or several answer to it."""
    wanted = name.strip().casefold()
    for column in (Carrier.name, Carrier.code):
        found = context.db.scalars(
            select(Carrier).where(
                Carrier.organization_id == context.org_id, func.lower(column) == wanted
            )
        ).all()
        if found:
            return found[0] if len(found) == 1 else None
    return None


def find(
    context: Context, carrier_id: UUID, tracking_number: str | None, reference: str | None
) -> tuple[Shipment | None, bool]:
    """(shipment, ambiguous). This carrier's shipments first: by tracking number, then by our
    reference. Then anyone's, so that billing for another carrier's shipment can be seen."""
    keys = [(Shipment.tracking_number, tracking_number), (Shipment.reference, reference)]
    for scope in ([Shipment.carrier_id == carrier_id], []):
        for column, value in keys:
            if not value:
                continue
            found = context.db.scalars(
                shipments.visible(context)
                .where(func.lower(column) == value.strip().lower(), *scope)
                .limit(2)
            ).all()
            if found:
                return (found[0], False) if len(found) == 1 else (None, True)
    return None, False
