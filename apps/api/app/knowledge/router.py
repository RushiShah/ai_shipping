from uuid import UUID

from fastapi import APIRouter, Depends, Query

from app.identity.deps import Context, require
from app.knowledge import service
from app.knowledge.schemas import (
    ArticleIn,
    ArticleOut,
    ArticleRow,
    ArticleUpdateIn,
    SearchOut,
    VersionOnly,
)
from app.pagination import Page, PageParams, page_params

router = APIRouter(prefix="/knowledge", tags=["knowledge"])

view = require("knowledge:view")
edit = require("knowledge:edit")


@router.get("")
def list_articles(
    context: Context = Depends(view), params: PageParams = Depends(page_params)
) -> Page[ArticleRow]:
    return service.listing(context, params)


@router.get("/search")
def search_articles(
    q: str = Query(min_length=1, max_length=300), context: Context = Depends(view)
) -> SearchOut:
    return SearchOut(items=service.search(context, q))


@router.post("", status_code=201)
def create_article(body: ArticleIn, context: Context = Depends(edit)) -> ArticleOut:
    return service.create(context, body)


@router.get("/{article_id}")
def get_article(article_id: UUID, context: Context = Depends(view)) -> ArticleOut:
    return service.get(context, article_id)


@router.put("/{article_id}")
def update_article(
    article_id: UUID, body: ArticleUpdateIn, context: Context = Depends(edit)
) -> ArticleOut:
    return service.update(context, article_id, body.version, body)


@router.post("/{article_id}/approve")
def approve_article(
    article_id: UUID,
    body: VersionOnly,
    context: Context = Depends(require("knowledge:approve")),
) -> ArticleOut:
    return service.approve(context, article_id, body.version)
