"""The smaller problems left open by the branch review."""

import time
from concurrent.futures import ThreadPoolExecutor
from uuid import UUID

import pytest
from pydantic import ValidationError
from sqlalchemy import select

from app.assistant import service as assistant
from app.assistant.planner import RulePlanner
from app.config import Settings, settings
from app.db import SessionLocal, set_context
from app.operations import detection
from app.operations.models import ActionRequest
from app.shipments.models import Shipment
from tests.helpers import API, code
from tests.operations_helpers import ACTIONS, CASES, be, decide, ok, request
from tests.test_document_sets import link, pair

ASK = f"{API}/assistant/ask"
CHECKS = f"{API}/compliance/shipments"


def _session(ctx):
    db = SessionLocal()
    set_context(db, org_id=ctx.org.id)
    return db


# Compliance


def test_a_review_is_refused_when_the_findings_are_not_the_ones_seen(ctx):
    shipment = ctx.create()
    url = f"{CHECKS}/{shipment['id']}"
    seen = ok(ctx.client.get(url))["findings_id"]
    body = {"status": "needs_attention", "version": 1, "findings_id": "something-else"}
    assert code(ctx.client.post(f"{url}/review", json=body)) == "findings_changed"
    ok(ctx.client.post(f"{url}/review", json={**body, "findings_id": seen}))


# Cases


def test_a_dismissed_document_mismatch_stays_dismissed(ctx):
    set_id, _, _ = pair(ctx, "differences")
    ok(link(ctx, set_id, ctx.create(destination_city="Sharjah")))
    assert ok(ctx.client.post(f"{CASES}/detect"))["opened"] == 1
    [found] = ok(ctx.client.get(CASES))["items"]
    body = {"version": 1, "status": "dismissed", "resolution": "Known, the paper is right"}
    ok(ctx.client.patch(f"{CASES}/{found['id']}", json=body))
    assert ok(ctx.client.post(f"{CASES}/detect"))["opened"] == 0


def test_two_detections_at_once_open_one_case(ctx):
    ctx.move(
        ctx.create(),
        "ready_for_dispatch",
        "booked",
        "pickup_scheduled",
        "picked_up",
        "in_transit",
        "customs_hold",
    )

    def other() -> int:
        with _session(ctx) as db:
            opened = detection.detect(db, ctx.org.id)
            db.commit()
            return opened

    with _session(ctx) as first, ThreadPoolExecutor(1) as pool:
        assert detection.detect(first, ctx.org.id) == 1
        second = pool.submit(other)
        time.sleep(0.5)  # it must be waiting on the first, not already finished
        first.commit()
        assert second.result(timeout=10) == 0


def test_a_repeated_request_does_not_deadlock_with_the_approval(ctx):
    shipment = ctx.create()
    be(ctx, "ops_manager")
    args = {"message": "Running late"}
    action = ok(request(ctx, "notify_customer", shipment["id"], args), 201)

    with _session(ctx) as deciding, ThreadPoolExecutor(1) as pool:
        # What an approval has done by the time it turns to the shipment.
        row = deciding.scalar(
            select(ActionRequest).where(ActionRequest.id == UUID(action["id"])).with_for_update()
        )
        row.decision_note = "approving"
        deciding.flush()
        again = pool.submit(request, ctx, "notify_customer", shipment["id"], args)
        time.sleep(1)
        deciding.scalar(
            select(Shipment).where(Shipment.id == UUID(shipment["id"])).with_for_update()
        )
        deciding.commit()
        response = again.result(timeout=10)
    assert response.status_code == 409 and code(response) == "already_requested"
    be(ctx, "admin")
    assert ok(decide(ctx, action))["status"] == "executed"
    assert ok(ctx.client.get(ACTIONS))["total"] == 1


# Assistant


def test_deleting_conversations_does_not_reset_the_question_limit(ctx, monkeypatch):
    monkeypatch.setattr(settings, "assistant_questions_per_minute", 2)
    for _ in range(2):
        asked = ok(ctx.client.post(ASK, json={"question": "weekly report"}))
        url = f"{API}/assistant/conversations/{asked['conversation_id']}"
        assert ctx.client.delete(url).status_code == 204
    assert code(ctx.client.post(ASK, json={"question": "weekly report"})) == "too_many_questions"


def test_questions_asked_at_once_count_against_the_limit(ctx, monkeypatch):
    class Slow(RulePlanner):
        def plan(self, question, focus):
            time.sleep(0.5)
            return super().plan(question, focus)

    monkeypatch.setattr(assistant, "planner", Slow())
    monkeypatch.setattr(settings, "assistant_questions_per_minute", 1)
    with ThreadPoolExecutor(3) as pool:
        send = lambda _: ctx.client.post(ASK, json={"question": "weekly report"})  # noqa: E731
        codes = sorted(r.status_code for r in pool.map(send, range(3)))
    assert codes == [200, 429, 429]


@pytest.mark.parametrize(
    "question",
    ["Cost per kg in Q4?", "What did COVID19 or COVID-19 change?", "Totals for FY2026 and H1"],
)
def test_ordinary_words_with_numbers_are_not_shipment_references(question):
    calls = RulePlanner().plan(question, None)
    assert not any("reference" in call.args for call in calls)


@pytest.mark.parametrize("reference", ["SHP-1", "NW-00012", "NTC000000001", "AWB1234"])
def test_references_are_still_recognised(reference):
    [call] = RulePlanner().plan(f"Why is {reference} late?", None)
    assert call.args == {"reference": reference}


def test_the_weekly_summary_covers_older_shipments_and_every_currency(ctx):
    old = ctx.create(reference="OLD-1")
    ctx.move(
        old,
        "ready_for_dispatch",
        "booked",
        "pickup_scheduled",
        "picked_up",
        "in_transit",
        "out_for_delivery",
        "delivered",
    )
    with _session(ctx) as db:
        row = db.get(Shipment, UUID(old["id"]))
        row.created_at = row.created_at.replace(year=row.created_at.year - 1)
        db.commit()
    for currency in ("INR", "USD", "EUR", "GBP"):
        shipment = ctx.create(reference=f"SHP-{currency}")
        costs = [{"kind": "actual", "amount": "10.00", "currency": currency}]
        url = f"{API}/shipments/{shipment['id']}/costs"
        ok(ctx.client.put(url, json={"version": 1, "costs": costs}))
    reply = ok(ctx.client.post(ASK, json={"question": "weekly report"}))
    [section] = reply["message"]["answer"]["sections"]
    said = "\n".join(s["text"] for s in section["statements"])
    assert "1 delivered in the last 7 days" in said
    assert "5 shipments on record" in said
    assert all(currency in said for currency in ("INR", "USD", "EUR", "GBP"))


# Configuration


@pytest.mark.parametrize(
    "url",
    [
        "postgresql+psycopg://logistics_app:SeCrEt-1@db/logistics",  # too short
        "not a url SeCrEt-1",
    ],
)
def test_a_refused_configuration_does_not_repeat_the_secrets(url):
    with pytest.raises((ValidationError, ValueError)) as refused:
        Settings(env="production", database_url=url, anthropic_api_key="sk-SeCrEt-2")
    assert "SeCrEt" not in str(refused.value)
