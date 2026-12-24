from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

EventSource = Literal["manual", "simulator", "seed", "carrier"]


class EventIn(BaseModel):
    """A normalized tracking event. Carrier adapters will map their formats to this."""

    code: str = Field(max_length=30)
    event_time: datetime
    source: EventSource
    description: str = Field("", max_length=500)
    city: str = Field("", max_length=100)
    country: str = Field("", max_length=2)
    external_id: str | None = Field(None, max_length=100)
    raw: dict[str, Any] | None = None
