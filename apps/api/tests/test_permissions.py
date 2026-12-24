from uuid import uuid4

import pytest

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
    ("put", f"/shipments/{X}/costs", {"costs": []}, "shipments:update"),
    ("post", "/demo/simulate", {"steps": 1}, "demo:execute"),
    ("post", "/demo/reset", None, "demo:execute"),
    ("get", "/dashboard", None, "dashboard:view"),
    ("get", "/shipments/export", None, "shipments:export"),
    ("get", "/shipments/import-template", None, "shipments:create"),
    ("post", "/shipments/import", {}, "shipments:create"),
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
