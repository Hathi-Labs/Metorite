"""WS-STU G17b — a draft revision holds the files, on a real database (R8).

Spec: ``project-docs/specs/ai_studio_rows/G17b.md`` (task 4866). Code:
``gateway/studio/packages_store.py`` (``save_draft_files``,
``revert_to_revision``, ``rollback``, ``publish_version``) and the file
route of ``gateway/routes/studio/packages.py``. Migration: the file that adds
``studio_draft_revisions.files`` (600 at merge, 598 at build), found by CONTENT, never by
number (R1). The hermetic half is ``tests/unit/test_studio_draft_revisions.py``.

The world, the people, the code right and the route helpers come from
``test_studio_draft_files_r8.py`` (G8a). Each member holds a REAL system role,
the routes ask the real resolver, and the store calls the real gate. Each
statement runs on a phase-4 promoted scratch database as the non-privileged
app role, so FORCE RLS binds.

Run (a PRIVATE ladder database)::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_studio_draft_revisions_files_r8.py -v -rs

Without the database every test here SKIPS, and the run reads green. A skip
is not a pass. ``tests/fences.json`` names this file in ``must_run``.

**Acceptance (G17b).**

a. A file saved twice gives two revisions, and each holds its files. A save
   that changes only the files writes a revision.
b. A revert restores the files of its revision.
c. A publish after a files-only save names the new revision, and that
   revision holds the files of the version.
d. An authored rollback to a version with files writes a revision that holds
   the restored files. A rollback that the code-right gate refuses writes no
   revision.
e. The 2,000-file and the 5 MiB limits refuse a save, and it writes no
   revision.
f. A manifest save and a file save at once give two revisions in order, and
   the newest holds the full draft.
g. The migration adds two columns and a CHECK, and runs twice.
"""

from __future__ import annotations

import asyncio
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common.db import tenant_session
from acb_common.studio_manifest import manifest_hash
from fastapi import HTTPException
from gateway.routes.studio import packages
from gateway.studio import code_right
from gateway.studio import packages_store as store
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from tests.unit._tenant_ladder import _exec_file
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_studio_draft_files_r8 import (  # noqa: F401 - fixtures
    _ROOT,
    APP,
    _assert_non_priv,
    _call,
    _create,
    _each,
    _email,
    _manifest,
    _put,
    _Request,
    _run,
    _sha,
    _stored,
    _user,
    world,
)

pytestmark = _DB_GATE

_MIGRATION = next(
    p for p in (_ROOT / "infra" / "postgres").glob("*.sql")
    if "COMMENT ON COLUMN studio_draft_revisions.files IS" in p.read_text(encoding="utf-8"))

APP2 = {"screens/App.tsx": "export default function App() { return 2 }\n",
        "lib/util.ts": "export const one = 1\n"}


def _revs(w: Any, pid: str) -> list[dict[str, Any]]:
    """Every revision of a package, as the superuser, oldest first."""
    with w.p.admin_engine.connect() as c:
        rows = c.execute(text(
            "SELECT seq, author_kind, author, message, restores, manifest_hash, files, "
            "files_sha256, diff FROM studio_draft_revisions "
            "WHERE app_id = CAST(:i AS uuid) ORDER BY seq"), {"i": pid}).mappings().all()
    return [dict(r) for r in rows]


def _versions(w: Any, pid: str) -> list[dict[str, Any]]:
    with w.p.admin_engine.connect() as c:
        rows = c.execute(text(
            "SELECT version, draft_revision, files, files_sha256 FROM app_versions "
            "WHERE app_id = CAST(:i AS uuid) ORDER BY version"), {"i": pid}).mappings().all()
    return [dict(r) for r in rows]


def _mismatched(w: Any, pid: str) -> int:
    """The versions whose revision holds another manifest or other files."""
    with w.p.admin_engine.connect() as c:
        return int(c.execute(text(
            "SELECT count(*) FROM app_versions v JOIN studio_draft_revisions r "
            "ON r.app_id = v.app_id AND r.seq = v.draft_revision "
            "WHERE v.app_id = CAST(:i AS uuid) AND (r.manifest <> v.manifest "
            "OR COALESCE(r.files, '{}'::jsonb) <> COALESCE(v.files, '{}'::jsonb))"),
            {"i": pid}).scalar_one())


async def _manifest_of(user: Any, pid: str) -> dict[str, Any]:
    got = await _call(user, packages.get_package, package_id=pid)
    return dict(got["package"]["manifest"])


def test_r8_a_a_file_saved_twice_lists_two_revisions_with_their_files(
        world, app_engine) -> None:  # noqa: F811
    _assert_non_priv(app_engine)
    ana = _user("ana", world.a)

    async def go() -> Any:
        pid = await _create(ana)
        first = await _put(ana, pid, APP)
        await _put(ana, pid, APP2, based_on=first["draft_files_sha256"])
        async with tenant_session(world.a) as db:
            listed = await store.list_revisions(db, ana.email, pid)
            two = await store.get_revision(db, ana.email, pid, 2)
            three = await store.get_revision(db, ana.email, pid, 3)
        return pid, listed, two, three

    pid, listed, two, three = _run(world, go)
    assert [r.seq for r in listed] == [3, 2, 1]
    assert all(r.files is None for r in listed)
    assert [r.files_sha256 for r in listed] == [_sha(APP2), _sha(APP), store.EMPTY_FILES_SHA]
    assert two is not None and two.files == APP and two.files_sha256 == _sha(APP)
    assert three is not None and three.files == APP2
    rows = _revs(world, pid)
    assert rows[0]["files"] == {} and rows[0]["message"] == store.CREATED_TEXT
    # A save that changes only the files writes a revision of the same manifest.
    assert len({r["manifest_hash"] for r in rows}) == 1
    assert [(r["author_kind"], r["author"]) for r in rows[1:]] == [
        ("member", ana.email), ("member", ana.email)]
    assert rows[1]["message"] == store.FILES_SAVED_TEXT
    assert "+++ revision 3/lib/util.ts" in rows[2]["diff"]


def test_r8_b_a_revert_restores_the_files_of_its_revision(world) -> None:  # noqa: F811
    ana = _user("ana", world.a)

    async def go() -> Any:
        pid = await _create(ana)
        first = await _put(ana, pid, APP)
        await _put(ana, pid, APP2, based_on=first["draft_files_sha256"])
        async with tenant_session(world.a) as db:
            out = await store.revert_to_revision(db, ana.email, pid, 2,
                                                 author=store.member_author(ana.email),
                                                 studio_held=True)
        async with tenant_session(world.a) as db:
            empty = await store.revert_to_revision(db, ana.email, pid, 1,
                                                   author=store.member_author(ana.email),
                                                   studio_held=True)
        return pid, out, empty

    pid, out, empty = _run(world, go)
    assert out is not None and empty is not None
    assert out[1].seq == 4 and out[1].restores == 2 and out[1].files == APP
    rows = _revs(world, pid)
    assert [r["seq"] for r in rows] == [1, 2, 3, 4, 5]
    assert rows[3]["files"] == APP and rows[3]["files_sha256"] == _sha(APP)
    # The revert to revision 1 clears the files, and the revision holds {}.
    assert rows[4]["files"] == {} and rows[4]["restores"] == 1
    assert _stored(world, pid) == (None, None)


def test_r8_c_a_publish_after_a_files_only_save_names_the_new_revision(world) -> None:  # noqa: F811
    ana = _user("ana", world.a)

    async def go() -> Any:
        pid = await _create(ana)
        published = await _call(ana, packages.publish, package_id=pid,
                                request=_Request({"notes": ""}))
        saved = await _put(ana, pid, APP)
        again = await _call(ana, packages.publish, package_id=pid, request=_Request(
            {"notes": "", "files_based_on": saved["draft_files_sha256"]}))
        return pid, published, again

    pid, published, again = _run(world, go)
    assert not isinstance(published, HTTPException), published.detail
    assert not isinstance(again, HTTPException), again.detail
    versions = _versions(world, pid)
    assert [v["draft_revision"] for v in versions] == [1, 2]
    assert versions[1]["files"] == APP
    assert _revs(world, pid)[1]["files"] == APP
    assert _mismatched(world, pid) == 0


def test_r8_d_an_authored_rollback_revision_holds_the_restored_files(world) -> None:  # noqa: F811
    ana = _user("ana", world.a)
    me = store.member_author(ana.email)

    async def go() -> Any:
        pid = await _create(ana)
        saved = await _put(ana, pid, APP)
        await _call(ana, packages.publish, package_id=pid, request=_Request(
            {"notes": "", "files_based_on": saved["draft_files_sha256"]}))
        again = await _put(ana, pid, APP2, based_on=saved["draft_files_sha256"])
        await _call(ana, packages.publish, package_id=pid, request=_Request(
            {"notes": "", "files_based_on": again["draft_files_sha256"]}))
        before = len(_revs(world, pid))
        async with tenant_session(world.a) as db:
            back = await store.rollback(db, ana.email, pid, 1, catalog={}, author=me,
                                        studio_held=True)
        return pid, before, back

    pid, before, back = _run(world, go)
    assert back is not None and back.version == 3
    rows = _revs(world, pid)
    assert len(rows) == before + 1
    assert rows[-1]["files"] == APP and rows[-1]["message"] == "Rolled back to version 1."
    assert back.draft_revision == rows[-1]["seq"]
    assert _stored(world, pid) == (APP, _sha(APP))
    assert _mismatched(world, pid) == 0


def test_r8_d_a_rollback_that_the_gate_refuses_writes_no_revision(world) -> None:  # noqa: F811
    ana = _user("ana", world.a)

    async def go() -> Any:
        pid = await _create(ana)
        saved = await _put(ana, pid, APP)
        await _call(ana, packages.publish, package_id=pid, request=_Request(
            {"notes": "", "files_based_on": saved["draft_files_sha256"]}))
        mid = (await _manifest_of(ana, pid))["id"]
        draft = _manifest(mid)
        draft["name"] = "Visits two"
        await _call(ana, packages.save_draft, package_id=pid, request=_Request(draft))
        await _call(ana, packages.publish, package_id=pid, request=_Request(
            {"notes": "", "files_based_on": saved["draft_files_sha256"]}))
        before = _revs(world, pid)
        async with tenant_session(world.a) as db:
            await code_right.pause_code(db, by=_email("admin"))
        try:
            async with tenant_session(world.a) as db:
                await store.rollback(db, ana.email, pid, 1, catalog={},
                                     author=store.member_author(ana.email), studio_held=True)
            refused = None
        except store.CodeRefused as exc:
            refused = exc.code
        return pid, before, refused

    pid, before, refused = _run(world, go)
    assert refused == "code_paused"
    assert _revs(world, pid) == before
    assert [v["version"] for v in _versions(world, pid)] == [1, 2]


def test_r8_e_the_limits_refuse_a_save_and_it_writes_no_revision(world) -> None:  # noqa: F811
    ana = _user("ana", world.a)
    many = {f"f{i}.ts": "x" for i in range(2001)}
    big = {"a.ts": "x" * (store.MAX_FILES_BYTES - 11)}

    async def go() -> Any:
        pid = await _create(ana)
        first = await _put(ana, pid, APP)
        before = _revs(world, pid)
        got = [await _put(ana, pid, body, based_on=first["draft_files_sha256"])
               for body in (many, big)]
        return pid, before, got

    pid, before, got = _run(world, go)
    for exc in got:
        assert isinstance(exc, HTTPException) and exc.status_code == 422
        assert exc.detail["code"] == "limit_exceeded"
    assert _revs(world, pid) == before


def test_r8_f_a_manifest_save_and_a_file_save_at_once_give_two_ordered_revisions(
        world) -> None:  # noqa: F811
    ana = _user("ana", world.a)

    async def go() -> Any:
        pid = await _create(ana)
        mid = (await _manifest_of(ana, pid))["id"]
        draft = _manifest(mid)
        draft["name"] = "Visits two"
        both = await asyncio.gather(
            _call(ana, packages.save_draft, package_id=pid, request=_Request(draft)),
            _put(ana, pid, APP))
        return pid, both, await _manifest_of(ana, pid)

    pid, both, now = _run(world, go)
    assert not any(isinstance(r, HTTPException) for r in both), both
    rows = _revs(world, pid)
    assert [r["seq"] for r in rows] == [1, 2, 3]
    assert {r["message"] for r in rows[1:]} == {store.SAVED_TEXT, store.FILES_SAVED_TEXT}
    # Each revision holds the full draft, so the newest holds both saves.
    assert rows[2]["manifest_hash"] == manifest_hash(now)
    assert rows[2]["files"] == APP and _stored(world, pid) == (APP, _sha(APP))


def test_r8_g_the_migration_adds_two_columns_and_a_check_and_runs_twice(world) -> None:  # noqa: F811
    eng = world.p.admin_engine

    def shape() -> Any:
        with eng.connect() as c:
            cols = [tuple(r) for r in c.execute(text(
                "SELECT column_name, data_type, is_nullable, column_default "
                "FROM information_schema.columns WHERE table_name = 'studio_draft_revisions' "
                "AND column_name IN ('files', 'files_sha256') ORDER BY column_name")).all()]
            checks = c.execute(text(
                "SELECT count(*) FROM pg_constraint "
                "WHERE conrelid = 'studio_draft_revisions'::regclass "
                "AND conname = 'studio_draft_revisions_files'")).scalar()
        return cols, checks

    before = shape()
    assert before == ([("files", "jsonb", "YES", None), ("files_sha256", "text", "YES", None)],
                      1)
    with eng.begin() as c:
        _exec_file(c, str(_MIGRATION))
    assert shape() == before


def test_r8_g_the_check_refuses_files_with_no_hash(world) -> None:  # noqa: F811
    ana = _user("ana", world.a)

    async def go() -> Any:
        pid = await _create(ana)
        out: dict[str, str] = {}
        for name, (files, sha) in {"no_hash": ('{"a.ts": "x"}', None),
                                   "hash_no_files": (None, _sha(APP)),
                                   "array": ('["a"]', _sha(APP))}.items():
            try:
                async with tenant_session(world.a) as db:
                    await db.execute(text(
                        "UPDATE studio_draft_revisions SET files = CAST(:f AS jsonb), "
                        "files_sha256 = :s WHERE app_id = CAST(:p AS uuid)"),
                        {"f": files, "s": sha, "p": pid})
                out[name] = "wrote"
            except DBAPIError as exc:
                out[name] = str(getattr(exc.orig, "sqlstate", "") or "")
        return out

    out = _run(world, go)
    assert out == {"no_hash": "23514", "hash_no_files": "23514", "array": "23514"}
