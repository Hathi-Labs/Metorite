"""WS-STU CE-4b — the catalog lists a module of an approved version, on a real database (R8).

Spec: ``project-docs/specs/ai_studio_rows/CE-4.md``, section "CE-4b
decisions" (task 5045). Code: ``module_rows`` and ``list_actions`` of
``gateway/routes/studio/actions.py``, and
``packages_store.approved_module_names``. The flag is
``STUDIO_MODULE_ACTIONS_ORGS`` (``routes/studio/flags.module_actions_allowed``).
No migration.

The world, the people and the route helpers come from
``test_studio_publish_files_r8.py`` (G8b). The version of modules and its
approve with ``files_sha256`` come from ``test_studio_code_approval_r8.py``
(CE-4a). The install is ``_seed`` of ``test_studio_package_install_r8.py``.
Each statement runs on a phase-4 promoted scratch database as the
non-privileged app role, so FORCE RLS binds.

Run (a PRIVATE ladder database)::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_studio_module_actions_r8.py -v -rs

Without the database every test here SKIPS, and the run reads green. A skip
is not a pass. ``tests/fences.json`` names this file in ``must_run``.

**Done when (CE-4b).**

a. With the flag on, an org install of an approved version of modules shows
   the row, with the exact shape.
b. No row shows for an install with no version, or for a ``pending`` or
   ``auto`` version.
c. No row shows for another org, for a group that the viewer is not in, for a
   paused package or for a paused install.
d. No row shows when the widest install is not approved, even beside a
   narrower approved install.
e. Past 200 module rows, the answer holds 200 rows and ``truncated: true``.
f. With the flag off, the answer is empty.
g. The default answer, ``catalog_rows`` and ``_skill_classes`` hold no
   ``module:`` row.
h. ``modules`` with ``app`` is 422.
"""

from __future__ import annotations

from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings
from acb_common.db import tenant_session
from acb_skills.studio_tools import _skill_classes
from fastapi import HTTPException
from gateway.routes.studio import actions
from gateway.studio import packages_store as store
from sqlalchemy import text

from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_studio_code_approval_r8 import (
    MODULE,
    _approve,
    _ask,
    _modules_package,
)
from tests.unit.test_studio_package_install_r8 import _seed
from tests.unit.test_studio_publish_files_r8 import (  # noqa: F401 - fixtures
    TAG,
    _assert_non_priv,
    _call,
    _create,
    _each,
    _email,
    _publish,
    _run,
    _user,
    _versions,
    world,
)

pytestmark = _DB_GATE

#: The group of bob, and a group that bob is not in.
MINE = f"mod{TAG}"
OTHER = f"modx{TAG}"
_KEYS = iter(range(100_000))


def _key() -> str:
    return f"/m4b{TAG}/{next(_KEYS)}"


@pytest.fixture(scope="module")
def groups(world: Any) -> Any:  # noqa: F811
    """Bob is in ``MINE``. Nobody is in ``OTHER``."""
    with world.p.admin_engine.begin() as c:
        bob = c.execute(text("SELECT id FROM app_user WHERE email = :e"),
                        {"e": _email("bob")}).scalar_one()
        for slug in (MINE, OTHER):
            gid = c.execute(text(
                "INSERT INTO org_group (organization_id, slug, display_name) "
                "VALUES (CAST(:o AS uuid), :s, :s) RETURNING id"),
                {"o": world.a, "s": slug}).scalar_one()
            if slug == MINE:
                c.execute(text(
                    "INSERT INTO org_group_member (group_id, user_id, organization_id) "
                    "VALUES (:g, :u, CAST(:o AS uuid))"), {"g": gid, "u": bob, "o": world.a})
    yield
    with world.p.admin_engine.begin() as c:
        c.execute(text("DELETE FROM org_group WHERE slug = ANY(:s)"), {"s": [MINE, OTHER]})


@pytest.fixture(autouse=True)
def _flags(world: Any, groups: Any, monkeypatch: pytest.MonkeyPatch) -> Any:  # noqa: F811
    """Both flags hold org A. Each test starts and ends with no install, so
    the rows of one test never show in another."""
    monkeypatch.setattr(get_settings(), "studio_code_approval_orgs", world.a)
    monkeypatch.setattr(get_settings(), "studio_module_actions_orgs", world.a)
    _drop_installs(world)
    yield
    _drop_installs(world)


def _drop_installs(w: Any) -> None:
    with w.p.admin_engine.begin() as c:
        c.execute(text(
            "DELETE FROM package_install WHERE app_id IN (SELECT id FROM apps "
            "WHERE owner_email LIKE :t)"), {"t": f"%.{TAG}@%"})


async def _approved(w: Any, owner: Any, admin: Any) -> str:
    """A package of *owner* whose version 1 holds the module ``count``, asked
    and approved with its ``files_sha256`` (CE-4a)."""
    pid = await _modules_package(w, owner)
    asked = await _ask(owner, pid)
    assert not isinstance(asked, HTTPException), asked.detail
    sha = _versions(w, pid)[0][2]
    approved = await _approve(admin, pid, {"files_sha256": sha})
    assert not isinstance(approved, HTTPException), approved.detail
    return pid


async def _list(user: Any, **kwargs: Any) -> Any:
    return await _call(user, actions.list_actions, **kwargs)


async def _modules(user: Any) -> Any:
    got = await _list(user, app=None, modules=True)
    assert not isinstance(got, HTTPException), got.detail
    return got


def _of(got: dict[str, Any], pid: str) -> list[dict[str, Any]]:
    return [r for r in got["actions"] if r["app"] == pid]


def _admin_sql(w: Any, sql: str, pid: str) -> None:
    with w.p.admin_engine.begin() as c:
        c.execute(text(sql), {"p": pid})


# ── a. The row of an approved org install ──────────────────────────────────


def test_r8_an_org_install_of_an_approved_version_shows_the_row(world, app_engine) -> None:  # noqa: F811
    _assert_non_priv(app_engine)
    ana, bob = _user("ana", world.a), _user("bob", world.a)
    admin = _user("admin", world.a, publish_right=True)

    async def go() -> Any:
        pid = await _approved(world, ana, admin)
        await _seed(world.a, app=pid, scope="org", member=admin.email, key=_key())
        return pid, await _modules(bob)

    pid, got = _run(world, go)
    assert got == {"actions": [{
        "id": f"module:{pid}.count", "title": "count", "source": "module", "class": "B",
        "input_schema": None, "output_schema": None, "connection": None,
        "app": pid, "version": 1, "runnable": False, "tool": None}]}
    assert len(got["actions"][0]["id"]) <= 84


# ── b. No version, pending, auto ───────────────────────────────────────────


def test_r8_no_row_for_a_draft_a_pending_or_an_auto_version(world) -> None:  # noqa: F811
    ana, bob = _user("ana", world.a), _user("bob", world.a)

    async def go() -> Any:
        draft = await _create(ana)
        async with tenant_session(world.a) as db:
            await store.merge_module_files(db, ana.email, draft, "count", MODULE,
                                           based_on=None, studio_held=True)
        await _seed(world.a, app=draft, scope=ana.email, member=ana.email, key=_key(),
                    version=None)
        pending = await _modules_package(world, ana)
        await _ask(ana, pending)
        await _seed(world.a, app=pending, scope="org", member=ana.email, key=_key())
        auto = await _modules_package(world, ana)
        await _seed(world.a, app=auto, scope="org", member=ana.email, key=_key())
        return draft, pending, auto, await _modules(ana), await _modules(bob)

    draft, pending, auto, by_ana, by_bob = _run(world, go)
    assert _versions(world, draft) == [], "the draft install has no version"
    assert _versions(world, pending)[0][3] == "pending"
    assert _versions(world, auto)[0][3] == "auto"
    assert by_ana == {"actions": []}
    assert by_bob == {"actions": []}


# ── c. Another org, a group, a paused package, a paused install ────────────


def test_r8_no_row_for_another_org(world, monkeypatch) -> None:  # noqa: F811
    monkeypatch.setattr(get_settings(), "studio_module_actions_orgs", "*")
    ana, bob = _user("ana", world.a), _user("bob", world.a)
    outsider = _user("bob", world.b)
    admin = _user("admin", world.a, publish_right=True)

    async def go() -> Any:
        pid = await _approved(world, ana, admin)
        await _seed(world.a, app=pid, scope="org", member=admin.email, key=_key())
        return pid, await _modules(bob), await _modules(outsider)

    pid, mine, other = _run(world, go)
    assert [r["id"] for r in _of(mine, pid)] == [f"module:{pid}.count"]
    assert other == {"actions": []}


def test_r8_a_group_install_shows_to_its_members_only(world) -> None:  # noqa: F811
    ana, bob = _user("ana", world.a), _user("bob", world.a)
    admin = _user("admin", world.a, publish_right=True)

    async def go() -> Any:
        theirs = await _approved(world, ana, admin)
        await _seed(world.a, app=theirs, scope=f"group:{OTHER}", member=admin.email,
                    key=_key())
        mine = await _approved(world, ana, admin)
        await _seed(world.a, app=mine, scope=f"group:{MINE}", member=admin.email, key=_key())
        return theirs, mine, await _modules(bob)

    theirs, mine, got = _run(world, go)
    assert _of(got, theirs) == []
    assert [r["id"] for r in _of(got, mine)] == [f"module:{mine}.count"]


def test_r8_no_row_for_a_paused_package_a_paused_or_an_ended_install(world) -> None:  # noqa: F811
    ana, bob = _user("ana", world.a), _user("bob", world.a)
    admin = _user("admin", world.a, publish_right=True)

    async def go() -> Any:
        app_paused = await _approved(world, ana, admin)
        await _seed(world.a, app=app_paused, scope="org", member=admin.email, key=_key())
        inst_paused = await _approved(world, ana, admin)
        await _seed(world.a, app=inst_paused, scope="org", member=admin.email, key=_key())
        inst_ended = await _approved(world, ana, admin)
        await _seed(world.a, app=inst_ended, scope="org", member=admin.email, key=_key())
        before = await _modules(bob)
        _admin_sql(world, "UPDATE apps SET paused_at = now() WHERE id = CAST(:p AS uuid)",
                   app_paused)
        _admin_sql(world, "UPDATE package_install SET state = 'paused' "
                          "WHERE app_id = CAST(:p AS uuid)", inst_paused)
        _admin_sql(world, "UPDATE package_install SET ends_at = now() - interval '1 minute' "
                          "WHERE app_id = CAST(:p AS uuid)", inst_ended)
        return app_paused, inst_paused, inst_ended, before, await _modules(bob)

    app_paused, inst_paused, inst_ended, before, after = _run(world, go)
    for pid in (app_paused, inst_paused, inst_ended):
        assert len(_of(before, pid)) == 1, pid
        assert _of(after, pid) == [], pid


# ── d. The widest install decides ──────────────────────────────────────────


def test_r8_no_row_when_the_widest_install_is_not_approved(world) -> None:  # noqa: F811
    ana, bob = _user("ana", world.a), _user("bob", world.a)
    admin = _user("admin", world.a, publish_right=True)

    async def go() -> Any:
        pid = await _approved(world, ana, admin)
        # Version 2 adds a module, and stays ``auto``.
        async with tenant_session(world.a) as db:
            draft = await store.get_draft_files(db, ana.email, pid, studio_held=True)
            assert draft is not None
            merged = await store.merge_module_files(
                db, ana.email, pid, "extra", MODULE, based_on=draft.sha256,
                studio_held=True)
        published = await _publish(ana, pid, files_based_on=merged.sha256)
        assert not isinstance(published, HTTPException), published.detail
        await _seed(world.a, app=pid, scope=f"group:{MINE}", member=admin.email,
                    key=_key(), version=1)
        narrow = await _modules(bob)
        await _seed(world.a, app=pid, scope="org", member=admin.email, key=_key(), version=2)
        return pid, narrow, await _modules(bob)

    pid, narrow, wide = _run(world, go)
    assert [r["version"] for r in _of(narrow, pid)] == [1]
    assert [v[3] for v in _versions(world, pid)] == ["approved", "auto"]
    assert _of(wide, pid) == []


# ── e. The cap ─────────────────────────────────────────────────────────────


def test_r8_past_200_rows_the_answer_is_cut_and_says_so(world) -> None:  # noqa: F811
    """A package holds at most 100 files, so 20 modules. Eleven packages hold
    201 modules, one more than the cap."""
    ana, bob = _user("ana", world.a), _user("bob", world.a)
    admin = _user("admin", world.a, publish_right=True)
    total = store.MAX_MODULE_ROWS + 1
    names = [f"m{i:03d}" for i in range(total)]
    chunks = [names[i:i + 20] for i in range(0, total, 20)]

    async def one(chunk: list[str]) -> str:
        pid = await _create(ana)
        sha = None
        async with tenant_session(world.a) as db:
            for name in chunk:
                merged = await store.merge_module_files(db, ana.email, pid, name, MODULE,
                                                        based_on=sha, studio_held=True)
                sha = merged.sha256
        published = await _publish(ana, pid, files_based_on=sha)
        assert not isinstance(published, HTTPException), published.detail
        await _ask(ana, pid)
        approved = await _approve(admin, pid, {"files_sha256": _versions(world, pid)[0][2]})
        assert not isinstance(approved, HTTPException), approved.detail
        await _seed(world.a, app=pid, scope="org", member=admin.email, key=_key())
        return pid

    async def go() -> Any:
        made = [(await one(chunk), chunk) for chunk in chunks]
        return made, await _modules(bob)

    made, got = _run(world, go)
    every = sorted((pid, name) for pid, chunk in made for name in chunk)
    assert len(every) == total
    assert got["truncated"] is True
    assert [r["id"] for r in got["actions"]] == [
        f"module:{pid}.{name}" for pid, name in every[:store.MAX_MODULE_ROWS]]


# ── f. The flag off ────────────────────────────────────────────────────────


def test_r8_with_the_flag_off_the_answer_is_empty(world, monkeypatch) -> None:  # noqa: F811
    ana, bob = _user("ana", world.a), _user("bob", world.a)
    admin = _user("admin", world.a, publish_right=True)

    async def go() -> Any:
        pid = await _approved(world, ana, admin)
        await _seed(world.a, app=pid, scope="org", member=admin.email, key=_key())
        on = await _modules(bob)
        monkeypatch.setattr(get_settings(), "studio_module_actions_orgs", world.b)
        other = await _modules(bob)
        monkeypatch.setattr(get_settings(), "studio_module_actions_orgs", "")
        return pid, on, other, await _modules(bob)

    pid, on, other, off = _run(world, go)
    assert len(_of(on, pid)) == 1
    assert other == {"actions": []}
    assert off == {"actions": []}


# ── g, h. The default answer, the catalog, the skill classes, the 422 ──────


def test_r8_the_default_answer_and_the_catalog_hold_no_module_row(world) -> None:  # noqa: F811
    ana, bob = _user("ana", world.a), _user("bob", world.a)
    admin = _user("admin", world.a, publish_right=True)

    async def go() -> Any:
        pid = await _approved(world, ana, admin)
        await _seed(world.a, app=pid, scope="org", member=admin.email, key=_key())
        default = await _list(bob, app=None)
        catalog = await _call(bob, lambda user: actions.catalog_rows(
            may_use=actions.member_check(user)))
        return pid, await _modules(bob), default, catalog

    pid, opted, default, catalog = _run(world, go)
    assert len(_of(opted, pid)) == 1, "the control: the opt-in answer holds the row"
    assert not isinstance(default, HTTPException), default.detail
    rows = default["actions"]
    assert rows, "the default answer holds the other rows"
    assert not [r for r in rows if str(r["id"]).startswith("module:")]
    assert not [r for r in rows if r.get("source") == "module"]
    assert not [r for r in catalog if str(r["id"]).startswith("module:")]
    assert not [k for k in _skill_classes(rows) if k.startswith("module:")]


def test_r8_modules_with_app_is_422(world) -> None:  # noqa: F811
    bob = _user("bob", world.a)
    got = _run(world, lambda: _list(bob, app="00000000-0000-0000-0000-000000000001",
                                    modules=True))
    assert isinstance(got, HTTPException) and got.status_code == 422, got
