from tests import factories
from tests.helpers import API, code, login
from tests.operations_helpers import be, ok

CHECKS = f"{API}/compliance/shipments"

BATTERY = {"description": "Lithium battery packs", "quantity": 2, "country_of_origin": ""}
SHIRTS = {"description": "Cotton t-shirts", "quantity": 10, "country_of_origin": "IN"}


def _titles(result: dict) -> str:
    return " | ".join(f["message"] for f in result["findings"])


def test_international_shipment_lists_missing_documents_and_restricted_goods(ctx):
    shipment = ctx.create(reference="SHP-1", mode="air", items=[BATTERY, SHIRTS])
    result = ok(ctx.client.get(f"{CHECKS}/{shipment['id']}"))
    assert result["international"] and result["rules_version"]
    codes = {f["code"] for f in result["findings"]}
    assert {"missing_document", "restricted_goods", "missing_origin", "check_by_hand"} <= codes
    text = _titles(result)
    assert "commercial invoice" in text and "packing list" in text and "air waybill" in text
    assert "Lithium battery packs" in text
    suggestion = next(s for s in result["hs_suggestions"] if s["item"] == "Cotton t-shirts")
    assert suggestion["code"] == "6109"
    assert "not a determination" in result["disclaimer"]
    assert result["review"] is None


def test_a_domestic_shipment_needs_no_customs_documents(ctx):
    shipment = ctx.create(destination_city="Delhi", destination_country="IN", items=[SHIRTS])
    result = ok(ctx.client.get(f"{CHECKS}/{shipment['id']}"))
    assert not result["international"]
    assert "missing_document" not in {f["code"] for f in result["findings"]}


def test_a_review_is_recorded_and_goes_stale_when_the_shipment_changes(ctx):
    shipment = ctx.create(items=[SHIRTS])
    url = f"{CHECKS}/{shipment['id']}"
    seen = ok(ctx.client.get(url))["findings_id"]
    body = {"status": "needs_attention", "note": "No paperwork", "version": 1}
    result = ok(ctx.client.post(f"{url}/review", json={**body, "findings_id": seen}))
    assert result["review"]["status"] == "needs_attention" and not result["review"]["stale"]
    ok(ctx.client.patch(f"{API}/shipments/{shipment['id']}", json={"version": 1, "mode": "air"}))
    assert ok(ctx.client.get(url))["review"]["stale"]
    old = ctx.client.post(
        f"{url}/review", json={"status": "cleared", "version": 1, "findings_id": "x"}
    )
    assert code(old) == "version_conflict"


def test_only_reviewers_may_review_and_other_organizations_see_nothing(ctx):
    shipment = ctx.create()
    url = f"{CHECKS}/{shipment['id']}"
    be(ctx, "operator")
    ok(ctx.client.get(url))
    refused = ctx.client.post(
        f"{url}/review", json={"status": "cleared", "version": 1, "findings_id": "x"}
    )
    assert refused.status_code == 403
    other = factories.make_org("Org B")
    factories.make_user(other, "org_admin", email="b@example.com")
    ctx.client.cookies.clear()
    login(ctx.client, "b@example.com")
    assert ctx.client.get(url).status_code == 404
    assert ok(ctx.client.get(CHECKS))["total"] == 0


def test_the_list_shows_open_international_shipments_with_counts(ctx):
    ctx.create(reference="SHP-1", items=[BATTERY])
    ctx.create(reference="SHP-2", destination_country="IN", destination_city="Delhi")
    listed = ok(ctx.client.get(CHECKS))
    assert [r["reference"] for r in listed["items"]] == ["SHP-1"]
    assert listed["items"][0]["problems"] >= 2 and listed["items"][0]["review"] is None
