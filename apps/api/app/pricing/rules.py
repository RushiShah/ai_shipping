"""What a rate card charges for a set of packages. Exact decimals, no database."""

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal, localcontext

LB_KG = Decimal("0.45359237")
IN_CM = Decimal("2.54")
DEFAULT_DIVISOR: dict[str, int] = {"parcel": 5000, "air": 5000, "road": 3000, "ocean": 1000}
_CENT = Decimal("0.01")
_GRAM = Decimal("0.001")


@dataclass(frozen=True)
class Package:
    """One kind of package: weight and size are for each of the `count`."""

    count: int
    weight: Decimal
    weight_unit: str
    length: Decimal | None = None
    width: Decimal | None = None
    height: Decimal | None = None
    dimension_unit: str | None = None


@dataclass(frozen=True)
class Band:
    up_to_kg: Decimal | None  # None for the open-ended last band
    per_kg: Decimal


@dataclass(frozen=True)
class Surcharge:
    name: str
    kind: str  # percent (of freight) | fixed
    value: Decimal
    always: bool  # False: agreed, but charged only when it applies


@dataclass(frozen=True)
class Card:
    currency: str
    minimum_charge: Decimal
    divisor: int
    bands: list[Band]
    surcharges: list[Surcharge]


@dataclass(frozen=True)
class Line:
    code: str  # freight | surcharge
    label: str
    amount: Decimal


@dataclass(frozen=True)
class Price:
    actual_kg: Decimal
    volume_kg: Decimal
    chargeable_kg: Decimal
    rate_per_kg: Decimal
    minimum_applied: bool
    missing_dimensions: bool
    lines: list[Line]
    total: Decimal
    currency: str


def check_bands(bands: list[Band]) -> None:
    limits = [b.up_to_kg for b in bands]
    if not limits or limits[-1] is not None or None in limits[:-1]:
        raise ValueError("The last band, and only the last, has no upper weight")
    closed = [limit for limit in limits[:-1] if limit is not None]
    if any(low >= high for low, high in zip(closed, closed[1:], strict=False)):
        raise ValueError("Each band must end above the one before")


def _money(value: Decimal) -> Decimal:
    return value.quantize(_CENT, ROUND_HALF_UP)


def price(card: Card, packages: list[Package]) -> Price | None:
    if not packages:
        return None
    with localcontext() as context:
        context.prec = 60  # large counts and sizes must not lose or overflow digits
        actual = volume = Decimal(0)
        missing = False
        for p in packages:
            actual += p.weight * (LB_KG if p.weight_unit == "lb" else 1) * p.count
            if p.length is None or p.width is None or p.height is None:
                missing = True
                continue
            unit = IN_CM if p.dimension_unit == "in" else Decimal(1)
            volume += p.length * p.width * p.height * unit**3 * p.count / card.divisor
        actual = actual.quantize(_GRAM, ROUND_HALF_UP)
        volume = volume.quantize(_GRAM, ROUND_HALF_UP)
        chargeable = max(actual, volume)
        rate = next(b.per_kg for b in card.bands if b.up_to_kg is None or chargeable <= b.up_to_kg)
        by_weight = _money(chargeable * rate)
        freight = max(by_weight, _money(card.minimum_charge))
        lines = [Line("freight", "Freight", freight)]
        for s in card.surcharges:
            if not s.always:
                continue
            if s.kind == "percent":
                label = f"{s.name} ({s.value.normalize():f}%)"
                lines.append(Line("surcharge", label, _money(freight * s.value / 100)))
            else:
                lines.append(Line("surcharge", s.name, _money(s.value)))
        return Price(
            actual_kg=actual,
            volume_kg=volume,
            chargeable_kg=chargeable,
            rate_per_kg=rate,
            minimum_applied=freight > by_weight,
            missing_dimensions=missing,
            lines=lines,
            total=sum((line.amount for line in lines), Decimal(0)),
            currency=card.currency,
        )
