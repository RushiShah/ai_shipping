from datetime import UTC, datetime
from uuid import UUID

import pytest

from app.db import SessionLocal, set_context
from app.shipments import status
from app.shipments.models import Shipment
from app.tracking import service as tracking
from app.tracking.adapters import SimulatedCarrier
from app.tracking.models import ShipmentEvent

AT = datetime(2026, 3, 2, 12, tzinfo=UTC)
CARRIERS = ["MRD", "NSR", "AAA", "BBB", "CCC", ""]


def payload(carrier: SimulatedCarrier, code: str = "departed") -> dict:
    return carrier.payload(code, AT, "Pune", "IN", "ext-1")


def test_carrier_codes_translate_to_our_codes():
    spoken = set()
    for name in CARRIERS:
        carrier = SimulatedCarrier(name)
        for code in status.EVENT_STATUS:
            sent = payload(carrier, code)
            event = carrier.normalize(sent)
            assert (event.code, event.event_time, event.city) == (code, AT, "Pune")
            assert event.raw == sent and event.source == "simulator"
            spoken.add(sent["status"])
    assert len(spoken) > len(status.EVENT_STATUS)  # carriers do not all say the same words


def test_an_unknown_carrier_code_is_kept_as_information(ctx):
    carrier = SimulatedCarrier("MRD")
    sent = payload(carrier) | {"status": "ZZ99", "note": "something new"}
    event = carrier.normalize(sent)
    assert event.code == "info" and event.raw == sent
    shipment = ctx.create()
    with SessionLocal() as db:
        set_context(db, org_id=ctx.org.id)
        locked = db.get_one(Shipment, UUID(shipment["id"]), with_for_update=True)
        result = tracking.ingest(db, locked, event, actor_id=None)
        assert result.applied is False and locked.status == "draft"
        assert db.get_one(ShipmentEvent, result.event.id).raw["status"] == "ZZ99"


@pytest.mark.parametrize(
    "broken",
    [
        {"status": None},
        {"at": "yesterday"},
        {"at": "2026-03-02T12:00:00"},  # no time zone
        {"location": "Pune"},
        {"location": {"city": "x" * 101, "country": "IN"}},
    ],
)
def test_a_missing_or_bad_field_is_refused(broken):
    carrier = SimulatedCarrier("MRD")
    with pytest.raises(ValueError):
        carrier.normalize(payload(carrier) | broken)
    with pytest.raises(ValueError):
        carrier.normalize({k: v for k, v in payload(carrier).items() if k != "id"})
