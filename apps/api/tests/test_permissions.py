from uuid import uuid4

import pytest

from app.errors import AppError
from app.identity.deps import Context, require_invoices
from app.identity.permissions import ROLE_TEMPLATES
from tests import factories
from tests.helpers import API, code, login

X = str(uuid4())

ENDPOINTS = [
    ("get", "/users", None, "users:view"),
    ("post", "/users", {"email": "n@example.com", "full_name": "N", "role_id": X}, "users:create"),
    ("patch", f"/users/{X}", {"is_active": False}, "users:update"),
    ("get", "/roles", None, "roles:view"),
    ("post", "/roles", {"name": "Custom", "permissions": []}, "roles:create"),
    ("put", f"/roles/{X}/permissions", {"permissions": []}, "roles:update"),
    ("get", "/permissions", None, "roles:view"),
    ("get", "/exceptions", None, "exceptions:view"),
    ("get", "/compliance/shipments", None, "compliance:view"),
    ("get", f"/compliance/shipments/{X}", None, "compliance:view"),
    (
        "post",
        f"/compliance/shipments/{X}/review",
        {"status": "cleared", "version": 1},
        "compliance:review",
    ),
    ("get", "/knowledge", None, "knowledge:view"),
    ("get", "/knowledge/search?q=x", None, "knowledge:view"),
    ("get", f"/knowledge/{X}", None, "knowledge:view"),
    ("post", "/knowledge", {"title": "t", "body": "b"}, "knowledge:edit"),
    ("put", f"/knowledge/{X}", {"title": "t", "body": "b", "version": 1}, "knowledge:edit"),
    ("post", f"/knowledge/{X}/approve", {"version": 1}, "knowledge:approve"),
    ("get", "/automation", None, "automation:manage"),
    ("put", "/automation", {"escalate_overdue": True}, "automation:manage"),
    ("post", "/exceptions", {"category": "other", "title": "x"}, "exceptions:create"),
    ("post", "/exceptions/detect", {}, "exceptions:create"),
    ("get", f"/exceptions/{X}", None, "exceptions:view"),
    ("patch", f"/exceptions/{X}", {"version": 1}, "exceptions:update"),
    ("post", f"/exceptions/{X}/comments", {"text": "x"}, "exceptions:update"),
    ("get", "/actions", None, "approvals:view"),
    ("post", f"/actions/{X}/decide", {"decision": "approve"}, "approvals:decide"),
    ("post", f"/actions/{X}/cancel", {}, "approvals:view"),
    ("post", "/assistant/ask", {"question": "hi"}, "assistant:use"),
    ("get", "/assistant/conversations", None, "assistant:use"),
    ("get", f"/assistant/conversations/{X}", None, "assistant:use"),
    ("delete", f"/assistant/conversations/{X}", None, "assistant:use"),
    ("get", "/projects", None, "projects:view"),
    ("post", "/projects", {"name": "P"}, "projects:create"),
    ("patch", f"/projects/{X}", {"name": "Q"}, "projects:update"),
    ("get", "/organization", None, "organization:view"),
    ("patch", "/organization", {"name": "Renamed"}, "organization:update"),
    ("get", "/audit-logs", None, "audit:view"),
    ("get", "/carriers", None, "carriers:view"),
    ("get", f"/carriers/{X}", None, "carriers:view"),
    ("post", "/carriers", {"name": "C", "code": "C", "modes": ["road"]}, "carriers:create"),
    ("patch", f"/carriers/{X}", {"name": "D"}, "carriers:update"),
    ("delete", f"/carriers/{X}", None, "carriers:delete"),
    (
        "post",
        f"/carriers/{X}/services",
        {"name": "S", "mode": "road", "service_level": "std", "transit_days": 2},
        "carriers:update",
    ),
    ("delete", f"/carriers/{X}/services/{X}", None, "carriers:update"),
    ("get", "/shipments", None, "shipments:view"),
    ("get", f"/shipments/{X}", None, "shipments:view"),
    (
        "post",
        "/shipments",
        {
            "project_id": X,
            "reference": "R",
            "mode": "road",
            "origin_city": "A",
            "origin_country": "IN",
            "destination_city": "B",
            "destination_country": "AE",
        },
        "shipments:create",
    ),
    ("patch", f"/shipments/{X}", {"version": 1}, "shipments:update"),
    ("delete", f"/shipments/{X}", None, "shipments:delete"),
    ("post", f"/shipments/{X}/status", {"to": "booked", "version": 1}, "shipments:update"),
    ("post", f"/shipments/{X}/notes", {"body": "n"}, "shipments:update"),
    ("put", f"/shipments/{X}/costs", {"version": 1, "costs": []}, "shipments:update"),
    ("post", "/demo/simulate", {"steps": 1}, "demo:execute"),
    ("post", "/demo/reset", None, "demo:execute"),
    ("get", "/dashboard", None, "dashboard:view"),
    ("get", "/shipments/export", None, "shipments:export"),
    ("get", "/shipments/import-template", None, "shipments:create"),
    ("post", "/shipments/import", {}, "shipments:create"),
    ("get", f"/freight-invoices/{X}", None, "invoices:view"),
    ("post", f"/freight-invoices/{X}/confirm", {"version": 1}, "invoices:update"),
    ("post", f"/freight-invoices/{X}/recheck", {"review_version": 1}, "invoices:update"),
    (
        "post",
        f"/freight-invoices/{X}/recommend",
        {"review_version": 1, "action": "approve"},
        "invoices:update",
    ),
    (
        "post",
        f"/freight-invoices/{X}/return",
        {"review_version": 1, "note": "n"},
        "invoices:approve",
    ),
    ("post", f"/freight-invoices/{X}/decide", {"review_version": 1}, "invoices:approve"),
]


@pytest.mark.parametrize("template", sorted(ROLE_TEMPLATES))
def test_endpoints_enforce_role_permissions(client, template):
    org = factories.make_org("Org A")
    factories.make_user(org, template, email="u@example.com")
    login(client, "u@example.com")
    for method, path, body, permission in ENDPOINTS:
        kwargs = {"json": body} if body is not None else {}
        response = client.request(method, API + path, **kwargs)
        refused = response.status_code == 403 and code(response) == "forbidden"
        assert refused is (permission not in ROLE_TEMPLATES[template]), (template, method, path)


def test_anonymous_gets_401_everywhere(client):
    for method, path, body, _ in ENDPOINTS:
        kwargs = {"json": body} if body is not None else {}
        assert client.request(method, API + path, **kwargs).status_code == 401, path


def test_document_permissions_match_the_design():
    def held(template):
        return {p for p in ROLE_TEMPLATES[template] if p.startswith("documents:")}

    everything = {f"documents:{a}" for a in ("view", "create", "update", "delete")}
    assert held("org_admin") == held("ops_manager") == everything
    assert held("operator") == held("compliance") == everything - {"documents:delete"}
    assert held("finance") == held("viewer") == {"documents:view"}


def test_invoice_permissions_match_the_design():
    def held(template):
        return {p for p in ROLE_TEMPLATES[template] if p.startswith("invoices:")}

    assert held("org_admin") == {f"invoices:{a}" for a in ("view", "create", "update", "approve")}
    assert held("finance") == {"invoices:view", "invoices:create", "invoices:update"}
    assert held("ops_manager") == {"invoices:view"}
    assert held("operator") == held("compliance") == held("viewer") == set()


def test_invoices_need_access_to_every_project(client):
    org = factories.make_org("Org A")
    factories.make_user(org, "finance", email="f@example.com")
    assert login(client, "f@example.com")["all_projects"] is True

    def context(project_ids):
        return Context(None, None, None, None, frozenset({"invoices:view"}), project_ids)

    assert require_invoices("view")(context(None)).project_ids is None
    with pytest.raises(AppError) as refused:
        require_invoices("view")(context(frozenset({uuid4()})))
    assert refused.value.status == 403

    project = client.get(f"{API}/projects").json()["items"][0]["id"]
    factories.limit_to_projects(org, "f@example.com", [project])
    assert client.get(f"{API}/auth/me").json()["all_projects"] is False
