from dataclasses import dataclass

from fastapi import Query
from pydantic import BaseModel
from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session


class Page[T](BaseModel):
    items: list[T]
    total: int
    page: int
    page_size: int


@dataclass
class PageParams:
    page: int = 1
    page_size: int = 50


def page_params(
    page: int = Query(1, ge=1, le=100_000), page_size: int = Query(50, ge=1, le=100)
) -> PageParams:
    return PageParams(page, page_size)


def paginate(db: Session, statement: Select, params: PageParams) -> tuple[list, int]:
    total = db.scalar(select(func.count()).select_from(statement.order_by(None).subquery()))
    rows = db.execute(
        statement.limit(params.page_size).offset((params.page - 1) * params.page_size)
    ).all()
    return list(rows), total or 0
