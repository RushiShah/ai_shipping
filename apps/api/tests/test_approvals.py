from datetime import UTC, date, datetime, timedelta

from sqlalchemy import select

from app.db import SessionLocal, set_context
from app.operations.models import ActionRequest
from tests.helpers import API, code
from tests.invoice_helpers import test_carrier
from tests.operations_helpers import ACTIONS, be, decide, ok, open_case, request

TOMORROW = (date.today() + timedelta(days=1)).isoformat()


def booked(ctx, **extra) -> dict:
    return ctx.create(reference="SHP-1", planned_pickup=date.today().isoformat(), **extra)


def pickup_change(ctx, shipment) -> dict:
    args = {"new_date": TOMORROW}
    return ok(request(ctx, "request_pickup_change", shipment["id"], args), 201)


def test_nothing_changes_until_someone_else_approves(ctx):
    shipment = booked(ctx)
    be(ctx, "operator")
    action = pickup_change(ctx, shipment)
    assert action["status"] == "pending" and TOMORROW in " ".join(action["preview"])
    assert ctx.get(shipment)["planned_pickup"] == date.today().isoformat()
    assert decide(ctx, action).status_code == 403  # an operator cannot approve
    be(ctx, "admin")
    done = ok(decide(ctx, action))
    assert done["status"] == "executed" and done["result"]["simulated"] is True
    assert ctx.get(shipment)["planned_pickup"] == TOMORROW
    assert done["requested_by"] and done["decided_by"] and done["executed_at"]
    again = decide(ctx, done)
    assert code(again) == "not_pending"
    logs = ctx.client.get(f"{API}/audit-logs").json()["items"]
    assert {"request_action", "approve_action"} <= {row["action"] for row in logs}


def test_the_requester_cannot_approve(ctx):
    action = pickup_change(ctx, booked(ctx))
    assert code(decide(ctx, action)) == "same_person"


def test_reject_and_cancel_change_nothing(ctx):
    shipment = booked(ctx)
    be(ctx, "operator")
    rejected = pickup_change(ctx, shipment)
    be(ctx, "admin")
    assert ok(decide(ctx, rejected, "reject", "no"))["status"] == "rejected"
    be(ctx, "operator")
    other = pickup_change(ctx, shipment)
    assert ok(ctx.client.post(f"{ACTIONS}/{other['id']}/cancel"))["status"] == "cancelled"
    assert ctx.get(shipment)["planned_pickup"] == date.today().isoformat()


def test_one_pending_request_per_action_and_subject(ctx):
    shipment = booked(ctx)
    pickup_change(ctx, shipment)
    again = request(ctx, "request_pickup_change", shipment["id"], {"new_date": TOMORROW})
    assert code(again) == "already_requested"


def test_dry_run_stores_nothing(ctx):
    shipment = booked(ctx)
    body = {"new_date": TOMORROW}
    found = ok(request(ctx, "request_pickup_change", shipment["id"], body, dry_run=True))
    assert found["dry_run"] is True and found["preview"]
    assert ok(ctx.client.get(ACTIONS))["items"] == []


def test_a_change_since_the_request_stops_execution(ctx):
    shipment = booked(ctx)
    be(ctx, "operator")
    action = pickup_change(ctx, shipment)
    be(ctx, "admin")
    ok(
        ctx.client.patch(
            f"{API}/shipments/{shipment['id']}", json={"version": 1, "origin_city": "Mumbai"}
        )
    )
    done = ok(decide(ctx, action))
    assert done["status"] == "failed" and "changed" in done["error"]
    assert ctx.get(shipment)["planned_pickup"] == date.today().isoformat()


def test_the_requester_must_still_be_allowed_at_execution(ctx):
    shipment = booked(ctx)
    be(ctx, "operator")
    action = pickup_change(ctx, shipment)
    be(ctx, "admin")
    members = ctx.client.get(f"{API}/users").json()["items"]
    member = next(m for m in members if m["email"] == "operator@example.com")
    ok(ctx.client.patch(f"{API}/users/{member['membership_id']}", json={"is_active": False}))
    done = ok(decide(ctx, action))
    assert done["status"] == "failed"


def test_an_old_request_expires(ctx):
    shipment = booked(ctx)
    be(ctx, "operator")
    action = pickup_change(ctx, shipment)
    with SessionLocal() as db:
        set_context(db, org_id=ctx.org.id)
        db.scalar(select(ActionRequest)).expires_at = datetime.now(UTC) - timedelta(minutes=1)
        db.commit()
    be(ctx, "admin")
    assert ok(ctx.client.get(ACTIONS))["items"][0]["status"] == "expired"
    assert code(decide(ctx, action)) == "not_pending"


def test_reassigning_a_carrier(ctx):
    carrier, service = test_carrier(ctx)
    shipment = booked(ctx)
    be(ctx, "operator")
    action = ok(
        request(ctx, "reassign_carrier", shipment["id"], {"carrier_service_id": service["id"]}),
        201,
    )
    assert carrier["name"] in " ".join(action["preview"])
    be(ctx, "admin")
    assert ok(decide(ctx, action))["status"] == "executed"
    assert ctx.get(shipment)["carrier_service_id"] == service["id"]


def test_a_shipment_already_collected_cannot_be_reassigned(ctx):
    _, service = test_carrier(ctx)
    shipment = booked(ctx)
    ctx.move(shipment, "ready_for_dispatch", "booked", "pickup_scheduled", "picked_up")
    refused = request(
        ctx, "reassign_carrier", shipment["id"], {"carrier_service_id": service["id"]}
    )
    assert code(refused) == "not_possible"


def test_customer_message_support_case_and_escalation_are_simulated(ctx):
    carrier, service = test_carrier(ctx)
    shipment = booked(ctx, carrier_id=carrier["id"], carrier_service_id=service["id"])
    case = open_case(ctx, shipment_id=shipment["id"])
    be(ctx, "operator")
    wanted = [
        ok(request(ctx, "notify_customer", shipment["id"], {"message": "Running late"}), 201),
        ok(request(ctx, "carrier_support_case", shipment["id"], {"summary": "Where is it"}), 201),
        ok(request(ctx, "escalate_exception", case["id"], {"severity": "critical"}), 201),
    ]
    be(ctx, "admin")
    done = [ok(decide(ctx, a)) for a in wanted]
    assert [a["status"] for a in done] == ["executed"] * 3
    assert all(a["result"]["simulated"] for a in done)
    found = ok(ctx.client.get(f"{API}/exceptions/{case['id']}"))
    assert (found["severity"], found["status"]) == ("critical", "escalated")


def test_bad_arguments_and_unknown_actions_are_refused(ctx):
    shipment = booked(ctx)
    assert request(ctx, "delete_everything", shipment["id"]).status_code == 422
    assert request(ctx, "request_pickup_change", shipment["id"], {}).status_code == 422
    past = {"new_date": "2000-01-01"}
    assert code(request(ctx, "request_pickup_change", shipment["id"], past)) == "not_possible"


def test_the_list_of_actions_says_what_the_caller_may_do(ctx):
    action = pickup_change(ctx, booked(ctx))
    be(ctx, "operator")
    [mine] = ok(ctx.client.get(ACTIONS))["items"]
    assert mine["id"] == action["id"] and mine["can_decide"] is False
    be(ctx, "ops_manager")
    [seen] = ok(ctx.client.get(ACTIONS))["items"]
    assert seen["can_decide"] is True
