"""Documents and sets. Every query starts from `visible_sets`, so scope cannot be forgotten."""

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from hashlib import sha256
from uuid import UUID

from pydantic import ValidationError
from sqlalchemy import Select, delete, exists, select

from app.audit import service as audit
from app.documents import fields, files
from app.documents.models import (
    Document,
    DocumentChange,
    DocumentExtraction,
    DocumentJob,
    DocumentSet,
)
from app.documents.schemas import (
    ChangeOut,
    DocumentDetail,
    DocumentSummary,
    EditIn,
    MoveIn,
    TypeIn,
    UploadOut,
)
from app.errors import AppError
from app.identity import repository as identity
from app.identity.deps import Context
from app.identity.models import User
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


def set_of(document: Document) -> UUID:
    """Documents screens only ever load documents that are in a set (see `list_query`)."""
    assert document.set_id is not None
    return document.set_id


def linked_shipment(context: Context, document_set: DocumentSet) -> Shipment | None:
    """The set's shipment. A deleted one counts as none."""
    if document_set.shipment_id is None:
        return None
    return context.db.scalar(
        select(Shipment).where(
            Shipment.id == document_set.shipment_id, Shipment.deleted_at.is_(None)
        )
    )


def _latest_extraction(context: Context, document: Document) -> DocumentExtraction | None:
    return context.db.scalar(
        select(DocumentExtraction)
        .where(DocumentExtraction.document_id == document.id)
        .order_by(DocumentExtraction.created_at.desc())
        .limit(1)
    )


def _reading(context: Context, document: Document) -> tuple[dict, dict, dict]:
    """The latest extraction as it was first shown: its data, confidence and pages."""
    extraction = _latest_extraction(context, document)
    if extraction is None or document.doc_type is None:
        return {}, {}, {}
    original = fields.clean(document.doc_type, extraction.data)
    confidence = dict(extraction.confidence)
    for path in confidence:
        # A value that did not fit its field was blanked: that reading is worth nothing.
        try:
            raw = fields.value_at(extraction.data, path)
            if raw is not None and fields.value_at(original, path) is None:
                confidence[path] = 0.0
        except (KeyError, ValueError):
            continue
    return original, confidence, extraction.pages


def _attention(context: Context, document: Document) -> tuple[list[str], list[str]]:
    """What still blocks confirming: (missing, unchecked)."""
    if document.data is None or document.doc_type is None:
        return [], []
    original, confidence, _ = _reading(context, document)
    return (
        fields.missing(document.doc_type, document.data),
        fields.unchecked(document.data, confidence, document.checked, original),
    )


def read_parts(context: Context, document: Document) -> dict:
    """What was read, what still needs attention and what people changed."""
    _, confidence, pages = _reading(context, document)
    missing, unchecked = _attention(context, document)
    changes = context.db.execute(
        select(DocumentChange, User.full_name)
        .outerjoin(User, User.id == DocumentChange.changed_by)
        .where(DocumentChange.document_id == document.id)
        .order_by(DocumentChange.changed_at, DocumentChange.path)
    ).all()
    return {
        "data": document.data,
        "confidence": confidence,
        "pages": pages,
        "checked": document.checked,
        "missing": missing,
        "unchecked": unchecked,
        "changes": [
            ChangeOut(path=c.path, old=c.old, new=c.new, by=name, at=c.changed_at)
            for c, name in changes
        ],
    }


def detail(context: Context, document_id: UUID) -> DocumentDetail:
    context.db.flush()
    document = load(context, document_id)
    project_id = load_set(context, set_of(document)).project_id
    return DocumentDetail(
        **summary(document, project_id).model_dump(), **read_parts(context, document)
    )


def _lock(context: Context, document_id: UUID, version: int) -> Document:
    """The document, locked after its set, if the caller saw its latest state."""
    set_id = set_of(load(context, document_id))
    load_set(context, set_id, lock=True)
    document = load(context, document_id, lock=True)
    if document.version != version:
        raise AppError(
            409,
            "version_conflict",
            "This document changed since you opened it. Reload and try again",
        )
    return document


def _require_status(document: Document, *allowed: str) -> None:
    if document.status not in allowed:
        raise AppError(409, "not_ready", "This is not possible while the document is in this state")


def _finish(context: Context, document: Document) -> DocumentDetail:
    document.version += 1
    out = detail(context, document.id)
    context.db.commit()
    return out


def _validated(doc_type: str, data: dict) -> dict:
    try:
        clean = fields.MODELS[doc_type].model_validate(data).model_dump(mode="json")
    except ValidationError as error:
        problems = "; ".join(
            f"{'.'.join(str(p) for p in e['loc'])}: {e['msg']}" for e in error.errors()[:5]
        )
        raise AppError(422, "validation_error", problems) from None
    for name in fields.ROWS[doc_type]:
        ids = [row["id"] for row in clean[name]]
        if len(set(ids)) != len(ids):
            raise AppError(422, "validation_error", f"{name}: row ids must be different")
    return clean


def _text(value: object) -> str | None:
    return None if value is None else str(value)


def _differences(doc_type: str, old: dict, new: dict) -> list[tuple[str, str | None, str | None]]:
    changed = []
    rows = fields.ROWS[doc_type]
    for name, value in new.items():
        if name not in rows:
            if old.get(name) != value:
                changed.append((name, _text(old.get(name)), _text(value)))
            continue
        before = {row["id"]: row for row in old.get(name, [])}
        for row in value:
            previous = before.pop(row["id"], {})
            changed += [
                (f"{name}.{row['id']}.{key}", _text(previous.get(key)), _text(cell))
                for key, cell in row.items()
                if key != "id" and previous.get(key) != cell
            ]
        changed += [(f"{name}.{row_id}", "row removed", None) for row_id in before]
    return changed


def _unconfirm(document: Document) -> None:
    document.status = "needs_review"
    document.confirmed_by, document.confirmed_at = None, None


def edit(context: Context, document_id: UUID, body: EditIn) -> DocumentDetail:
    document = _lock(context, document_id, body.version)
    if not apply_edit(context, document, body):
        return detail(context, document_id)
    return _finish(context, document)


def apply_edit(context: Context, document: Document, body: EditIn) -> bool:
    """Correct the read values of a locked document. False if nothing changed."""
    _require_status(document, "needs_review", "confirmed")
    assert document.doc_type is not None and document.data is not None
    data = _validated(document.doc_type, body.data)
    changed = _differences(document.doc_type, document.data, data)
    checked = sorted(set(body.checked))
    if not changed and checked == document.checked:
        return False
    for path, old, new in changed:
        _record(context, document, path, old, new)
    document.data, document.checked = data, checked
    _unconfirm(document)
    audit.log(context, "correct", "document", document.id, after={"changed": len(changed)})
    return True


def confirm(context: Context, document_id: UUID, version: int) -> DocumentDetail:
    document = _lock(context, document_id, version)
    _require_status(document, "needs_review")
    missing, unchecked = _attention(context, document)
    if missing or unchecked:
        raise AppError(
            409, "incomplete", "Fill in the missing fields and check the doubtful ones first"
        )
    document.status = "confirmed"
    document.confirmed_by, document.confirmed_at = context.user.id, datetime.now(UTC)
    audit.log(context, "confirm", "document", document.id)
    return _finish(context, document)


def _under_type(context: Context, document: Document, doc_type: str) -> dict:
    """The data for a new type: what it held as that type before, or what was read as that type,
    then whatever the current data says about the same fields."""
    base = document.shelved.get(doc_type)
    if base is None:
        extraction = _latest_extraction(context, document)
        read_as_this = extraction is not None and extraction.doc_type == doc_type
        base = fields.clean(doc_type, extraction.data) if extraction and read_as_this else {}
    current = fields.clean(doc_type, document.data) if document.data else None
    if current is None:
        return fields.clean(doc_type, base)
    merged = {**base}
    for name, value in current.items():
        if name not in fields.ROWS[doc_type]:
            if value is not None:
                merged[name] = value
        elif value or name in (document.data or {}):
            # Rows follow the current list; each keeps the cells only the other type has.
            earlier = {row["id"]: row for row in base.get(name, [])}
            merged[name] = [
                {**earlier.get(row["id"], {}), **{k: v for k, v in row.items() if v is not None}}
                for row in value
            ]
    return fields.clean(doc_type, merged)


def _set_aside(old_type: str, old: dict, new: dict) -> list[tuple[str, str | None, str | None]]:
    """Values that the new type has no place for."""
    lost: list[tuple[str, str | None, str | None]] = []
    for name, value in old.items():
        if name not in fields.ROWS[old_type]:
            if value is not None and name not in new:
                lost.append((name, str(value), None))
            continue
        kept = {row["id"]: row for row in new.get(name, [])}
        for row in value:
            if name not in new:
                lost.append((f"{name}.{row['id']}", "set aside", None))
                continue
            lost += [
                (f"{name}.{row['id']}.{key}", str(cell), None)
                for key, cell in row.items()
                if cell is not None and key not in kept.get(row["id"], {})
            ]
    return lost


def _record(
    context: Context, document: Document, path: str, old: str | None, new: str | None
) -> None:
    context.db.add(
        DocumentChange(
            organization_id=context.org_id,
            document_id=document.id,
            path=path[:100],
            old=old,
            new=new,
            changed_by=context.user.id,
        )
    )


def change_type(context: Context, document_id: UUID, body: TypeIn) -> DocumentDetail:
    """Also how a failed document is entered by hand."""
    document = _lock(context, document_id, body.version)
    _require_status(document, "needs_review", "confirmed", "failed")
    before = document.doc_type
    old = document.data
    new = _under_type(context, document, body.doc_type)
    changed: list[tuple[str, str | None, str | None]] = [("doc_type", before, body.doc_type)]
    if before is not None and old is not None:
        document.shelved = {**document.shelved, before: old}
        changed += _set_aside(before, old, new)
    for path, was, now in changed if before != body.doc_type else []:
        _record(context, document, path, was, now)
    document.doc_type, document.data = body.doc_type, new
    document.checked, document.error = [], None
    _unconfirm(document)
    audit.log(
        context,
        "change_type",
        "document",
        document.id,
        before={"doc_type": before},
        after={"doc_type": body.doc_type},
    )
    return _finish(context, document)


def retry(context: Context, document_id: UUID, version: int) -> DocumentDetail:
    document = _lock(context, document_id, version)
    requeue(context, document)
    return _finish(context, document)


def requeue(context: Context, document: Document) -> None:
    """Have a failed file read again."""
    _require_status(document, "failed")
    context.db.execute(delete(DocumentJob).where(DocumentJob.document_id == document.id))
    context.db.add(DocumentJob(organization_id=context.org_id, document_id=document.id))
    document.status, document.error = "queued", None
    audit.log(context, "retry", "document", document.id)


def _require_unlinked(context: Context, document_set: DocumentSet) -> None:
    if linked_shipment(context, document_set) is not None:
        raise AppError(409, "set_linked", "This set is linked to a shipment")


def move(context: Context, document_id: UUID, body: MoveIn) -> DocumentDetail:
    db = context.db
    source_id = set_of(load(context, document_id))
    wanted = {source_id} if body.set_id is None else {source_id, body.set_id}
    # In a fixed order, so two moves in opposite directions cannot deadlock.
    sets = {set_id: load_set(context, set_id, lock=True) for set_id in sorted(wanted)}
    document = load(context, document_id, lock=True)
    if document.version != body.version or document.set_id != source_id:
        raise AppError(
            409,
            "version_conflict",
            "This document changed since you opened it. Reload and try again",
        )
    source = sets[source_id]
    _require_unlinked(context, source)
    if body.set_id is None:
        target = DocumentSet(
            organization_id=context.org_id,
            project_id=source.project_id,
            created_by=context.user.id,
        )
        db.add(target)
        db.flush()
    else:
        target = sets[body.set_id]
        _require_unlinked(context, target)
        if target.project_id != source.project_id:
            raise AppError(409, "project_mismatch", "Both sets must be in the same project")
    document.set_id = target.id
    db.flush()
    if not db.scalar(select(exists().where(Document.set_id == source_id))):
        db.execute(delete(DocumentSet).where(DocumentSet.id == source_id))
    audit.log(context, "move", "document", document.id, after={"set_id": str(target.id)})
    return _finish(context, document)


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
    name, content_type = check_file(filename, content)
    document_set = _set_for_upload(context, project_id, set_id)
    scan_file(context, name, content)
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
    document = Document(
        organization_id=context.org_id,
        set_id=document_set.id,
        filename=name,
        content_type=content_type,
        size_bytes=len(content),
        sha256=digest,
        uploaded_by=context.user.id,
    )
    with stored(context, document, content):
        out = UploadOut(
            document=summary(document, document_set.project_id),
            set_id=document_set.id,
            duplicate=bool(duplicate),
        )
    return out


def check_file(filename: str, content: bytes) -> tuple[str, str]:
    """The safe name and type of a file we will take."""
    if len(content) > files.MAX_BYTES:
        raise AppError(413, "file_too_large", "Files can be at most 10 MB")
    name = files.safe_name(filename)
    return name, files.sniff(content, name)


def scan_file(context: Context, name: str, content: bytes) -> None:
    if not files.scan(content):
        context.db.rollback()  # no set, no file: only the record of the attempt
        audit.log(context, "reject", "document", None, after={"filename": name})
        context.db.commit()
        raise AppError(422, "file_rejected", "This file failed the malware check")


@contextmanager
def stored(context: Context, document: Document, content: bytes) -> Iterator[None]:
    """Save the file and its row and queue the reading; commits when the block succeeds."""
    db = context.db
    key = files.save(context.org_id, content)
    try:
        document.storage_key = key
        db.add(document)
        db.flush()
        db.add(DocumentJob(organization_id=context.org_id, document_id=document.id))
        audit.log(context, "upload", "document", document.id, after={"filename": document.filename})
        db.flush()
        db.refresh(document)
        yield
        db.commit()
    except Exception:
        files.remove(key)
        raise


def file_of(context: Context, document_id: UUID) -> tuple[Document, bytes]:
    document = load(context, document_id)
    try:
        return document, files.read(document.storage_key)
    except FileNotFoundError:
        raise AppError(404, "file_missing", "The stored file could not be found") from None


def remove(context: Context, document_id: UUID) -> None:
    db = context.db
    set_id = set_of(load(context, document_id))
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
