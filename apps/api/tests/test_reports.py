import io

from openpyxl import load_workbook

from tests import factories
from tests.helpers import API, code, login
from tests.operations_helpers import be, ok, open_case

REPORTS = f"{API}/reports"


def test_a_shipment_report_has_columns_rows_summary_and_who_made_it(ctx):
    ctx.create(reference="SHP-1")
    ctx.create(reference="=HYPERLINK(1)", mode="air")
    report = ok(ctx.client.get(f"{REPORTS}/shipments"))
    assert report["columns"][0] == "Reference" and report["total"] == 2
    assert any("2 shipments" in line for line in report["summary"])
    assert report["generated_by"] == "org_admin" and report["generated_at"]
    by_air = ok(ctx.client.get(f"{REPORTS}/shipments", params={"mode": "air"}))
    assert by_air["total"] == 1 and by_air["filters"] == {"mode": "air"}


def test_files_open_and_hold_no_formulas(ctx):
    ctx.create(reference="=HYPERLINK(1)")
    csv = ctx.client.get(f"{REPORTS}/shipments/file", params={"format": "csv"})
    assert csv.status_code == 200 and "'=HYPERLINK(1)" in csv.content.decode("utf-8-sig")
    xlsx = ctx.client.get(f"{REPORTS}/shipments/file", params={"format": "xlsx"})
    book = load_workbook(io.BytesIO(xlsx.content))
    cells = [c for row in book["Report"].iter_rows() for c in row]
    assert any(c.value == "'=HYPERLINK(1)" for c in cells)
    assert not any(c.data_type == "f" for c in cells)
    pdf = ctx.client.get(f"{REPORTS}/shipments/file", params={"format": "pdf"})
    assert pdf.content.startswith(b"%PDF") and "attachment" in pdf.headers["content-disposition"]
    history = ok(ctx.client.get(f"{REPORTS}/history"))
    assert [r["format"] for r in history["items"]] == ["pdf", "xlsx", "csv"]


def test_every_kind_of_report_runs(ctx):
    shipment = ctx.create()
    open_case(ctx, shipment_id=shipment["id"])
    for kind in ("shipments", "carriers", "costs", "invoices", "exceptions"):
        report = ok(ctx.client.get(f"{REPORTS}/{kind}"))
        assert report["columns"] and report["summary"], kind
        assert ctx.client.get(f"{REPORTS}/{kind}/file", params={"format": "pdf"}).status_code == 200
    assert ok(ctx.client.get(f"{REPORTS}/exceptions"))["total"] == 1


def test_a_report_needs_the_records_permission_and_files_need_export(ctx):
    ctx.create()
    be(ctx, "viewer")
    ok(ctx.client.get(f"{REPORTS}/shipments"))
    refused = ctx.client.get(f"{REPORTS}/shipments/file", params={"format": "csv"})
    assert refused.status_code == 403
    assert code(ctx.client.get(f"{REPORTS}/invoices")) == "forbidden"


def test_reports_stay_inside_the_organization_and_the_projects(ctx):
    ctx.create()
    hidden = factories.add_project(ctx.org, "Other")
    factories.make_user(ctx.org, "operator", email="p@example.com")
    factories.limit_to_projects(ctx.org, "p@example.com", [hidden])
    ctx.client.cookies.clear()
    login(ctx.client, "p@example.com")
    assert ok(ctx.client.get(f"{REPORTS}/shipments"))["total"] == 0
    assert ok(ctx.client.get(f"{REPORTS}/history"))["total"] == 0
