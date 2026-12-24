from fastapi import APIRouter, Depends, Response, UploadFile

from app.identity.deps import Context, require
from app.importexport import csv_io
from app.shipments.repository import ShipmentFilters
from app.shipments.router import filter_params

router = APIRouter(prefix="/shipments", tags=["import and export"])


def _download(content: bytes, name: str) -> Response:
    return Response(
        content,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )


@router.get("/export")
def export_shipments(
    context: Context = Depends(require("shipments:export")),
    filters: ShipmentFilters = Depends(filter_params),
) -> Response:
    return _download(csv_io.export(context, filters), "shipments.csv")


@router.get("/import-template")
def import_template(_: Context = Depends(require("shipments:create"))) -> Response:
    return _download(csv_io.write_csv([list(csv_io.COLUMNS)]), "shipment-import.csv")


@router.post("/import")
def import_shipments(
    file: UploadFile,
    commit: bool = False,
    context: Context = Depends(require("shipments:create")),
) -> csv_io.ImportResult:
    content = file.file.read(csv_io.MAX_BYTES + 1)
    return csv_io.import_shipments(context, content, commit=commit)
