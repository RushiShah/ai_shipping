"""Carriers speak their own formats; adapters turn them into our events.

Only the simulated carrier exists. There is no fetch or webhook method yet because nothing
calls a real carrier: add them with the first one, when its shape is known.
"""

from datetime import datetime
from typing import Any, Protocol
from zlib import crc32

from app.shipments import status
from app.tracking.schemas import EventIn, EventSource


class TrackingAdapter(Protocol):
    source: EventSource

    def normalize(self, payload: dict[str, Any]) -> EventIn:
        """Raises ValueError when the payload cannot be read."""
        ...


def _vocabulary(style: int) -> dict[str, str]:
    """Our code -> the carrier's code, in one of three invented styles."""
    codes = sorted(status.EVENT_STATUS)
    if style == 0:
        return {c: c.upper() for c in codes}
    if style == 1:
        return {c: f"S{100 + 10 * i}" for i, c in enumerate(codes)}
    return {c: f"evt.{c.replace('_', '-')}" for c in codes}


class SimulatedCarrier:
    source: EventSource = "simulator"

    def __init__(self, carrier_code: str) -> None:
        self._words = _vocabulary(crc32(carrier_code.encode()) % 3)
        self._codes = {word: code for code, word in self._words.items()}

    def payload(
        self, code: str, at: datetime, city: str, country: str, external_id: str
    ) -> dict[str, Any]:
        return {
            "id": external_id,
            "status": self._words.get(code, code),
            "at": at.isoformat(),
            "location": {"city": city, "country": country},
            "text": f"Simulated: {code.replace('_', ' ')}",
        }

    def normalize(self, payload: dict[str, Any]) -> EventIn:
        try:
            external_id, word = str(payload["id"]), payload["status"]
            at = datetime.fromisoformat(payload["at"])
            city = payload["location"]["city"]
            country = payload["location"]["country"]
        except (KeyError, TypeError) as error:
            raise ValueError("The carrier event is missing a field") from error
        if not isinstance(word, str) or at.tzinfo is None:
            raise ValueError("The carrier event needs a status and a time with a zone")
        return EventIn(
            code=self._codes.get(word, "info"),
            event_time=at,
            source=self.source,
            description=payload.get("text", ""),
            city=city,
            country=country,
            external_id=external_id,
            raw=payload,
        )
