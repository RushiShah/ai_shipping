import csv
import io

from pydantic import BaseModel, ValidationError
from sqlalchemy import select

from app.audit import service as audit
from app.carriers.models import Carrier
from app.errors import AppError
from app.identity.deps import Context
from app.identity.models import Project
from app.shipments import service as shipments
from app.shipments.repository import ShipmentFilters
from app.shipments.schemas import ShipmentIn

COLUMNS = [
    "reference",
    "tracking_number",
    "project",
    "mode",
    "service_level",
    "carrier_code",
    "origin_city",
    "origin_country",
    "destination_city",
    "destination_country",
    "planned_pickup",
    "estimated_delivery",
    "declared_value",
    "declared_currency",
    "package_count",
    "weight",
    "weight_unit",
]
REQUIRED = {
    "reference",
    "project",
    "mode",
    "origin_city",
    "origin_country",
    "destination_city",
    "destination_country",
}
IGNORED = {"status"}  # present in exports; status only changes through the lifecycle
MAX_BYTES = 2 * 1024 * 1024
MAX_ROWS = 2_000
MAX_EXPORT = 10_000
_FORMULA = ("=", "+", "-", "@", "\t", "\r")


class RowError(BaseModel):
    row: int
    column: str
    message: str


class ImportResult(BaseModel):
    total_rows: int
    valid_rows: int
    created: int
    errors: list[RowError]


def safe_cell(value: object) -> str:
    """Stop spreadsheets from running user text as a formula."""
    text = "" if value is None else str(value)
    return f"'{text}" if text.startswith(_FORMULA) else text


def _restore(value: str) -> str:
    return value[1:] if value.startswith("'") and value[1:].startswith(_FORMULA) else value


def write_csv(rows: list[list[object]]) -> bytes:
    buffer = io.StringIO()
    csv.writer(buffer).writerows([[safe_cell(c) for c in row] for row in rows])
    return buffer.getvalue().encode("utf-8-sig")  # the BOM makes Excel read UTF-8


def export(context: Context, filters: ShipmentFilters) -> bytes:
    statement = shipments.list_query(context, filters).limit(MAX_EXPORT + 1)
    found = context.db.execute(statement).all()
    if len(found) > MAX_EXPORT:
        raise AppError(422, "too_many_rows", f"Narrow the filters: the limit is {MAX_EXPORT} rows")
    codes = dict(context.db.execute(select(Carrier.id, Carrier.code)).all())
    rows: list[list[object]] = [[*COLUMNS, "status"]]
    for record in found:
        shipment = record[0]
        out = shipments.row_out(record)
        values = out.model_dump() | {
            "project": out.project_name,
            "carrier_code": codes.get(shipment.carrier_id),
            "declared_value": shipment.declared_value,
            "declared_currency": shipment.declared_currency,
        }
        # Package details are not exported: a shipment can have several kinds.
        rows.append([values.get(c) for c in COLUMNS] + [out.status])
    audit.log(context, "export", "shipment", None, after={"rows": len(found)})
    context.db.commit()
    return write_csv(rows)


def read_rows(
    content: bytes,
    columns: list[str],
    required: set[str],
    ignored: frozenset[str] | set[str] = frozenset(),
) -> list[tuple[int, dict[str, str], bool]]:
    """(line number, values, has extra cells) for every non-blank data row."""
    invalid = AppError(422, "invalid_file", "That is not a readable UTF-8 CSV file")
    if len(content) > MAX_BYTES:
        raise AppError(413, "file_too_large", "The file is larger than 2 MB")
    if b"\x00" in content:
        raise invalid
    try:
        reader = csv.reader(io.StringIO(content.decode("utf-8-sig")), strict=True)
        header = [h.strip().lower() for h in next(reader, [])]
        if not header:
            raise invalid
        if missing := sorted(required - set(header)):
            raise AppError(422, "missing_columns", f"Missing columns: {', '.join(missing)}")
        if unknown := sorted(set(header) - set(columns) - ignored):
            raise AppError(422, "unknown_columns", f"Unknown columns: {', '.join(unknown)}")
        rows = []
        for cells in reader:
            if not any(c.strip() for c in cells):
                continue
            values = {k: _restore(v.strip()) for k, v in zip(header, cells, strict=False)}
            rows.append((reader.line_num, values, len(cells) > len(header)))
            if len(rows) > MAX_ROWS:
                raise AppError(422, "too_many_rows", f"The limit is {MAX_ROWS} rows")
        return rows
    except (UnicodeDecodeError, csv.Error) as error:
        raise invalid from error


def _to_shipment(values: dict[str, str], projects: dict, carriers: dict):
    """A validated request, or the errors as (column, message)."""
    errors: list[tuple[str, str]] = []
    project_id = projects.get(values.get("project", "").lower())
    if project_id is None:
        errors.append(("project", "Unknown project, or you do not have access to it"))
    carrier_code = values.get("carrier_code", "")
    carrier_id = carriers.get(carrier_code.lower()) if carrier_code else None
    if carrier_code and carrier_id is None:
        errors.append(("carrier_code", "Unknown carrier code"))

    body: dict = {
        k: v
        for k, v in values.items()
        if v and k in ShipmentIn.model_fields and k not in ("project_id", "carrier_id")
    }
    body |= {"project_id": project_id, "carrier_id": carrier_id}
    package = [values.get(k, "") for k in ("package_count", "weight", "weight_unit")]
    if any(package):
        body["packages"] = [dict(zip(("count", "weight", "weight_unit"), package, strict=True))]
    try:
        data = ShipmentIn(**body)
    except ValidationError as invalid:
        for error in invalid.errors():
            location = [str(p) for p in error["loc"]]
            column = location[0] if location else ""
            if column == "packages":
                column = "package_count" if location[-1] == "count" else location[-1]
            if column != "project_id":  # already reported as "project"
                errors.append((column, error["msg"]))
        return None, errors
    return (None, errors) if errors else (data, errors)


def import_shipments(context: Context, content: bytes, *, commit: bool) -> ImportResult:
    rows = read_rows(content, COLUMNS, REQUIRED, IGNORED)
    db = context.db
    project_query = select(Project.name, Project.id).where(
        Project.organization_id == context.org_id, Project.is_active
    )
    if context.project_ids is not None:
        project_query = project_query.where(Project.id.in_(context.project_ids))
    projects = {name.lower(): pid for name, pid in db.execute(project_query)}
    carriers = {c.lower(): cid for c, cid in db.execute(select(Carrier.code, Carrier.id))}

    errors: list[RowError] = []
    valid = 0
    for line, values, extra in rows:
        data, problems = _to_shipment(values, projects, carriers)
        if extra:
            data, problems = None, [("", "This row has more cells than the header")]
        if data is None:
            errors.extend(RowError(row=line, column=c, message=m) for c, m in problems)
            continue
        savepoint = db.begin_nested()
        try:
            shipments.add_shipment(context, data, origin="import")
            db.flush()
            savepoint.commit()
            valid += 1
        except AppError as refused:
            savepoint.rollback()
            column = "tracking_number" if refused.code == "duplicate_tracking" else "reference"
            errors.append(RowError(row=line, column=column, message=refused.message))

    # Validating takes the same path as importing, then keeps nothing.
    if commit:
        db.commit()
    else:
        db.rollback()
    return ImportResult(
        total_rows=len(rows), valid_rows=valid, created=valid if commit else 0, errors=errors
    )
