"""SBX-5a — the files of a tool version, on a real database (R8). Fence SBX-F30.

Spec: ``project-docs/specs/agent_sandbox.md`` §12.6, decision 1, done when 1
to 5 (task 3804). Code: ``gateway/studio/packages_store.py``
(``publish_version``, ``rollback``, ``check_files``). Migration: the file
that adds ``app_versions.files`` (534, 520 at build). This suite finds it by
CONTENT, never by number (R1). The hermetic twin is
``tests/unit/test_studio_packages_store.py::test_publish_writes_the_files``
(done when 6).

Each write and each read of done when 1 to 5 runs as the non-privileged app
role of the ``promoted`` fixture (NOSUPERUSER, NOBYPASSRLS), so FORCE RLS
binds. Only the reads of the catalog, the second run of the migration and
the one superuser case of the trigger use the admin engine.

Run (a PRIVATE ladder database, one R8 suite at a time, because the
``promoted`` fixture drops ``<db>_h3rls``)::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_app_versions_files_r8.py -v -rs

Without the database every test here SKIPS, and the run reads green. A skip
is not a pass. ``tests/fences.json`` names this file in ``must_run``.

**The readings of this slice.**

* The CHECK: both columns are NULL, or both are set. The spec names
  ``files IS NULL OR (...)``. A regex test on a NULL hash gives NULL, and a
  CHECK passes on NULL, so the migration also says ``files_sha256 IS NOT
  NULL`` when ``files`` is set, and ``files_sha256 IS NULL`` when it is not.
* The hash: the store computes ``files_sha256`` as the SHA-256 of
  ``check_files``' canonical JSON (sorted keys, no whitespace). It never takes
  a hash from a caller.
* The store takes a map of path to text only. The CHECK takes any object.

The mutations (R7) are in ``MUTATIONS`` below.
"""

from __future__ import annotations

import asyncio
import copy
import hashlib
import json
import uuid
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common.db import tenant_session
from acb_skills import studio_child
from gateway.studio import packages_store as store
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from tests.unit._tenant_ladder import _exec_file, tenant_engine_scope
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    promoted,
)
from tests.unit.test_studio_packages_store import MANIFEST

pytestmark = _DB_GATE

_ROOT = Path(__file__).resolve().parents[2]
_MIGRATION = next(
    p for p in (_ROOT / "infra" / "postgres").glob("*.sql")
    if "COMMENT ON COLUMN app_versions.files IS" in p.read_text(encoding="utf-8"))

TAG = uuid.uuid4().hex[:8]
ANA = f"ana.{TAG}@sbx5a.test"
_LIKE = f"%.{TAG}@sbx5a.test"
MID = f"tool-{TAG}"
CATALOG = {"crm.create_lead": "B"}

FILES_ONE = {
    "tool.json": json.dumps({"name": "count", "scopes": ["crm.read"]}),
    "main.py": "print('one')\n",
    "requirements.lock": "requests==2.32.3\n",
}
FILES_TWO = {"tool.json": "{}", "main.py": "print('two')\n"}

MUTATIONS = """
Run on 2026-11-28 against commit 881b6f8195. Each mutation ran one test
alone, and git checkout restored the file after it. Each test went red.

* F1. The migration has no CREATE TRIGGER. test_files_never_change.
* F7. The trigger checks files only, not files_sha256.
  test_files_never_change.
* F2. The CHECK has no octet_length bound.
  test_the_check_holds_size_and_shape.
* F2b. The CHECK bound is 262145. test_the_check_holds_size_and_shape.
* F3. The CHECK has no jsonb_typeof rule.
  test_the_check_holds_size_and_shape.
* F4. The CHECK has no hash pattern. test_the_check_holds_size_and_shape.
* F4b. The hash pattern ignores case (~*).
  test_the_check_holds_size_and_shape.
* F5. The CHECK has no null pairing. test_null_and_full_rows_pass.
* F6. generated/04_policies.sql does not enable RLS on app_versions.
  test_another_org_reads_no_files.
* C1. rollback does not copy the files. test_rollback_copies_the_files, and
  the hermetic test_publish_writes_the_files.
* C2. files_text keeps the default separators.
  test_null_and_full_rows_pass, and the hermetic twin.
* C3. files_text does not sort the keys. The hermetic twin.
* C4. publish_version binds a fixed hash. The hermetic twin.
"""


def _dsn(url: Any) -> str:
    return url.render_as_string(hide_password=False)


def _manifest(**patch: Any) -> dict[str, Any]:
    d = copy.deepcopy(MANIFEST)
    d["id"] = MID
    d.update(patch)
    return d


def _sha(files: dict[str, str]) -> str:
    canon = json.dumps(files, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canon.encode("utf-8")).hexdigest()


@pytest.fixture
def world(promoted):  # noqa: F811
    p = promoted
    yield SimpleNamespace(p=p)
    with p.admin_engine.begin() as c:
        c.execute(text("DELETE FROM app_audit WHERE user_email LIKE :t"), {"t": _LIKE})
        c.execute(text("DELETE FROM apps WHERE owner_email LIKE :t"), {"t": _LIKE})


def _go(world: Any, fn: Any) -> Any:
    async def go() -> Any:
        async with tenant_engine_scope(_dsn(world.p.app_url)):
            return await fn()
    return asyncio.run(go())


async def _create(org: str) -> store.Package:
    async with tenant_session(org) as db:
        return await store.create_package(db, ANA, _manifest(), author=store.NO_HISTORY)


async def _publish(org: str, pid: str, files: dict[str, str] | None = None) -> Any:
    async with tenant_session(org) as db:
        return await store.publish_version(db, ANA, pid, "", catalog=CATALOG, files=files)


async def _edit(org: str, pid: str, doc: dict[str, Any]) -> None:
    async with tenant_session(org) as db:
        assert await store.update_manifest(db, ANA, pid, doc, author=store.NO_HISTORY) is not None


async def _files(org: str, pid: str) -> list[tuple[int, Any, Any]]:
    """The files of each version of *pid*, read as the app role bound to *org*."""
    async with tenant_session(org) as db:
        rows = (await db.execute(text(
            "SELECT version, files, files_sha256 FROM app_versions "
            "WHERE app_id = CAST(:i AS uuid) ORDER BY version"), {"i": pid})).all()
    return [(int(r[0]), r[1], r[2]) for r in rows]


async def _raises_sql(org: str, sql: str, params: dict[str, Any]) -> str:
    """Run *sql* as the app role bound to *org*. Answers the SQLSTATE of the
    error. Fails the test when the statement does not raise."""
    try:
        async with tenant_session(org) as db:
            await db.execute(text(sql), params)
    except DBAPIError as exc:
        return str(getattr(exc.orig, "sqlstate", "") or getattr(exc.orig, "pgcode", ""))
    raise AssertionError(f"the statement did not raise: {sql}")


async def _run_sql(org: str, sql: str, params: dict[str, Any]) -> int:
    async with tenant_session(org) as db:
        return int((await db.execute(text(sql), params)).rowcount)


_INSERT_ROW = (
    "INSERT INTO app_versions (app_id, version, manifest, bundle_html, bundle_sha256, "
    "published_by, files, files_sha256) VALUES (CAST(:i AS uuid), :v, '{}'::jsonb, '', "
    "'x', :m, CAST(:f AS jsonb), :s)")

_OLD_SHAPE_ROW = (
    "INSERT INTO app_versions (app_id, version, manifest, bundle_html, bundle_sha256, "
    "published_by) VALUES (CAST(:i AS uuid), :v, '{}'::jsonb, '<p>x</p>', 'x', :m)")


def _object_of_size(size: int) -> str:
    """A JSON object whose jsonb text should hold *size* bytes:
    ``{"a": "x..x"}`` is nine bytes and the run of x. The tests measure the
    jsonb text on the database with :func:`_jsonb_size`, and never trust
    this count alone."""
    return json.dumps({"a": "x" * (size - 9)})


async def _jsonb_size(org: str, doc: str) -> int:
    """``octet_length`` of the jsonb text of *doc*, after jsonb normalizes it.
    This is the count that the CHECK makes."""
    async with tenant_session(org) as db:
        return int((await db.execute(text(
            "SELECT octet_length(CAST(:f AS jsonb)::text)"), {"f": doc})).scalar())


# ── 1. A stored version never changes ──────────────────────────────────────


def test_files_never_change(world) -> None:
    """Done when 1. An UPDATE of ``files`` or ``files_sha256`` raises, for the
    app role and for the superuser. NULL to a value raises too. An UPDATE of
    another column passes, so the review move of J2 still works."""
    a = world.p.org_a
    other = _sha(FILES_TWO)

    async def go() -> dict[str, Any]:
        pkg = await _create(a)
        await _publish(a, pkg.id, FILES_ONE)
        # A version with no files after a stored tool. A plain publish refuses
        # that since SBX-5b1 (decision 12), so the row goes in by SQL.
        await _run_sql(a, _OLD_SHAPE_ROW, {"i": pkg.id, "v": 2, "m": ANA})
        out: dict[str, Any] = {"pkg": pkg}
        out["files"] = await _raises_sql(
            a, "UPDATE app_versions SET files = CAST(:f AS jsonb) "
            "WHERE app_id = CAST(:i AS uuid) AND version = 1",
            {"i": pkg.id, "f": json.dumps(FILES_TWO)})
        out["sha"] = await _raises_sql(
            a, "UPDATE app_versions SET files_sha256 = :s "
            "WHERE app_id = CAST(:i AS uuid) AND version = 1", {"i": pkg.id, "s": other})
        out["both"] = await _raises_sql(
            a, "UPDATE app_versions SET files = CAST(:f AS jsonb), files_sha256 = :s "
            "WHERE app_id = CAST(:i AS uuid) AND version = 1",
            {"i": pkg.id, "f": json.dumps(FILES_TWO), "s": other})
        out["clear"] = await _raises_sql(
            a, "UPDATE app_versions SET files = NULL, files_sha256 = NULL "
            "WHERE app_id = CAST(:i AS uuid) AND version = 1", {"i": pkg.id})
        out["null_to_value"] = await _raises_sql(
            a, "UPDATE app_versions SET files = CAST(:f AS jsonb), files_sha256 = :s "
            "WHERE app_id = CAST(:i AS uuid) AND version = 2",
            {"i": pkg.id, "f": json.dumps(FILES_TWO), "s": other})
        out["review"] = await _run_sql(
            a, "UPDATE app_versions SET review_status = 'pending' "
            "WHERE app_id = CAST(:i AS uuid) AND version = 1", {"i": pkg.id})
        out["same"] = await _run_sql(
            a, "UPDATE app_versions SET files = files, files_sha256 = files_sha256 "
            "WHERE app_id = CAST(:i AS uuid) AND version = 1", {"i": pkg.id})
        out["after"] = await _files(a, pkg.id)
        return out

    out = _go(world, go)
    for case in ("files", "sha", "both", "clear", "null_to_value"):
        assert out[case] == "23514", (case, out[case])
    assert out["review"] == 1 and out["same"] == 1
    assert out["after"] == [(1, FILES_ONE, _sha(FILES_ONE)), (2, None, None)]
    # The table owner and the superuser get the same refusal.
    with pytest.raises(DBAPIError) as exc, world.p.admin_engine.begin() as c:
        c.execute(text("UPDATE app_versions SET files_sha256 = :s "
                       "WHERE app_id = CAST(:i AS uuid) AND version = 1"),
                  {"i": out["pkg"].id, "s": other})
    assert "cannot change" in str(exc.value)


# ── 2. The CHECK ───────────────────────────────────────────────────────────


def test_the_check_holds_size_and_shape(world) -> None:
    """Done when 2. An object of 5,242,881 bytes fails the CHECK, and an
    object of 5,242,880 bytes passes (STU-CAP-1). A JSON array, a string and a number fail.
    A hash that is not 64 lowercase hex digits fails. Files with no hash
    fail, and a hash with no files fails (the NULL rule of this slice)."""
    a = world.p.org_a
    good = _sha(FILES_ONE)
    limit = store.MAX_FILES_BYTES
    assert limit == 5242880

    async def go() -> dict[str, Any]:
        pkg = await _create(a)
        out: dict[str, Any] = {"pkg": pkg}
        # The sizes come from the jsonb text, as the CHECK measures them.
        out["over_size"] = await _jsonb_size(a, _object_of_size(limit + 1))
        out["limit_size"] = await _jsonb_size(a, _object_of_size(limit))
        bad = {
            "over": (_object_of_size(limit + 1), good),
            "array": (json.dumps(["main.py"]), good),
            "string": (json.dumps("main.py"), good),
            "number": ("5", good),
            "upper_hash": (json.dumps(FILES_ONE), good.upper()),
            "short_hash": (json.dumps(FILES_ONE), good[:63]),
            "long_hash": (json.dumps(FILES_ONE), good + "0"),
            "no_hash": (json.dumps(FILES_ONE), None),
            "hash_no_files": (None, good),
        }
        for v, (name, (files, sha)) in enumerate(bad.items(), start=10):
            out[name] = await _raises_sql(
                a, _INSERT_ROW, {"i": pkg.id, "v": v, "m": ANA, "f": files, "s": sha})
        out["at_limit"] = await _run_sql(
            a, _INSERT_ROW,
            {"i": pkg.id, "v": 1, "m": ANA, "f": _object_of_size(limit), "s": good})
        async with tenant_session(a) as db:
            out["size"] = (await db.execute(text(
                "SELECT octet_length(files::text) FROM app_versions "
                "WHERE app_id = CAST(:i AS uuid) AND version = 1"), {"i": pkg.id})).scalar()
        return out

    out = _go(world, go)
    for case in ("over", "array", "string", "number", "upper_hash", "short_hash",
                 "long_hash", "no_hash", "hash_no_files"):
        assert out[case] == "23514", (case, out[case])
    assert (out["over_size"], out["limit_size"]) == (limit + 1, limit)
    assert out["at_limit"] == 1 and out["size"] == limit


def test_the_store_limit_is_the_limit_of_the_check(world, monkeypatch) -> None:
    """The store counts the bytes as the CHECK does: files of exactly
    :data:`MAX_FILES_BYTES` bytes publish, and one byte more is refused
    before any statement."""
    # The test calls the store in a session of its own, so the check runs here (STU-ISO-1).
    monkeypatch.setattr(studio_child, "CHILD_AT", 1 << 40)
    a = world.p.org_a
    limit = store.MAX_FILES_BYTES
    # {"main.py": "x..x"} is 15 bytes and the run of x.
    at = {"main.py": "x" * (limit - 15)}
    over = {"main.py": "x" * (limit - 14)}

    async def go() -> Any:
        pkg = await _create(a)
        await _publish(a, pkg.id, at)
        with pytest.raises(store.PackageStoreError):
            await _publish(a, pkg.id, over)
        async with tenant_session(a) as db:
            size = (await db.execute(text(
                "SELECT octet_length(files::text) FROM app_versions "
                "WHERE app_id = CAST(:i AS uuid) AND version = 1"), {"i": pkg.id})).scalar()
        return size, await _files(a, pkg.id)

    size, rows = _go(world, go)
    assert size == limit
    assert [r[0] for r in rows] == [1]


# ── 3. Old rows and new rows ───────────────────────────────────────────────


def test_null_and_full_rows_pass(world) -> None:
    """Done when 3. An old row (an INSERT that names neither column) passes
    and reads NULL in both. A publish with no files writes NULL in both. A
    publish with files writes both, and the hash is the store's hash. A half
    row fails: a hash with no files, or files with no hash
    (``(files IS NULL) = (files_sha256 IS NULL)``)."""
    a = world.p.org_a

    async def go() -> Any:
        pkg = await _create(a)
        old = await _run_sql(a, _OLD_SHAPE_ROW, {"i": pkg.id, "v": 1, "m": ANA})
        bare = await _publish(a, pkg.id)
        full = await _publish(a, pkg.id, FILES_ONE)
        halves = (
            await _raises_sql(a, _INSERT_ROW, {
                "i": pkg.id, "v": 9, "m": ANA, "f": None, "s": _sha(FILES_ONE)}),
            await _raises_sql(a, _INSERT_ROW, {
                "i": pkg.id, "v": 9, "m": ANA, "f": json.dumps(FILES_ONE), "s": None}))
        return old, bare, full, halves, await _files(a, pkg.id)

    old, bare, full, halves, rows = _go(world, go)
    assert halves == ("23514", "23514")
    assert old == 1 and (bare.version, full.version) == (2, 3)
    assert rows == [(1, None, None), (2, None, None), (3, FILES_ONE, _sha(FILES_ONE))]
    _canon, sha = store.check_files(FILES_ONE)
    assert sha == _sha(FILES_ONE)


# ── 4. Rollback copies the files ───────────────────────────────────────────


def test_rollback_copies_the_files(world) -> None:
    """Done when 4. A rollback to v2 after v3 makes v4 with the files and the
    hash of v2, not of v3. A rollback to a version with no files writes NULL
    in both. No old row changes. The version with no files comes first,
    because a plain publish after a stored tool refuses (SBX-5b1, decision
    12)."""
    a = world.p.org_a

    async def go() -> Any:
        pkg = await _create(a)
        await _publish(a, pkg.id)
        await _publish(a, pkg.id, FILES_ONE)
        await _edit(a, pkg.id, _manifest(name="Tool two"))
        await _publish(a, pkg.id, FILES_TWO)
        async with tenant_session(a) as db:
            v4 = await store.rollback(db, ANA, pkg.id, 2, catalog=CATALOG, author=store.NO_HISTORY)
        async with tenant_session(a) as db:
            v5 = await store.rollback(db, ANA, pkg.id, 1, catalog=CATALOG, author=store.NO_HISTORY)
        async with tenant_session(a) as db:
            v6 = await store.rollback(db, ANA, pkg.id, 3, catalog=CATALOG, author=store.NO_HISTORY)
        return v4, v5, v6, await _files(a, pkg.id)

    v4, v5, v6, rows = _go(world, go)
    assert (v4.version, v5.version, v6.version) == (4, 5, 6)
    one, two = (FILES_ONE, _sha(FILES_ONE)), (FILES_TWO, _sha(FILES_TWO))
    assert rows == [(1, None, None), (2, *one), (3, *two), (4, *one), (5, None, None),
                    (6, *two)]


def test_a_plain_publish_after_a_stored_tool_refuses_on_postgres(world) -> None:
    """SBX-5b1 (§12.6 decision 12), the SQL of the hermetic test
    ``test_a_plain_publish_of_a_stored_tool_refuses`` on a real database (R8).
    A package whose live version holds files refuses a publish with no files,
    and writes no version. A package whose live version has no files still
    publishes."""
    a = world.p.org_a

    async def go() -> Any:
        tool = await _create(a)
        await _publish(a, tool.id, FILES_ONE)
        try:
            await _publish(a, tool.id)
        except store.ToolPublishRefused:
            refused = True
        else:
            refused = False
        plain = await _create(a)
        await _publish(a, plain.id)
        second = await _publish(a, plain.id)
        return refused, await _files(a, tool.id), second.version

    refused, rows, second = _go(world, go)
    assert refused is True
    assert rows == [(1, FILES_ONE, _sha(FILES_ONE))], "no version was written"
    assert second == 2


# ── 5. Tenancy ─────────────────────────────────────────────────────────────


def test_another_org_reads_no_files(world) -> None:
    """Done when 5. A session of org B reads no version row of org A, so no
    files. Its UPDATE changes no row, and its rollback finds no package.
    Org A reads its own files (the control)."""
    a, b = world.p.org_a, world.p.org_b

    async def go() -> Any:
        pkg = await _create(a)
        await _publish(a, pkg.id, FILES_ONE)
        own = await _files(a, pkg.id)
        other = await _files(b, pkg.id)
        async with tenant_session(b) as db:
            any_files = (await db.execute(text(
                "SELECT count(*) FROM app_versions WHERE files_sha256 = :s"),
                {"s": _sha(FILES_ONE)})).scalar()
            back = await store.rollback(db, ANA, pkg.id, 1, catalog=CATALOG, author=store.NO_HISTORY)
        moved = await _run_sql(
            b, "UPDATE app_versions SET review_status = 'pending' "
            "WHERE app_id = CAST(:i AS uuid)", {"i": pkg.id})
        return own, other, any_files, back, moved, await _files(a, pkg.id)

    own, other, any_files, back, moved, after = _go(world, go)
    assert own == [(1, FILES_ONE, _sha(FILES_ONE))]
    assert other == [] and any_files == 0 and back is None and moved == 0
    assert after == own


# ── SBX-5b4: the read of a stored tool for run_tool ────────────────────────


BEA = f"bea.{TAG}@sbx5a.test"


def test_the_run_reads_only_the_live_files_of_the_member(world) -> None:
    """SBX-5b4 (§12.6 decisions 14 and 15, done-when 24, R8). The SQL of
    ``runnable_tool_files`` on a real database, as the app role. The owner
    reads the files, the hash, the version, the status and the pause of the
    live version. Another member of the org and a session of another org
    read no row. A pause and an archive show in the row. A draft with no
    version and a live version with no files read NULL files. After a new
    version with other files, the read gives the files of the live version.

    Mutations: drop the ``owner_email`` filter, or read ``files`` of version
    1 and not of ``live_version`` -> red. The filter on the bound org in the
    SQL is defence in depth: RLS already hides the rows of another org, so
    no mutation of that filter alone turns this test red."""
    a, b = world.p.org_a, world.p.org_b

    async def read(org: str, member: str, pid: str) -> Any:
        async with tenant_session(org) as db:
            return await store.runnable_tool_files(db, member, pid)

    async def go() -> dict[str, Any]:
        out: dict[str, Any] = {}
        tool = await _create(a)
        await _publish(a, tool.id, FILES_ONE)
        out["own"] = await read(a, ANA, tool.id)
        out["upper"] = await read(a, ANA.upper(), tool.id)
        out["other_member"] = await read(a, BEA, tool.id)
        out["other_org"] = await read(b, ANA, tool.id)
        async with tenant_session(a) as db:
            await store.pause_package(db, ANA, tool.id)
        out["paused"] = await read(a, ANA, tool.id)
        async with tenant_session(a) as db:
            await store.resume_package(db, ANA, tool.id)
        await _edit(a, tool.id, _manifest(name="Tool two"))
        await _publish(a, tool.id, FILES_TWO)
        out["second"] = await read(a, ANA, tool.id)
        await _run_sql(a, "UPDATE apps SET status = 'archived' WHERE id = CAST(:i AS uuid)",
                       {"i": tool.id})
        out["archived"] = await read(a, ANA, tool.id)
        draft = await _create(a)
        out["draft"] = await read(a, ANA, draft.id)
        plain = await _create(a)
        await _publish(a, plain.id)
        out["plain"] = await read(a, ANA, plain.id)
        out["tool"] = tool.id
        return out

    out = _go(world, go)
    own = out["own"]
    assert own == store.RunnableToolFiles(package_id=out["tool"], status="live", paused=False,
                                      version=1, files=FILES_ONE,
                                      files_sha256=_sha(FILES_ONE))
    assert out["upper"] == own, "the store reads the member in lower case"
    assert out["other_member"] is None and out["other_org"] is None
    assert out["paused"].paused is True and out["paused"].files == FILES_ONE
    second = out["second"]
    assert (second.version, second.files, second.files_sha256) == (2, FILES_TWO,
                                                                   _sha(FILES_TWO))
    assert second.paused is False
    assert out["archived"].status == "archived"
    assert (out["draft"].version, out["draft"].files, out["draft"].files_sha256) == (
        None, None, None)
    assert out["plain"].version == 1 and out["plain"].files is None


# ── The migration ──────────────────────────────────────────────────────────


def test_the_migration_is_expand_only_and_runs_twice(world) -> None:
    """R6. Both columns are nullable with no default. A second run of the
    file changes nothing: one CHECK, one trigger, the same columns. RLS on
    ``app_versions`` stays FORCE."""
    eng = world.p.admin_engine

    def shape() -> Any:
        with eng.connect() as c:
            cols = [tuple(r) for r in c.execute(text(
                "SELECT column_name, data_type, is_nullable, column_default "
                "FROM information_schema.columns WHERE table_name = 'app_versions' "
                "AND column_name IN ('files', 'files_sha256') ORDER BY column_name"))]
            checks = c.execute(text(
                "SELECT count(*) FROM pg_constraint WHERE conrelid = 'app_versions'::regclass "
                "AND conname = 'app_versions_files'")).scalar()
            triggers = c.execute(text(
                "SELECT count(*) FROM pg_trigger WHERE tgrelid = 'app_versions'::regclass "
                "AND tgname = 'app_versions_files_fixed' AND NOT tgisinternal")).scalar()
            rls = tuple(c.execute(text(
                "SELECT relrowsecurity, relforcerowsecurity FROM pg_class "
                "WHERE oid = 'app_versions'::regclass")).one())
        return cols, checks, triggers, rls

    before = shape()
    assert before[0] == [("files", "jsonb", "YES", None),
                         ("files_sha256", "text", "YES", None)]
    assert before[1:] == (1, 1, (True, True))
    with eng.begin() as c:
        _exec_file(c, str(_MIGRATION))
    assert shape() == before
