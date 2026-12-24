import pytest
from sqlalchemy import select

from app.audit.models import AuditLog
from app.db import SessionLocal, set_context
from app.documents.models import DocumentJob, DocumentSet
from tests import factories
from tests.document_helpers import (
    EICAR,
    JPG,
    PDF,
    PNG,
    sign_in_as,
    stored_files,
    upload,
    uploaded,
)
from tests.helpers import API, code, login

LIMIT = 10 * 1024 * 1024


@pytest.fixture(autouse=True)
def empty_storage():
    for path in stored_files():
        path.unlink()


def sized(length: int) -> bytes:
    return PDF + b"0" * (length - len(PDF))


def rows(ctx, model):
    with SessionLocal() as db:
        set_context(db, org_id=ctx.org.id)
        return db.scalars(select(model)).all()


def test_upload_creates_a_set_a_queued_document_and_a_job(ctx):
    body = uploaded(ctx)
    assert body["document"]["status"] == "queued"
    assert body["document"]["set_id"] == body["set_id"]
    assert body["duplicate"] is False
    assert len(rows(ctx, DocumentJob)) == 1
    listed = ctx.client.get(f"{API}/documents", params={"status": "queued"}).json()
    assert [d["id"] for d in listed["items"]] == [body["document"]["id"]]


@pytest.mark.parametrize(
    "content,name,kind",
    [(PDF, "a.PDF", "application/pdf"), (PNG, "a.png", "image/png"), (JPG, "a.jpeg", "image/jpeg")],
)
def test_each_supported_type_is_accepted(ctx, content, name, kind):
    assert uploaded(ctx, content, name)["document"]["content_type"] == kind


def test_a_second_file_joins_the_same_set(ctx):
    first = uploaded(ctx)
    second = uploaded(ctx, PNG, "list.png", set_id=first["set_id"])
    assert second["set_id"] == first["set_id"]
    assert len(rows(ctx, DocumentSet)) == 1


def test_a_project_or_a_set_is_required_but_not_both(ctx):
    assert upload(ctx.client).status_code == 422
    first = uploaded(ctx)
    both = upload(ctx.client, project_id=ctx.project, set_id=first["set_id"])
    assert both.status_code == 422


@pytest.mark.parametrize(
    "content,name",
    [(PNG, "a.pdf"), (PDF, "a.exe"), (b"MZ\x90\x00", "a.pdf"), (b"", "a.pdf")],
)
def test_wrong_signature_and_wrong_extension_are_refused(ctx, content, name):
    response = upload(ctx.client, content, name, project_id=ctx.project)
    assert (response.status_code, code(response)) == (415, "unsupported_file")
    assert stored_files() == []


@pytest.mark.parametrize("length", [LIMIT + 1, LIMIT + 200_000])
def test_a_file_over_10_mb_is_refused(ctx, length):
    response = upload(ctx.client, sized(length), project_id=ctx.project)
    assert (response.status_code, code(response)) == (413, "file_too_large")
    assert stored_files() == []


def test_a_chunked_body_over_the_limit_is_refused_too(ctx):
    def chunks():
        for _ in range(12):
            yield b"0" * (1024 * 1024)

    response = ctx.client.post(
        f"{API}/documents",
        content=chunks(),
        headers={"Content-Type": "multipart/form-data; boundary=x"},
    )
    assert (response.status_code, code(response)) == (413, "file_too_large")


def test_exactly_10_mb_is_accepted(ctx):
    assert uploaded(ctx, sized(LIMIT))["document"]["size_bytes"] == LIMIT


def test_an_infected_file_is_not_stored_and_the_attempt_is_audited(ctx):
    response = upload(ctx.client, PDF + EICAR, project_id=ctx.project)
    assert (response.status_code, code(response)) == (422, "file_rejected")
    assert stored_files() == []
    assert rows(ctx, DocumentSet) == []
    assert [a.action for a in rows(ctx, AuditLog) if a.entity_type == "document"] == ["reject"]


@pytest.mark.parametrize(
    "sent,kept",
    [
        ("../../etc/x.pdf", "x.pdf"),
        ("C:\\temp\\y.pdf", "y.pdf"),
        ("инвойс 1.pdf", "инвойс 1.pdf"),
        ("a" * 400 + ".pdf", "a" * 196 + ".pdf"),
    ],
)
def test_odd_filenames_are_cleaned_and_never_used_as_paths(ctx, sent, kept):
    document = uploaded(ctx, name=sent)["document"]
    assert document["filename"] == kept
    assert all(p.parent.name == str(ctx.org.id) for p in stored_files())
    served = ctx.client.get(f"{API}/documents/{document['id']}/file")
    assert served.status_code == 200
    assert served.headers["content-disposition"].startswith("inline; filename*=UTF-8''")


def test_the_same_file_twice_in_a_project_is_flagged_but_allowed(ctx):
    uploaded(ctx)
    assert uploaded(ctx)["duplicate"] is True


def test_download_returns_the_bytes_with_safe_headers(ctx):
    document = uploaded(ctx)["document"]
    response = ctx.client.get(f"{API}/documents/{document['id']}/file")
    assert response.content == PDF
    assert response.headers["content-type"] == "application/pdf"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["content-security-policy"] == "frame-ancestors 'self'"
    assert response.headers["cache-control"] == "no-store"


def test_a_missing_stored_file_is_reported_plainly(ctx):
    document = uploaded(ctx)["document"]
    for path in stored_files():
        path.unlink()
    response = ctx.client.get(f"{API}/documents/{document['id']}/file")
    assert (response.status_code, code(response)) == (404, "file_missing")


def assert_hidden(client, document, set_id):
    url = f"{API}/documents/{document['id']}"
    assert client.get(url).status_code == 404
    assert client.get(f"{url}/file").status_code == 404
    assert client.delete(url).status_code == 404
    assert upload(client, set_id=set_id).status_code == 404
    assert client.get(f"{API}/documents").json()["total"] == 0


def test_other_organizations_get_404(ctx, client):
    body = uploaded(ctx)
    other = factories.make_org("Org B")
    factories.make_user(other, "org_admin", email="other@example.com")
    client.cookies.clear()
    login(client, "other@example.com")
    assert_hidden(client, body["document"], body["set_id"])
    foreign = upload(client, project_id=ctx.project)
    assert foreign.status_code == 404


def test_other_projects_get_404(ctx, client):
    body = uploaded(ctx)
    elsewhere = factories.add_project(ctx.org, "Elsewhere")
    sign_in_as(client, ctx, "operator", project_ids=[elsewhere])
    assert client.get(f"{API}/documents/{body['document']['id']}").status_code == 404
    assert client.get(f"{API}/documents/{body['document']['id']}/file").status_code == 404
    assert upload(client, set_id=body["set_id"]).status_code == 404
    assert upload(client, project_id=ctx.project).status_code == 404
    assert client.get(f"{API}/documents").json()["total"] == 0


def test_viewer_can_read_but_not_upload_or_delete(ctx, client):
    document = uploaded(ctx)["document"]
    sign_in_as(client, ctx, "viewer")
    assert client.get(f"{API}/documents/{document['id']}").status_code == 200
    assert upload(client, project_id=ctx.project).status_code == 403
    assert client.delete(f"{API}/documents/{document['id']}").status_code == 403


def test_delete_removes_the_file_and_the_empty_set(ctx):
    document = uploaded(ctx)["document"]
    assert ctx.client.delete(f"{API}/documents/{document['id']}").status_code == 204
    assert stored_files() == []
    assert rows(ctx, DocumentSet) == []


def test_delete_is_refused_once_a_shipment_is_linked_until_it_is_gone(ctx):
    body = uploaded(ctx)
    shipment = ctx.create()
    with SessionLocal() as db:
        set_context(db, org_id=ctx.org.id)
        document_set = db.get_one(DocumentSet, body["set_id"])
        document_set.shipment_id, document_set.link_kind = shipment["id"], "attached"
        db.commit()
    url = f"{API}/documents/{body['document']['id']}"
    response = ctx.client.delete(url)
    assert (response.status_code, code(response)) == (409, "set_linked")
    assert ctx.client.delete(f"{API}/shipments/{shipment['id']}").status_code == 204
    assert ctx.client.delete(url).status_code == 204
