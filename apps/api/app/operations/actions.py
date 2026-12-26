"""Everything that can be asked for. Each action says what it acts on, what permission asking
and approving take, what would happen, and how it is done."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from typing import Any
from uuid import UUID

from pydantic import Field
from sqlalchemy import select

from app.carriers.models import Carrier, CarrierService
from app.errors import AppError
from app.identity.deps import Context
from app.identity.schemas import Schema
from app.invoices import review
from app.invoices import service as invoices
from app.operations import adapters
from app.operations import service as cases
from app.operations.schemas import Severity
from app.shipments import repository as repo
from app.shipments import service as shipments
from app.shipments.models import ShipmentParty
from app.shipments.schemas import ShipmentUpdateIn

BEFORE_COLLECTION = ("draft", "ready_for_dispatch", "booked", "pickup_scheduled")


@dataclass
class Subject:
    id: UUID
    label: str
    version: int
    project_id: UUID | None
    record: Any


class ReassignArgs(Schema):
    carrier_service_id: UUID


class PickupArgs(Schema):
    new_date: date


class MessageArgs(Schema):
    message: str = Field(min_length=1, max_length=1000)


class SupportArgs(Schema):
    summary: str = Field(min_length=1, max_length=1000)


class EscalateArgs(Schema):
    severity: Severity | None = None  # none: high, or what it already is if higher


class NoArgs(Schema):
    pass


def _impossible(reason: str) -> AppError:
    return AppError(409, "not_possible", reason)


# Subjects


def _shipment(context: Context, subject_id: UUID) -> Subject:
    found = shipments.load(context, subject_id, lock=True)
    return Subject(found.id, found.reference, found.version, found.project_id, found)


def _case(context: Context, subject_id: UUID) -> Subject:
    found = cases.load(context, subject_id, lock=True)
    return Subject(found.id, found.title, found.version, found.project_id, found)


def _invoice(context: Context, subject_id: UUID) -> Subject:
    if context.project_ids is not None:
        raise AppError(404, "not_found", "Invoice not found")
    document = invoices.load(context, subject_id, lock=True)
    found = invoices.record_of(context, document)
    if found is None:
        raise _impossible("Confirm the invoice first")
    return Subject(document.id, f"Invoice {found.invoice_number}", found.version, None, found)


# What would happen, and doing it


def _service(context: Context, service_id: UUID) -> tuple[CarrierService, Carrier]:
    row = context.db.execute(
        select(CarrierService, Carrier)
        .join(Carrier, Carrier.id == CarrierService.carrier_id)
        .where(CarrierService.id == service_id, CarrierService.organization_id == context.org_id)
    ).first()
    if row is None:
        raise AppError(404, "not_found", "Carrier service not found")
    return row[0], row[1]


def _preview_reassign(context: Context, subject: Subject, args: ReassignArgs) -> list[str]:
    shipment = subject.record
    if shipment.status not in BEFORE_COLLECTION:
        raise _impossible("The carrier already has this shipment")
    service, carrier = _service(context, args.carrier_service_id)
    if not (carrier.is_active and service.is_active) or service.mode != shipment.mode:
        raise _impossible("That service cannot carry this shipment")
    if shipment.carrier_service_id == service.id:
        raise _impossible("The shipment already uses that service")
    old = context.db.get(Carrier, shipment.carrier_id) if shipment.carrier_id else None
    return [
        f"{shipment.reference} moves from {old.name if old else 'no carrier'} to "
        f"{carrier.name} {service.name} ({service.transit_days} days).",
        "Nothing is booked with the carrier: the booking is simulated.",
    ]


def _do_reassign(context: Context, subject: Subject, args: ReassignArgs, version: int) -> dict:
    _preview_reassign(context, subject, args)
    service, carrier = _service(context, args.carrier_service_id)
    shipments.apply_update(
        context,
        subject.id,
        ShipmentUpdateIn(version=version, carrier_id=carrier.id, carrier_service_id=service.id),
    )
    return {"simulated": True, "carrier": carrier.name, "service": service.name}


def _preview_pickup(context: Context, subject: Subject, args: PickupArgs) -> list[str]:
    shipment = subject.record
    if shipment.status not in BEFORE_COLLECTION:
        raise _impossible("This shipment has already been collected")
    if args.new_date < repo.today():
        raise _impossible("Choose today or a later date")
    was = shipment.planned_pickup
    return [
        f"Pickup of {shipment.reference} moves from "
        f"{was.isoformat() if was else 'no date'} to {args.new_date.isoformat()}."
    ]


def _do_pickup(context: Context, subject: Subject, args: PickupArgs, version: int) -> dict:
    _preview_pickup(context, subject, args)
    shipments.apply_update(
        context, subject.id, ShipmentUpdateIn(version=version, planned_pickup=args.new_date)
    )
    return {"simulated": True, "planned_pickup": args.new_date.isoformat()}


def _recipient(context: Context, shipment_id: UUID) -> str:
    consignee = context.db.scalars(
        select(ShipmentParty).where(
            ShipmentParty.shipment_id == shipment_id, ShipmentParty.role == "consignee"
        )
    ).first()
    if consignee is None:
        return "the consignee (no contact on record)"
    return consignee.email or consignee.name


def _preview_message(context: Context, subject: Subject, args: MessageArgs) -> list[str]:
    return [
        f"A message about {subject.label} to {_recipient(context, subject.id)}: {args.message}",
        "No email is sent: delivery is simulated.",
    ]


def _do_message(context: Context, subject: Subject, args: MessageArgs, version: int) -> dict:
    return adapters.messenger.send(_recipient(context, subject.id), args.message)


def _carrier_of(context: Context, subject: Subject) -> Carrier:
    if subject.record.carrier_id is None:
        raise _impossible("This shipment has no carrier")
    return context.db.get_one(Carrier, subject.record.carrier_id)


def _preview_support(context: Context, subject: Subject, args: SupportArgs) -> list[str]:
    carrier = _carrier_of(context, subject)
    return [
        f"A support case with {carrier.name} about {subject.label}: {args.summary}",
        "The carrier is not contacted: the case is simulated.",
    ]


def _do_support(context: Context, subject: Subject, args: SupportArgs, version: int) -> dict:
    carrier = _carrier_of(context, subject)
    return adapters.carrier_desk.open_case(
        carrier.name, subject.record.tracking_number, args.summary
    )


_SEVERITY = ("low", "medium", "high", "critical")


def _escalated(case, args: EscalateArgs) -> str:
    wanted = args.severity or max(case.severity, "high", key=_SEVERITY.index)
    if _SEVERITY.index(wanted) < _SEVERITY.index(case.severity):
        raise _impossible("Escalating cannot lower the severity")
    return wanted


def _preview_escalate(context: Context, subject: Subject, args: EscalateArgs) -> list[str]:
    case = subject.record
    if case.resolved_at is not None:
        raise _impossible("This case is closed")
    return [f"“{case.title}” is escalated with severity {_escalated(case, args)}."]


def _do_escalate(context: Context, subject: Subject, args: EscalateArgs, version: int) -> dict:
    _preview_escalate(context, subject, args)
    case = subject.record
    severity = _escalated(case, args)
    cases.note(context, case, "status", f"Escalated with severity {severity}")
    case.status, case.severity, case.version = "escalated", severity, case.version + 1
    return {"simulated": True, "severity": severity}


def _preview_dispute(context: Context, subject: Subject, args: NoArgs) -> list[str]:
    invoice = subject.record
    if not any(f.judgement == "valid" for f in invoices.flags_of(context, invoice)):
        raise _impossible("No finding on this invoice has been judged valid")
    return ["A dispute letter is drafted (not sent):", review.dispute_summary(context, invoice)]


def _do_dispute(context: Context, subject: Subject, args: NoArgs, version: int) -> dict:
    preview = _preview_dispute(context, subject, args)
    return {"simulated": True, "draft": preview[1]}


@dataclass(frozen=True)
class Action:
    label: str
    subject_type: str  # shipment | exception | invoice
    request_permission: str
    decide_permission: str | None  # besides approvals:decide
    args: type[Schema]
    subject: Callable[[Context, UUID], Subject]
    preview: Callable[[Context, Subject, Any], list[str]]
    execute: Callable[[Context, Subject, Any, int], dict]


ACTIONS: dict[str, Action] = {
    "reassign_carrier": Action(
        "Reassign carrier", "shipment", "shipments:update", "shipments:update",
        ReassignArgs, _shipment, _preview_reassign, _do_reassign,
    ),
    "request_pickup_change": Action(
        "Change pickup date", "shipment", "shipments:update", "shipments:update",
        PickupArgs, _shipment, _preview_pickup, _do_pickup,
    ),
    "notify_customer": Action(
        "Notify customer", "shipment", "shipments:update", "shipments:update",
        MessageArgs, _shipment, _preview_message, _do_message,
    ),
    "carrier_support_case": Action(
        "Open carrier support case", "shipment", "exceptions:update", None,
        SupportArgs, _shipment, _preview_support, _do_support,
    ),
    "escalate_exception": Action(
        "Escalate", "exception", "exceptions:update", None,
        EscalateArgs, _case, _preview_escalate, _do_escalate,
    ),
    "prepare_dispute": Action(
        "Prepare invoice dispute", "invoice", "invoices:update", "invoices:approve",
        NoArgs, _invoice, _preview_dispute, _do_dispute,
    ),
}  # fmt: skip
