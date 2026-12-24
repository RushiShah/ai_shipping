"""Column helpers shared by tenant tables."""

from uuid import UUID, uuid4

from sqlalchemy import DateTime, ForeignKey, ForeignKeyConstraint
from sqlalchemy.orm import Mapped, mapped_column

TZ = DateTime(timezone=True)


class TenantRow:
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE")
    )


def same_org(column: str, table: str, ondelete: str | None = "CASCADE") -> ForeignKeyConstraint:
    """A reference that can only point at a row of the same organization."""
    return ForeignKeyConstraint(
        [column, "organization_id"], [f"{table}.id", f"{table}.organization_id"], ondelete=ondelete
    )
