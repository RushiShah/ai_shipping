"""What is wrong with a carrier's invoice. Exact decimals, no database."""

import re
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from typing import Any
from uuid import UUID

WEIGHT_TOLERANCE = Decimal("0.01")  # of the chargeable weight
_CENT = Decimal("0.01")


@dataclass(frozen=True)
class PriceFacts:
    id: UUID
    currency: str
    chargeable_kg: Decimal
    lines: list[tuple[str, str, Decimal]]  # code, label, amount
    card_surcharges: list[tuple[str, bool]]  # name, always


@dataclass(frozen=True)
class ShipmentFacts:
    id: UUID
    reference: str
    carrier_id: UUID | None
    cancelled: bool
    price: PriceFacts | None  # None: nothing saved, or what was saved no longer applies


@dataclass(frozen=True)
class Line:
    row: str
    name: str
    kind: str  # freight | surcharge
    amount: Decimal


@dataclass(frozen=True)
class Section:
    row: str
    shipment: ShipmentFacts | None
    ambiguous: bool
    billed_kg: Decimal | None
    lines: list[Line]


@dataclass(frozen=True)
class Invoice:
    carrier_id: UUID
    currency: str
    tax: Decimal | None
    total: Decimal
    sections: list[Section]
    loose: list[Line]  # charges not tied to a shipment


@dataclass(frozen=True)
class Others:
    """What other invoices already say."""

    duplicate: bool  # this carrier already sent an invoice with this number
    billed: dict[tuple[UUID, str], str]  # (shipment, charge) -> that invoice's number


@dataclass(frozen=True)
class Finding:
    kind: str
    section_row: str | None
    line_row: str | None
    shipment_id: UUID | None
    billed: Decimal | None
    expected: Decimal | None
    price_id: UUID | None
    message: str


def charge_key(name: str) -> str:
    """One spelling of a charge's name: "FUEL SURCHARGE" and "Fuel (14%)" are both "fuel"."""
    words = re.sub(r"[\W_]+", " ", re.sub(r"\([^)]*\)", " ", name).casefold()).split()
    return " ".join(w for w in words if w not in ("surcharge", "surcharges")) or "surcharge"


def line_key(kind: str, name: str) -> str:
    if kind == "freight":
        return "freight"
    key = charge_key(name)
    return "freight surcharge" if key == "freight" else key


def _sum(lines: list[Line]) -> Decimal:
    return sum((line.amount for line in lines), Decimal(0)).quantize(_CENT, ROUND_HALF_UP)


def _finding(
    kind: str,
    message: str,
    *,
    section: str | None = None,
    line: str | None = None,
    shipment: UUID | None = None,
    billed: Decimal | None = None,
    expected: Decimal | None = None,
    price: UUID | None = None,
) -> Finding:
    return Finding(kind, section, line, shipment, billed, expected, price, message)


def _repeated(lines: list[Line], currency: str, section: str, shipment: UUID | None):
    seen: set[tuple[str, Decimal]] = set()
    for line in lines:
        same = (line_key(line.kind, line.name), line.amount)
        if same in seen:
            yield _finding(
                "repeated_line",
                f'"{line.name}" for {currency} {line.amount:.2f} appears more than once.',
                section=section,
                line=line.row,
                shipment=shipment,
                billed=line.amount,
            )
        seen.add(same)


def _unmatched(invoice: Invoice, section: Section):
    message = (
        "More than one shipment has this number; choose one."
        if section.ambiguous
        else "No shipment matches this tracking number or reference."
    )
    yield _finding("no_shipment", message, section=section.row, billed=_sum(section.lines))
    yield from _repeated(section.lines, invoice.currency, section.row, None)


def _against_price(
    invoice: Invoice,
    shipment: ShipmentFacts,
    sections: list[Section],
    groups: dict[str, list[Line]],
    tolerance: Decimal,
):
    price, money = shipment.price, invoice.currency
    first = sections[0].row
    if price is None or price.currency != invoice.currency:
        reason = (
            "it has no saved price"
            if price is None
            else f"its price is in {price.currency}, not {money}"
        )
        yield _finding(
            "cant_check",
            f"The amounts for {shipment.reference} cannot be checked: {reason}.",
            section=first,
            shipment=shipment.id,
        )
        return
    about: dict[str, Any] = {"shipment": shipment.id, "price": price.id}
    # Each section states a weight for the shipment, so they are not added up.
    weights = [s.billed_kg for s in sections if s.billed_kg is not None]
    if weights and max(weights) > price.chargeable_kg * (1 + WEIGHT_TOLERANCE):
        billed_kg = max(weights)
        yield _finding(
            "weight_above",
            f"Billed for {billed_kg.normalize():f} kg; the expected chargeable weight is "
            f"{price.chargeable_kg.normalize():f} kg.",
            section=first,
            billed=billed_kg,
            expected=price.chargeable_kg,
            **about,
        )
    agreed: dict[str, Decimal] = {}
    for code, label, amount in price.lines:
        key = line_key(code, label)
        agreed[key] = agreed.get(key, Decimal(0)) + amount
    conditional = {charge_key(name) for name, always in price.card_surcharges if not always}
    for key, lines in groups.items():
        billed, expected = _sum(lines), agreed.get(key)
        where: dict[str, Any] = {
            "section": _section_of(sections, lines[0]),
            "line": lines[0].row,
            **about,
        }
        name = "Freight" if key == "freight" else lines[0].name
        if expected is not None:
            if billed - expected > tolerance:
                yield _finding(
                    "freight_above" if key == "freight" else "surcharge_above",
                    f"{name} billed at {money} {billed:.2f}; the agreed price is "
                    f"{money} {expected:.2f}.",
                    billed=billed,
                    expected=expected,
                    **where,
                )
        elif key in conditional:
            yield _finding(
                "surcharge_confirm",
                f"{name} of {money} {billed:.2f} is charged only when it applies. "
                "Confirm that it applies.",
                billed=billed,
                **where,
            )
        elif key != "freight":
            yield _finding(
                "surcharge_unknown",
                f"{name} of {money} {billed:.2f} is not on the rate card.",
                billed=billed,
                **where,
            )


def _section_of(sections: list[Section], line: Line) -> str:
    return next(s.row for s in sections if line in s.lines)


def _shipment(invoice: Invoice, sections: list[Section], others: Others, tolerance: Decimal):
    """Everything about one shipment, however many sections the invoice gives it."""
    shipment = sections[0].shipment
    assert shipment is not None
    first = sections[0].row
    lines = [line for s in sections for line in s.lines]
    about: dict[str, Any] = {"section": first, "shipment": shipment.id, "billed": _sum(lines)}
    if shipment.carrier_id != invoice.carrier_id:
        yield _finding(
            "wrong_carrier",
            f"{shipment.reference} was not shipped with this invoice's carrier.",
            **about,
        )
    if shipment.cancelled:
        yield _finding("cancelled", f"{shipment.reference} was cancelled.", **about)
    groups: dict[str, list[Line]] = {}
    for line in lines:
        groups.setdefault(line_key(line.kind, line.name), []).append(line)
    yield from _against_price(invoice, shipment, sections, groups, tolerance)
    yield from _repeated(lines, invoice.currency, first, shipment.id)
    for key, group in groups.items():
        if other := others.billed.get((shipment.id, key)):
            yield _finding(
                "already_billed",
                f'"{group[0].name}" for {shipment.reference} is also on invoice {other}.',
                section=_section_of(sections, group[0]),
                line=group[0].row,
                shipment=shipment.id,
                billed=_sum(group),
            )


def check(invoice: Invoice, others: Others, tolerance: Decimal) -> list[Finding]:
    found: list[Finding] = []
    money = invoice.currency
    if others.duplicate:
        found.append(
            _finding("duplicate_invoice", "This carrier already sent an invoice with this number.")
        )
    lines = [line for s in invoice.sections for line in s.lines] + invoice.loose
    added = _sum(lines) + (invoice.tax or Decimal(0))
    if abs(invoice.total - added) > tolerance:
        found.append(
            _finding(
                "total_mismatch",
                f"The total is {money} {invoice.total:.2f}; the charges and tax add up to "
                f"{money} {added:.2f}.",
                billed=invoice.total,
                expected=added,
            )
        )
    by_shipment: dict[UUID, list[Section]] = {}
    for section in invoice.sections:
        if section.shipment is not None:
            by_shipment.setdefault(section.shipment.id, []).append(section)
    for section in invoice.sections:
        if section.shipment is None:
            found.extend(_unmatched(invoice, section))
        elif by_shipment[section.shipment.id][0] is section:
            sections = by_shipment[section.shipment.id]
            found.extend(_shipment(invoice, sections, others, tolerance))
    found.extend(
        _finding(
            "not_tied",
            f'"{line.name}" for {money} {line.amount:.2f} is not tied to a shipment.',
            line=line.row,
            billed=line.amount,
        )
        for line in invoice.loose
    )
    return found
