"""The shipment lifecycle. Anything not listed here is rejected."""

_TABLE = {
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

TRANSITIONS: dict[str, frozenset[str]] = {k: frozenset(v.split()) for k, v in _TABLE.items()}

# Statuses whose event code is not simply the status name.
_CODES = {"in_transit": "departed", "at_facility": "arrived_at_facility"}


def event_code(status: str) -> str:
    return _CODES.get(status, status)


# Normalized event code -> status it implies. "info" implies none.
EVENT_STATUS: dict[str, str] = {
    **{event_code(s): s for s in TRANSITIONS},
    "customs_released": "in_transit",
}

FINAL = frozenset(s for s, targets in TRANSITIONS.items() if not targets)
PENDING_PICKUP = ("ready_for_dispatch", "booked", "pickup_scheduled")
IN_TRANSIT = ("picked_up", "in_transit", "at_facility", "out_for_delivery")
EXCEPTION = ("exception", "damaged", "lost")
NEEDS_ATTENTION = ("customs_hold", "delivery_attempted", "exception")


def can_transition(source: str, target: str) -> bool:
    return target in TRANSITIONS[source]
