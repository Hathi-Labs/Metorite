"""The routes of the save history of a Studio draft, on a real database (R8).

Spec: ``project-docs/specs/ai_studio_rows/G17.md``, section "Routes (task
5293)". Code: ``list_draft_revisions``, ``get_draft_revision`` and
``revert_draft_revision`` of ``gateway/routes/studio/packages.py``, over
``packages_store.list_revisions``, ``get_revision`` and
``revert_to_revision``. Migration: the file that creates
``studio_draft_revisions`` (596 at merge). This suite finds it by CONTENT,
never by number (R1). The hermetic half is ``test_studio_revision_routes.py``.

Each member holds a REAL system role of org A, seeded by the real
``provision_org_roles``. The revert asks the real resolver
(``studio/access.members_holding_studio``), and the store calls the real gate
(``code_right.code_refusal``). Each statement runs on a phase-4 promoted
scratch database as the non-privileged app role, so FORCE RLS binds.

Run (a PRIVATE ladder database, one R8 suite at a time, because the
``promoted`` fixture drops ``<db>_h3rls``)::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_studio_revision_routes_r8.py -v -rs

Without the database every test here SKIPS, and the run reads green. A skip
is not a pass. ``tests/fences.json`` names this file in ``must_run``.

**Acceptance (G17 routes).**

a. Three saves give three revisions, newest first, with their authors.
b. A revert gives a new revision with ``restores``, and the draft equals the
   old revision. It writes one audit row.
c. A member of the same org who is not the owner gets 404 on the list, the
   read and the revert. The store writes nothing.
d. A member with no code right who reverts to a revision with files gets
   403. The store writes nothing.
e. With the flag off for the org, each route gives 404.
f. Org B cannot read or revert a package of org A.
g. A stale ``based_on`` gives 409 ``draft_changed``, and no ``based_on``
   gives 422 ``based_on_required``. Each writes nothing.
h. A ``seq`` of app X sent through app Y gives 404.
i. A revert that removes a published record type with records gives 409
   ``revert_drops_live`` and writes nothing. A revert that brings back a
   type that the draft lacks passes (the rule of the G5 undo).
j. A stale ``files_based_on`` after a save of the files only gives 409
   ``draft_changed`` and writes nothing. A fresh one passes (task 5361).
l. ``files_based_on`` = ``EMPTY_FILES_SHA`` on a draft with no files
   passes. After a save of files, the same value gives 409 ``draft_changed``
   and writes nothing (task 5361).
k. A revert that newly removes a published FIELD with records gives 409
   ``revert_drops_live`` and writes nothing (task 5361).

**The mutations (R7), run on 2026-12-05.** Each is in the hermetic half too.

* Drop the ``revisions_allowed`` check of the revert. ``test_r8_e`` goes red.
* Make ``based_on`` optional on a revert. ``test_r8_g`` goes red.
* Drop the ``_check_keeps_live`` call of ``revert_to_revision``.
  ``test_r8_i`` goes red. No hermetic test sees this one.
* Drop the ``files_expected_hash`` check of ``revert_to_revision``.
  ``test_r8_j`` goes red.
"""

from __future__ import annotations

import asyncio
import copy
import json
import uuid
from collections.abc import Awaitable, Callable
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_auth import UserContext, UserRole, build_access
from acb_common import get_settings
from acb_common.db import bind_tenant, release_tenant, tenant_session
from acb_common.studio_access import Viewer
from fastapi import HTTPException
from gateway.routes.projects.core import ACTOR_VIA
from gateway.routes.studio import packages
from gateway.routes.studio.actions import NOT_FOUND
from gateway.studio import code_right, objects_store
from sqlalchemy import text

from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

_ROOT = Path(__file__).resolve().parents[2]
_MIGRATION = next(
    p for p in (_ROOT / "infra" / "postgres").glob("*.sql")
    if "CREATE TABLE IF NOT EXISTS studio_draft_revisions" in p.read_text(encoding="utf-8"))

TAG = uuid.uuid4().hex[:8]
DOMAIN = "stug17r.test"

#: The people of org A: a key and the system role. Each is active.
PEOPLE = {"admin": "admin", "ana": "member", "bob": "member", "out": "member"}


def _email(key: str) -> str:
    return f"{key}.{TAG}@{DOMAIN}"


@pytest.fixture(scope="module")
def world(promoted):  # noqa: F811 — a fixture
    p = promoted
    a, b = p.org_a, p.org_b
    with p.admin_engine.begin() as c:
        c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": a})
        c.execute(text("SELECT provision_org_roles(:o)"), {"o": a})
        roles = {str(slug): str(rid) for slug, rid in c.execute(text(
            "SELECT slug, id FROM org_role WHERE organization_id = CAST(:o AS uuid)"),
            {"o": a}).all()}
        for key, role in PEOPLE.items():
            uid = c.execute(text(
                "INSERT INTO app_user (email, display_name, role, status, organization_id) "
                "VALUES (:e, :e, 'employee', 'active', CAST(:o AS uuid)) RETURNING id"),
                {"e": _email(key), "o": a}).scalar()
            c.execute(text(
                "INSERT INTO user_role (user_id, role_id, organization_id) "
                "VALUES (:u, CAST(:r AS uuid), CAST(:o AS uuid))"),
                {"u": uid, "r": roles[role], "o": a})
    yield SimpleNamespace(p=p, a=a, b=b)
    with p.admin_engine.begin() as c:
        ids = [str(r[0]) for r in c.execute(text(
            "SELECT id FROM apps WHERE owner_email LIKE :t"), {"t": f"%.{TAG}@{DOMAIN}"}).all()]
        for table, col in (("app_audit", "app_id"), ("studio_objects", "package_id"),
                           ("app_versions", "app_id"), ("studio_draft_revisions", "app_id")):
            c.execute(text(f"DELETE FROM {table} WHERE {col} = ANY(CAST(:ids AS uuid[]))"),
                      {"ids": ids})
        c.execute(text("DELETE FROM apps WHERE owner_email LIKE :t"), {"t": f"%.{TAG}@{DOMAIN}"})
        c.execute(text("DELETE FROM org_settings WHERE key = :k AND organization_id = ANY("
                       "CAST(:orgs AS uuid[]))"), {"k": code_right.SETTING_KEY, "orgs": [a, b]})
        c.execute(text("DELETE FROM app_user WHERE email LIKE :t"), {"t": f"%.{TAG}@{DOMAIN}"})


@pytest.fixture(autouse=True)
def _each(world: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    """Both flags open every org. The code setting starts with ana and bob as
    the writers, not paused."""
    import acb_auth.access as access_mod

    monkeypatch.setenv("IDENTITY_CUTOVER", "1")
    monkeypatch.delenv("ACCESS_LEGACY_FALLBACK", raising=False)
    monkeypatch.setattr(access_mod, "_tables_missing", False)
    monkeypatch.setattr(get_settings(), "studio_orgs", "*")
    monkeypatch.setattr(get_settings(), "studio_revisions_orgs", "*")
    access_mod.invalidate()
    with world.p.admin_engine.begin() as c:
        c.execute(text("DELETE FROM org_settings WHERE key = :k AND organization_id = ANY("
                       "CAST(:orgs AS uuid[]))"),
                  {"k": code_right.SETTING_KEY, "orgs": [world.a, world.b]})
    _run(world, lambda: _writers(world, "ana", "bob"))


async def _writers(world: Any, *keys: str) -> None:
    async with tenant_session(world.a) as db:
        await code_right.save_writers(db, writers=[_email(k) for k in keys], by=_email("admin"))


def _run(world: Any, fn: Callable[[], Awaitable[Any]]) -> Any:
    async def go() -> Any:
        async with tenant_engine_scope(world.p.app_url.render_as_string(hide_password=False)):
            return await fn()
    return asyncio.run(go())


def _assert_non_priv(app_eng: Any) -> None:
    with app_eng.connect() as c:
        role = c.execute(text(
            "SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user")).first()
    assert role is not None and not role[0] and not role[1], "RLS is bypassed"


class _Request:
    """The parts of a request that a body handler reads."""

    def __init__(self, payload: Any = None) -> None:
        self._raw = b"" if payload is None else json.dumps(payload).encode("utf-8")
        self.method, self.headers = "PUT", {}
        self.query_params: dict[str, str] = {}
        self.url = SimpleNamespace(path="/studio/packages")

    async def stream(self) -> Any:
        yield self._raw


def _user(key: str, org: str) -> UserContext:
    return UserContext(email=_email(key), role=UserRole.EMPLOYEE,
                       access=build_access(["feature:studio"]), organization_id=org)


def _manifest(mid: str, name: str = "Visits") -> dict[str, Any]:
    return {
        "studio": 1, "id": mid, "name": name, "purpose": "Track install visits.",
        "objects": [{"name": "visit", "fields": [{"key": "site", "type": "text"}]}],
        "actions": [{"id": "find", "uses": "object:visit.list"},
                    *({"id": f"visit_{v}", "uses": f"object:visit.{v}"}
                      for v in ("get", "create", "update", "delete"))],
    }


def _with_trip(manifest: dict[str, Any]) -> dict[str, Any]:
    out = copy.deepcopy(manifest)
    out["objects"].append({"name": "trip", "fields": [{"key": "note", "type": "text"}]})
    return out


async def _call(user: UserContext, fn: Callable[..., Awaitable[Any]], **kwargs: Any) -> Any:
    """Call a real handler with the org of *user* bound, as the auth layer
    does. Answers the result, or the HTTPException."""
    token = bind_tenant(user.organization_id)
    try:
        return await fn(user=user, **kwargs)
    except HTTPException as exc:
        return exc
    finally:
        release_tenant(token)


async def _create(user: UserContext) -> tuple[str, str]:
    mid = f"g17r{TAG}-{uuid.uuid4().hex[:6]}"
    made = await _call(user, packages.create_package, request=_Request(_manifest(mid)))
    assert not isinstance(made, HTTPException), made.detail
    return str(made["package"]["id"]), mid


async def _save(user: UserContext, pid: str, manifest: dict[str, Any]) -> dict[str, Any]:
    got = await _call(user, packages.save_draft, package_id=pid, request=_Request(manifest))
    assert not isinstance(got, HTTPException), got.detail
    return got


async def _hash(user: UserContext, pid: str) -> str:
    got = await _call(user, packages.get_package, package_id=pid)
    assert not isinstance(got, HTTPException), got.detail
    return str(got["package"]["manifest_hash"])


async def _list(user: UserContext, pid: str, before: str | None = None) -> Any:
    return await _call(user, packages.list_draft_revisions, package_id=pid, before=before)


async def _read(user: UserContext, pid: str, seq: int) -> Any:
    return await _call(user, packages.get_draft_revision, package_id=pid, seq=str(seq))


async def _revert(user: UserContext, pid: str, seq: int, based_on: str | None,
                  files_based_on: str | None = None) -> Any:
    return await _call(user, packages.revert_draft_revision, package_id=pid, seq=str(seq),
                       based_on=based_on, files_based_on=files_based_on)


def _state(world: Any, pid: str) -> tuple[Any, ...]:
    """What a refusal must not change: the revisions, the draft, its files and
    the audit rows of a revert. Read as the admin, past RLS."""
    with world.p.admin_engine.connect() as c:
        revisions = c.execute(text(
            "SELECT count(*), max(seq) FROM studio_draft_revisions "
            "WHERE app_id = CAST(:p AS uuid)"), {"p": pid}).one()
        draft = c.execute(text(
            "SELECT manifest::text, draft_files_sha256, updated_at FROM apps "
            "WHERE id = CAST(:p AS uuid)"), {"p": pid}).one()
        audits = c.execute(text(
            "SELECT count(*) FROM app_audit WHERE app_id = CAST(:p AS uuid) "
            "AND detail->>'op' = 'package.revert'"), {"p": pid}).scalar()
    return tuple(revisions), tuple(draft), audits


def _refused(got: Any, status: int, code: str | None = None) -> None:
    assert isinstance(got, HTTPException), got
    assert got.status_code == status, got.detail
    if code is not None:
        assert got.detail["code"] == code, got.detail


# ── a. The list ───────────────────────────────────────────────────────────


def test_r8_a_three_saves_list_newest_first_with_their_authors(world, app_engine) -> None:  # noqa: F811
    _assert_non_priv(app_engine)
    assert _MIGRATION.name.endswith("_studio_draft_revisions.sql")
    ana = _user("ana", world.a)

    async def go() -> Any:
        pid, mid = await _create(ana)
        await _save(ana, pid, _manifest(mid, "Visits two"))
        await _save(ana, pid, _manifest(mid, "Visits three"))
        token = ACTOR_VIA.set("chat:studio")
        try:
            await _save(ana, pid, _manifest(mid, "Visits four"))
        finally:
            ACTOR_VIA.reset(token)
        return pid, await _list(ana, pid), await _list(ana, pid, before="3"), await _read(ana, pid, 3)

    _pid, page, older, one = _run(world, go)
    rows = page["revisions"]
    assert [r["seq"] for r in rows] == [4, 3, 2, 1]
    assert [r["author_kind"] for r in rows] == ["mira", "member", "member", "member"]
    assert [r["author"] for r in rows] == ["mira", _email("ana"), _email("ana"), _email("ana")]
    assert all(r["on_behalf_of"] == _email("ana") for r in rows)
    assert all("manifest" not in r and "diff" not in r for r in rows)
    assert page["next_before"] is None
    assert [r["seq"] for r in older["revisions"]] == [2, 1]
    assert one["revision"]["manifest"]["name"] == "Visits three"
    assert "Visits three" in one["revision"]["diff"]


# ── b. The revert ─────────────────────────────────────────────────────────


def test_r8_b_a_revert_adds_a_revision_and_the_draft_equals_the_old_one(world) -> None:
    ana = _user("ana", world.a)

    async def go() -> Any:
        pid, mid = await _create(ana)
        await _save(ana, pid, _manifest(mid, "Visits two"))
        first = await _read(ana, pid, 1)
        done = await _revert(ana, pid, 1, await _hash(ana, pid))
        draft = await _call(ana, packages.get_package, package_id=pid)
        return pid, first, done, draft, await _list(ana, pid)

    pid, first, done, draft, page = _run(world, go)
    assert not isinstance(done, HTTPException), done.detail
    assert done["revision"]["seq"] == 3 and done["revision"]["restores"] == 1
    assert done["revision"]["author_kind"] == "member"
    assert draft["package"]["manifest"] == first["revision"]["manifest"]
    assert draft["package"]["manifest_hash"] == first["revision"]["manifest_hash"]
    assert [r["seq"] for r in page["revisions"]] == [3, 2, 1]
    assert _state(world, pid)[2] == 1


# ── c. A member who is not the owner ──────────────────────────────────────


def test_r8_c_a_member_who_is_not_the_owner_gets_404_and_writes_nothing(world) -> None:
    ana, bob = _user("ana", world.a), _user("bob", world.a)

    async def go() -> Any:
        pid, mid = await _create(ana)
        await _save(ana, pid, _manifest(mid, "Visits two"))
        based_on = await _hash(ana, pid)
        before = _state(world, pid)
        got = (await _list(bob, pid), await _read(bob, pid, 1),
               await _revert(bob, pid, 1, based_on))
        return pid, before, got

    pid, before, got = _run(world, go)
    for answer in got:
        _refused(answer, 404)
        assert answer.detail == NOT_FOUND
    assert _state(world, pid) == before


# ── d. The code right ─────────────────────────────────────────────────────


def test_r8_d_a_member_with_no_code_right_cannot_revert_to_files(world) -> None:
    out = _user("out", world.a)
    app = {"screens/App.tsx": "export default function App() { return null }\n"}

    async def go() -> Any:
        await _writers(world, "ana", "bob", "out")
        pid, _mid = await _create(out)
        saved = await _call(out, packages.save_draft_files, package_id=pid,
                            request=_Request(app), based_on=None)
        assert not isinstance(saved, HTTPException), saved.detail
        cleared = await _call(out, packages.save_draft_files, package_id=pid,
                              request=_Request({}), based_on=saved["draft_files_sha256"])
        assert not isinstance(cleared, HTTPException), cleared.detail
        await _writers(world, "ana", "bob")
        page = await _list(out, pid)
        with_files = next(r["seq"] for r in page["revisions"] if r["files_sha256"]
                          and r["files_sha256"] == saved["draft_files_sha256"])
        before = _state(world, pid)
        got = await _revert(out, pid, with_files, await _hash(out, pid))
        return pid, before, got

    pid, before, got = _run(world, go)
    _refused(got, 403, "code_off")
    assert _state(world, pid) == before


# ── e. The flag ───────────────────────────────────────────────────────────


def test_r8_e_each_route_is_404_with_the_flag_off(world, monkeypatch) -> None:
    ana = _user("ana", world.a)

    async def setup() -> Any:
        pid, mid = await _create(ana)
        await _save(ana, pid, _manifest(mid, "Visits two"))
        return pid, await _hash(ana, pid)

    pid, based_on = _run(world, setup)
    before = _state(world, pid)
    monkeypatch.setattr(get_settings(), "studio_revisions_orgs", str(uuid.uuid4()))

    async def go() -> Any:
        return (await _list(ana, pid), await _read(ana, pid, 1),
                await _revert(ana, pid, 1, based_on))

    for answer in _run(world, go):
        _refused(answer, 404)
        assert answer.detail == NOT_FOUND
    assert _state(world, pid) == before


# ── f. Two orgs ───────────────────────────────────────────────────────────


def test_r8_f_org_b_cannot_read_or_revert_a_package_of_org_a(world) -> None:
    ana_a, ana_b = _user("ana", world.a), _user("ana", world.b)

    async def go() -> Any:
        pid, mid = await _create(ana_a)
        await _save(ana_a, pid, _manifest(mid, "Visits two"))
        based_on = await _hash(ana_a, pid)
        before = _state(world, pid)
        got = (await _list(ana_b, pid), await _read(ana_b, pid, 1),
               await _revert(ana_b, pid, 1, based_on))
        return pid, before, got

    pid, before, got = _run(world, go)
    for answer in got:
        _refused(answer, 404)
        assert answer.detail == NOT_FOUND
    assert _state(world, pid) == before


# ── g. based_on ───────────────────────────────────────────────────────────


def test_r8_g_a_stale_or_missing_based_on_writes_nothing(world) -> None:
    ana = _user("ana", world.a)

    async def go() -> Any:
        pid, mid = await _create(ana)
        stale = await _hash(ana, pid)
        await _save(ana, pid, _manifest(mid, "Visits two"))
        before = _state(world, pid)
        return pid, before, await _revert(ana, pid, 1, stale), await _revert(ana, pid, 1, None)

    pid, before, stale, missing = _run(world, go)
    _refused(stale, 409, "draft_changed")
    _refused(missing, 422, "based_on_required")
    assert _state(world, pid) == before


# ── h. A revision of another app ──────────────────────────────────────────


def test_r8_h_a_seq_of_app_x_through_app_y_is_404(world) -> None:
    ana = _user("ana", world.a)

    async def go() -> Any:
        x, xmid = await _create(ana)
        await _save(ana, x, _manifest(xmid, "Visits two"))
        await _save(ana, x, _manifest(xmid, "Visits three"))
        y, _ = await _create(ana)
        before = _state(world, y)
        got = (await _read(ana, y, 3), await _revert(ana, y, 3, await _hash(ana, y)))
        return y, before, got, await _read(ana, x, 3)

    y, before, got, own = _run(world, go)
    for answer in got:
        _refused(answer, 404)
        assert answer.detail == NOT_FOUND
    assert _state(world, y) == before
    assert own["revision"]["seq"] == 3


# ── i. The rule of the G5 undo ────────────────────────────────────────────


def test_r8_i_a_revert_that_drops_a_published_type_with_records_writes_nothing(world) -> None:
    ana = _user("ana", world.a)

    async def go() -> Any:
        pid, mid = await _create(ana)
        await _save(ana, pid, _with_trip(_manifest(mid)))
        published = await _call(ana, packages.publish, package_id=pid,
                                request=_Request({"notes": ""}))
        assert not isinstance(published, HTTPException), published.detail
        async with tenant_session(world.a) as db:
            trip = await objects_store.get_object_by_name(db, "trip", package_id=pid)
            assert trip is not None
            made = await objects_store.create_record(
                db, _email("ana"), trip.id, {"note": "Pune"}, package_id=pid,
                viewer=Viewer(_email("ana")))
            assert made is not None
        before = _state(world, pid)
        refused = await _revert(ana, pid, 1, await _hash(ana, pid))
        after_refusal = _state(world, pid)
        # The draft drops trip by a save. Then a revert that brings trip back
        # removes nothing that the draft holds, so it passes.
        await _save(ana, pid, _manifest(mid, "Visits two"))
        page = await _list(ana, pid)
        with_trip = next(r["seq"] for r in page["revisions"] if r["seq"] == 2)
        back = await _revert(ana, pid, with_trip, await _hash(ana, pid))
        return before, refused, after_refusal, back

    before, refused, after_refusal, back = _run(world, go)
    _refused(refused, 409, "revert_drops_live")
    assert [(p["kind"], p["object"]) for p in refused.detail["problems"]] == [
        ("object_removed", "trip")]
    assert after_refusal == before
    assert not isinstance(back, HTTPException), back.detail
    assert back["revision"]["restores"] == 2


# ── j. files_based_on (task 5361) ─────────────────────────────────────────


def test_r8_j_a_stale_files_based_on_after_a_files_save_writes_nothing(world) -> None:
    ana = _user("ana", world.a)
    one = {"screens/App.tsx": "export default function App() { return null }\n"}
    two = {"screens/App.tsx": "export default function App() { return 'two' }\n"}

    async def go() -> Any:
        pid, _mid = await _create(ana)
        first = await _call(ana, packages.save_draft_files, package_id=pid,
                            request=_Request(one), based_on=None)
        assert not isinstance(first, HTTPException), first.detail
        # A save of the files only: the manifest hash does not move.
        second = await _call(ana, packages.save_draft_files, package_id=pid,
                             request=_Request(two), based_on=first["draft_files_sha256"])
        assert not isinstance(second, HTTPException), second.detail
        page = await _list(ana, pid)
        target = next(r["seq"] for r in page["revisions"]
                      if r["files_sha256"] == first["draft_files_sha256"])
        based_on = await _hash(ana, pid)
        before = _state(world, pid)
        stale = await _revert(ana, pid, target, based_on, first["draft_files_sha256"])
        after = _state(world, pid)
        fresh = await _revert(ana, pid, target, based_on, second["draft_files_sha256"])
        files = await _call(ana, packages.get_draft_files, package_id=pid)
        return before, stale, after, fresh, target, first, files

    before, stale, after, fresh, target, first, files = _run(world, go)
    _refused(stale, 409, "draft_changed")
    assert after == before
    assert not isinstance(fresh, HTTPException), fresh.detail
    assert fresh["revision"]["restores"] == target
    assert files["draft_files_sha256"] == first["draft_files_sha256"]


# ── l. A read of no files (task 5361) ─────────────────────────────────────


def test_r8_l_empty_files_sha_passes_with_no_files_and_is_stale_after_a_save(world) -> None:
    from gateway.studio import packages_store as store

    ana = _user("ana", world.a)
    app = {"screens/App.tsx": "export default function App() { return null }\n"}

    async def go() -> Any:
        pid, mid = await _create(ana)
        await _save(ana, pid, _manifest(mid, "Visits two"))
        read = await _call(ana, packages.get_draft_files, package_id=pid)
        assert read["draft_files_sha256"] is None
        ok = await _revert(ana, pid, 1, await _hash(ana, pid), store.EMPTY_FILES_SHA)
        # Tab B saves files. Tab A still holds a read of no files.
        saved = await _call(ana, packages.save_draft_files, package_id=pid,
                            request=_Request(app), based_on=None)
        assert not isinstance(saved, HTTPException), saved.detail
        before = _state(world, pid)
        stale = await _revert(ana, pid, 2, await _hash(ana, pid), store.EMPTY_FILES_SHA)
        return ok, before, stale, _state(world, pid)

    ok, before, stale, after = _run(world, go)
    assert not isinstance(ok, HTTPException), ok.detail
    assert ok["revision"]["restores"] == 1
    _refused(stale, 409, "draft_changed")
    assert after == before


# ── k. A published field ──────────────────────────────────────────────────


def test_r8_k_a_revert_that_drops_a_published_field_with_records_writes_nothing(world) -> None:
    ana = _user("ana", world.a)

    async def go() -> Any:
        pid, mid = await _create(ana)
        wider = _manifest(mid)
        wider["objects"][0]["fields"].append({"key": "kind", "type": "text"})
        await _save(ana, pid, wider)
        published = await _call(ana, packages.publish, package_id=pid,
                                request=_Request({"notes": ""}))
        assert not isinstance(published, HTTPException), published.detail
        async with tenant_session(world.a) as db:
            visit = await objects_store.get_object_by_name(db, "visit", package_id=pid)
            assert visit is not None
            made = await objects_store.create_record(
                db, _email("ana"), visit.id, {"site": "Pune", "kind": "survey"},
                package_id=pid, viewer=Viewer(_email("ana")))
            assert made is not None
        before = _state(world, pid)
        refused = await _revert(ana, pid, 1, await _hash(ana, pid))
        return before, refused, _state(world, pid)

    before, refused, after = _run(world, go)
    _refused(refused, 409, "revert_drops_live")
    assert [(p["kind"], p["object"], p["field"]) for p in refused.detail["problems"]] == [
        ("field_removed", "visit", "kind")]
    # The draft and the revision count are as they were.
    assert after == before
