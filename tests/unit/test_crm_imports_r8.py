"""R8 — the import of a CSV or an Excel file (CRX rung 6a, task 2735).

Spec: ``project-docs/specs/crm_complete.md`` §12 6a. Code: ``routes/crm/imports.py``.
The hermetic half is ``test_crm_import_plan.py`` and ``test_table_file.py``.

What this proves against a REAL Postgres, as the NON-privileged role of the phase-4
rehearsal, through the real ``/crm`` router, with two organizations:

1. The migration runs again with no change, and each table holds FORCE RLS.
2. Dark: an org off the flag, and an org off the CRM, gets 404 on each path, and
   ``GET /crm/mode`` says nothing. A member who is no admin gets 403.
3. Org A reads, changes, starts, stops and downloads no import of org B, and an
   import of A writes in A only.
4. The plan says what the write then does: new, duplicate and bad rows.
5. Skip leaves a record as it was. Update writes the cells that hold a value.
6. A crash between two batches loses nothing, and "start" goes on. A second import
   of the same file makes no record.
7. One Undo takes back exactly what the import made. It keeps a record that a
   person touched, and a lead that has a note.
8. Nothing goes out: no core event, no mail, no notification.
9. A Mirror CRM is refused. A flag that goes off pauses the run.
10. The download is safe for a spreadsheet.

Without the database every test here SKIPS, and the run reads green. A skip is
not a pass. The mutations that turn this file red are in the pull request.
"""

# ruff: noqa: F811 - the fixtures come in by import and are used as arguments
from __future__ import annotations

import csv
import io
import json
import time
import uuid
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings
from gateway.routes.crm import imports
from sqlalchemy import text

from tests.unit._tenant_ladder import HARNESS_POLICY, tenant_engine_scope
from tests.unit.test_crm_product_r8 import _admin, _app_dsn, _call, _member, _scalar
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

_MIGRATIONS = Path(__file__).resolve().parents[2] / "infra" / "postgres"
_TABLES = ("crm_import_runs", "crm_import_rows")
PATH = "/crm/imports"
_WIPE = ("crm_import_rows", "crm_import_runs", "crm_status_changes", "crm_activities",
         "crm_leads", "crm_contacts", "crm_companies", "crm_change_log", "crm_lead_statuses",
         "crm_lost_reasons", "crm_field_defs", "crm_settings")


@pytest.fixture
def ns(promoted, monkeypatch):
    """Two Native orgs with the CRM and the import on. No writer starts by itself:
    a test drives the batches with :func:`_run_all`."""
    from tests.unit._crm_fakes import crm_switch_on

    crm_switch_on(monkeypatch, "*")
    monkeypatch.setattr(get_settings(), "crm_import_orgs", "*", raising=False)
    monkeypatch.setattr(imports, "_spawn", lambda _org, _run: None)
    orgs = (promoted.org_a, promoted.org_b)

    def wipe(c: Any) -> None:
        for org in orgs:
            for table in _WIPE:
                c.execute(text(f"DELETE FROM {table} WHERE organization_id = "
                               "CAST(:o AS uuid)"), {"o": org})

    with promoted.admin_engine.begin() as c:
        wipe(c)
        for org in orgs:
            o = {"o": org}
            c.execute(text("INSERT INTO crm_settings (organization_id, mode, access) "
                           "VALUES (CAST(:o AS uuid), 'native', 'everyone')"), o)
            c.execute(text("INSERT INTO crm_lead_statuses (organization_id, name, position, "
                           "type, is_default) VALUES (CAST(:o AS uuid), 'New', 0, 'open', true), "
                           "(CAST(:o AS uuid), 'Talking', 1, 'ongoing', false)"), o)
            c.execute(text("INSERT INTO crm_field_defs (organization_id, entity, key, label, "
                           "type, source) VALUES (CAST(:o AS uuid), 'lead', 'visit', 'Visit', "
                           "'date', 'manual'), (CAST(:o AS uuid), 'lead', 'score', 'Score', "
                           "'decimal', 'manual')"), o)
    yield promoted
    with promoted.admin_engine.begin() as c:
        wipe(c)


# ── The helpers ─────────────────────────────────────────────────────────────


async def _send(p: Any, user: Any, raw: bytes, *, entity: str = "leads", name: str = "a.csv",
                sheet: str | None = None) -> Any:
    """An upload through the real router, as bytes."""
    import httpx
    from acb_auth import get_current_user
    from acb_common.db import bind_tenant, clear_tenant, release_tenant

    from tests.unit._crm_app import crm_app

    async def caller() -> Any:
        bind_tenant(user.organization_id)
        return user

    app = crm_app()
    app.dependency_overrides[get_current_user] = caller
    scope = clear_tenant()
    params = {"entity": entity, "name": name, **({"sheet": sheet} if sheet else {})}
    try:
        async with tenant_engine_scope(_app_dsn(p)):
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://crm.test") as cl:
                return await cl.post(PATH, params=params, content=raw)
    finally:
        release_tenant(scope)


async def _upload(p: Any, org: str, raw: str | bytes, **more: Any) -> dict[str, Any]:
    r = await _send(p, _admin(org), raw.encode() if isinstance(raw, str) else raw, **more)
    assert r.status_code == 201, r.text
    return r.json()


async def _ok(p: Any, org: str, method: str, path: str, body: Any = None,
              status: int = 200) -> Any:
    r = await _call(p, _admin(org), method, path, body)
    assert r.status_code == status, r.text
    return r.json() if r.content and "json" in r.headers.get("content-type", "") else r.text


async def _write(p: Any, org: str, run_id: str, batches: int = 99) -> None:
    from acb_common.db import bind_tenant, release_tenant

    async with tenant_engine_scope(_app_dsn(p)):
        token = bind_tenant(org)
        try:
            for _ in range(batches):
                if not await imports.write_batch(org, run_id):
                    return
        finally:
            release_tenant(token)


async def _import(p: Any, org: str, raw: str | bytes, *, patch: dict | None = None,
                  **more: Any) -> dict[str, Any]:
    """Upload, change, start and write. The answer is the import at its end."""
    run = await _upload(p, org, raw, **more)
    path = f"{PATH}/{run['id']}"
    if patch:
        await _ok(p, org, "PATCH", path, patch)
    await _ok(p, org, "POST", path + "/start")
    await _write(p, org, run["id"])
    return await _ok(p, org, "GET", path)


def _rows(p: Any, org: str, sql: str) -> list[Any]:
    with p.admin_engine.connect() as c:
        return c.execute(text(sql), {"o": org}).fetchall()


def _leads(p: Any, org: str) -> list[Any]:
    return _rows(p, org, "SELECT * FROM crm_leads WHERE organization_id = CAST(:o AS uuid) "
                         "ORDER BY email NULLS LAST, lead_name")


def _count(p: Any, org: str, table: str) -> int:
    return int(_scalar(p, f"SELECT count(*) FROM {table} WHERE organization_id = "
                          "CAST(:o AS uuid)", o=org))


async def _undo(p: Any, org: str, change_id: str, status: int = 200) -> Any:
    return await _ok(p, org, "POST", f"/crm/change-history/{change_id}/undo", {}, status=status)


CSV = ("Name,Email,Phone,Company\n"
       "Asha Rao,asha@x.test,+91 98765 43210,Acme\n"
       "Ben Roy,ben@x.test,,Beta\n"
       "Cara,,,\n")


# ── 1. The migration ────────────────────────────────────────────────────────


def test_r8_the_migration_runs_again_and_forces_rls(ns) -> None:
    found = [f for f in _MIGRATIONS.glob("*.sql")
             if "CREATE TABLE IF NOT EXISTS crm_import_rows" in f.read_text(encoding="utf-8")]
    assert len(found) == 1
    sql = found[0].read_text(encoding="utf-8")
    raw = ns.admin_engine.raw_connection()
    try:
        raw.autocommit = True
        with raw.cursor() as cur:
            cur.execute(sql)
            cur.execute(sql)
    finally:
        raw.close()
    for table in _TABLES:
        assert _scalar(ns, "SELECT relrowsecurity AND relforcerowsecurity FROM pg_class "
                           "WHERE oid = to_regclass(:t)", t=table) is True
        names = _rows(ns, ns.org_a, "SELECT policyname FROM pg_policies WHERE tablename = "
                                    f"'{table}'")
        assert {n[0] for n in names} - {HARNESS_POLICY} == {f"{table}_tenant_isolation"}


# ── 2. Dark, and the admin ──────────────────────────────────────────────────


def _paths(run_id: str) -> list[tuple[str, str, Any]]:
    one = f"{PATH}/{run_id}"
    return [("GET", PATH, None), ("GET", one, None), ("PATCH", one, {}), ("PATCH", one, "bad"),
            ("DELETE", one, None), ("POST", one + "/start", None), ("POST", one + "/stop", None),
            ("GET", one + "/report.csv", None)]


async def test_r8_a_dark_org_gets_404_and_the_mode_says_nothing(ns, app_engine, monkeypatch) -> None:
    run = await _upload(ns, ns.org_a, CSV)
    mode = await _ok(ns, ns.org_a, "GET", "/crm/mode")
    assert mode["imports"] is True
    for value in ("", ns.org_b):
        monkeypatch.setattr(get_settings(), "crm_import_orgs", value, raising=False)
        for method, path, body in _paths(run["id"]):
            r = await _call(ns, _admin(ns.org_a), method, path, body)
            assert r.status_code == 404, (method, path, r.status_code)
        assert (await _send(ns, _admin(ns.org_a), b"x", entity="nope")).status_code == 404
        assert "imports" not in await _ok(ns, ns.org_a, "GET", "/crm/mode")


async def test_r8_a_member_gets_403(ns, app_engine) -> None:
    run = await _upload(ns, ns.org_a, CSV)
    for method, path, body in _paths(run["id"]):
        r = await _call(ns, _member(ns.org_a), method, path, body)
        assert r.status_code == 403, (method, path, r.status_code)
    assert (await _send(ns, _member(ns.org_a), CSV.encode())).status_code == 403


# ── 3. Two companies ────────────────────────────────────────────────────────


async def test_r8_org_a_reaches_no_import_of_org_b(ns, app_engine) -> None:
    run = await _upload(ns, ns.org_b, CSV)
    for method, path, body in _paths(run["id"])[1:]:
        want = 422 if body == "bad" else 404
        r = await _call(ns, _admin(ns.org_a), method, path, body)
        assert r.status_code == want, (method, path, r.status_code)
    assert (await _ok(ns, ns.org_a, "GET", PATH))["imports"] == []
    # The writer takes the org of the caller, so B's id in A's session finds nothing.
    from fastapi import HTTPException
    with pytest.raises(HTTPException):
        await _write(ns, ns.org_a, run["id"])
    assert await _ok(ns, ns.org_b, "GET", f"{PATH}/{run['id']}")


async def test_r8_an_import_writes_in_its_own_org_only(ns, app_engine) -> None:
    with ns.admin_engine.begin() as c:
        # B has the same person. A does not see it, and it is no duplicate of A.
        c.execute(text("INSERT INTO crm_leads (organization_id, lead_name, email, status_id) "
                       "SELECT CAST(:o AS uuid), 'Asha', 'asha@x.test', id FROM crm_lead_statuses "
                       "WHERE organization_id = CAST(:o AS uuid) AND name = 'New'"),
                  {"o": ns.org_b})
    raw = ("Email,Organization id,tenant,Owner\n"
           f"asha@x.test,{ns.org_b},{ns.org_b},admin@other.test\n")
    done = await _import(ns, ns.org_a, raw)
    assert done["counts"]["made"] == 1 and done["counts"]["noted"] == 1
    lead = _leads(ns, ns.org_a)[0]
    assert str(lead.organization_id) == str(ns.org_a)
    assert lead.owner_email == _admin(ns.org_a).email
    assert len(_leads(ns, ns.org_b)) == 1


async def test_r8_rls_hides_the_rows_of_the_file(ns, app_engine) -> None:
    from tests.unit.test_crm_product_r8 import _in_org

    await _upload(ns, ns.org_b, CSV)

    async def see(db: Any) -> int:
        return (await db.execute(text("SELECT count(*) FROM crm_import_rows"))).scalar()

    assert await _in_org(ns, ns.org_a, see) == 0
    assert await _in_org(ns, ns.org_b, see) == 3


# ── 4. The plan is the write ────────────────────────────────────────────────


async def test_r8_the_plan_says_what_the_write_does(ns, app_engine) -> None:
    await _import(ns, ns.org_a, "Email\nold@x.test\n")
    raw = ("Full name,E-mail,Mobile,Company,Visit,Score,Status,Colour\n"
           "Asha Rao,asha@x.test,9876543210,Acme,25/12/2026,\"1,200.5\",talking,red\n"
           "Old One,OLD@x.test,,,,,,\n"
           "Asha Again,ASHA@x.test,,,,,,\n"
           "Bad Mail,not-a-mail,,,,,,\n"
           "asha rao,,+91 98765-43210,,,,,\n"
           ",,,,,,,x\n")
    run = await _upload(ns, ns.org_a, raw)
    plan = run["plan"]
    assert _count(ns, ns.org_a, "crm_leads") == 1
    assert [c["field"] for c in plan["columns"]] == [
        "full_name", "email", "mobile", "organization_name", "custom.visit", "custom.score",
        "status_id", None]
    assert {k: plan["counts"][k] for k in ("new", "match", "in_file", "bad")} == {
        "new": 1, "match": 3, "in_file": 2, "bad": 2}
    assert plan["blocked"] is None
    assert [m["n"] for m in plan["matches"]] == [3, 4, 6]
    assert plan["matches"][1]["why"] == "Same email as row 2 of this file"
    assert [p["n"] for p in plan["problems"]] == [5, 7]
    await _ok(ns, ns.org_a, "POST", f"{PATH}/{run['id']}/start")
    await _write(ns, ns.org_a, run["id"])
    done = await _ok(ns, ns.org_a, "GET", f"{PATH}/{run['id']}")
    assert done["state"] == "done"
    assert {k: done["counts"][k] for k in ("made", "skipped", "bad")} == {
        "made": 1, "skipped": 3, "bad": 2}
    lead = next(x for x in _leads(ns, ns.org_a) if x.email == "asha@x.test")
    assert (lead.first_name, lead.last_name, lead.source) == ("Asha", "Rao", "import")
    assert lead.custom == {"visit": "2026-12-25", "score": 1200.5}
    assert _scalar(ns, "SELECT name FROM crm_lead_statuses WHERE id = :i",
                   i=lead.status_id) == "Talking"


async def test_r8_a_date_with_two_readings_stops_the_start(ns, app_engine) -> None:
    run = await _upload(ns, ns.org_a, "Email,Visit\na@x.test,03/04/2026\nb@x.test,\n")
    # One row could come in. The question alone stops the start.
    assert run["plan"]["counts"]["new"] == 1
    assert run["plan"]["questions"][0]["answer"] is None and run["plan"]["blocked"]
    path = f"{PATH}/{run['id']}"
    r = await _call(ns, _admin(ns.org_a), "POST", path + "/start")
    assert r.status_code == 409 and not _leads(ns, ns.org_a)
    await _ok(ns, ns.org_a, "PATCH", path, {"date_order": "mdy"})
    await _ok(ns, ns.org_a, "POST", path + "/start")
    await _write(ns, ns.org_a, run["id"])
    assert _leads(ns, ns.org_a)[0].custom == {"visit": "2026-03-04"}


async def test_r8_people_bring_their_company_once(ns, app_engine) -> None:
    raw = ("Name,Email,Company\nAsha,a@x.test,Acme\nBen,b@x.test, ACME \nCara,c@x.test,Beta\n")
    done = await _import(ns, ns.org_a, raw, entity="contacts")
    assert done["counts"]["made"] == 3
    assert [r.name for r in _rows(ns, ns.org_a, "SELECT name FROM crm_companies WHERE "
                                  "organization_id = CAST(:o AS uuid) ORDER BY name")] == [
        "Acme", "Beta"]
    assert _scalar(ns, "SELECT count(DISTINCT company_id) FROM crm_contacts WHERE "
                       "organization_id = CAST(:o AS uuid)", o=ns.org_a) == 2


async def test_r8_companies_match_on_the_site_or_the_name(ns, app_engine) -> None:
    await _import(ns, ns.org_a, "Company,Website\nAcme,https://www.acme.test\n",
                  entity="organizations")
    run = await _upload(ns, ns.org_a, "Company,Website\nAcme India,acme.test/in\nacme ,\nNew,\n",
                        entity="organizations")
    assert run["plan"]["counts"]["match"] == 2 and run["plan"]["counts"]["new"] == 1


async def test_r8_one_row_that_the_database_refuses_loses_no_other(ns, app_engine,
                                                                   monkeypatch) -> None:
    real = imports._make

    async def make(db: Any, b: Any, row: Any) -> None:
        await real(db, b, row)
        if row.email == "ben@x.test":
            await db.execute(text("SELECT 1/0"))

    monkeypatch.setattr(imports, "_make", make)
    done = await _import(ns, ns.org_a, CSV)
    assert done["counts"]["made"] == 2 and done["counts"]["bad"] == 1
    assert [x.email for x in _leads(ns, ns.org_a)] == ["asha@x.test", None]


# ── 5. Skip and update ──────────────────────────────────────────────────────


async def test_r8_skip_leaves_the_record_and_update_writes_the_cells(ns, app_engine) -> None:
    await _import(ns, ns.org_a, CSV)
    raw = "Name,Email,Phone,Company,Status\nAsha Rao,asha@x.test,,Acme Two,Talking\n"
    before = _leads(ns, ns.org_a)[0]
    run = await _upload(ns, ns.org_a, raw)
    assert run["plan"]["blocked"]  # nothing new, and the duplicates are skipped
    path = f"{PATH}/{run['id']}"
    out = await _ok(ns, ns.org_a, "PATCH", path, {"on_match": "update"})
    assert out["plan"]["blocked"] is None
    await _ok(ns, ns.org_a, "POST", path + "/start")
    await _write(ns, ns.org_a, run["id"])
    done = await _ok(ns, ns.org_a, "GET", path)
    assert done["counts"]["changed"] == 1 and done["counts"]["made"] == 0
    after = _leads(ns, ns.org_a)[0]
    assert after.organization_name == "Acme Two"
    assert after.phone == before.phone, "an empty cell clears nothing"
    assert after.status_id == before.status_id, "an import moves no stage"
    await _undo(ns, ns.org_a, done["change_id"])
    assert _leads(ns, ns.org_a)[0].organization_name == "Acme"


OFFICE = ("Name,Email,Phone,Industry\n"
          "Dev Shah,dev@x.test,9876543210,Steel\n"
          "Esha Nair,,9876543210,Paper\n"
          "Asha Rao,,9876543210,Glass\n")


@pytest.mark.parametrize("on_match", ["skip", "update"])
async def test_r8_the_phone_of_an_office_joins_no_two_people(ns, app_engine, on_match) -> None:
    """Asha is there. Dev has another email, and Esha another name. Each one has
    the phone of the office, and each one comes in as a person."""
    await _import(ns, ns.org_a, CSV)
    done = await _import(ns, ns.org_a, OFFICE, patch={"on_match": on_match})
    assert done["counts"]["made"] == 2
    assert done["counts"]["changed" if on_match == "update" else "skipped"] == 1
    by = {x.lead_name: x for x in _leads(ns, ns.org_a)}
    assert {"Asha Rao", "Dev Shah", "Esha Nair"} <= by.keys()
    asha = by["Asha Rao"]
    assert (asha.email, asha.industry) == (
        "asha@x.test", "Glass" if on_match == "update" else None)


async def test_r8_the_phone_of_an_office_in_one_file(ns, app_engine) -> None:
    raw = "Name,Email,Phone\nA One,a@x.test,9876543210\nB Two,b@x.test,9876543210\n,,9876543210\n"
    done = await _import(ns, ns.org_a, raw, entity="contacts")
    assert done["counts"]["made"] == 3
    again = await _upload(ns, ns.org_a, raw, entity="contacts")
    assert again["plan"]["counts"]["new"] == 0, "a second run makes nothing"


async def test_r8_a_lead_that_became_a_deal_is_no_duplicate(ns, app_engine) -> None:
    await _import(ns, ns.org_a, CSV)
    with ns.admin_engine.begin() as c:
        c.execute(text(
            "WITH s AS (INSERT INTO crm_deal_statuses (organization_id, name, position, type) "
            "VALUES (CAST(:o AS uuid), 'Open', 0, 'open') RETURNING id), d AS ("
            "INSERT INTO crm_deals (organization_id, name, status_id) "
            "SELECT CAST(:o AS uuid), 'Deal', id FROM s RETURNING id) "
            "UPDATE crm_leads SET converted_deal_id = d.id FROM d "
            "WHERE organization_id = CAST(:o AS uuid)"), {"o": ns.org_a})
    try:
        run = await _upload(ns, ns.org_a, "Email\nben@x.test\n")
        assert run["plan"]["counts"]["new"] == 1
    finally:
        with ns.admin_engine.begin() as c:
            for sql in ("UPDATE crm_leads SET converted_deal_id = NULL", "DELETE FROM crm_deals",
                        "DELETE FROM crm_deal_statuses"):
                c.execute(text(f"{sql} WHERE organization_id = CAST(:o AS uuid)"),
                          {"o": ns.org_a})


async def test_r8_a_person_of_the_crm_is_no_new_lead(ns, app_engine) -> None:
    await _import(ns, ns.org_a, CSV, entity="contacts")
    run = await _upload(ns, ns.org_a, CSV)
    assert run["plan"]["counts"]["match"] == 2
    assert "person" in run["plan"]["matches"][0]["why"]
    await _ok(ns, ns.org_a, "PATCH", f"{PATH}/{run['id']}", {"on_match": "update"})
    await _ok(ns, ns.org_a, "POST", f"{PATH}/{run['id']}/start")
    await _write(ns, ns.org_a, run["id"])
    assert [x.lead_name for x in _leads(ns, ns.org_a)] == ["Cara"]


# ── 6. A crash, and a second run ────────────────────────────────────────────


async def test_r8_a_crash_goes_on_and_a_second_run_makes_nothing(ns, app_engine,
                                                                 monkeypatch) -> None:
    monkeypatch.setattr(imports, "BATCH", 10)
    raw = "Email\n" + "".join(f"p{i}@x.test\n" for i in range(35))
    run = await _upload(ns, ns.org_a, raw)
    path = f"{PATH}/{run['id']}"
    await _ok(ns, ns.org_a, "POST", path + "/start")
    await _write(ns, ns.org_a, run["id"], batches=2)
    with ns.admin_engine.begin() as c:
        c.execute(text("UPDATE crm_import_runs SET beat_at = now() - interval '5 minutes'"))
    half = await _ok(ns, ns.org_a, "GET", path)
    assert (half["state"], half["done"], half["paused"]) == ("running", 20, True)
    again = await _ok(ns, ns.org_a, "POST", path + "/start")
    assert again["paused"] is False
    await _write(ns, ns.org_a, run["id"])
    done = await _ok(ns, ns.org_a, "GET", path)
    assert done["counts"]["made"] == 35 and len(_leads(ns, ns.org_a)) == 35
    r = await _call(ns, _admin(ns.org_a), "POST", path + "/start")
    assert r.status_code == 409
    second = await _upload(ns, ns.org_a, raw)
    assert second["plan"]["counts"]["new"] == 0 and second["plan"]["blocked"]
    assert second["plan"]["before"], "the plan says that this file came in before"


async def test_r8_a_batch_that_fails_leaves_nothing_behind(ns, app_engine, monkeypatch) -> None:
    run = await _upload(ns, ns.org_a, CSV)
    await _ok(ns, ns.org_a, "POST", f"{PATH}/{run['id']}/start")
    monkeypatch.setattr(imports, "_SAVE_ROWS_SQL", "SELECT 1/0")
    with pytest.raises(Exception, match=r"server expects|zero"):
        await _write(ns, ns.org_a, run["id"])
    assert _leads(ns, ns.org_a) == []


async def test_r8_stop_ends_the_import_and_keeps_what_it_made(ns, app_engine, monkeypatch) -> None:
    monkeypatch.setattr(imports, "BATCH", 1)
    run = await _upload(ns, ns.org_a, CSV)
    path = f"{PATH}/{run['id']}"
    await _ok(ns, ns.org_a, "POST", path + "/start")
    await _write(ns, ns.org_a, run["id"], batches=1)
    done = await _ok(ns, ns.org_a, "POST", path + "/stop")
    assert done["state"] == "done" and done["counts"]["made"] == 1 and done["change_id"]
    await _write(ns, ns.org_a, run["id"])
    assert len(_leads(ns, ns.org_a)) == 1
    await _undo(ns, ns.org_a, done["change_id"])
    assert _leads(ns, ns.org_a) == []


# ── 7. The Undo ─────────────────────────────────────────────────────────────


async def test_r8_undo_takes_back_exactly_what_it_made(ns, app_engine) -> None:
    mine = await _ok(ns, ns.org_a, "POST", "/crm/organizations", {"name": "Acme"}, status=201)
    await _import(ns, ns.org_b, CSV, entity="contacts")
    done = await _import(ns, ns.org_a, CSV, entity="contacts")
    assert _count(ns, ns.org_a, "crm_companies") == 2
    await _undo(ns, ns.org_a, done["change_id"])
    assert _count(ns, ns.org_a, "crm_contacts") == 0
    assert [str(r.id) for r in _rows(ns, ns.org_a, "SELECT id FROM crm_companies WHERE "
                                     "organization_id = CAST(:o AS uuid)")] == [mine["id"]]
    assert _count(ns, ns.org_b, "crm_contacts") == 3
    assert (await _ok(ns, ns.org_a, "GET", f"{PATH}/{done['id']}"))["state"] == "undone"
    r = await _call(ns, _admin(ns.org_a), "POST",
                    f"/crm/change-history/{done['change_id']}/undo", {})
    assert r.status_code == 409


async def test_r8_the_undo_of_the_screen_is_the_one_of_the_history(ns, app_engine) -> None:
    """Mutation: no check of the organization in the read -> the 404 is red."""
    done = await _import(ns, ns.org_a, CSV)
    r = await _call(ns, _admin(ns.org_b), "POST", f"{PATH}/{done['id']}/undo", {})
    assert r.status_code == 404
    back = await _ok(ns, ns.org_a, "POST", f"{PATH}/{done['id']}/undo", {})
    assert (back["state"], _count(ns, ns.org_a, "crm_leads")) == ("undone", 0)
    r = await _call(ns, _admin(ns.org_a), "POST", f"{PATH}/{done['id']}/undo", {})
    assert r.status_code == 409


async def test_r8_undo_keeps_what_a_person_worked_on(ns, app_engine) -> None:
    done = await _import(ns, ns.org_a, CSV)
    by = {x.lead_name: str(x.id) for x in _leads(ns, ns.org_a)}
    await _ok(ns, ns.org_a, "PATCH", f"/crm/leads/{by['Asha Rao']}", {"industry": "Steel"})
    with ns.admin_engine.begin() as c:
        c.execute(text("INSERT INTO crm_activities (organization_id, lead_id, type, body, "
                       "created_by) VALUES (CAST(:o AS uuid), CAST(:l AS uuid), 'note', 'Hi', "
                       "'x@x.test')"), {"o": ns.org_a, "l": by["Ben Roy"]})
    await _undo(ns, ns.org_a, done["change_id"])
    assert sorted(x.lead_name for x in _leads(ns, ns.org_a)) == ["Asha Rao", "Ben Roy"]
    out = await _ok(ns, ns.org_a, "GET", f"{PATH}/{done['id']}")
    assert out["counts"]["out"] == 1 and out["counts"]["kept"] == 2


async def test_r8_undo_of_an_update_keeps_a_newer_value(ns, app_engine) -> None:
    await _import(ns, ns.org_a, CSV)
    done = await _import(ns, ns.org_a, "Email,Industry,Company\nasha@x.test,Steel,Acme Two\n",
                         patch={"on_match": "update"})
    lead = _leads(ns, ns.org_a)[0]
    await _ok(ns, ns.org_a, "PATCH", f"/crm/leads/{lead.id}", {"industry": "Paper"})
    await _undo(ns, ns.org_a, done["change_id"])
    lead = _leads(ns, ns.org_a)[0]
    assert (lead.industry, lead.organization_name) == ("Paper", "Acme")


async def test_r8_the_undo_of_the_later_import_leaves_the_earlier_one_its_undo(
        ns, app_engine) -> None:
    first = await _import(ns, ns.org_a, CSV)
    raw = "Email,Industry\nasha@x.test,Steel\nasha@x.test,Paper\n"
    second = await _import(ns, ns.org_a, raw, patch={"on_match": "update"})
    third = await _import(ns, ns.org_a, "Email,Industry\nasha@x.test,Glass\n",
                          patch={"on_match": "update"})
    for run in (third, second, first):
        await _undo(ns, ns.org_a, run["change_id"])
    assert _leads(ns, ns.org_a) == []


async def test_r8_undo_of_an_update_after_an_import_that_left_out_rows(ns, app_engine) -> None:
    """A row that was left out wrote nothing, and the Undo of a later import walks it."""
    first = await _import(ns, ns.org_a, CSV + "Bad,not-an-email,,\nAsha Rao,asha@x.test,,\n")
    assert (first["counts"]["bad"], first["counts"]["skipped"]) == (1, 1)
    assert _scalar(ns, "SELECT count(*) FROM crm_import_rows WHERE jsonb_typeof(writes) = "
                       "'null'") == 0
    # And a stored null of JSON breaks no Undo.
    with ns.admin_engine.begin() as c:
        c.execute(text("UPDATE crm_import_rows SET writes = 'null'::jsonb WHERE writes IS NULL"))
    second = await _import(ns, ns.org_a, "Email,Industry\nasha@x.test,Steel\n",
                           patch={"on_match": "update"})
    assert second["counts"]["changed"] == 1
    await _undo(ns, ns.org_a, second["change_id"])
    assert _leads(ns, ns.org_a)[0].industry is None
    await _undo(ns, ns.org_a, first["change_id"])
    assert _leads(ns, ns.org_a) == []


async def test_r8_the_undo_takes_its_turn_before_it_locks_a_record(ns, app_engine) -> None:
    import asyncio

    done = await _import(ns, ns.org_a, CSV)
    with ns.admin_engine.connect() as c, ns.admin_engine.connect() as other:
        c.execute(text(imports._TURN_SQL), {"key": f"crm:import:{ns.org_a}"})
        undo = asyncio.create_task(_undo(ns, ns.org_a, done["change_id"]))
        await asyncio.sleep(1.5)
        assert not undo.done()
        assert len(other.execute(text(
            "SELECT id FROM crm_leads WHERE organization_id = CAST(:o AS uuid) "
            "FOR UPDATE NOWAIT"), {"o": ns.org_a}).fetchall()) == 3
        other.rollback()
        c.rollback()
        await asyncio.wait_for(undo, 20)
    assert _leads(ns, ns.org_a) == []


async def test_r8_the_undo_of_the_later_import_hides_no_work_of_a_person(ns, app_engine) -> None:
    first = await _import(ns, ns.org_a, CSV)
    second = await _import(ns, ns.org_a, "Email,Industry\nasha@x.test,Steel\n",
                           patch={"on_match": "update"})
    lead = _leads(ns, ns.org_a)[0]
    await _ok(ns, ns.org_a, "PATCH", f"/crm/leads/{lead.id}", {"website": "https://w.test"})
    await _undo(ns, ns.org_a, second["change_id"])
    await _undo(ns, ns.org_a, first["change_id"])
    assert [x.email for x in _leads(ns, ns.org_a)] == ["asha@x.test"]


@pytest.mark.parametrize(("entity", "kind"), [("leads", "lead"), ("contacts", "contact")])
async def test_r8_a_record_that_a_form_points_to_stays(ns, app_engine, entity, kind) -> None:
    done = await _import(ns, ns.org_a, CSV, entity=entity)
    sql = (f"SELECT id FROM crm_{entity} WHERE organization_id = CAST(:o AS uuid) "
           "ORDER BY email NULLS LAST")
    lead = _rows(ns, ns.org_a, sql)[0]
    with ns.admin_engine.begin() as c:
        c.execute(text("WITH f AS (INSERT INTO crm_forms (organization_id, name, owner_rule, "
                       "thank_you, created_by) VALUES (CAST(:o AS uuid), 'F', "
                       "'{\"kind\": \"member\"}', '{\"kind\": \"message\"}', 'a@x.test') "
                       "RETURNING id) INSERT INTO crm_form_submissions (organization_id, "
                       "form_id, outcome, record_kind, record_id) SELECT CAST(:o AS uuid), id, "
                       "'linked', :k, CAST(:l AS uuid) FROM f"),
                  {"o": ns.org_a, "l": str(lead.id), "k": kind})
    try:
        await _undo(ns, ns.org_a, done["change_id"])
        assert [x.id for x in _rows(ns, ns.org_a, sql)] == [lead.id]
    finally:
        with ns.admin_engine.begin() as c:
            for table in ("crm_form_submissions", "crm_forms"):
                c.execute(text(f"DELETE FROM {table} WHERE organization_id = "
                               "CAST(:o AS uuid)"), {"o": ns.org_a})


async def test_r8_the_undo_ends_after_thirty_days(ns, app_engine) -> None:
    done = await _import(ns, ns.org_a, CSV)
    assert done["can_undo"] is True and done["has_rows"] is True
    with ns.admin_engine.begin() as c:
        c.execute(text("UPDATE crm_import_runs SET finished_at = now() - interval '31 days'"))
    r = await _call(ns, _admin(ns.org_a), "POST",
                    f"/crm/change-history/{done['change_id']}/undo", {})
    assert r.status_code == 409 and "30 days" in r.text
    assert len(_leads(ns, ns.org_a)) == 3
    old = await _ok(ns, ns.org_a, "GET", f"{PATH}/{done['id']}")
    assert old["can_undo"] is False and old["has_rows"] is False


# ── 7b. The job ─────────────────────────────────────────────────────────────


async def _tick(p: Any, monkeypatch: Any, *, clean: bool) -> None:
    from gateway.routes.crm import import_job

    async def orgs() -> list[str]:
        return [p.org_a, p.org_b]

    monkeypatch.setattr(import_job, "_orgs", orgs)
    async with tenant_engine_scope(_app_dsn(p)):
        await import_job.run_tick(clean=clean)


async def test_r8_the_job_cleans_each_org_also_a_dark_one(ns, app_engine, monkeypatch) -> None:
    old = await _import(ns, ns.org_a, CSV)
    other = await _import(ns, ns.org_b, CSV)
    draft = await _upload(ns, ns.org_a, "Email\nz@x.test\n")
    stuck = await _upload(ns, ns.org_a, "Email\ny@x.test\n")
    await _ok(ns, ns.org_a, "POST", f"{PATH}/{stuck['id']}/start")
    with ns.admin_engine.begin() as c:
        for sql, run in (("finished_at = now() - interval '31 days'", old),
                         ("created_at = now() - interval '8 days'", draft),
                         ("beat_at = now() - interval '8 days'", stuck)):
            c.execute(text(f"UPDATE crm_import_runs SET {sql} WHERE id = CAST(:i AS uuid)"),
                      {"i": run["id"]})
    monkeypatch.setattr(get_settings(), "crm_import_orgs", "", raising=False)
    await _tick(ns, monkeypatch, clean=True)
    monkeypatch.setattr(get_settings(), "crm_import_orgs", "*", raising=False)

    def left(run: dict) -> int:
        return _scalar(ns, "SELECT count(*) FROM crm_import_rows WHERE run_id = "
                           "CAST(:i AS uuid)", i=run["id"])

    assert left(old) == 0 and left(other) == 3 and left(draft) == 0
    assert (await _ok(ns, ns.org_a, "GET", f"{PATH}/{old['id']}"))["counts"]["made"] == 3
    assert (await _call(ns, _admin(ns.org_a), "GET", f"{PATH}/{draft['id']}")).status_code == 404
    assert (await _ok(ns, ns.org_a, "GET", f"{PATH}/{stuck['id']}"))["state"] == "done"


async def test_r8_the_job_goes_on_with_a_lost_run(ns, app_engine, monkeypatch) -> None:
    run = await _upload(ns, ns.org_a, CSV)
    await _ok(ns, ns.org_a, "POST", f"{PATH}/{run['id']}/start")
    went: list[tuple[str, str]] = []
    monkeypatch.setattr(imports, "_spawn", lambda org, run_id: went.append((org, run_id)))
    await _tick(ns, monkeypatch, clean=False)
    assert went == [], "a run with a writer is left alone"

    def age(words: str) -> None:
        with ns.admin_engine.begin() as c:
            c.execute(text(f"UPDATE crm_import_runs SET beat_at = now() - interval '{words}'"))

    age("5 minutes")
    monkeypatch.setattr(get_settings(), "crm_import_orgs", ns.org_b, raising=False)
    await _tick(ns, monkeypatch, clean=False)
    assert went == [], "a dark org does not go on"
    monkeypatch.setattr(get_settings(), "crm_import_orgs", "*", raising=False)
    age("2 days")
    await _tick(ns, monkeypatch, clean=False)
    assert went == []
    age("5 minutes")
    await _tick(ns, monkeypatch, clean=False)
    assert went == [(ns.org_a, run["id"])]


def test_the_gateway_starts_and_stops_the_job() -> None:
    main = Path(imports.__file__).resolve().parents[2] / "main.py"
    source = main.read_text(encoding="utf-8")
    assert 0 < source.index("await start_import_loop()") < source.index("await stop_import_loop()")


async def test_r8_two_writers_of_one_import_end_it_once(ns, app_engine) -> None:
    """The second writer waits for the row of the run, and reads it as ended."""
    import asyncio

    from acb_common.db import bind_tenant, release_tenant

    run = await _upload(ns, ns.org_a, CSV)
    await _ok(ns, ns.org_a, "POST", f"{PATH}/{run['id']}/start")
    async with tenant_engine_scope(_app_dsn(ns)):
        token = bind_tenant(ns.org_a)
        try:
            assert await imports.write_batch(ns.org_a, run["id"]) is True
            # The turn is taken, so both writers come to a stop in front of it.
            with ns.admin_engine.connect() as c:
                c.execute(text(imports._TURN_SQL), {"key": f"crm:import:{ns.org_a}"})
                both = [asyncio.create_task(imports.write_batch(ns.org_a, run["id"]))
                        for _ in range(2)]
                await asyncio.sleep(1.5)
                assert not any(t.done() for t in both)
                c.rollback()
            assert await asyncio.wait_for(asyncio.gather(*both), 20) == [False, False]
        finally:
            release_tenant(token)
    assert _scalar(ns, "SELECT count(*) FROM crm_change_log WHERE entity_id = :i "
                       "AND area = 'import'", i=run["id"]) == 1


async def test_r8_two_imports_at_once_make_no_duplicate(ns, app_engine) -> None:
    import asyncio

    from acb_common.db import bind_tenant, release_tenant

    runs = [await _upload(ns, ns.org_a, CSV) for _ in range(2)]
    for run in runs:
        await _ok(ns, ns.org_a, "POST", f"{PATH}/{run['id']}/start")
    async with tenant_engine_scope(_app_dsn(ns)):
        token = bind_tenant(ns.org_a)
        try:
            await asyncio.gather(*(imports.write_batch(ns.org_a, r["id"]) for r in runs))
        finally:
            release_tenant(token)
    assert len(_leads(ns, ns.org_a)) == 3


async def test_r8_the_undo_leaves_no_row_of_the_journey(ns, app_engine, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "crm_journey_log_orgs", "*", raising=False)
    done = await _import(ns, ns.org_a, CSV)
    assert _count(ns, ns.org_a, "crm_status_changes") == 3
    await _undo(ns, ns.org_a, done["change_id"])
    assert _count(ns, ns.org_a, "crm_status_changes") == 0


# ── 8. Silent ───────────────────────────────────────────────────────────────


async def test_r8_an_import_sends_no_event_and_no_notice(ns, app_engine, monkeypatch) -> None:
    from gateway.routes.crm import record_events

    def never(*_a: Any, **_k: Any) -> Any:
        raise AssertionError("an import emitted an event")

    for name in dir(record_events):
        thing = getattr(record_events, name)
        if callable(thing) and getattr(thing, "__module__", "") == record_events.__name__:
            monkeypatch.setattr(record_events, name, never)
    tables = [t for t in ("notifications", "core_events", "crm_form_mails", "outbox")
              if _scalar(ns, "SELECT to_regclass(:t)", t=t)]
    before = {t: _scalar(ns, f"SELECT count(*) FROM {t}") for t in tables}
    done = await _import(ns, ns.org_a, CSV)
    assert done["counts"]["made"] == 3
    assert before == {t: _scalar(ns, f"SELECT count(*) FROM {t}") for t in tables}


# ── 9. Mirror, and a flag that goes off ─────────────────────────────────────


async def test_r8_a_mirror_crm_is_refused(ns, app_engine, monkeypatch) -> None:
    run = await _upload(ns, ns.org_a, CSV)
    await _ok(ns, ns.org_a, "POST", f"{PATH}/{run['id']}/start")
    with ns.admin_engine.begin() as c:
        c.execute(text("UPDATE crm_settings SET mode = 'mirror' WHERE organization_id = "
                       "CAST(:o AS uuid)"), {"o": ns.org_a})
    assert (await _send(ns, _admin(ns.org_a), CSV.encode())).status_code == 409
    assert (await _call(ns, _admin(ns.org_a), "POST",
                        f"{PATH}/{run['id']}/start")).status_code == 409
    import structlog

    with structlog.testing.capture_logs() as logs:
        monkeypatch.setattr(imports, "_log", structlog.get_logger("t"))
        for _ in range(3):
            await _write(ns, ns.org_a, run["id"])
    assert [x["event"] for x in logs].count("crm.import.held_by_mirror") == 1
    assert _leads(ns, ns.org_a) == []


async def test_r8_a_flag_that_goes_off_pauses_the_run(ns, app_engine, monkeypatch) -> None:
    run = await _upload(ns, ns.org_a, CSV)
    await _ok(ns, ns.org_a, "POST", f"{PATH}/{run['id']}/start")
    monkeypatch.setattr(get_settings(), "crm_import_orgs", "", raising=False)
    await _write(ns, ns.org_a, run["id"])
    assert _leads(ns, ns.org_a) == []


# ── 10. The file and the download ───────────────────────────────────────────


async def test_r8_the_download_is_safe_for_a_spreadsheet(ns, app_engine) -> None:
    raw = 'Email,"=HYPERLINK(""x"")",Note\nbad,"=cmd|1","@x"\nok@x.test,+1,b\n'
    run = await _upload(ns, ns.org_a, raw)
    for _ in range(2):
        body = await _ok(ns, ns.org_a, "GET", f"{PATH}/{run['id']}/report.csv")
        rows = list(csv.reader(io.StringIO(body.lstrip("﻿"))))
        assert rows[1][0] == "2" and "email" in rows[1][2].lower()
        for row in rows:
            for cell in row:
                assert cell[:1] not in ("=", "+", "-", "@"), row
        if (await _ok(ns, ns.org_a, "GET", f"{PATH}/{run['id']}"))["state"] == "draft":
            await _ok(ns, ns.org_a, "POST", f"{PATH}/{run['id']}/start")
            await _write(ns, ns.org_a, run["id"])


async def test_r8_a_file_that_is_too_large_or_no_table_is_refused(ns, app_engine,
                                                                  monkeypatch) -> None:
    from gateway import table_file

    assert (await _send(ns, _admin(ns.org_a), b"%PDF-1.7\x00\x01")).status_code == 422
    assert (await _send(ns, _admin(ns.org_a), b"")).status_code == 422
    assert (await _send(ns, _admin(ns.org_a), b"a\n1\n", entity="deals")).status_code == 422
    monkeypatch.setattr(table_file, "MAX_BYTES", 10)
    assert (await _send(ns, _admin(ns.org_a), CSV.encode())).status_code == 413
    assert _count(ns, ns.org_a, "crm_import_runs") == 0


async def test_r8_the_cells_go_when_the_import_ends(ns, app_engine) -> None:
    await _import(ns, ns.org_a, CSV + "Bad,not-a-mail,,\n")
    left = _rows(ns, ns.org_a, "SELECT n FROM crm_import_rows WHERE organization_id = "
                               "CAST(:o AS uuid) AND cells IS NOT NULL")
    assert [r.n for r in left] == [5]


@pytest.mark.parametrize("patch", [
    {"mapping": ["email"]}, {"mapping": ["email", "email", None, None]},
    {"mapping": ["organization_id", None, None, None]}])
async def test_r8_a_wrong_map_is_refused(ns, app_engine, patch) -> None:
    run = await _upload(ns, ns.org_a, CSV)
    await _ok(ns, ns.org_a, "PATCH", f"{PATH}/{run['id']}", patch, status=422)


@pytest.mark.parametrize("body", [{"state": "done"}, {"organization_id": "x"}, {"on_match": "all"}])
async def test_r8_a_key_that_the_body_does_not_have_is_422(ns, app_engine, body) -> None:
    run = await _upload(ns, ns.org_a, CSV)
    await _ok(ns, ns.org_a, "PATCH", f"{PATH}/{run['id']}", body, status=422)


async def test_r8_five_thousand_rows(ns, app_engine) -> None:
    raw = "Name,Email,Phone,Company,Visit,Score\n" + "".join(
        f"Person {i},p{i}@x.test,98{i:08d},Firm {i % 300},25/12/2026,{i}.5\n"
        for i in range(5000))
    t0 = time.monotonic()
    run = await _upload(ns, ns.org_a, raw)
    t1 = time.monotonic()
    await _ok(ns, ns.org_a, "POST", f"{PATH}/{run['id']}/start")
    await _write(ns, ns.org_a, run["id"])
    t2 = time.monotonic()
    done = await _ok(ns, ns.org_a, "GET", f"{PATH}/{run['id']}")
    assert done["counts"]["made"] == 5000
    await _undo(ns, ns.org_a, done["change_id"])
    t3 = time.monotonic()
    assert _leads(ns, ns.org_a) == []
    print(json.dumps({"upload_s": round(t1 - t0, 1), "write_s": round(t2 - t1, 1),
                      "undo_s": round(t3 - t2, 1), "tag": uuid.uuid4().hex[:4]}))
    assert t1 - t0 < 30, "the upload answers inside the time of the proxy"
    assert t3 - t2 < 30, "the Undo answers inside the time of the proxy"
