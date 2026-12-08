"""``listing.json`` is not code, on a real database (PUB-2a, R8).

Spec: ``project-docs/specs/app_store.md`` §4 items 5 and 6. Code:
``gateway/studio/packages_store.py``. The hermetic half is
``test_studio_listing_file.py``. No migration.

The store calls the REAL gate (``code_right.code_refusal``). With no stored
code setting, each member gets ``code_off``: the code right is off. Each
statement runs on a phase-4 promoted scratch database as the
non-privileged app role, so FORCE RLS binds.

Run (a PRIVATE ladder database, one R8 suite at a time)::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_studio_listing_file_r8.py -v -rs

Without the database every test here SKIPS, and the run reads green. A skip
is not a pass.

**Acceptance.**

1. With the code right off, a draft whose files are only ``listing.json``
   saves, publishes, asks for approval and gets approval. It gets no
   ``SCREEN_REVIEW_WAITS`` and no ``FILES_NOT_READ``. The stored
   ``files_sha256`` covers ``listing.json``.
2. With the code right off, a draft with ``listing.json`` and one screen file
   is refused ``code_off``. A writer saves it and publishes it. When the
   right goes off again, a publish of it is refused, and its request for
   approval waits (``SCREEN_REVIEW_WAITS``).
3. The self approval of STU-CF-1a takes a version of ``listing.json`` alone
   only with its stored ``files_sha256``.
"""

from __future__ import annotations

import asyncio
import copy
import hashlib
import json
import uuid
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common.db import tenant_session
from gateway.studio import code_right
from gateway.studio import packages_store as store
from sqlalchemy import text

from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    promoted,
)
from tests.unit.test_studio_packages_store import MANIFEST

pytestmark = _DB_GATE

TAG = uuid.uuid4().hex[:8]
OLGA = f"olga.{TAG}@pub2a.test"
ABE = f"abe.{TAG}@pub2a.test"
ADMIN = f"admin.{TAG}@pub2a.test"
_LIKE = f"%.{TAG}@pub2a.test"
CATALOG: dict[str, str] = {}

LISTING = {"listing.json": json.dumps({"version": "1.0.0", "publisher": "aroh"})}
SCREEN = {"screens/App.tsx": "export default function App() { return null }\n"}


def _sha(files: dict[str, str]) -> str:
    canon = json.dumps(files, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canon.encode("utf-8")).hexdigest()


def _manifest() -> dict[str, Any]:
    d = copy.deepcopy(MANIFEST)
    d["id"] = f"listing-{TAG}-{uuid.uuid4().hex[:6]}"
    return d


def _drop_setting(world: Any) -> None:
    with world.p.admin_engine.begin() as c:
        c.execute(text("DELETE FROM org_settings WHERE key = :k AND organization_id = "
                       "CAST(:o AS uuid)"), {"k": code_right.SETTING_KEY, "o": world.p.org_a})


@pytest.fixture
def world(promoted):  # noqa: F811
    w = SimpleNamespace(p=promoted)
    _drop_setting(w)
    yield w
    _drop_setting(w)
    with promoted.admin_engine.begin() as c:
        ids = [str(r[0]) for r in c.execute(text(
            "SELECT id FROM apps WHERE owner_email LIKE :t"), {"t": _LIKE}).all()]
        for table, col in (("app_audit", "app_id"), ("studio_objects", "package_id"),
                           ("app_versions", "app_id"), ("studio_draft_revisions", "app_id")):
            c.execute(text(f"DELETE FROM {table} WHERE {col} = ANY(CAST(:ids AS uuid[]))"),
                      {"ids": ids})
        c.execute(text("DELETE FROM apps WHERE owner_email LIKE :t"), {"t": _LIKE})


def _go(world: Any, fn: Any) -> Any:
    async def go() -> Any:
        async with tenant_engine_scope(world.p.app_url.render_as_string(hide_password=False)):
            return await fn()
    return asyncio.run(go())


async def _package(org: str) -> str:
    async with tenant_session(org) as db:
        pkg = await store.create_package(db, OLGA, _manifest(), author=store.NO_HISTORY)
    return pkg.id


async def _save(org: str, pid: str, files: dict[str, str], based_on: str | None) -> Any:
    async with tenant_session(org) as db:
        return await store.save_draft_files(db, OLGA, pid, files, author=store.NO_HISTORY,
                                            expected_hash=based_on, studio_held=True)


async def _publish(org: str, pid: str, files_sha: str | None) -> Any:
    async with tenant_session(org) as db:
        return await store.publish_version(db, OLGA, pid, "", catalog=CATALOG,
                                           files_expected_hash=files_sha, studio_held=True)


async def _writers(org: str, writers: list[str]) -> None:
    async with tenant_session(org) as db:
        await code_right.save_writers(db, writers=writers, by=ADMIN)


def _version_files(world: Any, pid: str, v: int) -> tuple[Any, Any]:
    with world.p.admin_engine.connect() as c:
        row = c.execute(text(
            "SELECT files, files_sha256 FROM app_versions WHERE app_id = CAST(:p AS uuid) "
            "AND version = :v"), {"p": pid, "v": v}).one()
    return row[0], row[1]


# ── 1. A draft of listing.json alone, with the code right off ─────────────


def test_r8_listing_json_alone_saves_publishes_and_is_approved_with_the_right_off(
        world) -> None:
    a = world.p.org_a

    async def go() -> Any:
        async with tenant_session(a) as db:
            refusal = await code_right.code_refusal(db, OLGA, studio_held=True)
        pid = await _package(a)
        saved = await _save(a, pid, LISTING, None)
        version = await _publish(a, pid, saved.sha256)
        async with tenant_session(a) as db:
            asked = await store.request_org_approval(db, OLGA, pid, version.version)
        async with tenant_session(a) as db:
            approved = await store.approve_version(db, ABE, pid, version.version,
                                                   can_publish=True)
        return refusal, pid, saved, version, asked, approved

    refusal, pid, saved, version, asked, approved = _go(world, go)
    assert refusal == code_right.CODE_OFF
    assert saved.files == LISTING and saved.sha256 == _sha(LISTING)
    assert asked.review_status == "pending"
    assert approved.review_status == "approved"
    files, sha = _version_files(world, pid, version.version)
    assert files == LISTING and sha == _sha(LISTING)


# ── 2. listing.json beside a screen still needs the right and still waits ─


def test_r8_listing_json_beside_a_screen_needs_the_right_and_waits(world) -> None:
    a = world.p.org_a
    both = {**LISTING, **SCREEN}

    async def go() -> Any:
        pid = await _package(a)
        with pytest.raises(store.CodeRefused) as off:
            await _save(a, pid, both, None)
        await _writers(a, [OLGA])
        saved = await _save(a, pid, both, None)
        first = await _publish(a, pid, saved.sha256)
        _drop_setting(world)
        with pytest.raises(store.CodeRefused) as again:
            await _publish(a, pid, saved.sha256)
        async with tenant_session(a) as db:
            with pytest.raises(store.ApprovalConflict) as waits:
                await store.request_org_approval(db, OLGA, pid, first.version)
        return pid, off.value, first, again.value, waits.value

    pid, off, first, again, waits = _go(world, go)
    assert off.code == code_right.CODE_OFF and again.code == code_right.CODE_OFF
    assert str(waits) == store.SCREEN_REVIEW_WAITS
    files, sha = _version_files(world, pid, first.version)
    assert files == both and sha == _sha(both)


# ── 3. The self approval ───────────────────────────────────────────────────


def test_r8_the_self_approval_of_listing_json_alone_needs_its_hash(world) -> None:
    a = world.p.org_a

    async def go() -> Any:
        pid = await _package(a)
        saved = await _save(a, pid, LISTING, None)
        version = await _publish(a, pid, saved.sha256)
        v = version.version
        async with tenant_session(a) as db:
            with pytest.raises(store.ApprovalConflict) as unread:
                await store.self_approve_for_org(db, OLGA, pid, v, can_publish=True,
                                                 seen_version=v, files_sha256=None)
        async with tenant_session(a) as db:
            moved = await store.self_approve_for_org(db, OLGA, pid, v, can_publish=True,
                                                     seen_version=v,
                                                     files_sha256=saved.sha256)
        return unread.value, moved

    unread, moved = _go(world, go)
    assert str(unread) == store.SELF_NOT_READ
    assert moved.moved is True and moved.version.review_status == "approved"


# ── 4. The install lock (fix round 1, P1) ──────────────────────────────────


def test_r8_the_install_lock_needs_no_approval_for_listing_json_alone(world) -> None:
    """``lock_for_install`` reads ``code_paths``: a live version of
    listing.json alone needs no org approval for a group install or a share.
    A live version of listing.json and a screen still needs it."""
    a = world.p.org_a
    both = {**LISTING, **SCREEN}

    async def go() -> Any:
        only = await _package(a)
        saved = await _save(a, only, LISTING, None)
        await _publish(a, only, saved.sha256)
        async with tenant_session(a) as db:
            only_target = await store.lock_for_install(db, OLGA, only)
        await _writers(a, [OLGA])
        code = await _package(a)
        saved = await _save(a, code, both, None)
        await _publish(a, code, saved.sha256)
        async with tenant_session(a) as db:
            code_target = await store.lock_for_install(db, OLGA, code)
        return only_target, code_target

    only_target, code_target = _go(world, go)
    assert only_target.live_review == "auto"
    assert only_target.live_holds_code is False and only_target.live_screen is False
    assert only_target.approval_required is False
    assert code_target.live_review == "auto"
    assert code_target.live_holds_code is True and code_target.live_screen is True
    assert code_target.approval_required is True
