from app.documents import extraction, samples
from tests.document_helpers import read_all
from tests.helpers import API
from tests.test_rate_cards import post

CLEAN, PROBLEMS = "freight-invoice-clean.pdf", "freight-invoice-problems.pdf"
URL = f"{API}/freight-invoices"


def send(client, content: bytes, name: str = "freight.pdf"):
    return client.post(URL, files={"file": (name, content, "application/pdf")})


def sent(client, content: bytes, name: str = "freight.pdf") -> str:
    response = send(client, content, name)
    assert response.status_code == 201, response.text
    return response.json()["id"]


def use_sample(monkeypatch, name: str, data: dict, **extra) -> None:
    """A freight invoice the simulated reader will recognise, for one test."""
    monkeypatch.setitem(samples.SAMPLES, name, samples.Sample(samples.FREIGHT, data, **extra))
    extraction._known.cache_clear()


def freight_uploaded(ctx, name: str = CLEAN) -> str:
    """Upload a sample and have it read. Returns the invoice's id."""
    invoice_id = sent(ctx.client, samples.build(name), name)
    read_all()
    return invoice_id


def fetched(client, invoice_id: str) -> dict:
    response = client.get(f"{URL}/{invoice_id}")
    assert response.status_code == 200, response.text
    return response.json()


def act(client, invoice: dict, action: str, **body):
    """An action on the file: it carries the document's version."""
    url = f"{URL}/{invoice['id']}"
    body = {"version": invoice["version"], **body}
    if action == "edit":
        return client.patch(url, json=body)
    return client.post(f"{url}/{action}", json=body)


CARD = {
    "origin_country": "IN",
    "destination_country": "NL",
    "valid_from": "2020-01-01",
    "valid_to": "2035-12-31",
    "minimum_charge": "50",
    "bands": [{"up_to_kg": None, "per_kg": "5.00"}],
    "surcharges": [
        {"name": "Fuel", "kind": "percent", "value": "10", "always": True},
        {"name": "Remote area", "kind": "fixed", "value": "25", "always": False},
    ],
}


def test_carrier(ctx) -> tuple[dict, dict]:
    """The samples' carrier with its road service and card: 100 kg costs 500.00 plus 50.00."""
    if not hasattr(ctx, "billing"):
        carrier = ctx.client.post(
            f"{API}/carriers",
            json={"name": samples.CARRIER, "code": "NTC", "modes": ["road"]},
        ).json()
        service = ctx.client.post(
            f"{API}/carriers/{carrier['id']}/services",
            json={"name": "Road", "mode": "road", "service_level": "standard", "transit_days": 3},
        ).json()
        assert post(ctx, service, **CARD).status_code == 201
        ctx.billing = (carrier, service)
    return ctx.billing


test_carrier.__test__ = False  # a helper, whatever its name


def priced_shipment(ctx, tracking: str = "NTC000000001", **overrides) -> dict:
    carrier, service = test_carrier(ctx)
    return ctx.create(
        **{
            "reference": f"REF-{tracking}",
            "tracking_number": tracking,
            "carrier_id": carrier["id"],
            "carrier_service_id": service["id"],
            "destination_city": "Rotterdam",
            "destination_country": "NL",
            "packages": [{"count": 1, "weight": "100", "weight_unit": "kg"}],
            **overrides,
        }
    )


def confirm(client, invoice_id: str, **body) -> dict:
    response = act(client, fetched(client, invoice_id), "confirm", **body)
    assert response.status_code == 200, response.text
    return response.json()


def review_act(client, invoice: dict, action: str, **body):
    """An action on the confirmed invoice: it carries the invoice's version."""
    body = {"review_version": invoice["review_version"], **body}
    return client.post(f"{URL}/{invoice['id']}/{action}", json=body)


def kinds(invoice: dict) -> set[str]:
    return {f["kind"] for f in invoice["flags"]}
