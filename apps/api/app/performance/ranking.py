"""Order carrier options by one priority and say why. No database, no weighting."""

from collections import Counter
from dataclasses import dataclass
from decimal import Decimal
from typing import Literal
from uuid import UUID

Priority = Literal["cost", "speed", "reliability"]


@dataclass(frozen=True)
class Option:
    service_id: UUID
    carrier_name: str
    service_name: str
    total: Decimal | None  # None: no rate on file
    currency: str | None
    transit_days: int
    on_time: float | None  # None: not enough data
    on_time_count: int
    meets_date: bool | None  # None: no arrival date asked for
    has_rate: bool = False  # a card applies, even when there was nothing to price

    @property
    def name(self) -> str:
        return f"{self.carrier_name} {self.service_name}"


@dataclass(frozen=True)
class Ranking:
    ordered: list[Option]  # ranked options, then other currencies, then those without a rate
    suggested: UUID | None
    explanation: list[str]


def _key(priority: Priority):
    def key(o: Option):
        first = {
            "cost": (o.total, o.transit_days),
            "speed": (o.transit_days, o.total),
            "reliability": (o.on_time is None, -(o.on_time or 0), o.total),
        }[priority]
        return (*first, o.name, str(o.service_id))

    return key


def _days(count: int) -> str:
    return f"{count} day" if count == 1 else f"{count} days"


def _won(best: Option, priority: Priority, some_are_late: bool) -> str:
    """`some_are_late`: cheaper or quicker options were left out for missing the date."""
    among = " that arrives in time" if some_are_late else ""
    reliable = "Most reliable of those that arrive in time" if some_are_late else "Most reliable"
    what = {
        "cost": f"Cheapest{among} at {best.currency} {best.total:.2f}",
        "speed": f"Fastest{among} at {_days(best.transit_days)}",
        "reliability": f"{reliable}: {(best.on_time or 0):.0%} on time of {best.on_time_count}",
    }[priority]
    return f"{what}: {best.name}."


def _against(best: Option, other: Option) -> str:
    """How the suggestion compares with the next option, gains and sacrifices alike."""
    parts = []
    assert best.total is not None and other.total is not None
    if money := other.total - best.total:
        parts.append(f"{best.currency} {abs(money):.2f} {'cheaper' if money > 0 else 'dearer'}")
    if days := other.transit_days - best.transit_days:
        parts.append(f"{_days(abs(days))} {'faster' if days > 0 else 'slower'}")
    if best.on_time is not None and other.on_time is not None:
        if points := round((best.on_time - other.on_time) * 100):
            parts.append(f"{abs(points)} points {'more' if points > 0 else 'less'} on time")
    if not parts:
        return f"{other.name} is level on these figures."
    return f"Against the next option, {other.name}: {', '.join(parts)}."


def rank(options: list[Option], priority: Priority) -> Ranking:
    priced = [o for o in options if o.total is not None]
    counts = Counter(o.currency for o in priced)
    currency = min(counts, key=lambda c: (-counts[c], c)) if counts else None
    ranked = sorted((o for o in priced if o.currency == currency), key=_key(priority))
    others = sorted((o for o in priced if o.currency != currency), key=lambda o: o.name)
    unrated = sorted((o for o in options if o.total is None), key=lambda o: o.name)

    in_time = [o for o in ranked if o.meets_date is not False]
    able = [o for o in in_time if priority != "reliability" or o.on_time is not None]

    explanation: list[str] = []
    if able:
        best = able[0]
        explanation.append(_won(best, priority, len(in_time) < len(ranked)))
        explanation.append(
            _against(best, able[1])
            if len(able) > 1
            else "It is the only option that can be suggested."
        )
    elif not options:
        explanation.append("No suggestion: no active carrier service handles this mode.")
    elif not ranked and any(o.has_rate for o in options):
        explanation.append("No suggestion: there is nothing to price.")
    elif not ranked:
        explanation.append("No suggestion: no option has a rate on file.")
    elif not in_time:
        arriving = next((o for o in others if o.meets_date), None)
        explanation.append(
            f"No suggestion: no option priced in {currency} arrives by that date. "
            f"{arriving.name} ({arriving.currency}) does, but currencies are not compared."
            if arriving
            else "No suggestion: no option arrives by that date."
        )
    else:
        explanation.append("No suggestion: no option has enough deliveries for an on-time rate.")

    def note(label: str, found: list[str]) -> None:
        if found:
            explanation.append(f"{label}: {', '.join(found)}.")

    note("Would miss the arrival date", [o.name for o in ranked if o.meets_date is False])
    note("Not enough data for an on-time rate", [o.name for o in ranked if o.on_time is None])
    note(
        "Not ranked, priced in another currency",
        [f"{o.name} ({o.currency})" for o in others],
    )
    note("No rate on file", [o.name for o in unrated if not o.has_rate])
    return Ranking([*ranked, *others, *unrated], able[0].service_id if able else None, explanation)
