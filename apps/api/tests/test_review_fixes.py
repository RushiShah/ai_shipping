"""One test for each problem the branch review found."""

from sqlalchemy import select

from app import ratelimit
from app.assistant import llm_planner
from app.config import settings
from app.db import SessionLocal, set_context
from app.identity.models import Role, RolePermission
from app.reports import builders
from tests import factories
from tests.helpers import API, code, login
from tests.operations_helpers import ACTIONS, CASES, ok, open_case, request

ASK = f"{API}/assistant/ask"


def test_saved_answers_hide_invoice_cases_once_invoice_access_is_gone(ctx):
    open_case(ctx)
    factories.make_custom_role_user(
        ctx.org, "f@example.com", {"assistant:use", "exceptions:view", "invoices:view"}
    )
    ctx.client.cookies.clear()
    login(ctx.client, "f@example.com")
    reply = ok(ctx.client.post(ASK, json={"question": "unresolved exceptions"}))
    with SessionLocal() as db:
        set_context(db, org_id=ctx.org.id)
        role = db.scalar(select(Role).where(Role.name == "Custom f@example.com"))
        db.delete(
            db.scalar(
                select(RolePermission).where(
                    RolePermission.role_id == role.id,
                    RolePermission.permission == "invoices:view",
                )
            )
        )
        db.commit()
    found = ok(ctx.client.get(f"{API}/assistant/conversations/{reply['conversation_id']}"))
    text = found["messages"][-1]["answer"]["sections"][0]["statements"][0]["text"]
    assert "no longer available" in text


def test_cases_and_requests_follow_a_shipment_to_its_new_project(ctx):
    other = str(factories.add_project(ctx.org, "Other"))
    shipment = ctx.create()
    case = open_case(ctx, shipment_id=shipment["id"])
    ok(request(ctx, "notify_customer", shipment["id"], {"message": "Hello"}), 201)
    ok(request(ctx, "escalate_exception", case["id"]), 201)
    for email, project in (("old@example.com", ctx.project), ("new@example.com", other)):
        factories.make_user(ctx.org, "ops_manager", email=email)
        factories.limit_to_projects(ctx.org, email, [project])
    moved = {"version": 1, "project_id": other}
    ok(ctx.client.patch(f"{API}/shipments/{shipment['id']}", json=moved))
    for email, expected in (("old@example.com", 0), ("new@example.com", 1)):
        ctx.client.cookies.clear()
        login(ctx.client, email)
        assert ok(ctx.client.get(CASES))["total"] == expected
        assert ok(ctx.client.get(ACTIONS))["total"] == expected * 2


def test_escalating_never_lowers_the_severity(ctx):
    case = open_case(ctx, severity="critical")
    lower = request(ctx, "escalate_exception", case["id"], {"severity": "high"})
    assert code(lower) == "not_possible"
    preview = ok(request(ctx, "escalate_exception", case["id"], dry_run=True))
    assert "critical" in preview["preview"][0]


def test_a_cut_report_says_so_in_the_summary_and_the_file(ctx, monkeypatch):
    ctx.create(reference="SHP-1")
    ctx.create(reference="SHP-2")
    monkeypatch.setattr(builders, "MAX_ROWS", 1)
    report = ok(ctx.client.get(f"{API}/reports/shipments"))
    assert report["truncated"] and "first 1 rows" in report["summary"][0]
    csv = ctx.client.get(f"{API}/reports/shipments/file").content.decode("utf-8-sig")
    assert "first 1 rows" in csv


def test_a_pdf_says_when_it_cannot_show_some_text(ctx):
    ctx.create(origin_city="पुणे")
    pdf = ctx.client.get(f"{API}/reports/shipments/file", params={"format": "pdf"})
    assert pdf.status_code == 200 and b"cannot-show" in pdf.content


def test_made_up_cookies_do_not_escape_the_address_ceiling(client, monkeypatch):
    monkeypatch.setattr(settings, "requests_per_minute", 2)
    ratelimit.reset()
    statuses = []
    for i in range(14):
        client.cookies.set("session", f"made-up-{i}")
        statuses.append(client.get(f"{API}/auth/me").status_code)
    assert statuses.count(429) == 4
    ratelimit.reset()


def test_a_trusted_header_separates_visitors_behind_the_proxy(client, monkeypatch):
    monkeypatch.setattr(settings, "requests_per_minute", 2)
    monkeypatch.setattr(settings, "client_ip_header", "X-Client-IP")
    ratelimit.reset()
    for address in ("203.0.113.1", "203.0.113.2"):
        headers = {"X-Client-IP": address}
        statuses = [client.get(f"{API}/auth/me", headers=headers).status_code for _ in range(3)]
        assert statuses == [401, 401, 429]
    ratelimit.reset()


def test_a_due_date_without_a_time_zone_is_refused(ctx):
    case = open_case(ctx)
    response = ctx.client.patch(
        f"{CASES}/{case['id']}", json={"version": 1, "due_at": "2030-01-01T10:00:00"}
    )
    assert response.status_code == 422


def test_reopening_a_case_that_has_a_newer_copy_is_refused(ctx):
    shipment = ctx.create()
    ctx.move(shipment, "ready_for_dispatch", "booked", "pickup_scheduled", "exception")
    ok(ctx.client.post(f"{CASES}/detect", json={}))
    case = ok(ctx.client.get(CASES))["items"][0]
    closed = ok(
        ctx.client.patch(
            f"{CASES}/{case['id']}",
            json={"version": 1, "status": "resolved", "resolution": "Done"},
        )
    )
    with SessionLocal() as db:  # past the quiet week, so detection opens it again
        set_context(db, org_id=ctx.org.id)
        from datetime import UTC, datetime, timedelta

        from app.operations.models import ShipmentException

        db.get_one(ShipmentException, closed["id"]).resolved_at = datetime.now(UTC) - timedelta(30)
        db.commit()
    ok(ctx.client.post(f"{CASES}/detect", json={}))
    again = ctx.client.patch(
        f"{CASES}/{case['id']}", json={"version": closed["version"], "status": "open"}
    )
    assert code(again) == "already_open"


def test_asking_in_an_old_conversation_still_answers(ctx):
    first = ok(ctx.client.post(ASK, json={"question": "delayed shipments"}))
    with SessionLocal() as db:
        set_context(db, org_id=ctx.org.id)
        from datetime import UTC, datetime, timedelta

        from app.assistant.models import Conversation

        db.get_one(Conversation, first["conversation_id"]).updated_at = datetime.now(
            UTC
        ) - timedelta(days=200)
        db.commit()
    ok(
        ctx.client.post(
            ASK,
            json={"question": "delayed shipments", "conversation_id": first["conversation_id"]},
        )
    )


def test_a_planner_without_credentials_is_unavailable_not_broken():
    class NoKey:
        def __getattr__(self, name):
            return self

        def create(self, **request):
            raise TypeError("Could not resolve authentication method")

    planner = llm_planner.ClaudePlanner(NoKey(), "claude-opus-5-6")
    try:
        planner.plan("?", None)
    except llm_planner.PlanUnavailable:
        return
    raise AssertionError("expected PlanUnavailable")
