import pytest
from sqlalchemy import func, select

from app.config import settings
from app.demo import seed
from app.identity.models import User
from tests.helpers import API, login


def test_seed_is_repeatable(client, db_session):
    seed.run()
    seed.run()
    assert db_session.scalar(select(func.count()).select_from(User)) == 7
    me = login(client, "org_admin@northwind.example", settings.demo_password)
    assert me["organization"]["name"] == "Northwind Logistics (Demo)" and me["is_demo"] is True
    assert client.get(f"{API}/users").json()["total"] == 6
    assert client.get(f"{API}/projects").json()["total"] == 2


def test_every_template_has_a_demo_user(client):
    seed.run()
    for key in ("ops_manager", "operator", "finance", "compliance", "viewer"):
        assert login(client, f"{key}@northwind.example", settings.demo_password)["permissions"]
    assert login(client, "admin@contoso.example", settings.demo_password)["organization"]


def test_seed_refuses_production(monkeypatch):
    monkeypatch.setattr(settings, "env", "production")
    with pytest.raises(RuntimeError, match="production"):
        seed.run()


def demo_documents(client) -> list[dict]:
    login(client, "org_admin@northwind.example", settings.demo_password)
    return client.get(f"{API}/documents", params={"page_size": 100}).json()["items"]


def test_seed_adds_document_sets_in_each_state_once(client):
    seed.run()
    seed.run()
    documents = demo_documents(client)
    assert sorted((d["filename"], d["status"]) for d in documents) == [
        ("always-fails.pdf", "failed"),
        ("differences-invoice.pdf", "needs_review"),
        ("differences-packing-list.pdf", "needs_review"),
        ("matching-invoice.pdf", "confirmed"),
        ("matching-packing-list.pdf", "confirmed"),
    ]
    by_name = {d["filename"]: d for d in documents}
    ready = client.get(f"{API}/document-sets/{by_name['matching-invoice.pdf']['set_id']}").json()
    assert len(ready["documents"]) == 2 and ready["blocked"] is None
    assert ready["differences"] == []
    apart = client.get(f"{API}/document-sets/{by_name['differences-invoice.pdf']['set_id']}")
    assert apart.json()["differences"]
    served = client.get(f"{API}/documents/{by_name['matching-invoice.pdf']['id']}/file")
    assert served.status_code == 200 and served.content.startswith(b"%PDF")


def test_reset_replaces_documents_and_removes_their_files(client):
    seed.run()
    before = demo_documents(client)
    assert len(before) == 5
    old = {p for p in settings.document_storage_dir.rglob("*") if p.is_file()}
    assert client.post(f"{API}/demo/reset").status_code == 204
    after = demo_documents(client)
    assert len(after) == len(before)
    assert not {d["id"] for d in after} & {d["id"] for d in before}
    new = {p for p in settings.document_storage_dir.rglob("*") if p.is_file()}
    assert len(new - old) == len(after) and len(old - new) == len(before)
