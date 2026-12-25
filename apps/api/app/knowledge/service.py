from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import Select, cast, func, select
from sqlalchemy.dialects.postgresql import TSQUERY
from sqlalchemy.types import Text

from app.audit import service as audit
from app.errors import AppError
from app.identity.deps import Context
from app.identity.models import User
from app.knowledge.models import Article
from app.knowledge.schemas import ArticleIn, ArticleOut, ArticleRow, Found
from app.pagination import Page, PageParams, paginate


def _visible(context: Context) -> Select:
    statement = select(Article).where(Article.organization_id == context.org_id)
    if "knowledge:edit" not in context.permissions:
        statement = statement.where(Article.status == "approved")
    return statement


def _load(context: Context, article_id: UUID, *, lock: bool = False) -> Article:
    statement = _visible(context).where(Article.id == article_id)
    if lock:
        statement = statement.with_for_update().execution_options(populate_existing=True)
    article = context.db.scalar(statement)
    if article is None:
        raise AppError(404, "not_found", "Article not found")
    return article


def _row(article: Article) -> dict:
    return {
        "id": article.id,
        "title": article.title,
        "category": article.category,
        "status": article.status,
        "version": article.version,
        "updated_at": article.updated_at,
    }


def _out(context: Context, article: Article) -> ArticleOut:
    names = dict(
        context.db.execute(
            select(User.id, User.full_name).where(
                User.id.in_([i for i in (article.updated_by, article.approved_by) if i])
            )
        ).all()
    )
    return ArticleOut(
        **_row(article),
        body=article.body,
        updated_by=names.get(article.updated_by) if article.updated_by else None,
        approved_by=names.get(article.approved_by) if article.approved_by else None,
        approved_at=article.approved_at,
    )


def listing(context: Context, params: PageParams) -> Page[ArticleRow]:
    statement = _visible(context).order_by(Article.title, Article.id)
    rows, total = paginate(context.db, statement, params)
    return Page(
        items=[ArticleRow(**_row(a)) for (a,) in rows],
        total=total,
        page=params.page,
        page_size=params.page_size,
    )


def search(context: Context, question: str, limit: int = 5) -> list[Found]:
    """Approved articles, best first. Any word may match: questions are full sentences."""
    every = cast(func.plainto_tsquery("english", question), Text)
    query = cast(func.replace(every, "&", "|"), TSQUERY)
    excerpt = func.ts_headline(
        "english", Article.body, query, 'StartSel="", StopSel="", MaxWords=40, MinWords=20'
    )
    rows = context.db.execute(
        select(Article.id, Article.title, Article.category, excerpt, Article.approved_at)
        .where(
            Article.organization_id == context.org_id,
            Article.status == "approved",
            Article.search.op("@@")(query),
        )
        .order_by(func.ts_rank(Article.search, query).desc(), Article.id)
        .limit(limit)
    ).all()
    return [Found(id=i, title=t, category=c, excerpt=e, approved_at=at) for i, t, c, e, at in rows]


def get(context: Context, article_id: UUID) -> ArticleOut:
    return _out(context, _load(context, article_id))


def _finish(context: Context, action: str, article: Article) -> ArticleOut:
    context.db.flush()
    audit.log(context, action, "article", article.id)
    out = _out(context, article)
    context.db.commit()
    return out


def _current(context: Context, article_id: UUID, version: int) -> Article:
    article = _load(context, article_id, lock=True)
    if article.version != version:
        raise AppError(
            409, "version_conflict", "This article changed since you opened it. Reload it"
        )
    return article


def _write(context: Context, article: Article, body: ArticleIn) -> None:
    article.title, article.category, article.body = body.title, body.category, body.body
    article.status, article.approved_by, article.approved_at = "draft", None, None
    article.updated_by, article.updated_at = context.user.id, datetime.now(UTC)


def create(context: Context, body: ArticleIn) -> ArticleOut:
    article = Article(organization_id=context.org_id, version=1)
    _write(context, article, body)
    context.db.add(article)
    return _finish(context, "create_article", article)


def update(context: Context, article_id: UUID, version: int, body: ArticleIn) -> ArticleOut:
    """Any change returns the article to draft: what was approved is no longer what it says."""
    article = _current(context, article_id, version)
    _write(context, article, body)
    article.version += 1
    return _finish(context, "update_article", article)


def approve(context: Context, article_id: UUID, version: int) -> ArticleOut:
    article = _current(context, article_id, version)
    article.status = "approved"
    article.approved_by, article.approved_at = context.user.id, datetime.now(UTC)
    article.version += 1
    return _finish(context, "approve_article", article)
