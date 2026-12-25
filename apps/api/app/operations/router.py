from uuid import UUID

from fastapi import APIRouter, Depends, Response

from app.identity.deps import Context, require
from app.operations import approvals, service
from app.operations.schemas import (
    ActionIn,
    ActionRequestOut,
    ActionStatus,
    CaseDetail,
    CaseIn,
    CaseOut,
    CaseStatus,
    CaseUpdateIn,
    Category,
    CommentIn,
    DecisionIn,
    DetectOut,
    InvestigationOut,
    PreviewOut,
    Severity,
)
from app.pagination import Page, PageParams, page_params

router = APIRouter(prefix="/exceptions", tags=["exceptions"])
actions_router = APIRouter(prefix="/actions", tags=["actions"])

view = require("exceptions:view")
change = require("exceptions:update")


@router.get("")
def list_exceptions(
    status: CaseStatus | None = None,
    severity: Severity | None = None,
    category: Category | None = None,
    mine: bool = False,
    context: Context = Depends(view),
    params: PageParams = Depends(page_params),
) -> Page[CaseOut]:
    return service.listing(context, status, severity, category, mine, params)


@router.post("", status_code=201)
def create_exception(
    body: CaseIn, context: Context = Depends(require("exceptions:create"))
) -> CaseDetail:
    return service.create(context, body)


@router.post("/detect")
def detect(context: Context = Depends(require("exceptions:create"))) -> DetectOut:
    return DetectOut(opened=service.detect_now(context))


@router.get("/{case_id}")
def get_exception(case_id: UUID, context: Context = Depends(view)) -> CaseDetail:
    return service.detail(context, case_id)


@router.patch("/{case_id}")
def update_exception(
    case_id: UUID, body: CaseUpdateIn, context: Context = Depends(change)
) -> CaseDetail:
    return service.update(context, case_id, body)


@router.post("/{case_id}/comments", status_code=201)
def add_comment(case_id: UUID, body: CommentIn, context: Context = Depends(change)) -> CaseDetail:
    return service.comment(context, case_id, body.text)


@router.get("/{case_id}/investigation")
def investigate(case_id: UUID, context: Context = Depends(view)) -> InvestigationOut:
    return service.investigate(context, case_id)


@actions_router.get("")
def list_actions(
    status: ActionStatus | None = None,
    context: Context = Depends(require("approvals:view")),
    params: PageParams = Depends(page_params),
) -> Page[ActionRequestOut]:
    return approvals.listing(context, status, params)


# Asking needs the permission the action itself needs, checked per action.
@actions_router.post("", status_code=201)
def request_action(
    body: ActionIn, response: Response, context: Context = Depends(require("approvals:view"))
) -> ActionRequestOut | PreviewOut:
    out = approvals.request(context, body)
    if isinstance(out, PreviewOut):
        response.status_code = 200
    return out


@actions_router.post("/{action_id}/decide")
def decide_action(
    action_id: UUID,
    body: DecisionIn,
    context: Context = Depends(require("approvals:decide")),
) -> ActionRequestOut:
    return approvals.decide(context, action_id, body)


@actions_router.post("/{action_id}/cancel")
def cancel_action(
    action_id: UUID, context: Context = Depends(require("approvals:view"))
) -> ActionRequestOut:
    return approvals.cancel(context, action_id)
