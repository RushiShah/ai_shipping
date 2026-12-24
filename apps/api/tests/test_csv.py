import csv
import io

from tests.helpers import API, code, login

HEADER = (
    "reference,tracking_number,project,mode,service_level,carrier_code,origin_city,"
    "origin_country,destination_city,destination_country,planned_pickup,"
    "estimated_delivery,declared_value,declared_currency,package_count,weight,weight_unit"
)


def row(reference="IMP-1", project="Org A project", mode="road", origin="Pune", value=""):
    return (
        f"{reference},,{project},{mode},,,{origin},IN,Dubai,AE,,2027-01-10,"
        f"{value},{'USD' if value else ''},2,10.5,kg"
    )


def upload(ctx, text, commit=False, raw=None):
    content = raw if raw is not None else text.encode()
    return ctx.client.post(
        f"{API}/shipments/import",
        params={"commit": commit},
        files={"file": ("s.csv", content, "text/csv")},
    )


def total(ctx):
    return ctx.client.get(f"{API}/shipments").json()["total"]


def test_validate_creates_nothing_and_commit_creates_valid_rows(ctx):
    text = "\n".join([HEADER, row("IMP-1"), row("IMP-2", mode="rocket"), row("IMP-3")])
    checked = upload(ctx, text).json()
    assert (checked["total_rows"], checked["valid_rows"], checked["created"]) == (3, 2, 0)
    assert checked["errors"] == [
        {"row": 3, "column": "mode", "message": checked["errors"][0]["message"]}
    ]
    assert total(ctx) == 0
    done = upload(ctx, text, commit=True).json()
    assert done["created"] == 2 and total(ctx) == 2
    item = ctx.client.get(f"{API}/shipments", params={"q": "IMP-1"}).json()["items"][0]
    assert item["status"] == "draft" and item["data_origin"] == "import"
    detail = ctx.client.get(f"{API}/shipments/{item['id']}").json()
    assert detail["packages"][0]["weight"] == "10.500"


def test_excel_quirks_and_duplicates_are_reported_per_row(ctx):
    ctx.create(reference="EXISTS")
    text = "\r\n".join(
        [
            HEADER,
            row("A"),
            "",
            row("A"),
            row("EXISTS"),
            row("B", project="Nope"),
            row("C") + ",extra",
            ",,,,",
            "",
        ]
    )
    result = upload(ctx, "", raw=b"\xef\xbb\xbf" + text.encode()).json()
    assert result["valid_rows"] == 1
    assert {(e["row"], e["column"]) for e in result["errors"]} == {
        (4, "reference"),
        (5, "reference"),
        (6, "project"),
        (7, ""),
    }


def test_bad_files_are_refused_not_crashed(ctx):
    for raw, expected in [
        (b"\x89PNG\r\n\x1a\n\x00\x00", "invalid_file"),
        (b"", "invalid_file"),
        (b"reference,mode\nA,road\n", "missing_columns"),
        ((HEADER + ",surprise\n").encode(), "unknown_columns"),
        ((HEADER + "\n" + "x," * 3 + "\n" * 1 + (row() + "\n") * 2001).encode(), "too_many_rows"),
    ]:
        r = upload(ctx, "", raw=raw)
        assert r.status_code == 422 and code(r) == expected, (expected, r.text)
    r = upload(ctx, "", raw=b"a" * (2 * 1024 * 1024 + 1))
    assert r.status_code == 413 and code(r) == "file_too_large"


def test_export_neutralizes_formulas_and_honours_filters(ctx):
    ctx.create(reference="=1+1", origin_city="@cmd")
    ctx.create(reference="ROAD-2", mode="air")
    r = ctx.client.get(f"{API}/shipments/export", params={"mode": "road"})
    assert r.status_code == 200 and "attachment" in r.headers["content-disposition"]
    rows = list(csv.DictReader(io.StringIO(r.content.decode("utf-8-sig"))))
    assert len(rows) == 1
    assert rows[0]["reference"] == "'=1+1" and rows[0]["origin_city"] == "'@cmd"
    assert rows[0]["status"] == "draft"


def test_an_export_can_be_imported_again(ctx):
    ctx.create(reference="-DASH-1")
    exported = ctx.client.get(f"{API}/shipments/export").content
    result = upload(ctx, "", raw=exported).json()
    assert result["errors"][0]["message"].startswith("That shipment reference")
    renamed = exported.replace(b"'-DASH-1", b"'-DASH-2")
    assert upload(ctx, "", raw=renamed, commit=True).json()["created"] == 1
    assert ctx.client.get(f"{API}/shipments", params={"q": "-DASH-2"}).json()["total"] == 1


def test_project_limited_user_cannot_import_or_export_other_projects(ctx):
    ctx.create(reference="HIDDEN")
    mine = ctx.client.post(f"{API}/projects", json={"name": "Mine"}).json()["id"]
    role = next(
        r for r in ctx.client.get(f"{API}/roles").json()["items"] if r["template_key"] == "operator"
    )
    password = ctx.client.post(
        f"{API}/users",
        json={
            "email": "lim@example.com",
            "full_name": "L",
            "role_id": role["id"],
            "all_projects": False,
            "project_ids": [mine],
        },
    ).json()["temporary_password"]
    login(ctx.client, "lim@example.com", password)
    ctx.client.post(
        f"{API}/auth/password",
        json={"current_password": password, "new_password": "A-much-longer-pass"},
    )
    assert b"HIDDEN" not in ctx.client.get(f"{API}/shipments/export").content
    result = upload(ctx, "\n".join([HEADER, row("X")]), commit=True).json()
    assert result["created"] == 0 and result["errors"][0]["column"] == "project"


def test_template_has_the_import_columns(ctx):
    r = ctx.client.get(f"{API}/shipments/import-template")
    assert r.content.decode("utf-8-sig").strip() == HEADER
