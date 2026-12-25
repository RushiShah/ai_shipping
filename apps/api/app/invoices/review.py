"""Judge each flag, recommend, and have a second person decide."""

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select

from app.carriers.models import Carrier
from app.documents.models import Document, DocumentChange
from app.errors import AppError
from app.identity.deps import Context
from app.identity.models import User
from app.invoices import effects, service
from app.invoices.models import FreightAction, FreightFlag, FreightInvoice
from app.invoices.schemas import InvoiceDetail, JudgeIn, RecommendIn, ReturnIn, ReviewIn

# Doing any of these makes the decision partly your own work, so someone else must approve.
BARRING = ("confirmed", "matched", "judged", "recommended")


def barred(context: Context, document: Document, invoice: FreightInvoice) -> bool:
    """Whether the caller corrected, confirmed, matched, judged or recommended this invoice."""
    corrected = select(DocumentChange.id).where(
        DocumentChange.document_id == document.id, DocumentChange.changed_by == context.user.id
    )
    acted = select(FreightAction.id).where(
        FreightAction.invoice_id == invoice.id,
        FreightAction.user_id == context.user.id,
        FreightAction.action.in_(BARRING),
    )
    return any(context.db.scalar(q.limit(1)) is not None for q in (corrected, acted))


def can_decide(context: Context, document: Document, invoice: FreightInvoice) -> bool:
    return (
        invoice.status == "recommended"
        and document.status == "confirmed"
        and "invoices:approve" in context.permissions
        and not barred(context, document, invoice)
    )


def dispute_summary(context: Context, invoice: FreightInvoice) -> str:
    """Something to send the carrier: what was found to be wrong."""
    carrier = context.db.get_one(Carrier, invoice.carrier_id)
    lines = [f"Invoice {invoice.invoice_number} from {carrier.name} is disputed."]
    for flag in service.flags_of(context, invoice):
        if flag.judgement == "valid":
            note = f" ({flag.note})" if flag.note else ""
            lines.append(f"- {flag.message}{note}")
    if invoice.recommendation_note:
        lines.append(invoice.recommendation_note)
    return "\n".join(lines)


def names(context: Context, *ids: UUID | None) -> list[str | None]:
    wanted = [i for i in ids if i]
    found = dict(
        context.db.execute(select(User.id, User.full_name).where(User.id.in_(wanted))).all()
    )
    return [found.get(i) if i else None for i in ids]


def _finish(context: Context, invoice_id: UUID) -> InvoiceDetail:
    out = service.detail(context, invoice_id)
    context.db.commit()
    return out


def _require_status(invoice: FreightInvoice, status: str) -> None:
    if invoice.status != status:
        raise AppError(409, "not_ready", "This is not possible at this stage of the review")


def judge(context: Context, invoice_id: UUID, flag_id: UUID, body: JudgeIn) -> InvoiceDetail:
    _, invoice = service.open_record(context, invoice_id, body.review_version)
    flag = next((f for f in service.flags_of(context, invoice) if f.id == flag_id), None)
    if flag is None:
        raise AppError(404, "not_found", "Flag not found. Reload and try again")
    apply_judgement(context, invoice, flag, body.judgement, body.note or None)
    return _finish(context, invoice_id)


def apply_judgement(
    context: Context,
    invoice: FreightInvoice,
    flag: FreightFlag,
    judgement: str,
    note: str | None,
) -> None:
    flag.judgement, flag.note = judgement, note
    flag.judged_by, flag.judged_at = context.user.id, datetime.now(UTC)
    if invoice.status == "recommended":
        service.reopen(invoice)  # the recommendation was made on the old judgements
    else:
        invoice.version += 1
    service.record(context, invoice, "judged")


def recommend(context: Context, invoice_id: UUID, body: RecommendIn) -> InvoiceDetail:
    _, invoice = service.open_record(context, invoice_id, body.review_version)
    apply_recommendation(context, invoice, body.action, body.note or None)
    return _finish(context, invoice_id)


def apply_recommendation(
    context: Context, invoice: FreightInvoice, action: str, note: str | None
) -> None:
    _require_status(invoice, "in_review")
    context.db.flush()
    judgements = [f.judgement for f in service.flags_of(context, invoice)]
    if None in judgements:
        raise AppError(409, "unjudged", "Judge every flag first")
    if action == "approve":
        if "needs_info" in judgements:
            raise AppError(
                409, "needs_information", "A flag still needs information before approving"
            )
        if "valid" in judgements and not note:
            raise AppError(422, "note_required", "Say why to approve despite a valid flag")
    elif "valid" not in judgements and not note:
        raise AppError(422, "note_required", "Say what is disputed")
    invoice.status, invoice.version = "recommended", invoice.version + 1
    invoice.recommendation, invoice.recommendation_note = action, note
    invoice.recommended_by, invoice.recommended_at = context.user.id, datetime.now(UTC)
    invoice.returned_note = None
    service.record(context, invoice, "recommended", note)


def send_back(context: Context, invoice_id: UUID, body: ReturnIn) -> InvoiceDetail:
    _, invoice = service.open_record(context, invoice_id, body.review_version)
    _require_status(invoice, "recommended")
    service.reopen(invoice)
    invoice.returned_note = body.note
    service.record(context, invoice, "returned", body.note)
    return _finish(context, invoice_id)


def decide(context: Context, invoice_id: UUID, body: ReviewIn) -> InvoiceDetail:
    """Confirm the recommendation, making the invoice approved or disputed."""
    document, invoice = service.open_record(context, invoice_id, body.review_version)
    apply_decision(context, document, invoice)
    return _finish(context, invoice_id)


def apply_decision(context: Context, document: Document, invoice: FreightInvoice) -> None:
    _require_status(invoice, "recommended")
    if barred(context, document, invoice):
        raise AppError(403, "same_person", "Someone who has not worked on this invoice must decide")
    approving = invoice.recommendation == "approve"
    if approving:
        # Nothing may have moved since the judgements: approval must rest on current figures.
        context.db.scalar(
            select(Carrier.id)
            .where(Carrier.id == invoice.carrier_id)
            .with_for_update(key_share=True)
        )
        judged = [service.as_finding(f) for f in service.flags_of(context, invoice)]
        if service.findings(context, invoice) != judged:
            raise AppError(
                409, "checks_changed", "The checks would now find something else. Recheck first"
            )
    invoice.status, invoice.version = "approved" if approving else "disputed", invoice.version + 1
    invoice.decided_by, invoice.decided_at = context.user.id, datetime.now(UTC)
    service.record(context, invoice, invoice.status)
    if approving:
        on_approved(context, invoice)


def on_approved(context: Context, invoice: FreightInvoice) -> None:
    """What approval changes elsewhere."""
    effects.record_actual(context, invoice)
