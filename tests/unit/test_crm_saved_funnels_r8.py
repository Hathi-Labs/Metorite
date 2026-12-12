"""R8 — the saved funnels of the CRM (CRX rung 5e).

Spec: ``project-docs/specs/crm_complete.md`` §7a, "5e". The rules are in
``routes/crm/saved_funnels.py``, and the routes are the ones of a saved view.

What this proves against a REAL Postgres, through the real ``/crm`` router, as
the NON-privileged role of the phase-4 rehearsal, with two organizations:

- a saved funnel gives each choice back, and it never holds a number;
- with the flag off, each route answers as before the slice;
- a private funnel, another organization and a member with no CRM access;
- the pins: of one member, four at most, and gone with the member;
- each part that is gone is said in words;
- no list, module or chat scope ever holds a funnel;
- the migration keeps each stored view, on an empty and on a filled table.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings
from sqlalchemy import text

from tests.unit import _r8_lists as r8_lists
from tests.unit.test_crm_forms_r8 import _call, _principal
from tests.unit.test_crm_funnel_v2_r8 import statements, w  # noqa: F401 — a fixture
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401 — fixtures
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

_MIGRATIONS = Path(__file__).resolve().parents[2] / "infra" / "postgres"


def _admin(org: str) -> Any:
    return _principal(f"boss.{org[:8]}@funnels.test", org, "feature:crm",
                      "admin:access:manage")


def _member(org: str, name: str = "ana") -> Any:
    return _principal(f"{name}@funnels.test", org, "feature:crm")


@pytest.fixture
async def f(w, monkeypatch):  # noqa: F811 — a fixture
    """Two Native CRMs with saved funnels on, open to each CRM member."""
    monkeypatch.setattr(get_settings(), "crm_saved_funnels_orgs", "*", raising=False)
    for org in (w.a, w.b):
        w.one("UPDATE crm_settings SET access = 'everyone' "
              "WHERE organization_id = CAST(:o AS uuid)", o=org)
        w.one("INSERT INTO app_user (email, role, status, organization_id) VALUES "
              "('ana@funnels.test', 'employee', 'active', CAST(:o AS uuid)) "
              "ON CONFLICT DO NOTHING", o=org)
    yield w
    for org in (w.a, w.b):
        w.one("DELETE FROM crm_views WHERE organization_id = CAST(:o AS uuid)", o=org)
    w.one("DELETE FROM app_user WHERE email LIKE '%@funnels.test'")


def _choices(w: Any, **over: Any) -> dict[str, Any]:  # noqa: F811
    return {"pipeline": w.website, "chain": True, "range": "30", "source": "Trade show",
            "owner": "ana@funnels.test", "recorded_only": True, "basis": "start", **over}


async def _save(w: Any, user: Any, name: str = "Monday", shared: bool = False,  # noqa: F811
                **over: Any) -> Any:
    return await _call(w.p, user, "POST", "/views", {
        "entity": "funnel", "name": name, "shared": shared, "filters": _choices(w, **over)})


async def _saved(w: Any, user: Any, **kw: Any) -> dict[str, Any]:  # noqa: F811
    res = await _save(w, user, **kw)
    assert res.status_code == 201, res.text
    return res.json()


async def _list(w: Any, user: Any, entity: str = "funnel") -> list[dict[str, Any]]:  # noqa: F811
    res = await _call(w.p, user, "GET", f"/views?entity={entity}")
    assert res.status_code == 200, res.text
    return res.json()


def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    assert "tests/unit/test_crm_saved_funnels_r8.py" in r8_lists.must_run()


# ── A save, and the choices back ────────────────────────────────────────────


async def test_a_saved_funnel_gives_each_choice_back(f) -> None:
    ana = _member(f.a)
    made = await _saved(f, ana)
    assert made["entity"] == "funnel" and made["pinned"] is False
    [one] = await _list(f, ana)
    assert one["filters"] == _choices(f)
    assert one["mine"] is True and one["problems"] == []
    # A choice that is left out takes the value of the screen.
    res = await _call(f.p, ana, "PATCH", f"/views/{made['id']}",
                      {"filters": {"pipeline": "leads"}})
    assert res.status_code == 200, res.text
    assert res.json()["filters"] == {
        "pipeline": "leads", "chain": False, "range": "90", "source": "", "owner": "",
        "recorded_only": False, "basis": "previous"}


@pytest.mark.parametrize("bad", [
    {"entered": 40}, {"steps": []}, {"from": "2026-01-01"}, {"range": "400"},
    {"chain": "yes"}, {"pipeline": ""}, {"owner": 4}, {"basis": "end"},
    {"source": "x" * 201}, {"source": "a\x00b"},
], ids=lambda b: "-".join(b))
async def test_a_funnel_holds_its_choices_only_and_no_number(f, bad) -> None:
    res = await _save(f, _member(f.a), **bad)
    assert res.status_code == 422, res.text
    assert await _list(f, _member(f.a)) == []


@pytest.mark.parametrize("shape", [
    {"layout": "board"}, {"sort": {"key": "name", "dir": "asc"}}, {"columns": ["a"]},
    {"pipeline_id": "00000000-0000-0000-0000-000000000001"},
], ids=lambda s: next(iter(s)))
async def test_a_funnel_takes_no_part_of_a_list(f, shape) -> None:
    res = await _call(f.p, _member(f.a), "POST", "/views", {
        "entity": "funnel", "name": "x", "filters": _choices(f), **shape})
    assert res.status_code == 422, res.text


async def test_a_save_refuses_a_pipeline_that_is_not_there(f) -> None:
    other = f.pipeline("Elsewhere", [], org=f.b)
    for gone in (other, "00000000-0000-0000-0000-000000000001", "nope"):
        res = await _save(f, _member(f.a), pipeline=gone, chain=False)
        assert res.status_code == 422 and "gone" in res.json()["detail"], res.text
    # A deal pipeline goes on into no other one, as on the funnel itself.
    assert (await _save(f, _member(f.a), pipeline=f.machines)).status_code == 422


# ── Who sees it ─────────────────────────────────────────────────────────────


async def test_who_sees_and_changes_a_funnel(f) -> None:
    ana, bob, boss = _member(f.a), _member(f.a, "bob"), _admin(f.a)
    mine = await _saved(f, ana)
    assert (await _save(f, ana, shared=True)).status_code == 403
    ours = await _saved(f, boss, name="Ours", shared=True)
    assert [v["name"] for v in await _list(f, bob)] == ["Ours"]
    for method, path in (("PATCH", ""), ("DELETE", ""), ("PUT", "/pin")):
        res = await _call(f.p, bob, method, f"/views/{mine['id']}{path}", {"name": "x"})
        assert res.status_code == 404, (method, path, res.text)
    assert (await _call(f.p, bob, "DELETE", f"/views/{ours['id']}")).status_code == 403
    # Another organization reads none, and reaches none by its id.
    assert await _list(f, _admin(f.b)) == []
    for method, path in (("PATCH", ""), ("DELETE", ""), ("PUT", "/pin"), ("DELETE", "/pin")):
        res = await _call(f.p, _admin(f.b), method, f"/views/{ours['id']}{path}", {"name": "x"})
        assert res.status_code == 404, (method, path, res.text)


async def test_a_member_with_no_crm_access_gets_nothing(f) -> None:
    ours = await _saved(f, _admin(f.a), shared=True)
    nobody = _principal("guest@funnels.test", f.a, "feature:projects")
    f.one("UPDATE crm_settings SET access = 'admins' "
          "WHERE organization_id = CAST(:o AS uuid)", o=f.a)
    for user in (nobody, _member(f.a)):
        for method, path in (("GET", "/views?entity=funnel"), ("POST", "/views"),
                             ("PUT", f"/views/{ours['id']}/pin")):
            res = await _call(f.p, user, method, path, {
                "entity": "funnel", "name": "x", "filters": _choices(f)})
            assert res.status_code == 403, (method, path, res.text)


# ── Dark, and Mirror ────────────────────────────────────────────────────────


@pytest.mark.parametrize("off", ["crm_saved_funnels_orgs", "crm_funnel_orgs"])
async def test_a_dark_org_answers_as_before(f, monkeypatch, off) -> None:
    boss = _admin(f.a)
    made = await _saved(f, boss, shared=True)
    assert (await f.get("/mode", boss)).json()["saved_funnels"] is True
    monkeypatch.setattr(get_settings(), off, f.b)

    assert "saved_funnels" not in (await f.get("/mode", boss)).json()
    words = {}
    for entity in ("funnel", "funnels"):
        res = await _call(f.p, boss, "GET", f"/views?entity={entity}")
        saved = await _call(f.p, boss, "POST", "/views", {"entity": entity, "name": "x"})
        assert (res.status_code, saved.status_code) == (422, 422)
        words[entity] = (res.json(), [{**e, "input": ""} for e in saved.json()["detail"]])
    assert words["funnel"] == words["funnels"]
    for method, path in (("PATCH", ""), ("DELETE", ""), ("PUT", "/pin"), ("DELETE", "/pin")):
        res = await _call(f.p, boss, method, f"/views/{made['id']}{path}", {"name": "x"})
        assert res.status_code == 404, (method, path, res.text)
    # The flag comes back, and so does the funnel: a flip back deletes nothing.
    monkeypatch.setattr(get_settings(), off, "*")
    assert len(await _list(f, boss)) == 1


async def test_a_mirror_crm_gets_409(f) -> None:
    boss = _admin(f.a)
    made = await _saved(f, boss)
    f.one("UPDATE crm_settings SET mode = 'mirror' "
          "WHERE organization_id = CAST(:o AS uuid)", o=f.a)
    assert "saved_funnels" not in (await f.get("/mode", boss)).json()
    for method, path in (("GET", "/views?entity=funnel"), ("POST", "/views"),
                         ("PATCH", f"/views/{made['id']}"), ("PUT", f"/views/{made['id']}/pin")):
        res = await _call(f.p, boss, method, path, {
            "entity": "funnel", "name": "x", "filters": _choices(f)})
        assert res.status_code == 409, (method, path, res.text)


async def test_no_list_holds_a_funnel(f) -> None:
    ana = _member(f.a)
    made = await _saved(f, ana)
    for entity in ("leads", "deals", "contacts", "organizations", "module:Funnel"):
        rows = await _list(f, ana, entity)
        assert made["id"] not in [r["id"] for r in rows], entity
    res = await _call(f.p, ana, "POST", "/views", {"entity": "leads", "name": "L"})
    # A list view has neither word, so its answer is the one of before.
    assert not {"pinned", "problems"} & set(res.json())
    assert (await _call(f.p, ana, "PUT", f"/views/{res.json()['id']}/pin")).status_code == 422


def test_the_chat_names_no_funnel() -> None:
    """The view tools of the chat take a list or a module, and no funnel."""
    source = (Path(__file__).resolve().parents[2] / "apps" / "agents" / "agent-crm"
              / "agents.py").read_text(encoding="utf-8")
    head = source[source.index("def _view_scope("):]
    assert "funnel" not in head[:head.index("\ndef ")].lower()


# ── The pins ────────────────────────────────────────────────────────────────


async def test_a_pin_is_of_one_member(f) -> None:
    ana, bob = _member(f.a), _member(f.a, "bob")
    ours = await _saved(f, _admin(f.a), shared=True)
    before = f.one("SELECT updated_at FROM crm_views WHERE id = CAST(:i AS uuid)", i=ours["id"])
    res = await _call(f.p, ana, "PUT", f"/views/{ours['id']}/pin")
    assert res.status_code == 200 and res.json()["pinned"] is True, res.text
    assert "pinned_by" not in res.text
    assert [v["pinned"] for v in await _list(f, ana)] == [True]
    assert [v["pinned"] for v in await _list(f, bob)] == [False]
    assert before == f.one(
        "SELECT updated_at FROM crm_views WHERE id = CAST(:i AS uuid)", i=ours["id"])
    # A second pin is no second entry, so one press takes it off.
    await _call(f.p, ana, "PUT", f"/views/{ours['id']}/pin")
    res = await _call(f.p, ana, "DELETE", f"/views/{ours['id']}/pin")
    assert res.json()["pinned"] is False
    assert [v["pinned"] for v in await _list(f, ana)] == [False]


async def test_four_pins_each_member(f) -> None:
    ana = _member(f.a)
    ids = [(await _saved(f, ana, name=f"F{i}"))["id"] for i in range(6)]
    for i in ids[:3]:
        assert (await _call(f.p, ana, "PUT", f"/views/{i}/pin")).status_code == 200
    codes = []
    for i in ids[3:]:
        codes.append((await _call(f.p, ana, "PUT", f"/views/{i}/pin")).status_code)
    assert codes == [200, 409, 409]
    # A pin that is there already is no new one, and a free place takes one.
    assert (await _call(f.p, ana, "PUT", f"/views/{ids[0]}/pin")).status_code == 200
    await _call(f.p, ana, "DELETE", f"/views/{ids[0]}/pin")
    assert (await _call(f.p, ana, "PUT", f"/views/{ids[5]}/pin")).status_code == 200
    # The place of another member is their own.
    ours = await _saved(f, _admin(f.a), shared=True)
    assert (await _call(f.p, _member(f.a, "bob"), "PUT",
                        f"/views/{ours['id']}/pin")).status_code == 200


def test_the_pin_takes_its_lock_before_it_counts() -> None:
    import inspect

    from gateway.routes.crm import saved_funnels

    body = inspect.getsource(saved_funnels.set_pin)
    assert body.index("_LOCK_SQL") < body.index("_COUNT_SQL") < body.index("_PIN_SQL")


async def test_a_funnel_that_was_made_private_takes_no_place(f) -> None:
    ana, boss = _member(f.a), _admin(f.a)
    shared = [await _saved(f, boss, name=f"S{i}", shared=True) for i in range(4)]
    for one in shared:
        await _call(f.p, ana, "PUT", f"/views/{one['id']}/pin")
    await _call(f.p, boss, "PATCH", f"/views/{shared[0]['id']}", {"shared": False})
    mine = await _saved(f, ana)
    assert (await _call(f.p, ana, "PUT", f"/views/{mine['id']}/pin")).status_code == 200


async def test_a_purge_takes_the_address_off_each_pin(f) -> None:
    """Through the purge itself, so the call of `scrub_member` there has a fence."""
    from gateway.routes.admin import members

    from tests.unit._tenant_ladder import tenant_engine_scope
    from tests.unit.test_crm_forms_r8 import _app_dsn

    ours = await _saved(f, _admin(f.a), shared=True)
    for who in ("ana", "bob"):
        await _call(f.p, _member(f.a, who), "PUT", f"/views/{ours['id']}/pin")
    other = await _saved(f, _admin(f.b), shared=True, pipeline="leads", chain=False)
    await _call(f.p, _member(f.b), "PUT", f"/views/{other['id']}/pin")

    from acb_common.db import bind_tenant, release_tenant
    from gateway.routes.crm.core import _tenant_session

    async with tenant_engine_scope(_app_dsn(f.p)):
        scope = bind_tenant(f.a)
        try:
            async with _tenant_session() as db:
                await members.purge_crm_member(db, f.a, "Ana@funnels.test")
        finally:
            release_tenant(scope)
    pins = "SELECT array_to_string(pinned_by, ',') FROM crm_views WHERE id = CAST(:i AS uuid)"
    assert f.one(pins, i=ours["id"]) == "bob@funnels.test"
    assert f.one(pins, i=other["id"]) == "ana@funnels.test"


async def test_the_home_reads_the_pinned_funnels_only(f) -> None:
    ana, bob = _member(f.a), _member(f.a, "bob")
    ours = await _saved(f, _admin(f.a), name="Ours", shared=True)
    await _saved(f, ana, name="Mine")
    await _call(f.p, ana, "PUT", f"/views/{ours['id']}/pin")

    async def names(user: Any, entity: str = "funnel") -> list[str]:
        return [v["name"] for v in await _list(f, user, f"{entity}&pinned=true")]

    assert await names(ana) == ["Ours"]
    assert await names(bob) == []
    assert {v["name"] for v in await _list(f, ana)} == {"Ours", "Mine"}
    # A list of records has no pin, so the word changes nothing there.
    await _call(f.p, ana, "POST", "/views", {"entity": "leads", "name": "L"})
    assert await names(ana, "leads") == ["L"]


async def test_the_list_asks_once_for_each_different_pipeline(f) -> None:
    ana = _member(f.a)

    async def cost() -> int:
        with statements() as seen:
            await _list(f, ana)
        return len(seen)

    await _saved(f, ana, name="F0")
    first = await cost()
    for i in range(1, 5):
        await _saved(f, ana, name=f"F{i}", range="365")
    assert await cost() == first
    # Another question of the same pipeline is another one.
    await _saved(f, ana, name="Leads only", chain=False)
    assert await cost() == first + 1


# ── A part that is gone ─────────────────────────────────────────────────────


async def _problems(w: Any, user: Any) -> dict[str, str]:  # noqa: F811
    [one] = await _list(w, user)
    return {p["part"]: p["message"] for p in one["problems"]}


async def test_a_pipeline_that_is_gone_says_so(f) -> None:
    ana = _member(f.a)
    made = await _saved(f, ana)
    f.one("DELETE FROM crm_lead_pipeline_stages WHERE pipeline_id = CAST(:i AS uuid)",
          i=f.website)
    f.one("DELETE FROM crm_pipelines WHERE id = CAST(:i AS uuid)", i=f.website)
    assert await _problems(f, ana) == {
        "pipeline": "The pipeline of this funnel is gone. Pick another one."}
    # It can be renamed, shared or deleted as before. Its choices need a pipeline.
    path = f"/views/{made['id']}"
    assert (await _call(f.p, ana, "PATCH", path, {"name": "Old"})).status_code == 200
    res = await _call(f.p, ana, "PATCH", path, {"filters": _choices(f)})
    assert res.status_code == 422 and "gone" in res.json()["detail"]


async def test_an_owner_who_left_says_so(f) -> None:
    ana = _member(f.a, "bob")
    await _saved(f, ana)
    assert await _problems(f, ana) == {}
    f.one("UPDATE app_user SET status = 'suspended' WHERE email = 'ana@funnels.test' "
          "AND organization_id = CAST(:o AS uuid)", o=f.a)
    assert "ana@funnels.test is not an active member now" in (await _problems(f, ana))["owner"]


async def test_the_owner_me_is_the_member_who_looks(f) -> None:
    ours = await _saved(f, _admin(f.a), shared=True, owner="me")
    assert ours["filters"]["owner"] == "me"
    [one] = await _list(f, _member(f.a, "bob"))
    assert one["filters"]["owner"] == "me" and one["problems"] == []


async def test_a_source_is_the_id_of_its_group_and_a_gone_group_says_so(
    f, monkeypatch,
) -> None:
    monkeypatch.setattr(get_settings(), "crm_value_groups_orgs", "*", raising=False)
    ana = _member(f.a)
    f.lead("L1", "Enquiry 1", f.website, source="Expo")
    res = await _call(f.p, _admin(f.a), "POST", "/value-groups", {
        "entity": "leads", "field": "lead_source", "label": "Trade show", "values": ["Expo"]})
    assert res.status_code == 201, res.text
    group = str(f.one("SELECT id FROM crm_value_groups "
                      "WHERE organization_id = CAST(:o AS uuid)", o=f.a))
    made = await _saved(f, ana, owner="")
    token = made["filters"]["source"]
    assert token.startswith(f"group:{group}:")
    # A rename of the group changes no saved funnel: 4c counts the same leads.
    res = await _call(f.p, _admin(f.a), "PATCH", f"/value-groups/{group}", {"label": "Fairs"})
    assert res.status_code == 200, res.text
    body = (await f.get("/reports/funnel/v2", ana, pipeline=f.website, source=token)).json()
    assert body["source_values"] == ["Expo"] and body["entered"] == 1
    assert await _problems(f, ana) == {}
    f.one("DELETE FROM crm_value_groups WHERE id = CAST(:g AS uuid)", g=group)
    assert await _problems(f, ana) == {
        "source": "The source group “Trade show” is gone. Pick another source."}


# ── The Change history ──────────────────────────────────────────────────────


async def test_the_change_history_names_a_funnel_and_undoes_it(f, monkeypatch) -> None:
    ana = _member(f.a)
    made = await _saved(f, ana)
    await _call(f.p, ana, "PATCH", f"/views/{made['id']}", {"name": "Weekly"})
    await _call(f.p, ana, "DELETE", f"/views/{made['id']}")
    with f.p.admin_engine.connect() as c:
        rows = c.execute(text(
            "SELECT id, summary, private_to FROM crm_change_log "
            "WHERE organization_id = CAST(:o AS uuid) AND area = 'view' "
            "ORDER BY at, id"), {"o": f.a}).all()
    assert [r.summary for r in rows] == [
        'Saved the funnel "Monday"', 'Renamed the funnel "Monday" to "Weekly"',
        'Deleted the funnel "Weekly"']
    assert {r.private_to for r in rows} == {"ana@funnels.test"}
    # With the flag off, the Undo is a 404, and never a 500.
    monkeypatch.setattr(get_settings(), "crm_saved_funnels_orgs", "")
    undo = f"/change-history/{rows[-1].id}/undo"
    assert (await _call(f.p, ana, "POST", undo)).status_code == 404
    monkeypatch.setattr(get_settings(), "crm_saved_funnels_orgs", "*")
    res = await _call(f.p, ana, "POST", undo)
    assert res.status_code == 200, res.text
    [one] = await _list(f, ana)
    assert (one["id"], one["name"], one["filters"]) == (made["id"], "Weekly", _choices(f))


# ── The migration ───────────────────────────────────────────────────────────


def _bare(sql: str) -> str:
    return sql.replace("BEGIN;", "").replace("COMMIT;", "")


async def test_a_replay_of_the_ladder_keeps_a_saved_funnel(f) -> None:
    """`MIGRATION_REPLAY_ALL=1` runs 287 again, and its check knows no funnel."""
    [older] = [p for p in _MIGRATIONS.glob("*_crm_views_module_entity.sql")]
    old = _bare(older.read_text(encoding="utf-8"))
    entity = ("INSERT INTO crm_views (organization_id, entity, name, owner_email) "
              "VALUES (CAST(:o AS uuid), :e, 'V', 'ana@funnels.test')")
    with f.p.admin_engine.connect() as c:
        trans = c.begin()
        try:
            c.execute(text(entity), {"o": f.a, "e": "funnel"})
            for sql in (old, _bare(_migration()), old):
                c.exec_driver_sql(sql)
            c.execute(text(entity), {"o": f.a, "e": "funnel"})
            c.execute(text(entity), {"o": f.a, "e": "module:Invoices"})
            # On the check of 250, it still widens.
            c.exec_driver_sql(
                "DELETE FROM crm_views; "
                "ALTER TABLE crm_views DROP CONSTRAINT crm_views_entity_known; "
                "ALTER TABLE crm_views ADD CONSTRAINT crm_views_entity_known CHECK "
                "(entity IN ('leads', 'deals', 'contacts', 'organizations'))")
            c.exec_driver_sql(old)
            c.execute(text(entity), {"o": f.a, "e": "module:Invoices"})
        finally:
            trans.rollback()


def _migration() -> str:
    found = [p for p in sorted(_MIGRATIONS.glob("*.sql"))
             if p.name != "schema.generated.sql"
             and "ADD COLUMN IF NOT EXISTS pinned_by" in p.read_text(encoding="utf-8")]
    assert len(found) == 1, [p.name for p in found]
    return found[0].read_text(encoding="utf-8")


@pytest.mark.parametrize("filled", [False, True], ids=["empty", "filled"])
async def test_the_migration_keeps_each_view_and_runs_twice(f, filled) -> None:
    sql = _bare(_migration())
    old = ("ALTER TABLE crm_views DROP COLUMN pinned_by; "
           "ALTER TABLE crm_views DROP CONSTRAINT crm_views_entity_known; "
           "ALTER TABLE crm_views ADD CONSTRAINT crm_views_entity_known CHECK (entity IN "
           "('leads','deals','contacts','organizations') OR entity ~ '^module:')")
    with f.p.admin_engine.connect() as c:
        trans = c.begin()
        try:
            c.exec_driver_sql(old)
            if filled:
                for entity in ("leads", "module:Invoices"):
                    c.execute(text(
                        "INSERT INTO crm_views (organization_id, entity, name, owner_email) "
                        "VALUES (CAST(:o AS uuid), :e, 'V', 'ana@funnels.test')"),
                        {"o": f.a, "e": entity})
            c.exec_driver_sql(sql)
            c.exec_driver_sql(sql)
            c.execute(text(
                "INSERT INTO crm_views (organization_id, entity, name, owner_email) VALUES "
                "(CAST(:o AS uuid), 'funnel', 'F', 'ana@funnels.test')"), {"o": f.a})
            rows = c.execute(text(
                "SELECT entity, pinned_by FROM crm_views "
                "WHERE organization_id = CAST(:o AS uuid) ORDER BY entity"), {"o": f.a}).all()
            assert [tuple(r) for r in rows] == [
                (e, []) for e in (["funnel", "leads", "module:Invoices"] if filled
                                  else ["funnel"])]
            with pytest.raises(Exception, match="crm_views_entity_known"):
                c.execute(text(
                    "INSERT INTO crm_views (organization_id, entity, name, owner_email) "
                    "VALUES (CAST(:o AS uuid), 'funnels', 'F', 'a@b.test')"), {"o": f.a})
        finally:
            trans.rollback()
