from dataclasses import replace
from decimal import Decimal
from uuid import uuid4

from app.performance.ranking import Option, rank


def option(name, total="100", days=3, on_time=None, count=0, currency="USD", meets=None):
    return Option(
        service_id=uuid4(),
        carrier_name=name,
        service_name="Road",
        total=None if total is None else Decimal(total),
        currency=None if total is None else currency,
        transit_days=days,
        on_time=on_time,
        on_time_count=count,
        meets_date=meets,
    )


def names(result):
    return [o.carrier_name for o in result.ordered]


def winner(result):
    return next((o.carrier_name for o in result.ordered if o.service_id == result.suggested), None)


def test_each_priority_orders_by_its_figure_with_tie_breaks():
    options = [
        option("Slow", "90", 5, 0.95, 20),
        option("Fast", "120", 1, 0.90, 20),
        option("Twin", "90", 4, 0.95, 20),
    ]
    assert names(rank(options, "cost")) == ["Twin", "Slow", "Fast"]
    assert names(rank(options, "speed")) == ["Fast", "Twin", "Slow"]
    assert names(rank(options, "reliability")) == ["Slow", "Twin", "Fast"]
    tie = [option("B", "90", 2), option("A", "90", 2)]
    assert names(rank(tie, "speed")) == ["A", "B"]


def test_reliability_needs_enough_data_to_suggest():
    options = [option("Cheap", "50"), option("Known", "80", on_time=0.7, count=12)]
    result = rank(options, "reliability")
    assert winner(result) == "Known" and names(result) == ["Known", "Cheap"]
    nothing = rank([option("Cheap"), option("Other")], "reliability")
    assert nothing.suggested is None
    assert nothing.explanation[0] == (
        "No suggestion: no option has enough deliveries for an on-time rate."
    )


def test_other_currencies_are_listed_but_not_ranked():
    options = [
        option("Euro", "1", currency="EUR"),
        option("One", "70"),
        option("Two", "60"),
        option("Unrated", None),
    ]
    result = rank(options, "cost")
    assert names(result) == ["Two", "One", "Euro", "Unrated"] and winner(result) == "Two"
    assert "Not ranked, priced in another currency: Euro Road (EUR)." in result.explanation
    assert "No rate on file: Unrated Road." in result.explanation
    assert rank(options, "speed").suggested != options[0].service_id
    level = rank([option("U", "5"), option("E", "1", currency="EUR")], "cost")
    assert winner(level) == "E"  # one each: the currency first in the alphabet


def test_options_missing_the_arrival_date_are_not_suggested():
    options = [option("Late", "10", meets=False), option("Makes it", "20", meets=True)]
    result = rank(options, "cost")
    assert winner(result) == "Makes it"
    assert "Would miss the arrival date: Late Road." in result.explanation
    none = rank([option("Late", meets=False)], "cost")
    assert none.suggested is None
    assert none.explanation[0] == "No suggestion: no option arrives by that date."
    assert rank([option("X", None)], "cost").explanation[0] == (
        "No suggestion: no option has a rate on file."
    )
    assert rank([], "cost").explanation == [
        "No suggestion: no active carrier service handles this mode."
    ]


def test_the_explanation_names_the_trade_off_and_the_gaps():
    options = [
        option("Cheap", "694", 5, 0.80, 25),
        option("Quick", "700.50", 3, 0.88, 42),
        option("New", "900", 4),
    ]
    assert rank(options, "cost").explanation == [
        "Cheapest at USD 694.00: Cheap Road.",
        "Against the next option, Quick Road: USD 6.50 cheaper, 2 days slower, "
        "8 points less on time.",
        "Not enough data for an on-time rate: New Road.",
    ]
    assert rank(options, "speed").explanation[0] == "Fastest at 3 days: Quick Road."
    assert rank(options, "reliability").explanation[0] == (
        "Most reliable: 88% on time of 42: Quick Road."
    )
    alone = rank(options[:1], "cost")
    assert alone.explanation[1] == "It is the only option that can be suggested."


def test_the_explanation_does_not_claim_more_than_the_arrival_date_allows():
    options = [
        option("Cheap", "5", 9, meets=False),
        option("Ok", "11", 3, 0.8, 20, meets=True),
    ]
    assert (
        rank(options, "cost").explanation[0]
        == "Cheapest that arrives in time at USD 11.00: Ok Road."
    )
    assert (
        rank(options, "speed").explanation[0] == "Fastest that arrives in time at 3 days: Ok Road."
    )
    assert rank(options, "reliability").explanation[0] == (
        "Most reliable of those that arrive in time: 80% on time of 20: Ok Road."
    )
    split = [
        option("One", "10", meets=False),
        option("Two", "12", meets=False),
        option("Euro", "9", currency="EUR", meets=True),
    ]
    assert rank(split, "cost").explanation[0] == (
        "No suggestion: no option priced in USD arrives by that date. Euro Road (EUR) does, "
        "but currencies are not compared."
    )


def test_a_rate_with_nothing_to_price_is_not_a_missing_rate():
    priced_later = replace(option("Has", None), has_rate=True)
    result = rank([priced_later, option("None", None)], "cost")
    assert result.explanation == [
        "No suggestion: there is nothing to price.",
        "No rate on file: None Road.",
    ]
