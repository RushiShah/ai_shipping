from app.documents import extraction, samples
from tests.document_helpers import read_all
from tests.helpers import API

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
