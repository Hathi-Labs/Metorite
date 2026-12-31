"""BRAIN-12a (task 6846): a merge of two CRM records takes the links of the Studio
apps with it, and its Undo gives them back, on a real database (R8).

Spec: ``project-docs/specs/ai_studio_rows/BRAIN-12.md``. The CRM half is
``test_crm_merge_r8.py``. The databases come from ``scripts/dev_db.sh --export``.
Without them each test here SKIPS, and a skip is not a pass.
"""

from __future__ import annotations

import asyncio
import contextlib
import itertools
import json
import time
import uuid
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings
from acb_common.db import tenant_session
from acb_common.studio_access import Viewer
from gateway.studio import objects_store, packages_store
from gateway.studio.objects_store import Write
from sqlalchemy import event, text

from tests.unit._tenant_ladder import tenant_engine_scope, triggers_off
from tests.unit.test_crm_merge_r8 import _compare, _merge, _undo, ms  # noqa: F401
from tests.unit.test_crm_product_r8 import _admin, _app_dsn, _call
from tests.unit.test_crm_recycle_r8 import _bin, _clean, _make, _run, ns  # noqa: F401
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_studio_draft_live_r8 import go_live

pytestmark = _DB_GATE

ANA = "ana@brain12.test"
_VIEWER = Viewer(ANA)
TABLE = {"leads": "crm_leads", "contacts": "crm_contacts", "organizations": "crm_companies"}
TARGET = {"leads": "crm.lead", "contacts": "crm.contact", "organizations": "crm.company"}
FIELD = {"leads": "lead", "contacts": "person", "organizations": "customer"}


def _objects() -> list[dict[str, Any]]:
    fields = [
        {"key": "title", "type": "text"},
        {"key": "customer", "type": "relation", "to": "crm.company", "hot": True},
        {"key": "payer", "type": "relation", "to": "crm.account"},
        {"key": "person", "type": "relation", "to": "crm.contact"},
        {"key": "lead", "type": "relation", "to": "crm.lead"},
        {"key": "parties", "type": "relation", "to": "crm.company", "many": True},
        # The bin row of a merge uses this word for a deal. Here a member chose it.
        {"key": "is_primary", "type": "relation", "to": "crm.company"},
    ]
    return [{"name": "claim", "fields": fields},
            {"name": "ledger", "append_only": True, "fields": fields}]


async def _app(p: Any, org: str, name: str, objects: list[dict[str, Any]] | None = None,
               **more: Any) -> SimpleNamespace:
    """A live app of Ana with ``claim`` and the append-only ``ledger``, or with *objects*."""
    manifest = {"studio": 1, "id": name, "name": "Claims", "purpose": "Track the claims.",
                "objects": objects or _objects(), **more}
    async with tenant_engine_scope(_app_dsn(p)), tenant_session(org) as db:
        made = await packages_store.create_package(db, ANA, manifest,
                                                   author=packages_store.NO_HISTORY)
        await go_live(db, ANA, made.id)
        await objects_store.sync_objects(db, ANA, package_id=made.id, objects=manifest["objects"])
        ids = {o.name: o.id for o in await objects_store.list_objects(db, made.id)}
    return SimpleNamespace(p=p, org=org, pkg=made.id, **ids)


async def _put(app: Any, obj: str = "claim", **data: Any) -> str:
    async with tenant_engine_scope(_app_dsn(app.p)), tenant_session(app.org) as db:
        [rec] = await objects_store.apply_writes(
            db, ANA, package_id=app.pkg, viewer=_VIEWER,
            writes=[Write("create", getattr(app, obj), data={"title": "C", **data})])
    return rec.id


def _data(p: Any, record: str) -> dict[str, Any]:
    [[data]] = _run(p, "SELECT data FROM studio_records WHERE id = CAST(:r AS uuid)", r=record)
    return dict(data)


def _one(ident: str) -> dict[str, str]:
    return {"id": ident}


@pytest.fixture
def apps(ms, app_engine, monkeypatch):  # noqa: F811
    """The CRM of two orgs with the merge on, and Studio on. The apps go at the end."""
    monkeypatch.setattr(get_settings(), "studio_orgs", "*")
    monkeypatch.setattr(get_settings(), "crm_merge_app_links_orgs", "*", raising=False)
    yield ms
    with ms.admin_engine.begin() as c:
        ids = [str(i) for i, in c.execute(text("SELECT id FROM apps WHERE slug LIKE 'brain12-%'"))]
        for table, col in (("app_audit", "app_id"), ("studio_objects", "package_id"),
                           ("app_versions", "app_id")):
            c.execute(text(f"DELETE FROM {table} WHERE {col} = ANY(CAST(:ids AS uuid[]))"),
                      {"ids": ids})
        c.execute(text("DELETE FROM apps WHERE slug LIKE 'brain12-%'"))


def _name() -> str:
    return f"brain12-{uuid.uuid4().hex[:8]}"


@pytest.mark.parametrize("slug", ["leads", "contacts", "organizations"])
async def test_r8_a_merge_takes_each_link_with_it(apps, slug) -> None:
    """The fault of task 6846: before BRAIN-12a the second claim named a record that is gone."""
    o = apps.org_a
    app, key = await _app(apps, o, _name()), FIELD[slug]
    kept, gone = _make(apps, o, TABLE[slug]), _make(apps, o, TABLE[slug])
    first, second = await _put(app, **{key: _one(kept)}), await _put(app, **{key: _one(gone)})
    await _merge(apps, o, slug, kept, gone)
    assert _data(apps, first)[key] == _one(kept)
    assert _data(apps, second)[key] == _one(kept)
    assert not (await _compare(apps, o, slug, kept, _make(apps, o, TABLE[slug])))["moves"]


def _co(p: Any, org: str, name: str = "Acme") -> str:
    return _make(p, org, "crm_companies", name=name)


def _history(p: Any, record: str) -> list[Any]:
    return _run(p, "SELECT op, actor, changes, via_kind FROM studio_record_changes WHERE "
                   "record_id = CAST(:r AS uuid) ORDER BY id", r=record)


def _hot(p: Any, record: str) -> list[str]:
    return [v for v, in _run(p, "SELECT v_text FROM studio_record_hot WHERE record_id = "
                                "CAST(:r AS uuid) AND field_key = 'customer'", r=record)]


async def _set(app: Any, record: str, **data: Any) -> None:
    async with tenant_engine_scope(_app_dsn(app.p)), tenant_session(app.org) as db:
        await objects_store.update_record(db, ANA, app.claim, record, data,
                                          package_id=app.pkg, viewer=_VIEWER)


async def test_r8_each_kind_of_field_moves_and_goes_back(apps) -> None:
    """The alias, a list, a hot field and the key `is_primary`. Mutations: no alias; no
    `warm`; no `told`; `main` of the Undo without its test of `t`."""
    o = apps.org_a
    app, kept, gone, third = await _app(apps, o, _name()), _co(apps, o), _co(apps, o), _co(apps, o)
    rid = await _put(app, customer=_one(gone), payer=_one(gone), is_primary=_one(gone),
                     parties=[_one(third), _one(gone)])
    was, now = _data(apps, rid), _one(kept)
    [[stamp]] = _run(apps, "SELECT updated_at FROM studio_records WHERE id = CAST(:r AS uuid)", r=rid)
    done = await _merge(apps, o, "organizations", kept, gone)
    assert done["moved"] == 4
    assert _data(apps, rid) == {"title": "C", "customer": now, "payer": now, "is_primary": now,
                                "parties": [_one(third), now]}
    assert _hot(apps, rid) == [kept]
    [[later, by]] = _run(apps, "SELECT updated_at, updated_by FROM studio_records WHERE id = "
                               "CAST(:r AS uuid)", r=rid)
    assert later > stamp and by == _admin(o).email
    op, actor, changes, via = _history(apps, rid)[-1]
    assert (op, actor, via) == ("update", _admin(o).email, None)
    assert changes == {k: {"old": was[k], "new": _data(apps, rid)[k]}
                       for k in ("customer", "payer", "is_primary", "parties")}
    r = await _undo(apps, o, done["change_id"])
    assert r.status_code == 200, r.text
    assert _data(apps, rid) == was and _hot(apps, rid) == [gone] and _bin(apps, o) == 0
    assert len(_history(apps, rid)) == 3


@pytest.mark.parametrize("spell", [str.upper, lambda i: i.replace("-", "")])
async def test_r8_an_id_in_another_spelling_moves(apps, spell) -> None:
    """Mutation: compare the id as it is stored."""
    o = apps.org_a
    app, kept, gone = await _app(apps, o, _name()), _co(apps, o), _co(apps, o)
    rid = await _put(app, customer=_one(spell(gone)))
    done = await _merge(apps, o, "organizations", kept, gone)
    assert _data(apps, rid)["customer"] == _one(kept) and _hot(apps, rid) == [kept]
    assert (await _undo(apps, o, done["change_id"])).status_code == 200
    assert _data(apps, rid)["customer"] == _one(gone)


@pytest.mark.parametrize("first", [0, 1])
@pytest.mark.parametrize("value", ["B", "BB", "KB", "AB", "BK", "ABKB", "XB", "BXK"])
async def test_r8_a_list_comes_back_in_each_order_of_two_undos(apps, value, first) -> None:
    """B and A merge into K, one after the other. The items come back, in any order.
    Mutations: `ids` names a record once; the Undo moves each item."""
    o = apps.org_a
    app = await _app(apps, o, _name())
    ids = {c: _co(apps, o, f"Co {c}") for c in "KABX"}
    rid = await _put(app, parties=[_one(ids[c]) for c in value])
    changes = [(await _merge(apps, o, "organizations", ids["K"], ids[c]))["change_id"]
               for c in "BA"]
    merged = [ids["K"] if c in "AB" else ids[c] for c in value]
    assert [v["id"] for v in _data(apps, rid)["parties"]] == merged
    for n in (first, 1 - first):
        r = await _undo(apps, o, changes[n])
        assert r.status_code == 200, r.text
    assert sorted(v["id"] for v in _data(apps, rid)["parties"]) == sorted(ids[c] for c in value)


@pytest.mark.parametrize("order", list(itertools.permutations(range(2))))
async def test_r8_two_records_come_back_in_each_order(apps, order) -> None:
    o = apps.org_a
    app, kept, a, b = await _app(apps, o, _name()), *(_co(apps, o) for _ in range(3))
    ra, rb = await _put(app, customer=_one(a)), await _put(app, customer=_one(b))
    changes = [(await _merge(apps, o, "organizations", kept, x))["change_id"] for x in (a, b)]
    for n in order:
        assert (await _undo(apps, o, changes[n])).status_code == 200
    assert (_data(apps, ra)["customer"], _data(apps, rb)["customer"]) == (_one(a), _one(b))


async def test_r8_undo_keeps_a_link_that_a_member_changed(apps) -> None:
    """A link that names another record now stays, a record that is gone is no error, and
    a new link to the kept record stays. Mutation: the Undo without `only`."""
    o = apps.org_a
    app, kept, gone, third = await _app(apps, o, _name()), _co(apps, o), _co(apps, o), _co(apps, o)
    moved, same, dead = [await _put(app, customer=_one(gone)) for _ in range(3)]
    done = await _merge(apps, o, "organizations", kept, gone)
    await _set(app, moved, customer=_one(third))
    _run(apps, "DELETE FROM studio_records WHERE id = CAST(:r AS uuid)", r=dead)
    new = await _put(app, customer=_one(kept))
    r = await _undo(apps, o, done["change_id"])
    assert r.status_code == 200, r.text
    assert [_data(apps, x)["customer"]["id"] for x in (moved, same, new)] == [third, gone, kept]
    [[said]] = _run(apps, "SELECT summary FROM crm_change_log WHERE organization_id = "
                          "CAST(:o AS uuid) AND undoes_id IS NOT NULL", o=o)
    assert "1 row went back" in said and "2 stayed because they changed since" in said


async def test_r8_another_org_keeps_its_links(apps) -> None:
    """Even a record of org B that holds the very id of org A."""
    a, b = apps.org_a, apps.org_b
    mine, theirs = await _app(apps, a, _name()), await _app(apps, b, _name())
    kept, gone = _co(apps, a), _co(apps, a)
    rid, other = await _put(mine, customer=_one(gone)), await _put(theirs, customer=_one(gone))
    done = await _merge(apps, a, "organizations", kept, gone)
    assert _data(apps, rid)["customer"] == _one(kept)
    assert _data(apps, other)["customer"] == _one(gone) and len(_history(apps, other)) == 1
    assert (await _undo(apps, a, done["change_id"])).status_code == 200
    assert len(_history(apps, other)) == 1


async def test_r8_a_record_that_can_never_change_stays_and_the_screen_says_it(apps) -> None:
    """Mutation: no test of `append_only`, and the trigger of 568 stops the merge."""
    o = apps.org_a
    app, kept, gone = await _app(apps, o, _name()), _co(apps, o), _co(apps, o)
    posted, plain = await _put(app, "ledger", customer=_one(gone)), await _put(app, customer=_one(gone))
    seen = await _compare(apps, o, "organizations", kept, gone)
    assert "1 app record" in seen["moves"]
    assert ("1 app record can never change, so it keeps its link to the record that goes."
            in seen["notes"])
    await _merge(apps, o, "organizations", kept, gone)
    assert _data(apps, posted)["customer"] == _one(gone)
    assert _data(apps, plain)["customer"] == _one(kept)


async def test_r8_the_app_records_count_under_the_bound(apps, monkeypatch) -> None:
    """Mutation: no app records in the count of the compare read, or of the merge."""
    from gateway.routes.crm import merge

    o = apps.org_a
    app, kept, gone = await _app(apps, o, _name()), _co(apps, o), _co(apps, o)
    rid = await _put(app, customer=_one(gone))
    monkeypatch.setattr(merge, "MAX_MOVES", 0)
    shown = await _compare(apps, o, "organizations", kept, gone)
    assert "too large to merge" in shown["refusal"]
    r = await _call(apps, _admin(o), "POST", f"/crm/organizations/{kept}/merge",
                    {"other": gone, "seen": shown["seen"]})
    assert r.status_code == 409 and "too large" in r.text, r.text
    assert _data(apps, rid)["customer"] == _one(gone)


async def test_r8_off_the_flag_no_statement_reads_an_app(apps, monkeypatch) -> None:
    from sqlalchemy.engine import Engine

    monkeypatch.setattr(get_settings(), "crm_merge_app_links_orgs", "")
    o = apps.org_a
    app, kept, gone = await _app(apps, o, _name()), _co(apps, o), _co(apps, o)
    rid = await _put(app, customer=_one(gone))
    said: list[str] = []

    def note(conn: Any, cursor: Any, sql: str, *_: Any) -> None:
        said.append(sql)

    event.listen(Engine, "before_cursor_execute", note)
    try:
        assert (await _compare(apps, o, "organizations", kept, gone))["moves"] == []
        done = await _merge(apps, o, "organizations", kept, gone)
        assert (await _undo(apps, o, done["change_id"])).status_code == 200
    finally:
        event.remove(Engine, "before_cursor_execute", note)
    assert said and not [s for s in said if "studio_" in s]
    assert _data(apps, rid)["customer"] == _one(gone)


async def test_r8_undo_works_after_the_flag_goes_off(apps, monkeypatch) -> None:
    o = apps.org_a
    app, kept, gone = await _app(apps, o, _name()), _co(apps, o), _co(apps, o)
    rid = await _put(app, customer=_one(gone))
    done = await _merge(apps, o, "organizations", kept, gone)
    monkeypatch.setattr(get_settings(), "crm_merge_app_links_orgs", "")
    assert (await _undo(apps, o, done["change_id"])).status_code == 200
    assert _data(apps, rid)["customer"] == _one(gone)


async def test_r8_a_busy_or_slow_store_gives_409_and_nothing_changes(apps, monkeypatch) -> None:
    """For the merge and for its Undo. Mutation: no `_store` around the call."""
    o = apps.org_a
    app, kept, gone = await _app(apps, o, _name()), _co(apps, o), _co(apps, o)
    rid = await _put(app, customer=_one(gone))
    seen = (await _compare(apps, o, "organizations", kept, gone))["seen"]

    async def merge_() -> Any:
        return await _call(apps, _admin(o), "POST", f"/crm/organizations/{kept}/merge",
                           {"other": gone, "seen": seen})

    async def refused(act: Any) -> None:
        with apps.admin_engine.connect() as c:
            tx = c.begin()
            c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": o})
            c.execute(text(objects_store._ORG_LOCK_SQL))
            r = await asyncio.wait_for(act(), 60)
            tx.rollback()
        assert r.status_code == 409, r.text
        with monkeypatch.context() as m:
            m.setattr(objects_store, "CORE_LINK_BUDGET_S", 0.0)
            r = await act()
        assert r.status_code == 409, r.text

    with monkeypatch.context() as m:
        m.setattr(objects_store, "CORE_LINK_BUDGET_S", 0.0)
        shown = await _compare(apps, o, "organizations", kept, gone)
    assert "too many records" in shown["refusal"] and shown["seen"] == seen
    await refused(merge_)
    assert _data(apps, rid)["customer"] == _one(gone) and _bin(apps, o) == 0
    done = (await merge_()).json()
    await refused(lambda: _undo(apps, o, done["change_id"]))
    assert _data(apps, rid)["customer"] == _one(kept) and _bin(apps, o) == 1
    assert (await _undo(apps, o, done["change_id"])).status_code == 200


@pytest.mark.parametrize("every", [80, 10])
@pytest.mark.parametrize("old_statistics", [True, False])
async def test_r8_two_hundred_thousand_records_fit_the_budget(
        apps, monkeypatch, old_statistics, every) -> None:
    """5 objects with 40,000 records each. 2,500 records, and then 20,000 (``MAX_MOVES``),
    link to the record that goes, in a hot field. The budget is wide here, because other
    jobs share the box. Mutations: a step that joins ``hit`` to ``rec``; nested loops on,
    with the statistics of the time before the records came.

    The Undo has its own transaction, as in the product. In one transaction, Postgres
    checks the foreign key of each hot row again, and that check is slow here."""
    monkeypatch.setattr(objects_store, "CORE_LINK_BUDGET_S", 20.0)
    o = apps.org_a
    made = [await _app(apps, o, _name()) for _ in range(5)]
    kept, gone = _co(apps, o), _co(apps, o)
    tables = ("studio_records", "studio_record_hot")

    def analyze() -> None:
        with apps.admin_engine.begin() as c:
            for table in tables:
                c.execute(text(f"ANALYZE {table}"))

    with apps.admin_engine.begin() as c:
        for table in tables:
            c.execute(text(f"ALTER TABLE {table} SET (autovacuum_enabled = false)"))
    analyze()
    with apps.admin_engine.begin() as c:
        for app in made:
            args = {"o": o, "c": app.claim, "g": gone, "every": every}
            c.execute(text(
                "INSERT INTO studio_records (organization_id, object_id, data, created_by, "
                "updated_by) SELECT CAST(:o AS uuid), CAST(:c AS uuid), jsonb_build_object("
                "'title', repeat('x', 60), 'customer', jsonb_build_object('id', "
                "CASE WHEN n % :every = 0 THEN :g ELSE gen_random_uuid()::text END)), "
                "'a@x.test', 'a@x.test' FROM generate_series(1, 40000) n"), args)
        # No foreign key check here. With old statistics, each check reads the table.
        with triggers_off(c, "studio_record_hot"):
            c.execute(text(
                "INSERT INTO studio_record_hot (organization_id, object_id, record_id, "
                "field_key, v_text) SELECT organization_id, object_id, id, 'customer', "
                "data -> 'customer' ->> 'id' FROM studio_records WHERE organization_id = "
                "CAST(:o AS uuid) AND data -> 'customer' ->> 'id' = :g"), args)
    if not old_statistics:
        analyze()
    n, spans = 200_000 // every, []
    t = time.monotonic()
    async with tenant_engine_scope(_app_dsn(apps)), tenant_session(o) as db:
        assert await objects_store.count_core_links(db, "crm.company", gone) == (n, 0)
        spans.append(time.monotonic() - t)
        done = await objects_store.move_core_links(db, ANA, "crm.company", gone, kept)
        spans.append(time.monotonic() - t)
        for name in ("enable_nestloop", "jit"):
            now, usual = (await db.execute(text(
                "SELECT setting, reset_val FROM pg_settings WHERE name = :n"), {"n": name})).one()
            assert now == usual, name
    assert sum(len(m["ids"]) for m in done) == n
    async with tenant_engine_scope(_app_dsn(apps)), tenant_session(o) as db:
        back = await objects_store.move_core_links(db, ANA, "crm.company", kept, gone, only=done)
        spans.append(time.monotonic() - t)
    print(f"links {n}, old statistics {old_statistics}: count, move and Undo end at",
          [round(x, 2) for x in spans])
    analyze()  # The cleanup deletes each record, and it checks the same keys.
    assert sum(len(m["ids"]) for m in back) == n
    assert _run(apps, "SELECT count(*) FROM studio_record_hot WHERE v_text = :g", g=gone) == [(n,)]


# ── BRAIN-12d (task 7258): a save follows a merge, and the Undo counts the later merges ──


async def _batch(app: Any, *writes: Write, viewer: Viewer = _VIEWER,
                 module: str | None = None) -> list[Any]:
    async with tenant_engine_scope(_app_dsn(app.p)), tenant_session(app.org) as db:
        return await objects_store.apply_writes(db, viewer.email, package_id=app.pkg,
                                                viewer=viewer, writes=writes, logic_module=module)


async def test_r8_a_stale_save_keeps_the_link_and_the_undo_gives_it_back(apps) -> None:
    """The fault: the save of a screen that was open before the merge brought the record that
    is gone back. Mutations: no `_follow_merges` on an update; the follow after `_changes`."""
    o = apps.org_a
    app, kept, gone, third = await _app(apps, o, _name()), _co(apps, o), _co(apps, o), _co(apps, o)
    rid = await _put(app, customer=_one(gone), payer=_one(gone), parties=[_one(third), _one(gone)])
    stale = _data(apps, rid)
    done = await _merge(apps, o, "organizations", kept, gone)
    moved = _data(apps, rid)
    await _set(app, rid, **{**stale, "title": "New"})
    assert _data(apps, rid) == {**moved, "title": "New"} and _hot(apps, rid) == [kept]
    assert _history(apps, rid)[-1][2] == {"title": {"old": "C", "new": "New"}}
    assert (await _undo(apps, o, done["change_id"])).status_code == 200
    assert _data(apps, rid) == {**stale, "title": "New"} and _hot(apps, rid) == [gone]


async def test_r8_a_member_who_may_not_set_the_link_saves_a_stale_form(apps) -> None:
    """The writer role hides the link and another role shows it. Such a save is no change of
    the link. Mutation: the follow after `_check_write`."""
    o, ben = apps.org_a, Viewer("ben@brain12.test", frozenset({"reader", "clerk"}))
    fields = [{"key": "title", "type": "text"},
              {"key": "customer", "type": "relation", "to": "crm.company"}]
    app = await _app(apps, o, _name(), roles=["reader", "clerk"], objects=[
        {"name": "claim", "fields": fields, "access": [
            {"role": "reader", "read": "all"},
            {"role": "clerk", "read": "all", "write": "all", "hide": ["customer"]}]}])
    kept, gone, third = (_co(apps, o) for _ in range(3))
    rid = await _put(app, customer=_one(gone))
    with pytest.raises(objects_store.BatchError) as caught:
        await _batch(app, Write("update", app.claim, rid, {"customer": _one(third)}), viewer=ben)
    assert "customer" in str(caught.value.cause)
    await _merge(apps, o, "organizations", kept, gone)
    await _batch(app, Write("update", app.claim, rid, {"title": "New", "customer": _one(gone)}),
                 viewer=ben)
    assert _data(apps, rid) == {"title": "New", "customer": _one(kept)}


@pytest.mark.parametrize("slug", ["leads", "contacts", "organizations"])
async def test_r8_a_create_follows_a_chain_of_merges(apps, slug) -> None:
    """Also an append-only record, and an id in capitals. Mutations: one hop; no target map."""
    o, key = apps.org_a, FIELD[slug]
    app = await _app(apps, o, _name())
    a, b, c = (_make(apps, o, TABLE[slug]) for _ in range(3))
    await _merge(apps, o, slug, b, a)
    await _merge(apps, o, slug, c, b)
    for obj, ident in (("claim", a), ("claim", a.upper()), ("claim", b), ("ledger", a)):
        assert _data(apps, await _put(app, obj, **{key: _one(ident)}))[key] == _one(c)


async def test_r8_lines_and_two_writes_of_one_record_follow(apps) -> None:
    """Mutation: `_find_kept` compares each write with the record before the batch."""
    o = apps.org_a
    app = await _app(apps, o, _name(), objects=[
        {"name": "claim", "fields": [
            {"key": "title", "type": "text"},
            {"key": "customer", "type": "relation", "to": "crm.company"},
            {"key": "items", "type": "relation", "to": "item", "lines": "claim"}]},
        {"name": "item", "fields": [
            {"key": "claim", "type": "relation", "to": "claim", "hot": True},
            {"key": "maker", "type": "relation", "to": "crm.company"}]}])
    kept, gone, third = (_co(apps, o) for _ in range(3))
    # An old link: this claim named the record before the flip, so no merge moved it.
    rid = await _put(app, customer=_one(third))
    await _merge(apps, o, "organizations", kept, gone)
    _run(apps, "UPDATE studio_records SET data = jsonb_set(data, '{customer,id}', to_jsonb("
               "CAST(:g AS text))) WHERE id = CAST(:r AS uuid)", g=gone, r=rid)
    parent, line = await _batch(app, Write("create", app.claim, data={"title": "P"}),
                                Write("create", app.item, data={"maker": _one(gone)}, parent=0))
    assert _data(apps, line.id) == {"maker": _one(kept), "claim": _one(parent.id)}
    await _set(app, rid, title="Only the title", customer=_one(gone))
    assert _data(apps, rid)["customer"] == _one(gone), "an old link blocks no edit"
    # Another write of the batch asks the same id. The old link stays, and the new one follows.
    _, fresh = await _batch(app, Write("update", app.claim, rid, {"title": "T"}),
                            Write("create", app.claim, data={"customer": _one(gone)}))
    assert [_data(apps, r)["customer"] for r in (rid, fresh.id)] == [_one(gone), _one(kept)]
    await _batch(app, Write("update", app.claim, rid, {"customer": _one(third)}),
                 Write("update", app.claim, rid, {"customer": _one(gone)}))
    assert _data(apps, rid)["customer"] == _one(kept)


async def test_r8_an_import_follows(apps) -> None:
    """A chunk of a CSV import, through the batch ledger."""
    from gateway.studio import batch_store

    o, app = apps.org_a, await _app(apps, apps.org_a, _name())
    kept, gone = _co(apps, o), _co(apps, o)
    await _merge(apps, o, "organizations", kept, gone)
    writes = [Write("create", app.claim, data={"title": "Row", "customer": _one(gone)})]
    async with tenant_engine_scope(_app_dsn(apps)), tenant_session(o) as db:
        batch = await batch_store.open_batch(
            db, ANA, package_id=app.pkg, action="import",
            items=[batch_store.BatchItem("1", writes)])
        await batch_store.run_chunk(db, ANA, batch.id, {"1": writes}, viewer=_VIEWER)
    [[data]] = _run(apps, "SELECT data FROM studio_records WHERE object_id = CAST(:b AS uuid)",
                    b=app.claim)
    assert data["customer"] == _one(kept)


@pytest.mark.parametrize("many", [False, True, "later"])
@pytest.mark.parametrize("first", [0, 1])
async def test_r8_a_link_that_changed_between_two_merges(apps, first, many) -> None:
    """The fault: B merges into K, a member sets A, and A merges into K. The Undo of the first
    merge gave the claim B. Mutation: no `later` in `move_core_links`."""
    o = apps.org_a
    app = await _app(apps, o, _name())
    ids = {c: _co(apps, o, f"Co {c}") for c in "KAB"}
    key = "parties" if many is True else "customer"

    def value(c: str, wrap: bool = many is True) -> Any:
        return [_one(ids[c])] if wrap else _one(ids[c])

    rid = await _put(app, **{key: value("B")})
    changes = [(await _merge(apps, o, "organizations", ids["K"], ids["B"]))["change_id"]]
    if many == "later":
        # The app changed the field from one value to many in between.
        _run(apps, "UPDATE studio_object_fields SET hot = false, spec = spec || "
                   "'{\"many\": true}'::jsonb WHERE object_id = CAST(:b AS uuid) "
                   "AND key = 'customer'", b=app.claim)
    end = value("A", many is not False)
    await _set(app, rid, **{key: end})
    changes.append((await _merge(apps, o, "organizations", ids["K"], ids["A"]))["change_id"])
    for n in (first, 1 - first):
        r = await _undo(apps, o, changes[n])
        assert r.status_code == 200, r.text
    assert _data(apps, rid)[key] == end
    said = [s for s, in _run(apps, "SELECT summary FROM crm_change_log WHERE organization_id = "
                                   "CAST(:o AS uuid) AND undoes_id IS NOT NULL", o=o)]
    assert sum("1 stayed because they changed since" in s for s in said) == 1, said


async def test_r8_ids_that_no_merge_took_stay_as_sent(apps) -> None:
    """Another org, no merge, a record that came back, and a kept record that is gone. An id
    that is no UUID gives no fault. BRAIN-12b: a merge past the 30 days still counts, before
    the cleanup and after it. Mutations: no test of the live record; `_FRESH` in the read; no
    `_plain_id`; no read of `crm_merged_ids`."""
    o, app = apps.org_a, await _app(apps, apps.org_a, _name())
    x, y = _co(apps, apps.org_b), _co(apps, apps.org_b)
    await _merge(apps, apps.org_b, "organizations", x, y)
    kept, back, old, lost, lost_kept = (_co(apps, o) for _ in range(5))
    for ident in (back, old):
        await _merge(apps, o, "organizations", kept, ident)
    await _merge(apps, o, "organizations", lost_kept, lost)
    _run(apps, "INSERT INTO crm_companies (id, organization_id, name) VALUES "
               "(CAST(:i AS uuid), CAST(:o AS uuid), 'Back')", i=back, o=o)
    _run(apps, "UPDATE crm_deleted_records SET deleted_at = now() - interval '31 days' "
               "WHERE record_id = CAST(:i AS uuid)", i=old)
    _run(apps, "DELETE FROM crm_companies WHERE id = CAST(:i AS uuid)", i=lost_kept)
    for ident in (y, str(uuid.uuid4()), back, lost):
        rid = await _put(app, customer=_one(ident))
        assert _data(apps, rid)["customer"] == _one(ident)
    assert _data(apps, await _put(app, customer=_one(old)))["customer"] == _one(kept)
    await _clean(apps, o)
    assert not _run(apps, "SELECT 1 FROM crm_deleted_records WHERE record_id = CAST(:i AS uuid)", i=old)
    assert _data(apps, await _put(app, customer=_one(old)))["customer"] == _one(kept)
    # The store takes such an id today, so the read must not meet it.
    assert _data(apps, await _put(app, customer=_one("abc"), payer=_one(back)))["customer"] == (
        _one("abc"))


async def test_r8_one_read_for_a_batch_and_none_off_the_flag(apps, monkeypatch) -> None:
    """With an empty list a save runs the statements that it ran before 12d. The most
    links of a batch, 50 records of 500, need one read too."""
    from sqlalchemy.engine import Engine

    o, app = apps.org_a, await _app(apps, apps.org_a, _name())
    kept, gone = _co(apps, o), _co(apps, o)
    await _merge(apps, o, "organizations", kept, gone)
    said: list[str] = []
    took: list[float] = []

    def note(conn: Any, cursor: Any, sql: str, *_: Any) -> None:
        said.append(sql)

    read = objects_store._CORE_FOLLOW.read

    async def timed(*args: Any) -> Any:
        start = time.perf_counter()
        try:
            return await read(*args)
        finally:
            took.append(time.perf_counter() - start)

    async def save(count: int, links: int) -> list[str]:
        said.clear()
        await _batch(app, *[Write("create", app.claim, data={"title": "C", "parties": [
            _one(gone), *(_one(str(uuid.uuid4())) for _ in range(links - 1))]})
            for _ in range(count)])
        return list(said)

    event.listen(Engine, "before_cursor_execute", note)
    try:
        plain = await save(2, 2)
        assert len([s for s in plain if "crm_deleted_records" in s]) == 1
        monkeypatch.setattr(objects_store, "_CORE_FOLLOW", objects_store.CoreFollow(
            objects_store._CORE_FOLLOW.targets, objects_store._CORE_FOLLOW.on, timed))
        big = await save(50, 500)
        assert len([s for s in big if "crm_deleted_records" in s]) == 1
        monkeypatch.setattr(get_settings(), "crm_merge_app_links_orgs", "")
        off = await save(2, 2)
        monkeypatch.setattr(objects_store, "_CORE_FOLLOW", None)
        assert off == await save(2, 2)
    finally:
        event.remove(Engine, "before_cursor_execute", note)
    print(f"the read for 50 records with 500 links took {took[0]:.3f} s")
    assert len(took) == 1 and took[0] < 30, "a hang guard, and the PR states the time"


async def test_r8_the_org_comes_from_the_session(apps, monkeypatch) -> None:
    """`_put` binds the org on the database session only. An org off the list stays off."""
    from acb_common.db import current_tenant

    o, app = apps.org_a, await _app(apps, apps.org_a, _name())
    kept, gone = _co(apps, o), _co(apps, o)
    await _merge(apps, o, "organizations", kept, gone)
    assert not current_tenant()
    assert _data(apps, await _put(app, customer=_one(gone)))["customer"] == _one(kept)
    monkeypatch.setattr(get_settings(), "crm_merge_app_links_orgs", str(apps.org_b))
    assert _data(apps, await _put(app, customer=_one(gone)))["customer"] == _one(gone)


@pytest.mark.parametrize("save_first", [True, False])
@pytest.mark.parametrize("act", ["merge", "undo"])
async def test_r8_a_save_beside_a_merge_or_an_undo_makes_no_deadlock(
    apps, monkeypatch, act, save_first) -> None:
    """Mutation: `_merged_into`, which locks the bin row, as the read of the save."""
    o, app = apps.org_a, await _app(apps, apps.org_a, _name())
    kept, gone = _co(apps, o), _co(apps, o)
    rid, other = await _put(app, customer=_one(gone)), await _put(app)
    done = await _merge(apps, o, "organizations", kept, gone) if act == "undo" else None
    monkeypatch.setattr(objects_store, "ORG_LOCK_WAIT_MS", 20_000)
    held, move = asyncio.Event(), objects_store.move_core_links

    async def moved(*args: Any, **more: Any) -> Any:
        got = await move(*args, **more)
        held.set()
        await blocked()
        return got

    async def blocked() -> None:
        """Wait until the other act waits for a lock, so the two really meet."""
        for _ in range(200):
            await asyncio.sleep(0.05)
            if _run(apps, "SELECT 1 FROM pg_stat_activity WHERE wait_event_type = 'Lock' "
                          "AND datname = current_database()"):
                return
        raise AssertionError("the two acts never met")

    async def change() -> None:
        if done is None:
            await _merge(apps, o, "organizations", kept, gone)
        else:
            r = await _undo(apps, o, done["change_id"])
            assert r.status_code == 200, r.text

    async def hold() -> None:
        """A save that keeps the org lock while the merge or the Undo runs into it."""
        async with tenant_engine_scope(_app_dsn(apps)), tenant_session(o) as db:
            await objects_store.update_record(db, ANA, app.claim, rid, {"title": "1"},
                                              package_id=app.pkg, viewer=_VIEWER)
            held.set()
            await blocked()
            await objects_store.update_record(db, ANA, app.claim, other, {"customer": _one(gone)},
                                              package_id=app.pkg, viewer=_VIEWER)

    async def after() -> None:
        await held.wait()
        await _set(app, other, customer=_one(gone))

    async def later() -> None:
        await held.wait()
        await change()

    if not save_first:
        monkeypatch.setattr(objects_store, "move_core_links", moved)
    await asyncio.wait_for(asyncio.gather(hold(), later()) if save_first
                           else asyncio.gather(change(), after()), 60)
    ends = {_data(apps, r)["customer"]["id"] for r in (rid, other)}
    if act == "merge":
        # Both saves are before or after the merge, and no claim names the record that is gone.
        assert ends == {kept}
    else:
        assert _data(apps, rid)["customer"] == _one(gone) and ends <= {kept, gone}


async def test_r8_a_sensitive_field_a_writer_and_a_new_append_only(apps) -> None:
    o = apps.org_a
    app = await _app(apps, o, _name(), objects=[
        {"name": n, "fields": [
            {"key": "title", "type": "text"},
            {"key": "customer", "type": "relation", "to": "crm.company"}]}
        for n in ("claim", "entry", "late")])
    _run(apps, "UPDATE studio_objects SET writer = 'test_poster' WHERE id = CAST(:b AS uuid)",
         b=app.entry)
    _run(apps, "UPDATE studio_object_fields SET spec = spec || "
               "'{\"sensitivity\": \"personal\"}'::jsonb WHERE object_id = CAST(:b AS uuid) "
               "AND key = 'customer'", b=app.claim)
    kept, gone = _co(apps, o), _co(apps, o)

    async def three() -> list[str]:
        [entry] = await _batch(app, Write("create", app.entry, data={"customer": _one(gone)}),
                               module="test_poster")
        return [await _put(app, customer=_one(gone)), entry.id,
                await _put(app, "late", customer=_one(gone))]

    was = await three()
    done = await _merge(apps, o, "organizations", kept, gone)
    new = await three()
    assert {_data(apps, r)["customer"]["id"] for r in (*was, *new)} == {kept}
    _run(apps, "UPDATE studio_objects SET append_only = true WHERE id = CAST(:b AS uuid)",
         b=app.late)
    assert (await _undo(apps, o, done["change_id"])).status_code == 200
    assert [_data(apps, r)["customer"]["id"] for r in was] == [gone, gone, kept]
    [[said]] = _run(apps, "SELECT summary FROM crm_change_log WHERE organization_id = "
                          "CAST(:o AS uuid) AND undoes_id IS NOT NULL", o=o)
    assert "2 rows went back" in said and "1 stayed because they changed since" in said
    assert {_data(apps, r)["customer"]["id"] for r in new} == {kept}


async def test_r8_a_statement_that_postgres_stops_gives_the_refusal(apps, monkeypatch) -> None:
    """A real cancel (57014), not a limit of zero. Mutation: no time limit in Postgres."""
    o = apps.org_a
    kept, gone = _co(apps, o), _co(apps, o)
    monkeypatch.setattr(objects_store, "CORE_LINK_BUDGET_S", 0.3)
    monkeypatch.setattr(objects_store, "_count_core_links_sql",
                        lambda target: "SELECT 0, 0 FROM pg_sleep(20) WHERE :hex <> ''")
    start = time.perf_counter()
    shown = await _compare(apps, o, "organizations", kept, gone)
    assert "Try again in a few minutes" in shown["refusal"] and time.perf_counter() - start < 10


async def test_r8_a_slow_read_refuses_the_save(apps, monkeypatch) -> None:
    """The refusal names the write that asked. Mutations: no `_time_limit` around the read;
    no `batch.index`."""
    from sqlalchemy import text as sql

    async def slow(db: Any, org: str, asked: Any) -> dict[Any, Any]:
        await db.execute(sql("SELECT pg_sleep(20)"), {})
        return {}

    app = await _app(apps, apps.org_a, _name())
    # The records are locked in the order of their ids, so the last lock is of the first write.
    last, first = sorted([await _put(app), await _put(app)])
    monkeypatch.setattr(objects_store.studio_query, "TIMEOUT_MS", 400)
    monkeypatch.setattr(objects_store, "_CORE_FOLLOW", objects_store.CoreFollow(
        objects_store._CORE_FOLLOW.targets, objects_store._CORE_FOLLOW.on, slow))
    start = time.perf_counter()
    with pytest.raises(objects_store.BatchError) as caught:
        await _batch(app, Write("update", app.claim, first, {"title": "1"}),
                     Write("update", app.claim, last, {"customer": _one(str(uuid.uuid4()))}),
                     Write("update", app.claim, first, {"title": "2"}))
    assert time.perf_counter() - start < 10 and caught.value.index == 1
    assert _data(apps, first) == {"title": "C"}


async def test_r8_the_read_does_not_walk_a_large_bin(apps) -> None:
    """The order of the read must not let Postgres walk the index of the newest rows, or each
    id that is not there reads the whole bin. A sort is made costly here, so a plan that can
    use that index takes it. The statistics are fresh, as autovacuum keeps them. The old ids
    (BRAIN-12b) go by their key too. Mutation: the order and a LIMIT inside the bin half."""
    from gateway.routes.crm import recycle

    o = apps.org_a
    _run(apps, "INSERT INTO crm_deleted_records (organization_id, entity, record_id, title, "
               "deleted_by, record, merged) SELECT CAST(:o AS uuid), 'organizations', "
               "gen_random_uuid(), 'x', 'x', '{}'::jsonb, jsonb_build_object('kept', "
               "gen_random_uuid()) FROM generate_series(1, 2000)", o=o)
    _run(apps, "INSERT INTO crm_merged_ids (organization_id, entity, gone_id, kept_id, merged_at) "
               "SELECT CAST(:o AS uuid), 'organizations', gen_random_uuid(), gen_random_uuid(), "
               "now() FROM generate_series(1, 2000)", o=o)
    for table in ("crm_deleted_records", "crm_merged_ids"):
        _run(apps, f"ANALYZE {table}")
    ask = [("organizations", str(uuid.uuid4())) for _ in range(50)]
    try:
        async with tenant_engine_scope(_app_dsn(apps)), tenant_session(o) as db:
            assert await recycle.kept_records(db, o, ask) == {}
            await db.execute(text("SET LOCAL enable_sort = off"))
            plan = "\n".join(r for r, in await db.execute(
                text("EXPLAIN " + recycle._KEPT_SQL),
                {"org": o, "ask": json.dumps([{"entity": e, "id": i} for e, i in ask])}))
        assert "crm_deleted_records" in plan and "crm_deleted_records_newest" not in plan, plan
        assert "crm_merged_ids_pkey" in plan and "Seq Scan on crm_merged_ids" not in plan, plan
    finally:
        _run(apps, "DELETE FROM crm_deleted_records WHERE title = 'x'")
        _run(apps, "DELETE FROM crm_merged_ids WHERE organization_id = CAST(:o AS uuid)", o=o)


async def test_r8_a_record_with_no_room_keeps_its_link(apps) -> None:
    """The id of the other record has no dashes here, so the kept one needs 4 bytes more.
    Mutation: no test of the size in the move."""
    o, app = apps.org_a, await _app(apps, apps.org_a, _name())
    kept, gone = _co(apps, o), _co(apps, o)
    full, free = [await _put(app, customer=_one(gone.replace("-", ""))) for _ in range(2)]
    _run(apps, "UPDATE studio_records SET data = data || jsonb_build_object('title', "
               "repeat('x', 65536 + 1 - octet_length(data::text))) "
               "WHERE id = CAST(:r AS uuid)", r=full)
    was = _data(apps, full)
    done = await _merge(apps, o, "organizations", kept, gone)
    assert done["moved"] == 1 and _data(apps, full) == was
    assert _data(apps, free)["customer"] == _one(kept)


def test_the_crm_routes_register_the_read() -> None:
    """In a new process, so no other test registered it. Mutation: no `set_core_follow`."""
    import subprocess
    import sys

    code = ("from gateway.studio import objects_store as s; assert s._CORE_FOLLOW is None; "
            "import gateway.routes.crm; assert s._CORE_FOLLOW.targets == "
            "{'crm.lead', 'crm.contact', 'crm.company'}")
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=300)
    assert done.returncode == 0, done.stderr[-2000:]


# ── BRAIN-12b: the name of the record that stayed ───────────────────────────

_READS = [{"id": "peek", "uses": "object:ledger.get"}, {"id": "find", "uses": "object:ledger.list"}]


def _reader(org: str, *perms: str) -> Any:
    from tests.unit.test_studio_core_names_r8 import CRM, _member

    return _member(ANA, org, *(perms or CRM))


async def _names(app: Any, rid: str | None = None, user: Any = None, **body: Any) -> dict[str, Any]:
    """The names of a get of *rid*, or of a list with *body*, through the real door."""
    from tests.unit.test_studio_core_names_r8 import _door

    async with tenant_engine_scope(_app_dsn(app.p)):
        status, answer = await _door(user or _reader(app.org), app.pkg, "peek" if rid else "find",
                                     {"id": rid} if rid else body)
    assert status == 200, answer
    return dict(answer.get("names") or {})


@pytest.fixture
def named(apps, monkeypatch):
    monkeypatch.setattr(get_settings(), "studio_core_names_orgs", "*", raising=False)
    monkeypatch.setattr(get_settings(), "studio_record_sums_orgs", "*", raising=False)
    return apps


@pytest.mark.parametrize("slug", ["leads", "contacts", "organizations"])
async def test_r8_an_old_link_shows_the_name_of_the_kept_record(named, slug) -> None:
    """A get, a list and the groups of a sum. The record and its history stay as they were,
    and the Undo gives the own name back. Mutation: no `_kept_hits`."""
    o, app = named.org_a, await _app(named, named.org_a, _name(), actions=_READS)
    title = {"leads": "lead_name", "contacts": "last_name", "organizations": "name"}[slug]
    kept, gone = (_make(named, o, TABLE[slug], **{title: n}) for n in ("Stays", "Goes"))
    # The helper gives each contact this first name.
    first = "Ravi " if slug == "contacts" else ""
    key = FIELD[slug]
    rid = await _put(app, "ledger", **{key: _one(gone)})
    was, history = _data(named, rid), _history(named, rid)
    assert await _names(app, rid) == {gone: f"{first}Goes"}
    done = await _merge(named, o, slug, kept, gone)
    bodies: list[dict[str, Any]] = [{}]
    if slug == "organizations":  # The one hot field, so the one that a sum can group by.
        bodies.append({"group_by": {"field": key}, "measures": [{"op": "count"}]})
    for names in (await _names(app, rid), *[await _names(app, **b) for b in bodies]):
        assert names == {gone: f"{first}Stays"}
    assert _data(named, rid) == was and _history(named, rid) == history
    assert (await _undo(named, o, done["change_id"])).status_code == 200
    assert await _names(app, rid) == {gone: f"{first}Goes"}


async def test_r8_a_chain_an_old_merge_and_two_links_give_the_name(named) -> None:
    """A to B to C, and D to C. The names stay after the bin forgot the merges, and an old
    merge has no Undo. An erase of the merge leaves no name. Mutations: one hit for each kept
    record; no read of `crm_merged_ids`; `_FRESH` in the read."""
    o, app = named.org_a, await _app(named, named.org_a, _name(), actions=_READS)
    a, b, c, d, e = (_co(named, o, n) for n in ("A", "B", "C", "D", "E"))
    rid = await _put(app, "ledger", customer=_one(a), payer=_one(d), is_primary=_one(e),
                     parties=[_one(b), _one(c)])
    await _merge(named, o, "organizations", b, a)
    await _merge(named, o, "organizations", c, b)
    last = await _merge(named, o, "organizations", c, d)
    await _merge(named, o, "organizations", c, e)
    want = dict.fromkeys((a, b, c, d, e), "C")
    assert await _names(app, rid) == want
    [[entry]] = _run(named, "SELECT id FROM crm_deleted_records WHERE record_id = "
                            "CAST(:i AS uuid)", i=e)
    r = await _call(named, _admin(o), "DELETE", f"/crm/recycle/{entry}")
    assert r.status_code == 204, r.text
    want[e] = None
    assert await _names(app, rid) == want
    _run(named, "UPDATE crm_deleted_records SET deleted_at = now() - interval '31 days' "
                "WHERE organization_id = CAST(:o AS uuid)", o=o)
    assert await _names(app, rid) == want
    await _clean(named, o)
    assert _bin(named, o) == 0 and await _names(app, rid) == want
    # The kept record waits in the bin: no name. It comes back: the name does too.
    r = await _call(named, _admin(o), "DELETE", f"/crm/organizations/{c}")
    assert r.status_code == 200, r.text
    await _clean(named, o)
    assert await _names(app, rid) == dict.fromkeys(want)
    r = await _call(named, _admin(o), "POST", f"/crm/recycle/{r.json()['recycle_id']}/restore")
    assert r.status_code == 200, r.text
    assert await _names(app, rid) == want
    assert (await _undo(named, o, last["change_id"])).status_code == 409


async def test_r8_who_may_not_open_the_kept_record_gets_no_name(named, monkeypatch) -> None:
    """The answer is that of a missing id, and a caller that the CRM refuses runs no read of
    the bin. The access rule of the CRM decides at the second read too. Mutations: the read of
    the name with no user rights; no `reaches`."""
    import dataclasses

    from acb_auth.roles import AgentScope, SandboxScope
    from sqlalchemy.engine import Engine

    o, app = named.org_a, await _app(named, named.org_a, _name(), actions=_READS)
    kept, gone, missing = _co(named, o), _co(named, o), str(uuid.uuid4())
    rid = await _put(app, "ledger", customer=_one(gone), payer=_one(missing))
    await _merge(named, o, "organizations", kept, gone)
    assert await _names(app, rid) == {gone: "Acme", missing: None}
    said: list[str] = []

    def note(conn: Any, cursor: Any, sql: str, *_: Any) -> None:
        said.append(sql)

    full = _reader(o)
    refused = (_reader(o, "feature:studio"),
               dataclasses.replace(full, sandbox=SandboxScope(run_id="r", thread_id="t", phase="run")),
               dataclasses.replace(full, agent=AgentScope(connection_id="c1",
                                                          scopes=("projects:read",))))
    event.listen(Engine, "before_cursor_execute", note)
    try:
        for user in refused:
            assert await _names(app, rid, user) == {gone: None, missing: None}
        assert not [s for s in said if "crm_deleted_records" in s]
    finally:
        event.remove(Engine, "before_cursor_execute", note)
    # A merge of another organization gives nothing, from its bin and from its old ids.
    b = named.org_b
    theirs, taken = _co(named, b, "Theirs"), _co(named, b)
    await _merge(named, b, "organizations", theirs, taken)
    other = await _put(app, "ledger", customer=_one(taken))
    assert await _names(app, other) == {taken: None}
    _run(named, "UPDATE crm_deleted_records SET deleted_at = now() - interval '31 days' "
                "WHERE record_id = CAST(:i AS uuid)", i=taken)
    await _clean(named, b)
    assert _run(named, "SELECT 1 FROM crm_merged_ids WHERE gone_id = CAST(:i AS uuid)", i=taken)
    assert await _names(app, other) == {taken: None}
    _run(named, "UPDATE crm_settings SET access = 'groups', access_groups = ARRAY['group:sales'] "
                "WHERE organization_id = CAST(:o AS uuid)", o=o)
    assert await _names(app, rid, _reader(o, "feature:crm")) == {gone: None, missing: None}


async def test_r8_off_the_flag_the_door_runs_the_reads_of_before(named, monkeypatch) -> None:
    """Off the list, with another org on it, the door runs the same statements and opens the
    same sessions. On it, no read runs beside a held connection. Mutation: the test of the org
    after the session opens."""
    from acb_common.db import get_engine
    from gateway.retrieval import sources
    from gateway.routes.studio import invoke
    from sqlalchemy.engine import Engine

    o, app = named.org_a, await _app(named, named.org_a, _name(), actions=_READS)
    kept, gone = _co(named, o), _co(named, o)
    rid = await _put(app, "ledger", customer=_one(gone))
    await _merge(named, o, "organizations", kept, gone)
    said: list[str] = []
    held: list[int] = []

    def note(conn: Any, cursor: Any, sql: str, *_: Any) -> None:
        said.append(sql)

    async def run() -> tuple[dict[str, Any], list[str]]:
        said.clear()
        return await _names(app, rid), list(said)

    real, read = sources.Source.open_refs, objects_store.kept_core_records

    async def spy(self: Any, user: Any, refs: list[str]) -> Any:
        held.append(get_engine().pool.checkedout())
        return await real(self, user, refs)

    async def spy_read(*args: Any) -> Any:
        held.append(get_engine().pool.checkedout())
        return await read(*args)

    event.listen(Engine, "before_cursor_execute", note)
    try:
        monkeypatch.setattr(get_settings(), "crm_merge_app_links_orgs", str(named.org_b))
        off = await run()
        with monkeypatch.context() as m:
            async def none(*_: Any) -> list[Any]:
                return []

            m.setattr(invoke, "_kept_hits", none)
            assert off == await run() and off[0] == {gone: None}
        monkeypatch.setattr(get_settings(), "crm_merge_app_links_orgs", "*")
        monkeypatch.setattr(sources.Source, "open_refs", spy)
        monkeypatch.setattr(objects_store, "kept_core_records", spy_read)
        on = await run()
    finally:
        event.remove(Engine, "before_cursor_execute", note)
    assert on[0] == {gone: "Acme"} and len(on[1]) > len(off[1])
    # The second read counts its own session.
    assert held == [0, 1, 0]


@pytest.mark.parametrize("fault", ["slow", "error"])
@pytest.mark.parametrize("read", ["bin", "name"])
async def test_r8_a_fault_of_a_later_read_keeps_the_first_names(named, monkeypatch, read, fault) -> None:
    """Mutations: a timeout of the later read gives None for the page; no catch."""
    from gateway.routes.crm import records
    from gateway.routes.studio import invoke

    o, app = named.org_a, await _app(named, named.org_a, _name(), actions=_READS)
    kept, gone, other = _co(named, o), _co(named, o), _co(named, o, "Other")
    rid = await _put(app, "ledger", customer=_one(gone), payer=_one(other))
    await _merge(named, o, "organizations", kept, gone)
    names = objects_store.kept_core_records if read == "bin" else records.open_records
    calls: list[int] = []

    async def bad(*args: Any, **kw: Any) -> Any:
        calls.append(1)
        if read == "name" and len(calls) == 1:
            return await names(*args, **kw)
        if fault == "slow":
            await asyncio.sleep(60)
        async with tenant_session(o) as db:
            await db.execute(text("SELECT 1 / 0"))

    if fault == "slow":
        monkeypatch.setattr(invoke, "RELATION_NAMES_BUDGET_S", 3.0)
    if read == "bin":
        monkeypatch.setattr(objects_store, "kept_core_records", bad)
    else:
        monkeypatch.setattr(records, "open_records", bad)
    assert await _names(app, rid) == {gone: None, other: "Other"}
    assert len(calls) == (1 if read == "bin" else 2)


async def test_r8_a_slow_later_read_leaves_time_for_the_other_sources(named, monkeypatch) -> None:
    """The kept read gets at most half of the time that is left. Mutation: all of it."""
    from gateway.routes.studio import invoke

    given: list[float] = []

    async def note(source: Any, user: Any, refs: Any, hits: Any, end: float) -> list[Any]:
        given.append(end - time.monotonic())
        return []

    class Source:
        async def open_refs(self, user: Any, refs: list[str]) -> list[Any]:
            return []

    monkeypatch.setattr(invoke, "_kept_hits", note)
    assert await invoke._core_read(Source(), None, ["company:x"], 1000.0, key="crm") == []
    assert await invoke._core_read(Source(), None, ["task:x"], 1000.0, key="tasks") == []
    assert len(given) == 1 and given[0] <= 500.0


@pytest.mark.parametrize("fault", ["statement", "cancel"])
async def test_r8_a_wrong_statement_and_a_cancel_are_not_swallowed(named, monkeypatch, fault) -> None:
    """Mutations: no `raise` of a ProgrammingError; no `_stop_if_cancelled`."""
    from gateway.routes.studio import invoke
    from sqlalchemy.exc import OperationalError, ProgrammingError

    class Source:
        def reaches(self, user: Any) -> bool:
            return True

        async def open_refs(self, user: Any, refs: list[str]) -> list[Any]:
            return []

    async def bad(*_: Any) -> Any:
        if fault == "statement":
            raise ProgrammingError("x", {}, Exception())
        # The driver takes the cancel and gives a database error in its place.
        asyncio.current_task().cancel()
        try:
            await asyncio.sleep(0)
        except asyncio.CancelledError:
            raise OperationalError("x", {}, Exception()) from None

    monkeypatch.setattr(invoke, "_tenant_session", lambda org: contextlib.nullcontext())
    monkeypatch.setattr(objects_store, "kept_core_records", bad)
    want = ProgrammingError if fault == "statement" else asyncio.CancelledError

    with pytest.raises(want):
        await asyncio.create_task(invoke._core_read(
            Source(), _reader(named.org_a), [f"company:{uuid.uuid4()}"], 60.0, key="crm"))
