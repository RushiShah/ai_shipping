from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import select, update

from app.db import SessionLocal, set_context
from app.identity.models import Membership, SessionRecord, User
from app.main import app
from tests import factories
from tests.helpers import API, code, login


def viewer(org_name="Org A", email="viewer@example.com"):
    org = factories.make_org(org_name)
    factories.make_user(org, "viewer", email=email)
    return org


def test_login_sets_httponly_cookie_and_returns_me(client):
    org = viewer()
    response = client.post(
        f"{API}/auth/login", json={"email": "viewer@example.com", "password": factories.PASSWORD}
    )
    cookie = response.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=lax" in cookie
    me = response.json()
    assert me["organization"] == {"id": str(org.id), "name": "Org A"}
    assert "shipments:view" in me["permissions"] and "users:create" not in me["permissions"]
    assert me["csrf_token"]


def test_email_is_case_and_space_insensitive(client):
    viewer()
    assert login(client, "  Viewer@Example.COM ")["user"]["email"] == "viewer@example.com"


def test_wrong_password_and_unknown_email_give_same_401(client):
    viewer()
    wrong = client.post(f"{API}/auth/login", json={"email": "viewer@example.com", "password": "x"})
    unknown = client.post(f"{API}/auth/login", json={"email": "no@example.com", "password": "x"})
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()


def test_sixth_failure_is_429_even_with_right_password(client):
    viewer()
    for _ in range(5):
        r = client.post(f"{API}/auth/login", json={"email": "viewer@example.com", "password": "x"})
        assert r.status_code == 401
    r = client.post(
        f"{API}/auth/login", json={"email": "viewer@example.com", "password": factories.PASSWORD}
    )
    assert r.status_code == 429 and code(r) == "too_many_attempts"


def test_missing_or_wrong_csrf_is_403(client):
    viewer()
    login(client, "viewer@example.com")
    del client.headers["X-CSRF-Token"]
    assert code(client.post(f"{API}/auth/logout")) == "csrf_failed"
    r = client.post(f"{API}/auth/logout", headers={"X-CSRF-Token": "wrong"})
    assert r.status_code == 403


def test_logout_revokes_session(client):
    viewer()
    login(client, "viewer@example.com")
    token = client.cookies["session"]
    assert client.post(f"{API}/auth/logout").status_code == 204
    client.cookies.set("session", token)
    assert client.get(f"{API}/auth/me").status_code == 401


def test_expired_and_idle_sessions_are_401(client, db_session):
    viewer()
    now = datetime.now(UTC)
    for values in (
        {"expires_at": now - timedelta(seconds=1)},
        {"last_seen_at": now - timedelta(hours=2, seconds=1)},
    ):
        login(client, "viewer@example.com")
        db_session.execute(update(SessionRecord).values(**values))
        db_session.commit()
        assert client.get(f"{API}/auth/me").status_code == 401


def test_multi_org_user_must_choose_and_cannot_choose_foreign_org(client):
    a = viewer()
    b = factories.make_org("Org B")
    factories.make_user(b, "operator", email="viewer@example.com")
    c = factories.make_org("Org C")

    me = login(client, "viewer@example.com")
    assert me["organization"] is None and me["permissions"] == []
    assert [o["name"] for o in me["organizations"]] == ["Org A", "Org B"]
    assert code(client.get(f"{API}/organization")) == "no_organization"

    r = client.post(f"{API}/auth/organization", json={"organization_id": str(c.id)})
    assert r.status_code == 403
    r = client.post(f"{API}/auth/organization", json={"organization_id": str(b.id)})
    assert r.json()["organization"]["name"] == "Org B"
    assert "shipments:create" in r.json()["permissions"]
    client.post(f"{API}/auth/organization", json={"organization_id": str(a.id)})
    assert client.get(f"{API}/organization").status_code == 403  # viewer lacks organization:view


def test_deactivated_membership_is_403_on_next_request(client):
    org = factories.make_org("Org A")
    factories.make_user(org, "org_admin", email="admin@example.com")
    login(client, "admin@example.com")
    assert client.get(f"{API}/organization").status_code == 200
    with SessionLocal() as db:
        set_context(db, org_id=org.id)
        db.execute(update(Membership).values(is_active=False))
        db.commit()
    assert code(client.get(f"{API}/organization")) == "membership_inactive"


def test_must_change_password_blocks_tenant_endpoints(client, db_session):
    org = factories.make_org("Org A")
    factories.make_user(org, "org_admin", email="admin@example.com")
    db_session.execute(update(User).values(must_change_password=True))
    db_session.commit()
    assert login(client, "admin@example.com")["user"]["must_change_password"] is True
    assert code(client.get(f"{API}/organization")) == "password_change_required"

    short = client.post(
        f"{API}/auth/password",
        json={"current_password": factories.PASSWORD, "new_password": "short"},
    )
    assert short.status_code == 422 and '"short"' not in short.text
    wrong = client.post(
        f"{API}/auth/password",
        json={"current_password": "nope", "new_password": "A-much-longer-pass"},
    )
    assert code(wrong) == "wrong_password"
    ok = client.post(
        f"{API}/auth/password",
        json={"current_password": factories.PASSWORD, "new_password": "A-much-longer-pass"},
    )
    assert ok.status_code == 204
    assert client.get(f"{API}/organization").status_code == 200


def test_password_change_revokes_other_sessions(client):
    viewer()
    with TestClient(app) as other:
        login(other, "viewer@example.com")
        login(client, "viewer@example.com")
        client.post(
            f"{API}/auth/password",
            json={"current_password": factories.PASSWORD, "new_password": "A-much-longer-pass"},
        )
        assert other.get(f"{API}/auth/me").status_code == 401
        assert client.get(f"{API}/auth/me").status_code == 200


def test_session_token_is_stored_only_as_hash(client, db_session):
    viewer()
    login(client, "viewer@example.com")
    assert db_session.scalar(select(SessionRecord.token_hash)) != client.cookies["session"]
