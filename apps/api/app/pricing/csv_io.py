"""Rate cards from CSV: one row per band or surcharge, saved all together or not at all."""

from datetime import date

from pydantic import ValidationError
from sqlalchemy import select

from app.carriers.models import Carrier, CarrierService
from app.errors import AppError
from app.identity.deps import Context
from app.importexport.csv_io import ImportResult, RowError, read_rows
from app.pricing import service
from app.pricing.schemas import RateCardIn

CARD_CELLS = ["currency", "valid_to", "minimum_charge", "divisor"]
KEY_CELLS = ["carrier_code", "service", "origin_country", "destination_country", "valid_from"]
COLUMNS = [
    "carrier_code",
    "service",
    "origin_country",
    "destination_country",
    "currency",
    "valid_from",
    "valid_to",
    "minimum_charge",
    "divisor",
    "band_up_to_kg",
    "per_kg",
    "surcharge_name",
    "surcharge_kind",
    "surcharge_value",
    "surcharge_always",
]
REQUIRED = {*KEY_CELLS, "currency", "valid_to", "minimum_charge", "per_kg"}
_YES_NO = {"": True, "yes": True, "true": True, "1": True, "no": False, "false": False, "0": False}

Row = tuple[int, dict[str, str]]


def _is_date(text: str) -> bool:
    try:
        date.fromisoformat(text)
    except ValueError:
        return False
    return True


def _build(rows: list[Row], services: dict[tuple[str, str], CarrierService]):
    """The card these rows describe, or its errors."""
    first_line, first = rows[0]
    errors: list[RowError] = []

    def fail(line: int, column: str, message: str) -> None:
        errors.append(RowError(row=line, column=column, message=message))

    found = services.get((first.get("carrier_code", "").lower(), first.get("service", "").lower()))
    if found is None:
        codes = {code for code, _ in services}
        known = first.get("carrier_code", "").lower() in codes
        column = "service" if known else "carrier_code"
        fail(first_line, column, f"Unknown {'service' if known else 'carrier code'}")
    for column in ("valid_from", "valid_to"):
        if not _is_date(first.get(column, "")):
            fail(first_line, column, "Use a date like 2026-01-31")

    bands, band_lines, surcharges, surcharge_lines = [], [], [], []
    for line, values in rows:
        for column in CARD_CELLS:
            if values.get(column, "") != first.get(column, ""):
                fail(line, column, f"Differs from row {first_line} of the same card")
        if values.get("per_kg") or values.get("band_up_to_kg"):
            bands.append(
                {"up_to_kg": values.get("band_up_to_kg") or None, "per_kg": values.get("per_kg")}
            )
            band_lines.append(line)
        if any(values.get(f"surcharge_{c}") for c in ("name", "kind", "value")):
            always = _YES_NO.get(values.get("surcharge_always", "").lower())
            if always is None:
                fail(line, "surcharge_always", "Use yes or no")
            surcharges.append(
                {
                    "name": values.get("surcharge_name", ""),
                    "kind": values.get("surcharge_kind", "").lower(),
                    "value": values.get("surcharge_value", ""),
                    "always": bool(always),
                }
            )
            surcharge_lines.append(line)
    if errors or found is None:
        return None, errors

    try:
        return (
            RateCardIn(
                carrier_service_id=found.id,
                origin_country=first.get("origin_country", ""),
                destination_country=first.get("destination_country", ""),
                currency=first.get("currency", ""),
                valid_from=first["valid_from"],
                valid_to=first["valid_to"],
                minimum_charge=first.get("minimum_charge", ""),
                divisor=first.get("divisor") or None,
                bands=bands,
                surcharges=surcharges,
            ),
            [],
        )
    except ValidationError as invalid:
        for error in invalid.errors():
            location = error["loc"]
            line, column = first_line, str(location[0]) if location else "valid_to"
            if column in ("bands", "surcharges"):
                lines = band_lines if column == "bands" else surcharge_lines
                line = lines[int(location[1])] if len(location) > 1 else (lines or [first_line])[0]
                field = str(location[2]) if len(location) > 2 else "up_to_kg"
                if column == "bands":
                    column = "per_kg" if field == "per_kg" else "band_up_to_kg"
                else:
                    column = f"surcharge_{field}"
            fail(line, column, error["msg"])
        return None, errors


def import_cards(context: Context, content: bytes, *, commit: bool) -> ImportResult:
    rows = read_rows(content, COLUMNS, REQUIRED)
    db = context.db
    services = {
        (code.lower(), found.name.lower()): found
        for code, found in db.execute(
            select(Carrier.code, CarrierService)
            .join(CarrierService, CarrierService.carrier_id == Carrier.id)
            .where(Carrier.organization_id == context.org_id)
        )
    }

    errors: list[RowError] = []
    groups: dict[tuple[str, ...], list[Row]] = {}
    for line, values, extra in rows:
        if extra:
            errors.append(
                RowError(row=line, column="", message="This row has more cells than the header")
            )
            continue
        key = tuple(values.get(c, "").lower() for c in KEY_CELLS)
        groups.setdefault(key, []).append((line, values))

    built = []
    for group in groups.values():
        data, problems = _build(group, services)
        errors.extend(problems)
        if data:
            built.append((data, group))

    # Lock in one order, so two imports cannot wait on each other.
    for service_id in sorted({data.carrier_service_id for data, _ in built}):
        service.lock_service(context, service_id)

    cards, valid = 0, 0
    for data, group in built:
        try:
            service.add_card(context, data, origin="import")
        except AppError as refused:
            errors.append(RowError(row=group[0][0], column="valid_from", message=refused.message))
            continue
        cards += 1
        valid += len(group)

    created = cards if commit and not errors else 0
    if created:
        db.commit()
    else:
        db.rollback()
    return ImportResult(
        total_rows=len(rows),
        valid_rows=valid,
        created=created,
        errors=sorted(errors, key=lambda e: e.row),
    )
