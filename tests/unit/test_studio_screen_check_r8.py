"""WS-STU G16c-1 (task 4902): the check routes on a real database and a real Redis (R8).

Spec: ``project-docs/specs/ai_studio_rows/G16.md``, "G16c design",
acceptance 2, 3, 4, 6 and 7. Code: ``save_screen_check`` and
``get_screen_checks`` of ``gateway/routes/studio/packages.py``, and the
store ``gateway/studio/screen_checks.py``. The hermetic half is
``test_studio_screen_check.py``.

The REAL handlers run. The draft read is the real store under FORCE RLS on a
phase-4 promoted scratch database, as the non-privileged app role. The gate
is the real ``code_right.code_refusal``. The world is the world of
``test_studio_draft_files_r8.py``: ana and bob may write code, out may not.
The results go to a REAL Redis through the real ``TenantRedis`` wrapper and
the real pool.

``HELD_R8_REDIS_URL`` names a PRIVATE Redis, because the suite runs FLUSHDB.
Never point it at a shared server. Run::

    docker run -d --rm --name g16c-r8-redis -p 127.0.0.1:16399:6379 redis:7-alpine
    eval "$(bash scripts/dev_db.sh --export)"
    HELD_R8_REDIS_URL=redis://127.0.0.1:16399/0 \\
        uv run pytest tests/unit/test_studio_screen_check_r8.py -v -rs -p no:randomly

Without the database or the Redis every test here SKIPS, and the run reads
green. A skip is not a pass. ``tests/fences.json`` names this file in
``must_run``.

The fences (R7), each with its mutation:

* ``test_r8_the_owner_stores_one_hash_under_the_org_with_a_ttl``. Mutation:
  build the key with no member part -> the key shape fails -> red.
* ``test_r8_another_member_or_org_stores_and_reads_nothing``. Mutation: skip
  the ``found is None`` test of ``_checked_draft`` -> red.
* ``test_r8_a_code_refusal_or_a_fault_of_the_pause_read_stores_nothing``.
  Mutation: drop the ``refusal`` test -> red.
* ``test_r8_a_stale_based_on_stores_nothing`` and
  ``test_r8_the_read_answers_the_current_hash_only``. Mutation: drop the hash
  compare, or read the hash of the body -> red.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import os
from collections.abc import Awaitable, Callable
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings
from acb_common.db import tenant_session
from fastapi import HTTPException
from gateway.routes.studio import packages
from gateway.routes.studio.actions import NOT_FOUND
from gateway.studio import code_right, screen_checks
from sqlalchemy import text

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
    _put,
    _Request,
    _user,
    world,
)

REDIS_URL_ENV = "HELD_R8_REDIS_URL"
URL = os.environ.get(REDIS_URL_ENV, "").strip()

pytestmark = [_DB_GATE, pytest.mark.skipif(
    not URL, reason=f"{REDIS_URL_ENV} unset: R8 needs a PRIVATE real Redis. A skip is not a pass.")]

APP = "export default function App() {\n  return null\n}\n"
FILES = {"screens/Visits.tsx": APP, "screens/Pay.tsx": APP, "lib/util.ts": "export {}\n"}


def _sha(files: dict[str, str]) -> str:
    canon = json.dumps(files, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canon.encode("utf-8")).hexdigest()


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
    """As ``test_studio_draft_files_r8._each``: ana and bob on the writer
    list, not paused, and Studio open."""
    import acb_auth.access as access_mod

    monkeypatch.setenv("IDENTITY_CUTOVER", "1")
    monkeypatch.delenv("ACCESS_LEGACY_FALLBACK", raising=False)
    monkeypatch.setattr(access_mod, "_tables_missing", False)
    monkeypatch.setattr(get_settings(), "studio_orgs", "*")
    access_mod.invalidate()
    with world.p.admin_engine.begin() as c:
        c.execute(text("DELETE FROM org_settings WHERE key = :k AND organization_id = ANY("
                       "CAST(:orgs AS uuid[]))"),
                  {"k": code_right.SETTING_KEY, "orgs": [world.a, world.b]})

    async def writers() -> None:
        async with tenant_session(world.a) as db:
            await code_right.save_writers(db, writers=[_email("ana"), _email("bob")],
                                          by=_email("admin"))

    _run(world, writers)


def _run(world: Any, fn: Callable[[], Awaitable[Any]]) -> Any:  # noqa: F811
    """Run *fn* on a new loop, with a new Redis pool for that loop."""
    from acb_common import tenant_redis

    async def go() -> Any:
        tenant_redis.reset_pool_for_tests()
        async with tenant_engine_scope(world.p.app_url.render_as_string(hide_password=False)):
            return await fn()
    return asyncio.run(go())


def _body(based_on: str, entry: str = "screens/Pay.tsx", ok: bool = False) -> dict[str, Any]:
    return {"based_on": based_on, "entry": entry, "compiler": "esbuild-wasm@0.28.1",
            "runtime": "r1", "ok": ok,
            "errors": [] if ok else [f"{entry}:3:9 Expected ';' but found 'x'"]}


async def _check(user: Any, pid: str, body: Any) -> Any:
    return await _call(user, packages.save_screen_check, package_id=pid,
                       request=_Request(body))


async def _results(user: Any, pid: str) -> Any:
    return await _call(user, packages.get_screen_checks, package_id=pid)


async def _drafted(user: Any) -> tuple[str, str]:
    pid = await _create(user)
    saved = await _put(user, pid, FILES)
    assert not isinstance(saved, HTTPException), saved.detail
    return pid, saved["draft_files_sha256"]


def _key(org: str, member: str, pid: str, sha: str) -> str:
    who = hashlib.sha256(member.encode("utf-8")).hexdigest()[:24]
    return f"cc:{org}:{screen_checks.CHECK_NAMESPACE}:{who}:{pid}:{sha}"


def test_r8_the_owner_stores_one_hash_under_the_org_with_a_ttl(world, app_engine,  # noqa: F811
                                                                 real_redis) -> None:
    """Acceptance 6: one hash of entry to result, under the tenant prefix of
    the session org, with a TTL of 7200 s. No address sits in a key."""
    _assert_non_priv(app_engine)
    ana = _user("ana", world.a)

    async def go() -> Any:
        pid, sha = await _drafted(ana)
        bad = await _check(ana, pid, _body(sha))
        good = await _check(ana, pid, _body(sha, "screens/Visits.tsx", ok=True))
        return pid, sha, bad, good, await _results(ana, pid)

    pid, sha, bad, good, read = _run(world, go)
    assert sha == _sha(FILES)
    assert bad == {"based_on": sha, "entry": "screens/Pay.tsx", "ok": False}
    assert good["ok"] is True
    key = _key(world.a, _email("ana"), pid, sha)
    assert real_redis.keys("*") == [key]
    assert set(real_redis.hgetall(key)) == {"screens/Pay.tsx", "screens/Visits.tsx"}
    assert 0 < real_redis.ttl(key) <= screen_checks.CHECK_SECONDS
    assert not any(TAG in k or "@" in k for k in real_redis.keys("*"))
    assert read["based_on"] == sha
    assert read["screens"] == ["screens/Pay.tsx", "screens/Visits.tsx"]
    assert read["results"]["screens/Pay.tsx"]["ok"] is False
    assert read["results"]["screens/Pay.tsx"]["errors"] == [
        "screens/Pay.tsx:3:9 Expected ';' but found 'x'"]
    assert read["results"]["screens/Visits.tsx"]["ok"] is True


def test_r8_another_member_or_org_stores_and_reads_nothing(world, real_redis) -> None:  # noqa: F811
    """Acceptance 2 and 7. bob may write code but does not own the package,
    and a member of org B owns nothing in org A. Each gets the one 404 body."""
    ana = _user("ana", world.a)
    bob = _user("bob", world.a)
    eve = _user("eve", world.b)

    async def go() -> Any:
        pid, sha = await _drafted(ana)
        stored = await _check(ana, pid, _body(sha))
        out = [await _check(bob, pid, _body(sha)), await _results(bob, pid),
               await _check(eve, pid, _body(sha)), await _results(eve, pid)]
        return pid, sha, stored, out

    pid, sha, stored, out = _run(world, go)
    assert not isinstance(stored, HTTPException)
    for answer in out:
        assert isinstance(answer, HTTPException) and answer.status_code == 404
        assert answer.detail == NOT_FOUND
    assert real_redis.keys("*") == [_key(world.a, _email("ana"), pid, sha)]


def test_r8_a_code_refusal_or_a_fault_of_the_pause_read_stores_nothing(
        world, real_redis) -> None:  # noqa: F811
    """Acceptance 3: ``code_off`` (out is not on the list), ``code_paused``
    (the org is paused), and a fault of the pause read (a stored value that is
    not an object reads as ``code_off``). Each is 403 with the code, and no key
    exists after."""
    ana = _user("ana", world.a)
    out = _user("out", world.a)

    async def go() -> Any:
        own = await _create(out)
        off = [await _check(out, own, _body("a" * 64)), await _results(out, own)]
        pid, sha = await _drafted(ana)
        async with tenant_session(world.a) as db:
            await code_right.pause_code(db, by=_email("admin"))
        paused = [await _check(ana, pid, _body(sha)), await _results(ana, pid)]
        return pid, sha, off, paused

    pid, sha, off, paused = _run(world, go)
    for answer in off:
        assert isinstance(answer, HTTPException) and answer.status_code == 403
        assert answer.detail["code"] == "code_off"
    for answer in paused:
        assert isinstance(answer, HTTPException) and answer.status_code == 403
        assert answer.detail["code"] == "code_paused"
    with world.p.admin_engine.begin() as c:
        c.execute(text("UPDATE org_settings SET value = CAST('[1]' AS JSONB) "
                       "WHERE organization_id = CAST(:a AS uuid) AND key = :k"),
                  {"a": world.a, "k": code_right.SETTING_KEY})

    async def faulty() -> Any:
        return await _check(ana, pid, _body(sha))

    fault = _run(world, faulty)
    assert isinstance(fault, HTTPException) and fault.status_code == 403
    assert fault.detail["code"] == "code_off"
    assert real_redis.keys("*") == []


def test_r8_a_stale_based_on_stores_nothing(world, real_redis) -> None:  # noqa: F811
    """Acceptance 4: a result of an older read is 409 ``draft_changed``."""
    ana = _user("ana", world.a)

    async def go() -> Any:
        pid, old = await _drafted(ana)
        changed = dict(FILES, **{"screens/Pay.tsx": "export default 1\n"})
        assert not isinstance(await _put(ana, pid, changed, based_on=old), HTTPException)
        return await _check(ana, pid, _body(old))

    stale = _run(world, go)
    assert isinstance(stale, HTTPException) and stale.status_code == 409
    assert stale.detail["code"] == "draft_changed"
    assert real_redis.keys("*") == []


def test_r8_the_read_answers_the_current_hash_only(world, real_redis) -> None:  # noqa: F811
    """Acceptance 7: after a save, the results of the old hash never show,
    and the key of the old hash stays apart until its TTL ends it."""
    ana = _user("ana", world.a)

    async def go() -> Any:
        pid, old = await _drafted(ana)
        await _check(ana, pid, _body(old))
        before = await _results(ana, pid)
        changed = dict(FILES, **{"screens/Pay.tsx": "export default 1\n"})
        new = (await _put(ana, pid, changed, based_on=old))["draft_files_sha256"]
        after = await _results(ana, pid)
        return old, new, before, after

    old, new, before, after = _run(world, go)
    assert list(before["results"]) == ["screens/Pay.tsx"] and before["based_on"] == old
    assert after == {"based_on": new, "screens": ["screens/Pay.tsx", "screens/Visits.tsx"],
                     "results": {}}
