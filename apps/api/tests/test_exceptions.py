from datetime import date, timedelta

from sqlalchemy import select

from app.db import SessionLocal, set_context
from app.operations import detection
from app.operations.models import ShipmentException
from tests import factories
from tests.helpers import API, code, login
from tests.operations_helpers import CASES, be, ok, open_case


def test_open_assign_comment_and_resolve_with_history(ctx):
    shipment = ctx.create(reference="SHP-1")
    case = open_case(ctx, shipment_id=shipment["id"], severity="high")
    assert case["status"] == "open" and case["shipment"]["reference"] == "SHP-1"
    assert case["due_at"] and case["source"] == "manual"

    me = ctx.client.get(f"{API}/auth/me").json()["user"]["id"]
    case = ok(
        ctx.client.patch(
            f"{CASES}/{case['id']}",
            json={"version": case["version"], "owner_id": me, "status": "in_progress"},
        )
    )
    case = ok(ctx.client.post(f"{CASES}/{case['id']}/comments", json={"text": "Called them"}), 201)
    stale = ctx.client.patch(f"{CASES}/{case['id']}", json={"version": 1, "status": "open"})
    assert code(stale) == "version_conflict"
    without = ctx.client.patch(
        f"{CASES}/{case['id']}", json={"version": case["version"], "status": "resolved"}
    )
    assert code(without) == "resolution_required"
    case = ok(
        ctx.client.patch(
            f"{CASES}/{case['id']}",
            json={"version": case["version"], "status": "resolved", "resolution": "Fixed it"},
        )
    )
    assert case["resolved_at"] and case["hours_to_resolve"] is not None
    kinds = [e["kind"] for e in case["history"]]
    assert kinds == ["created", "owner", "status", "comment", "status"]
    assert all(e["by"] for e in case["history"])
    listed = ok(ctx.client.get(CASES, params={"status": "resolved"}))
    assert [c["id"] for c in listed["items"]] == [case["id"]]


def test_an_owner_must_belong_to_the_organization(ctx):
    case = open_case(ctx)
    other = factories.make_org("Org B")
    stranger = factories.make_user(other, "org_admin", email="s@example.com")
    body = {"version": case["version"], "owner_id": str(stranger.id)}
    assert ctx.client.patch(f"{CASES}/{case['id']}", json=body).status_code == 404


def test_detection_opens_one_case_per_problem(ctx):
    late = (date.today() - timedelta(days=3)).isoformat()
    ctx.create(reference="LATE", estimated_delivery=late)
    ctx.create(reference="FINE")
    assert ok(ctx.client.post(f"{CASES}/detect"))["opened"] == 1
    assert ok(ctx.client.post(f"{CASES}/detect"))["opened"] == 0
    [found] = ok(ctx.client.get(CASES))["items"]
    assert (found["category"], found["source"]) == ("delivery_delay", "detection")
    # resolved a moment ago: not reopened straight away
    version = ok(ctx.client.get(f"{CASES}/{found['id']}"))["version"]
    body = {"version": version, "status": "dismissed", "resolution": "known"}
    ok(ctx.client.patch(f"{CASES}/{found['id']}", json=body))
    assert ok(ctx.client.post(f"{CASES}/detect"))["opened"] == 0


def test_the_worker_can_run_detection(ctx):
    late = (date.today() - timedelta(days=3)).isoformat()
    ctx.create(reference="LATE", estimated_delivery=late)
    from app.documents.worker import WorkerSession

    with WorkerSession() as db:
        set_context(db, org_id=ctx.org.id)
        assert detection.detect(db, ctx.org.id) == 1
        db.commit()
    with SessionLocal() as db:
        set_context(db, org_id=ctx.org.id)
        assert len(db.scalars(select(ShipmentException)).all()) == 1


def test_cases_keep_to_projects_and_organizations(ctx):
    other = ctx.client.post(f"{API}/projects", json={"name": "Other"}).json()
    mine = ctx.create(reference="A")
    theirs = ctx.create(reference="B", project_id=other["id"])
    open_case(ctx, shipment_id=mine["id"], title="mine")
    hidden = open_case(ctx, shipment_id=theirs["id"], title="theirs")
    open_case(ctx, title="organization wide")
    email = "scoped@example.com"
    factories.make_user(ctx.org, "operator", email=email)
    members = ctx.client.get(f"{API}/users").json()["items"]
    member = next(m for m in members if m["email"] == email)
    body = {"all_projects": False, "project_ids": [ctx.project]}
    ok(ctx.client.patch(f"{API}/users/{member['membership_id']}", json=body))
    ctx.client.cookies.clear()
    login(ctx.client, email)
    assert [c["title"] for c in ok(ctx.client.get(CASES))["items"]] == ["mine"]
    assert ctx.client.get(f"{CASES}/{hidden['id']}").status_code == 404
    refused = ctx.client.post(
        CASES, json={"category": "other", "title": "x", "shipment_id": theirs["id"]}
    )
    assert refused.status_code == 404

    foreign = factories.make_org("Org B")
    factories.make_user(foreign, "org_admin", email="b@example.com")
    ctx.client.cookies.clear()
    login(ctx.client, "b@example.com")
    assert ok(ctx.client.get(CASES))["items"] == []
    assert ctx.client.get(f"{CASES}/{hidden['id']}").status_code == 404


def test_viewers_read_but_do_not_change(ctx):
    case = open_case(ctx)
    be(ctx, "viewer")
    assert ctx.client.get(f"{CASES}/{case['id']}").status_code == 200
    assert ctx.client.post(f"{CASES}/{case['id']}/comments", json={"text": "x"}).status_code == 403


def test_investigation_gives_evidence_and_recommended_actions(ctx):
    late = (date.today() - timedelta(days=3)).isoformat()
    ctx.create(reference="LATE", estimated_delivery=late)
    ok(ctx.client.post(f"{CASES}/detect"))
    [found] = ok(ctx.client.get(CASES))["items"]
    report = ok(ctx.client.get(f"{CASES}/{found['id']}/investigation"))
    assert any("LATE" in s["text"] for s in report["evidence"])
    actions = {r["action"] for r in report["recommendations"]}
    assert {"notify_customer", "escalate_exception"} <= actions
    assert all(r["reason"] for r in report["recommendations"])
