from datetime import UTC, datetime, timedelta

from app.config import settings
from app.documents import samples
from app.documents.worker import process_one
from tests import factories
from tests.helpers import API, login

PDF = b"%PDF-1.7\n1 0 obj << >> endobj\n%%EOF\n"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 16
JPG = b"\xff\xd8\xff\xe0" + b"\x00" * 16

# Joined at runtime so antivirus software does not quarantine this source file.
EICAR = ("X5O!P%@AP[4\\PZX54(P^)7CC)7}$EICAR-STANDARD-" + "ANTIVIRUS-TEST-FILE!$H+H*").encode()


def upload(client, content=PDF, name="invoice.pdf", **fields):
    return client.post(
        f"{API}/documents",
        files={"file": (name, content, "application/octet-stream")},
        data={k: str(v) for k, v in fields.items()},
    )


def uploaded(ctx, content=PDF, name="invoice.pdf", **fields) -> dict:
    fields = fields or {"project_id": ctx.project}
    response = upload(ctx.client, content, name, **fields)
    assert response.status_code == 201, response.text
    return response.json()


def stored_files() -> list:
    return [p for p in settings.document_storage_dir.rglob("*") if p.is_file()]


def sign_in_as(client, ctx, template: str, *, project_ids=None) -> None:
    email = f"{template}-docs@example.com"
    factories.make_user(ctx.org, template, email=email)
    if project_ids is not None:
        factories.limit_to_projects(ctx.org, email, project_ids)
    client.cookies.clear()
    login(client, email)


def read_all() -> None:
    """Run the worker until nothing is due."""
    while process_one(datetime.now(UTC) + timedelta(seconds=1)):
        pass


def read_sample(ctx, name: str, **fields) -> dict:
    """Upload a sample file, read it, and return the document's detail."""
    document = uploaded(ctx, samples.build(name), name, **fields)["document"]
    read_all()
    return ctx.client.get(f"{API}/documents/{document['id']}").json()


def act(client, document: dict, action: str, **body):
    url = f"{API}/documents/{document['id']}"
    body = {"version": document["version"], **body}
    if action == "edit":
        return client.patch(url, json=body)
    return client.post(f"{url}/{action}", json=body)


def edited(client, document: dict, checked=(), **changes):
    data = {**document["data"], **changes}
    return act(client, document, "edit", data=data, checked=list(checked))


def confirmed(client, document: dict) -> dict:
    response = act(client, document, "confirm")
    assert response.status_code == 200, response.text
    return response.json()
