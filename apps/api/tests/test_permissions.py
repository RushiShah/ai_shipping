from uuid import uuid4

import pytest

from app.identity.permissions import ROLE_TEMPLATES
from tests import factories
from tests.helpers import API, login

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
]


@pytest.mark.parametrize("template", sorted(ROLE_TEMPLATES))
def test_endpoints_enforce_role_permissions(client, template):
    org = factories.make_org("Org A")
    factories.make_user(org, template, email="u@example.com")
    login(client, "u@example.com")
    for method, path, body, permission in ENDPOINTS:
        kwargs = {"json": body} if body is not None else {}
        status = client.request(method, API + path, **kwargs).status_code
        if permission in ROLE_TEMPLATES[template]:
            assert status != 403, (template, method, path, status)
        else:
            assert status == 403, (template, method, path, status)


def test_anonymous_gets_401_everywhere(client):
    for method, path, body, _ in ENDPOINTS:
        kwargs = {"json": body} if body is not None else {}
        assert client.request(method, API + path, **kwargs).status_code == 401, path
