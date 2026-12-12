"""R8 — the bulk edit of CRM records (CRX rung 6c, task 6130).

Spec: ``project-docs/specs/crm_complete.md`` §12 6c. Code: ``routes/crm/bulk_edit.py``
on the runs of ``routes/crm/imports.py``.

What this proves against a REAL Postgres, as the NON-privileged role, through the
real ``/crm`` router, with two organizations:

1. The migration runs again, and a run of the import reads as ``file``.
2. Dark: 404 on each path. A member who is no admin gets 403. Mirror gets 409.
3. Org A reaches no bulk edit and no record of org B.
4. The filter is the list: the same records, frozen when the admin asks.
5. Each record that did not change is counted, and named when a rule refused it.
6. No stage, no status, no event, no message. The write is ``patch_record``.
7. Undo puts back the old values, and keeps a value that changed since.
8. A restart goes on. The import and the bulk edit open no run of the other.

Without the database every test here SKIPS, and the run reads green. A skip is
not a pass.
"""

# ruff: noqa: F811 - the fixtures come in by import and are used as arguments
from __future__ import annotations

import uuid
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings
from acb_common.db import bind_tenant, release_tenant
from gateway.routes.crm import bulk_edit, imports, records
from sqlalchemy import text

from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_crm_imports_r8 import (  # noqa: F401
    CSV,
    _app_dsn,
    _count,
    _import,
    _ok,
    _rows,
    _tick,
    _undo,
    _upload,
    _write,
    ns,
)
from tests.unit.test_crm_product_r8 import _admin, _call, _member, _scalar
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

PATH = "/crm/bulk"
ASHA = "asha@bulk.test"
BEN = "ben@bulk.test"
_MIGRATIONS = Path(__file__).resolve().parents[2] / "infra" / "postgres"


REAL_IS_ADMIN = bulk_edit.is_admin


async def _yes(_org: str, _email: str) -> bool:
    return True


@pytest.fixture
def bk(ns, monkeypatch):
    """Two Native orgs with the bulk edit on, and two members of org A."""
    monkeypatch.setattr(get_settings(), "crm_bulk_edit_orgs", "*", raising=False)
    # The made-up admins hold no row of ``app_user``. One test asks the real check.
    monkeypatch.setattr(bulk_edit, "is_admin", _yes)

    def wipe(c: Any) -> None:
        c.execute(text("DELETE FROM app_user WHERE email LIKE '%@bulk.test'"))
        for org in (ns.org_a, ns.org_b):
            for table in ("crm_deals", "crm_deal_statuses"):
                c.execute(text(f"DELETE FROM {table} WHERE organization_id = "
                               "CAST(:o AS uuid)"), {"o": org})

    with ns.admin_engine.begin() as c:
        wipe(c)
        for email, name, org in ((ASHA, "Asha Rao", ns.org_a), (BEN, "Ben Roy", ns.org_a),
                                 ("out@bulk.test", "Out Sider", ns.org_b)):
            c.execute(text("INSERT INTO app_user (organization_id, email, display_name, status) "
                           "VALUES (CAST(:o AS uuid), :e, :n, 'active')"),
                      {"o": org, "e": email, "n": name})
        for org in (ns.org_a, ns.org_b):
            c.execute(text("INSERT INTO crm_deal_statuses (organization_id, name, position, "
                           "type, is_default) VALUES (CAST(:o AS uuid), 'Open', 0, 'open', "
                           "true)"), {"o": org})
    yield ns
    with ns.admin_engine.begin() as c:
        wipe(c)


def _seed(p: Any, org: str, count: int = 5, *, owner: str = BEN, table: str = "crm_leads",
          name: str = "lead_name", prefix: str = "Lead", industry: str | None = None) -> list[str]:
    """Made-up records of one owner, by name."""
    status = {"crm_leads": "crm_lead_statuses", "crm_deals": "crm_deal_statuses"}.get(table)
    pick = (f"(SELECT id FROM {status} WHERE organization_id = CAST(:o AS uuid) "
            "ORDER BY position LIMIT 1)")
    cols = ", status_id" if status else ""
    vals = f", {pick}" if status else ""
    if industry:
        cols, vals = cols + ", industry", vals + ", :i"
    with p.admin_engine.begin() as c:
        return [str(r.id) for r in c.execute(text(
            f"INSERT INTO {table} (organization_id, {name}, owner_email{cols}) "
            f"SELECT CAST(:o AS uuid), :p || ' ' || lpad(g::text, 5, '0'), :w{vals} "
            "FROM generate_series(1, CAST(:n AS int)) AS g RETURNING id"),
            {"o": org, "p": prefix, "w": owner, "n": count, "i": industry})]


async def _draft(p: Any, org: str, entity: str, body: dict, *, query: str = "",
                 status: int = 201) -> Any:
    return await _ok(p, org, "POST", f"{PATH}?entity={entity}{query}", body, status=status)


async def _bulk(p: Any, org: str, entity: str, body: dict, *, query: str = "") -> dict[str, Any]:
    run = await _draft(p, org, entity, body, query=query)
    await _ok(p, org, "POST", f"{PATH}/{run['id']}/start")
    await _write(p, org, run["id"])
    return await _ok(p, org, "GET", f"{PATH}/{run['id']}")


def _by(p: Any, org: str, column: str, table: str = "crm_leads") -> dict[str, Any]:
    return {str(r.id): getattr(r, column) for r in _rows(
        p, org, f"SELECT * FROM {table} WHERE organization_id = CAST(:o AS uuid)")}


OWNER = {"field": "owner_email", "value": ASHA}


# ── 1. The migration ────────────────────────────────────────────────────────


async def test_r8_the_migration_runs_again_and_an_import_is_a_file(bk, app_engine) -> None:
    await _upload(bk, bk.org_a, CSV)
    found = [f for f in _MIGRATIONS.glob("*.sql")
             if "crm_import_runs ADD COLUMN IF NOT EXISTS kind" in f.read_text(encoding="utf-8")]
    assert len(found) == 1
    sql = found[0].read_text(encoding="utf-8")
    raw = bk.admin_engine.raw_connection()
    try:
        raw.autocommit = True
        with raw.cursor() as cur:
            cur.execute("ALTER TABLE crm_import_runs DROP COLUMN kind")
            cur.execute(sql)
            cur.execute(sql)
    finally:
        raw.close()
    assert [r.kind for r in _rows(bk, bk.org_a, "SELECT kind FROM crm_import_runs "
                                  "WHERE organization_id = CAST(:o AS uuid)")] == ["file"]


# ── 2. The gates ────────────────────────────────────────────────────────────


def _paths(run_id: str) -> list[tuple[str, str, Any]]:
    one = f"{PATH}/{run_id}"
    return [("GET", f"{PATH}/fields/leads", None), ("POST", f"{PATH}?entity=leads", OWNER),
            ("POST", f"{PATH}?entity=leads&page=zero", "bad"), ("GET", one, None),
            ("POST", one + "/start", None), ("POST", one + "/stop", None),
            ("POST", one + "/undo", None), ("DELETE", one, None)]


async def test_r8_a_dark_org_gets_404_and_the_mode_says_nothing(bk, app_engine, monkeypatch) -> None:
    _seed(bk, bk.org_a)
    run = await _draft(bk, bk.org_a, "leads", OWNER)
    assert (await _ok(bk, bk.org_a, "GET", "/crm/mode"))["bulk"] is True
    for value in ("", bk.org_b):
        monkeypatch.setattr(get_settings(), "crm_bulk_edit_orgs", value, raising=False)
        for method, path, body in _paths(run["id"]):
            r = await _call(bk, _admin(bk.org_a), method, path, body)
            assert r.status_code == 404, (method, path, r.status_code)
        assert "bulk" not in await _ok(bk, bk.org_a, "GET", "/crm/mode")


async def test_r8_a_member_gets_403(bk, app_engine) -> None:
    _seed(bk, bk.org_a)
    run = await _draft(bk, bk.org_a, "leads", OWNER)
    for method, path, body in _paths(run["id"]):
        r = await _call(bk, _member(bk.org_a), method, path, body)
        assert r.status_code == 403, (method, path, r.status_code)


async def test_r8_a_mirror_crm_is_refused_and_a_run_stops(bk, app_engine) -> None:
    ids = _seed(bk, bk.org_a, 2)
    run = await _draft(bk, bk.org_a, "leads", OWNER)
    await _ok(bk, bk.org_a, "POST", f"{PATH}/{run['id']}/start")
    ended = await _bulk(bk, bk.org_a, "leads", {"ids": ids[:1], "field": "industry",
                                                "value": "Steel"})
    with bk.admin_engine.begin() as c:
        c.execute(text("UPDATE crm_settings SET mode = 'mirror' WHERE organization_id = "
                       "CAST(:o AS uuid)"), {"o": bk.org_a})
    for method, path, body in _paths(run["id"])[:5]:
        if body == "bad" or (method == "GET" and "fields" not in path):
            continue
        r = await _call(bk, _admin(bk.org_a), method, path, body)
        assert r.status_code == 409, (method, path, r.status_code, r.text)
    await _write(bk, bk.org_a, run["id"])
    assert set(_by(bk, bk.org_a, "owner_email").values()) == {BEN}
    r = await _call(bk, _admin(bk.org_a), "POST", f"{PATH}/{ended['id']}/undo")
    assert r.status_code == 409
    assert "Steel" in _by(bk, bk.org_a, "industry").values()


async def test_r8_a_flag_that_goes_off_pauses_the_run(bk, app_engine, monkeypatch) -> None:
    _seed(bk, bk.org_a, 3)
    run = await _draft(bk, bk.org_a, "leads", OWNER)
    await _ok(bk, bk.org_a, "POST", f"{PATH}/{run['id']}/start")
    monkeypatch.setattr(get_settings(), "crm_bulk_edit_orgs", "", raising=False)
    await _write(bk, bk.org_a, run["id"])
    assert set(_by(bk, bk.org_a, "owner_email").values()) == {BEN}


# ── 3. Two companies ────────────────────────────────────────────────────────


async def test_r8_org_a_reaches_nothing_of_org_b(bk, app_engine) -> None:
    theirs, mine = _seed(bk, bk.org_b, 2), _seed(bk, bk.org_a, 1)
    run = await _draft(bk, bk.org_b, "leads", {"field": "industry", "value": "Steel"})
    for method, path, body in _paths(run["id"])[3:]:
        r = await _call(bk, _admin(bk.org_a), method, path, body)
        assert r.status_code == 404, (method, path, r.status_code)
    done = await _bulk(bk, bk.org_a, "leads", {**OWNER, "ids": [*theirs, *mine]})
    assert done["counts"]["changed"] == 1 and done["counts"]["bad"] == 2
    assert [x["why"] for x in done["left_out"]] == ["This record was deleted."] * 2
    assert all(x["name"] == "A record" for x in done["left_out"])
    assert set(_by(bk, bk.org_b, "owner_email").values()) == {BEN}
    # The whole list of A holds no record of B.
    assert (await _draft(bk, bk.org_a, "leads", OWNER))["total"] == 1


async def test_r8_the_owner_is_a_member_of_this_company(bk, app_engine) -> None:
    _seed(bk, bk.org_a, 1)
    for who in ("out@bulk.test", "nobody@bulk.test", "", None, 5):
        await _draft(bk, bk.org_a, "leads", {"field": "owner_email", "value": who}, status=422)
    with bk.admin_engine.begin() as c:
        c.execute(text("UPDATE app_user SET status = 'removed' WHERE email = :e"), {"e": BEN})
    await _draft(bk, bk.org_a, "leads", {"field": "owner_email", "value": BEN}, status=422)


# ── 4. The filter is the list ───────────────────────────────────────────────


async def test_r8_the_filter_holds_what_the_list_holds(bk, app_engine) -> None:
    _seed(bk, bk.org_a, 7, industry="Steel")
    _seed(bk, bk.org_a, 4, prefix="Other", industry="Food")
    with bk.admin_engine.begin() as c:
        # A converted lead is on no list, so a bulk edit of the list leaves it.
        c.execute(text("INSERT INTO crm_deals (organization_id, name, status_id) SELECT "
                       "CAST(:o AS uuid), 'D', id FROM crm_deal_statuses WHERE organization_id "
                       "= CAST(:o AS uuid)"), {"o": bk.org_a})
        c.execute(text("UPDATE crm_leads SET converted_deal_id = (SELECT id FROM crm_deals "
                       "WHERE organization_id = CAST(:o AS uuid)) WHERE organization_id = "
                       "CAST(:o AS uuid) AND lead_name = 'Lead 00007'"), {"o": bk.org_a})
    for query in ("", "&q=Other", f"&owner={BEN}", "&q=nothing-here",
                  "&created_from=2020-01-01", "&include_converted=true",
                  "&q=Lead&page=2&page_size=3&sort=lead_name&dir=asc"):
        listed = await _ok(bk, bk.org_a, "GET", f"/crm/leads?x=1{query}")
        if not listed["total"]:
            await _draft(bk, bk.org_a, "leads", OWNER, query=query, status=422)
            continue
        run = await _draft(bk, bk.org_a, "leads", OWNER, query=query)
        assert run["total"] == listed["total"], query
    await _draft(bk, bk.org_a, "leads", OWNER, query="&sort=nope", status=422)
    done = await _bulk(bk, bk.org_a, "leads", OWNER, query="&q=Other")
    assert done["counts"]["changed"] == 4
    owners = _rows(bk, bk.org_a, "SELECT lead_name, owner_email FROM crm_leads "
                                 "WHERE organization_id = CAST(:o AS uuid)")
    assert {o.owner_email for o in owners if o.lead_name.startswith("Other")} == {ASHA}
    assert {o.owner_email for o in owners if o.lead_name.startswith("Lead")} == {BEN}


async def test_r8_the_ids_freeze_when_the_admin_asks(bk, app_engine) -> None:
    _seed(bk, bk.org_a, 3)
    run = await _draft(bk, bk.org_a, "leads", OWNER, query=f"&owner={BEN}")
    late = _seed(bk, bk.org_a, 2, prefix="Late")
    await _ok(bk, bk.org_a, "POST", f"{PATH}/{run['id']}/start")
    await _write(bk, bk.org_a, run["id"])
    owners = _by(bk, bk.org_a, "owner_email")
    assert {owners[i] for i in late} == {BEN}
    assert list(owners.values()).count(ASHA) == run["total"] == 3


async def test_r8_the_cap_refuses_and_changes_nothing(bk, app_engine, monkeypatch) -> None:
    _seed(bk, bk.org_a, 4)
    monkeypatch.setattr(bulk_edit, "MAX_RECORDS", 3)
    r = await _call(bk, _admin(bk.org_a), "POST", f"{PATH}?entity=leads", OWNER)
    assert r.status_code == 422 and "more than 3" in r.text
    assert _count(bk, bk.org_a, "crm_import_runs") == 0


# ── 5. Each record has an outcome ───────────────────────────────────────────


async def test_r8_the_count_says_what_the_run_does(bk, app_engine) -> None:
    ids = _seed(bk, bk.org_a, 4)
    with bk.admin_engine.begin() as c:
        c.execute(text("UPDATE crm_leads SET owner_email = 'ASHA@bulk.test' WHERE id = "
                       "CAST(:i AS uuid)"), {"i": ids[0]})
    lost = str(uuid.uuid4())
    run = await _draft(bk, bk.org_a, "leads", {**OWNER, "ids": [*ids, lost, ids[1]]})
    assert run["title"] == "Owner set to Asha Rao"
    assert run["total"] == 5
    assert run["counts"] == {"change": 3, "same": 1, "gone": 1}
    assert BEN in _by(bk, bk.org_a, "owner_email").values(), "the count changes nothing"
    with bk.admin_engine.begin() as c:
        c.execute(text("DELETE FROM crm_leads WHERE id = CAST(:i AS uuid)"), {"i": ids[3]})
    await _ok(bk, bk.org_a, "POST", f"{PATH}/{run['id']}/start")
    await _write(bk, bk.org_a, run["id"])
    done = await _ok(bk, bk.org_a, "GET", f"{PATH}/{run['id']}")
    assert done["state"] == "done"
    assert {k: done["counts"][k] for k in ("changed", "skipped", "bad")} == {
        "changed": 2, "skipped": 1, "bad": 2}
    assert sorted(x["name"] for x in done["left_out"])[0] == "A record"
    assert sum(done["counts"][k] for k in ("changed", "skipped", "bad")) == done["total"]


async def test_r8_a_record_that_a_rule_refuses_is_named(bk, app_engine, monkeypatch) -> None:
    from fastapi import HTTPException

    ids = sorted(_seed(bk, bk.org_a, 3))
    real = records.patch_record

    async def patch(entity: Any, rid: str, *a: Any, **k: Any) -> dict:
        if rid == ids[1]:
            raise HTTPException(409, {"code": "x", "message": "A rule says no."})
        return await real(entity, rid, *a, **k)

    monkeypatch.setattr(records, "patch_record", patch)
    done = await _bulk(bk, bk.org_a, "leads", OWNER)
    assert done["counts"]["changed"] == 2 and done["counts"]["bad"] == 1
    assert [x["why"] for x in done["left_out"]] == ["A rule says no."]
    assert _by(bk, bk.org_a, "owner_email")[ids[1]] == BEN


@pytest.mark.parametrize(("field", "value"), [
    ("status_id", str(uuid.UUID(int=1))), ("pipeline_id", str(uuid.UUID(int=2))),
    ("lost_reason_id", str(uuid.UUID(int=3))), ("email", "x@x.test"), ("source", "import"),
    ("organization_id", "x"), ("custom.nope", "x"), ("custom", {"a": 1}), ("nope", "x"),
    ("no_of_employees", "many"), ("no_of_employees", 9_999_999_999), ("industry", None),
    ("industry", ""), ("industry", "a\x00b"), ("industry", {"a": 1}), ("custom.visit", "soon"),
    ("custom.visit", " "), ("annual_revenue", 1e300),
])
async def test_r8_a_field_or_a_value_that_is_wrong_is_422(bk, app_engine, field, value) -> None:
    _seed(bk, bk.org_a, 2)
    await _draft(bk, bk.org_a, "leads", {"field": field, "value": value}, status=422)
    assert _count(bk, bk.org_a, "crm_import_runs") == 0


@pytest.mark.parametrize("body", [
    {}, {"field": "industry"}, {**OWNER, "ids": []}, {**OWNER, "ids": ["x"]},
    {**OWNER, "organization_id": str(uuid.UUID(int=7))},
    {**OWNER, "ids": [str(uuid.UUID(int=n)) for n in range(1_001)]},
])
async def test_r8_a_body_that_is_wrong_is_422(bk, app_engine, body) -> None:
    await _draft(bk, bk.org_a, "leads", body, status=422)


async def test_r8_a_stage_is_no_field_of_any_list(bk, app_engine) -> None:
    for slug in bulk_edit.FIELDS:
        fields = (await _ok(bk, bk.org_a, "GET", f"{PATH}/fields/{slug}"))["fields"]
        keys = {f["key"] for f in fields}
        assert fields[0]["key"] == "owner_email"
        assert not keys & {"status_id", "pipeline_id", "lost_reason_id", "lost_note",
                           "source", "email", "phone", "name", "lead_name"}
    await _ok(bk, bk.org_a, "GET", f"{PATH}/fields/nope", status=422)


# ── 6. The write ────────────────────────────────────────────────────────────


@pytest.mark.parametrize(("entity", "table", "name", "field", "value", "column", "want"), [
    ("leads", "crm_leads", "lead_name", "industry", "Steel", "industry", "Steel"),
    ("leads", "crm_leads", "lead_name", "custom.visit", "2026-12-25", "custom",
     {"visit": "2026-12-25"}),
    ("deals", "crm_deals", "name", "expected_close_date", "2026-12-25", "expected_close_date",
     "2026-12-25"),
    ("deals", "crm_deals", "name", "owner_email", ASHA, "owner_email", ASHA),
    ("contacts", "crm_contacts", "first_name", "title", "Buyer", "title", "Buyer"),
    ("organizations", "crm_companies", "name", "annual_revenue", 1200.5, "annual_revenue", 1200.5),
])
async def test_r8_each_list_changes_and_undoes(
    bk, app_engine, entity, table, name, field, value, column, want,
) -> None:
    _seed(bk, bk.org_a, 3, table=table, name=name)
    before = _by(bk, bk.org_a, column, table)
    try:
        done = await _bulk(bk, bk.org_a, entity, {"field": field, "value": value})
        assert done["counts"]["changed"] == 3, done
        assert done["can_undo"] is True
        from gateway.routes.crm.core import wire
        assert [wire(v) for v in _by(bk, bk.org_a, column, table).values()] == [want] * 3
        # A second one of the same value has nothing to do, for each type of field.
        again = await _draft(bk, bk.org_a, entity, {"field": field, "value": value})
        assert again["counts"] == {"change": 0, "same": 3, "gone": 0}
        undone = await _ok(bk, bk.org_a, "POST", f"{PATH}/{done['id']}/undo")
        assert undone["state"] == "undone"
        assert undone["counts"]["back"] == 3 and undone["counts"]["kept"] == 0
        assert _by(bk, bk.org_a, column, table) == before
    finally:
        with bk.admin_engine.begin() as c:
            c.execute(text(f"DELETE FROM {table} WHERE organization_id = CAST(:o AS uuid)"),
                      {"o": bk.org_a})


async def test_r8_the_write_is_patch_record_and_it_is_quiet(bk, app_engine, monkeypatch) -> None:
    from gateway import core_events

    ids = _seed(bk, bk.org_a, 3)
    status = _by(bk, bk.org_a, "status_id")
    sent: list[Any] = []
    for what in dir(core_events):
        if what.startswith("emit"):
            monkeypatch.setattr(core_events, what, lambda *a, **k: sent.append(a))
    seen: list[str] = []
    real = records.patch_record

    async def patch(entity: Any, rid: str, *a: Any, **k: Any) -> dict:
        seen.append(rid)
        return await real(entity, rid, *a, **k)

    monkeypatch.setattr(records, "patch_record", patch)
    run = await _draft(bk, bk.org_a, "leads", OWNER)
    seen.clear()
    await _ok(bk, bk.org_a, "POST", f"{PATH}/{run['id']}/start")
    await _write(bk, bk.org_a, run["id"])
    assert sorted(seen) == sorted(ids)
    assert sent == []
    assert _by(bk, bk.org_a, "status_id") == status
    assert _count(bk, bk.org_a, "crm_status_changes") == 0
    assert _count(bk, bk.org_a, "crm_activities") == 0
    assert all(_by(bk, bk.org_a, "zoho_dirty").values()), "a push to Zoho is asked as for one edit"
    logged = _rows(bk, bk.org_a, "SELECT * FROM crm_change_log WHERE organization_id = "
                                 "CAST(:o AS uuid)")
    assert [(r.area, r.summary, r.reversible, r.actor_email) for r in logged] == [
        ("bulk_edit", "Bulk edit of 3 leads: Owner set to Asha Rao", True,
         _admin(bk.org_a).email)]


async def test_a_write_in_a_callers_session_moves_no_stage() -> None:
    from gateway.routes.crm.core import LEADS, LeadIn

    with pytest.raises(ValueError, match="moves no stage"):
        await records.patch_record(LEADS, "x", LeadIn(status_id="y"), None, within=object())


# ── 7. The Undo ─────────────────────────────────────────────────────────────


async def test_r8_undo_keeps_what_changed_since(bk, app_engine) -> None:
    ids = _seed(bk, bk.org_a, 4)
    done = await _bulk(bk, bk.org_a, "leads", OWNER)
    with bk.admin_engine.begin() as c:
        c.execute(text("UPDATE crm_leads SET owner_email = 'cara@bulk.test', updated_at = now() "
                       "WHERE id = CAST(:i AS uuid)"), {"i": ids[0]})
        # Another field changed: the owner goes back, and that change stays.
        c.execute(text("UPDATE crm_leads SET industry = 'Food', updated_at = now() "
                       "WHERE id = CAST(:i AS uuid)"), {"i": ids[1]})
        c.execute(text("DELETE FROM crm_leads WHERE id = CAST(:i AS uuid)"), {"i": ids[2]})
    await _undo(bk, bk.org_a, done["change_id"])
    owners = _by(bk, bk.org_a, "owner_email")
    assert owners == {ids[0]: "cara@bulk.test", ids[1]: BEN, ids[3]: BEN}
    assert _by(bk, bk.org_a, "industry")[ids[1]] == "Food"
    after = await _ok(bk, bk.org_a, "GET", f"{PATH}/{done['id']}")
    assert {k: after["counts"][k] for k in ("back", "kept", "gone")} == {
        "back": 2, "kept": 1, "gone": 1}
    line = _rows(bk, bk.org_a, "SELECT summary FROM crm_change_log WHERE organization_id = "
                               "CAST(:o AS uuid) AND undoes_id IS NOT NULL")[0].summary
    assert "2 put back" in line and "1 kept" in line and "1 gone since" in line
    r = await _call(bk, _admin(bk.org_a), "POST", f"{PATH}/{done['id']}/undo")
    assert r.status_code == 409


async def test_r8_two_bulk_edits_undo_in_turn(bk, app_engine) -> None:
    _seed(bk, bk.org_a, 2)
    one = await _bulk(bk, bk.org_a, "leads", {"field": "industry", "value": "Steel"})
    two = await _bulk(bk, bk.org_a, "leads", {"field": "industry", "value": "Food"})
    # The first one first: its value is not there now, so it keeps each record.
    first = await _ok(bk, bk.org_a, "POST", f"{PATH}/{one['id']}/undo")
    assert first["counts"]["kept"] == 2 and first["counts"]["back"] == 0
    assert set(_by(bk, bk.org_a, "industry").values()) == {"Food"}
    await _ok(bk, bk.org_a, "POST", f"{PATH}/{two['id']}/undo")
    assert set(_by(bk, bk.org_a, "industry").values()) == {"Steel"}


async def test_r8_a_lead_gets_its_name_back_with_its_company(bk, app_engine) -> None:
    with bk.admin_engine.begin() as c:
        c.execute(text("INSERT INTO crm_leads (organization_id, lead_name, organization_name, "
                       "status_id) SELECT CAST(:o AS uuid), 'Acme', 'Acme', id FROM "
                       "crm_lead_statuses WHERE organization_id = CAST(:o AS uuid) "
                       "AND name = 'New'"), {"o": bk.org_a})
    done = await _bulk(bk, bk.org_a, "leads", {"field": "organization_name", "value": "Beta"})
    assert list(_by(bk, bk.org_a, "lead_name").values()) == ["Beta"]
    await _ok(bk, bk.org_a, "POST", f"{PATH}/{done['id']}/undo")
    assert list(_by(bk, bk.org_a, "lead_name").values()) == ["Acme"]
    assert list(_by(bk, bk.org_a, "organization_name").values()) == ["Acme"]


async def test_r8_an_import_undo_still_takes_out_after_a_bulk_undo(bk, app_engine) -> None:
    """The bulk Undo restamps the earlier import, so its Undo reads no person's work."""
    made = await _import(bk, bk.org_a, CSV)
    done = await _bulk(bk, bk.org_a, "leads", {"field": "industry", "value": "Steel"})
    await _ok(bk, bk.org_a, "POST", f"{PATH}/{done['id']}/undo")
    await _undo(bk, bk.org_a, made["change_id"])
    assert _count(bk, bk.org_a, "crm_leads") == 0


# ── 8. One mechanism ────────────────────────────────────────────────────────


async def test_r8_the_two_kinds_do_not_open_each_other(bk, app_engine) -> None:
    _seed(bk, bk.org_a, 2)
    edit = await _draft(bk, bk.org_a, "leads", OWNER)
    file = await _upload(bk, bk.org_a, "Email\nz@x.test\n")
    listed = (await _ok(bk, bk.org_a, "GET", "/crm/imports"))["imports"]
    assert [r["id"] for r in listed] == [file["id"]]
    for tail in ("", "/report.csv"):
        await _ok(bk, bk.org_a, "GET", f"/crm/imports/{edit['id']}{tail}", status=404)
    for method, tail in (("PATCH", ""), ("DELETE", ""), ("POST", "/start"), ("POST", "/stop"),
                         ("POST", "/undo")):
        await _ok(bk, bk.org_a, method, f"/crm/imports/{edit['id']}{tail}", {}, status=404)
        if method != "PATCH":
            await _ok(bk, bk.org_a, method, f"{PATH}/{file['id']}{tail}", status=404)
    await _ok(bk, bk.org_a, "GET", f"{PATH}/{file['id']}", status=404)
    await _ok(bk, bk.org_a, "DELETE", f"{PATH}/{edit['id']}", status=204)
    await _ok(bk, bk.org_a, "GET", f"{PATH}/{edit['id']}", status=404)


async def test_r8_the_job_goes_on_with_the_kinds_that_are_on(bk, app_engine, monkeypatch) -> None:
    _seed(bk, bk.org_a, 2)
    edit = await _draft(bk, bk.org_a, "leads", OWNER)
    await _ok(bk, bk.org_a, "POST", f"{PATH}/{edit['id']}/start")
    file = await _upload(bk, bk.org_a, "Email\nz@x.test\n")
    await _ok(bk, bk.org_a, "POST", f"/crm/imports/{file['id']}/start")
    with bk.admin_engine.begin() as c:
        c.execute(text("UPDATE crm_import_runs SET beat_at = now() - interval '5 minutes'"))
    went: list[str] = []
    monkeypatch.setattr(imports, "_spawn", lambda _org, run_id: went.append(run_id))
    for files, bulk, want in (("", "*", {edit["id"]}), ("*", "", {file["id"]}),
                              ("", "", set()), ("*", "*", {edit["id"], file["id"]})):
        went.clear()
        monkeypatch.setattr(get_settings(), "crm_import_orgs", files, raising=False)
        monkeypatch.setattr(get_settings(), "crm_bulk_edit_orgs", bulk, raising=False)
        await _tick(bk, monkeypatch, clean=False)
        assert set(went) == want, (files, bulk)


async def test_r8_a_restart_goes_on_from_the_next_record(bk, app_engine, monkeypatch) -> None:
    _seed(bk, bk.org_a, 5)
    monkeypatch.setattr(imports, "BATCH", 2)
    run = await _draft(bk, bk.org_a, "leads", OWNER)
    await _ok(bk, bk.org_a, "POST", f"{PATH}/{run['id']}/start")
    await _write(bk, bk.org_a, run["id"], batches=1)
    half = await _ok(bk, bk.org_a, "GET", f"{PATH}/{run['id']}")
    assert (half["state"], half["done"]) == ("running", 2)
    await _ok(bk, bk.org_a, "POST", f"{PATH}/{run['id']}/start")
    await _write(bk, bk.org_a, run["id"])
    done = await _ok(bk, bk.org_a, "GET", f"{PATH}/{run['id']}")
    assert done["counts"]["changed"] == 5
    assert set(_by(bk, bk.org_a, "owner_email").values()) == {ASHA}


async def test_r8_stop_ends_it_and_undo_takes_back_the_part(bk, app_engine, monkeypatch) -> None:
    _seed(bk, bk.org_a, 5)
    monkeypatch.setattr(imports, "BATCH", 2)
    run = await _draft(bk, bk.org_a, "leads", OWNER)
    path = f"{PATH}/{run['id']}"
    await _ok(bk, bk.org_a, "POST", f"{path}/start")
    await _ok(bk, bk.org_a, "DELETE", path, status=409)
    await _write(bk, bk.org_a, run["id"], batches=1)
    ended = await _ok(bk, bk.org_a, "POST", f"{path}/stop")
    assert ended["state"] == "done" and ended["counts"]["changed"] == 2
    await _ok(bk, bk.org_a, "POST", f"{path}/undo")
    assert set(_by(bk, bk.org_a, "owner_email").values()) == {BEN}


async def test_r8_a_run_with_nothing_to_change_does_not_start(bk, app_engine) -> None:
    _seed(bk, bk.org_a, 2, owner=ASHA)
    run = await _draft(bk, bk.org_a, "leads", OWNER)
    assert run["counts"] == {"change": 0, "same": 2, "gone": 0}
    await _ok(bk, bk.org_a, "POST", f"{PATH}/{run['id']}/start", status=409)


async def test_r8_a_thousand_records_change_and_go_back(bk, app_engine) -> None:
    """Five batches. The time is in the pull request: a wall clock is no fence."""
    _seed(bk, bk.org_a, 1_000)
    done = await _bulk(bk, bk.org_a, "leads", OWNER)
    assert done["counts"]["changed"] == 1_000
    undone = await _ok(bk, bk.org_a, "POST", f"{PATH}/{done['id']}/undo")
    assert undone["counts"]["back"] == 1_000
    assert _scalar(bk, "SELECT count(*) FROM crm_leads WHERE owner_email = :e", e=BEN) == 1_000


# ── 9. The right to go on ───────────────────────────────────────────────────


async def test_r8_a_batch_waits_while_the_admin_or_the_owner_has_no_right(
    bk, app_engine,
) -> None:
    _seed(bk, bk.org_a, 250)
    run = await _draft(bk, bk.org_a, "leads", OWNER, query="&sort=lead_name")
    path = f"{PATH}/{run['id']}"
    await _ok(bk, bk.org_a, "POST", f"{path}/start")
    await _write(bk, bk.org_a, run["id"], 1)
    assert (await _ok(bk, bk.org_a, "GET", path))["done"] == 200
    with bk.admin_engine.begin() as c:
        c.execute(text("UPDATE app_user SET status = 'suspended' WHERE email = :e"), {"e": ASHA})
    await _write(bk, bk.org_a, run["id"])
    held = await _ok(bk, bk.org_a, "GET", path)
    assert (held["state"], held["done"]) == ("running", 200)
    assert (await _ok(bk, bk.org_a, "POST", f"{path}/start", status=422))["detail"]["code"] == "owner"
    with bk.admin_engine.begin() as c:
        c.execute(text("UPDATE app_user SET status = 'active' WHERE email = :e"), {"e": ASHA})

    await _ok(bk, bk.org_a, "POST", f"{path}/start")
    await _write(bk, bk.org_a, run["id"])
    assert (await _ok(bk, bk.org_a, "GET", path))["counts"]["changed"] == 250


async def test_r8_the_real_check_reads_the_roles_of_the_company(bk, app_engine) -> None:
    """A member with no role is no admin, and an unknown person is not one either."""
    async with tenant_engine_scope(_app_dsn(bk)):
        assert await REAL_IS_ADMIN(bk.org_a, ASHA) is False
        assert await REAL_IS_ADMIN(bk.org_a, "nobody@bulk.test") is False


async def test_r8_a_batch_waits_for_an_admin_who_lost_the_right(bk, app_engine, monkeypatch) -> None:
    _seed(bk, bk.org_a, 3)
    run = await _draft(bk, bk.org_a, "leads", OWNER)
    path = f"{PATH}/{run['id']}"
    await _ok(bk, bk.org_a, "POST", f"{path}/start")
    asked: list[tuple[str, str]] = []

    async def no(org: str, email: str) -> bool:
        asked.append((org, email))
        return False

    monkeypatch.setattr(bulk_edit, "is_admin", no)
    await _write(bk, bk.org_a, run["id"])
    assert (await _ok(bk, bk.org_a, "GET", path))["done"] == 0
    assert asked == [(bk.org_a, _admin(bk.org_a).email)]
    monkeypatch.setattr(bulk_edit, "is_admin", _yes)
    await _write(bk, bk.org_a, run["id"])
    assert (await _ok(bk, bk.org_a, "GET", path))["counts"]["changed"] == 3


async def test_r8_a_run_that_cannot_end_stops_no_other_run(bk, app_engine, monkeypatch) -> None:
    """Mutations: one transaction for all the runs of the org; no `except`."""
    _seed(bk, bk.org_a, 3)
    ids = []
    for hours in (25, 25, 1):
        run = await _draft(bk, bk.org_a, "leads", OWNER)
        await _ok(bk, bk.org_a, "POST", f"{PATH}/{run['id']}/start")
        with bk.admin_engine.begin() as c:
            c.execute(text("UPDATE crm_import_runs SET beat_at = now() - make_interval(hours => "
                           ":h) WHERE id = CAST(:i AS uuid)"), {"h": hours, "i": run["id"]})
        ids.append(run["id"])
    real, tried, spawned = imports._finish, [], []

    async def finish(db: Any, run: Any) -> None:
        tried.append(str(run.id))
        if len(tried) == 1:
            await db.execute(text("SELECT 1 / 0"))
        await real(db, run)

    monkeypatch.setattr(imports, "_finish", finish)
    monkeypatch.setattr(imports, "_spawn", lambda _org, run_id: spawned.append(run_id))
    token = bind_tenant(bk.org_a)
    try:
        async with tenant_engine_scope(_app_dsn(bk)):
            await imports.resume_lost(bk.org_a)
    finally:
        release_tenant(token)
    assert sorted(tried) == sorted(ids[:2])
    # The old one that failed still runs, so the resume of the last hour takes one only.
    assert spawned == [ids[2]]
    said = [(await _ok(bk, bk.org_a, "GET", f"{PATH}/{i}"))["state"] for i in (*tried, ids[2])]
    assert said == ["running", "done", "running"]


async def test_r8_a_paused_run_ends_after_a_day_and_can_be_undone(bk, app_engine, monkeypatch) -> None:
    _seed(bk, bk.org_a, 250)
    run = await _draft(bk, bk.org_a, "leads", OWNER)
    path = f"{PATH}/{run['id']}"
    await _ok(bk, bk.org_a, "POST", f"{path}/start")
    await _write(bk, bk.org_a, run["id"], 1)
    for hours, state in ((23, "running"), (25, "done")):
        with bk.admin_engine.begin() as c:
            c.execute(text("UPDATE crm_import_runs SET beat_at = now() - make_interval(hours => "
                           ":h) WHERE id = CAST(:i AS uuid)"), {"h": hours, "i": run["id"]})
        await _tick(bk, monkeypatch, clean=False)
        assert (await _ok(bk, bk.org_a, "GET", path))["state"] == state
    ended = await _ok(bk, bk.org_a, "GET", path)
    assert ended["counts"]["changed"] == 200 and ended["can_undo"] is True
    back = await _ok(bk, bk.org_a, "POST", f"{path}/undo")
    assert back["counts"]["back"] == 200
