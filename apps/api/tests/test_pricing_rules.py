from decimal import Decimal as D

import pytest

from app.pricing.rules import (
    DEFAULT_DIVISOR,
    Band,
    Card,
    Package,
    Surcharge,
    check_bands,
    price,
)

BANDS = [Band(D(100), D("2.40")), Band(D(500), D("1.90")), Band(None, D("1.50"))]


def card(**changes) -> Card:
    values = {
        "currency": "USD",
        "minimum_charge": D("80.00"),
        "divisor": 3000,
        "bands": BANDS,
        "surcharges": [
            Surcharge("Fuel", "percent", D(12), always=True),
            Surcharge("Remote delivery", "fixed", D(25), always=False),
        ],
    }
    return Card(**values | changes)


def box(weight, count=1, unit="kg", size=None, size_unit="cm") -> Package:
    length, width, height = (D(s) for s in size) if size else (None, None, None)
    return Package(count, D(weight), unit, length, width, height, size_unit if size else None)


@pytest.mark.parametrize(
    ("weight", "rate", "freight"),
    [("100", "2.40", "240.00"), ("100.001", "1.90", "190.00"), ("501", "1.50", "751.50")],
)
def test_the_whole_weight_is_priced_at_its_band(weight, rate, freight):
    result = price(card(), [box(weight)])
    assert (result.rate_per_kg, result.lines[0].amount) == (D(rate), D(freight))


def test_the_minimum_charge_applies_before_percentages():
    result = price(card(), [box("10")])
    assert [(line.label, line.amount) for line in result.lines] == [
        ("Freight", D("80.00")),
        ("Fuel (12%)", D("9.60")),
    ]
    assert result.total == D("89.60") and result.minimum_applied is True


def test_bulky_goods_are_charged_by_volume():
    result = price(card(), [box("10", count=2, size=("100", "60", "50"))])
    assert (result.actual_kg, result.volume_kg, result.chargeable_kg) == (D(20), D(200), D(200))
    assert result.lines[0].amount == D("380.00")


def test_pounds_and_inches_are_converted():
    result = price(card(), [box("100", unit="lb", size=("10", "10", "10"), size_unit="in")])
    assert result.actual_kg == D("45.359")
    assert result.volume_kg == D("5.462")  # 25.4 cm cubed / 3000


def test_packages_without_dimensions_count_by_weight_and_say_so():
    result = price(card(), [box("50"), box("1", size=("300", "100", "100"))])
    assert (result.actual_kg, result.volume_kg) == (D(51), D(1000))
    assert result.missing_dimensions is True
    assert price(card(), [box("50", size=("10", "10", "10"))]).missing_dimensions is False


def test_conditional_surcharges_are_not_in_the_expected_price():
    labels = [line.label for line in price(card(), [box("200")]).lines]
    assert labels == ["Freight", "Fuel (12%)"]
    fixed = card(surcharges=[Surcharge("Handling", "fixed", D("15.5"), always=True)])
    assert price(fixed, [box("200")]).total == D("395.50")


def test_each_line_is_rounded_half_up():
    exact = card(
        minimum_charge=D(0),
        bands=[Band(None, D("0.005"))],
        surcharges=[Surcharge("Fuel", "percent", D(50), always=True)],
    )
    result = price(exact, [box("1")])
    assert [line.amount for line in result.lines] == [D("0.01"), D("0.01")]
    assert result.total == D("0.02")


def test_no_packages_means_no_price():
    assert price(card(), []) is None


@pytest.mark.parametrize(
    "bands",
    [
        [],
        [Band(D(100), D(1))],
        [Band(None, D(1)), Band(D(100), D(1))],
        [Band(D(100), D(1)), Band(D(100), D(1)), Band(None, D(1))],
        [Band(D(200), D(1)), Band(D(100), D(1)), Band(None, D(1))],
    ],
)
def test_bands_must_rise_and_end_open(bands):
    with pytest.raises(ValueError):
        check_bands(bands)
    check_bands(BANDS)


def test_very_large_values_do_not_overflow():
    huge = box("999999999.999", count=100_000, size=("999999999",) * 3)
    assert price(card(), [huge] * 500).total > 0


def test_the_default_divisors():
    assert DEFAULT_DIVISOR == {"parcel": 5000, "air": 5000, "road": 3000, "ocean": 1000}
