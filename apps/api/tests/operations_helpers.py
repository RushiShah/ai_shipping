from tests import factories
from tests.helpers import API, login

CASES, ACTIONS = f"{API}/exceptions", f"{API}/actions"


def ok(response, status: int = 200) -> dict:
    assert response.status_code == status, response.text
    return response.json()


def be(ctx, template: str) -> None:
    """Sign in as the organization's user for a role, creating it on first use."""
    if template == "admin":
        email = "admin@example.com"
    else:
        email = f"{template}@example.com"
        made = ctx.__dict__.setdefault("made", set())
        if email not in made:
            factories.make_user(ctx.org, template, email=email)
            made.add(email)
    ctx.client.cookies.clear()
    login(ctx.client, email)


def open_case(ctx, **extra) -> dict:
    body = {"category": "address_issue", "title": "Wrong door number", **extra}
    return ok(ctx.client.post(CASES, json=body), 201)


def request(ctx, action: str, subject: str, args: dict | None = None, **extra):
    body = {"action": action, "subject_id": subject, "args": args or {}, **extra}
    return ctx.client.post(ACTIONS, json=body)


def decide(ctx, action: dict, decision: str = "approve", note: str = ""):
    url = f"{ACTIONS}/{action['id']}/decide"
    return ctx.client.post(url, json={"decision": decision, "note": note})
