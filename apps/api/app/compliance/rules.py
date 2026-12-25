"""What a shipment's paperwork should have. Fixed, versioned rules: an aid to a reviewer,
never a ruling on what the law requires."""

import re
from dataclasses import dataclass

from app.documents import fields
from app.documents.models import Document
from app.shipments.models import Shipment, ShipmentItem, ShipmentParty

RULES_VERSION = "2026.1"
DISCLAIMER = (
    "These checks and code suggestions are aids for a reviewer, not a determination of what "
    "customs or carriers require."
)

REQUIRED = ("commercial_invoice", "packing_list")  # for anything crossing a border
# Documents the system cannot read, so a person has to confirm they exist.
TRANSPORT = {"air": "air waybill", "ocean": "bill of lading", "road": "consignment note"}

# (heading, description, words that suggest it). First match wins.
HS_HEADINGS: tuple[tuple[str, str, str], ...] = (
    ("6109", "T-shirts and vests, knitted", r"t-?shirts?|vests?"),
    ("6203", "Men's suits, jackets and trousers", r"trousers|jeans|suits?|jackets?"),
    ("6403", "Footwear with leather uppers", r"shoes?|boots?|footwear"),
    ("8471", "Computers and their units", r"laptops?|computers?|servers?"),
    ("8517", "Telephones and network apparatus", r"phones?|routers?|modems?"),
    ("8507", "Electric accumulators", r"batter(?:y|ies)"),
    ("8528", "Monitors and television receivers", r"monitors?|televisions?"),
    ("9403", "Other furniture", r"furniture|tables?|desks?|shelv(?:es|ing)"),
    ("9401", "Seats", r"chairs?|seats?|sofas?"),
    ("8708", "Parts of motor vehicles", r"brake|gearbox|bumper|car parts?|auto parts?"),
    ("8413", "Pumps for liquids", r"pumps?"),
    ("8482", "Ball or roller bearings", r"bearings?"),
    ("3004", "Medicines in measured doses", r"medicines?|tablets|pharmaceuticals?"),
    ("3303", "Perfumes", r"perfumes?|fragrances?"),
    ("0902", "Tea", r"tea"),
    ("0901", "Coffee", r"coffee"),
    ("4901", "Printed books", r"books?"),
    ("9503", "Toys", r"toys?"),
)

RESTRICTED: tuple[tuple[str, str], ...] = (
    ("Lithium batteries are dangerous goods", r"lithium|batter(?:y|ies)"),
    ("Aerosols are dangerous goods", r"aerosols?|spray cans?"),
    ("Flammable liquids are dangerous goods", r"perfumes?|solvents?|paints?|thinners?|fuel"),
    ("Chemicals may be controlled", r"chemicals?|acids?|pesticides?"),
    ("Medicines are often licensed", r"medicines?|pharmaceuticals?|drugs?"),
    ("Food and plants are often inspected", r"food|meat|dairy|seeds?|plants?"),
    ("Alcohol and tobacco are restricted", r"alcohol|wine|liquor|spirits|tobacco|cigarettes?"),
    ("Weapons and blades are restricted", r"weapons?|firearms?|ammunition|knives|knife"),
)


@dataclass(frozen=True)
class Finding:
    code: str
    severity: str  # problem | warning | info
    message: str
    document_id: str | None = None


def _says(pattern: str, text: str) -> bool:
    return re.search(rf"\b(?:{pattern})\b", text, re.IGNORECASE) is not None


def _name(doc_type: str) -> str:
    return doc_type.replace("_", " ")


def suggestions(items: list[ShipmentItem]) -> list[dict]:
    out = []
    for item in items:
        for code, description, words in HS_HEADINGS:
            if _says(words, item.description):
                out.append({"item": item.description, "code": code, "description": description})
                break
    return out


def is_international(shipment: Shipment) -> bool:
    return shipment.origin_country != shipment.destination_country


def _documents(documents: list[Document]) -> list[Finding]:
    found = []
    for doc_type in REQUIRED:
        matching = [d for d in documents if d.doc_type == doc_type]
        if not matching:
            found.append(Finding("missing_document", "problem", f"There is no {_name(doc_type)}."))
            continue
        confirmed = next((d for d in matching if d.status == "confirmed"), None)
        if confirmed is None:
            found.append(
                Finding(
                    "unconfirmed_document",
                    "warning",
                    f"The {_name(doc_type)} has not been confirmed.",
                    str(matching[0].id),
                )
            )
        elif gaps := fields.missing(doc_type, confirmed.data or {}):
            found.append(
                Finding(
                    "incomplete_document",
                    "warning",
                    f"The {_name(doc_type)} has {len(gaps)} required fields empty.",
                    str(confirmed.id),
                )
            )
    return found


def evaluate(
    shipment: Shipment,
    items: list[ShipmentItem],
    parties: list[ShipmentParty],
    documents: list[Document],
) -> list[Finding]:
    international = is_international(shipment)
    found: list[Finding] = []
    if international:
        found += _documents(documents)
        if transport := TRANSPORT.get(shipment.mode):
            found.append(
                Finding("check_by_hand", "info", f"Check by hand that there is a {transport}.")
            )
        if not any(p.role == "consignee" for p in parties):
            found.append(Finding("missing_party", "warning", "No consignee is recorded."))
    if not items:
        found.append(Finding("no_items", "problem", "The goods are not listed."))
    for item in items:
        if international and not item.country_of_origin:
            found.append(
                Finding("missing_origin", "warning", f"{item.description}: no country of origin.")
            )
        if international and item.unit_value is None:
            found.append(Finding("missing_value", "warning", f"{item.description}: no unit value."))
        for warning, words in RESTRICTED:
            if _says(words, item.description):
                extra = " Air carriage needs a declaration." if shipment.mode == "air" else ""
                found.append(
                    Finding(
                        "restricted_goods",
                        "warning",
                        f"{item.description}: {warning.lower()}.{extra}",
                    )
                )
                break
    return found


def problems(found: list[Finding]) -> int:
    return sum(f.severity != "info" for f in found)
