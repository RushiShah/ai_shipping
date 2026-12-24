from datetime import date, datetime
from typing import Any, Literal
from uuid import UUID

from app.identity.schemas import Schema

Level = Literal["low", "medium", "high"]


class FactorOut(Schema):
    code: str
    points: int
    text: str
    evidence: dict[str, Any]


class RiskOut(Schema):
    level: Level
    score: int
    confidence: Level
    checked_at: datetime
    factors: list[FactorOut]
    window_from: date | None
    window_to: date | None
    basis: dict[str, Any]


class AssessmentOut(Schema):
    assessed_at: datetime
    level: Level
    score: int
    confidence: Level
    factors: list[FactorOut]
    window_from: date | None
    window_to: date | None
    trigger: str


class StepOut(Schema):
    code: str
    due: date
    met_at: datetime | None
    state: Literal["done", "due", "missed"]


class RiskRowOut(Schema):
    id: UUID
    reference: str
    project_name: str
    status: str
    level: Level
    score: int
    confidence: Level
    stale: bool
    is_delayed: bool
    is_at_risk: bool
    main_reason: str
    last_event_at: datetime | None
    last_event_source: str | None
    estimated_delivery: date | None


class RecordOut(Schema):
    warned: int
    warned_late: int
    late: int
    late_unwarned: int
    median_notice_days: int | None
