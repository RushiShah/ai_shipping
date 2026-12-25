from datetime import UTC, datetime, timedelta

from sqlalchemy import update

from app.config import settings
from app.db import SessionLocal, set_context
from app.documents.worker import WorkerSession
from app.operations import automation
from app.operations.models import ShipmentException
from tests.helpers import API
from tests.operations_helpers import CASES, be, ok, open_case

AUTOMATION = f"{API}/automation"


def _overdue(ctx) -> dict:
    case = open_case(ctx)
    with SessionLocal() as db:
        set_context(db, org_id=ctx.org.id)
        db.execute(update(ShipmentException).values(due_at=datetime.now(UTC) - timedelta(days=1)))
        db.commit()
    return case


def _run(ctx) -> int:
    with WorkerSession() as db:
        set_context(db, org_id=ctx.org.id)
        count = automation.run(db, ctx.org.id, datetime.now(UTC))
        db.commit()
        return count


def _enable(ctx, on: bool = True) -> None:
    ok(ctx.client.put(AUTOMATION, json={"escalate_overdue": on}))


def test_it_is_off_until_an_administrator_turns_it_on(ctx):
    case = _overdue(ctx)
    assert ok(ctx.client.get(AUTOMATION))["escalate_overdue"] is False
    assert _run(ctx) == 0
    _enable(ctx)
    assert _run(ctx) == 1
    found = ok(ctx.client.get(f"{CASES}/{case['id']}"))
    assert found["status"] == "escalated"
    assert found["history"][-1]["text"] == "Escalated automatically: overdue"
    assert found["history"][-1]["by"] == "System"
    assert _run(ctx) == 0
    actions = [e["action"] for e in ok(ctx.client.get(f"{API}/audit-logs"))["items"]]
    assert "auto_escalate" in actions and "update_automation" in actions


def test_the_switch_and_the_deployment_kill_switch_both_stop_it(ctx, monkeypatch):
    _overdue(ctx)
    _enable(ctx)
    monkeypatch.setattr(settings, "automation_kill_switch", True)
    assert _run(ctx) == 0
    assert ok(ctx.client.get(AUTOMATION))["stopped_by_deployment"] is True
    monkeypatch.setattr(settings, "automation_kill_switch", False)
    _enable(ctx, False)
    assert _run(ctx) == 0


def test_only_an_administrator_may_change_it(ctx):
    be(ctx, "ops_manager")
    assert ctx.client.put(AUTOMATION, json={"escalate_overdue": True}).status_code == 403
