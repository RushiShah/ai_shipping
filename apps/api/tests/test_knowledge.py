from tests import factories
from tests.helpers import API, code, login
from tests.operations_helpers import be, ok

ARTICLES = f"{API}/knowledge"

DAMAGE = {
    "title": "Damaged shipments",
    "category": "claims",
    "body": "Photograph the packaging. Open a claim with the carrier within seven days.",
}


def _make(ctx, **extra) -> dict:
    return ok(ctx.client.post(ARTICLES, json={**DAMAGE, **extra}), 201)


def test_only_approved_articles_are_found_and_editing_withdraws_approval(ctx):
    article = _make(ctx)
    assert article["status"] == "draft"
    assert ok(ctx.client.get(f"{ARTICLES}/search", params={"q": "damaged"}))["items"] == []
    article = ok(ctx.client.post(f"{ARTICLES}/{article['id']}/approve", json={"version": 1}))
    found = ok(
        ctx.client.get(f"{ARTICLES}/search", params={"q": "how do I handle damaged goods?"})
    )["items"]
    assert [f["title"] for f in found] == ["Damaged shipments"] and "claim" in found[0]["excerpt"]
    edited = ok(
        ctx.client.put(
            f"{ARTICLES}/{article['id']}", json={**DAMAGE, "version": article["version"]}
        )
    )
    assert edited["status"] == "draft"
    assert ok(ctx.client.get(f"{ARTICLES}/search", params={"q": "damaged"}))["items"] == []
    stale = ctx.client.post(f"{ARTICLES}/{article['id']}/approve", json={"version": 1})
    assert code(stale) == "version_conflict"


def test_readers_see_only_approved_and_cannot_write(ctx):
    _make(ctx, title="Draft note")
    approved = _make(ctx)
    ok(ctx.client.post(f"{ARTICLES}/{approved['id']}/approve", json={"version": 1}))
    be(ctx, "viewer")
    listed = ok(ctx.client.get(ARTICLES))
    assert [a["title"] for a in listed["items"]] == ["Damaged shipments"]
    assert ctx.client.post(ARTICLES, json=DAMAGE).status_code == 403
    other = factories.make_org("Org B")
    factories.make_user(other, "org_admin", email="b@example.com")
    ctx.client.cookies.clear()
    login(ctx.client, "b@example.com")
    assert ok(ctx.client.get(ARTICLES))["total"] == 0
    assert ctx.client.get(f"{ARTICLES}/{approved['id']}").status_code == 404


def test_the_assistant_cites_an_approved_procedure(ctx):
    article = _make(ctx)
    ok(ctx.client.post(f"{ARTICLES}/{article['id']}/approve", json={"version": 1}))
    reply = ok(
        ctx.client.post(f"{API}/assistant/ask", json={"question": "How do I handle damage?"})
    )
    section = reply["message"]["answer"]["sections"][0]
    assert section["agent"] == "Knowledge Agent"
    link = section["statements"][0]["links"][0]
    assert link == {"type": "article", "id": article["id"], "label": "Damaged shipments"}
