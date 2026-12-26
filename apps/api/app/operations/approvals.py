"""An action is asked for, approved by someone else, checked again and executed once."""

import logging
import traceback
from datetime import UTC, datetime, timedelta
from uuid import UUID

from pydantic import ValidationError
from sqlalchemy import Select, select, update
from sqlalchemy.exc import IntegrityError

from app.audit import service as audit
from app.errors import AppError
from app.identity import repository as identity
from app.identity.deps import Context
from app.identity.models import User
from app.operations.actions import ACTIONS, Action
from app.operations.models import ActionRequest
from app.operations.schemas import ActionIn, ActionRequestOut, DecisionIn, PreviewOut
from app.pagination import Page, PageParams, paginate

log = logging.getLogger("app.approvals")

LIFETIME = timedelta(hours=72)


def _args(action: Action, values: dict):
    try:
        return action.args(**values)
    except ValidationError as error:
        first = error.errors()[0]
        where = ".".join(str(p) for p in first["loc"]) or "args"
        raise AppError(422, "validation_error", f"{where}: {first['msg']}") from None


def _already_requested() -> AppError:
    return AppError(409, "already_requested", "The same action is already waiting for approval")


def request(context: Context, body: ActionIn) -> ActionRequestOut | PreviewOut:
    action = ACTIONS[body.action]
    if action.request_permission not in context.permissions:
        raise AppError(403, "forbidden", "You do not have permission to ask for this")
    args = _args(action, body.args)
    subject = action.subject(context, body.subject_id)
    preview = action.preview(context, subject, args)
    if body.dry_run:
        context.db.rollback()
        return PreviewOut(preview=preview)
    _expire(context)
    # Looked up before inserting: an insert would wait for an approval in progress, which is
    # itself waiting for the record locked above.
    waiting = context.db.scalar(
        select(ActionRequest.id).where(
            ActionRequest.organization_id == context.org_id,
            ActionRequest.action == body.action,
            ActionRequest.subject_id == subject.id,
            ActionRequest.status == "pending",
        )
    )
    if waiting:
        raise _already_requested()
    row = ActionRequest(
        organization_id=context.org_id,
        action=body.action,
        subject_id=subject.id,
        subject_label=subject.label[:200],
        subject_version=subject.version,
        project_id=subject.project_id,
        args=args.model_dump(mode="json"),
        preview=preview,
        reason=body.reason,
        requested_by=context.user.id,
        expires_at=datetime.now(UTC) + LIFETIME,
    )
    try:
        with context.db.begin_nested():
            context.db.add(row)
    except IntegrityError:
        raise _already_requested() from None
    audit.log(context, "request_action", "action", row.id, after={"action": row.action})
    out = _out(context, [row])[0]
    context.db.commit()
    return out


def _visible(context: Context) -> Select:
    statement = select(ActionRequest).where(ActionRequest.organization_id == context.org_id)
    if context.project_ids is not None:
        statement = statement.where(ActionRequest.project_id.in_(context.project_ids))
    hidden = [n for n, a in ACTIONS.items() if a.subject_type == "invoice"]
    if "invoices:view" not in context.permissions:
        statement = statement.where(ActionRequest.action.not_in(hidden))
    return statement


def _expire(context: Context) -> None:
    context.db.execute(
        update(ActionRequest)
        .where(
            ActionRequest.organization_id == context.org_id,
            ActionRequest.status == "pending",
            ActionRequest.expires_at < datetime.now(UTC),
        )
        .values(status="expired")
    )


def _may_decide(context: Context, row: ActionRequest) -> bool:
    extra = ACTIONS[row.action].decide_permission
    return (
        row.status == "pending"
        and row.requested_by != context.user.id
        and "approvals:decide" in context.permissions
        and (extra is None or extra in context.permissions)
    )


def _out(context: Context, rows: list[ActionRequest]) -> list[ActionRequestOut]:
    ids = [i for r in rows for i in (r.requested_by, r.decided_by) if i]
    names = dict(context.db.execute(select(User.id, User.full_name).where(User.id.in_(ids))).all())
    return [
        ActionRequestOut(
            id=r.id,
            action=r.action,
            label=ACTIONS[r.action].label,
            subject_id=r.subject_id,
            subject_type=ACTIONS[r.action].subject_type,
            subject_label=r.subject_label,
            preview=r.preview,
            reason=r.reason,
            status=r.status,
            requested_by=names.get(r.requested_by),
            requested_at=r.requested_at or datetime.now(UTC),
            expires_at=r.expires_at,
            decided_by=names.get(r.decided_by) if r.decided_by else None,
            decision_note=r.decision_note or "",
            executed_at=r.executed_at,
            result=r.result,
            error=r.error,
            can_decide=_may_decide(context, r),
            can_cancel=r.status == "pending"
            and (r.requested_by == context.user.id or "approvals:decide" in context.permissions),
        )
        for r in rows
    ]


def listing(context: Context, status: str | None, params: PageParams) -> Page[ActionRequestOut]:
    _expire(context)
    statement = _visible(context)
    if status:
        statement = statement.where(ActionRequest.status == status)
    statement = statement.order_by(ActionRequest.requested_at.desc(), ActionRequest.id)
    rows, total = paginate(context.db, statement, params)
    page: Page[ActionRequestOut] = Page(
        items=_out(context, [row for (row,) in rows]),
        total=total,
        page=params.page,
        page_size=params.page_size,
    )
    context.db.commit()
    return page


def _pending(context: Context, action_id: UUID) -> ActionRequest:
    """The request, locked: two decisions cannot both find it pending."""
    _expire(context)
    row = context.db.scalar(
        _visible(context)
        .where(ActionRequest.id == action_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if row is None:
        raise AppError(404, "not_found", "Request not found")
    if row.status != "pending":
        context.db.commit()  # keep an expiry that was just recorded
        raise AppError(409, "not_pending", f"This request is {row.status}")
    return row


def cancel(context: Context, action_id: UUID) -> ActionRequestOut:
    row = _pending(context, action_id)
    if row.requested_by != context.user.id and "approvals:decide" not in context.permissions:
        raise AppError(403, "forbidden", "Only the requester or an approver can cancel it")
    row.status = "cancelled"
    row.decided_by, row.decided_at = context.user.id, datetime.now(UTC)
    audit.log(context, "cancel_action", "action", row.id)
    out = _out(context, [row])[0]
    context.db.commit()
    return out


def _requester_still_allowed(context: Context, row: ActionRequest) -> None:
    member = identity.membership_for(context.db, context.org_id, row.requested_by)
    allowed = (
        member is not None
        and member.is_active
        and ACTIONS[row.action].request_permission
        in identity.role_permissions(context.db, member.role_id)
        and (
            member.all_projects
            or row.project_id in identity.membership_project_ids(context.db, member.id)
        )
    )
    if not allowed:
        raise AppError(409, "not_allowed", "The requester may no longer do this")


def _execute(context: Context, row: ActionRequest) -> None:
    action = ACTIONS[row.action]
    try:
        with context.db.begin_nested():  # a failed action leaves nothing half done
            _requester_still_allowed(context, row)
            subject = action.subject(context, row.subject_id)
            if subject.version != row.subject_version:
                raise AppError(409, "changed", f"{subject.label} changed since this was asked for")
            result = action.execute(context, subject, _args(action, row.args), row.subject_version)
    except AppError as error:
        row.status, row.error = "failed", error.message[:300]
    except Exception as error:
        where = "".join(traceback.format_tb(error.__traceback__))
        log.error("action %s failed: %s\n%s", row.id, type(error).__name__, where)
        row.status, row.error = "failed", "It could not be completed"
    else:
        row.status, row.result = "executed", result
        row.executed_at = datetime.now(UTC)


def decide(context: Context, action_id: UUID, body: DecisionIn) -> ActionRequestOut:
    row = _pending(context, action_id)
    if row.requested_by == context.user.id:
        raise AppError(403, "same_person", "Someone else must decide on your request")
    if not _may_decide(context, row):
        raise AppError(403, "forbidden", "You cannot decide on this kind of request")
    row.decided_by, row.decided_at = context.user.id, datetime.now(UTC)
    row.decision_note = body.note
    if body.decision == "reject":
        row.status = "rejected"
        audit.log(context, "reject_action", "action", row.id)
    else:
        audit.log(context, "approve_action", "action", row.id)
        _execute(context, row)
        audit.log(
            context,
            "execute_action",
            "action",
            row.id,
            after={"status": row.status, "action": row.action},
        )
    context.db.flush()
    out = _out(context, [row])[0]
    context.db.commit()
    return out
