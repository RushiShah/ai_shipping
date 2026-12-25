"""The fields of each document type, and which of them still need attention."""

from datetime import date
from decimal import Decimal
from typing import Annotated, Any, Literal

from pydantic import BaseModel, BeforeValidator, Field, StringConstraints, ValidationError

from app.types import Country, Currency

LOW_CONFIDENCE = 0.8
MAX_ROWS = 500


def _blank(value: Any) -> Any:
    return None if isinstance(value, str) and not value.strip() else value


# Any field may be empty while a document is under review.
_BLANK = BeforeValidator(_blank)
Line = Annotated[
    Annotated[str, StringConstraints(strip_whitespace=True, max_length=300)] | None, _BLANK
]
Word = Annotated[
    Annotated[str, StringConstraints(strip_whitespace=True, max_length=100)] | None, _BLANK
]
Day = Annotated[date | None, _BLANK]
Code = Annotated[Country | None, _BLANK]
CurrencyCode = Annotated[Currency | None, _BLANK]
Money = Annotated[Annotated[Decimal, Field(ge=0, max_digits=14, decimal_places=2)] | None, _BLANK]
Weight = Annotated[Annotated[Decimal, Field(gt=0, max_digits=12, decimal_places=3)] | None, _BLANK]
Quantity = Annotated[Annotated[int, Field(ge=1, le=1_000_000_000)] | None, _BLANK]
Count = Annotated[Annotated[int, Field(ge=1, le=100_000)] | None, _BLANK]
WeightUnit = Annotated[Literal["kg", "lb"] | None, _BLANK]
DimensionUnit = Annotated[Literal["cm", "in"] | None, _BLANK]
ChargeKind = Annotated[Literal["freight", "surcharge"] | None, _BLANK]


class _Model(BaseModel):
    model_config = {"extra": "forbid"}


class _Row(_Model):
    id: Annotated[str, StringConstraints(min_length=1, max_length=20, pattern=r"^[\w-]+$")]


class InvoiceItem(_Row):
    description: Line = None
    quantity: Quantity = None
    unit_price: Money = None
    country_of_origin: Code = None


class PackingItem(_Row):
    description: Line = None
    quantity: Quantity = None


class Package(_Row):
    identifier: Word = None
    count: Count = None
    weight: Weight = None
    weight_unit: WeightUnit = None
    length: Weight = None
    width: Weight = None
    height: Weight = None
    dimension_unit: DimensionUnit = None


class BilledShipment(_Row):
    tracking_number: Word = None
    reference: Word = None
    billed_weight: Weight = None
    weight_unit: WeightUnit = None


class Charge(_Row):
    shipment: Word = None  # the id of a shipments row; empty for a charge on the whole invoice
    name: Word = None
    amount: Money = None
    kind: ChargeKind = None


class InvoiceData(_Model):
    invoice_number: Word = None
    invoice_date: Day = None
    seller_name: Word = None
    seller_address: Line = None
    seller_city: Word = None
    seller_country: Code = None
    buyer_name: Word = None
    buyer_address: Line = None
    buyer_city: Word = None
    buyer_country: Code = None
    currency: CurrencyCode = None
    total_value: Money = None
    gross_weight: Weight = None
    weight_unit: WeightUnit = None
    items: list[InvoiceItem] = Field([], max_length=MAX_ROWS)


class PackingListData(_Model):
    packing_list_number: Word = None
    packing_date: Day = None
    invoice_reference: Word = None
    shipper_name: Word = None
    consignee_name: Word = None
    gross_weight: Weight = None
    net_weight: Weight = None
    weight_unit: WeightUnit = None
    items: list[PackingItem] = Field([], max_length=MAX_ROWS)
    packages: list[Package] = Field([], max_length=MAX_ROWS)


class FreightData(_Model):
    """A carrier's bill to us."""

    invoice_number: Word = None
    invoice_date: Day = None
    carrier_name: Word = None
    currency: CurrencyCode = None
    tax: Money = None
    total: Money = None
    shipments: list[BilledShipment] = Field([], max_length=MAX_ROWS)
    charges: list[Charge] = Field([], max_length=MAX_ROWS)


MODELS: dict[str, type[_Model]] = {
    "commercial_invoice": InvoiceData,
    "packing_list": PackingListData,
    "freight_invoice": FreightData,
}
ROWS: dict[str, dict[str, type[_Row]]] = {
    "commercial_invoice": {"items": InvoiceItem},
    "packing_list": {"items": PackingItem, "packages": Package},
    "freight_invoice": {"shipments": BilledShipment, "charges": Charge},
}

_MANDATORY = {
    "commercial_invoice": (
        "invoice_number",
        "invoice_date",
        "seller_name",
        "buyer_name",
        "currency",
        "total_value",
    ),
    "packing_list": ("consignee_name",),
    "freight_invoice": (
        "invoice_number",
        "invoice_date",
        "carrier_name",
        "currency",
        "total",
    ),
}
_MANDATORY_ROWS: dict[str, dict[str, tuple[str, ...]]] = {
    "commercial_invoice": {"items": ("description", "quantity")},
    "packing_list": {"packages": ("count", "weight", "weight_unit")},
    "freight_invoice": {"charges": ("name", "amount", "kind")},
}


def _keep_valid(model: type[_Model], raw: dict, names: list[str], **fixed: Any) -> dict:
    """Each field on its own, so one bad value does not discard its neighbours."""
    kept: dict[str, Any] = dict(fixed)
    for name in names:
        try:
            model.model_validate({**fixed, name: raw.get(name)})
        except ValidationError:
            continue
        kept[name] = raw.get(name)
    return model.model_validate(kept).model_dump(mode="json")


def _clean_rows(model: type[_Row], raw: Any) -> list[dict]:
    rows = [r for r in raw if isinstance(r, dict)][:MAX_ROWS] if isinstance(raw, list) else []
    taken: set[str] = set()
    cleaned = []
    number = 0
    for row in rows:
        row_id = str(row.get("id") or "")
        if not row_id.replace("-", "").replace("_", "").isalnum() or row_id in taken:
            row_id = ""
        while not row_id or row_id[:20] in taken:
            number += 1
            row_id = f"r{number}"
        taken.add(row_id[:20])
        names = [n for n in model.model_fields if n != "id"]
        cleaned.append(_keep_valid(model, row, names, id=row_id[:20]))
    return cleaned


def clean(doc_type: str, raw: dict) -> dict:
    """Extractor output is untrusted: keep what fits the field types, blank the rest."""
    model = MODELS[doc_type]
    rows = ROWS[doc_type]
    data = _keep_valid(model, raw, [n for n in model.model_fields if n not in rows])
    for name, row_model in rows.items():
        data[name] = _clean_rows(row_model, raw.get(name))
    return data


def value_at(data: dict, path: str) -> Any:
    """The value at "field" or "rows.<row id>.field". KeyError if the row is gone."""
    parts = path.split(".")
    if len(parts) == 1:
        return data[path]
    name, row_id, field = parts
    for row in data[name]:
        if row["id"] == row_id:
            return row[field]
    raise KeyError(path)


def missing(doc_type: str, data: dict) -> list[str]:
    paths = [name for name in _MANDATORY[doc_type] if data.get(name) is None]
    for name, required in _MANDATORY_ROWS[doc_type].items():
        rows = data.get(name) or []
        if not rows:
            paths.append(name)
        paths += [f"{name}.{r['id']}.{f}" for r in rows for f in required if r.get(f) is None]
    if doc_type == "freight_invoice":  # a weight means nothing without its unit
        paths += [
            f"shipments.{r['id']}.weight_unit"
            for r in data.get("shipments") or []
            if r.get("billed_weight") is not None and not r.get("weight_unit")
        ]
    return paths


def unchecked(
    data: dict, confidence: dict[str, float], checked: list[str], original: dict
) -> list[str]:
    """Doubtful readings nobody has edited or ticked."""
    paths = []
    for path, score in confidence.items():
        if score >= LOW_CONFIDENCE or path in checked:
            continue
        try:
            if value_at(data, path) == value_at(original, path):
                paths.append(path)
        except (KeyError, ValueError):
            continue  # the row or field no longer exists
    return paths
