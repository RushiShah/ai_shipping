import pytest

from app.documents import fields
from app.documents.checks import ShipmentFacts, compare


def invoice(**extra):
    return fields.clean(
        "commercial_invoice",
        {
            "invoice_number": "INV-1",
            "seller_name": "Acme Exports",
            "buyer_name": "ACME  Trading, LLC.",
            "total_value": "100.00",
            "gross_weight": "100",
            "weight_unit": "kg",
            "items": [{"description": "Pumps", "quantity": 4, "unit_price": "25.00"}],
            **extra,
        },
    )


def packing(**extra):
    return fields.clean(
        "packing_list",
        {
            "invoice_reference": "inv-1",
            "shipper_name": "acme exports",
            "consignee_name": "acme trading llc",
            "gross_weight": "100",
            "net_weight": "90",
            "weight_unit": "kg",
            "items": [{"description": "pumps", "quantity": 4}],
            "packages": [{"count": 4, "weight": "25", "weight_unit": "kg"}],
            **extra,
        },
    )


def checks(*args):
    return {d.check for d in compare(*args)}


def test_a_matching_pair_has_no_differences():
    assert compare(invoice(), packing(), None) == []


@pytest.mark.parametrize(
    "inv,pack,expected",
    [
        ({}, {"invoice_reference": "INV-9"}, {"invoice_reference"}),
        ({}, {"consignee_name": "Someone Else"}, {"consignee"}),
        ({}, {"shipper_name": "Someone Else"}, {"shipper"}),
        ({}, {"items": [{"description": "Pumps", "quantity": 5}]}, {"total_quantity", "quantity"}),
        ({}, {"items": [{"description": "Valves", "quantity": 4}]}, {"quantity"}),
        ({"gross_weight": "120"}, {}, {"gross_weight"}),
        ({"total_value": "101.00"}, {}, {"invoice_total"}),
        ({}, {"packages": [{"count": 3, "weight": "25", "weight_unit": "kg"}]}, {"package_weight"}),
        ({}, {"net_weight": "110"}, {"net_weight"}),
    ],
)
def test_each_rule_flags_its_case(inv, pack, expected):
    assert checks(invoice(**inv), packing(**pack), None) == expected


def test_a_difference_names_both_documents_and_values():
    [found] = compare(invoice(), packing(consignee_name="Other"), None)
    assert (found.field, found.left_label, found.left_value) == (
        "Consignee",
        "Commercial invoice",
        "ACME  Trading, LLC.",
    )
    assert (found.right_label, found.right_value) == ("Packing list", "Other")
    assert found.reason


def test_weights_convert_units_and_allow_one_percent():
    pounds = invoice(gross_weight="220.462", weight_unit="lb")
    assert checks(pounds, packing(), None) == set()
    assert checks(invoice(gross_weight="101"), packing(), None) == set()
    assert checks(invoice(gross_weight="101.5"), packing(), None) == {"gross_weight"}


def test_package_weights_are_count_times_weight():
    rows = [{"count": 2, "weight": "50", "weight_unit": "kg"}]
    assert checks(None, packing(packages=rows), None) == set()


def test_absent_values_skip_their_check():
    assert compare(invoice(gross_weight=None, total_value=None), packing(), None) == []
    unpriced = invoice(total_value="1", items=[{"description": "Pumps", "quantity": 4}])
    assert checks(unpriced, packing(), None) == set()
    assert compare(None, None, None) == []
    assert compare(invoice(), None, None) == []


def test_the_shipment_is_compared_when_there_is_one():
    same = ShipmentFacts("acme trading llc", "Acme Exports", 4, 100)
    assert compare(invoice(), packing(), same) == []
    other = ShipmentFacts("Other", "Acme Exports", 9, 300)
    found = compare(invoice(), packing(), other)
    assert {d.check for d in found} == {"consignee", "total_quantity", "gross_weight"}
    assert all(d.right_label == "Shipment" for d in found)
    assert compare(invoice(), packing(), ShipmentFacts(None, None, None, None)) == []
