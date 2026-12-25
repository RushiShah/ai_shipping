"""A few approved procedures, so search and the assistant have something to cite."""

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.knowledge.models import Article

PROCEDURES = (
    (
        "Damaged shipments",
        "claims",
        "Photograph the goods and the packaging before anything is moved. Note the damage on the "
        "proof of delivery. Open a claim with the carrier within seven days and tell the customer "
        "what happens next.",
    ),
    (
        "Customs holds",
        "compliance",
        "Ask the broker which document or value is being questioned. Check the commercial invoice "
        "and packing list against the shipment. Send corrections the same day and record the "
        "release time.",
    ),
    (
        "Late deliveries",
        "customer service",
        "Tell the customer before they ask, with the new expected date. Raise a support case with "
        "the carrier when there has been no tracking update for two days. Escalate after three "
        "days past the estimate.",
    ),
    (
        "Disputing a freight invoice",
        "finance",
        "Confirm the findings against the agreed rate card. Mark each finding valid or not. Send "
        "the carrier the dispute summary and hold the disputed amount until they reply.",
    ),
)


def seed(db: Session, org_id: UUID) -> None:
    """Only where nothing has been written: an organization's own procedures are left alone."""
    if db.scalar(select(Article.id).where(Article.organization_id == org_id).limit(1)):
        return
    now = datetime.now(UTC)
    db.add_all(
        Article(
            organization_id=org_id,
            title=title,
            category=category,
            body=body,
            status="approved",
            version=1,
            updated_at=now,
            approved_at=now,
        )
        for title, category, body in PROCEDURES
    )
    db.flush()
