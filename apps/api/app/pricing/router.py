from uuid import UUID

from fastapi import APIRouter, Depends, Response, UploadFile

from app.identity.deps import Context, require
from app.importexport.csv_io import MAX_BYTES, ImportResult, write_csv
from app.pricing import csv_io, service
from app.pricing.schemas import RateCardEndIn, RateCardIn, RateCardOut

router = APIRouter(tags=["rate cards"])


@router.get("/carriers/{carrier_id}/rate-cards")
def list_rate_cards(
    carrier_id: UUID, context: Context = Depends(require("carriers:view"))
) -> list[RateCardOut]:
    return service.list_cards(context, carrier_id)


@router.get("/rate-cards/import-template")
def import_template(context: Context = Depends(require("carriers:update"))) -> Response:
    return Response(
        write_csv([list(csv_io.COLUMNS)]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="rate-cards.csv"'},
    )


@router.post("/rate-cards/import")
def import_rate_cards(
    file: UploadFile,
    commit: bool = False,
    context: Context = Depends(require("carriers:update")),
) -> ImportResult:
    return csv_io.import_cards(context, file.file.read(MAX_BYTES + 1), commit=commit)


@router.post("/rate-cards", status_code=201)
def create_rate_card(
    body: RateCardIn, context: Context = Depends(require("carriers:update"))
) -> RateCardOut:
    return service.create(context, body)


@router.put("/rate-cards/{card_id}")
def replace_rate_card(
    card_id: UUID, body: RateCardIn, context: Context = Depends(require("carriers:update"))
) -> RateCardOut:
    return service.replace(context, card_id, body)


@router.patch("/rate-cards/{card_id}")
def end_rate_card(
    card_id: UUID, body: RateCardEndIn, context: Context = Depends(require("carriers:update"))
) -> RateCardOut:
    return service.set_end(context, card_id, body.valid_to)


@router.delete("/rate-cards/{card_id}", status_code=204)
def delete_rate_card(card_id: UUID, context: Context = Depends(require("carriers:update"))) -> None:
    service.delete(context, card_id)
