"""Where documents disagree. Plain rules, computed when read so they never go stale."""

import re
from dataclasses import dataclass
from decimal import Decimal

INVOICE, PACKING, SHIPMENT = "Commercial invoice", "Packing list", "Shipment"
KG_PER_LB = Decimal("0.45359237")


@dataclass(frozen=True)
class Difference:
    check: str
    field: str
    left_label: str
    left_value: str
    right_label: str
    right_value: str
    reason: str


@dataclass
class ShipmentFacts:
    consignee: str | None
    shipper: str | None
    quantity: int | None
    weight_kg: Decimal | int | None


def _same_text(a: str, b: str) -> bool:
    """Ignoring case, spacing and punctuation."""
    return re.sub(r"[\W_]+", "", a.casefold()) == re.sub(r"[\W_]+", "", b.casefold())


def _kg(value, unit: str | None) -> Decimal | None:
    if value is None or unit is None:
        return None
    return Decimal(str(value)) * (KG_PER_LB if unit == "lb" else 1)


def _apart(a: Decimal, b: Decimal) -> bool:
    return abs(a - b) > max(a, b) * Decimal("0.01")


def _show_kg(value: Decimal) -> str:
    return f"{value.quantize(Decimal('0.001'))} kg"


def _quantity(data: dict) -> int | None:
    values = [row["quantity"] for row in data.get("items", [])]
    return sum(values) if values and None not in values else None


def _by_description(data: dict) -> dict[str, tuple[str, int]]:
    found: dict[str, tuple[str, int]] = {}
    for row in data.get("items", []):
        if row["description"] and row["quantity"] is not None:
            key = re.sub(r"[\W_]+", "", row["description"].casefold())
            label, total = found.get(key, (row["description"], 0))
            found[key] = (label, total + row["quantity"])
    return found


def _package_kg(data: dict) -> Decimal | None:
    weights = [
        (row["count"], _kg(row["weight"], row["weight_unit"])) for row in data.get("packages", [])
    ]
    if not weights or any(count is None or kg is None for count, kg in weights):
        return None
    return sum((count * kg for count, kg in weights), Decimal(0))


def _between_documents(invoice: dict, packing: dict) -> list[Difference]:
    found: list[Difference] = []

    def add(check, field, left, right, reason):
        found.append(Difference(check, field, INVOICE, str(left), PACKING, str(right), reason))

    for check, field, mine, theirs in (
        ("invoice_reference", "Invoice number", "invoice_number", "invoice_reference"),
        ("consignee", "Consignee", "buyer_name", "consignee_name"),
        ("shipper", "Shipper", "seller_name", "shipper_name"),
    ):
        left, right = invoice.get(mine), packing.get(theirs)
        if left and right and not _same_text(left, right):
            add(check, field, left, right, f"The {field.lower()} is not the same on both")

    left_total, right_total = _quantity(invoice), _quantity(packing)
    if left_total is not None and right_total is not None and left_total != right_total:
        add(
            "total_quantity",
            "Total item quantity",
            left_total,
            right_total,
            "The total quantities differ",
        )
    lines, packed = _by_description(invoice), _by_description(packing)
    if lines and packed:
        for key in [*lines, *(k for k in packed if k not in lines)]:
            left_line, right_line = lines.get(key), packed.get(key)
            if left_line and right_line and left_line[1] == right_line[1]:
                continue
            name = (left_line or right_line or ("", 0))[0]
            add(
                "quantity",
                f"Quantity of {name}",
                left_line[1] if left_line else "not listed",
                right_line[1] if right_line else "not listed",
                "The quantity of this item differs",
            )

    left_kg = _kg(invoice.get("gross_weight"), invoice.get("weight_unit"))
    right_kg = _kg(packing.get("gross_weight"), packing.get("weight_unit"))
    if left_kg and right_kg and _apart(left_kg, right_kg):
        add(
            "gross_weight",
            "Gross weight",
            _show_kg(left_kg),
            _show_kg(right_kg),
            "The gross weights differ by more than 1%",
        )
    return found


def _invoice_total(invoice: dict) -> list[Difference]:
    rows = invoice.get("items", [])
    total = invoice.get("total_value")
    if total is None or not rows:
        return []
    if any(r["quantity"] is None or r["unit_price"] is None for r in rows):
        return []
    lines = sum((r["quantity"] * Decimal(r["unit_price"]) for r in rows), Decimal(0))
    if abs(lines - Decimal(total)) <= Decimal("0.01"):
        return []
    return [
        Difference(
            "invoice_total",
            "Total value",
            "Sum of invoice lines",
            f"{lines:.2f}",
            INVOICE,
            total,
            "Quantity times unit price does not add up to the total",
        )
    ]


def _packing_weights(packing: dict) -> list[Difference]:
    found = []
    gross = _kg(packing.get("gross_weight"), packing.get("weight_unit"))
    net = _kg(packing.get("net_weight"), packing.get("weight_unit"))
    packages = _package_kg(packing)
    if gross and packages and _apart(gross, packages):
        found.append(
            Difference(
                "package_weight",
                "Gross weight",
                "Sum of packages",
                _show_kg(packages),
                PACKING,
                _show_kg(gross),
                "The package weights do not add up to the gross weight",
            )
        )
    if gross and net and net > gross:
        found.append(
            Difference(
                "net_weight",
                "Net weight",
                "Net weight",
                _show_kg(net),
                "Gross weight",
                _show_kg(gross),
                "The net weight is more than the gross weight",
            )
        )
    return found


def _against_shipment(
    invoice: dict | None, packing: dict | None, shipment: ShipmentFacts
) -> list[Difference]:
    found: list[Difference] = []
    documents = [(INVOICE, invoice, "buyer_name", "seller_name")]
    documents.append((PACKING, packing, "consignee_name", "shipper_name"))

    def add(check, field, label, mine, theirs):
        reason = f"The {field.lower()} is not the same as on the shipment"
        found.append(Difference(check, field, label, str(mine), SHIPMENT, str(theirs), reason))

    for label, data, consignee, shipper in documents:
        if data is None:
            continue
        for check, field, key, theirs in (
            ("consignee", "Consignee", consignee, shipment.consignee),
            ("shipper", "Shipper", shipper, shipment.shipper),
        ):
            mine = data.get(key)
            if mine and theirs and not _same_text(mine, theirs):
                add(check, field, label, mine, theirs)
        quantity = _quantity(data)
        if quantity is not None and shipment.quantity and quantity != shipment.quantity:
            add("total_quantity", "Total item quantity", label, quantity, shipment.quantity)

    # One weight comparison, from the best source available.
    sources = []
    if packing:
        sources.append((PACKING, _kg(packing.get("gross_weight"), packing.get("weight_unit"))))
        sources.append((PACKING, _package_kg(packing)))
    if invoice:
        sources.append((INVOICE, _kg(invoice.get("gross_weight"), invoice.get("weight_unit"))))
    label, weight = next(((s, kg) for s, kg in sources if kg), ("", None))
    if weight and shipment.weight_kg and _apart(weight, Decimal(str(shipment.weight_kg))):
        theirs = _show_kg(Decimal(str(shipment.weight_kg)))
        add("gross_weight", "Gross weight", label, _show_kg(weight), theirs)
    return found


def compare(
    invoice: dict | None, packing: dict | None, shipment: ShipmentFacts | None
) -> list[Difference]:
    """A rule is skipped when either of its values is absent."""
    found: list[Difference] = []
    if invoice and packing:
        found += _between_documents(invoice, packing)
    if invoice:
        found += _invoice_total(invoice)
    if packing:
        found += _packing_weights(packing)
    if shipment:
        found += _against_shipment(invoice, packing, shipment)
    return found
