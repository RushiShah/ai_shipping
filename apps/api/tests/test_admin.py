import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.audit.models import AuditLog
from app.db import set_context
from app.main import app
from tests import factories
from tests.helpers import API, code, login


@pytest.fixture
def org(client):
    org = factories.make_org("Org A")
    factories.make_user(org, "org_admin", email="admin@example.com")
    login(client, "admin@example.com")
    return org


def role(client, key):
    roles = client.get(f"{API}/roles").json()["items"]
    return next(r for r in roles if r["template_key"] == key)


def member(client, email):
    users = client.get(f"{API}/users", params={"page_size": 100}).json()["items"]
    return next(u for u in users if u["email"] == email)


def add_user(client, email, role_id, **extra):
    body = {"email": email, "full_name": "New Person", "role_id": role_id, **extra}
    return client.post(f"{API}/users", json=body)


def test_create_user_returns_temporary_password_once(client, org):
    r = add_user(client, "  New@Example.com ", role(client, "operator")["id"])
    assert r.status_code == 201
    password = r.json()["temporary_password"]
    assert len(password) >= 12 and r.json()["member"]["email"] == "new@example.com"
    assert password not in client.get(f"{API}/users").text
    with TestClient(app) as new:
        assert login(new, "new@example.com", password)["user"]["must_change_password"] is True


def test_duplicate_member_is_409_regardless_of_case(client, org):
    operator = role(client, "operator")["id"]
    add_user(client, "new@example.com", operator)
    r = add_user(client, "NEW@example.com", operator)
    assert r.status_code == 409 and code(r) == "already_member"


def test_adding_existing_email_keeps_their_password(client, org):
    other = factories.make_org("Org B")
    factories.make_user(other, "viewer", email="shared@example.com")
    r = add_user(client, "shared@example.com", role(client, "viewer")["id"])
    assert r.status_code == 201 and r.json()["temporary_password"] is None
    with TestClient(app) as theirs:
        me = login(theirs, "shared@example.com")
        assert me["user"]["must_change_password"] is False
        assert len(me["organizations"]) == 2


def test_other_organization_records_are_404(client, org):
    b = factories.make_org("Org B")
    factories.make_user(b, "org_admin", email="b@example.com")
    with TestClient(app) as theirs:
        login(theirs, "b@example.com")
        their_member = member(theirs, "b@example.com")
        their_role = role(theirs, "viewer")
        their_project = theirs.get(f"{API}/projects").json()["items"][0]
    u = f"{API}/users/{their_member['membership_id']}"
    assert client.patch(u, json={"is_active": False}).status_code == 404
    p = f"{API}/roles/{their_role['id']}/permissions"
    assert client.put(p, json={"permissions": []}).status_code == 404
    q = f"{API}/projects/{their_project['id']}"
    assert client.patch(q, json={"name": "Hijack"}).status_code == 404
    assert add_user(client, "x@example.com", their_role["id"]).status_code == 404
    r = add_user(
        client,
        "y@example.com",
        role(client, "viewer")["id"],
        all_projects=False,
        project_ids=[their_project["id"]],
    )
    assert r.status_code == 404
    assert "b@example.com" not in client.get(f"{API}/users").text
    assert "Org B" not in client.get(f"{API}/audit-logs").text


def test_last_admin_cannot_be_demoted_deactivated_or_stripped(client, org):
    admin = member(client, "admin@example.com")
    url = f"{API}/users/{admin['membership_id']}"
    for body in ({"is_active": False}, {"role_id": role(client, "viewer")["id"]}):
        r = client.patch(url, json=body)
        assert r.status_code == 409 and code(r) == "last_admin"
    r = client.put(
        f"{API}/roles/{admin['role_id']}/permissions", json={"permissions": ["users:view"]}
    )
    assert r.status_code == 409 and code(r) == "last_admin"
    assert client.get(f"{API}/users").status_code == 200  # nothing was applied


def test_second_admin_allows_demoting_the_first(client, org):
    add_user(client, "second@example.com", role(client, "org_admin")["id"])
    admin = member(client, "admin@example.com")
    r = client.patch(
        f"{API}/users/{admin['membership_id']}", json={"role_id": role(client, "viewer")["id"]}
    )
    assert r.status_code == 200
    assert client.get(f"{API}/users").status_code == 403  # applies on the next request


def test_cannot_grant_or_take_over_permissions_you_do_not_hold(client, org):
    created = client.post(
        f"{API}/roles",
        json={
            "name": "User manager",
            "permissions": [
                "users:view",
                "users:create",
                "users:update",
                "roles:view",
                "roles:create",
                "roles:update",
            ],
        },
    )
    assert created.status_code == 201
    factories.make_user(org, "viewer", email="mgr@example.com")
    mgr = member(client, "mgr@example.com")
    client.patch(f"{API}/users/{mgr['membership_id']}", json={"role_id": created.json()["id"]})
    admin_role = role(client, "org_admin")
    admin = member(client, "admin@example.com")
    with TestClient(app) as manager:
        login(manager, "mgr@example.com")
        r = manager.post(f"{API}/roles", json={"name": "Super", "permissions": ["audit:view"]})
        assert code(r) == "cannot_grant"
        assert code(add_user(manager, "z@example.com", admin_role["id"])) == "cannot_grant"
        r = manager.patch(f"{API}/users/{admin['membership_id']}", json={"is_active": False})
        assert code(r) == "cannot_grant"
        r = manager.put(f"{API}/roles/{admin_role['id']}/permissions", json={"permissions": []})
        assert code(r) == "cannot_grant"


def test_project_limited_user_cannot_widen_project_access(client, org):
    project = client.get(f"{API}/projects").json()["items"][0]
    client.post(f"{API}/projects", json={"name": "Second"})
    add_user(
        client,
        "limited@example.com",
        role(client, "org_admin")["id"],
        all_projects=False,
        project_ids=[project["id"]],
    )
    limited = member(client, "limited@example.com")
    assert limited["project_ids"] == [project["id"]]
    factories.make_user(org, "viewer", email="v@example.com")
    target = member(client, "v@example.com")
    with TestClient(app) as theirs:
        password = add_user(
            client,
            "l2@example.com",
            role(client, "org_admin")["id"],
            all_projects=False,
            project_ids=[project["id"]],
        ).json()["temporary_password"]
        login(theirs, "l2@example.com", password)
        theirs.post(
            f"{API}/auth/password",
            json={"current_password": password, "new_password": "A-much-longer-pass"},
        )
        assert len(theirs.get(f"{API}/projects").json()["items"]) == 1
        r = theirs.patch(
            f"{API}/users/{target['membership_id']}",
            json={"all_projects": False, "project_ids": [project["id"]]},
        )
        assert code(r) == "cannot_grant"  # target currently has every project
        r = add_user(theirs, "w@example.com", role(theirs, "viewer")["id"])
        assert code(r) == "cannot_grant"


def test_unknown_permission_is_422_and_duplicate_names_are_409(client, org):
    r = client.post(f"{API}/roles", json={"name": "Bad", "permissions": ["root:all"]})
    assert r.status_code == 422
    assert (
        client.post(f"{API}/roles", json={"name": "Compliance", "permissions": []}).status_code
        == 409
    )
    assert client.post(f"{API}/projects", json={"name": "Org A project"}).status_code == 409


def test_organization_settings(client, org):
    r = client.patch(f"{API}/organization", json={"duplicate_tracking": "block"})
    assert r.json()["duplicate_tracking"] == "block" and r.json()["name"] == "Org A"
    bad = client.patch(f"{API}/organization", json={"duplicate_tracking": "maybe"})
    assert bad.status_code == 422


def test_every_write_creates_an_audit_row_without_passwords(client, org, db_session):
    r = add_user(client, "new@example.com", role(client, "operator")["id"])
    password = r.json()["temporary_password"]
    client.patch(f"{API}/users/{r.json()['member']['membership_id']}", json={"is_active": False})
    created = client.post(f"{API}/roles", json={"name": "Custom", "permissions": []}).json()
    client.put(f"{API}/roles/{created['id']}/permissions", json={"permissions": ["users:view"]})
    project = client.post(f"{API}/projects", json={"name": "P2"}).json()
    client.patch(f"{API}/projects/{project['id']}", json={"is_active": False})
    client.patch(f"{API}/organization", json={"name": "Org A2"})

    set_context(db_session, org_id=org.id)
    rows = db_session.scalars(select(AuditLog)).all()
    seen = {(a.action, a.entity_type) for a in rows}
    assert seen == {
        ("create", "membership"),
        ("update", "membership"),
        ("create", "role"),
        ("update", "role"),
        ("create", "project"),
        ("update", "project"),
        ("update", "organization"),
    }
    dumped = str([(a.before, a.after) for a in rows])
    assert password not in dumped and "password" not in dumped and "argon2" not in dumped

    listed = client.get(f"{API}/audit-logs", params={"entity_type": "project", "page_size": 1})
    assert listed.json()["total"] == 2 and len(listed.json()["items"]) == 1
    assert listed.json()["items"][0]["actor_name"] == "org_admin"
    assert client.get(f"{API}/audit-logs", params={"page_size": 101}).status_code == 422


def test_a_project_limited_admin_does_not_count_as_the_remaining_admin(client, org):
    project = client.get(f"{API}/projects").json()["items"][0]
    add_user(
        client,
        "limited@example.com",
        role(client, "org_admin")["id"],
        all_projects=False,
        project_ids=[project["id"]],
    )
    admin = member(client, "admin@example.com")
    url = f"{API}/users/{admin['membership_id']}"
    for body in (
        {"role_id": role(client, "viewer")["id"]},
        {"is_active": False},
        {"all_projects": False, "project_ids": [project["id"]]},
    ):
        r = client.patch(url, json=body)
        assert r.status_code == 409 and code(r) == "last_admin", body


def test_freight_tolerance_setting(client, org):
    assert client.get(f"{API}/organization").json()["freight_tolerance"] == "1.00"
    changed = client.patch(f"{API}/organization", json={"freight_tolerance": "2.50"})
    assert changed.json()["freight_tolerance"] == "2.50"
    assert client.get(f"{API}/organization").json()["freight_tolerance"] == "2.50"
    bad = client.patch(f"{API}/organization", json={"freight_tolerance": "-1"})
    assert bad.status_code == 422
