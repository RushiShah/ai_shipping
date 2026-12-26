"""Runs one question: plan, call the allowed tools read-only, compose and keep the answer."""

import logging
import time
import traceback
from dataclasses import asdict
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import anthropic
from pydantic import ValidationError
from sqlalchemy import delete, func, select, text, true

from app.assistant import tools
from app.assistant.llm_planner import ClaudePlanner, PlanUnavailable
from app.assistant.models import Conversation, Message, ToolRun
from app.assistant.planner import MAX_CALLS, Call, Planner, RulePlanner
from app.assistant.schemas import (
    AnswerOut,
    AnswerSectionOut,
    AskOut,
    ConversationDetail,
    MessageOut,
    ToolRunOut,
)
from app.audit import service as audit
from app.audit.models import AuditLog
from app.config import settings
from app.errors import AppError
from app.identity.deps import Context
from app.pagination import Page, PageParams, paginate

log = logging.getLogger("app.assistant")


def _configured() -> Planner:
    if settings.assistant_planner != "claude":
        return RulePlanner()
    key = settings.anthropic_api_key or None  # otherwise the SDK looks for its own credentials
    client = anthropic.Anthropic(api_key=key, timeout=20.0, max_retries=1)
    return ClaudePlanner(client, settings.assistant_model)


planner: Planner = _configured()


def _plan(question: str, focus: str | None) -> tuple[list[Call], str]:
    """The calls, and who chose them. Without the model, the rules still answer."""
    try:
        return planner.plan(question, focus), planner.name
    except PlanUnavailable:
        rules = RulePlanner()
        return rules.plan(question, focus), f"{rules.name}: the language model was unavailable"


SUGGESTIONS = [
    "Show shipments likely to be delayed this week",
    "Why has shipment <reference> not moved?",
    "Compare carrier performance from India to UAE",
    "Find freight invoices with unexpected charges",
    "Which routes have the highest cost per kg?",
    "Prepare a weekly logistics performance report",
]
TIMEOUT_MS = 5000


def _mine(context: Context):
    return select(Conversation).where(
        Conversation.organization_id == context.org_id, Conversation.user_id == context.user.id
    )


def _load(context: Context, conversation_id: UUID) -> Conversation:
    found = context.db.scalar(_mine(context).where(Conversation.id == conversation_id))
    if found is None:
        raise AppError(404, "not_found", "Conversation not found")
    return found


def _limit_rate(context: Context) -> None:
    """Counted from the audit log, which deleting a conversation leaves alone. The lock, held
    until the question is recorded, makes questions asked at once take turns."""
    context.db.execute(
        text("select pg_advisory_xact_lock(hashtextextended(:key, 0))"),
        {"key": f"ask:{context.user.id}"},
    )
    recent = context.db.scalar(
        select(func.count())
        .select_from(AuditLog)
        .where(
            AuditLog.organization_id == context.org_id,
            AuditLog.actor_user_id == context.user.id,
            AuditLog.action == "ask",
            AuditLog.created_at > datetime.now(UTC) - timedelta(minutes=1),
        )
    )
    if (recent or 0) >= settings.assistant_questions_per_minute:
        raise AppError(429, "too_many_questions", "Wait a minute before asking again")


def _forget_old(context: Context, keep: UUID | None = None) -> None:
    before = datetime.now(UTC) - timedelta(days=settings.assistant_retention_days)
    context.db.execute(
        delete(Conversation).where(
            Conversation.organization_id == context.org_id,
            Conversation.updated_at < before,
            Conversation.id != keep if keep else true(),
        )
    )


def _focus(context: Context, conversation_id: UUID) -> str | None:
    answers = context.db.scalars(
        select(Message.answer)
        .where(Message.conversation_id == conversation_id, Message.role == "assistant")
        .order_by(Message.created_at.desc())
        .limit(5)
    )
    return next((a["focus"] for a in answers if a and a.get("focus")), None)


def _run(context: Context, call: Call) -> tuple[dict[str, Any], tools.Result | None]:
    """One tool call in its own read-only transaction, which is always rolled back."""
    tool = tools.REGISTRY[call.tool]
    run: dict[str, Any] = {"agent": tool.agent, "tool": call.tool, "args": call.args, "error": None}
    started = time.monotonic()
    result = None
    try:
        if not tools.allowed(context, tool):
            run["status"] = "denied"
        else:
            args = tool.args(**call.args)
            context.db.execute(text("SET TRANSACTION READ ONLY"))
            context.db.execute(text(f"SET LOCAL statement_timeout = {TIMEOUT_MS}"))
            result = tool.run(context, args)
            run["status"] = "ok"
    except (AppError, ValidationError) as error:
        run["status"] = "failed"
        run["error"] = error.message if isinstance(error, AppError) else "Invalid arguments"
    except Exception as error:
        # The type and place only: database errors quote record contents.
        where = "".join(traceback.format_tb(error.__traceback__))
        log.error("tool %s failed: %s\n%s", call.tool, type(error).__name__, where)
        run["status"], run["error"] = "failed", "It could not be completed"
    finally:
        context.db.rollback()
    run["duration_ms"] = round((time.monotonic() - started) * 1000)
    return run, result


def _section(run: dict, result: tools.Result | None) -> dict[str, Any]:
    tool = tools.REGISTRY[run["tool"]]
    if result is not None:
        statements = [asdict(s) for s in result.statements]
    else:
        reason = (
            "This information is not available to you."
            if run["status"] == "denied"
            else f"{run['error']}."
        )
        statements = [asdict(tools.say("missing", reason))]
    return {
        "tool": run["tool"],
        "title": tool.title,
        "agent": tool.agent,
        "source": tool.source,
        "as_of": datetime.now(UTC).isoformat(),
        "statements": statements,
        "from_records": result is not None,  # a refusal holds nothing to hide later
        "needs": list(result.needs) if result is not None else [],
    }


def ask(context: Context, question: str, conversation_id: UUID | None) -> AskOut:
    _limit_rate(context)
    focus = None
    if conversation_id:
        _load(context, conversation_id)
        focus = _focus(context, conversation_id)
    asked_in = conversation_id or uuid4()
    audit.log(context, "ask", "conversation", asked_in)
    context.db.commit()  # no transaction is held while a planner thinks
    chosen, chosen_by = _plan(question, focus)
    calls = [c for c in chosen if c.tool in tools.REGISTRY][:MAX_CALLS]

    runs, sections = [], []
    for call in calls:
        run, result = _run(context, call)
        runs.append(run)
        sections.append(_section(run, result))
        if result and result.focus:
            focus = result.focus

    limitations = [f"Tools were chosen by {chosen_by}."]
    if not calls:
        limitations.append("I could not tell what to look up from that question.")
    answer = {
        "sections": sections,
        "limitations": limitations,
        "suggestions": [] if calls else SUGGESTIONS,
        "focus": focus,
    }

    _forget_old(context, keep=conversation_id)
    if conversation_id:
        conversation = _load(context, conversation_id)
        conversation.updated_at = datetime.now(UTC)
    else:
        conversation = Conversation(
            id=asked_in,
            organization_id=context.org_id,
            user_id=context.user.id,
            title=question[:120],
        )
        context.db.add(conversation)
        context.db.flush()
    projects = None if context.project_ids is None else sorted(str(p) for p in context.project_ids)
    own = {"organization_id": context.org_id, "conversation_id": conversation.id}
    context.db.add(Message(**own, role="user", text=question))
    context.db.flush()
    reply = Message(**own, role="assistant", answer=answer, projects=projects)
    context.db.add(reply)
    context.db.flush()
    context.db.add_all(
        ToolRun(organization_id=context.org_id, message_id=reply.id, position=i, **run)
        for i, run in enumerate(runs)
    )
    out = AskOut(
        conversation_id=conversation.id,
        message=_message(context, reply, [ToolRunOut(**run) for run in runs]),
    )
    context.db.commit()
    return out


def _still_visible(context: Context, message: Message, section: dict) -> bool:
    """Old answers are shown only while the reader may still see what they were made from."""
    tool = tools.REGISTRY.get(section["tool"])
    if tool is None or not tools.allowed(context, tool):
        return False
    if not set(section.get("needs", ())) <= context.permissions:
        return False
    if context.project_ids is None:
        return True
    return message.projects is not None and set(message.projects) <= {
        str(p) for p in context.project_ids
    }


def _message(context: Context, message: Message, trace: list[ToolRunOut]) -> MessageOut:
    answer = None
    if message.answer is not None:
        sections = []
        for stored in message.answer["sections"]:
            section = {k: v for k, v in stored.items() if k not in ("from_records", "needs")}
            if stored.get("from_records", True) and not _still_visible(context, message, stored):
                gone = tools.say("missing", "This information is no longer available to you.")
                section = {**section, "statements": [asdict(gone)]}
                trace = [t.model_copy(update={"args": {}}) for t in trace]
            sections.append(AnswerSectionOut.model_validate(section))
        answer = AnswerOut(
            sections=sections,
            limitations=message.answer["limitations"],
            suggestions=message.answer["suggestions"],
        )
    return MessageOut(
        id=message.id,
        role=message.role,
        text=message.text,
        answer=answer,
        trace=trace,
        created_at=message.created_at or datetime.now(UTC),
    )


def conversations(context: Context, params: PageParams) -> Page:
    rows, total = paginate(
        context.db, _mine(context).order_by(Conversation.updated_at.desc()), params
    )
    return Page(
        items=[row for (row,) in rows],
        total=total,
        page=params.page,
        page_size=params.page_size,
    )


def detail(context: Context, conversation_id: UUID) -> ConversationDetail:
    conversation = _load(context, conversation_id)
    messages = context.db.scalars(
        select(Message)
        .where(Message.conversation_id == conversation.id)
        .order_by(Message.created_at)
    ).all()
    runs: dict[UUID, list[ToolRunOut]] = {}
    for run in context.db.scalars(
        select(ToolRun)
        .where(ToolRun.message_id.in_([m.id for m in messages]))
        .order_by(ToolRun.position)
    ):
        runs.setdefault(run.message_id, []).append(ToolRunOut.model_validate(run))
    return ConversationDetail(
        id=conversation.id,
        title=conversation.title,
        updated_at=conversation.updated_at,
        messages=[_message(context, m, runs.get(m.id, [])) for m in messages],
    )


def remove(context: Context, conversation_id: UUID) -> None:
    conversation = _load(context, conversation_id)
    audit.log(context, "delete", "conversation", conversation.id)
    context.db.delete(conversation)
    context.db.commit()
