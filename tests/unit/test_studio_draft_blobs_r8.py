"""STU-CAP-3 slice A: the draft history stores each file text one time, on a real database (R8).

Spec: ``project-docs/specs/ai_studio_rows/STU-CAP-3.md`` (task 7361). Code:
``gateway/studio/revision_files.py`` and ``gateway/studio/packages_store.py``. Migration: the
file that creates ``studio_draft_blobs``, found by CONTENT, never by number (R1). The source
cases and the path rule are in ``test_studio_draft_revisions.py``.

The world, the people and the code right come from ``test_studio_draft_files_r8.py`` (G8a).
Each statement runs on a phase-4 promoted scratch database as the non-privileged app role,
so FORCE RLS binds.

Run::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_studio_draft_blobs_r8.py -v -rs

Without the database every test here SKIPS, and the run reads green. A skip is not a pass.
``tests/fences.json`` names this file in ``must_run``.

The letters are the acceptance items of the spec row: 1 is ``a``, 2 is ``b``, and so on. Item
11 is ``test_a_token_in_a_studio_file_text_refuses`` of ``test_staging_minimise_r8.py``.

**The frozen copy (item 5).** ``OLD_*`` and :func:`_old_revert` are the SQL and the steps of
the release BEFORE this slice. Never change them with the store: they stand for the code that
runs while a deploy moves, and after a rollback on Aroh.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import random
import uuid
from collections.abc import Awaitable, Callable
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings
from acb_common.db import bind_tenant, release_tenant, tenant_session
from acb_common.studio_paths import StudioPathError, check_file_paths
from acb_skills import studio_child
from fastapi import HTTPException
from gateway.routes.studio import packages
from gateway.studio import packages_store as store
from gateway.studio import revision_files
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_studio_draft_files_r8 import (  # noqa: F401 - fixtures
    _ROOT,
    _assert_non_priv,
    _call,
    _create,
    _each,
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
    if "CREATE TABLE IF NOT EXISTS studio_draft_blobs" in p.read_text(encoding="utf-8"))

ONE = {"screens/App.tsx": "export default function App() { return 1 }\n",
       "lib/a.ts": "export const a = 'ünï ✓ \\\\ \"x\"'\n",
       "lib/b.ts": "export const b = 1\n",
       # The same text under two paths is one row.
       "lib/same.ts": "export const b = 1\n"}
TWO = {**ONE, "screens/App.tsx": "export default function App() { return 2 }\n"}
THREE = {**TWO, "lib/b.ts": "export const b = 3\n"}


@pytest.fixture(autouse=True)
def _history_open(_each: None, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    monkeypatch.setattr(get_settings(), "studio_revisions_orgs", "*")
    monkeypatch.setattr(get_settings(), "studio_draft_blobs_orgs", "")


def _flag(value: str) -> None:
    """``_history_open`` puts the old value back at the end of the test."""
    get_settings().studio_draft_blobs_orgs = value


def _h(body: str) -> str:
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


def _rows(w: Any, sql: str, **params: Any) -> list[dict[str, Any]]:
    with w.p.admin_engine.connect() as c:
        return [dict(r) for r in c.execute(text(sql), params).mappings().all()]


def _admin(w: Any, sql: str, **params: Any) -> None:
    with w.p.admin_engine.begin() as c:
        c.execute(text(sql), params)


def _revs(w: Any, pid: str) -> list[dict[str, Any]]:
    return _rows(w, "SELECT seq, files, files::text AS files_text, files_sha256, files_map, "
                    "manifest, message, author_kind, restores, diff "
                    "FROM studio_draft_revisions WHERE app_id = CAST(:p AS uuid) ORDER BY seq",
                 p=pid)


def _blobs(w: Any, pid: str) -> dict[str, str]:
    return {r["sha256"]: r["body"] for r in _rows(
        w, "SELECT sha256, body FROM studio_draft_blobs WHERE app_id = CAST(:p AS uuid)", p=pid)}


async def _as(org: str, fn: Callable[[Any], Awaitable[Any]]) -> Any:
    """*fn* in the session of *org*, with the tenant bound as a request binds it."""
    token = bind_tenant(org)
    try:
        return await studio_child.in_session(org, fn)
    finally:
        release_tenant(token)


async def _read(user: Any, pid: str, seq: int) -> Any:
    got = await _call(user, packages.get_draft_revision, package_id=pid, seq=str(seq))
    return got if isinstance(got, HTTPException) else got["revision"]


async def _hash_now(user: Any, pid: str) -> str:
    got = await _call(user, packages.get_package, package_id=pid)
    return store.manifest_hash(got["package"]["manifest"])


async def _revert(user: Any, pid: str, seq: int) -> Any:
    return await _call(user, packages.revert_draft_revision, package_id=pid, seq=str(seq),
                       based_on=await _hash_now(user, pid))


async def _three_saves(user: Any) -> str:
    """Revisions 1 (no files), 2 (ONE), 3 (TWO) and 4 (THREE)."""
    pid = await _create(user)
    sha = None
    for files in (ONE, TWO, THREE):
        got = await _put(user, pid, files, based_on=sha)
        assert not isinstance(got, HTTPException), got.detail
        sha = got["draft_files_sha256"]
    return pid


# ── the frozen copy of the release before this slice ───────────────────────

_ORG = "CAST(NULLIF(current_setting('app.tenant_id', true), '') AS uuid)"
OLD_INSERT_SQL = (
    "INSERT INTO studio_draft_revisions (app_id, seq, manifest, manifest_hash, diff, "
    "message, author_kind, author, on_behalf_of, restores, files, files_sha256) "
    "SELECT CAST(:id AS uuid), COALESCE(MAX(seq), 0) + 1, CAST(:manifest AS jsonb), "
    ":hash, :diff, :message, :kind, :author, :m, CAST(:restores AS integer), "
    "CAST(:files AS jsonb), :files_sha "
    f"FROM studio_draft_revisions WHERE organization_id = {_ORG} "
    "AND app_id = CAST(:id AS uuid) "
    "RETURNING app_id::text, seq, NULL, manifest_hash, NULL, message, author_kind, author, "
    "on_behalf_of, restores, created_at, NULL, files_sha256")
OLD_GET_SQL = (
    "SELECT r.app_id::text, r.seq, r.manifest, r.manifest_hash, r.diff, r.message, "
    "r.author_kind, r.author, r.on_behalf_of, r.restores, r.created_at, r.files, "
    "r.files_sha256 "
    "FROM studio_draft_revisions r JOIN apps a "
    "ON a.organization_id = r.organization_id AND a.id = r.app_id "
    f"WHERE a.organization_id = {_ORG} AND a.format = 'manifest' "
    "AND a.owner_email = :m AND a.id = CAST(:id AS uuid) "
    "AND r.seq = :s")
OLD_LATEST_SQL = (
    "SELECT seq, manifest, manifest_hash, files, files_sha256 FROM studio_draft_revisions "
    f"WHERE organization_id = {_ORG} AND app_id = CAST(:id AS uuid) "
    "ORDER BY seq DESC LIMIT 1")
OLD_FILES_UPDATE_SQL = (
    "UPDATE apps SET draft_files = CAST(:files AS jsonb), draft_files_sha256 = :sha "
    f"WHERE organization_id = {_ORG} AND owner_email = :m AND id = CAST(:id AS uuid)")


def _old_files(value: Any, sha: str | None) -> dict[str, str] | None:
    """``_draft_snap`` of the old release: None is "before G17b"."""
    if sha is None:
        return None
    return {str(k): str(v) for k, v in dict(value or {}).items()}


async def _old_revert(db: Any, member: str, pid: str, seq: int) -> None:
    """The file steps of ``revert_to_revision`` of the old release, in their order."""
    await db.execute(text(f"SELECT 1 FROM apps WHERE organization_id = {_ORG} "
                          "AND id = CAST(:id AS uuid) FOR UPDATE"), {"id": pid})
    row = (await db.execute(text(OLD_GET_SQL), {"m": member, "id": pid, "s": seq})).one()
    back = _old_files(row[11], row[12])
    if back is None:
        return  # the draft files stay
    if back:
        check_file_paths(back)  # the refusal: the path of the marker is not legal
    await db.execute(text(OLD_FILES_UPDATE_SQL), {
        "m": member, "id": pid, "files": json.dumps(back) if back else None,
        "sha": row[12] if back else None})


# ── a. The flag off ────────────────────────────────────────────────────────


def test_r8_a_with_the_flag_off_a_save_writes_the_row_of_before(
        world, app_engine, monkeypatch) -> None:  # noqa: F811
    """Mutation: read the flag as on by default -> red."""
    _assert_non_priv(app_engine)
    ana = _user("ana", world.a)
    sent: list[tuple[str, set[str]]] = []
    real = store._REVISION_INSERT_SQL
    assert real == OLD_INSERT_SQL

    async def go() -> str:
        from sqlalchemy.ext.asyncio import AsyncSession

        run = AsyncSession.execute

        async def spy(self: Any, statement: Any, params: Any = None, **kw: Any) -> Any:
            if "studio_draft_" in str(statement):
                sent.append((str(statement), set(params or {})))
            return await run(self, statement, params, **kw)

        monkeypatch.setattr(AsyncSession, "execute", spy)
        return await _three_saves(ana)

    pid = _run(world, go)
    rows = _revs(world, pid)
    assert [r["files"] for r in rows] == [{}, ONE, TWO, THREE]
    assert [r["files_sha256"] for r in rows] == [_sha(f) for f in ({}, ONE, TWO, THREE)]
    assert [r["files_map"] for r in rows] == [None] * 4
    assert _blobs(world, pid) == {}
    writes = [(s, p) for s, p in sent if s.startswith("INSERT")]
    assert len(writes) == 4
    for sql, params in writes:
        assert sql == OLD_INSERT_SQL
        assert params == {"id", "manifest", "hash", "diff", "message", "kind", "author", "m",
                          "restores", "files", "files_sha"}
    assert not any("studio_draft_blobs" in s for s, _ in sent)


# ── b. The flag on ─────────────────────────────────────────────────────────


def test_r8_b_a_save_of_one_file_adds_one_text_and_the_revision_holds_none(world) -> None:  # noqa: F811
    """Mutation: write ``files.encoded`` in place of the marker -> red."""
    ana = _user("ana", world.a)
    _flag(f"{uuid.uuid4()}, {world.a.upper()}")
    seen: list[dict[str, str]] = []

    async def go() -> str:
        pid = await _create(ana)
        sha = None
        for files in (ONE, TWO, THREE):
            sha = (await _put(ana, pid, files, based_on=sha))["draft_files_sha256"]
            seen.append(_blobs(world, pid))
        return pid

    pid = _run(world, go)
    assert [len(s) for s in seen] == [3, 4, 5]
    assert set(seen[1]) - set(seen[0]) == {_h(TWO["screens/App.tsx"])}
    assert set(seen[2]) - set(seen[1]) == {_h(THREE["lib/b.ts"])}
    for sha, body in seen[2].items():
        assert _h(body) == sha
    rows = _revs(world, pid)
    # An app with no files keeps {} and no map.
    assert (rows[0]["files"], rows[0]["files_map"]) == ({}, None)
    for row, files in zip(rows[1:], (ONE, TWO, THREE), strict=True):
        assert row["files"] == revision_files.MARKER
        assert row["files_map"] == {p: _h(b) for p, b in files.items()}
        assert row["files_sha256"] == _sha(files)
    # The diff names the changed file only.
    assert "screens/App.tsx" in rows[2]["diff"] and "lib/" not in rows[2]["diff"]
    assert "lib/b.ts" in rows[3]["diff"] and "screens/" not in rows[3]["diff"]
    # The draft itself does not change its form.
    assert _stored(world, pid) == (THREE, _sha(THREE))


def test_r8_b_a_manifest_save_adds_no_text_and_a_publish_names_the_reference_row(world) -> None:  # noqa: F811
    ana = _user("ana", world.a)
    _flag("*")

    async def go() -> Any:
        pid = await _three_saves(ana)
        before = _blobs(world, pid)
        got = await _call(ana, packages.get_package, package_id=pid)
        draft = _manifest(got["package"]["manifest"]["id"])
        draft["name"] = "Visits two"
        await _call(ana, packages.save_draft, package_id=pid, request=_Request(draft))
        made = await _as(world.a, lambda db: store.publish_version(
            db, ana.email, pid, "First.", catalog={}, files_expected_hash=_sha(THREE),
            studio_held=True))
        return pid, before, made

    pid, before, made = _run(world, go)
    assert _blobs(world, pid) == before
    rows = _revs(world, pid)
    assert len(rows) == 5 and rows[4]["files_map"] == rows[3]["files_map"]
    assert "lib/" not in rows[4]["diff"] and '"name": "Visits two"' in rows[4]["diff"]
    assert made.draft_revision == 5, "the publish found the draft in the newest revision"


# ── c. The three forms read back ───────────────────────────────────────────


def test_r8_c_each_form_gives_the_same_bytes_by_get_and_by_revert(world) -> None:  # noqa: F811
    """Revision 2 is from before G17b, 3 is a full row and 4 is a reference row."""
    ana = _user("ana", world.a)

    async def go() -> Any:
        pid = await _create(ana)
        sha = None
        for files, flag in ((ONE, ""), (TWO, ""), (THREE, "*")):
            _flag(flag)
            sha = (await _put(ana, pid, files, based_on=sha))["draft_files_sha256"]
        _admin(world, "UPDATE studio_draft_revisions SET files = NULL, files_sha256 = NULL "
                      "WHERE app_id = CAST(:p AS uuid) AND seq = 2", p=pid)
        reads = [await _read(ana, pid, n) for n in (1, 2, 3, 4)]
        drafts = []
        for seq in (3, 4, 1):
            got = await _revert(ana, pid, seq)
            assert not isinstance(got, HTTPException), got.detail
            assert got["revision"]["restores"] == seq
            drafts.append(_stored(world, pid))
        return pid, reads, drafts

    pid, reads, drafts = _run(world, go)
    assert [r["files"] for r in reads] == [{}, None, TWO, THREE]
    assert [r["files_sha256"] for r in reads] == [_sha({}), None, _sha(TWO), _sha(THREE)]
    assert drafts == [(TWO, _sha(TWO)), (THREE, _sha(THREE)), (None, None)]
    rows = _revs(world, pid)
    assert [r["seq"] for r in rows] == list(range(1, 8))
    assert [r["files_map"] is not None for r in rows] == [False, False, False, True, True, True,
                                                          False]
    assert "#stored-apart" not in json.dumps(reads, default=str) + "".join(r["diff"] for r in rows)


def test_r8_c_a_revert_to_a_revision_from_before_g17b_keeps_the_files(world) -> None:  # noqa: F811
    ana = _user("ana", world.a)
    _flag("*")

    async def go() -> Any:
        pid = await _create(ana)
        await _put(ana, pid, ONE)
        got = await _call(ana, packages.get_package, package_id=pid)
        draft = _manifest(got["package"]["manifest"]["id"])
        draft["name"] = "Visits two"
        await _call(ana, packages.save_draft, package_id=pid, request=_Request(draft))
        _admin(world, "UPDATE studio_draft_revisions SET files = NULL, files_sha256 = NULL "
                      "WHERE app_id = CAST(:p AS uuid) AND seq = 1", p=pid)
        return pid, await _revert(ana, pid, 1)

    pid, got = _run(world, go)
    assert not isinstance(got, HTTPException), got.detail
    assert _stored(world, pid) == (ONE, _sha(ONE))


# ── d. A gap refuses ───────────────────────────────────────────────────────


@pytest.mark.parametrize("fault", ["missing", "changed", "map", "no_map"])
def test_r8_d_a_text_that_is_gone_or_wrong_refuses_the_read_and_the_revert(
        world, fault: str) -> None:  # noqa: F811
    """Mutation: drop the compare of ``files_sha256`` in ``read`` -> "changed" and "map" are
    red. Drop the count of the texts -> "missing" is red."""
    ana = _user("ana", world.a)
    _flag("*")
    gone = _h(ONE["screens/App.tsx"])
    faults = {
        "missing": ("DELETE FROM studio_draft_blobs WHERE app_id = CAST(:p AS uuid) "
                    "AND sha256 = :s"),
        "changed": ("UPDATE studio_draft_blobs SET body = body || ' ' "
                    "WHERE app_id = CAST(:p AS uuid) AND sha256 = :s"),
        "map": ("UPDATE studio_draft_revisions SET files_map = files_map - 'lib/a.ts' "
                "WHERE app_id = CAST(:p AS uuid) AND seq = 2 AND :s <> ''"),
        "no_map": ("UPDATE studio_draft_revisions SET files_map = NULL "
                   "WHERE app_id = CAST(:p AS uuid) AND seq = 2 AND :s <> ''"),
    }

    async def go() -> Any:
        pid = await _three_saves(ana)
        _admin(world, faults[fault], p=pid, s=gone)
        before = (_revs(world, pid), _stored(world, pid), _blobs(world, pid))
        out = [await _read(ana, pid, 2), await _revert(ana, pid, 2)]
        after = (_revs(world, pid), _stored(world, pid), _blobs(world, pid))
        # Each other revision still reads, and the next save passes.
        whole = [(await _read(ana, pid, n))["files"] for n in (3, 4)]
        saved = await _put(ana, pid, TWO, based_on=_sha(THREE))
        return pid, before, out, after, whole, saved

    pid, before, out, after, whole, saved = _run(world, go)
    for got in out:
        assert isinstance(got, HTTPException) and got.status_code == 422, got
        assert got.detail["message"] == revision_files.DAMAGED_TEXT
        said = json.dumps(got.detail)
        for secret in (pid, gone, "App.tsx", "lib/", "#stored", "sha", "return 1"):
            assert secret not in said
    assert before == after, "a refusal writes nothing"
    assert whole == [TWO, THREE]
    assert not isinstance(saved, HTTPException), saved.detail


def test_r8_d_a_save_brings_back_a_text_that_went_away(world) -> None:  # noqa: F811
    """A save asks which texts the app holds. It does not trust the map of the newest
    revision. So a gap does not pass on to each later revision."""
    ana = _user("ana", world.a)
    _flag("*")

    async def go() -> Any:
        pid = await _three_saves(ana)
        _admin(world, "DELETE FROM studio_draft_blobs WHERE app_id = CAST(:p AS uuid)", p=pid)
        broken = await _read(ana, pid, 4)
        sha = (await _put(ana, pid, {**THREE, "lib/c.ts": "c\n"},
                          based_on=_sha(THREE)))["draft_files_sha256"]
        return broken, sha, await _read(ana, pid, 5), await _read(ana, pid, 4)

    broken, sha, new, old = _run(world, go)
    assert isinstance(broken, HTTPException)
    assert new["files"] == {**THREE, "lib/c.ts": "c\n"} and new["files_sha256"] == sha
    assert old["files"] == THREE, "the same text serves the older revision again"


def test_r8_d_a_hash_that_is_not_the_hash_of_the_files_writes_a_full_row(world) -> None:  # noqa: F811
    """A reference row with such a hash could never be read."""
    ana = _user("ana", world.a)
    _flag("*")
    wrong = "0" * 64

    async def go() -> Any:
        pid = await _create(ana)
        await _put(ana, pid, ONE)
        _admin(world, "UPDATE apps SET draft_files_sha256 = :s WHERE id = CAST(:p AS uuid)",
               s=wrong, p=pid)
        await _put(ana, pid, TWO, based_on=wrong)
        return pid, await _read(ana, pid, 3), await _read(ana, pid, 4)

    pid, kept, new = _run(world, go)
    rows = _revs(world, pid)
    assert (rows[2]["files"], rows[2]["files_map"], rows[2]["files_sha256"]) == (ONE, None, wrong)
    assert kept["files"] == ONE and new["files"] == TWO and rows[3]["files_map"] is not None


# ── e. The old code on a reference row ─────────────────────────────────────


def test_r8_e_the_old_code_refuses_a_reference_row_and_changes_nothing(world) -> None:  # noqa: F811
    """R6. Mutation: store NULL or ``{}`` in place of the marker -> red."""
    ana = _user("ana", world.a)

    async def go() -> Any:
        pid = await _create(ana)
        await _put(ana, pid, ONE)  # 2: a full row
        _flag("*")
        await _put(ana, pid, TWO, based_on=_sha(ONE))  # 3: a reference row
        await _put(ana, pid, THREE, based_on=_sha(TWO))  # 4: a reference row
        before = _stored(world, pid), _revs(world, pid)
        with pytest.raises(StudioPathError):
            await _as(world.a, lambda db: _old_revert(db, ana.email, pid, 3))
        refused = _stored(world, pid), _revs(world, pid)

        async def old_latest(db: Any) -> Any:
            return (await db.execute(text(OLD_LATEST_SQL), {"id": pid})).one()

        latest = await _as(world.a, old_latest)
        # The frozen steps do restore a full row, so the refusal is of the marker.
        await _as(world.a, lambda db: _old_revert(db, ana.email, pid, 2))
        return before, refused, latest, _stored(world, pid)

    before, refused, latest, back = _run(world, go)
    assert refused == before
    # "Does the newest revision hold the draft" stays right in old code.
    assert latest[0] == 4 and latest[4] == _sha(THREE) == before[0][1]
    assert back == (ONE, _sha(ONE))


def test_r8_e_a_full_row_of_old_code_after_a_reference_row_reads_back(world) -> None:  # noqa: F811
    """A rollback of the release: old code saves on top of a reference row."""
    ana = _user("ana", world.a)
    _flag("*")

    async def go() -> Any:
        pid = await _three_saves(ana)
        last = _revs(world, pid)[-1]

        async def old_save(db: Any) -> None:
            await db.execute(text(OLD_INSERT_SQL), {
                "id": pid, "manifest": json.dumps(last["manifest"]),
                "hash": store.manifest_hash(last["manifest"]), "diff": "", "message": "old",
                "kind": "member", "author": ana.email, "m": ana.email, "restores": None,
                "files": json.dumps(ONE), "files_sha": _sha(ONE)})
            await db.execute(text(OLD_FILES_UPDATE_SQL), {
                "m": ana.email, "id": pid, "files": json.dumps(ONE), "sha": _sha(ONE)})

        await _as(world.a, old_save)
        reads = [(await _read(ana, pid, n))["files"] for n in (4, 5)]
        await _put(ana, pid, TWO, based_on=_sha(ONE))
        return pid, reads

    pid, reads = _run(world, go)
    rows = _revs(world, pid)
    assert reads == [THREE, ONE]
    assert [r["files_map"] is None for r in rows] == [True, False, False, False, True, False]
    assert "screens/App.tsx" in rows[5]["diff"] and "lib/" not in rows[5]["diff"]


# ── f. The flag off again ──────────────────────────────────────────────────


def test_r8_f_a_flip_off_writes_a_full_row_and_its_diff_names_one_file(world) -> None:  # noqa: F811
    ana = _user("ana", world.a)

    async def go() -> Any:
        pid = await _create(ana)
        sha = None
        for files, flag in ((ONE, ""), (TWO, "*"), (THREE, ""), (TWO, "*"), (ONE, "")):
            _flag(flag)
            sha = (await _put(ana, pid, files, based_on=sha))["draft_files_sha256"]
        return pid, [(await _read(ana, pid, n))["files"] for n in range(1, 7)]

    pid, reads = _run(world, go)
    assert reads == [{}, ONE, TWO, THREE, TWO, ONE]
    rows = _revs(world, pid)
    assert [r["files_map"] is None for r in rows] == [True, True, False, True, False, True]
    # The row after the flip off has the bytes of the row before the flip on.
    assert rows[5]["files_text"] == rows[1]["files_text"]
    assert rows[5]["files_sha256"] == rows[1]["files_sha256"]
    for row, path, other in ((rows[2], "screens/App.tsx", "lib/"), (rows[3], "lib/b.ts", "screens/"),
                             (rows[4], "lib/b.ts", "screens/"), (rows[5], "screens/App.tsx", "lib/")):
        assert path in row["diff"] and other not in row["diff"]


@pytest.mark.parametrize("flag", ["", "*"])
def test_r8_f_a_draft_that_changed_outside_the_history_gets_a_true_diff(
        world, flag: str) -> None:  # noqa: F811
    """The newest row is a reference row that does not hold the draft. So the diff of the kept
    draft needs its texts. Mutation: pass ``latest`` with no ``_with_files`` -> each file is new."""
    ana = _user("ana", world.a)
    _flag("*")

    async def go() -> Any:
        pid = await _three_saves(ana)
        await _as(world.a, lambda db: store._write_draft_files(
            db, ana.email, pid, TWO, author=store.NO_HISTORY, expected_hash=_sha(THREE),
            studio_held=True, modules=True))
        _flag(flag)
        await _put(ana, pid, ONE, based_on=_sha(TWO))
        return pid, [(await _read(ana, pid, n))["files"] for n in (4, 5, 6)]

    pid, reads = _run(world, go)
    assert reads == [THREE, TWO, ONE]
    rows = _revs(world, pid)
    assert rows[4]["author_kind"] == "system"
    assert "lib/b.ts" in rows[4]["diff"] and "screens/" not in rows[4]["diff"]
    assert "screens/App.tsx" in rows[5]["diff"] and "lib/" not in rows[5]["diff"]


@pytest.mark.parametrize("act", ["save", "manifest", "publish", "rollback", "revert"])
@pytest.mark.parametrize("fault", ["missing", "changed", "no_map"])
def test_r8_d_a_damaged_newest_revision_never_blocks_a_write(
        world, fault: str, act: str) -> None:  # noqa: F811
    """The draft changed outside the history, so each write first keeps it, and the diff of the
    kept draft asks for the texts of the damaged revision 4. A publish writes the
    kept draft only. Mutation: let ``_with_files`` raise ``RevisionFilesDamaged`` -> all are red."""
    ana = _user("ana", world.a)
    _flag("*")
    gone = _h(THREE["lib/b.ts"])
    sql = {
        "missing": "DELETE FROM studio_draft_blobs WHERE app_id = CAST(:p AS uuid) AND sha256 = :s",
        "changed": ("UPDATE studio_draft_blobs SET body = body || ' ' "
                    "WHERE app_id = CAST(:p AS uuid) AND sha256 = :s"),
        "no_map": ("UPDATE studio_draft_revisions SET files_map = NULL WHERE "
                   "app_id = CAST(:p AS uuid) AND files_map ->> 'lib/b.ts' = :s"),
    }[fault]
    now = {**TWO, "lib/out.ts": "outside\n"}

    async def publish(pid: str, files: dict[str, str]) -> Any:
        return await _as(world.a, lambda db: store.publish_version(
            db, ana.email, pid, "Note.", catalog={}, files_expected_hash=_sha(files),
            studio_held=True))

    async def go() -> Any:
        pid = await _create(ana)
        sha = None
        for files in (ONE, TWO):
            sha = (await _put(ana, pid, files, based_on=sha))["draft_files_sha256"]
        await publish(pid, TWO)  # version 1 holds TWO
        await _put(ana, pid, THREE, based_on=sha)  # revision 4
        await publish(pid, THREE)  # version 2, so version 1 is not live
        await _as(world.a, lambda db: store._write_draft_files(
            db, ana.email, pid, now, author=store.NO_HISTORY, expected_hash=_sha(THREE),
            studio_held=True, modules=True))
        _admin(world, sql, p=pid, s=gone)
        broken = await _read(ana, pid, 4)
        got: Any = None
        if act == "save":
            got = await _put(ana, pid, ONE, based_on=_sha(now))
        elif act == "manifest":
            stored = await _call(ana, packages.get_package, package_id=pid)
            draft = _manifest(stored["package"]["manifest"]["id"])
            draft["name"] = "Visits two"
            got = await _call(ana, packages.save_draft, package_id=pid, request=_Request(draft))
        elif act == "publish":
            got = await publish(pid, now)
        elif act == "revert":
            got = await _revert(ana, pid, 2)
        else:
            old = await _as(world.a, lambda db: store.get_version(db, ana.email, pid, 1))
            await _as(world.a, lambda db: store.check_rollback(
                db, ana.email, pid, 1, catalog={}, fitted=old.manifest))
            got = await _as(world.a, lambda db: store.rollback(
                db, ana.email, pid, 1, catalog={}, studio_held=True,
                author=store.member_author(ana.email)))
        assert got is not None and not isinstance(got, HTTPException), got
        draft_now = _stored(world, pid)
        count = len(_revs(world, pid))
        reads = [await _read(ana, pid, n) for n in range(5, count + 1)]
        still = [await _read(ana, pid, 4), await _revert(ana, pid, 4)]
        last = {**draft_now[0], "lib/next.ts": "next\n"}
        again = await _put(ana, pid, last, based_on=draft_now[1])
        assert not isinstance(again, HTTPException), again.detail
        return pid, broken, draft_now, reads, still, last, await _read(ana, pid, len(_revs(world, pid)))

    pid, broken, draft_now, reads, still, last, new = _run(world, go)
    want = {"save": ONE, "manifest": now, "publish": now, "rollback": TWO, "revert": ONE}[act]
    assert draft_now == (want, _sha(want))
    assert [r["files"] for r in reads] == ([now] if act == "publish" else [now, want])
    rows = _revs(world, pid)
    assert rows[4]["author_kind"] == "system"
    assert rows[4]["diff"] == revision_files.NO_FILE_DIFF_TEXT.format(seq=4)
    assert (rows[4]["files_map"] or {}).keys() == now.keys()
    assert "cannot be read" not in rows[5]["diff"], "the kept draft is whole"
    # The damaged revision itself still refuses.
    for got in (broken, *still):
        assert isinstance(got, HTTPException) and got.status_code == 422, got
        assert got.detail["message"] == revision_files.DAMAGED_TEXT
    # The next save works as usual.
    assert new["files"] == last
    assert "lib/next.ts" in rows[-1]["diff"] and "cannot be read" not in rows[-1]["diff"]


# ── g. Two writers at once ─────────────────────────────────────────────────


def test_r8_g_two_writers_at_once_give_ordered_revisions_that_read_back(world) -> None:  # noqa: F811
    ana = _user("ana", world.a)
    _flag("*")

    async def go() -> Any:
        pid = await _three_saves(ana)
        based = await _hash_now(ana, pid)
        mid = (await _call(ana, packages.get_package, package_id=pid))["package"]["manifest"]["id"]
        draft = _manifest(mid)
        draft["name"] = "Visits two"
        four = {**THREE, "lib/d.ts": "d\n"}
        first = await asyncio.gather(
            _call(ana, packages.save_draft, package_id=pid, request=_Request(draft)),
            _put(ana, pid, four, based_on=_sha(THREE)),
            _put(ana, pid, {**THREE, "lib/e.ts": "e\n"}, based_on=_sha(THREE)))
        now = _stored(world, pid)
        # A file save beside a revert. The revert names no hash of the files, so both can pass.
        manifest_now = await _hash_now(ana, pid)
        second = await asyncio.gather(
            _call(ana, packages.revert_draft_revision, package_id=pid, seq="2",
                  based_on=manifest_now),
            _put(ana, pid, {**now[0], "lib/f.ts": "f\n"}, based_on=now[1]))
        count = len(_revs(world, pid))
        reads = [await _read(ana, pid, n) for n in range(1, count + 1)]
        return pid, based, first, second, reads

    pid, _based, first, second, reads = _run(world, go)
    refused = [r for r in first if isinstance(r, HTTPException)]
    # Of two file saves on one hash, one writes.
    assert [r.status_code for r in refused] == [409], first
    assert not isinstance(second[0], HTTPException), second[0].detail
    assert not isinstance(second[1], HTTPException) or second[1].status_code == 409
    rows = _revs(world, pid)
    wins = 2 + 1 + (not isinstance(second[1], HTTPException))
    assert [r["seq"] for r in rows] == list(range(1, 4 + wins + 1))
    for row, got in zip(rows, reads, strict=True):
        assert not isinstance(got, HTTPException), (row["seq"], got)
        assert _sha(got["files"]) == row["files_sha256"]
    draft = _stored(world, pid)
    assert rows[-1]["files_sha256"] == (draft[1] or _sha({}))


# ── h. Another organization ────────────────────────────────────────────────


def _code(exc: DBAPIError) -> str:
    return str(getattr(exc.orig, "sqlstate", "") or "")


def test_r8_h_org_b_reads_and_writes_no_text_of_org_a(world, app_engine) -> None:  # noqa: F811
    _assert_non_priv(app_engine)
    ana = _user("ana", world.a)
    _flag("*")
    out: dict[str, Any] = {}
    shas = [_h(b) for b in THREE.values()]

    async def go() -> str:
        pid = await _three_saves(ana)
        other = await _create(ana)
        await _put(ana, other, ONE)

        async def look(db: Any) -> Any:
            return (await db.execute(text("SELECT count(*) FROM studio_draft_blobs"))).scalar_one()

        out["a"] = await _as(world.a, look)
        out["b"] = await _as(world.b, look)
        out["get"] = await _as(world.b, lambda db: store.get_revision(db, ana.email, pid, 4))
        with pytest.raises(revision_files.RevisionFilesDamaged):
            await _as(world.b, lambda db: revision_files.read(
                db, pid, {"a.ts": shas[0]}, _sha(THREE)))
        # The app of org A under org B: the pair of the foreign key refuses it.
        with pytest.raises(DBAPIError) as exc:
            await _as(world.b, lambda db: revision_files.keep(db, pid, ONE, _sha(ONE)))
        out["fk"] = _code(exc.value)

        async def forge(db: Any) -> None:
            await db.execute(text(
                "INSERT INTO studio_draft_blobs (organization_id, app_id, sha256, body) "
                "VALUES (CAST(:o AS uuid), CAST(:p AS uuid), :s, 'x')"),
                {"o": world.a, "p": pid, "s": "1" * 64})

        with pytest.raises(DBAPIError) as exc:
            await _as(world.b, forge)
        out["rls"] = _code(exc.value)

        async def wipe(db: Any) -> int:
            gone = await db.execute(text("DELETE FROM studio_draft_blobs"))
            return int(gone.rowcount)

        out["wipe"] = await _as(world.b, wipe)
        out["apps"] = len(_blobs(world, pid)), len(_blobs(world, other))
        return pid

    _run(world, go)
    assert out["a"] >= 8 and out["b"] == 0 and out["get"] is None and out["wipe"] == 0
    assert (out["fk"], out["rls"]) == ("23503", "42501")
    # No text is shared between two apps of one organization.
    assert out["apps"] == (5, 3)


# ── i. The deletes ─────────────────────────────────────────────────────────


def test_r8_i_the_delete_of_the_app_leaves_no_text(world) -> None:  # noqa: F811
    ana = _user("ana", world.a)
    _flag("*")

    async def go() -> Any:
        pid, other = await _three_saves(ana), await _three_saves(ana)
        found = await _as(world.a, lambda db: store.get_package(db, ana.email, pid))
        assert found is not None and _blobs(world, pid)

        async def drop(db: Any) -> None:
            await db.execute(text(f"DELETE FROM apps WHERE organization_id = {_ORG} "
                                  "AND id = CAST(:p AS uuid)"), {"p": pid})

        await _as(world.a, drop)
        return pid, other

    pid, other = _run(world, go)
    assert _blobs(world, pid) == {} and _revs(world, pid) == []
    assert len(_blobs(world, other)) == 5


def test_r8_i_the_delete_of_the_organization_leaves_no_text(world) -> None:  # noqa: F811
    org, pid = str(uuid.uuid4()), str(uuid.uuid4())
    with world.p.admin_engine.begin() as c:
        c.execute(text("INSERT INTO organization (id, slug, display_name) VALUES (CAST(:o AS uuid), :s, :s)"),
                  {"o": org, "s": f"blobs-{org[:8]}"})
        c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": org})
        c.execute(text(
            "INSERT INTO apps (id, organization_id, slug, name, owner_email, workspace_path, "
            "format, manifest) VALUES (CAST(:p AS uuid), CAST(:o AS uuid), :s, 'X', "
            "'x@y.test', '', 'manifest', CAST(:m AS jsonb))"),
            {"p": pid, "o": org, "s": f"x-{pid[:8]}", "m": '{"studio": 1}'})
        c.execute(text("INSERT INTO studio_draft_blobs (app_id, sha256, body) "
                       "VALUES (CAST(:p AS uuid), :s, 'x')"), {"p": pid, "s": _h("x")})
    assert len(_blobs(world, pid)) == 1
    _admin(world, "DELETE FROM organization WHERE id = CAST(:o AS uuid)", o=org)
    assert _blobs(world, pid) == {}


# ── j. The size ────────────────────────────────────────────────────────────

#: The limit of acceptance 10.
LIMIT = 20 * 1024 * 1024
SAVES = 200


def _big() -> dict[str, str]:
    """500 files, close to 5 MiB of JSON, with words that do not repeat as one line does."""
    rnd = random.Random(7361)
    words = ["".join(rnd.choices("abcdefghijklmnopqrstuvwxyz", k=rnd.randint(3, 11)))
             for _ in range(4000)]

    def line() -> str:
        a, b, c, d = rnd.choices(words, k=4)
        return f"export const {a}_{b} = use('{c}', {rnd.randint(1, 99999)}) ?? {d};\n"

    return {f"lib/{words[n]}/part{n}.ts": "".join(line() for _ in range(150))
            for n in range(500)}


def test_r8_j_200_small_saves_of_a_5_mib_app_hold_under_20_mib(
        world, record_property) -> None:  # noqa: F811
    """The first save runs the real route. The other 200 run the store step that each save
    calls (``_record_save``), because the checks of 5 MiB are not the subject here."""
    ana = _user("ana", world.a)
    big = _big()
    raw = len(json.dumps(big, ensure_ascii=False).encode())
    assert 4.5 * 1024 * 1024 < raw < store.MAX_FILES_BYTES
    _flag("*")
    who = store.member_author(ana.email)
    paths = sorted(big)

    def size() -> int:
        return int(_rows(world, "SELECT pg_total_relation_size('studio_draft_blobs') "
                                "+ pg_total_relation_size('studio_draft_revisions') AS n")[0]["n"])

    def snap(files: dict[str, str]) -> Any:
        return store._Files(files, json.dumps(files, ensure_ascii=False), _sha(files))

    async def go() -> Any:
        pid = await _create(ana)
        before = size()
        got = await _put(ana, pid, big)
        assert not isinstance(got, HTTPException), got.detail
        first = size()
        manifest = _revs(world, pid)[0]["manifest"]
        encoded = json.dumps(manifest, ensure_ascii=False)
        want = {2: _sha(big)}
        now = snap(big)
        for step in range(0, SAVES, 20):
            async def batch(db: Any, step: int = step) -> None:
                nonlocal now
                await store.get_package(db, ana.email, pid, for_update=True)
                for n in range(step, step + 20):
                    path = paths[n * 2]
                    after = snap({**now.doc, path: f"// save {n}\n" + now.doc[path]})
                    made = await store._record_save(
                        db, ana.email, pid, manifest, manifest, encoded, who, f"Save {n}.",
                        stored_files=now, files=after)
                    assert made is not None and made.seq == n + 3
                    want[made.seq], now = after.sha, after

            await _as(world.a, batch)
        after_all = size()
        for seq in (2, 101, SAVES + 2):
            found = await _as(world.a, lambda db, seq=seq: store.get_revision(
                db, ana.email, pid, seq))
            assert _sha(found.files) == found.files_sha256 == want[seq]
        return pid, before, first, after_all

    pid, before, first, after_all = _run(world, go)
    mib = 1024 * 1024
    full = int(_rows(world, "SELECT pg_column_size(draft_files) AS n FROM apps "
                            "WHERE id = CAST(:p AS uuid)", p=pid)[0]["n"])
    said = (f"app {raw / mib:.2f} MiB in {len(big)} files. Save 1 took {(first - before) / mib:.2f} "
            f"MiB, and {SAVES} small saves more took {(after_all - first) / mib:.2f} MiB. In all "
            f"{(after_all - before) / mib:.2f} MiB. One full copy is {full / mib:.2f} MiB, so the "
            f"old form takes about {full * (SAVES + 1) / mib:.0f} MiB.")
    print(said)
    record_property("draft_history_size", said)
    assert after_all - before < LIMIT, said
    assert len(_blobs(world, pid)) == len(big) + SAVES
    _admin(world, "DELETE FROM apps WHERE id = CAST(:p AS uuid)", p=pid)


# ── The migration ──────────────────────────────────────────────────────────


def test_r8_the_migration_runs_twice_and_holds_its_shape(world) -> None:  # noqa: F811
    def shape() -> Any:
        return (
            _rows(world, "SELECT column_name, data_type, is_nullable, column_default "
                         "FROM information_schema.columns WHERE table_name = 'studio_draft_blobs' "
                         "OR (table_name = 'studio_draft_revisions' AND column_name = 'files_map') "
                         "ORDER BY table_name, ordinal_position"),
            _rows(world, "SELECT conname, convalidated, pg_get_constraintdef(oid) AS def "
                         "FROM pg_constraint WHERE conrelid = 'studio_draft_blobs'::regclass "
                         "OR conname = 'studio_draft_revisions_files_map' ORDER BY conname"),
            _rows(world, "SELECT relrowsecurity, relforcerowsecurity FROM pg_class "
                         "WHERE oid = 'studio_draft_blobs'::regclass"),
            _rows(world, "SELECT policyname, qual, with_check FROM pg_policies "
                         "WHERE tablename = 'studio_draft_blobs' "
                         "AND policyname <> 'r8_owner_parity' ORDER BY policyname"))

    before = shape()
    columns, checks, rls, policies = before
    assert columns[-1] == {"column_name": "files_map", "data_type": "jsonb",
                           "is_nullable": "YES", "column_default": None}
    assert all(c["convalidated"] for c in checks), checks
    assert rls == [{"relrowsecurity": True, "relforcerowsecurity": True}]
    assert len(policies) == 1, policies
    for policy in policies:
        assert "NULLIF(current_setting('app.tenant_id'" in policy["qual"], policy
    raw = world.p.admin_engine.raw_connection()
    try:
        raw.driver_connection.autocommit = True
        raw.driver_connection.execute(_MIGRATION.read_text(encoding="utf-8"))
    finally:
        raw.driver_connection.autocommit = False
        raw.close()
    assert shape() == before


@pytest.mark.parametrize("files,sha,file_map,code", [
    ('{"a.ts": "x"}', "1" * 64, '{"a.ts": "y"}', "23514"),  # a map beside real files
    ("{}", "1" * 64, "{}", "23514"),  # a map beside no files
    (None, None, '{"a.ts": "y"}', "23514"),  # a map on a revision from before G17b
    ('{"#stored-apart": "1"}', "1" * 64, '["a"]', "23514"),
    ('{"#stored-apart": "1"}', "1" * 64, '{"a.ts": "y"}', "wrote"),
])
def test_r8_the_check_couples_the_map_and_the_marker(
        world, files, sha, file_map, code) -> None:  # noqa: F811
    ana = _user("ana", world.a)

    async def go() -> str:
        pid = await _create(ana)
        try:
            async with tenant_session(world.a) as db:
                await db.execute(text(
                    "UPDATE studio_draft_revisions SET files = CAST(:f AS jsonb), "
                    "files_sha256 = :s, files_map = CAST(:m AS jsonb) "
                    "WHERE app_id = CAST(:p AS uuid)"),
                    {"f": files, "s": sha, "m": file_map, "p": pid})
        except DBAPIError as exc:
            return _code(exc)
        return "wrote"

    assert _run(world, go) == code
