"""BRAIN-10a (task 6771): the vectors of the Studio records, on a real database (R8).

Spec: ``project-docs/specs/ai_studio_rows/BRAIN-10.md``, "Done when" 10a. Code:
``gateway/studio/objects_store.py`` (``set_field_level`` and ``write_record_vector``). The
hermetic half is ``test_studio_record_vectors.py``. Two organizations on a promoted scratch
database, as the app role with no BYPASSRLS, so FORCE RLS binds each statement. The gate is
``TENANT_LADDER_DATABASE_URL``. Without it every test here SKIPS, and a skip is not a pass.

A test that waits for a lock reads ``pg_blocking_pids`` and never sleeps for a fixed time.
"""
from __future__ import annotations

import asyncio
import hashlib
import os
import uuid
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_auth.offboard import purge_tenant_organization
from acb_common import get_settings
from acb_common.db import tenant_session
from acb_common.studio_access import Viewer
from gateway.routes.operator import ORG_LOCK_SQL
from gateway.studio import objects_store as store
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from tests.unit._tenant_ladder import _exec_file
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_studio_data_backup_r8 import _export
from tests.unit.test_studio_data_backup_r8 import world as _backup_world  # noqa: F401
from tests.unit.test_studio_data_import_r8 import (  # noqa: F401
    _draft,
    _import,
    _level,
    _object,
    world,
)
from tests.unit.test_studio_data_migrate_r8 import _ok, _publish, connection  # noqa: F401
from tests.unit.test_studio_data_restore_r8 import _restore
from tests.unit.test_studio_file_upload_r8 import OWEN, _admin
from tests.unit.test_studio_file_upload_r8 import _run as _world_run
from tests.unit.test_studio_file_upload_r8 import world as _upload_world  # noqa: F401
from tests.unit.test_studio_row_rules_r8 import _PACKAGE_INSERT, _PACKAGE_MANIFEST, _run

pytestmark = [
    _DB_GATE,
    pytest.mark.skipif(
        not (os.environ.get("_ACB_TENANT_LADDER_URL_AT_LAUNCH")
             or os.environ.get("TENANT_LADDER_DATABASE_URL")),
        reason="TENANT_LADDER_DATABASE_URL unset: a skip here is not a pass."),
]

#: The migration of the table, found by content (R1).
_MIGRATION = next(
    p for p in sorted((Path(__file__).resolve().parents[2] / "infra/postgres").glob("[0-9]*.sql"))
    if "CREATE TABLE IF NOT EXISTS studio_record_vectors" in p.read_text(encoding="utf-8"))
MEANING = "STUDIO_SEARCH_MEANING_ORGS"
SENSITIVITY = "STUDIO_FIELD_SENSITIVITY_ORGS"
TAG = uuid.uuid4().hex[:8]
OWNER = f"owner.{TAG}@brain10a.test"
VIEWER = Viewer(OWNER, surface="app")
VEC = [0.5] * store.VECTOR_DIMS
TEXTS = {"title": "The pump leaks", "body": "Close the valve first"}
LOUD = {"name": "loud", "kind": "formula", "target": "loud",
        "expr": {"fn": "upper", "args": [{"ref": "body"}]}}


def _md5(value: str) -> str:
    return hashlib.md5(value.encode()).hexdigest()


def _note(search: Any = None, **levels: str) -> dict[str, Any]:
    """The object ``note``: two texts, and ``loud``, a formula of ``body``."""
    fields = [{"key": k, "type": "text", **({"sensitivity": levels[k]} if k in levels else {})}
              for k in ("title", "body", "loud")]
    return {"name": "note", "fields": fields, "rules": [LOUD],
            **({} if search is None else {"search": {"fields": search, "semantic": True}})}


@pytest.fixture()
def w(promoted, monkeypatch):  # noqa: F811
    """One published app in each org, and one record with a vector of each field. The flag of the
    search by meaning is OFF, so each delete of this file runs with the flag off."""
    p, made = promoted, {}

    def flag(name: str, value: str) -> None:
        monkeypatch.setenv(name, value)
        get_settings.cache_clear()

    for name, value in ((SENSITIVITY, "*"), ("STUDIO_ORGS", "*"), ("STUDIO_SEARCH_ORGS", "*"),
                        (MEANING, "")):
        flag(name, value)
    with p.admin_engine.begin() as c:
        for org in (p.org_a, p.org_b):
            made[org] = str(c.execute(text(_PACKAGE_INSERT), {
                "s": f"brain10a-{TAG}-{uuid.uuid4().hex[:8]}", "oe": OWNER, "org": org,
                "manifest": _PACKAGE_MANIFEST}).scalar_one())
    out = SimpleNamespace(p=p, a=p.org_a, b=p.org_b, pkg=made, flag=flag, oid={}, rid={})

    async def both() -> None:
        for org in (out.a, out.b):
            await _seed(out, org)

    _run(p, both)
    yield out
    get_settings.cache_clear()
    with p.admin_engine.begin() as c:
        ids = {"ids": list(made.values())}
        c.execute(text("DELETE FROM studio_objects WHERE package_id = ANY(CAST(:ids AS uuid[]))"), ids)
        c.execute(text("DELETE FROM apps WHERE id = ANY(CAST(:ids AS uuid[]))"), ids)


async def _seed(w: Any, org: str) -> None:
    async with tenant_session(org) as db:
        await store.sync_objects(db, OWNER, package_id=w.pkg[org], objects=[_note()])
        obj = await store.get_object_by_name(db, "note", package_id=w.pkg[org])
        rec = await store.create_record(db, OWNER, obj.id, TEXTS, package_id=w.pkg[org],
                                        viewer=VIEWER)
        w.oid[org], w.rid[org] = obj.id, rec.id
    for key in ("title", "body", "loud"):
        assert await _write(w, key, org=org) is True, key


def _text_of(key: str) -> str:
    return TEXTS["body"].upper() if key == "loud" else TEXTS.get(key, "")


async def _put(db: Any, w: Any, key: str, *, org: Any = None, **more: Any) -> bool:
    org = org or w.a
    return await store.write_record_vector(db, **{
        "object_id": w.oid[org], "record_id": w.rid[org], "key": key,
        "content_md5": _md5(_text_of(key)), "embedding": VEC, **more})


async def _write(w: Any, key: str, *, org: Any = None, session: Any = None, **more: Any) -> bool:
    async with tenant_session(session or org or w.a) as db:
        return await _put(db, w, key, org=org, **more)


async def _sync(w: Any, *objects: dict[str, Any], org: Any = None) -> Any:
    async with tenant_session(org or w.a) as db:
        return await store.sync_objects(db, OWNER, package_id=w.pkg[org or w.a], objects=objects)


def _keys(w: Any, org: Any = None) -> list[str]:
    """The fields that have a vector, read as the owner of the database."""
    with w.p.admin_engine.connect() as c:
        return list(c.execute(text(
            "SELECT field_key FROM studio_record_vectors WHERE object_id = CAST(:o AS uuid) "
            "ORDER BY field_key"), {"o": w.oid[org or w.a]}).scalars())


ALL = ["body", "loud", "title"]


def test_r8_a_raise_deletes_the_vectors_of_that_field_only(w) -> None:
    """Done when 2. Mutation: drop the ``_DROP_VECTORS_SQL`` statement of ``set_field_level`` -> red.
    Mutation: drop its ``field_key`` test -> red."""
    assert _keys(w) == _keys(w, w.b) == ALL
    done = _run(w.p, lambda: _sync(w, _note(title="personal")))
    assert done.levels_set == (("note", "title", "personal"),)
    assert _keys(w) == ["body", "loud"]
    assert _keys(w, w.b) == ALL
    # A publish that changes no level deletes nothing.
    _run(w.p, lambda: _sync(w, _note()))
    assert _keys(w) == ["body", "loud"]


def test_r8_a_formula_target_that_takes_a_level_loses_its_vectors(w) -> None:
    """Done when 2. No one declares a level of ``loud``. Mutation: drop the delete of
    ``set_field_level`` -> red."""
    done = _run(w.p, lambda: _sync(w, _note(body="restricted")
                                   | {"access": [{"role": "hr", "read": "all"}]}))
    assert ("note", "loud", "restricted") in done.levels_set
    assert _keys(w) == ["title"]


def test_r8_a_lookup_target_in_another_object_loses_its_vectors(w) -> None:
    """The level comes from another object of the package. Mutation: drop the delete -> red."""
    look = {"name": "who", "kind": "lookup", "target": "who", "source": "note", "field": "title",
            "match": [{"field": "body", "ref": "code"}]}
    source = _note()
    source["fields"][1]["hot"] = True
    job = {"name": "job", "rules": [look],
           "fields": [{"key": "code", "type": "text"}, {"key": "who", "type": "text"}]}

    async def go() -> None:
        await _sync(w, source, job)
        async with tenant_session(w.a) as db:
            obj = await store.get_object_by_name(db, "job", package_id=w.pkg[w.a])
            rec = await store.create_record(db, OWNER, obj.id, {"code": TEXTS["body"]},
                                            package_id=w.pkg[w.a], viewer=VIEWER)
            assert rec.data["who"] == TEXTS["title"]
        w.oid["job"], w.rid["job"] = obj.id, rec.id
        assert await _write(w, "who", object_id=obj.id, record_id=rec.id,
                            content_md5=_md5(TEXTS["title"]))

    _run(w.p, go)
    assert _keys(w, "job") == ["who"]
    raised = _note(title="personal")
    raised["fields"][1]["hot"] = True
    done = _run(w.p, lambda: _sync(w, raised, job))
    assert ("job", "who", "personal") in done.levels_set
    assert _keys(w, "job") == [] and _keys(w) == ["body", "loud"]


def _forget(w: Any, key: str, org: Any = None) -> None:
    """Take the vector of a field out, so the next write inserts a row. With a row in place, the
    delete of a raise waits for the row of the write, and the lock of the field proves nothing.
    An update of a row also checks no foreign key, so no purge of the org can meet it."""
    with w.p.admin_engine.begin() as c:
        c.execute(text("DELETE FROM studio_record_vectors WHERE object_id = CAST(:o AS uuid) "
                       "AND field_key = :k"), {"o": w.oid[org or w.a], "k": key})


def test_r8_a_roll_up_target_that_takes_a_level_loses_its_vectors(w) -> None:
    """The level comes over a relation from another object, and in one org only. A2 refuses a number
    in ``search``, so a direct call writes this vector. Mutation: drop the delete of
    ``set_field_level`` -> red. Mutation: drop the ``ROLLUP`` kind of ``_taint`` -> red."""
    team = {"name": "team", "fields": [{"key": "cost", "type": "number"}], "rules": [
        {"name": "cost", "kind": "rollup", "target": "cost", "source": "pay", "via": "team",
         "agg": "sum", "field": "sum_of"}]}

    def pay(**level: str) -> dict[str, Any]:
        return {"name": "pay", "fields": [
            {"key": "sum_of", "type": "number", "hot": True, **level},
            {"key": "team", "type": "relation", "to": "team", "hot": True}]}

    async def go(org: Any) -> None:
        await _sync(w, _note(), team, pay(), org=org)
        async with tenant_session(org) as db:
            ids = {n: (await store.get_object_by_name(db, n, package_id=w.pkg[org])).id
                   for n in ("team", "pay")}
            made = await store.create_record(db, OWNER, ids["team"], {}, package_id=w.pkg[org],
                                             viewer=VIEWER)
            await store.create_record(db, OWNER, ids["pay"], {"sum_of": 5, "team": {"id": made.id}},
                                      package_id=w.pkg[org], viewer=VIEWER)
            now = (await db.execute(text("SELECT data ->> 'cost' FROM studio_records "
                                         "WHERE id = CAST(:r AS uuid)"), {"r": made.id})).scalar_one()
        assert float(now) == 5
        w.oid["team", org] = ids["team"]
        assert await _write(w, "cost", org=org, object_id=ids["team"], record_id=made.id,
                            content_md5=_md5(now))

    for org in (w.a, w.b):
        _run(w.p, lambda org=org: go(org))
    assert _keys(w, ("team", w.a)) == _keys(w, ("team", w.b)) == ["cost"]
    done = _run(w.p, lambda: _sync(w, _note(), team, pay(sensitivity="personal")))
    assert ("team", "cost", "personal") in done.levels_set
    assert _keys(w, ("team", w.a)) == [] and _keys(w) == ALL
    assert _keys(w, ("team", w.b)) == ["cost"]


async def _blocked(w: Any, task: asyncio.Task[Any]) -> bool:
    """True when a backend of this database waits for another one, False when *task* ends first."""
    async with asyncio.timeout(20):
        while not task.done():
            with w.p.admin_engine.connect() as c:
                if c.execute(text(
                        "SELECT count(*) FROM pg_stat_activity WHERE datname = current_database() "
                        "AND cardinality(pg_blocking_pids(pid)) > 0")).scalar_one():
                    return True
            await asyncio.sleep(0.01)
    return False


def test_r8_a_write_that_starts_before_a_raise_and_ends_after_it_leaves_no_row(w) -> None:
    """Done when 3, on two connections. The write holds the field row, so the raise waits, and its
    delete then sees the row. Mutation: drop ``FOR SHARE`` of ``_SHARE_NORMAL_FIELD_SQL`` -> red,
    because the raise ends first and the row lands after its delete. Mutation: put the delete of
    ``set_field_level`` before the update -> red."""
    _forget(w, "title")

    async def go() -> bool:
        async with tenant_session(w.a) as db:
            assert await _put(db, w, "title")
            raising = asyncio.create_task(_sync(w, _note(title="personal")))
            waited = await _blocked(w, raising)
        await raising
        return waited

    waited = _run(w.p, go)
    assert _keys(w) == ["body", "loud"]
    assert waited


def test_r8_a_write_that_starts_during_a_raise_writes_nothing(w) -> None:
    """Done when 3, the other order. The raise is open, so the write waits for it and then reads the
    new level. Mutation: drop ``FOR SHARE`` -> red, because the write reads the old level."""
    _forget(w, "title")

    async def go() -> tuple[bool, bool]:
        async with tenant_session(w.a) as db:
            await store.sync_objects(db, OWNER, package_id=w.pkg[w.a],
                                     objects=[_note(title="personal")])
            writing = asyncio.create_task(_write(w, "title"))
            waited = await _blocked(w, writing)
        return waited, await writing

    waited, wrote = _run(w.p, go)
    assert _keys(w) == ["body", "loud"]
    assert (waited, wrote) == (True, False)


def test_r8_a_write_waits_a_short_time_only_and_never_for_a_record(w, monkeypatch) -> None:
    """The lock order. A publish that stays open stops the write at the bound, and an open delete
    of the record does not make it wait. So no lock of this write closes a circle. Mutation: drop
    ``SKIP LOCKED`` -> red. Mutation: drop ``bounded_wait`` -> red at the timeout."""
    monkeypatch.setattr(store, "ORG_LOCK_WAIT_MS", 200)

    async def go() -> bool:
        async with asyncio.timeout(20):
            async with tenant_session(w.a) as db:
                await store.sync_objects(db, OWNER, package_id=w.pkg[w.a],
                                         objects=[_note(title="personal")])
                with pytest.raises(store.StoreBusy):
                    await _write(w, "title")
                await db.rollback()
            async with tenant_session(w.a) as db:
                assert await store.delete_record(db, OWNER, w.oid[w.a], w.rid[w.a],
                                                 package_id=w.pkg[w.a], viewer=VIEWER)
                return await asyncio.wait_for(_write(w, "title"), 5)

    assert _run(w.p, go) is False
    assert _keys(w) == []


def test_r8_a_purge_that_meets_a_write_ends_with_no_row(w) -> None:
    """The write has the record, so the purge waits and then takes the vector by the cascade.
    Mutation: drop ``ON DELETE CASCADE`` of the record key -> red."""
    async def purge() -> int:
        async with tenant_session(w.a) as db:
            await store.lock_org(db)
            return await store.purge_records(db, w.pkg[w.a])

    async def go() -> tuple[bool, int]:
        async with tenant_session(w.a) as db:
            assert await _put(db, w, "title")
            task = asyncio.create_task(purge())
            waited = await _blocked(w, task)
        return waited, await task

    assert _run(w.p, go) == (True, 1)
    assert _keys(w) == [] and _keys(w, w.b) == ALL


@pytest.fixture()
def gone(w) -> SimpleNamespace:
    """A throwaway org with the app of ``w``, and no vector of ``title``. The test deletes it."""
    slug, org = f"brain10a-gone-{uuid.uuid4().hex[:8]}", str(uuid.uuid4())
    with w.p.admin_engine.begin() as c:
        c.execute(text("INSERT INTO organization (id, slug, display_name) VALUES "
                       "(CAST(:o AS uuid), :s, :s)"), {"o": org, "s": slug})
        w.pkg[org] = str(c.execute(text(_PACKAGE_INSERT), {
            "s": slug, "oe": OWNER, "org": org, "manifest": _PACKAGE_MANIFEST}).scalar_one())
    _run(w.p, lambda: _seed(w, org))
    _forget(w, "title", org)
    assert _keys(w, org) == ["body", "loud"]
    return SimpleNamespace(org=org, slug=slug)


def _left(w: Any, org: str) -> list[int]:
    with w.p.admin_engine.connect() as c:
        return [c.execute(text(sql), {"o": org}).scalar_one() for sql in (
            "SELECT count(*) FROM organization WHERE id = CAST(:o AS uuid)",
            "SELECT count(*) FROM studio_record_vectors WHERE organization_id = CAST(:o AS uuid)")]


def test_r8_an_open_purge_of_the_org_and_a_write_do_not_deadlock(w, gone) -> None:
    """The real purge holds the org row, and then a write starts. The write waits for the org with
    no field in its hand, so the cascade goes on. Mutation: drop the ``_SHARE_ORG_SQL`` statement of
    ``write_record_vector`` -> red with 40P01, because the write holds the field and its insert
    waits for the org."""
    writes: list[asyncio.Task[bool]] = []

    async def start(db: Any, org: str) -> None:
        await db.execute(text(ORG_LOCK_SQL), {"org": org})
        writes.append(asyncio.create_task(_write(w, "title", org=org)))
        assert await _blocked(w, writes[0])

    async def go() -> tuple[Any, Any]:
        async with asyncio.timeout(30):
            receipt = await purge_tenant_organization(slug=gone.slug, before_delete=start)
            [wrote] = await asyncio.gather(*writes, return_exceptions=True)
        return receipt, wrote

    receipt, wrote = _run(w.p, go)
    assert receipt["deleted"]["organization"] == 1
    assert wrote is False or isinstance(wrote, store.StoreBusy), wrote
    assert _left(w, gone.org) == [0, 0] and _keys(w) == ALL


def test_r8_an_open_write_and_a_purge_of_the_org_do_not_deadlock(w, gone) -> None:
    """The write holds the field, and then the real purge starts. The purge waits for the org, and
    the write ends. Mutation: drop the ``_SHARE_ORG_SQL`` statement -> red with 40P01, because the
    purge takes the org and waits for the field, and the insert waits for the org."""
    class Slow:
        """The session of the write. The purge starts after the lock of the field."""

        def __init__(self, db: Any) -> None:
            self.db, self.purge = db, None

        async def execute(self, sql: Any, binds: Any = None) -> Any:
            got = await self.db.execute(sql, binds)
            if str(sql) == store._SHARE_NORMAL_FIELD_SQL:
                self.purge = asyncio.create_task(purge_tenant_organization(slug=gone.slug))
                assert await _blocked(w, self.purge)
            return got

    async def go() -> tuple[bool, Any]:
        async with asyncio.timeout(30):
            async with tenant_session(gone.org) as db:
                slow = Slow(db)
                wrote = await _put(slow, w, "title", org=gone.org)
            return wrote, await slow.purge

    wrote, receipt = _run(w.p, go)
    assert wrote is True and receipt["deleted"]["organization"] == 1
    assert _left(w, gone.org) == [0, 0] and _keys(w) == ALL


def test_r8_a_write_during_an_open_edit_leaves_the_md5_of_the_old_text(w) -> None:
    """True does not mean current. The edit is open, so the write reads the old text and answers True,
    and the edit then commits. Only the compare of the md5 shows it. Mutation: lock the record ``FOR
    SHARE`` in ``_PUT_VECTOR_SQL`` -> red, because the write then skips the record. Mutation: write
    the md5 of nothing, ``CAST(md5('') AS text)`` -> red."""
    _forget(w, "title")

    async def go() -> bool:
        async with tenant_session(w.a) as db:
            await store.update_record(db, OWNER, w.oid[w.a], w.rid[w.a], {"title": "New"},
                                      package_id=w.pkg[w.a], viewer=VIEWER)
            return await asyncio.wait_for(_write(w, "title"), 5)

    assert _run(w.p, go) is True
    with w.p.admin_engine.connect() as c:
        row = c.execute(text(
            "SELECT v.content_md5, r.data ->> 'title', "
            "v.content_md5 IS DISTINCT FROM md5(r.data ->> 'title') FROM studio_record_vectors v "
            "JOIN studio_records r ON r.id = v.record_id WHERE v.field_key = 'title' "
            "AND v.object_id = CAST(:o AS uuid)"), {"o": w.oid[w.a]}).one()
    assert tuple(row) == (_md5(TEXTS["title"]), "New", True)


def test_r8_a_write_needs_the_text_and_the_level_of_now(w) -> None:
    """Mutation: drop the md5 test of ``_PUT_VECTOR_SQL`` -> red. Mutation: test ``<> 'restricted'``
    in place of ``= 'normal'`` -> red."""
    async def edit() -> None:
        async with tenant_session(w.a) as db:
            await store.update_record(db, OWNER, w.oid[w.a], w.rid[w.a], {"title": "New"},
                                      package_id=w.pkg[w.a], viewer=VIEWER)

    def level(value: str) -> None:
        with w.p.admin_engine.begin() as c:
            c.execute(text("UPDATE studio_object_fields SET spec = jsonb_set(spec, '{sensitivity}', "
                           "to_jsonb(CAST(:v AS text))) WHERE object_id = CAST(:o AS uuid) "
                           "AND key = 'title'"), {"v": value, "o": w.oid[w.a]})

    async def writes() -> list[bool]:
        return [await _write(w, "title"), await _write(w, "title", content_md5=_md5("New")),
                await _write(w, "title", content_md5=_md5("New"), record_id=str(uuid.uuid4())),
                await _write(w, "title", content_md5=_md5("New"), object_id=str(uuid.uuid4()))]

    _run(w.p, edit)
    assert _run(w.p, writes) == [False, True, False, False]
    for value, wrote in (("normal", True), ("secret", False), ("personal", False)):
        level(value)
        assert _run(w.p, lambda: _write(w, "title", content_md5=_md5("New"))) is wrote, value


def test_r8_a_new_vector_replaces_the_row_and_its_failures(w) -> None:
    """Mutation: drop ``failures = 0`` of ``_PUT_VECTOR_SQL`` -> red."""
    with w.p.admin_engine.begin() as c:
        c.execute(text("UPDATE studio_record_vectors SET embedding = NULL, embedded_at = NULL, "
                       "failures = 3, failed_at = now() WHERE field_key = 'title'"))
    assert _run(w.p, lambda: _write(w, "title"))
    with w.p.admin_engine.connect() as c:
        [row] = c.execute(text(
            "SELECT organization_id::text, content_md5, failures, failed_at, embedded_at IS NOT NULL, "
            "vector_dims(embedding) FROM studio_record_vectors WHERE field_key = 'title' "
            "AND object_id = CAST(:o AS uuid)"), {"o": w.oid[w.a]}).all()
    assert tuple(row) == (str(w.a), _md5(TEXTS["title"]), 0, None, True, store.VECTOR_DIMS)


def test_r8_another_org_reads_and_writes_no_vector(w) -> None:
    """Done when 4. Mutation: drop FORCE RLS and the policy of the table, and the store statement
    still names the bound org, so the raw statements of this test turn red."""
    ids = {"o": w.oid[w.a], "r": w.rid[w.a], "org": str(w.a), "md5": _md5("x")}
    raw = "FROM studio_record_vectors WHERE object_id = CAST(:o AS uuid)"

    async def go() -> None:
        assert await _write(w, "title", session=w.b) is False
        async with tenant_session(w.b) as db:
            assert (await db.execute(text(f"SELECT count(*) {raw}"), ids)).scalar_one() == 0
            assert (await db.execute(text(f"DELETE {raw}"), ids)).rowcount == 0
            assert (await db.execute(text(
                "UPDATE studio_record_vectors SET failures = 9 WHERE object_id = CAST(:o AS uuid)"),
                ids)).rowcount == 0
        # B names org A in the row: the policy refuses. B names itself: the key to the record refuses.
        for org, code in ((str(w.a), "42501"), (str(w.b), "23503")):
            with pytest.raises(DBAPIError) as bad:
                async with tenant_session(w.b) as db:
                    await db.execute(text(
                        "INSERT INTO studio_record_vectors (organization_id, object_id, record_id, "
                        "field_key, content_md5) VALUES (CAST(:org AS uuid), CAST(:o AS uuid), "
                        "CAST(:r AS uuid), 'other', :md5)"), {**ids, "org": org})
            assert getattr(bad.value.orig, "sqlstate", None) == code

    _run(w.p, go)
    assert _keys(w) == ALL


def test_r8_the_table_holds_no_text_and_the_migration_runs_twice(w) -> None:
    """Mutation: add a text column to the migration -> red."""
    with w.p.admin_engine.connect() as c:
        _exec_file(c, str(_MIGRATION))
        c.commit()
        columns = {name: kind for name, kind in c.execute(text(
            "SELECT column_name, udt_name FROM information_schema.columns "
            "WHERE table_name = 'studio_record_vectors'"))}
        rls = c.execute(text("SELECT relrowsecurity, relforcerowsecurity FROM pg_class "
                             "WHERE oid = 'studio_record_vectors'::regclass")).one()
    assert columns == {
        "organization_id": "uuid", "object_id": "uuid", "record_id": "uuid", "field_key": "text",
        "content_md5": "text", "embedding": "vector", "embedded_at": "timestamptz",
        "failures": "int2", "failed_at": "timestamptz", "bits": "bit"}  # 885, computed from the vector
    assert tuple(rls) == (True, True)
    assert _keys(w) == ALL


def test_r8_a_publish_reads_the_flag_and_the_stored_level(w) -> None:
    """Done when 1, at the store. The manifest names no level, and the row has one. Mutation: drop
    ``search_problems`` of ``_plan_levels`` -> red. Mutation: drop its flag test -> red."""
    async def refused(entry: dict[str, Any], org: Any) -> list[tuple[str | None, Any]]:
        with pytest.raises(store.ObjectsOutOfSync) as bad:
            await _sync(w, entry, org=org)
        assert {p.kind for p in bad.value.problems} == {store.SENSITIVITY_REFUSED}
        return [(p.object, p.field) for p in bad.value.problems]

    assert _run(w.p, lambda: refused(_note(["title"]), w.a)) == [("note", None)]
    w.flag(MEANING, str(w.a))
    _run(w.p, lambda: _sync(w, _note(["title", "loud"])))
    assert _run(w.p, lambda: refused(_note(["title"]), w.b)) == [("note", None)]
    _run(w.p, lambda: _sync(w, _note(body="personal")))
    assert _run(w.p, lambda: refused(_note(["title", "loud", "body"]), w.a)) == [
        ("note", "loud"), ("note", "body")]


def _world_keys(w: Any) -> list[tuple[str, str]]:
    return [(str(r[0]), r[1]) for r in _admin(
        w, "SELECT record_id, field_key FROM studio_record_vectors "
           "WHERE object_id = CAST(:o AS uuid)", o=w.inv)]


async def _world_write(w: Any) -> bool:
    async with tenant_session(w.a) as db:
        rec = await store.get_record(db, w.inv, w.r1, package_id=w.pid, viewer=Viewer(OWEN))
        return await store.write_record_vector(
            db, object_id=w.inv, record_id=w.r1, key="title",
            content_md5=_md5(rec.data["title"]), embedding=VEC)


def test_r8_a_restore_that_keeps_a_higher_level_leaves_no_vector(world) -> None:  # noqa: F811
    """The restore inserts the field rows with no call of ``set_field_level``. It takes the records
    out first, so the cascade takes each vector. Mutation: drop ``ON DELETE CASCADE`` -> red."""
    async def go() -> list[Any]:
        bid = (await _export(world))["backup_id"]
        assert await _world_write(world)
        had = _world_keys(world)
        _level(world, "title", "personal")
        _ok(await _restore(world, bid))
        return had

    assert _world_run(world, go) == [(world.r1, "title")]
    assert _world_keys(world) == []
    assert [tuple(r) for r in _admin(
        world, "SELECT spec->>'sensitivity' FROM studio_object_fields WHERE key = 'title' "
               "AND object_id = CAST(:o AS uuid)", o=world.inv)] == [("personal",)]


def test_r8_a_migration_leaves_no_vector_of_the_old_shape(world) -> None:  # noqa: F811
    """A migration changes a field in place, also with no call of ``set_field_level``. It takes the
    records out first. Mutation: drop ``ON DELETE CASCADE`` -> red."""
    def long(doc: dict[str, Any]) -> None:
        _object(doc, "invoice")["fields"][0]["type"] = "longText"

    async def go() -> list[Any]:
        assert await _world_write(world)
        had = _world_keys(world)
        bid = (await _export(world))["backup_id"]
        _ok(await _publish(world, await _draft(world, long), bid))
        return had

    assert _world_run(world, go) == [(world.r1, "title")]
    assert _world_keys(world) == []
