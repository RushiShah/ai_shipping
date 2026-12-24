from datetime import UTC, date, datetime, timedelta
from uuid import uuid4

import pytest

from app.risk.rules import STALE_HOURS, Inputs, evaluate
from app.risk.timeline import Seen, expected

NOW = datetime(2026, 3, 2, 12, tzinfo=UTC)
TODAY = NOW.date()


def seen(code: str, hours_ago: float = 1) -> Seen:
    return Seen(uuid4(), code, NOW - timedelta(hours=hours_ago))


def inputs(**changes) -> Inputs:
    """A road shipment picked up yesterday and on the way: nothing wrong with it."""
    values = {
        "status": "in_transit",
        "mode": "road",
        "today": TODAY,
        "now": NOW,
        "planned_pickup": date(2026, 3, 1),
        "estimated_delivery": date(2026, 3, 6),
        "status_since": NOW - timedelta(hours=2),
        "transit_days": 5,
        "events": [seen("picked_up", 26), seen("departed", 2)],
        "stale_hours": 48,
        "carrier_on_time": None,
    }
    return Inputs(**values | changes)


def codes(result) -> list[str]:
    return [f.code for f in result.factors]


def test_steps_follow_the_carrier_transit_days():
    steps = expected(date(2026, 2, 27), 5, [])
    assert [(s.code, s.due) for s in steps] == [
        ("picked_up", date(2026, 2, 27)),
        ("on_the_way", date(2026, 2, 28)),
        ("halfway", date(2026, 3, 2)),
        ("delivered", date(2026, 3, 4)),
    ]


def test_short_services_have_no_halfway_step():
    assert [s.code for s in expected(date(2026, 3, 1), 2, [])] == [
        "picked_up",
        "on_the_way",
        "delivered",
    ]


def test_the_actual_pickup_date_moves_the_later_steps():
    pickup = seen("picked_up", 0)
    steps = expected(date(2026, 2, 27), 5, [pickup])
    assert steps[0].due == date(2026, 2, 27) and steps[0].met_at == pickup.at
    assert steps[-1].due == date(2026, 3, 7)


def test_a_later_event_meets_earlier_steps():
    event = seen("out_for_delivery")
    steps = expected(date(2026, 3, 1), 5, [event])
    assert [s.met_at for s in steps] == [event.at, event.at, event.at, None]


def test_no_timeline_without_transit_days_or_a_start():
    assert expected(date(2026, 3, 1), None, []) == []
    assert expected(None, 5, []) == []


def test_a_healthy_shipment_is_low_with_no_factors():
    result = evaluate(inputs())
    assert (result.level, result.score, result.confidence, result.stale) == (
        "low",
        0,
        "high",
        False,
    )
    assert result.factors == [] and result.window is None


def test_due_today_is_not_overdue():
    # halfway is due today
    result = evaluate(inputs(planned_pickup=date(2026, 2, 27), events=[seen("departed", 1)]))
    assert codes(result) == []


def test_only_the_worst_overdue_step_scores():
    result = evaluate(
        inputs(
            status="booked",
            planned_pickup=date(2026, 2, 20),
            estimated_delivery=date(2026, 3, 20),
            events=[],
        )
    )
    assert codes(result) == ["overdue_step"] and result.score == 40
    factor = result.factors[0]
    assert factor.evidence == {"step": "picked_up", "due": "2026-02-20"}
    assert factor.text == "Pickup was due 20 Feb and has not been reported (10 days overdue)"


@pytest.mark.parametrize(("hours", "stale"), [(48.02, True), (47.98, False)])
def test_quiet_longer_than_the_limit_is_stale(hours, stale):
    result = evaluate(inputs(events=[seen("departed", hours)]))
    assert result.stale is stale


def test_stale_alone_is_medium():
    last = seen("departed", 72)
    result = evaluate(inputs(planned_pickup=None, events=[last], transit_days=None))
    assert codes(result) == ["stale"]
    assert (result.score, result.level) == (30, "medium")
    assert result.factors[0].text == "No tracking update for 3 days (limit 48 hours)"
    assert result.factors[0].evidence["event_id"] == str(last.id)


def test_problem_status_and_stale_is_high():
    hold = seen("customs_hold", 50)
    result = evaluate(inputs(status="customs_hold", events=[seen("departed", 60), hold]))
    assert {"problem_status", "stale"} <= set(codes(result))
    assert result.level == "high"
    problem = next(f for f in result.factors if f.code == "problem_status")
    assert problem.evidence == {"status": "customs_hold", "event_id": str(hold.id)}


@pytest.mark.parametrize(("days", "level"), [(2, "medium"), (3, "low")])
def test_pickup_due_within_two_days_is_medium(days, level):
    result = evaluate(
        inputs(
            status="booked",
            planned_pickup=TODAY + timedelta(days=1),
            estimated_delivery=TODAY + timedelta(days=days),
            events=[],
        )
    )
    assert result.level == level and result.stale is False


def test_waiting_over_two_days_at_a_facility_scores():
    events = [seen("arrived_at_facility", 1)]
    waiting = inputs(status="at_facility", events=events, status_since=NOW - timedelta(hours=49))
    result = evaluate(waiting)
    assert codes(result) == ["long_wait"] and result.score == 20
    assert evaluate(inputs(status="at_facility", events=events)).factors == []


@pytest.mark.parametrize(("record", "points"), [((6, 9), 0), ((6, 10), 10), ((7, 10), 0)])
def test_poor_carrier_record_needs_ten_deliveries(record, points):
    assert evaluate(inputs(carrier_on_time=record)).score == points


def test_confidence_reflects_what_is_known():
    assert evaluate(inputs()).confidence == "high"
    assert evaluate(inputs(transit_days=None)).confidence == "medium"
    assert evaluate(inputs(events=[seen("departed", 72)])).confidence == "medium"
    assert evaluate(inputs(transit_days=None, events=[])).confidence == "low"


def test_window_is_estimate_plus_days_overdue():
    late = inputs(planned_pickup=date(2026, 2, 20), events=[seen("departed", 1)])
    result = evaluate(late)
    assert result.window == (date(2026, 3, 6), date(2026, 3, 13))  # halfway was due 23 Feb
    assert evaluate(inputs()).window is None
    assert evaluate(inputs(transit_days=None)).window is None


def test_missing_data_does_not_fail():
    result = evaluate(
        inputs(
            planned_pickup=None,
            estimated_delivery=None,
            status_since=None,
            transit_days=None,
            events=[],
        )
    )
    assert codes(result) == ["stale"] and result.confidence == "low"
    assert result.factors[0].text == "No tracking update has been received"


def test_future_dated_event_is_not_stale():
    assert evaluate(inputs(events=[seen("departed", -500)])).stale is False


@pytest.mark.parametrize("state", ["draft", "delivered", "lost", "cancelled", "returned"])
def test_drafts_and_finished_shipments_have_no_risk(state):
    assert evaluate(inputs(status=state)) is None


def test_the_default_stale_limits():
    assert STALE_HOURS == {"parcel": 24, "road": 48, "air": 24, "ocean": 120}


def test_an_exception_before_pickup_is_not_stale():
    before = inputs(
        status="exception", events=[seen("pickup_scheduled", 100), seen("exception", 90)]
    )
    assert evaluate(before).stale is False
    after = inputs(status="exception", events=[seen("picked_up", 100), seen("exception", 90)])
    assert evaluate(after).stale is True


def test_a_window_that_has_already_passed_is_not_offered():
    old = inputs(
        planned_pickup=date(2026, 2, 1),
        estimated_delivery=date(2026, 2, 10),
        events=[seen("departed", 1)],
    )
    assert evaluate(old).window == (TODAY, date(2026, 3, 8))  # 26 days after the estimate
    older = inputs(
        planned_pickup=date(2026, 2, 26),
        estimated_delivery=date(2026, 2, 10),
        events=[seen("departed", 1)],
    )
    assert evaluate(older).window is None  # one day overdue: 10-11 Feb is long gone
