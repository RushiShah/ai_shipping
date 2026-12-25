"""Seeded document sets: ready to use, in disagreement, and failed."""

from datetime import UTC, datetime
from hashlib import sha256
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.documents import fields, files, samples
from app.documents.extraction import MockExtractor
from app.documents.models import Document, DocumentExtraction, DocumentSet
from app.documents.worker import GAVE_UP
from app.identity.models import Project

# Files of each set, and the status they are left in.
SETS = (
    (("matching-invoice.pdf", "matching-packing-list.pdf"), "confirmed"),
    (("differences-invoice.pdf", "differences-packing-list.pdf"), "needs_review"),
    (("always-fails.pdf",), "failed"),
)


def clear(db: Session, org_id: UUID) -> list[str]:
    """Remove the rows. Returns the storage keys, to delete once that is committed."""
    in_sets = (Document.organization_id == org_id, Document.set_id.is_not(None))
    keys = list(db.scalars(select(Document.storage_key).where(*in_sets)))
    db.execute(delete(DocumentSet).where(DocumentSet.organization_id == org_id))
    return keys


def seed(db: Session, org_id: UUID) -> None:
    if db.scalar(select(DocumentSet.id).where(DocumentSet.organization_id == org_id).limit(1)):
        return
    project_id = db.scalar(
        select(Project.id).where(Project.organization_id == org_id).order_by(Project.name).limit(1)
    )
    assert project_id is not None
    for names, status in SETS:
        document_set = DocumentSet(organization_id=org_id, project_id=project_id)
        db.add(document_set)
        db.flush()
        for name in names:
            _add(db, org_id, document_set.id, name, status)


def _add(db: Session, org_id: UUID, set_id: UUID, name: str, status: str) -> None:
    content = samples.build(name)
    document = Document(
        organization_id=org_id,
        set_id=set_id,
        filename=name,
        content_type="application/pdf",
        size_bytes=len(content),
        sha256=sha256(content).hexdigest(),
        storage_key=files.save(org_id, content),
        status=status,
    )
    if status == "failed":
        document.error = GAVE_UP
    db.add(document)
    db.flush()
    if status == "failed":
        return
    result = MockExtractor()(content, 1)
    document.doc_type = result.doc_type
    document.data = fields.clean(result.doc_type, result.data)
    if status == "confirmed":
        document.confirmed_at = datetime.now(UTC)
    db.add(
        DocumentExtraction(
            organization_id=org_id,
            document_id=document.id,
            attempt=1,
            extractor=MockExtractor.name,
            doc_type=result.doc_type,
            data=result.data,
            confidence=result.confidence,
            pages=result.pages,
        )
    )
