from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, Depends, Response, UploadFile

from app.documents import files
from app.documents.schemas import EditIn, VersionIn
from app.identity.deps import Context, require_invoices
from app.invoices import review, service
from app.invoices.schemas import (
    ConfirmIn,
    InvoiceDetail,
    InvoiceUploadOut,
    JudgeIn,
    MatchIn,
    RecommendIn,
    ReturnIn,
    ReviewIn,
)

router = APIRouter(prefix="/freight-invoices", tags=["freight invoices"])

view = require_invoices("view")
create = require_invoices("create")
update = require_invoices("update")
approve = require_invoices("approve")


@router.post("", status_code=201)
def upload_invoice(file: UploadFile, context: Context = Depends(create)) -> InvoiceUploadOut:
    content = file.file.read(files.MAX_BYTES + 1)
    return service.upload(context, file.filename or "", content)


@router.get("/{invoice_id}")
def get_invoice(invoice_id: UUID, context: Context = Depends(view)) -> InvoiceDetail:
    return service.detail(context, invoice_id)


@router.get("/{invoice_id}/file")
def get_file(invoice_id: UUID, context: Context = Depends(view)) -> Response:
    document, content = service.file_of(context, invoice_id)
    return Response(
        content,
        media_type=document.content_type,
        headers={
            "Content-Disposition": f"inline; filename*=UTF-8''{quote(document.filename)}",
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "frame-ancestors 'self'",
            "X-Frame-Options": "SAMEORIGIN",
            "Cache-Control": "no-store",
        },
    )


@router.patch("/{invoice_id}")
def edit_invoice(
    invoice_id: UUID, body: EditIn, context: Context = Depends(update)
) -> InvoiceDetail:
    return service.edit(context, invoice_id, body)


@router.post("/{invoice_id}/manual")
def enter_by_hand(
    invoice_id: UUID, body: VersionIn, context: Context = Depends(update)
) -> InvoiceDetail:
    return service.enter_by_hand(context, invoice_id, body.version)


@router.post("/{invoice_id}/retry")
def retry_invoice(
    invoice_id: UUID, body: VersionIn, context: Context = Depends(update)
) -> InvoiceDetail:
    return service.retry(context, invoice_id, body.version)


@router.delete("/{invoice_id}", status_code=204)
def delete_invoice(invoice_id: UUID, context: Context = Depends(update)) -> None:
    service.remove(context, invoice_id)


@router.post("/{invoice_id}/confirm")
def confirm_invoice(
    invoice_id: UUID, body: ConfirmIn, context: Context = Depends(update)
) -> InvoiceDetail:
    return service.confirm(context, invoice_id, body)


@router.post("/{invoice_id}/sections/{row}/match")
def match_section(
    invoice_id: UUID, row: str, body: MatchIn, context: Context = Depends(update)
) -> InvoiceDetail:
    return service.match(context, invoice_id, row, body)


@router.post("/{invoice_id}/recheck")
def recheck_invoice(
    invoice_id: UUID, body: ReviewIn, context: Context = Depends(update)
) -> InvoiceDetail:
    return service.recheck(context, invoice_id, body)


@router.post("/{invoice_id}/flags/{flag_id}")
def judge_flag(
    invoice_id: UUID, flag_id: UUID, body: JudgeIn, context: Context = Depends(update)
) -> InvoiceDetail:
    return review.judge(context, invoice_id, flag_id, body)


@router.post("/{invoice_id}/recommend")
def recommend_invoice(
    invoice_id: UUID, body: RecommendIn, context: Context = Depends(update)
) -> InvoiceDetail:
    return review.recommend(context, invoice_id, body)


@router.post("/{invoice_id}/return")
def send_back(
    invoice_id: UUID, body: ReturnIn, context: Context = Depends(approve)
) -> InvoiceDetail:
    return review.send_back(context, invoice_id, body)


@router.post("/{invoice_id}/decide")
def decide_invoice(
    invoice_id: UUID, body: ReviewIn, context: Context = Depends(approve)
) -> InvoiceDetail:
    return review.decide(context, invoice_id, body)
