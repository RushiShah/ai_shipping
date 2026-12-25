from decimal import Decimal as D
from uuid import uuid4

from app.invoices import rules

CARRIER = uuid4()


def price(**extra) -> rules.PriceFacts:
    values = {
        "id": uuid4(),
        "currency": "USD",
        "chargeable_kg": D("100"),
        "lines": [("freight", "Freight", D("100.00")), ("surcharge", "Fuel (10%)", D("10.00"))],
        "card_surcharges": [("Fuel", True), ("Remote area", False)],
    }
    return rules.PriceFacts(**{**values, **extra})


def shipment(**extra) -> rules.ShipmentFacts:
    values = {
        "id": uuid4(),
        "reference": "SHP-1",
        "carrier_id": CARRIER,
        "cancelled": False,
        "price": price(),
    }
    return rules.ShipmentFacts(**{**values, **extra})


def freight(amount, row="c1") -> rules.Line:
    return rules.Line(row, "Freight", "freight", D(amount))


def extra(name, amount, row="c2") -> rules.Line:
    return rules.Line(row, name, "surcharge", D(amount))


def section(found, *lines, row="s1", billed_kg=None, ambiguous=False) -> rules.Section:
    kg = None if billed_kg is None else D(billed_kg)
    return rules.Section(row, found, ambiguous, kg, list(lines))


def invoice(*sections, loose=(), tax=None, total=None) -> rules.Invoice:
    lines = [line for s in sections for line in s.lines] + list(loose)
    if total is None:
        total = sum((line.amount for line in lines), D(0)) + D(tax or 0)
    tax = None if tax is None else D(tax)
    return rules.Invoice(CARRIER, "USD", tax, D(total), list(sections), list(loose))


def check(given, *, duplicate=False, billed=None, tolerance="1.00") -> list[rules.Finding]:
    return rules.check(given, rules.Others(duplicate, billed or {}), D(tolerance))


def kinds(findings) -> list[str]:
    return [f.kind for f in findings]


def test_charge_key():
    assert {rules.charge_key(n) for n in ("FUEL SURCHARGE", "Fuel (14%)", " fuel ")} == {"fuel"}
    assert rules.charge_key("Remote-area surcharges") == "remote area"


def test_clean_invoice_has_no_findings():
    lines = (freight("100.00"), extra("Fuel surcharge", "10.00"))
    assert check(invoice(section(shipment(), *lines, billed_kg="100"), tax="19.80")) == []


def test_freight_tolerance_edge():
    for amount in ("101.00", "50.00"):
        assert check(invoice(section(shipment(), freight(amount)))) == []
    [found] = check(invoice(section(shipment(), freight("101.01"))))
    assert (found.kind, found.billed, found.expected) == ("freight_above", D("101.01"), D("100.00"))
    assert found.message == "Freight billed at USD 101.01; the agreed price is USD 100.00."


def test_weight_over_one_percent():
    assert check(invoice(section(shipment(), freight("100"), billed_kg="101"))) == []
    [found] = check(invoice(section(shipment(), freight("100"), billed_kg="101.001")))
    assert (found.kind, found.billed, found.expected) == ("weight_above", D("101.001"), D("100"))


def test_surcharge_above():
    [found] = check(invoice(section(shipment(), freight("100"), extra("Fuel", "14.00"))))
    assert (found.kind, found.line_row, found.billed, found.expected) == (
        "surcharge_above",
        "c2",
        D("14.00"),
        D("10.00"),
    )


def test_surcharge_not_on_card():
    [found] = check(invoice(section(shipment(), extra("Congestion", "40.00"))))
    assert (found.kind, found.billed, found.expected) == ("surcharge_unknown", D("40.00"), None)


def test_conditional_surcharge_asks_to_confirm():
    [found] = check(invoice(section(shipment(), extra("Remote area surcharge", "25.00"))))
    assert (found.kind, found.billed, found.expected) == ("surcharge_confirm", D("25.00"), None)


def test_split_sections_are_summed():
    one = shipment()
    given = invoice(
        section(one, freight("60", "c1"), row="s1"),
        section(one, freight("60", "c2"), row="s2"),
    )
    found = check(given)
    assert [(f.kind, f.billed, f.expected) for f in found if f.kind == "freight_above"] == [
        ("freight_above", D("120.00"), D("100.00"))
    ]


def test_repeated_line():
    lines = (extra("Fuel", "5.00", "c1"), extra("FUEL SURCHARGE", "5.00", "c2"))
    [found] = check(invoice(section(shipment(), *lines)))
    assert (found.kind, found.line_row, found.billed) == ("repeated_line", "c2", D("5.00"))


def test_already_billed():
    one = shipment()
    given = invoice(section(one, freight("100"), extra("Fuel", "10.00")))
    [found] = check(given, billed={(one.id, "fuel"): "F-7"})
    assert (found.kind, found.line_row, found.billed) == ("already_billed", "c2", D("10.00"))
    assert "F-7" in found.message


def test_duplicate_invoice():
    assert kinds(check(invoice(section(shipment(), freight("100"))), duplicate=True)) == [
        "duplicate_invoice"
    ]


def test_unmatched_and_ambiguous():
    [plain] = check(invoice(section(None, freight("100"))))
    [doubtful] = check(invoice(section(None, freight("100"), ambiguous=True)))
    assert plain.kind == doubtful.kind == "no_shipment"
    assert plain.billed == D("100.00") and "More than one shipment" not in plain.message
    assert "More than one shipment" in doubtful.message


def test_wrong_carrier_and_cancelled():
    other = shipment(carrier_id=uuid4(), cancelled=True)
    found = check(invoice(section(other, freight("150"))))
    assert kinds(found) == ["wrong_carrier", "cancelled", "freight_above"]


def test_cant_check():
    for unpriced in (shipment(price=None), shipment(price=price(currency="EUR"))):
        given = invoice(
            section(unpriced, freight("900"), row="s1", billed_kg="999"),
            section(unpriced, extra("Congestion", "1.00"), row="s2"),
        )
        assert kinds(check(given)) == ["cant_check"]
        assert kinds(check(given, billed={(unpriced.id, "freight"): "F-7"})) == [
            "cant_check",
            "already_billed",
        ]


def test_not_tied():
    [found] = check(invoice(loose=[extra("Handling", "15.00")]))
    assert (found.kind, found.line_row, found.billed) == ("not_tied", "c2", D("15.00"))


def test_total_mismatch():
    def one(total):
        return check(invoice(section(shipment(), freight("100")), tax="18", total=total))

    assert one("119.00") == []
    for total in ("119.01", "116.99"):
        [found] = one(total)
        assert (found.kind, found.billed, found.expected) == (
            "total_mismatch",
            D(total),
            D("118.00"),
        )
