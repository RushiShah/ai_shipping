import pytest

from app.shipments import status

# The design's table, written out again so a change to the code has to be deliberate.
TABLE = {
    "draft": "ready_for_dispatch cancelled",
    "ready_for_dispatch": "draft booked cancelled",
    "booked": "pickup_scheduled cancelled",
    "pickup_scheduled": "picked_up exception cancelled",
    "picked_up": "in_transit exception damaged lost",
    "in_transit": "at_facility customs_hold out_for_delivery delayed exception damaged lost",
    "at_facility": "in_transit customs_hold out_for_delivery delayed exception damaged lost",
    "customs_hold": "in_transit at_facility returned delayed exception",
    "delayed": "in_transit at_facility customs_hold out_for_delivery exception lost damaged",
    "exception": "in_transit at_facility out_for_delivery delayed returned lost damaged cancelled",
    "out_for_delivery": "delivered delivery_attempted exception damaged lost",
    "delivery_attempted": "out_for_delivery delivered returned exception",
    "damaged": "in_transit returned",
    "delivered": "",
    "lost": "",
    "cancelled": "",
    "returned": "",
}


@pytest.mark.parametrize("source", sorted(TABLE))
@pytest.mark.parametrize("target", sorted(TABLE))
def test_transition(source, target):
    assert status.can_transition(source, target) is (target in TABLE[source].split())


def test_every_status_has_a_manual_event_code():
    for name in TABLE:
        assert status.EVENT_STATUS[status.event_code(name)] == name
