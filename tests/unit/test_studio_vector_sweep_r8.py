"""BRAIN-10b (task 6772): the sweep of the vectors of the Studio records, on a real database (R8).

Spec: ``project-docs/specs/ai_studio_rows/BRAIN-10.md``, "Done when" 5 to 8 and "Three rules of the
review". Code: ``gateway/studio/record_vectors.py`` and its statements in ``objects_store.py``. The
hermetic half is ``test_studio_vector_sweep.py``. The apps are published by the real routes, in two
organizations, as the app role with no BYPASSRLS. The door of the vendor is a fake that keeps each
text, so no test calls a vendor. The gate is ``TENANT_LADDER_DATABASE_URL``. Without it every test
here SKIPS, and a skip is not a pass.
"""
from __future__ import annotations

import asyncio
import contextlib
import hashlib
import json
import os
import time
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

import structlog
from acb_common import get_settings, tenant_redis
from acb_common.db import tenant_session
from acb_common.studio_access import Viewer
from acb_common.tenant_redis import TenantRedis
from gateway.kb_index import embed as embed_door
from gateway.studio import objects_store as store
from gateway.studio import record_vectors as sweep

from tests.unit.test_crm_note_vectors_r8 import _member_of
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_studio_data_backup_r8 import _export
from tests.unit.test_studio_data_backup_r8 import world as _backup_world  # noqa: F401
from tests.unit.test_studio_data_import_r8 import _draft, _object, world  # noqa: F401
from tests.unit.test_studio_data_migrate_r8 import _ok, _publish, connection  # noqa: F401
from tests.unit.test_studio_data_restore_r8 import _restore
from tests.unit.test_studio_file_upload_r8 import (
    ANA,
    BEN,
    OWEN,
    TAG,
    ZED,
    _admin,
    _package,
    _record,
    _run,
)
from tests.unit.test_studio_file_upload_r8 import world as _upload_world  # noqa: F401

pytestmark = [
    _DB_GATE,
    pytest.mark.skipif(
        not (os.environ.get("_ACB_TENANT_LADDER_URL_AT_LAUNCH")
             or os.environ.get("TENANT_LADDER_DATABASE_URL")),
        reason="TENANT_LADDER_DATABASE_URL unset: a skip here is not a pass."),
]

FLAGS = ("studio_search_meaning_orgs", "studio_orgs", "studio_search_orgs",
         "studio_field_sensitivity_orgs")


def _md5(value: str) -> str:
    return hashlib.md5(value.encode()).hexdigest()


def _code(value: str) -> float:
    """The first number of the vector of a text, so a row shows which text it holds."""
    return 1 + int(_md5(value)[:4], 16) / 100_000


class Redis:
    """``SET`` with NX and EX, ``INCR`` and the script of ``delete_if``. *fail* breaks each one."""

    def __init__(self) -> None:
        self.store: dict[str, Any] = {}
        self.ttl: dict[str, int] = {}
        self.fail = False
        self.no_count = False

    def _check(self) -> None:
        if self.fail:
            raise ConnectionError("down")

    async def set(self, name: str, value: Any, *, nx: bool = False, ex: int | None = None) -> bool:
        self._check()
        if nx and name in self.store:
            return False
        self.store[name] = value
        if ex:
            self.ttl[name] = ex
        return True

    async def incr(self, name: str, amount: int = 1) -> int:
        self._check()
        if self.no_count:
            raise ConnectionError("down")
        self.store[name] = int(self.store.get(name, 0)) + amount
        return self.store[name]

    async def eval(self, _lua: str, _n: int, name: str, value: Any) -> int:
        self._check()
        return int(self.store.get(name) == value and self.store.pop(name) is not None)


class Door:
    """The door of the vendor. It keeps each text, the member, the org and the open sessions."""

    def __init__(self, sessions: dict[str, int]) -> None:
        self.calls: list[list[str]] = []
        self.who: list[tuple[str, str, str]] = []
        self.open: list[int] = []
        self.sessions = sessions
        self.down = False
        self.before: Any = None

    async def __call__(self, texts: list[str], *, org: str | None = None, **_: Any) -> list[Any]:
        ctx = structlog.contextvars.get_contextvars()
        self.calls.append(list(texts))
        self.who.append((str(org), str(ctx.get("user")), str(ctx.get("app"))))
        self.open.append(self.sessions["open"])
        if self.before is not None:
            await self.before(texts)
        # One bad text gives no vector for the whole request, as the real door does.
        if self.down or any("POISON" in t for t in texts):
            return [None] * len(texts)
        if any("NAN" in t for t in texts):
            return [[float("nan") if "NAN" in t else 1.0] * 1536 for t in texts]
        return [None if "ZERO" in t else [_code(t)] + [0.0] * 1535 for t in texts]

    @property
    def texts(self) -> list[str]:
        """Each text of a tenant that went out."""
        return [t for c in self.calls for t in c if t != sweep.PROBE]


class Log:
    def __init__(self) -> None:
        self.lines: list[tuple[str, dict[str, Any]]] = []

    def info(self, event: str, **kw: Any) -> None:
        self.lines.append((event, kw))

    warning = error = info


@pytest.fixture()
def s(world, monkeypatch):  # noqa: F811
    """The real app ``invoice`` of org A with two records, ``One`` and ``Two``. Its live version
    opts ``title`` in, and both orgs are on the four flags."""
    w, sessions, sql = world, {"open": 0}, []
    for name in FLAGS:
        monkeypatch.setattr(get_settings(), name, f"{w.a},{w.b}")
    for state in (sweep._off_since, sweep._stale_after, sweep._scan_after, sweep._turn,
                  sweep._outage_until, sweep._small_until, sweep._capped_on, sweep._sizes):
        monkeypatch.setattr(sweep, _name_of(state), {})
    door, redis, log, clock = Door(sessions), Redis(), Log(), SimpleNamespace(now=1000.0)
    monkeypatch.setattr(embed_door, "embed", door)
    monkeypatch.setattr(tenant_redis, "get_tenant_redis", lambda **_: TenantRedis(redis))
    monkeypatch.setattr(sweep, "_log", log)
    monkeypatch.setattr(sweep, "_clock", lambda: clock.now)

    @contextlib.asynccontextmanager
    async def session(org: str):
        async with tenant_session(org) as db:
            sessions["open"] += 1
            real = db.execute

            async def execute(statement: Any, *a: Any, **kw: Any) -> Any:
                sql.append((str(org), str(statement)))
                return await real(statement, *a, **kw)

            db.execute = execute
            try:
                yield db
            finally:
                sessions["open"] -= 1

    monkeypatch.setattr(sweep, "tenant_session", session)
    # The check of the payer reads the RLS-exempt identity tables, as production does.
    monkeypatch.setenv("IDENTITY_CUTOVER", "1")
    _member_of(w.p, OWEN, w.a)
    out = SimpleNamespace(w=w, door=door, redis=redis, log=log, clock=clock, sql=sql,
                          patch=monkeypatch)
    _run(w, lambda: _publish_with(w, _opt("title")))
    yield out
    _admin(w, "DELETE FROM org_membership m USING user_identity i WHERE m.user_id = i.id "
              "AND i.email = :e", e=OWEN)
    _admin(w, "DELETE FROM user_identity WHERE email = :e", e=OWEN)


def _name_of(state: Any) -> str:
    return next(k for k, v in vars(sweep).items() if v is state)


def _opt(*fields: str, name: str = "invoice", more: Any = None) -> Any:
    """A change of the manifest: *name* opts *fields* in, after *more* changed it."""
    def change(doc: dict[str, Any]) -> None:
        if more is not None:
            more(doc)
        obj = _object(doc, name)
        obj.pop("search", None)
        named = {n for n in (doc.get("shell") or {}).get("search", ()) if n != name}
        if fields:
            obj["search"] = {"fields": list(fields), "semantic": True}
            named.add(name)
        doc["shell"] = {**(doc.get("shell") or {}), "search": sorted(named)}
    return change


async def _publish_with(w: Any, change: Any, bid: str | None = None) -> None:
    _ok(await _publish(w, await _draft(w, change), bid))


async def _add(w: Any, _name: str = "invoice", **data: Any) -> str:
    async with tenant_session(w.a) as db:
        obj = await store.get_object_by_name(db, _name, package_id=w.pid)
        rec = await store.create_record(db, OWEN, obj.id, data, package_id=w.pid, viewer=Viewer(OWEN))
        return str(rec.id)


async def _clear(w: Any) -> None:
    """Take the two records out, because a new formula needs an object with none."""
    async with tenant_session(w.a) as db:
        for rid in (w.r1, w.r2):
            assert await store.delete_record(db, OWEN, w.inv, rid, package_id=w.pid, viewer=Viewer(OWEN))


async def _edit(w: Any, rid: str, **data: Any) -> None:
    async with tenant_session(w.a) as db:
        assert await store.update_record(db, OWEN, w.inv, rid, data, package_id=w.pid,
                                         viewer=Viewer(OWEN)) is not None


def _rows(w: Any) -> dict[tuple[str, str], tuple[Any, ...]]:
    """``(record, key)`` to the md5, the first number, the failures and whether the md5 is current."""
    return {(str(r[0]), r[1]): tuple(r[2:]) for r in _admin(
        w, "SELECT v.record_id, v.field_key, v.content_md5, "
           "CASE WHEN v.embedding IS NULL THEN NULL ELSE (v.embedding::real[])[1] END, v.failures, "
           "v.content_md5 = md5(r.data ->> v.field_key) FROM studio_record_vectors v "
           "JOIN studio_records r ON r.id = v.record_id WHERE v.organization_id = CAST(:o AS uuid)",
        o=w.a)}


def _sql(s: Any) -> list[str]:
    return [q for org, q in s.sql if org == str(s.w.a)]


def _tick(s: Any) -> Any:
    """A tick after the wait of a small request. :func:`_soon` is one inside that wait."""
    sweep._small_until.clear()
    return _soon(s)


def _soon(s: Any) -> Any:
    return _run(s.w, sweep.run_tick)


def _holds(s: Any, expected: dict[tuple[str, str], str]) -> None:
    """Each row of org A holds the vector of the text of now, and there is no other row."""
    rows = _rows(s.w)
    assert set(rows) == set(expected)
    for at, value in expected.items():
        md5, first, failures, current = rows[at]
        assert (md5, failures, current) == (_md5(value), 0, True), at
        assert first == pytest.approx(_code(value), abs=1e-5), at


# --- Done when 5: no sensitive text reaches the vendor -----------------------


def _secrets(doc: dict[str, Any]) -> None:
    """``pay`` is personal, ``loud`` is a formula of it, and ``free`` is not opted in."""
    obj = _object(doc, "invoice")
    obj["fields"] += [{"key": "pay", "type": "text", "sensitivity": "personal"},
                      {"key": "loud", "type": "text"}, {"key": "free", "type": "text"},
                      {"key": "odd", "type": "text"}]
    obj["rules"] = [{"name": "loud", "kind": "formula", "target": "loud",
                     "expr": {"fn": "upper", "args": [{"ref": "pay"}]}}]


def _force_live(w: Any, change: Any, pid: str = "") -> None:
    """Change the LIVE manifest with no check, as a fault or an old version could leave it."""
    [(doc,)] = _admin(w, "SELECT v.manifest FROM app_versions v JOIN apps a ON a.id = v.app_id "
                         "AND a.live_version = v.version WHERE a.id = CAST(:p AS uuid)", p=pid or w.pid)
    change(doc)
    _admin(w, "UPDATE app_versions v SET manifest = CAST(:m AS jsonb) FROM apps a "
              "WHERE a.id = v.app_id AND a.live_version = v.version AND a.id = CAST(:p AS uuid)",
           m=json.dumps(doc), p=pid or w.pid)


def _spec_level(w: Any, key: str, level: str) -> None:
    _admin(w, "UPDATE studio_object_fields SET spec = jsonb_set(spec, '{sensitivity}', "
              "to_jsonb(CAST(:v AS text))) WHERE key = :k AND object_id = CAST(:o AS uuid)",
           v=level, k=key, o=w.inv)


def test_r8_only_a_normal_text_that_the_live_version_opts_in_goes_out(s) -> None:
    """Done when 5. The live manifest names each field, so only the stored level can stop one.
    ``odd`` has a level that this code does not know. Mutation: drop the level of
    ``_VECTOR_FIELD`` -> red. Mutation: test ``<> 'restricted'`` there -> red. """
    w = s.w
    _run(w, lambda: _clear(w))
    _run(w, lambda: _publish_with(w, _opt("title", more=_secrets)))
    rid = _run(w, lambda: _add(w, title="open words", pay="salary 9", free="free words", odd="odd words"))
    _spec_level(w, "odd", "secret")
    _force_live(w, lambda d: _object(d, "invoice")["search"].update(
        fields=["title", "pay", "loud", "odd"]))
    done = _tick(s)
    assert s.door.texts == ["open words"]
    assert done.embedded == 1 and done.failures == 0
    assert set(_rows(w)) == {(rid, "title")}


def test_r8_an_object_outside_shell_search_sends_nothing(s) -> None:
    """Mutation: drop the ``listed`` test of ``opted_in`` -> red."""
    _force_live(s.w, lambda d: d["shell"].update(search=["ticket"]))
    assert _tick(s).requests == 0 and s.door.calls == []


@pytest.mark.parametrize("between", ["level", "edit", "pause", "archive", "version", "owner", "flag"])
def test_r8_the_texts_are_read_again_right_before_the_call(s, between: str) -> None:
    """The scan ends, and then the state changes, before the call. Mutation: drop one test of ``_READ_TEXTS_SQL``, or the
    ``search_meaning_on`` of ``_ask`` -> red for its case."""
    w, real = s.w, sweep._count_request
    apps = "UPDATE apps SET {} WHERE id = CAST(:p AS uuid)"

    async def change(org: str) -> None:
        await real(org)
        if between == "level":
            _spec_level(w, "title", "personal")
        elif between == "edit":
            await _edit(w, w.r1, title="Newer")
        elif between == "flag":
            s.patch.setattr(get_settings(), FLAGS[3], "")
        else:
            _admin(w, apps.format({
                "pause": "paused_at = now(), paused_by = owner_email", "archive": "status = 'archived'",
                "version": "live_version = NULL",
                "owner": "owner_email = 'new@x.test'"}[between]), p=w.pid)

    s.patch.setattr(sweep, "_count_request", change)
    _tick(s)
    assert sorted(s.door.texts) == (["Newer", "Two"] if between == "edit" else [])
    if between == "edit":
        assert _rows(w)[w.r1, "title"][0] == _md5("Newer")


@pytest.mark.parametrize("flag", FLAGS)
def test_r8_each_of_the_four_flags_stops_the_embed(s, flag: str) -> None:
    """Mutation: test only ``STUDIO_SEARCH_MEANING_ORGS`` -> red."""
    s.patch.setattr(get_settings(), flag, "")
    assert _tick(s).requests == 0
    assert s.door.calls == [] and _rows(s.w) == {}


def test_r8_a_raise_during_the_call_leaves_no_vector(s) -> None:
    """``write_record_vector`` reads the level again. Mutation: drop ``_hold_normal_field`` -> red."""
    async def raised(_texts: list[str]) -> None:
        _spec_level(s.w, "title", "personal")

    s.door.before = raised
    done = _tick(s)
    assert _rows(s.w) == {} and (done.embedded, done.skipped) == (0, 2)


# --- Done when 6: the vector of the text of now ------------------------------


def _shout(doc: dict[str, Any]) -> None:
    obj = _object(doc, "invoice")
    obj["fields"] += [{"key": "loud", "type": "text"}, {"key": "body", "type": "longText"}]
    obj["rules"] = [{"name": "loud", "kind": "formula", "target": "loud",
                     "expr": {"fn": "upper", "args": [{"ref": "body"}]}}]


def test_r8_an_edit_a_derived_write_and_a_delete_of_a_text(s) -> None:
    """Done when 6. ``loud`` is a formula of ``body``. Mutation: drop ``drop_stale_vectors`` of
    ``_erase_on`` -> red. Mutation: compare with ``<>`` -> red, because the text that is gone keeps
    its vector."""
    w = s.w
    _run(w, lambda: _clear(w))
    _run(w, lambda: _publish_with(w, _opt("title", "loud", more=_shout)))
    rid = _run(w, lambda: _add(w, title="Pump", body="valve"))
    other = _run(w, lambda: _add(w, title="Tank"))
    _tick(s)
    _holds(s, {(other, "title"): "Tank", (rid, "title"): "Pump", (rid, "loud"): "VALVE"})
    _run(w, lambda: _edit(w, rid, title="Pumps", body="closed"))
    _tick(s)
    _holds(s, {(other, "title"): "Tank", (rid, "title"): "Pumps", (rid, "loud"): "CLOSED"})
    s.door.calls.clear()
    _run(w, lambda: _edit(w, rid, title=None))
    assert _tick(s).dropped == 1 and s.door.calls == []
    assert (rid, "title") not in _rows(w)

    async def delete() -> None:
        async with tenant_session(w.a) as db:
            assert await store.delete_record(db, OWEN, w.inv, rid, package_id=w.pid, viewer=Viewer(OWEN))

    _run(w, delete)
    _holds(s, {(other, "title"): "Tank"})
    assert _tick(s).requests == 0, "an idle tick asks the vendor for nothing"


def test_r8_a_migration_and_a_restore_end_with_the_vectors_of_the_new_text(s) -> None:
    """Done when 6. Mutation: keep the cursor of ``_scan`` at the end of an object -> red."""
    w = s.w

    def long(doc: dict[str, Any]) -> None:
        _object(doc, "invoice")["fields"][0]["type"] = "longText"

    _tick(s)
    old = _run(w, lambda: _export(w))["backup_id"]
    _run(w, lambda: _edit(w, w.r1, title="Later"))
    bid = _run(w, lambda: _export(w))["backup_id"]
    _run(w, lambda: _publish_with(w, _opt("title", more=long), bid))
    assert _rows(w) == {}
    _tick(s)
    _holds(s, {(w.r1, "title"): "Later", (w.r2, "title"): "Two"})
    _ok(_run(w, lambda: _restore(w, old)))
    assert _rows(w) == {}
    _tick(s)
    _holds(s, {(w.r1, "title"): "One", (w.r2, "title"): "Two"})


def test_r8_a_long_text_is_cut_and_its_md5_is_of_the_whole_text(s) -> None:
    """Mutation: give the md5 of the cut text -> red. Mutation: drop the ``left`` -> red. A text of
    Unicode blanks sends nothing: drop ``btrim`` of ``_WAITING_TEXTS_SQL`` -> red, because each tick
    then counts a request."""
    w, long = s.w, "  " + "x" * 2_000 + "tail"
    _run(w, lambda: _publish_with(w, _opt("body", more=_body)))
    rid = _run(w, lambda: _add(w, body=long))
    blank = _run(w, lambda: _add(w, body="x"))
    _admin(w, "UPDATE studio_records SET data = jsonb_set(data, '{body}', to_jsonb(CAST(:v AS text))) "
              "WHERE id = CAST(:r AS uuid)", v="\u00a0\u2003 ", r=blank)
    _tick(s)
    assert s.door.texts == ["x" * 2_000]
    assert _rows(w)[rid, "body"][0] == _md5(long)
    assert (blank, "body") not in _rows(w)
    used = dict(s.redis.store)
    _tick(s)
    assert s.redis.store == used and len(s.door.calls) == 1


# --- Done when 7, and the first two rules of the review ----------------------


def _body(doc: dict[str, Any]) -> None:
    _object(doc, "invoice")["fields"] += [{"key": "body", "type": "longText"}]


def _state(w: Any, change: str) -> None:
    _admin(w, f"UPDATE apps SET {change} WHERE id = CAST(:p AS uuid)", p=w.pid)


PAUSE = "paused_at = now(), paused_by = owner_email"


def test_r8_a_field_that_leaves_the_search_loses_its_vectors(s) -> None:
    """Done when 7. The vectors of the other field stay. Mutation: drop ``_drop_others`` of
    ``_erase_on`` -> red. Mutation: drop the key test of ``_DROP_OTHER_VECTORS_SQL`` -> red."""
    w = s.w

    _run(w, lambda: _publish_with(w, _opt("title", "body", more=_body)))
    rid = _run(w, lambda: _add(w, title="Pump", body="valve"))
    _tick(s)
    assert {(rid, "title"), (rid, "body")} <= set(_rows(w))
    _run(w, lambda: _publish_with(w, _opt("body")))
    s.door.calls.clear()
    assert _tick(s).dropped == 3 and s.door.calls == []
    _holds(s, {(rid, "body"): "valve"})
    _run(w, lambda: _publish_with(w, _opt()))
    _tick(s)
    assert _rows(w) == {}


def test_r8_a_paused_app_keeps_its_rows_less_each_stale_one_and_sends_nothing(s) -> None:
    """Rule 1 of the review, and "Done when" 7. A member erases one text and changes no other. The
    app goes on, and only the new text goes out. Mutation: skip the paused apps in
    ``_MEANING_APPS_SQL`` -> red, because each row goes. Mutation: drop the ``paused`` test of
    ``_units`` -> red, because the tick counts a request."""
    w = s.w
    _tick(s)
    s.door.calls.clear()
    _run(w, lambda: _edit(w, w.r1, title="Erased"))
    _state(w, PAUSE)
    done = _tick(s)
    assert (done.dropped, done.requests, s.door.calls) == (1, 0, [])
    assert len(s.redis.store) == 1 and list(s.redis.store.values()) == [1], "no new request counts"
    _holds(s, {(w.r2, "title"): "Two"})
    _tick(s)
    assert s.door.calls == []
    _state(w, "paused_at = NULL, paused_by = NULL")
    _tick(s)
    assert s.door.texts == ["Erased"]
    _holds(s, {(w.r1, "title"): "Erased", (w.r2, "title"): "Two"})


def test_r8_an_archived_app_loses_its_rows_and_sends_nothing(s) -> None:
    """Rule 2 of the review. Mutation: drop the status test of ``_MEANING_APPS_SQL`` -> red."""
    _tick(s)
    s.door.calls.clear()
    _state(s.w, "status = 'archived'")
    assert _tick(s).dropped == 2
    assert _rows(s.w) == {} and s.door.calls == []


# --- Done when 8, and the third rule of the review ---------------------------


def test_r8_an_org_off_the_flag_waits_and_then_loses_its_vectors(s) -> None:
    """Rule 3 of the review, and "Done when" 8. Mutation: drop the wait of ``_erase_off`` -> red.
    Mutation: never delete -> red. Mutation: call ``_erase_on`` for an org off the flag -> red,
    because it reads the records. The org that returns inside the wait makes no new embed."""
    w, on = s.w, f"{s.w.a},{s.w.b}"
    _tick(s)
    s.door.calls.clear()
    s.patch.setattr(get_settings(), FLAGS[0], str(w.b))
    s.sql.clear()
    assert _tick(s).dropped == 0 and s.door.calls == []
    s.clock.now += sweep.OFF_WAIT_S - 1
    _tick(s)
    assert len(_rows(w)) == 2
    # Back in time: no row is lost, no text goes out, and the wait starts again the next time.
    s.patch.setattr(get_settings(), FLAGS[0], on)
    _tick(s)
    assert s.door.calls == [] and len(_rows(w)) == 2
    s.patch.setattr(get_settings(), FLAGS[0], "")
    s.sql.clear()
    _tick(s)
    s.clock.now += sweep.OFF_WAIT_S - 1
    _tick(s)
    assert len(_rows(w)) == 2 and _sql(s) == [], "no statement before the wait ends"
    # A fault of Redis changes nothing here.
    s.redis.fail = True
    s.clock.now += 2
    assert _tick(s).dropped == 2 and _rows(w) == {}
    assert _sql(s) and not any("studio_records" in q or "apps" in q for q in _sql(s))
    s.sql.clear()
    _tick(s)
    assert _sql(s) == [], "an org with no vector costs no statement"


def test_r8_a_restart_starts_the_wait_again(s) -> None:
    """The memory of the process holds the time. Mutation: drop the wait -> red."""
    _tick(s)
    s.patch.setattr(get_settings(), FLAGS[0], "")
    _tick(s)
    s.clock.now += sweep.OFF_WAIT_S
    sweep._off_since.clear()  # the restart
    _tick(s)
    assert len(_rows(s.w)) == 2
    s.clock.now += sweep.OFF_WAIT_S
    _tick(s)
    assert _rows(s.w) == {}


def test_r8_the_day_cap_and_a_fault_of_redis_send_nothing(s) -> None:
    """Done when 8. The erase still runs. Mutation: go on after a fault of the
    counter -> red. Mutation: drop ``ex`` of the counter -> red. Mutation: drop the test of
    ``_capped_on`` in ``_embed`` -> red."""
    w = s.w
    s.redis.fail = True
    assert _tick(s).stops == {"no_redis": 1} and s.door.calls == []
    s.redis.fail = False
    # The lease works, and the counter does not.
    s.redis.no_count = True
    assert _tick(s).stops == {"no_redis": 1} and s.door.calls == []
    s.redis.no_count = False
    s.redis.store.clear()
    s.patch.setattr(sweep, "DAILY_REQUESTS", 1)
    _tick(s)
    assert len(s.door.calls) == 1
    [(name, used)] = s.redis.store.items()
    assert name.startswith(f"cc:{w.a}:studio_vectors:requests:") and used == 1
    assert s.redis.ttl[name] == sweep.COUNTER_TTL_S
    _run(w, lambda: _edit(w, w.r1, title="Newer"))
    done = _tick(s)
    assert (len(s.door.calls), done.stops, done.dropped) == (1, {"daily_cap": 1}, 1)
    # The rest of the day has no scan and no command of Redis, and the erase goes on.
    s.sql.clear()
    s.redis.fail = True
    _run(w, lambda: _edit(w, w.r2, title=None))
    done = _tick(s)
    assert (done.dropped, done.stops) == (1, {}) and _rows(w) == {}
    assert not any("miss AS" in q for q in _sql(s))
    # The next day goes on.
    s.redis.fail = False
    s.redis.store.clear()
    s.patch.setattr(sweep, "_today", lambda: "2999-01-01")
    assert _tick(s).embedded == 1


def test_r8_the_vector_cap_holds_under_a_full_tick(s) -> None:
    """Done when 8. Mutation: drop ``room`` from the limit of ``_scan`` -> red."""
    w = s.w

    async def many() -> None:
        for n in range(6):
            await _add(w, title=f"text {n}")

    _run(w, many)
    s.patch.setattr(sweep, "MAX_VECTORS", 5)
    _tick(s)
    assert len(_rows(w)) == len(s.door.texts) == 5
    assert _tick(s).stops == {"vector_cap": 1} and len(s.door.texts) == 5
    # A paused app still counts, and an archived one makes room.
    _state(w, "status = 'archived'")
    _tick(s)
    assert _rows(w) == {}


@pytest.mark.parametrize("owner", ["left", "gone", "system"])
def test_r8_an_owner_who_left_sends_nothing(s, owner: str) -> None:
    """Done when 8. The rows stay. Mutation: drop ``_may_pay`` -> red."""
    w = s.w
    if owner == "left":
        _admin(w, "UPDATE app_user SET status = 'suspended' WHERE email = :e", e=OWEN)
    else:
        _state(w, "owner_email = " + ("'nobody@x.test'" if owner == "gone" else "'system:crm'"))
    assert _tick(s).stops == {"no_payer": 1} and s.door.calls == [] and s.redis.store == {}


# --- the failures and an outage ----------------------------------------------


def _fail_state(w: Any, rid: str) -> tuple[Any, ...]:
    return _rows(w)[rid, "title"][1:3]


def test_r8_three_failures_park_a_text_and_a_new_text_goes_on(s) -> None:
    """Mutation: drop the ``max_failures`` test of ``_WAITING_TEXTS_SQL`` -> red. Mutation: drop the
    ``park_days`` test -> red. Mutation: count the failures of the old text on -> red."""
    w = s.w
    rid = _run(w, lambda: _add(w, title="ZERO"))
    for n in (1, 2, 3):
        _tick(s)
        assert _fail_state(w, rid) == (None, n)
    assert s.door.texts.count("ZERO") == 3
    _tick(s)
    assert s.door.texts.count("ZERO") == 3
    _admin(w, "UPDATE studio_record_vectors SET failed_at = now() - interval '8 days' "
              "WHERE failures = 3")
    _tick(s)
    assert s.door.texts.count("ZERO") == 4 and _fail_state(w, rid) == (None, 4)
    _run(w, lambda: _edit(w, rid, title="ZERO two"))
    _tick(s)
    assert _fail_state(w, rid) == (None, 1)
    _run(w, lambda: _edit(w, rid, title="Good"))
    _tick(s)
    _holds(s, {(w.r1, "title"): "One", (w.r2, "title"): "Two", (rid, "title"): "Good"})


def test_r8_a_vector_that_is_no_number_is_a_failure_of_its_text(s) -> None:
    """Mutation: drop the ``isfinite`` test of ``_ask`` -> red, because the store then refuses the
    vector and the org stops in each tick."""
    rid = _run(s.w, lambda: _add(s.w, title="NAN"))
    done = _tick(s)
    assert (done.embedded, done.failures, done.failed) == (2, 1, 0)
    assert _fail_state(s.w, rid) == (None, 1)


def test_r8_one_bad_text_fails_alone_and_holds_no_other(s) -> None:
    """The door gives no vector for a request with a bad text. The sweep halves the request.
    Each half counts in the day cap. Mutation: count the first request of a tick only -> red.
    Mutation: write a failure for each text of the request -> red. Mutation: take each request with
    no vector for an outage -> red."""
    w = s.w

    async def more() -> str:
        for n in range(4):
            await _add(w, title=f"good {n}")
        return await _add(w, title="POISON")

    rid = _run(w, more)
    _tick(s)
    rows = _rows(w)
    assert len(rows) == 7 and _fail_state(w, rid) == (None, 1)
    assert all(r[2] == 0 and r[3] for at, r in rows.items() if at[0] != rid)
    assert len(s.door.calls) <= sweep.TICK_REQUESTS
    assert list(s.redis.store.values()) == [len(s.door.calls)] and len(s.door.calls) > 3


@pytest.mark.parametrize("records", [1, 2])
def test_r8_an_outage_counts_no_failure_and_waits(s, records: int) -> None:
    """Also for one text alone, which looks like a bad text. The probe counts in the day cap. Mutation:
    call the door for the probe with no ``_count_request`` -> red. Mutation: drop the probe of ``_send``
    -> red for one text. Mutation: drop ``_outage_until`` -> red."""
    w = s.w
    if records == 1:
        _run(w, lambda: _edit(w, w.r1, title=None))
    s.door.down = True
    for _ in range(4):
        done = _tick(s)
    assert _rows(w) == {} and done.failures == 0
    assert len(s.door.calls) == 2 and s.door.calls[1] == [sweep.PROBE]
    assert list(s.redis.store.values()) == [2]
    s.door.down = False
    s.clock.now += sweep.OUTAGE_WAIT_S
    _tick(s)
    assert len(_rows(w)) == records


def test_r8_a_failure_row_takes_the_locks_and_the_tests_of_a_vector(s, monkeypatch) -> None:
    """Mutation: drop ``_hold_normal_field`` of ``write_vector_failure`` -> red. Mutation: drop the
    ``WHERE`` of the conflict in ``_FAIL_VECTOR_SQL`` -> red, because a good vector goes. Mutation:
    drop ``SKIP LOCKED`` -> red at the timeout."""
    w = s.w
    monkeypatch.setattr(store, "ORG_LOCK_WAIT_MS", 200)

    async def fail(md5: str, org: Any = None) -> bool:
        async with tenant_session(org or w.a) as db:
            return await store.write_vector_failure(
                db, object_id=w.inv, record_id=w.r1, key="title", content_md5=md5)

    async def go() -> list[Any]:
        out: list[Any] = [await fail(_md5("Other")), await fail(_md5("One"), w.b),
                          await fail(_md5("One"))]
        async with tenant_session(w.a) as db:
            await db.execute(store.text("SELECT 1 FROM studio_object_fields WHERE object_id = "
                                        "CAST(:o AS uuid) AND key = 'title' FOR UPDATE"), {"o": w.inv})
            with pytest.raises(store.StoreBusy):
                await fail(_md5("One"))
        async with tenant_session(w.a) as db:
            await store.delete_record(db, OWEN, w.inv, w.r1, package_id=w.pid, viewer=Viewer(OWEN))
            out.append(await asyncio.wait_for(fail(_md5("One")), 5))
            await db.rollback()
        return out

    assert _run(w, go) == [False, False, True, False]
    assert _fail_state(w, w.r1) == (None, 1)
    assert _run(w, lambda: fail(_md5("One"))) and _fail_state(w, w.r1) == (None, 2)
    # The sweep deletes the row of an old text first. The writer is right alone too.
    _run(w, lambda: _edit(w, w.r1, title="New"))
    assert _run(w, lambda: fail(_md5("New"))) and _fail_state(w, w.r1) == (None, 1)
    _run(w, lambda: _edit(w, w.r1, title="One"))
    _tick(s)
    assert _run(w, lambda: fail(_md5("One"))) is False
    assert _fail_state(w, w.r1)[0] is not None
    _spec_level(w, "title", "secret")
    assert _run(w, lambda: fail(_md5("One"))) is False


# --- the bounds, the order and the overlap -----------------------------------


def test_r8_no_session_is_open_during_a_call_and_each_org_pays_for_itself(s) -> None:
    """Mutation: call the door inside the session of ``load`` -> red. Mutation: drop
    ``job_member_scope`` -> red. A log line holds no text: add ``text=`` to a line -> red."""
    _tick(s)
    assert s.door.open == [0]
    assert s.door.who == [(str(s.w.a), OWEN, "studio")]
    said = json.dumps(s.log.lines, default=str)
    assert "studio.record_vectors.tick" in said
    assert not any(t in said for t in ("One", "Two", OWEN))


def test_r8_a_small_page_reaches_each_record_and_each_stale_row(s) -> None:
    """The cursors. Each tick reads two records and two rows of vectors. Mutation: never move
    ``_scan_after`` -> red. Mutation: never move ``_stale_after`` -> red. Mutation: never turn back
    to the start -> red."""
    w = s.w
    for name, value in (("SCAN_PAGE", 2), ("SCAN_MIN", 1), ("STALE_PAGE", 1), ("STALE_PAGES", 2)):
        s.patch.setattr(sweep, name, value)

    async def more() -> list[str]:
        return [w.r1, w.r2, *[await _add(w, title=f"text {n}") for n in range(5)]]

    ids = _run(w, more)
    for _ in range(4):
        assert _tick(s).embedded <= 2
    assert len(_rows(w)) == 7

    async def edit() -> None:
        for rid in ids:
            await _edit(w, rid, title=f"new {rid}")

    _run(w, edit)
    for _ in range(11):
        assert _tick(s).dropped <= 2
    _holds(s, {(rid, "title"): f"new {rid}" for rid in ids})


@pytest.mark.parametrize(("texts", "ticks"), [(4, 1), (2, 2)])
def test_r8_a_full_tick_gives_each_object_a_part(s, texts: int, ticks: int) -> None:
    """``invoice`` has many texts, and ``ticket`` one. With 2 texts for a tick, one object takes them
    all, and the turn gives the next tick to the other. Mutation: give each object the whole limit
    -> red. Mutation: ``start = 0`` in ``_embed_org`` -> red."""
    w = s.w

    def note(doc: dict[str, Any]) -> None:
        _object(doc, "ticket")["fields"] += [{"key": "note", "type": "text"}]

    _run(w, lambda: _publish_with(w, _opt("note", name="ticket", more=note)))

    async def more() -> None:
        for n in range(8):
            await _add(w, title=f"text {n}")
        await _add(w, "ticket", note="the ticket")

    _run(w, more)
    s.patch.setattr(embed_door, "BATCH", 2)
    s.patch.setattr(sweep, "TICK_TEXTS", texts)
    for _ in range(ticks):
        _tick(s)
    assert "the ticket" in s.door.texts and len(s.door.texts) <= 4
    assert all(len(c) <= 2 for c in s.door.calls)
    for _ in range(8):
        _tick(s)
    assert len(_rows(w)) == 11


def test_r8_a_page_that_holds_each_record_of_the_org_needs_one_tick(s) -> None:
    """``invoice`` holds 10 of the 11 records. Mutation: give each object an equal part of the page
    -> red."""
    w = s.w

    def note(doc: dict[str, Any]) -> None:
        _object(doc, "ticket")["fields"] += [{"key": "note", "type": "text"}]

    _run(w, lambda: _publish_with(w, _opt("note", name="ticket", more=note)))

    async def more() -> None:
        for n in range(8):
            await _add(w, title=f"text {n}")
        await _add(w, "ticket", note="the ticket")

    _run(w, more)
    s.patch.setattr(sweep, "SCAN_PAGE", 11)
    s.patch.setattr(sweep, "SCAN_MIN", 1)
    assert _tick(s).embedded == 11


def test_r8_two_ticks_at_one_time_send_each_text_once(s) -> None:
    """The lease, as a second process would meet it. Mutation: drop ``nx`` of the lease -> red.
    Mutation: never free the lease -> red in the last tick. Mutation: delete the lease of another
    process -> red."""
    w = s.w

    async def wait(_texts: list[str]) -> None:
        await asyncio.sleep(0.3)

    s.door.before = wait

    async def both() -> Any:
        return await asyncio.gather(sweep.run_tick(), sweep.run_tick())

    done = _run(w, both)
    assert sorted(s.door.texts) == ["One", "Two"]
    assert sorted(d.requests for d in done) == [0, 1]
    assert not any("lease" in k for k in s.redis.store)
    lease = f"cc:{w.a}:studio_vectors:lease"
    s.redis.store[lease] = "another process"
    _run(w, lambda: _edit(w, w.r1, title="Newer"))
    assert _tick(s).stops == {"lease": 1} and s.redis.store[lease] == "another process"
    del s.redis.store[lease]
    _tick(s)
    assert s.door.texts[-1] == "Newer"


def test_r8_the_sweep_of_one_org_changes_no_other_org(s) -> None:
    """Org A leaves the flag, and org B holds a vector of its own. FORCE RLS and the test of the org
    in the statement both hold, so no mutation of one alone is red. Mutation: open the session of
    org B in ``drop`` -> red."""
    w = s.w
    _tick(s)
    with w.p.admin_engine.begin() as c:
        c.execute(store.text(
            "INSERT INTO studio_record_vectors (organization_id, object_id, record_id, field_key, "
            "content_md5, failures, failed_at) VALUES (CAST(:b AS uuid), CAST(:o AS uuid), "
            "CAST(:r AS uuid), 'title', md5('Org B'), 1, now())"),
            {"b": str(w.b), "o": w.inv_b, "r": w.rz})

    async def drop() -> int:
        async with tenant_session(w.a) as db:
            return await store.drop_other_vectors(db, (), limit=100)

    assert _run(w, drop) == 2
    assert _admin(w, "SELECT count(*) FROM studio_record_vectors WHERE organization_id = "
                     "CAST(:b AS uuid)", b=str(w.b))[0][0] == 1


# --- the repairs of the review: a slow statement, a small request, one owner --


def _opt_live(w: Any, pid: str) -> None:
    """The live version of *pid* opts ``title`` of ``invoice`` in."""
    def change(doc: dict[str, Any]) -> None:
        _object(doc, "invoice")["search"] = {"fields": ["title"], "semantic": True}
        doc["shell"] = {**(doc.get("shell") or {}), "search": ["invoice"]}
    _force_live(w, change, pid)


@contextlib.contextmanager
def _payer(w: Any, email: str, org: Any):
    _member_of(w.p, email, org)
    yield
    _admin(w, "DELETE FROM org_membership m USING user_identity i WHERE m.user_id = i.id "
              "AND i.email = :e", e=email)
    _admin(w, "DELETE FROM user_identity WHERE email = :e", e=email)


@pytest.fixture()
def two(s):
    """Org B sends too. It has one record, and ZED pays."""
    _opt_live(s.w, s.w.pid_b)
    with _payer(s.w, ZED, s.w.b):
        yield s


def _count_b(w: Any) -> int:
    return int(_admin(w, "SELECT count(*) FROM studio_record_vectors WHERE organization_id = "
                         "CAST(:b AS uuid) AND embedding IS NOT NULL", b=str(w.b))[0][0])


def test_r8_one_tick_sends_for_two_orgs_and_each_pays_for_itself(two) -> None:
    """A whole tick. Mutation: end the embed pass of ``run_tick`` after one org -> red. Mutation:
    pass a fixed org to the door -> red."""
    s = two
    done = _tick(s)
    assert (done.orgs, done.requests, done.embedded, done.failed) == (2, 2, 3, 0)
    assert sorted(s.door.who) == sorted([(str(s.w.a), OWEN, "studio"), (str(s.w.b), ZED, "studio")])
    assert {frozenset(c) for c in s.door.calls} == {frozenset(["One", "Two"]), frozenset(["Org B"])}
    assert _count_b(s.w) == 1
    used = [k for k in s.redis.store if ":requests:" in k]
    assert len(used) == 2 and all(s.redis.store[k] == 1 for k in used)


def test_r8_a_fault_of_redis_stops_the_embed_of_each_org_once(two) -> None:
    """All orgs use one Redis, so the tick waits for one fault only. The erase of each org runs
    first. Mutation: drop the ``break`` of ``run_tick`` -> red."""
    two.redis.fail = True
    done = _tick(two)
    assert (done.orgs, done.stops, two.door.calls) == (2, {"no_redis": 1}, [])


async def _org_of(db: Any) -> str:
    return str((await db.execute(store.text("SELECT current_setting('app.tenant_id', true)"))).scalar_one())


def _slow_stale(s: Any, slow: Any, seconds: float = 30.0) -> None:
    """Make the compare of the md5 slow while ``slow(org, size of the page)`` is true."""
    real = store.drop_stale_vectors

    async def drop(db: Any, after: Any, *, page: int) -> Any:
        if slow(await _org_of(db), page):
            await db.execute(store.text("SELECT pg_sleep(:n)"), {"n": seconds})
        return await real(db, after, page=page)

    s.patch.setattr(store, "drop_stale_vectors", drop)


def test_r8_a_late_compare_keeps_the_cursor_and_stops_no_other_org(two) -> None:
    """The first pages of org A are too slow, and a smaller one ends. Mutation: drop
    ``vector_limit`` of ``_timed_session`` -> red at the time. Mutation: keep the page as it is after
    a timeout -> red, because the erased text keeps its vector. Mutation: let the error of the
    timeout go up -> red, because org A then sends nothing."""
    s, w = two, two.w
    _tick(s)
    s.patch.setattr(store, "VECTOR_DELETE_MS", 300)
    _slow_stale(s, lambda org, page: org == str(w.a) and page > 400)
    _run(w, lambda: _edit(w, w.r1, title="Erased"))
    _admin(w, "UPDATE studio_record_vectors SET content_md5 = md5('old') WHERE organization_id = "
              "CAST(:b AS uuid)", b=str(w.b))
    done = _tick(s)
    assert done.stops == {"stale_late": 2} and (done.dropped, done.failed) == (2, 0)
    _holds(s, {(w.r1, "title"): "Erased", (w.r2, "title"): "Two"})
    assert _count_b(w) == 1
    # Each page of org A is late now. The cursor stays, and org B goes on.
    sweep._stale_after[str(w.a)] = at = (w.inv, "0" * 8 + "-0000-0000-0000-" + "0" * 12, "")
    _slow_stale(s, lambda org, _page: org == str(w.a))
    _admin(w, "UPDATE studio_record_vectors SET content_md5 = md5('old') WHERE organization_id = "
              "CAST(:b AS uuid)", b=str(w.b))
    done = _tick(s)
    assert done.stops == {"stale_late": sweep.SIZE_TRIES} and done.dropped == 1
    assert sweep._stale_after[str(w.a)] == at and _count_b(w) == 1


def _slow_from(s: Any, name: str, size: int, *, ms: str = "VECTOR_DELETE_MS") -> list[int]:
    """Make ``objects_store.<name>`` late in org A for each size above *size*. Answers the sizes."""
    real, seen = getattr(store, name), []

    async def slow(db: Any, *a: Any, **kw: Any) -> Any:
        if await _org_of(db) != str(s.w.a):
            return await real(db, *a, **kw)
        seen.append(kw.get("limit") if name == "drop_other_vectors" else kw["page"])
        if seen[-1] > size:
            await db.execute(store.text("SELECT pg_sleep(30)"))
        return await real(db, *a, **kw)

    s.patch.setattr(store, ms, 200)
    s.patch.setattr(store, name, slow)
    return seen


@pytest.mark.parametrize("why", ["off", "archived"])
def test_r8_a_late_delete_by_field_ends_after_some_ticks(two, why: str) -> None:
    """The first sizes are late, for an org off the flag and for an app that is archived. Mutation:
    drop the write of ``_sizes`` after a late step -> red. Mutation: let the error go up -> red,
    because org A fails."""
    s, w = two, two.w
    _tick(s)
    if why == "archived":
        _state(w, "status = 'archived'")
    else:
        s.patch.setattr(get_settings(), FLAGS[0], str(w.b))
        _tick(s)
        s.clock.now += sweep.OFF_WAIT_S
    seen = _slow_from(s, "drop_other_vectors", 10)
    if why == "off":
        s.patch.setattr(sweep, "_erase_on", _nothing)
    else:
        s.patch.setattr(get_settings(), FLAGS[0], str(w.a))
        s.patch.setattr(sweep, "_erase_off", _nothing)
    done = _tick(s)
    assert (done.dropped, done.failed, done.stops) == (0, 0, {"drop_late": 3})
    assert seen == [5_000, 1_250, 312] and len(_rows(w)) == 2
    done = _tick(s)
    assert seen[3:] == [78, 19, 4] and done.dropped == 2 and _rows(w) == {}


async def _nothing(_org: str, _result: Any) -> None:
    return None


def test_r8_a_late_delete_by_field_stops_no_later_step(s) -> None:
    """The units come from the live version, so the stale compare and the embed go on. Mutation:
    ``return []`` from ``_erase_on`` after a late delete -> red."""
    w = s.w
    _tick(s)
    _run(w, lambda: _edit(w, w.r1, title="Newer"))
    _slow_from(s, "drop_other_vectors", 0)
    done = _tick(s)
    assert (done.dropped, done.embedded, done.stops) == (1, 1, {"drop_late": 3})
    _holds(s, {(w.r1, "title"): "Newer", (w.r2, "title"): "Two"})


def test_r8_a_late_read_of_the_apps_of_one_org_stops_no_other(two) -> None:
    """That read has no smaller size, so org A does nothing in this tick. Mutation: call
    ``_erase_on`` with no ``guard`` -> red."""
    s, w, real = two, two.w, sweep.packages_store.list_meaning_apps

    async def apps(db: Any) -> Any:
        if await _org_of(db) == str(w.a):
            await db.execute(store.text("SELECT pg_sleep(30)"))
        return await real(db)

    s.patch.setattr(store, "VECTOR_READ_MS", 300)
    s.patch.setattr(sweep.packages_store, "list_meaning_apps", apps)
    done = _tick(s)
    assert (done.failed, done.requests, _count_b(w)) == (1, 1, 1)


def test_r8_a_late_scan_makes_progress(s) -> None:
    """Mutation: call ``waiting_texts`` with the full page and no ``_sized`` -> red."""
    seen = _slow_from(s, "waiting_texts", 10, ms="VECTOR_READ_MS")
    done = _tick(s)
    assert (done.requests, done.failed, done.stops) == (0, 0, {"scan_late": 3})
    assert seen == [20_000, 5_000, 1_250]
    done = _tick(s)
    assert (done.requests, seen[3:]) == (0, [312, 78, 19])
    assert _tick(s).embedded == 2 and set(seen[6:]) == {4}
    assert len(_rows(s.w)) == 2


def test_r8_a_scan_with_old_statistics_compares_no_record_with_each_vector(s) -> None:
    """The planner believes that the table of the vectors is empty, as after the first ticks.
    Mutation: a plain ``LEFT JOIN`` of the vectors in ``_WAITING_TEXTS_SQL`` -> red."""
    w = s.w
    _admin(w, "INSERT INTO studio_records (organization_id, object_id, data, created_by, updated_by) "
              "SELECT CAST(:a AS uuid), CAST(:o AS uuid), jsonb_build_object('title', n::text), "
              "'x@x.test', 'x@x.test' FROM generate_series(1, 3000) n", a=str(w.a), o=w.inv)
    _admin(w, "ANALYZE studio_records")
    _admin(w, "ANALYZE studio_record_vectors")
    _admin(w, "INSERT INTO studio_record_vectors (organization_id, object_id, record_id, field_key, "
              "content_md5, failures, failed_at) SELECT organization_id, object_id, id, 'title', "
              "md5(data ->> 'title'), 3, now() FROM studio_records WHERE object_id = "
              "CAST(:o AS uuid) ORDER BY id LIMIT 1500", o=w.inv)

    async def go() -> int:
        async with tenant_session(w.a) as db:
            [(doc,)] = (await db.execute(store.text(
                "EXPLAIN (ANALYZE, FORMAT JSON) " + store._WAITING_TEXTS_SQL), {
                    "oid": w.inv, "after": None, "upto": None, "keys": ["title"], "n": 64,
                    "blanks": store._BLANKS, "max_failures": 3, "park_days": 7})).all()
        doc = json.loads(doc) if isinstance(doc, str) else doc
        return max(int(n["Actual Loops"] * (n["Actual Rows"] + n.get("Rows Removed by Join Filter", 0)))
                   for n in _nodes(doc[0]["Plan"]))

    assert _run(w, go) <= 3_002


def test_r8_a_late_read_of_the_texts_does_not_use_the_day_cap(s) -> None:
    """The request counts before the read, and then the owner waits. Mutation: catch only
    ``_Silent`` in ``_embed_org`` -> red, because each tick then counts one more."""
    real = store.read_vector_texts

    async def late(db: Any, *a: Any, **kw: Any) -> Any:
        await db.execute(store.text("SELECT pg_sleep(30)"))

    s.patch.setattr(store, "VECTOR_READ_MS", 300)
    s.patch.setattr(store, "read_vector_texts", late)
    done = _tick(s)
    assert (done.stops, done.failed, s.door.calls) == ({"read_late": 1}, 0, [])
    s.clock.now += sweep.OUTAGE_WAIT_S - 1
    _tick(s)
    assert list(s.redis.store.values()) == [1]
    s.patch.setattr(store, "read_vector_texts", real)
    s.clock.now += 1
    assert _tick(s).embedded == 2


def _nodes(plan: dict[str, Any]) -> list[dict[str, Any]]:
    return [plan, *[n for p in plan.get("Plans", ()) for n in _nodes(p)]]


@pytest.mark.parametrize("shape", ["in the search", "beside it"])
def test_r8_a_text_is_found_by_its_key_and_no_other_is_opened(s, shape: str) -> None:
    """2,000 long texts, in the object of the search or in another one. Each of the two statements
    opens the texts that it needs, whatever the planner knows. The app role runs them, so the
    policy of the org is in each plan. Mutation: drop the ``LIMIT`` of ``_text_of`` -> red. Mutation:
    drop the order of ``miss`` in ``_WAITING_TEXTS_SQL`` -> red, because the sort opens each text."""
    w = s.w
    oid = w.inv if shape == "in the search" else w.tic
    _admin(w, "INSERT INTO studio_records (organization_id, object_id, data, created_by, updated_by) "
              "SELECT CAST(:a AS uuid), CAST(:o AS uuid), jsonb_build_object('title', "
              "repeat(md5(n::text), 100)), 'x@x.test', 'x@x.test' FROM generate_series(1, 2000) n",
           a=str(w.a), o=oid)
    _admin(w, "ANALYZE studio_records")
    [(live,)] = _admin(w, "SELECT live_version FROM apps WHERE id = CAST(:p AS uuid)", p=w.pid)

    async def opened(db: Any, sql: str, binds: dict[str, Any]) -> int:
        """The texts that the statement opens: the rows of each step that reads one from ``data``."""
        [(doc,)] = (await db.execute(store.text("EXPLAIN (ANALYZE, VERBOSE, FORMAT JSON) " + sql), binds)).all()
        doc = json.loads(doc) if isinstance(doc, str) else doc
        return sum(int(n["Actual Loops"] * sum(n.get(k, 0) for k in (
            "Actual Rows", "Rows Removed by Filter", "Rows Removed by Join Filter")))
            for n in _nodes(doc[0]["Plan"])
            if n["Node Type"] != "Limit"  # it hands on the text of the step below it
            and "data ->>" in json.dumps({k: v for k, v in n.items() if k != "Plans"}))

    async def go() -> list[tuple[int, int]]:
        asked: list[tuple[str, dict[str, Any]]] = []

        class Spy:
            async def execute(self, statement: Any, binds: Any) -> Any:
                asked.append((str(statement), binds))
                return await db.execute(statement, binds)

        async with tenant_session(w.a) as db:
            found, _, _ = await store.waiting_texts(
                Spy(), w.inv, ("title",), live, None, page=20_000, limit=64)
            texts = await store.read_vector_texts(Spy(), found, owner=OWEN)
            assert len(texts) == len(found) == (64 if shape == "in the search" else 2)
            return [(await opened(db, *asked[at]), len(found)) for at in (1, 2)]

    for count, wanted in _run(w, go):
        assert wanted <= count <= wanted + 1


def test_r8_a_record_delete_waits_for_a_stale_delete_a_bounded_time(s) -> None:
    """The delete of the sweep took the row of ``r1`` and then hangs. The cascade of the member waits
    for that row. The time limit ends the statement, and the member goes on. Mutation: drop
    ``timed.arm()`` of ``vector_limit`` -> red at the time."""
    w = s.w
    _tick(s)
    _run(w, lambda: _edit(w, w.r1, title="Newer"))
    s.patch.setattr(store, "VECTOR_DELETE_MS", 1_500)
    # The same statement, and each row that it locks costs time after the lock.
    slow = store._DROP_STALE_VECTORS_SQL.replace(
        "DELETE FROM studio_record_vectors v USING gone ",
        "DELETE FROM studio_record_vectors v USING (SELECT at, pg_sleep(30) FROM gone) gone ")
    assert slow != store._DROP_STALE_VECTORS_SQL
    s.patch.setattr(store, "_DROP_STALE_VECTORS_SQL", slow)
    s.patch.setattr(sweep, "SIZE_TRIES", 1)

    async def delete() -> float:
        await asyncio.sleep(0.6)
        at = time.monotonic()
        async with tenant_session(w.a) as db:
            assert await store.delete_record(db, OWEN, w.inv, w.r1, package_id=w.pid, viewer=Viewer(OWEN))
        return time.monotonic() - at

    async def both() -> tuple[Any, float]:
        async def erase() -> Any:
            result = sweep.TickResult()
            await sweep._erase_on(str(w.a), result)
            return result

        return tuple(await asyncio.wait_for(asyncio.gather(erase(), delete()), 20))  # type: ignore[return-value]

    done, waited = _run(w, both)
    assert done.stops == {"stale_late": 1}
    assert 0.3 < waited < 4, "the member waited for the row, and not for the 30 s of the sweep"
    assert (w.r1, "title") not in _rows(w)


@pytest.mark.parametrize("which", ["others", "stale"])
def test_r8_the_deletes_of_the_sweep_skip_a_locked_row(s, which: str) -> None:
    """A member holds the vector of ``r1``. The sweep takes the other row and waits for nothing.
    Mutation: drop ``SKIP LOCKED`` of ``_DROP_OTHER_VECTORS_SQL`` or of ``_DROP_STALE_VECTORS_SQL``
    -> red for its case at the time limit."""
    w = s.w
    _tick(s)
    _admin(w, "UPDATE studio_record_vectors SET content_md5 = md5('old') WHERE organization_id = "
              "CAST(:a AS uuid)", a=str(w.a))

    async def go() -> int:
        async with tenant_session(w.a) as member:
            await member.execute(store.text(
                "SELECT 1 FROM studio_record_vectors WHERE record_id = CAST(:r AS uuid) FOR UPDATE"),
                {"r": w.r1})
            async with sweep._timed_session(str(w.a), delete=True) as db:
                if which == "others":
                    return await store.drop_other_vectors(db, (), limit=100)
                return (await store.drop_stale_vectors(db, None, page=100))[0]

    assert _run(w, go) == 1
    assert set(_rows(w)) == {(w.r1, "title")}


def test_r8_a_small_request_waits_and_a_full_one_goes_at_once(s) -> None:
    """One busy owner. Mutation: drop the test of ``_small_until`` -> red. Mutation: hold a full
    request too -> red. Mutation: move the cursor of ``_embed_org`` past a text that waits -> red."""
    w = s.w
    s.patch.setattr(embed_door, "BATCH", 3)
    assert _soon(s).embedded == 2, "the first small request goes at once"
    _run(w, lambda: _edit(w, w.r1, title="Newer"))
    s.clock.now += sweep.SMALL_WAIT_S - 1
    done = _soon(s)
    assert (done.requests, done.dropped, len(s.door.calls)) == (0, 1, 1)

    async def add(n: int) -> None:
        for i in range(n):
            await _add(w, title=f"text {n} {i}")

    _run(w, lambda: add(3))  # with the edit, one full request and one text
    assert _soon(s).embedded == 3 and [len(c) for c in s.door.calls] == [2, 3]
    s.clock.now += 1
    assert _soon(s).embedded == 1
    assert _soon(s).requests == 0
    assert len(_rows(w)) == 5
    # A scan of one record in each tick. The text that waits is not passed.
    s.patch.setattr(sweep, "SCAN_PAGE", 1)
    s.patch.setattr(sweep, "SCAN_MIN", 1)
    _run(w, lambda: _edit(w, w.r1, title="Newest"))
    for _ in range(12):
        _soon(s)
    assert (w.r1, "title") not in _rows(w)
    s.clock.now += sweep.SMALL_WAIT_S
    assert _soon(s).embedded == 1 and s.door.calls[-1] == ["Newest"]


@pytest.fixture()
def owners(s):
    """Two more apps of org A, one of ANA and one of BEN, with one record each."""
    w = s.w

    async def app(email: str) -> str:
        pid = await _package(w.a, email, f"stufile{TAG}-{email[:3].lower()}")
        await _record(w.a, email, pid, "invoice", {"title": f"text of {email[:3].lower()}"})
        return pid

    for email in (ANA, BEN):
        _opt_live(w, _run(w, lambda email=email: app(email)))
    with _payer(w, ANA, w.a), _payer(w, BEN, w.a):
        yield s


def test_r8_a_refusal_of_one_owner_holds_no_other_owner(owners) -> None:
    """The door refuses the owner that asks first. Mutation: key ``_outage_until`` by the org
    -> red. Mutation: stop the org after ONE owner -> red. Mutation: drop the wait of the owner
    -> red."""
    s = owners

    async def before(_texts: list[str]) -> None:
        s.door.down = s.door.who[-1][1] == s.door.who[0][1]

    s.door.before = before
    done = _tick(s)
    lost = len(s.door.calls[0])
    assert (done.embedded, done.failures, done.stops) == (4 - lost, 0, {"outage": 1})
    assert len({w[1] for w in s.door.who}) == 3 and len(_rows(s.w)) == 4 - lost
    calls = len(s.door.calls)
    assert _tick(s).requests == 0 and len(s.door.calls) == calls, "one waits, and nothing is left"
    s.door.before, s.door.down = None, False
    s.clock.now += sweep.OUTAGE_WAIT_S
    _tick(s)
    assert len(_rows(s.w)) == 4


def test_r8_two_owners_in_a_row_with_no_answer_stop_the_whole_org(owners) -> None:
    """Each owner of the org then waits, so an outage takes 4 requests in each wait, with any number
    of owners. Mutation: ``MAX_SILENT_IN_A_ROW = 9`` -> red. Mutation: give the wait to the last
    owner only -> red."""
    s = owners
    s.door.down = True
    for wait in (1, 2):
        assert _tick(s).stops == {"outage": 2}
        for _ in range(3):
            assert _tick(s).stops == {}
        assert len(s.door.calls) == 4 * wait and _rows(s.w) == {}
        s.clock.now += sweep.OUTAGE_WAIT_S


def test_r8_an_answer_between_two_refused_owners_starts_the_count_again(owners) -> None:
    """The first and the third owner get no answer. Mutation: drop ``silent = 0`` -> red, because the
    second owner then waits too."""
    s = owners

    async def before(_texts: list[str]) -> None:
        order = list(dict.fromkeys(who for _, who, _ in s.door.who))
        s.door.down = order.index(s.door.who[-1][1]) != 1

    s.door.before = before
    assert _tick(s).stops == {"outage": 2}
    order = list(dict.fromkeys(who for _, who, _ in s.door.who))
    assert len(order) == 3
    assert {who for _, who in sweep._outage_until} == {order[0], order[2]}


@pytest.mark.parametrize(("bound", "calls"), [("stop", 1), ("time", 1), ("requests", 3)])
def test_r8_each_bound_ends_the_requests_of_an_org(s, bound: str, calls: int) -> None:
    """Each request holds one text here. Mutation: drop one of the three tests of ``_ask`` -> red
    for its case."""
    w = s.w

    async def more() -> None:
        for n in range(4):
            await _add(w, title=f"text {n}")

    async def before(_texts: list[str]) -> None:
        if bound == "stop":
            sweep._stopping.set()
        elif bound == "time":
            s.clock.now += sweep.ORG_SEND_S

    _run(w, more)
    s.patch.setattr(embed_door, "BATCH", 1)
    if bound == "requests":
        s.patch.setattr(sweep, "TICK_REQUESTS", calls)
    s.door.before = before
    try:
        done = _soon(s)
    finally:
        sweep._stopping.clear()
    assert done.stops == {"bound": 1} and len(s.door.calls) == done.embedded == calls
    s.door.before = None
    for _ in range(3):
        _soon(s)
    assert len(_rows(w)) == 6, "no text is lost"


def test_r8_a_field_with_many_values_sends_nothing(s) -> None:
    """The live manifest names the field, and its stored spec holds a list. Mutation: drop the
    ``many`` test of ``_VECTOR_FIELD`` -> red."""
    w = s.w
    _admin(w, "UPDATE studio_object_fields SET spec = jsonb_set(spec, '{many}', 'true') "
              "WHERE key = 'title' AND object_id = CAST(:o AS uuid)", o=w.inv)
    assert _tick(s).requests == 0 and s.door.calls == [] and _rows(w) == {}
