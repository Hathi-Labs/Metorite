"""WS-STU LOOK-4c-1 (task 5074): the layout-report routes on a real database and a real Redis (R8).

Spec: ``project-docs/specs/studio_layouts.md`` §11.7, "Slice 4c", done when 2
and 3. Code: ``save_layout_report`` and ``get_layout_report`` of
``gateway/routes/studio/packages.py``, and the store
``gateway/studio/layout_reports.py``. The hermetic half is
``test_studio_layout_report.py``.

The REAL handlers run. The package read is the real store under FORCE RLS on
a phase-4 promoted scratch database, as the non-privileged app role. The
world is the world of ``test_studio_draft_files_r8.py``. The reports go to a
REAL Redis through the real ``TenantRedis`` wrapper and the real pool.

``HELD_R8_REDIS_URL`` names a PRIVATE Redis, because the suite runs FLUSHDB.
Never point it at a shared server. Run::

    docker run -d --rm --name look4c1-r8-redis -p 127.0.0.1:16471:6379 redis:7-alpine
    eval "$(bash scripts/dev_db.sh --export)"
    HELD_R8_REDIS_URL=redis://127.0.0.1:16471/0 \\
        uv run pytest tests/unit/test_studio_layout_report_r8.py -v -rs -p no:randomly

Without the database or the Redis every test here SKIPS, and the run reads
green. A skip is not a pass. ``tests/fences.json`` names this file in
``must_run``.

The fences (R7), each with its mutation:

* ``test_r8_the_owner_stores_one_key_under_the_org_with_a_ttl``. Mutation:
  build the key with no member part -> the key shape fails -> red.
* ``test_r8_another_member_or_org_stores_and_reads_nothing``. Mutation: skip
  the ``package is None`` test of ``_owned_draft_hash`` -> red.
* ``test_r8_a_report_of_an_older_draft_is_not_read``. Mutation: read the
  hash of the body in the GET, or drop the hash compare of the PUT -> red.
"""
from __future__ import annotations

import asyncio
import copy
import hashlib
import json
import os
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings
from fastapi import HTTPException
from gateway.routes.studio import packages
from gateway.routes.studio.actions import NOT_FOUND
from gateway.studio import layout_reports

from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_studio_draft_files_r8 import (  # noqa: F401
    TAG,
    _assert_non_priv,
    _call,
    _create,
    _email,
    _Request,
    _user,
    world,
)

REDIS_URL_ENV = "HELD_R8_REDIS_URL"
URL = os.environ.get(REDIS_URL_ENV, "").strip()

pytestmark = [_DB_GATE, pytest.mark.skipif(
    not URL, reason=f"{REDIS_URL_ENV} unset: R8 needs a PRIVATE real Redis. A skip is not a pass.")]

ROOT = Path(__file__).resolve().parents[1]
REPORT = json.loads((ROOT / "fixtures" / "studio_look_layout.json").read_text(
    encoding="utf-8"))["report"]


@pytest.fixture()
def real_redis(monkeypatch):
    import redis
    from acb_common import tenant_redis

    client = redis.Redis.from_url(URL, decode_responses=True)
    client.flushdb()
    monkeypatch.setattr(get_settings(), "redis_url", URL, raising=False)
    tenant_redis.reset_pool_for_tests()
    yield client
    client.flushdb()
    client.close()
    tenant_redis.reset_pool_for_tests()


@pytest.fixture(autouse=True)
def _each(world: Any, real_redis: Any, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    """As ``test_studio_draft_files_r8._each``, with Studio open. The code
    setting is not touched: the layout report needs no code right."""
    import acb_auth.access as access_mod

    monkeypatch.setenv("IDENTITY_CUTOVER", "1")
    monkeypatch.delenv("ACCESS_LEGACY_FALLBACK", raising=False)
    monkeypatch.setattr(access_mod, "_tables_missing", False)
    monkeypatch.setattr(get_settings(), "studio_orgs", "*")
    access_mod.invalidate()


def _run(world: Any, fn: Callable[[], Awaitable[Any]]) -> Any:  # noqa: F811
    """Run *fn* on a new loop, with a new Redis pool for that loop."""
    from acb_common import tenant_redis

    async def go() -> Any:
        tenant_redis.reset_pool_for_tests()
        async with tenant_engine_scope(world.p.app_url.render_as_string(hide_password=False)):
            return await fn()
    return asyncio.run(go())


def _body(based_on: str) -> dict[str, Any]:
    return {"based_on": based_on, "report": copy.deepcopy(REPORT)}


async def _store(user: Any, pid: str, body: Any) -> Any:
    return await _call(user, packages.save_layout_report, package_id=pid,
                       request=_Request(body))


async def _read(user: Any, pid: str) -> Any:
    return await _call(user, packages.get_layout_report, package_id=pid)


async def _drafted(user: Any) -> tuple[str, str]:
    """A new package of *user*, and the ``manifest_hash`` of its draft, as the
    package read gives it."""
    pid = await _create(user)
    got = await _call(user, packages.get_package, package_id=pid)
    assert not isinstance(got, HTTPException), got.detail
    return pid, got["package"]["manifest_hash"]


def _key(org: str, member: str, pid: str, sha: str) -> str:
    who = hashlib.sha256(member.encode("utf-8")).hexdigest()[:24]
    return f"cc:{org}:{layout_reports.REPORT_NAMESPACE}:{who}:{pid}:{sha}"


def test_r8_the_owner_stores_one_key_under_the_org_with_a_ttl(world, app_engine,  # noqa: F811
                                                                real_redis) -> None:
    """One key of the report, under the tenant prefix of the session org, with
    a TTL of 7200 s. No address sits in a key. ``out`` holds no code right,
    and stores all the same: a block page holds no code."""
    _assert_non_priv(app_engine)
    out = _user("out", world.a)

    async def go() -> Any:
        pid, sha = await _drafted(out)
        stored = await _store(out, pid, _body(sha))
        return pid, sha, stored, await _read(out, pid)

    pid, sha, stored, read = _run(world, go)
    assert stored == {"based_on": sha, "stored": True}
    key = _key(world.a, _email("out"), pid, sha)
    assert real_redis.keys("*") == [key]
    assert json.loads(real_redis.get(key)) == REPORT
    assert 0 < real_redis.ttl(key) <= layout_reports.REPORT_SECONDS
    assert not any(TAG in k or "@" in k for k in real_redis.keys("*"))
    assert read == {"based_on": sha, "report": REPORT}


def test_r8_another_member_or_org_stores_and_reads_nothing(world, real_redis) -> None:  # noqa: F811
    """Done when 3. bob does not own the package, and a member of org B owns
    nothing in org A. Each gets the one 404 body, stores nothing and reads
    nothing."""
    ana = _user("ana", world.a)
    bob = _user("bob", world.a)
    eve = _user("eve", world.b)

    async def go() -> Any:
        pid, sha = await _drafted(ana)
        stored = await _store(ana, pid, _body(sha))
        out = [await _store(bob, pid, _body(sha)), await _read(bob, pid),
               await _store(eve, pid, _body(sha)), await _read(eve, pid)]
        return pid, sha, stored, out

    pid, sha, stored, out = _run(world, go)
    assert not isinstance(stored, HTTPException)
    for answer in out:
        assert isinstance(answer, HTTPException) and answer.status_code == 404
        assert answer.detail == NOT_FOUND
    assert real_redis.keys("*") == [_key(world.a, _email("ana"), pid, sha)]


def test_r8_a_report_of_an_older_draft_is_not_read(world, real_redis) -> None:  # noqa: F811
    """Done when 2. After a draft save, the GET gives the new hash and no
    report, and a PUT with the old hash is 409 and stores nothing. The key of
    the old hash stays apart until its TTL ends it."""
    ana = _user("ana", world.a)

    async def go() -> Any:
        pid, old = await _drafted(ana)
        await _store(ana, pid, _body(old))
        before = await _read(ana, pid)
        got = await _call(ana, packages.get_package, package_id=pid)
        changed = {**got["package"]["manifest"], "name": "Visits 2"}
        saved = await _call(ana, packages.save_draft, package_id=pid,
                            request=_Request(changed), based_on=old)
        assert not isinstance(saved, HTTPException), saved.detail
        after = await _read(ana, pid)
        stale = await _store(ana, pid, _body(old))
        return pid, old, before, after, stale

    pid, old, before, after, stale = _run(world, go)
    assert before["based_on"] == old and before["report"] == REPORT
    assert after["based_on"] != old and after["report"] is None
    assert isinstance(stale, HTTPException) and stale.status_code == 409
    assert stale.detail["code"] == "draft_changed"
    assert real_redis.keys("*") == [_key(world.a, _email("ana"), pid, old)]
