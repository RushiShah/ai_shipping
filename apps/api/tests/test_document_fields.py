from app.documents import fields

INVOICE = "commercial_invoice"


def complete_invoice(**extra):
    return fields.clean(
        INVOICE,
        {
            "invoice_number": "INV-1",
            "invoice_date": "2026-03-01",
            "seller_name": "Acme",
            "buyer_name": "Gulf",
            "currency": "usd",
            "total_value": "100.00",
            "items": [{"id": "a", "description": "Pumps", "quantity": 4}],
            **extra,
        },
    )


def test_a_complete_document_is_missing_nothing():
    assert fields.missing(INVOICE, complete_invoice()) == []


def test_mandatory_fields_and_rows_are_reported_missing():
    empty = fields.clean(INVOICE, {})
    assert fields.missing(INVOICE, empty) == [
        "invoice_number",
        "invoice_date",
        "seller_name",
        "buyer_name",
        "currency",
        "total_value",
        "items",
    ]
    assert fields.missing("packing_list", fields.clean("packing_list", {})) == [
        "consignee_name",
        "packages",
    ]
    partial = complete_invoice(items=[{"id": "a", "description": "Pumps"}])
    assert fields.missing(INVOICE, partial) == ["items.a.quantity"]


def test_clean_blanks_invalid_values_and_keeps_the_rest():
    data = complete_invoice(
        currency="rupees",
        invoice_date="soon",
        surprise="x",
        seller_country="in",
        buyer_city="   ",
        items=[{"id": "a", "description": "Pumps", "quantity": -1, "unit_price": "2.50"}],
    )
    assert data["currency"] is None and data["invoice_date"] is None
    assert data["seller_country"] == "IN" and data["buyer_city"] is None
    assert data["invoice_number"] == "INV-1" and "surprise" not in data
    assert data["items"][0]["quantity"] is None and data["items"][0]["unit_price"] == "2.50"


def test_rows_always_have_distinct_ids():
    data = fields.clean(INVOICE, {"items": [{"description": "A"}, {"id": "r1"}, {"id": "r1"}]})
    assert len({row["id"] for row in data["items"]}) == 3


def test_low_confidence_clears_when_edited_or_ticked():
    original = complete_invoice()
    confidence = {"invoice_number": 0.5, "items.a.quantity": 0.79, "seller_name": 0.8}
    low = ["invoice_number", "items.a.quantity"]
    assert fields.unchecked(original, confidence, [], original) == low
    assert fields.unchecked(original, confidence, ["invoice_number"], original) == low[1:]
    edited = complete_invoice(invoice_number="INV-2")
    assert fields.unchecked(edited, confidence, [], original) == low[1:]
    removed = complete_invoice(items=[])
    assert fields.unchecked(removed, confidence, [], original) == low[:1]


FREIGHT = "freight_invoice"


def test_freight_clean_and_missing():
    data = fields.clean(
        FREIGHT,
        {"total": "-1", "charges": [{"id": "c1", "name": "Fuel", "amount": "5", "kind": "tax"}]},
    )
    assert data["total"] is None and data["charges"][0]["kind"] is None
    assert fields.missing(FREIGHT, data) == [
        "invoice_number",
        "invoice_date",
        "carrier_name",
        "currency",
        "total",
        "charges.c1.kind",
    ]
    assert "charges" in fields.missing(FREIGHT, fields.clean(FREIGHT, {"charges": []}))
