"""Where an approved action would leave the platform. These only simulate: no message is sent
and no carrier is called. A real provider replaces the class, not its callers."""

from typing import Protocol
from uuid import uuid4


class CarrierDesk(Protocol):
    def open_case(self, carrier: str, tracking: str, summary: str) -> dict: ...


class Messenger(Protocol):
    def send(self, recipient: str, message: str) -> dict: ...


def _reference(prefix: str) -> str:
    return f"{prefix}-SIM-{uuid4().hex[:8].upper()}"


class SimulatedCarrierDesk:
    def open_case(self, carrier: str, tracking: str, summary: str) -> dict:
        return {"simulated": True, "case_number": _reference("CASE"), "carrier": carrier}


class SimulatedMessenger:
    def send(self, recipient: str, message: str) -> dict:
        return {"simulated": True, "message_id": _reference("MSG"), "recipient": recipient}


carrier_desk: CarrierDesk = SimulatedCarrierDesk()
messenger: Messenger = SimulatedMessenger()
