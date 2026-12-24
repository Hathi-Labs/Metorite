"""D22b-1: a comment is a record of a declared notes object, on a real database (R8).

Spec: ``project-docs/specs/ai_studio_rows/D22.md`` section D22b-1 (task 2366,
owner decision L and answer 744a80e5 on task 5064). Code:
``gateway/studio/objects_store.py`` (``_refuse_filled_keys``, ``_fill_notes``,
``_check_note_parents``), the door ``gateway/routes/studio/invoke.py``, the
logic apply step and ``gateway/package_host/viewer.py``. The hermetic half is
``test_studio_notes.py``.

The real store and handlers run on a phase-4 promoted scratch database, as
the non-privileged app role, so FORCE RLS binds. Run it on a PRIVATE ladder
database, one R8 suite at a time, because the ``promoted`` fixture drops
``<db>_h3rls``::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_studio_notes_r8.py -v -rs

Without the database every test here SKIPS, and the run reads green. A skip
is not a pass.

**Acceptance.**

a. Member A posts a note. The store fills ``author`` with A and ``at`` with
   the database clock, which equals ``created_at``.
b. Member B reads the note with author A, and an install viewer reads it too.
c. Org B sees nothing of org A.
d. ``on`` cannot name a record of another package, of another org, or no record.
e. A sent ``author`` or ``at`` is refused at the store, the door (422) and the
   logic apply step. An update and a delete of a note are refused.
f. Fix round 1 (F1). A publish that adds a filled field to a stored object is
   409 ``fill_added``, so old records never read as notes.
"""

from __future__ import annotations

import uuid
from datetime import UTC
from types import SimpleNamespace
from typing import Any

import pytest
from acb_common import get_settings
from acb_common.db import bind_tenant, release_tenant, tenant_session
from acb_common.studio_access import Viewer
from acb_common.studio_manifest import validate_manifest
from fastapi import HTTPException
from gateway.package_host import viewer as host_viewer
from gateway.routes.studio import invoke
from gateway.studio import logic, objects_store, packages_store
from gateway.studio.objects_store import Write
from pydantic import BaseModel, ConfigDict
from sqlalchemy import text

from tests.unit.test_studio_draft_live_r8 import go_live
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_studio_action_door_r8 import (
    DIRECT_KEY,
    _headers,
    _Request,
    _run,
    _user,
)
from tests.unit.test_studio_package_delete_r8 import _call

pytestmark = _DB_GATE

TAG = uuid.uuid4().hex[:8]
ANA = f"ana.{TAG}@d22b.test"
BEN = f"ben.{TAG}@d22b.test"
_SLUG_LIKE = f"d22b{TAG}-%"
NOTER = "test_noter"


def _objects() -> list[dict[str, Any]]:
    return [
        {"name": "ticket", "fields": [{"key": "title", "type": "text", "required": True}]},
        {"name": "comment", "notes_of": "ticket", "append_only": True, "fields": [
            {"key": "on", "type": "relation", "to": "ticket", "hot": True, "required": True},
            {"key": "body", "type": "longText", "required": True},
            {"key": "author", "type": "person", "hot": True, "fill": "author"},
            {"key": "at", "type": "datetime", "hot": True, "fill": "created"},
        ]},
    ]


def _manifest(mid: str) -> dict[str, Any]:
    return {
        "studio": 1, "id": mid, "name": "Help desk", "purpose": "Track tickets.",
        "objects": _objects(),
        "actions": [
            {"id": "list_comments", "uses": "object:comment.list"},
            {"id": "post_comment", "uses": "object:comment.create"},
            {"id": "note_by_module", "uses": f"logic:{NOTER}"},
        ],
    }


class NoteInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    on: str
    body: str
    author: str | None = None


async def _note(inp: NoteInput, reader: Any) -> list[logic.ProposedWrite]:
    data: dict[str, Any] = {"on": {"id": inp.on}, "body": inp.body}
    if inp.author is not None:
        data["author"] = inp.author
    return [logic.ProposedWrite(object="comment", op="create", data=data)]


def _noter() -> logic.LogicModule:
    return logic.LogicModule(
        name=NOTER, input_model=NoteInput, reads=frozenset(),
        writes=frozenset({("comment", "create")}), run=_note, title="Note")


async def _package(org: str, mid: str) -> tuple[str, dict[str, str]]:
    """A draft package of Ana, synced as a publish syncs."""
    manifest = _manifest(mid)
    async with tenant_session(org) as db:
        made = await packages_store.create_package(db, ANA, manifest,
                                                   author=packages_store.NO_HISTORY)
        await go_live(db, ANA, made.id)
        await objects_store.sync_objects(db, ANA, package_id=made.id, objects=manifest["objects"])
        ids = {o.name: o.id for o in await objects_store.list_objects(db, made.id)}
    return made.id, ids


async def _batch(org: str, pid: str, writes: list[Write], who: str = ANA) -> Any:
    async with tenant_session(org) as db:
        return await objects_store.apply_writes(db, who, package_id=pid, writes=writes,
                                                viewer=Viewer(who))


async def _ticket(org: str, pid: str, oid: str, title: str) -> str:
    [rec] = await _batch(org, pid, [Write("create", oid, data={"title": title})])
    return rec.id


async def _door(org: str, pid: str, action: str, payload: Any) -> tuple[int, Any]:
    """The real door, with a signed direct call of Ana: the path of a form and
    of the chat."""
    path = f"/studio/apps/{pid}/actions/{action}"
    request = _Request(payload, headers=_headers(pid, action, ANA), path=path)
    token = bind_tenant(org)
    try:
        return 200, await invoke.invoke_action(pid, action, request=request,
                                               user=_user(org, ANA))
    except HTTPException as exc:
        return exc.status_code, exc.detail
    finally:
        release_tenant(token)


@pytest.fixture
def world(promoted, monkeypatch):  # noqa: F811
    """Org A: package 1 of Ana with ``ticket`` and ``comment``, one ticket.
    Package 2 of Ana with the same objects, one ticket. Org B: one package of
    its own, one ticket."""
    p = promoted
    run = uuid.uuid4().hex[:6]
    monkeypatch.setattr(get_settings(), "studio_orgs", "*")
    monkeypatch.setattr(get_settings(), "studio_logic_orgs", p.org_a)
    monkeypatch.setattr(get_settings(), "studio_direct_key", DIRECT_KEY)
    monkeypatch.setitem(logic.MODULES, NOTER, _noter())
    invoke._IN_FLIGHT.clear()
    w = SimpleNamespace(p=p, a=p.org_a, b=p.org_b, mid=f"d22b{TAG}-{run}")

    async def setup() -> None:
        w.pkg, w.ids = await _package(w.a, f"{w.mid}-a")
        w.pkg2, w.ids2 = await _package(w.a, f"{w.mid}-c")
        w.pkgb, w.idsb = await _package(w.b, f"{w.mid}-b")
        w.t1 = await _ticket(w.a, w.pkg, w.ids["ticket"], "Printer")
        w.t2 = await _ticket(w.a, w.pkg2, w.ids2["ticket"], "Other app")
        w.tb = await _ticket(w.b, w.pkgb, w.idsb["ticket"], "Org B")

    _run(w, setup)
    yield w
    invoke._IN_FLIGHT.clear()
    with p.admin_engine.begin() as c:
        ids = [str(r[0]) for r in c.execute(text(
            "SELECT id FROM apps WHERE slug LIKE :t"), {"t": _SLUG_LIKE}).all()]
        for table, col in (("app_audit", "app_id"), ("studio_objects", "package_id"),
                           ("app_versions", "app_id")):
            c.execute(text(f"DELETE FROM {table} WHERE {col} = ANY(CAST(:ids AS uuid[]))"),
                      {"ids": ids})
        c.execute(text("DELETE FROM apps WHERE slug LIKE :t"), {"t": _SLUG_LIKE})


def _rows(w: Any, oid: str) -> list[tuple[Any, ...]]:
    with w.p.admin_engine.connect() as c:
        return [tuple(r) for r in c.execute(text(
            "SELECT id::text, data, created_by, created_at FROM studio_records "
            "WHERE object_id = CAST(:o AS uuid) ORDER BY created_at, id"), {"o": oid}).all()]


def _post(w: Any, body: str = "Paper jam", who: str = ANA, on: str | None = None) -> Any:
    data = {"on": {"id": on or w.t1}, "body": body}
    return _run(w, lambda: _batch(w.a, w.pkg, [Write("create", w.ids["comment"], data=data)],
                                  who=who))


def test_r8_the_manifest_passes_a2() -> None:
    assert validate_manifest(_manifest("helpdesk")) == []


# ── a. Member A posts ──────────────────────────────────────────────────────


def test_r8_member_a_posts_and_the_store_fills_the_author_and_the_time(world) -> None:
    w = world
    [rec] = _post(w)
    assert rec.data["author"] == ANA and rec.data["body"] == "Paper jam"
    [(rid, data, created_by, created_at)] = _rows(w, w.ids["comment"])
    assert rid == rec.id and data["author"] == ANA and created_by == ANA
    # The time is the database clock of the write: the created_at of the row.
    stamp = created_at.astimezone(UTC).replace(tzinfo=None)
    spec = "microseconds" if stamp.microsecond else "seconds"
    assert data["at"] == stamp.isoformat(timespec=spec) + "Z"
    # The hot rows serve a filter and a sort on the author and the time.
    with w.p.admin_engine.connect() as c:
        keys = {r[0] for r in c.execute(text(
            "SELECT field_key FROM studio_record_hot WHERE record_id = CAST(:r AS uuid)"),
            {"r": rid}).all()}
    assert keys == {"on", "author", "at"}


def test_r8_a_post_through_the_door_takes_the_author_from_the_session(world) -> None:
    w = world
    status, got = _run(w, lambda: _door(w.a, w.pkg, "post_comment",
                                        {"data": {"on": {"id": w.t1}, "body": "From a form"}}))
    assert status == 200, got
    [(_, data, _, _)] = _rows(w, w.ids["comment"])
    assert data["author"] == ANA and data["body"] == "From a form"


def test_r8_a_post_from_a_logic_module_takes_the_author_of_the_caller(world) -> None:
    w = world
    status, got = _run(w, lambda: _door(w.a, w.pkg, "note_by_module",
                                        {"on": w.t1, "body": "From a module"}))
    assert status == 200, got
    [(_, data, _, _)] = _rows(w, w.ids["comment"])
    assert data["author"] == ANA


# ── b. Member B reads it with author A ─────────────────────────────────────


def test_r8_member_b_reads_the_note_with_author_a(world) -> None:
    w = world
    [rec] = _post(w)

    async def read() -> Any:
        async with tenant_session(w.a) as db:
            got = await objects_store.get_record(db, w.ids["comment"], rec.id, package_id=w.pkg,
                                                 viewer=Viewer(BEN))
            page = await objects_store.query_records(
                db, package_id=w.pkg, object_id=w.ids["comment"], viewer=Viewer(BEN),
                filter=[{"field": "on", "op": "eq", "value": w.t1}])
        return got, page

    got, page = _run(w, read)
    assert got is not None and got.data["author"] == ANA
    assert [r.data["author"] for r in page.records] == [ANA]
    # An install viewer reads the record through `project_record`: the author stays.
    app = host_viewer.version_app(w.pkg, 1, _manifest(f"{w.mid}-a"))
    assert app is not None
    shown = app.project_record("comment", got)
    assert shown.data["author"] == ANA and (shown.created_by, shown.updated_by) == ("", "")


# ── c. Org B sees nothing ──────────────────────────────────────────────────


def test_r8_org_b_sees_nothing_of_org_a(world) -> None:
    w = world
    [rec] = _post(w)

    async def go() -> tuple[Any, int]:
        async with tenant_session(w.b) as db:
            got = await objects_store.get_record(db, w.ids["comment"], rec.id, package_id=w.pkg,
                                                 viewer=Viewer(ANA))
            seen = int((await db.execute(text(
                "SELECT count(*) FROM studio_records WHERE id = CAST(:r AS uuid)"),
                {"r": rec.id})).scalar_one())
        return got, seen

    assert _run(w, go) == (None, 0)
    with pytest.raises(objects_store.BatchError) as caught:
        _run(w, lambda: _batch(w.b, w.pkg, [Write("create", w.ids["comment"], data={
            "on": {"id": w.t1}, "body": "x"})]))
    assert isinstance(caught.value.cause, objects_store.RecordNotFound)
    assert len(_rows(w, w.ids["comment"])) == 1


# ── d. `on` names a record of the parent of this package ──────────────────


@pytest.mark.parametrize("which", ["other_package", "other_org", "no_record", "not_a_uuid",
                                   "a_note"])
def test_r8_on_cannot_name_a_record_outside_the_parent_of_this_package(world, which) -> None:
    w = world
    if which == "a_note":
        [first] = _post(w)
        target = first.id
    else:
        target = {"other_package": w.t2, "other_org": w.tb, "no_record": str(uuid.uuid4()),
                  "not_a_uuid": "abc"}[which]
    before = len(_rows(w, w.ids["comment"]))
    with pytest.raises(objects_store.BatchError) as caught:
        _post(w, on=target)
    cause = caught.value.cause
    assert isinstance(cause, objects_store.FieldError) and cause.field == "on"
    assert cause.message == "Field `on` names no `ticket` record of this app."
    assert target not in cause.message
    assert len(_rows(w, w.ids["comment"])) == before


def test_r8_the_door_refuses_a_note_on_another_package_with_422(world) -> None:
    w = world
    status, got = _run(w, lambda: _door(w.a, w.pkg, "post_comment",
                                        {"data": {"on": {"id": w.t2}, "body": "x"}}))
    assert status == 422 and got["code"] == "field_invalid", got
    assert [e["field"] for e in got["fieldErrors"]] == ["on"]
    assert _rows(w, w.ids["comment"]) == []


# ── e. A sent author or time, an update, a delete ─────────────────────────


@pytest.mark.parametrize("key", ["author", "at"])
def test_r8_the_store_refuses_a_sent_author_or_time(world, key) -> None:
    w = world
    value = BEN if key == "author" else "2020-01-01T00:00:00Z"
    with pytest.raises(objects_store.BatchError) as caught:
        _run(w, lambda: _batch(w.a, w.pkg, [Write("create", w.ids["comment"], data={
            "on": {"id": w.t1}, "body": "x", key: value})]))
    assert isinstance(caught.value.cause, objects_store.FieldError)
    assert caught.value.cause.field == key and value not in caught.value.cause.message
    assert _rows(w, w.ids["comment"]) == []


@pytest.mark.parametrize("key", ["author", "at"])
def test_r8_the_door_refuses_a_sent_author_or_time_with_422(world, key) -> None:
    w = world
    value = BEN if key == "author" else "2020-01-01T00:00:00Z"
    status, got = _run(w, lambda: _door(w.a, w.pkg, "post_comment", {"data": {
        "on": {"id": w.t1}, "body": "x", key: value}}))
    assert status == 422 and got["code"] == "field_invalid", got
    assert [e["field"] for e in got["fieldErrors"]] == [key]
    assert _rows(w, w.ids["comment"]) == []


def test_r8_the_logic_apply_step_refuses_a_sent_author(world) -> None:
    w = world
    status, got = _run(w, lambda: _door(w.a, w.pkg, "note_by_module",
                                        {"on": w.t1, "body": "x", "author": BEN}))
    assert status == 422, got
    assert "author" in str(got) and BEN not in str(got)
    assert _rows(w, w.ids["comment"]) == []


@pytest.mark.parametrize("op", ["update", "delete"])
def test_r8_a_note_never_changes_and_never_goes(world, op) -> None:
    w = world
    [rec] = _post(w)
    data = {"body": "edited"} if op == "update" else None
    with pytest.raises(objects_store.BatchError) as caught:
        _run(w, lambda: _batch(w.a, w.pkg, [Write(op, w.ids["comment"], rec.id, data)]))
    assert isinstance(caught.value.cause, objects_store.AppendOnly)
    [(_, kept, _, _)] = _rows(w, w.ids["comment"])
    assert kept["body"] == "Paper jam"


def test_r8_an_update_that_sends_the_author_is_refused_too(world) -> None:
    """The append-only refusal comes first, so the update names no field. A
    sent filled key on an update has its own refusal (hermetic half)."""
    w = world
    [rec] = _post(w)
    with pytest.raises(objects_store.BatchError) as caught:
        _run(w, lambda: _batch(w.a, w.pkg, [Write("update", w.ids["comment"], rec.id,
                                                  {"author": BEN})]))
    assert isinstance(caught.value.cause, objects_store.AppendOnly | objects_store.FieldError)
    [(_, kept, _, _)] = _rows(w, w.ids["comment"])
    assert kept["author"] == ANA


# ── f. Fix round 1 (F1): a filled field never joins a stored object ───────


def _remark_v1(mid: str) -> dict[str, Any]:
    """Version 1: a plain object ``remark``. Its ``on`` may name any id."""
    doc = _manifest(mid)
    doc["objects"] = [doc["objects"][0], {"name": "remark", "fields": [
        {"key": "on", "type": "relation", "to": "ticket", "hot": True, "required": True},
        {"key": "body", "type": "longText", "required": True}]}]
    doc["actions"] = [{"id": "list_remarks", "uses": "object:remark.list"},
                      {"id": "add_remark", "uses": "object:remark.create"}]
    return doc


def _remark_v2(v1: dict[str, Any]) -> dict[str, Any]:
    """Version 2: the same object turns into a notes object, with two new
    filled fields. A2 takes it, because A2 does not read the stored app."""
    doc = {**v1, "objects": [v1["objects"][0], {
        "name": "remark", "notes_of": "ticket", "append_only": True,
        "fields": [*v1["objects"][1]["fields"],
                   {"key": "author", "type": "person", "hot": True, "fill": "author"},
                   {"key": "at", "type": "datetime", "hot": True, "fill": "created"}]}]}
    assert validate_manifest(doc) == []
    return doc


@pytest.mark.parametrize("with_records", [True, False])
def test_r8_a_publish_cannot_add_a_filled_field_to_a_stored_object(world, with_records) -> None:
    """The verifier's case. Without the rule, the second publish passes, and the
    old remark reads as a note with no author, no time and an unchecked parent."""
    w = world
    v1 = _remark_v1(f"{w.mid}-r{int(with_records)}")
    v2 = _remark_v2(v1)

    async def go() -> tuple[Any, ...]:
        status, got = await _call("create_package", w.a, ANA, payload=v1)
        assert status in (200, 201), got
        pid = str(got["package"]["id"])
        first = await _call("publish", w.a, ANA, pid, payload={})
        if with_records:
            async with tenant_session(w.a) as db:
                obj = await objects_store.get_object_by_name(db, "remark", package_id=pid)
                assert obj is not None
                await objects_store.apply_writes(
                    db, ANA, package_id=pid, viewer=Viewer(ANA), writes=[Write(
                        "create", obj.id, data={"on": {"id": str(uuid.uuid4())}, "body": "old"})])
        saved = await _call("save_draft", w.a, ANA, pid, payload=v2)
        second = await _call("publish", w.a, ANA, pid, payload={})
        return pid, first, saved, second

    pid, first, saved, (status, got) = _run(w, go)
    assert first[0] == 200 and saved[0] == 200, (first, saved)
    assert status == 409, got
    assert [(p["kind"], p["object"], p["field"]) for p in got["problems"]] == [
        ("fill_added", "remark", "author"), ("fill_added", "remark", "at")]
    with w.p.admin_engine.connect() as c:
        keys = {str(r[0]) for r in c.execute(text(
            "SELECT f.key FROM studio_object_fields f JOIN studio_objects o ON o.id = f.object_id "
            "WHERE o.package_id = CAST(:p AS uuid) AND o.name = 'remark'"), {"p": pid}).all()}
        live = c.execute(text("SELECT live_version FROM apps WHERE id = CAST(:p AS uuid)"),
                         {"p": pid}).scalar_one()
    assert keys == {"on", "body"} and live == 1


def test_r8_sync_objects_refuses_a_filled_field_on_a_stored_object(world) -> None:
    """The store half, with no route: ``sync_objects`` and ``add_field``."""
    w = world
    v1 = _remark_v1(f"{w.mid}-s")
    v2 = _remark_v2(v1)

    async def go() -> Any:
        async with tenant_session(w.a) as db:
            made = await packages_store.create_package(db, ANA, v1,
                                                       author=packages_store.NO_HISTORY)
            await objects_store.sync_objects(db, ANA, package_id=made.id, objects=v1["objects"])
            obj = await objects_store.get_object_by_name(db, "remark", package_id=made.id)
            assert obj is not None
            try:
                await objects_store.sync_objects(db, ANA, package_id=made.id,
                                                 objects=v2["objects"])
            except objects_store.ObjectsOutOfSync as exc:
                kinds = [(p.kind, p.field) for p in exc.problems]
            else:
                kinds = []
            try:
                await objects_store.add_field(db, obj.id, v2["objects"][1]["fields"][2])
            except objects_store.ObjectStoreError as exc:
                refused = str(exc)
            else:
                refused = ""
        return kinds, refused

    kinds, refused = _run(w, go)
    assert kinds == [(objects_store.FILL_ADDED, "author"), (objects_store.FILL_ADDED, "at")]
    assert "new object" in refused
