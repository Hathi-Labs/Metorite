"""STU-CAP-1 (task 7349): a Studio app of 3 MiB saves, publishes, reverts and rolls back.

Spec: ``ai_studio.md`` §19.10, the limits table. R8, on the promoted ladder with FORCE RLS.
The migration is ``*_studio_app_size.sql``, found by content (R1).

a. The five CHECKs hold the caps of the store, and the file runs twice.
b. 3 MiB of files in 300 files pass each write of the store, and read back equal.
c. A direct write over the cap fails the CHECK of each table.
"""

from __future__ import annotations

import json
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common.db import tenant_session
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
    _create,
    _each,
    _put,
    _run,
    _sha,
    _user,
    world,
)

pytestmark = _DB_GATE

_MIGRATION = next(
    p for p in (_ROOT / "infra" / "postgres").glob("*.sql")
    if "$studio_app_size$" in p.read_text(encoding="utf-8"))

#: The table and the cap of each CHECK.
CHECKS = {
    "apps_manifest_package": ("apps", store.MAX_MANIFEST_BYTES),
    "apps_draft_files": ("apps", store.MAX_FILES_BYTES),
    "app_versions_files": ("app_versions", store.MAX_FILES_BYTES),
    "studio_draft_revisions_manifest_size": ("studio_draft_revisions", store.MAX_MANIFEST_BYTES),
    "studio_draft_revisions_files": ("studio_draft_revisions", store.MAX_FILES_BYTES),
}
#: 300 files of about 10 KB: 3 MiB. The old cap was 100 files and 256 KiB.
_LINE = "export const label = 'one line of a real screen of the app';\n"
BIG = {**APP, **{f"lib/part{n}.ts": f"// part {n}\n" + _LINE * 175 for n in range(300)}}


def _defs(w: Any) -> dict[str, tuple[str, str]]:
    with w.p.admin_engine.connect() as c:
        rows = c.execute(text(
            "SELECT conname, conrelid::regclass::text, pg_get_constraintdef(oid) "
            "FROM pg_constraint WHERE conname = ANY(:n)"), {"n": list(CHECKS)}).all()
    return {str(r[0]): (str(r[1]), str(r[2])) for r in rows}


def test_r8_a_the_checks_hold_the_caps_of_the_store_and_the_file_runs_twice(world) -> None:  # noqa: F811
    before = _defs(world)
    assert set(before) == set(CHECKS)
    for name, (table, cap) in CHECKS.items():
        assert before[name][0] == table
        assert f"<= {cap}" in before[name][1] and "262144" not in before[name][1]
    # Each other condition of the CHECK stays.
    assert "'number'" in before["apps_manifest_package"][1]
    for name in ("apps_draft_files", "app_versions_files", "studio_draft_revisions_files"):
        assert "[0-9a-f]{64}" in before[name][1] and "'object'" in before[name][1]
        assert before[name][1].count("IS NULL") == 3
    with world.p.admin_engine.begin() as c:
        _exec_file(c, str(_MIGRATION))
    assert _defs(world) == before


def test_r8_b_an_app_of_3_mib_saves_publishes_reverts_and_rolls_back(world) -> None:  # noqa: F811
    ana = _user("ana", world.a)
    who = store.member_author(ana.email)
    assert len(json.dumps(BIG).encode()) > 3 * 1024 * 1024

    async def go() -> Any:
        pid = await _create(ana)
        first = await _put(ana, pid, BIG)
        async with tenant_session(world.a) as db:
            one = await store.publish_version(db, ana.email, pid, "First.", catalog={},
                                              files_expected_hash=first["draft_files_sha256"],
                                              studio_held=True)
        small = await _put(ana, pid, APP, based_on=first["draft_files_sha256"])
        async with tenant_session(world.a) as db:
            await store.publish_version(db, ana.email, pid, "Second.", catalog={},
                                        files_expected_hash=small["draft_files_sha256"],
                                        studio_held=True)
        async with tenant_session(world.a) as db:
            back = await store.revert_to_revision(db, ana.email, pid, 2, author=who,
                                                  studio_held=True)
        async with tenant_session(world.a) as db:
            draft = await store.get_draft_files(db, ana.email, pid, studio_held=True)
            rev = await store.get_revision(db, ana.email, pid, 2)
        async with tenant_session(world.a) as db:
            rolled = await store.rollback(db, ana.email, pid, 1, catalog={}, author=who,
                                          studio_held=True)
        return pid, one, back, draft, rev, rolled

    pid, one, back, draft, rev, rolled = _run(world, go)
    assert one is not None and back is not None and rolled is not None
    assert draft is not None and draft.files == BIG and draft.sha256 == _sha(BIG)
    assert rev is not None and rev.files == BIG
    with world.p.admin_engine.connect() as c:
        kept = c.execute(text("SELECT version, files FROM app_versions "
                              "WHERE app_id = CAST(:i AS uuid) ORDER BY version"),
                         {"i": pid}).all()
    assert [r[0] for r in kept] == [1, 2, 3]
    assert kept[0][1] == BIG and kept[1][1] == APP and kept[2][1] == BIG


@pytest.mark.parametrize(("name", "sql"), [
    ("apps_draft_files", "UPDATE apps SET draft_files = jsonb_build_object('a.ts', repeat('x', :n)), "
                         "draft_files_sha256 = repeat('a', 64) WHERE id = CAST(:i AS uuid)"),
    ("apps_manifest_package", "UPDATE apps SET manifest = manifest || jsonb_build_object("
                              "'x', repeat('x', :n)) WHERE id = CAST(:i AS uuid)"),
])
def test_r8_c_a_direct_write_over_the_cap_fails_the_check(world, name: str, sql: str) -> None:  # noqa: F811
    ana = _user("ana", world.a)

    async def go() -> Any:
        pid = await _create(ana)
        async with tenant_session(world.a) as db:
            await db.execute(text(sql), {"i": pid, "n": 200_000})
        try:
            async with tenant_session(world.a) as db:
                await db.execute(text(sql), {"i": pid, "n": CHECKS[name][1]})
        except DBAPIError as exc:
            return str(exc)
        return ""

    assert name in _run(world, go)
