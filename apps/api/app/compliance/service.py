import json
from collections import defaultdict
from dataclasses import asdict
from datetime import UTC, datetime
from hashlib import sha256
from uuid import UUID

from sqlalchemy import select

from app.audit import service as audit
from app.compliance import rules
from app.compliance.models import ComplianceReview
from app.compliance.schemas import ComplianceOut, ComplianceRow, ReviewIn, ReviewOut
from app.documents.models import Document, DocumentSet
from app.errors import AppError
from app.identity.deps import Context
from app.identity.models import User
from app.pagination import Page, PageParams, paginate
from app.shipments import repository as repo
from app.shipments import service as shipments
from app.shipments import status
from app.shipments.models import Shipment, ShipmentItem, ShipmentParty


def _grouped(context: Context, model, ids: list[UUID]) -> dict:
    found = defaultdict(list)
    for row in context.db.scalars(
        select(model).where(model.shipment_id.in_(ids)).order_by(model.id)
    ):
        found[row.shipment_id].append(row)
    return found


def _evaluate(context: Context, rows: list[Shipment]) -> dict[UUID, tuple[list, list]]:
    """(findings, items) for each shipment, read in as few queries as for one."""
    ids = [s.id for s in rows]
    items = _grouped(context, ShipmentItem, ids)
    parties = _grouped(context, ShipmentParty, ids)
    documents = defaultdict(list)
    for shipment_id, document in context.db.execute(
        select(DocumentSet.shipment_id, Document)
        .join(Document, Document.set_id == DocumentSet.id)
        .where(DocumentSet.shipment_id.in_(ids))
        .order_by(Document.uploaded_at.desc())
    ):
        documents[shipment_id].append(document)
    return {
        s.id: (rules.evaluate(s, items[s.id], parties[s.id], documents[s.id]), items[s.id])
        for s in rows
    }


def _reviews(context: Context, ids: list[UUID]) -> dict[UUID, tuple[ComplianceReview, str]]:
    return {
        review.shipment_id: (review, name)
        for review, name in context.db.execute(
            select(ComplianceReview, User.full_name)
            .join(User, User.id == ComplianceReview.reviewed_by)
            .where(ComplianceReview.shipment_id.in_(ids))
        )
    }


def _fingerprint(found: list) -> str:
    seen = json.dumps([asdict(f) for f in found], default=str)
    return sha256(seen.encode()).hexdigest()[:16]


def _review_out(shipment: Shipment, found: list, entry) -> ReviewOut | None:
    if entry is None:
        return None
    review, name = entry
    stale = (
        review.shipment_version != shipment.version
        or review.rules_version != rules.RULES_VERSION
        or review.findings != [asdict(f) for f in found]
    )
    return ReviewOut(
        status=review.status,
        note=review.note,
        reviewed_by=name,
        reviewed_at=review.reviewed_at,
        rules_version=review.rules_version,
        stale=stale,
    )


def _out(context: Context, shipment: Shipment) -> ComplianceOut:
    found, items = _evaluate(context, [shipment])[shipment.id]
    return ComplianceOut(
        shipment_id=shipment.id,
        reference=shipment.reference,
        version=shipment.version,
        international=rules.is_international(shipment),
        findings=[asdict(f) for f in found],
        findings_id=_fingerprint(found),
        hs_suggestions=rules.suggestions(items),
        rules_version=rules.RULES_VERSION,
        disclaimer=rules.DISCLAIMER,
        review=_review_out(shipment, found, _reviews(context, [shipment.id]).get(shipment.id)),
    )


def get(context: Context, shipment_id: UUID) -> ComplianceOut:
    return _out(context, shipments.load(context, shipment_id))


def review(context: Context, shipment_id: UUID, body: ReviewIn) -> ComplianceOut:
    shipment = shipments.load(context, shipment_id, lock=True)
    if shipment.version != body.version:
        raise AppError(
            409, "version_conflict", "This shipment changed since you opened it. Reload it"
        )
    found, _ = _evaluate(context, [shipment])[shipment.id]
    if body.findings_id != _fingerprint(found):
        raise AppError(409, "findings_changed", "The findings changed. Reload and check them again")
    if body.status == "cleared" and rules.problems(found) and not body.note:
        raise AppError(422, "note_required", "Say why it is cleared despite what was found")
    row = context.db.scalar(
        select(ComplianceReview).where(ComplianceReview.shipment_id == shipment.id)
    )
    if row is None:
        row = ComplianceReview(organization_id=context.org_id, shipment_id=shipment.id)
        context.db.add(row)
    row.status, row.note = body.status, body.note
    row.reviewed_by, row.reviewed_at = context.user.id, datetime.now(UTC)
    row.shipment_version, row.rules_version = shipment.version, rules.RULES_VERSION
    row.findings = [asdict(f) for f in found]
    context.db.flush()
    audit.log(context, "review_compliance", "shipment", shipment.id, after={"status": body.status})
    out = _out(context, shipment)
    context.db.commit()
    return out


def listing(context: Context, params: PageParams) -> Page[ComplianceRow]:
    """Open shipments that cross a border, newest first."""
    statement = (
        repo.visible(context)
        .where(
            Shipment.origin_country != Shipment.destination_country,
            Shipment.status.not_in(status.FINAL),
        )
        .order_by(Shipment.created_at.desc(), Shipment.id)
    )
    found, total = paginate(context.db, statement, params)
    rows = [row[0] for row in found]
    checked = _evaluate(context, rows)
    reviews = _reviews(context, [s.id for s in rows])
    return Page(
        items=[
            ComplianceRow(
                shipment_id=s.id,
                reference=s.reference,
                mode=s.mode,
                origin_country=s.origin_country,
                destination_country=s.destination_country,
                status=s.status,
                problems=rules.problems(checked[s.id][0]),
                review=_review_out(s, checked[s.id][0], reviews.get(s.id)),
            )
            for s in rows
        ],
        total=total,
        page=params.page,
        page_size=params.page_size,
    )
