"""WS-STU CE-3a — a module in the draft of a package, on a real database (R8).

Spec: ``project-docs/specs/ai_studio_rows/CE-3.md``, section CE-3a (task
4957). Code: ``gateway/studio/packages_store.py`` (``merge_module_files``,
``save_draft_files``, ``publish_version``, ``runnable_tool_files``) and the
routes of ``gateway/routes/studio/packages.py``. No migration. The hermetic
half is ``tests/unit/test_studio_module_merge.py``.

The world, the people, the code right and the route helpers come from
``test_studio_publish_files_r8.py`` (G8b). Each member holds a REAL system
role, the routes ask the real resolver, and the store calls the real gate.
Each statement runs on a phase-4 promoted scratch database as the
non-privileged app role, so FORCE RLS binds.

Run (a PRIVATE ladder database)::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_studio_module_merge_r8.py -v -rs

Without the database every test here SKIPS, and the run reads green. A skip
is not a pass. ``tests/fences.json`` names this file in ``must_run``.

**Done when (CE-3a).**

a. A merge with a fresh ``based_on`` writes the five files under
   ``modules/<name>/`` and one ``mira`` revision, and keeps every other file.
b. A stale ``based_on``, a bad name, a sixth file or a draft past the cap
   writes nothing, and no revision.
c. A member save that changes, adds or drops a module is 409
   ``module_read_only``. So is an empty map on a draft with a module. A save
   that keeps each module file passes.
d. A publish holds the module, and ``runnable_tool_files`` runs none. A
   request and an approve of that version fail closed.
e. A package whose live version is a tool version refuses a merge. A package
   of another member or of another org answers None.
"""

from __future__ import annotations

from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common.db import tenant_session
from fastapi import HTTPException
from gateway.routes.studio import packages
from gateway.studio import packages_store as store
from sqlalchemy import text

from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_studio_publish_files_r8 import (  # noqa: F401 - fixtures
    APP,
    TOOL,
    _assert_non_priv,
    _call,
    _create,
    _draft,
    _each,
    _is_http,
    _publish,
    _put,
    _run,
    _sha,
    _store_publish,
    _user,
    _versions,
    world,
)

pytestmark = _DB_GATE

MODULE = {"SKILL.md": "# Count\n", "tool.json": "{\"name\": \"count\"}",
          "main.py": "print(1)\n", "requirements.lock": "", "smoke.json": "{}"}


def _under(name: str, files: dict[str, str]) -> dict[str, str]:
    return {f"modules/{name}/{k}": v for k, v in files.items()}


def _revs(w: Any, pid: str) -> list[tuple[Any, ...]]:
    """Each revision of a package, as the superuser, oldest first."""
    with w.p.admin_engine.connect() as c:
        return [tuple(r) for r in c.execute(text(
            "SELECT seq, author_kind, author, files, files_sha256 FROM studio_draft_revisions "
            "WHERE app_id = CAST(:i AS uuid) ORDER BY seq"), {"i": pid}).all()]


async def _merge(org: str, member: str, pid: str, name: Any = "count",
                 files: Any = None, *, based_on: str | None) -> Any:
    """The merge as the build of CE-3b calls it: ONE ``tenant_session(org)``
    and a direct store call. It answers the result, or the exception."""
    try:
        async with tenant_session(org) as db:
            return await store.merge_module_files(
                db, member, pid, name, MODULE if files is None else files,
                based_on=based_on, studio_held=True)
    except Exception as exc:
        return exc


# ── a. A fresh merge ───────────────────────────────────────────────────────


def test_r8_a_fresh_merge_writes_the_module_and_one_mira_revision(
        world, app_engine) -> None:  # noqa: F811
    _assert_non_priv(app_engine)
    ana = _user("ana", world.a)

    async def go() -> Any:
        pid = await _create(ana)
        saved = await _put(ana, pid, APP)
        before = _revs(world, pid)
        merged = await _merge(world.a, ana.email, pid, based_on=saved["draft_files_sha256"])
        again = await _merge(world.a, ana.email, pid, files={**MODULE, "main.py": "print(2)\n"},
                             based_on=_sha({**APP, **_under("count", MODULE)}))
        return pid, before, merged, again

    pid, before, merged, again = _run(world, go)
    want = {**APP, **_under("count", MODULE)}
    assert isinstance(merged, store.DraftFiles), merged
    assert merged.files == want and merged.sha256 == _sha(want)
    final = {**APP, **_under("count", {**MODULE, "main.py": "print(2)\n"})}
    assert isinstance(again, store.DraftFiles), again
    assert _draft(world, pid) == (final, _sha(final))
    revs = _revs(world, pid)
    assert len(revs) == len(before) + 2
    assert revs[-2][1:] == ("mira", store.MIRA, want, _sha(want))
    assert revs[-1][1:] == ("mira", store.MIRA, final, _sha(final))
    assert revs[-2][3]["screens/App.tsx"] == APP["screens/App.tsx"]


# ── b. Each refusal writes nothing ─────────────────────────────────────────


def test_r8_a_stale_or_bad_merge_writes_nothing(world) -> None:  # noqa: F811
    ana = _user("ana", world.a)
    big = {"screens/App.tsx": "x" * (store.MAX_FILES_BYTES - 1500)}

    async def go() -> Any:
        pid = await _create(ana)
        saved = await _put(ana, pid, APP)
        sha = saved["draft_files_sha256"]
        before = (_draft(world, pid), _revs(world, pid))
        stale = await _merge(world.a, ana.email, pid, based_on=None)
        bad_name = await _merge(world.a, ana.email, pid, "Count", based_on=sha)
        sixth = await _merge(world.a, ana.email, pid, files={**MODULE, "x.py": ""}, based_on=sha)
        after = (_draft(world, pid), _revs(world, pid))
        large = await _create(ana)
        put = await _put(ana, large, big)
        large_before = (_draft(world, large), _revs(world, large))
        capped = await _merge(world.a, ana.email, large, files={**MODULE, "main.py": "y" * 3000},
                              based_on=put["draft_files_sha256"])
        large_after = (_draft(world, large), _revs(world, large))
        return before, stale, bad_name, sixth, after, put, large_before, capped, large_after

    before, stale, bad_name, sixth, after, put, large_before, capped, large_after = _run(world, go)
    assert isinstance(stale, store.DraftChanged), stale
    assert isinstance(bad_name, store.PackageStoreError), bad_name
    assert isinstance(sixth, store.PackageStoreError), sixth
    assert after == before
    assert not isinstance(put, HTTPException), put.detail
    assert isinstance(capped, store.PackageStoreError | store.FilesLimitExceeded), capped
    assert large_after == large_before


# ── c. A member save keeps each module ─────────────────────────────────────


def test_r8_a_member_save_that_touches_a_module_is_409(world) -> None:  # noqa: F811
    ana = _user("ana", world.a)
    held = {**APP, **_under("count", MODULE)}
    bodies = {
        "change": {**held, "modules/count/main.py": "print(9)\n"},
        "add": {**held, **_under("new", MODULE)},
        "drop": {k: v for k, v in held.items() if k != "modules/count/smoke.json"},
        "empty": {},
    }

    async def go() -> Any:
        pid = await _create(ana)
        saved = await _put(ana, pid, APP)
        merged = await _merge(world.a, ana.email, pid, based_on=saved["draft_files_sha256"])
        before = (_draft(world, pid), _revs(world, pid))
        got = {k: await _put(ana, pid, body, based_on=merged.sha256)
               for k, body in bodies.items()}
        after = (_draft(world, pid), _revs(world, pid))
        fresh = await _create(ana)
        added = await _put(ana, fresh, _under("count", MODULE))
        kept_body = {**held, "screens/App.tsx": "export default function App() { return 7 }\n"}
        kept = await _put(ana, pid, kept_body, based_on=merged.sha256)
        return pid, before, got, after, fresh, added, kept_body, kept

    pid, before, got, after, fresh, added, kept_body, kept = _run(world, go)
    for key, answer in got.items():
        assert _is_http(answer, 409, "module_read_only"), (key, answer)
        assert answer.detail["message"] == store.MODULE_READ_ONLY_TEXT
    assert after == before
    assert _is_http(added, 409, "module_read_only"), added
    assert _draft(world, fresh) == (None, None)
    assert not isinstance(kept, HTTPException), kept.detail
    assert _draft(world, pid) == (kept_body, _sha(kept_body))
    assert _revs(world, pid)[-1][1] == "member"


# ── d. Publish keeps a module as inert source ──────────────────────────────


def test_r8_a_publish_holds_the_module_and_nothing_runs_it(world) -> None:  # noqa: F811
    ana = _user("ana", world.a)
    admin = _user("admin", world.a, publish_right=True)
    held = {**APP, **_under("count", MODULE)}

    async def go() -> Any:
        pid = await _create(ana)
        saved = await _put(ana, pid, APP)
        merged = await _merge(world.a, ana.email, pid, based_on=saved["draft_files_sha256"])
        published = await _publish(ana, pid, files_based_on=merged.sha256)
        async with tenant_session(world.a) as db:
            live = await store.runnable_tool_files(db, ana.email, pid)
        asked = await _call(ana, packages.request_approval, package_id=pid, version="1")
        with world.p.admin_engine.begin() as c:
            c.execute(text("UPDATE app_versions SET review_status = 'pending' "
                           "WHERE app_id = CAST(:p AS uuid) AND version = 1"), {"p": pid})
        approve = await _call(admin, packages.approve_approval, package_id=pid, version="1")
        return pid, published, live, asked, approve

    pid, published, live, asked, approve = _run(world, go)
    assert not isinstance(published, HTTPException), published.detail
    assert _versions(world, pid)[0][:3] == (1, held, _sha(held))
    assert live is not None and live.version == 1
    assert live.files is None and live.files_sha256 is None
    for answer in (asked, approve):
        assert _is_http(answer, 409, "review_conflict"), answer
        assert answer.detail["message"] == store.SCREEN_REVIEW_WAITS
    assert _versions(world, pid)[0][3] == "pending"


# ── e. A stored tool, another member and another org ───────────────────────


def test_r8_a_stored_tool_and_a_package_of_another_member_refuse_a_merge(
        world, app_engine) -> None:  # noqa: F811
    _assert_non_priv(app_engine)
    ana = _user("ana", world.a)
    bob = _user("bob", world.a)

    async def go() -> Any:
        tool = await _create(ana)
        await _store_publish(world.a, ana.email, tool, TOOL)
        tool_before = (_draft(world, tool), _revs(world, tool), _versions(world, tool))
        on_tool = await _merge(world.a, ana.email, tool, based_on=None)
        tool_after = (_draft(world, tool), _revs(world, tool), _versions(world, tool))
        pid = await _create(ana)
        saved = await _put(ana, pid, APP)
        before = (_draft(world, pid), _revs(world, pid))
        by_bob = await _merge(world.a, bob.email, pid, based_on=saved["draft_files_sha256"])
        in_b = await _merge(world.b, ana.email, pid, based_on=saved["draft_files_sha256"])
        after = (_draft(world, pid), _revs(world, pid))
        return tool_before, on_tool, tool_after, before, by_bob, in_b, after

    tool_before, on_tool, tool_after, before, by_bob, in_b, after = _run(world, go)
    assert isinstance(on_tool, store.ToolPublishRefused), on_tool
    assert str(on_tool) == store.TOOL_MODULE_REFUSED_TEXT
    assert tool_after == tool_before
    assert by_bob is None and in_b is None
    assert after == before
