"""The model-backed planner, with a stand-in for the API: no key and no network."""

from types import SimpleNamespace

import anthropic
import httpx2
import pytest

from app.assistant import llm_planner, service
from app.assistant.planner import Call
from tests.helpers import API
from tests.operations_helpers import ok


def _use(name: str, **args):
    return SimpleNamespace(type="tool_use", name=name, input=args)


class Fake:
    def __init__(self, *blocks, stop_reason="tool_use", error=None):
        self.blocks, self.stop_reason, self.error = list(blocks), stop_reason, error
        self.requests: list[dict] = []
        self.beta = SimpleNamespace(messages=self)

    def create(self, **request):
        self.requests.append(request)
        if self.error:
            raise self.error
        return SimpleNamespace(content=self.blocks, stop_reason=self.stop_reason)


def _planner(fake: Fake) -> llm_planner.ClaudePlanner:
    return llm_planner.ClaudePlanner(fake, "claude-opus-5-6")


def test_it_returns_the_tool_calls_and_sends_only_the_question():
    fake = Fake(_use("shipment_status", reference="SHP-1"), _use("delay_risk"))
    calls = _planner(fake).plan("Where is it?", "SHP-1")
    assert calls == [Call("shipment_status", {"reference": "SHP-1"}), Call("delay_risk", {})]
    sent = fake.requests[0]
    assert sent["model"] == "claude-opus-5-6" and sent["tool_choice"] == {"type": "auto"}
    assert all(t["strict"] and t["input_schema"]["type"] == "object" for t in sent["tools"])
    assert "Where is it?" in sent["messages"][0]["content"]
    assert "SHP-1" in sent["messages"][0]["content"]


def test_unknown_tools_and_bad_arguments_are_dropped():
    fake = Fake(
        _use("delete_everything"),
        _use("operations_summary", days=9999),
        _use("shipment_status"),
        _use("delay_risk"),
    )
    assert _planner(fake).plan("?", None) == [Call("delay_risk", {})]


@pytest.mark.parametrize("reason", ["refusal", "max_tokens", "schema_enforcement_failed"])
def test_a_turn_that_did_not_finish_runs_nothing(reason):
    with pytest.raises(llm_planner.PlanUnavailable):
        _planner(Fake(_use("delay_risk"), stop_reason=reason)).plan("?", None)


def test_an_api_failure_is_reported_as_unavailable():
    error = anthropic.APIConnectionError(request=httpx2.Request("POST", "https://example.test"))
    with pytest.raises(llm_planner.PlanUnavailable):
        _planner(Fake(error=error)).plan("?", None)


def test_the_assistant_falls_back_to_the_rules(ctx, monkeypatch):
    error = anthropic.APIConnectionError(request=httpx2.Request("POST", "https://example.test"))
    monkeypatch.setattr(service, "planner", _planner(Fake(error=error)))
    reply = ok(ctx.client.post(f"{API}/assistant/ask", json={"question": "delayed shipments"}))
    answer = reply["message"]["answer"]
    assert answer["sections"][0]["tool"] == "shipment_search"
    assert "rules" in answer["limitations"][0] and "unavailable" in answer["limitations"][0]
