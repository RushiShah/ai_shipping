"""Sample documents for the simulated reader. Run `python -m app.documents.samples` to write them.

Each is a small readable PDF, built byte for byte the same every time: the mock recognises a
file by its hash, so any change here needs the files written again.
"""

from dataclasses import dataclass, field
from pathlib import Path

INVOICE, PACKING = "commercial_invoice", "packing_list"
FREIGHT = "freight_invoice"

# The invented carrier whose invoices the demo checks.
CARRIER = "Northwind Test Carrier"


@dataclass(frozen=True)
class Sample:
    doc_type: str
    data: dict
    low: dict[str, float] = field(default_factory=dict)  # doubtful readings
    fails: str | None = None  # "once" or "always"


def _invoice(number: str, **changes) -> dict:
    data = {
        "invoice_number": number,
        "invoice_date": "2026-03-02",
        "seller_name": "Western Pumps Pvt Ltd",
        "seller_address": "12 MIDC Road",
        "seller_city": "Pune",
        "seller_country": "IN",
        "buyer_name": "Gulf Industrial Supplies LLC",
        "buyer_address": "Warehouse 7, Al Quoz",
        "buyer_city": "Dubai",
        "buyer_country": "AE",
        "currency": "USD",
        "total_value": "5400.00",
        "gross_weight": "240",
        "weight_unit": "kg",
        "items": [
            {
                "id": "r1",
                "description": "Centrifugal pump",
                "quantity": 4,
                "unit_price": "1200.00",
                "country_of_origin": "IN",
            },
            {
                "id": "r2",
                "description": "Seal kit",
                "quantity": 20,
                "unit_price": "30.00",
                "country_of_origin": "IN",
            },
        ],
    }
    return {**data, **changes}


def _package(row: str, identifier: str, count: int, weight: str) -> dict:
    return {
        "id": row,
        "identifier": identifier,
        "count": count,
        "weight": weight,
        "weight_unit": "kg",
        "length": "60",
        "width": "40",
        "height": "40",
        "dimension_unit": "cm",
    }


def _packing(number: str, reference: str, pumps: int, kits: int, gross: str) -> dict:
    return {
        "packing_list_number": number,
        "packing_date": "2026-03-02",
        "invoice_reference": reference,
        "shipper_name": "Western Pumps Pvt Ltd",
        "consignee_name": "Gulf Industrial Supplies LLC",
        "gross_weight": gross,
        "net_weight": "160",
        "weight_unit": "kg",
        "items": [
            {"id": "r1", "description": "Centrifugal pump", "quantity": pumps},
            {"id": "r2", "description": "Seal kit", "quantity": kits},
        ],
        "packages": [
            _package("r1", "CRATE-A", pumps, "55"),
            _package("r2", "CARTON-B", 1, "20"),
        ],
    }


def charge(row: str, section: str | None, name: str, amount: str) -> dict:
    kind = "freight" if name == "Freight" else "surcharge"
    return {"id": row, "shipment": section, "name": name, "amount": amount, "kind": kind}


def billed_shipment(row: str, tracking: str, weight: str) -> dict:
    return {"id": row, "tracking_number": tracking, "billed_weight": weight, "weight_unit": "kg"}


def freight_invoice(number: str, shipments: list, charges: list, *, tax: str, total: str) -> dict:
    return {
        "invoice_number": number,
        "invoice_date": "2026-03-10",
        "carrier_name": CARRIER,
        "currency": "USD",
        "tax": tax,
        "total": total,
        "shipments": shipments,
        "charges": charges,
    }


SAMPLES: dict[str, Sample] = {
    "matching-invoice.pdf": Sample(INVOICE, _invoice("INV-2026-001")),
    "matching-packing-list.pdf": Sample(PACKING, _packing("PL-001", "INV-2026-001", 4, 20, "240")),
    "differences-invoice.pdf": Sample(INVOICE, _invoice("INV-2026-002")),
    "differences-packing-list.pdf": Sample(
        PACKING, _packing("PL-002", "INV-2026-002", 3, 18, "185")
    ),
    "low-confidence-invoice.pdf": Sample(
        INVOICE, _invoice("INV-2026-003"), low={"total_value": 0.55, "buyer_name": 0.62}
    ),
    "missing-field-invoice.pdf": Sample(
        INVOICE, _invoice("INV-2026-004", invoice_date=None, currency=None)
    ),
    "flaky-invoice.pdf": Sample(INVOICE, _invoice("INV-2026-005"), fails="once"),
    "always-fails.pdf": Sample(INVOICE, _invoice("INV-2026-006"), fails="always"),
    "freight-invoice-clean.pdf": Sample(
        FREIGHT,
        freight_invoice(
            "NTC-2001",
            [billed_shipment("s1", "NTC000000001", "100")],
            [
                charge("c1", "s1", "Freight", "500.00"),
                charge("c2", "s1", "Fuel surcharge", "50.00"),
            ],
            tax="99.00",
            total="649.00",
        ),
    ),
    "freight-invoice-problems.pdf": Sample(
        FREIGHT,
        freight_invoice(
            "NTC-2002",
            [billed_shipment("s1", "NTC000000002", "120")],
            [
                charge("c1", "s1", "Freight", "600.00"),
                charge("c2", "s1", "Fuel", "50.00"),
                charge("c3", "s1", "Congestion", "40.00"),
                charge("c4", "s1", "Remote area", "25.00"),
                charge("c5", None, "Handling", "15.00"),
            ],
            tax="0.00",
            total="800.00",
        ),
    ),
}


def _lines(name: str, data: dict) -> list[str]:
    lines = [f"SAMPLE DOCUMENT ({name})", ""]
    for key, value in data.items():
        if isinstance(value, list):
            lines.append(f"{key}:")
            lines += [
                "  " + ", ".join(f"{k} {v}" for k, v in row.items() if k != "id" and v is not None)
                for row in value
            ]
        elif value is not None:
            lines.append(f"{key.replace('_', ' ')}: {value}")
    return lines


def _text(line: str) -> str:
    return line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def build(name: str) -> bytes:
    return render(name, SAMPLES[name].data)


def render(name: str, data: dict) -> bytes:
    """A one-page PDF listing the contents."""
    shown = "".join(f"({_text(line)}) '\n" for line in _lines(name, data))
    stream = f"BT /F1 9 Tf 14 TL 40 800 Td\n{shown}ET".encode()
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] "
        b"/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Length %d >>\nstream\n%s\nendstream" % (len(stream), stream),
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (number, body)
    start = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\n" % (len(objects) + 1)
    out += b"startxref\n%d\n%%%%EOF\n" % start
    return bytes(out)


def write(folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    for name in SAMPLES:
        (folder / name).write_bytes(build(name))


if __name__ == "__main__":
    write(Path(__file__).resolve().parents[4] / "samples" / "documents")
