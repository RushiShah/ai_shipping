"""Freight invoice files and the records made from them."""

from hashlib import sha256
from uuid import UUID

from sqlalchemy import Select, delete, exists, select

from app.audit import service as audit
from app.documents import fields, files, samples
from app.documents import service as documents
from app.documents.models import Document
from app.documents.schemas import EditIn
from app.errors import AppError
from app.identity.deps import Context
from app.invoices.models import FreightInvoice
from app.invoices.schemas import InvoiceDetail, InvoiceUploadOut

FROZEN = ("approved", "disputed")


def of_files(context: Context) -> Select:
    """Every freight invoice file of the organization: the files that are in no document set."""
    return select(Document).where(
        Document.organization_id == context.org_id, Document.set_id.is_(None)
    )


def load(context: Context, invoice_id: UUID, *, lock: bool = False) -> Document:
    statement = of_files(context).where(Document.id == invoice_id)
    if lock:
        statement = statement.with_for_update().execution_options(populate_existing=True)
    document = context.db.scalar(statement)
    if document is None:
        raise AppError(404, "not_found", "Invoice not found")
    return document


def record_of(context: Context, document: Document) -> FreightInvoice | None:
    """The invoice made from the file, once it has been confirmed."""
    return context.db.scalar(
        select(FreightInvoice)
        .where(FreightInvoice.document_id == document.id)
        .execution_options(populate_existing=True)
    )


def require_open(invoice: FreightInvoice | None) -> None:
    if invoice is not None and invoice.status in FROZEN:
        raise AppError(409, "frozen", f"This invoice is {invoice.status} and can no longer change")


def lock(context: Context, invoice_id: UUID, version: int) -> Document:
    """The file, locked, if the caller saw its latest state and it may still change."""
    document = load(context, invoice_id, lock=True)
    require_open(record_of(context, document))
    if document.version != version:
        raise AppError(
            409,
            "version_conflict",
            "This invoice changed since you opened it. Reload and try again",
        )
    return document


def detail(context: Context, invoice_id: UUID) -> InvoiceDetail:
    context.db.flush()
    document = load(context, invoice_id)
    invoice = record_of(context, document)
    confirmed = invoice is not None and document.status == "confirmed"
    return InvoiceDetail(
        id=document.id,
        filename=document.filename,
        content_type=document.content_type,
        status=invoice.status if invoice and confirmed else document.status,
        error=document.error,
        uploaded_at=document.uploaded_at,
        version=document.version,
        review_version=invoice.version if invoice else None,
        **documents.read_parts(context, document),
    )


def _finish(context: Context, document: Document) -> InvoiceDetail:
    document.version += 1
    out = detail(context, document.id)
    context.db.commit()
    return out


def upload(context: Context, filename: str, content: bytes) -> InvoiceUploadOut:
    name, content_type = documents.check_file(filename, content)
    documents.scan_file(context, name, content)
    digest = sha256(content).hexdigest()
    duplicate = context.db.scalar(
        select(
            exists().where(
                Document.organization_id == context.org_id,
                Document.sha256 == digest,
                Document.set_id.is_(None),
            )
        )
    )
    document = Document(
        organization_id=context.org_id,
        set_id=None,
        doc_type=samples.FREIGHT,
        filename=name,
        content_type=content_type,
        size_bytes=len(content),
        sha256=digest,
        uploaded_by=context.user.id,
    )
    with documents.stored(context, document, content):
        out = InvoiceUploadOut(id=document.id, duplicate=bool(duplicate))
    return out


def file_of(context: Context, invoice_id: UUID) -> tuple[Document, bytes]:
    document = load(context, invoice_id)
    try:
        return document, files.read(document.storage_key)
    except FileNotFoundError:
        raise AppError(404, "file_missing", "The stored file could not be found") from None


def edit(context: Context, invoice_id: UUID, body: EditIn) -> InvoiceDetail:
    document = lock(context, invoice_id, body.version)
    if not documents.apply_edit(context, document, body):
        return detail(context, invoice_id)
    return _finish(context, document)


def enter_by_hand(context: Context, invoice_id: UUID, version: int) -> InvoiceDetail:
    document = lock(context, invoice_id, version)
    if document.status != "failed":
        raise AppError(409, "not_ready", "Only a file that could not be read is typed in by hand")
    document.data = fields.clean(samples.FREIGHT, {})
    document.status, document.error, document.checked = "needs_review", None, []
    audit.log(context, "enter_by_hand", "document", document.id)
    return _finish(context, document)


def retry(context: Context, invoice_id: UUID, version: int) -> InvoiceDetail:
    document = lock(context, invoice_id, version)
    documents.requeue(context, document)
    return _finish(context, document)


def remove(context: Context, invoice_id: UUID) -> None:
    document = load(context, invoice_id, lock=True)
    require_open(record_of(context, document))
    key = document.storage_key
    audit.log(
        context, "delete", "freight_invoice", document.id, before={"filename": document.filename}
    )
    context.db.execute(delete(Document).where(Document.id == document.id))
    context.db.commit()
    files.remove(key)  # after the commit, so a failed delete keeps the file
