"""Documents and sets. Every query starts from `visible_sets`, so scope cannot be forgotten."""

from hashlib import sha256
from uuid import UUID

from sqlalchemy import Select, delete, exists, select

from app.audit import service as audit
from app.documents import files
from app.documents.models import Document, DocumentJob, DocumentSet
from app.documents.schemas import DocumentDetail, DocumentSummary, UploadOut
from app.errors import AppError
from app.identity import repository as identity
from app.identity.deps import Context
from app.shipments.models import Shipment


def visible_sets(context: Context) -> Select:
    statement = select(DocumentSet).where(DocumentSet.organization_id == context.org_id)
    if context.project_ids is not None:
        statement = statement.where(DocumentSet.project_id.in_(context.project_ids))
    return statement


def list_query(context: Context) -> Select:
    statement = (
        select(Document, DocumentSet.project_id)
        .join(DocumentSet, DocumentSet.id == Document.set_id)
        .where(Document.organization_id == context.org_id)
    )
    if context.project_ids is not None:
        statement = statement.where(DocumentSet.project_id.in_(context.project_ids))
    return statement


def summary(document: Document, project_id: UUID) -> DocumentSummary:
    return DocumentSummary(
        project_id=project_id,
        **{
            name: getattr(document, name)
            for name in DocumentSummary.model_fields
            if name != "project_id"
        },
    )


def load_set(context: Context, set_id: UUID, *, lock: bool = False) -> DocumentSet:
    statement = visible_sets(context).where(DocumentSet.id == set_id)
    if lock:
        statement = statement.with_for_update().execution_options(populate_existing=True)
    found = context.db.scalar(statement)
    if found is None:
        raise AppError(404, "not_found", "Document set not found")
    return found


def load(context: Context, document_id: UUID, *, lock: bool = False) -> Document:
    statement = list_query(context).where(Document.id == document_id)
    if lock:
        statement = statement.with_for_update(of=Document).execution_options(populate_existing=True)
    document = context.db.scalar(statement)
    if document is None:
        raise AppError(404, "not_found", "Document not found")
    return document


def linked_shipment(context: Context, document_set: DocumentSet) -> Shipment | None:
    """The set's shipment. A deleted one counts as none."""
    if document_set.shipment_id is None:
        return None
    return context.db.scalar(
        select(Shipment).where(
            Shipment.id == document_set.shipment_id, Shipment.deleted_at.is_(None)
        )
    )


def detail(context: Context, document_id: UUID) -> DocumentDetail:
    document = load(context, document_id)
    project_id = load_set(context, document.set_id).project_id
    return DocumentDetail(**summary(document, project_id).model_dump())


def _set_for_upload(context: Context, project_id: UUID | None, set_id: UUID | None) -> DocumentSet:
    if (project_id is None) == (set_id is None):
        raise AppError(422, "validation_error", "Choose a project, or a document set")
    if set_id is not None:
        return load_set(context, set_id, lock=True)
    assert project_id is not None
    project = identity.get_project(context.db, context.org_id, project_id)
    in_scope = context.project_ids is None or project_id in context.project_ids
    if project is None or not in_scope:
        raise AppError(404, "not_found", "Project not found")
    if not project.is_active:
        raise AppError(422, "inactive_project", "This project is inactive")
    document_set = DocumentSet(
        organization_id=context.org_id, project_id=project_id, created_by=context.user.id
    )
    context.db.add(document_set)
    context.db.flush()
    return document_set


def upload(
    context: Context,
    filename: str,
    content: bytes,
    project_id: UUID | None,
    set_id: UUID | None,
) -> UploadOut:
    db = context.db
    if len(content) > files.MAX_BYTES:
        raise AppError(413, "file_too_large", "Files can be at most 10 MB")
    name = files.safe_name(filename)
    content_type = files.sniff(content, name)
    document_set = _set_for_upload(context, project_id, set_id)
    if not files.scan(content):
        db.rollback()  # no set, no file: only the record of the attempt
        audit.log(context, "reject", "document", None, after={"filename": name})
        db.commit()
        raise AppError(422, "file_rejected", "This file failed the malware check")
    digest = sha256(content).hexdigest()
    duplicate = db.scalar(
        select(
            exists().where(
                Document.organization_id == context.org_id,
                Document.sha256 == digest,
                Document.set_id == DocumentSet.id,
                DocumentSet.project_id == document_set.project_id,
            )
        )
    )
    key = files.save(context.org_id, content)
    try:
        document = Document(
            organization_id=context.org_id,
            set_id=document_set.id,
            filename=name,
            content_type=content_type,
            size_bytes=len(content),
            sha256=digest,
            storage_key=key,
            uploaded_by=context.user.id,
        )
        db.add(document)
        db.flush()
        db.add(DocumentJob(organization_id=context.org_id, document_id=document.id))
        audit.log(context, "upload", "document", document.id, after={"filename": name})
        db.flush()
        db.refresh(document)
        out = UploadOut(
            document=summary(document, document_set.project_id),
            set_id=document_set.id,
            duplicate=bool(duplicate),
        )
        db.commit()
    except Exception:
        files.remove(key)
        raise
    return out


def file_of(context: Context, document_id: UUID) -> tuple[Document, bytes]:
    document = load(context, document_id)
    try:
        return document, files.read(document.storage_key)
    except FileNotFoundError:
        raise AppError(404, "file_missing", "The stored file could not be found") from None


def remove(context: Context, document_id: UUID) -> None:
    db = context.db
    set_id = load(context, document_id).set_id
    # The set first, then the document: every writer locks in this order.
    document_set = load_set(context, set_id, lock=True)
    document = load(context, document_id, lock=True)
    if linked_shipment(context, document_set) is not None:
        raise AppError(409, "set_linked", "Documents linked to a shipment cannot be deleted")
    key = document.storage_key
    audit.log(context, "delete", "document", document.id, before={"filename": document.filename})
    db.execute(delete(Document).where(Document.id == document.id))
    if not db.scalar(select(exists().where(Document.set_id == set_id))):
        db.execute(delete(DocumentSet).where(DocumentSet.id == set_id))
    db.commit()
    files.remove(key)  # after the commit, so a failed delete keeps the file
