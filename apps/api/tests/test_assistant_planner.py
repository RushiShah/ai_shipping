import pytest

from app.assistant.planner import RulePlanner


def plan(question: str, focus: str | None = None) -> list[tuple[str, dict]]:
    return [(call.tool, call.args) for call in RulePlanner().plan(question, focus)]


@pytest.mark.parametrize(
    ("question", "tools"),
    [
        ("Show shipments likely to be delayed this week.", ["delay_risk"]),
        ("Why has shipment SHP-1024 not moved?", ["shipment_status"]),
        ("Compare carrier performance for Mumbai to New York.", ["carrier_performance"]),
        ("Find freight invoices with unexpected charges.", ["invoice_findings"]),
        ("Which routes have the highest shipping cost per kilogram?", ["route_costs"]),
        ("Find a lower-cost carrier for SHP-1024", ["shipment_status", "carrier_compare"]),
        ("Prepare a weekly logistics performance report.", ["operations_summary"]),
        ("Which documents are missing something?", ["document_problems"]),
        ("Show delayed shipments", ["shipment_search"]),
        ("What is the meaning of life?", []),
    ],
)
def test_the_requirement_examples_choose_tools(question, tools):
    assert [name for name, _ in plan(question)] == tools


def test_places_and_references_are_read_from_the_question():
    [(_, args)] = plan("Compare carrier performance for Mumbai to New York.")
    assert args == {"origin": "Mumbai", "destination": "New York"}
    [(_, args)] = plan("delayed shipments from India to UAE")
    assert args == {"flag": "delayed", "origin": "India", "destination": "UAE"}
    [(_, args)] = plan("where is nw-00012?")
    assert args == {"reference": "nw-00012"}


def test_a_follow_up_uses_the_shipment_already_being_discussed():
    assert plan("why has it not moved?", "SHP-1") == [("shipment_status", {"reference": "SHP-1"})]
    assert plan("why has it not moved?") == []
    assert [n for n, _ in plan("is there a cheaper carrier for it?", "SHP-1")] == [
        "shipment_status",
        "carrier_compare",
    ]


def test_one_question_never_plans_more_than_six_calls():
    refs = " ".join(f"SHP-{n}" for n in range(20))
    assert len(plan(f"status of {refs}")) == 6
