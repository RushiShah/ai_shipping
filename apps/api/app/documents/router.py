from typing import Literal
from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, Depends, Form, Query, Response, UploadFile

from app.documents import files, service
from app.documents.models import Document, DocumentSet
from app.documents.schemas import (
    DocType,
    DocumentDetail,
    DocumentSummary,
    EditIn,
    MoveIn,
    TypeIn,
    UploadOut,
    VersionIn,
)
from app.identity.deps import Context, require
from app.pagination import Page, PageParams, page_params, paginate

router = APIRouter(prefix="/documents", tags=["documents"])

Status = Literal["queued", "processing", "needs_review", "confirmed", "failed"]


@router.post("", status_code=201)
def upload_document(
    file: UploadFile,
    project_id: UUID | None = Form(None),
    set_id: UUID | None = Form(None),
    context: Context = Depends(require("documents:create")),
) -> UploadOut:
    content = file.file.read(files.MAX_BYTES + 1)
    return service.upload(context, file.filename or "", content, project_id, set_id)


@router.get("")
def list_documents(
    status: Status | None = None,
    doc_type: DocType | None = None,
    project_id: UUID | None = None,
    q: str | None = Query(None, max_length=200),
    context: Context = Depends(require("documents:view")),
    params: PageParams = Depends(page_params),
) -> Page[DocumentSummary]:
    statement = service.list_query(context)
    if status:
        statement = statement.where(Document.status == status)
    if doc_type:
        statement = statement.where(Document.doc_type == doc_type)
    if project_id:
        statement = statement.where(DocumentSet.project_id == project_id)
    if q:
        statement = statement.where(Document.filename.icontains(q, autoescape=True))
    statement = statement.order_by(Document.uploaded_at.desc(), Document.id)
    rows, total = paginate(context.db, statement, params)
    return Page(
        items=[service.summary(document, project) for document, project in rows],
        total=total,
        page=params.page,
        page_size=params.page_size,
    )


@router.get("/{document_id}")
def get_document(
    document_id: UUID, context: Context = Depends(require("documents:view"))
) -> DocumentDetail:
    return service.detail(context, document_id)


@router.get("/{document_id}/file")
def get_file(document_id: UUID, context: Context = Depends(require("documents:view"))) -> Response:
    document, content = service.file_of(context, document_id)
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


@router.delete("/{document_id}", status_code=204)
def delete_document(
    document_id: UUID, context: Context = Depends(require("documents:delete"))
) -> None:
    service.remove(context, document_id)


@router.patch("/{document_id}")
def edit_document(
    document_id: UUID, body: EditIn, context: Context = Depends(require("documents:update"))
) -> DocumentDetail:
    return service.edit(context, document_id, body)


@router.post("/{document_id}/confirm")
def confirm_document(
    document_id: UUID, body: VersionIn, context: Context = Depends(require("documents:update"))
) -> DocumentDetail:
    return service.confirm(context, document_id, body.version)


@router.post("/{document_id}/type")
def change_document_type(
    document_id: UUID, body: TypeIn, context: Context = Depends(require("documents:update"))
) -> DocumentDetail:
    return service.change_type(context, document_id, body)


@router.post("/{document_id}/retry")
def retry_document(
    document_id: UUID, body: VersionIn, context: Context = Depends(require("documents:update"))
) -> DocumentDetail:
    return service.retry(context, document_id, body.version)


@router.post("/{document_id}/move")
def move_document(
    document_id: UUID, body: MoveIn, context: Context = Depends(require("documents:update"))
) -> DocumentDetail:
    return service.move(context, document_id, body)
