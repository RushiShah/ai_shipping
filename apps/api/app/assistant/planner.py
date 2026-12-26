"""Chooses which tools answer a question. It only ever returns a list of tool calls.

The rule planner needs no key. It reads the question and nothing from the records, so text
stored in a shipment or a document can never steer it.
"""

import re
from dataclasses import dataclass, field
from typing import Any, Protocol

MAX_CALLS = 6


@dataclass(frozen=True)
class Call:
    tool: str
    args: dict[str, Any] = field(default_factory=dict)


class Planner(Protocol):
    name: str

    def plan(self, question: str, focus: str | None) -> list[Call]:
        """`focus`: the shipment the conversation was last about."""
        ...


# A shipment reference or tracking number: letters then digits, such as NW-00012 or NTC000000001.
_REFERENCE = re.compile(r"\b(?:[A-Za-z]{1,8}-){0,3}[A-Za-z]{1,8}-?\d[\w-]*\b")
# Ordinary words that look like references: quarters, halves, years, standards.
_NOT_A_REFERENCE = re.compile(r"(?:covid|fy|iso)-?\d+|[qh]-?[1-4]", re.IGNORECASE)


def _is_reference(word: str) -> bool:
    """A hyphen before a number, or a number of three digits or more."""
    return bool(re.search(r"-\d|\d{3}", word)) and not _NOT_A_REFERENCE.fullmatch(word)


_PRONOUN = re.compile(r"\b(it|its|that shipment|this shipment|the shipment)\b")
_STOP = r"(?=$|[.?!,]| this | last | by | for | in the | with )"
_FROM_TO = re.compile(rf"\bfrom ([A-Za-z][A-Za-z .'-]*?) to ([A-Za-z][A-Za-z .'-]*?){_STOP}")
_FOR_TO = re.compile(rf"\bfor ([A-Z][A-Za-z .'-]*?) to ([A-Za-z][A-Za-z .'-]*?){_STOP}")

_CARRIER_CHOICE = r"compare|cheaper|lower[- ]cost|alternative|carrier|switch"
_FLAGS = (
    ("at_risk", r"at[- ]risk"),
    ("pending_pickup", r"pending pickup|awaiting pickup|not (?:yet )?picked up"),
    ("in_transit", r"in[- ]transit|on the way"),
    ("stale", r"stale|no (?:tracking )?(?:movement|update)|stuck|not moving"),
    ("exception", r"exception|customs hold|on hold|failed delivery"),
    ("delayed", r"delayed|overdue|\blate\b"),
)


def _places(question: str) -> dict[str, str]:
    found = _FROM_TO.search(question) or _FOR_TO.search(question)
    if not found:
        return {}
    return {"origin": found.group(1).strip(), "destination": found.group(2).strip()}


class RulePlanner:
    name = "rules-v1 (simulated language model)"

    def plan(self, question: str, focus: str | None) -> list[Call]:
        text = " ".join(question.split())
        low = text.lower()

        def says(pattern: str) -> bool:
            return re.search(pattern, low) is not None

        references = [w for w in dict.fromkeys(_REFERENCE.findall(text)) if _is_reference(w)]
        if not references and focus and _PRONOUN.search(low):
            references = [focus]
        calls: list[Call] = []
        if references:
            for reference in references:
                args = {"reference": reference}
                if says(r"invoice|charge|billed"):
                    calls.append(Call("invoice_findings", args))
                    continue
                calls.append(Call("shipment_status", args))
                if says(_CARRIER_CHOICE):
                    calls.append(Call("carrier_compare", args))
            return calls[:MAX_CALLS]

        places = _places(text)
        if says(r"\bhow (?:do|should|to)\b|procedure|policy|guideline|what should (?:i|we) do"):
            return [Call("find_procedures", {"question": text[:1000]})]
        if says(r"\bexceptions?\b|\bopen cases\b"):
            return [Call("open_exceptions")]
        if says(r"weekly|report|summar|overview|operations|needs? (?:my )?attention"):
            calls.append(Call("operations_summary", {"days": 7} if says(r"week") else {}))
        if says(r"invoice|discrepan|billing|overcharg|unexpected charge"):
            calls.append(Call("invoice_findings"))
        if says(r"cost per|per (?:kg|kilo)|highest.*cost|expensive route|cost.*route"):
            calls.append(Call("route_costs"))
        if says(r"document|paperwork|packing list"):
            calls.append(Call("document_problems"))
        if says(r"likely to|\brisk|will be (?:late|delayed)|might be (?:late|delayed)"):
            calls.append(Call("delay_risk"))
        elif says(r"carrier|on[- ]time|perform") and not calls:
            calls.append(Call("carrier_performance", places))
        elif not calls:
            flag = next((name for name, pattern in _FLAGS if says(pattern)), None)
            if flag:
                calls.append(Call("shipment_search", {"flag": flag, **places}))
            elif places or says(r"\bshipments\b"):
                calls.append(Call("shipment_search", places))
        return calls[:MAX_CALLS]
