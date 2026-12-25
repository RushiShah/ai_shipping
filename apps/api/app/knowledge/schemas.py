from datetime import datetime
from typing import Annotated
from uuid import UUID

from pydantic import StringConstraints

from app.identity.schemas import Schema

Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
CategoryName = Annotated[str, StringConstraints(strip_whitespace=True, max_length=50)]
Body = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=20000)]


class ArticleIn(Schema):
    title: Title
    category: CategoryName = ""
    body: Body


class ArticleUpdateIn(ArticleIn):
    version: int


class VersionOnly(Schema):
    version: int


class ArticleRow(Schema):
    id: UUID
    title: str
    category: str
    status: str
    version: int
    updated_at: datetime


class ArticleOut(ArticleRow):
    body: str
    updated_by: str | None
    approved_by: str | None
    approved_at: datetime | None


class Found(Schema):
    id: UUID
    title: str
    category: str
    excerpt: str
    approved_at: datetime | None


class SearchOut(Schema):
    items: list[Found]
