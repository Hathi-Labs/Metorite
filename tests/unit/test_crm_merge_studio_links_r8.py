"""BRAIN-12a (task 6846): a merge of two CRM records takes the links of the Studio
apps with it, and its Undo gives them back, on a real database (R8).

Spec: ``project-docs/specs/ai_studio_rows/BRAIN-12.md``. The CRM half is
``test_crm_merge_r8.py``. The databases come from ``scripts/dev_db.sh --export``.
Without them each test here SKIPS, and a skip is not a pass.
"""

from __future__ import annotations

import asyncio
import itertools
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
from tests.unit.test_crm_recycle_r8 import _bin, _make, _run, ns  # noqa: F401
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


async def _app(p: Any, org: str, name: str) -> SimpleNamespace:
    """A live app of Ana with ``claim`` and the append-only ``ledger``."""
    manifest = {"studio": 1, "id": name, "name": "Claims", "purpose": "Track the claims.",
                "objects": _objects()}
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
