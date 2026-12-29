"""The one-step template install of AI Studio on a real database (STU-K1a, R8).

Spec: ``project-docs/specs/ai_studio.md`` section 14, row K1. Code: the routes
``POST /studio/packages/from-template`` and ``GET /studio/templates`` in
``gateway/routes/studio/packages.py``, over ``acb_common/studio_templates``.
The hermetic half is ``test_studio_templates.py``.

The real handlers run on a phase-4 promoted scratch database, as the app role
with no BYPASSRLS, so FORCE RLS binds. Each call binds its org as the auth
layer does. Two organizations, and two members in org A.

Run (a PRIVATE ladder database, one R8 suite at a time, because the
``promoted`` fixture drops ``<db>_h3rls``)::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_studio_templates_r8.py -v -rs

Without the database every test here SKIPS, and the run reads green. A skip is
not a pass.

**Acceptance (K1a).** One call makes a private package of the member, publishes
it as version 1, writes the object rows, and keeps the private install of the
member. A second call for the same member and template is 409
``package_exists`` (the answer of the create route) and writes nothing. Another
member and org B see nothing.

**The retry and the race (K1a review).** A publish that fails after the
create leaves a draft, and a retry publishes that same draft. A catalog that
is down writes nothing. Two parallel calls end with one package and one
install.

**The mutations (R7).** M1: in ``create_from_template`` skip ``_publish_draft``.
The publish test goes red. M2: take the member from the body. The isolation
test goes red. M3: drop ``resume=True``. The retry test goes red. M4: drop
``first_of``. The race test goes red. M5: read the catalog after the create.
The catalog test goes red. M6: in ``_create_checked`` drop the hash compare of
the resumed draft. The hand-made draft test and the changed draft test go red.
M7: in ``_publish_draft`` drop the hash compare after the lock. No test here
turns red, because a PUT between the two sessions needs a timed race. The
compare is a second guard behind M6.
"""

from __future__ import annotations

import asyncio
import json
import uuid
from collections.abc import Awaitable, Callable
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_auth import UserContext, UserRole, build_access, direct_proof
from acb_common import get_settings
from acb_common import studio_templates as reg
from acb_common.db import bind_tenant, release_tenant, tenant_session
from acb_common.studio_access import Viewer
from fastapi import HTTPException
from gateway.routes.studio import packages
from gateway.studio import objects_store
from sqlalchemy import text

from tests.unit import _r8_lists as r8_lists
from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

TAG = uuid.uuid4().hex[:8]
ANA = f"ana.{TAG}@stuk1a.test"
BEN = f"ben.{TAG}@stuk1a.test"
ZED = f"zed.{TAG}@stuk1a.test"
TEMPLATE = "field-visits"


def _user(org: str, email: str) -> UserContext:
    return UserContext(email=email, role=UserRole.EMPLOYEE,
                       access=build_access(["feature:studio"]), organization_id=org)


class _Request:
    def __init__(self, payload: Any = None) -> None:
        self._raw = b"" if payload is None else json.dumps(payload).encode("utf-8")
        self.method, self.headers = "POST", {}
        self.url = SimpleNamespace(path="/studio/packages/from-template")

    async def stream(self) -> Any:
        yield self._raw


async def _call(route: str, org: str, email: str, payload: Any = None,
                pid: str | None = None) -> tuple[int, Any]:
    kwargs: dict[str, Any] = {"user": _user(org, email)}
    if pid is not None:
        kwargs["package_id"] = pid
    if route in ("create_from_template", "create_package", "publish"):
        kwargs["request"] = _Request(payload)
    token = bind_tenant(org)
    try:
        return 200, await getattr(packages, route)(**kwargs)
    except HTTPException as exc:
        return exc.status_code, exc.detail
    finally:
        release_tenant(token)


def _run(world: Any, fn: Callable[[], Awaitable[Any]]) -> Any:
    async def go() -> Any:
        async with tenant_engine_scope(world.p.app_url.render_as_string(hide_password=False)):
            return await fn()
    return asyncio.run(go())


@pytest.fixture
def world(promoted, monkeypatch):  # noqa: F811
    """Org A and org B, with Studio and the package host on for org A. Ana and
    Ben are active members of org A, and Zed is a member of org B. Every package has a slug that starts with
    ``field-visits-``, so the teardown removes the packages of the two members."""
    p = promoted
    monkeypatch.setattr(get_settings(), "studio_orgs", "*")
    monkeypatch.setattr(get_settings(), "package_host_orgs", p.org_a)
    with p.admin_engine.begin() as c:
        for email, org in ((ANA, p.org_a), (BEN, p.org_a), (ZED, p.org_b)):
            c.execute(text(
                "INSERT INTO app_user (email, display_name, role, status, organization_id) "
                "VALUES (:e, :e, 'employee', 'active', :org)"), {"e": email, "org": org})
    yield SimpleNamespace(p=p, a=p.org_a, b=p.org_b)
    with p.admin_engine.begin() as c:
        ids = [str(r[0]) for r in c.execute(text(
            "SELECT id FROM apps WHERE owner_email = ANY(:o)"), {"o": [ANA, BEN, ZED]}).all()]
        for sql in ("DELETE FROM package_install WHERE app_id = ANY(CAST(:ids AS uuid[]))",
                    "DELETE FROM app_audit WHERE app_id = ANY(CAST(:ids AS uuid[]))",
                    "DELETE FROM studio_objects WHERE package_id = ANY(CAST(:ids AS uuid[]))",
                    "DELETE FROM app_versions WHERE app_id = ANY(CAST(:ids AS uuid[]))",
                    "DELETE FROM apps WHERE id = ANY(CAST(:ids AS uuid[]))"):
            c.execute(text(sql), {"ids": ids})
        c.execute(text("DELETE FROM app_user WHERE email = ANY(:o)"), {"o": [ANA, BEN, ZED]})


def _apps(world: Any) -> list[tuple[Any, ...]]:
    with world.p.admin_engine.connect() as c:
        return [tuple(r) for r in c.execute(text(
            "SELECT id::text, owner_email, organization_id::text, visibility, status, "
            "live_version FROM apps WHERE owner_email = ANY(:o) ORDER BY created_at"),
            {"o": [ANA, BEN, ZED]}).all()]


def _installs(world: Any, pid: str) -> list[tuple[Any, ...]]:
    with world.p.admin_engine.connect() as c:
        return [tuple(r) for r in c.execute(text(
            "SELECT organization_id::text, version, scope_kind, scope_subject, installed_by "
            "FROM package_install WHERE app_id = CAST(:p AS uuid)"), {"p": pid}).all()]


def _objects(world: Any, pid: str) -> list[str]:
    with world.p.admin_engine.connect() as c:
        return [str(r[0]) for r in c.execute(text(
            "SELECT name FROM studio_objects WHERE package_id = CAST(:p AS uuid)"),
            {"p": pid}).all()]


def _versions(world: Any, pid: str) -> list[int]:
    with world.p.admin_engine.connect() as c:
        return [int(r[0]) for r in c.execute(text(
            "SELECT version FROM app_versions WHERE app_id = CAST(:p AS uuid) ORDER BY version"),
            {"p": pid}).all()]


def test_r8_one_call_makes_a_private_published_package_and_install(world) -> None:
    status, got = _run(world, lambda: _call("create_from_template", world.a, ANA,
                                            {"template": TEMPLATE}))
    assert status == 200, got
    pid = got["package"]["id"]
    assert got["package"]["visibility"] == "private"
    assert got["version"]["version"] == 1
    assert [o["name"] for o in got["objects"]] == ["visit"]
    (app,) = _apps(world)
    assert app[:5] == (pid, ANA, world.a, "private", "live")
    assert app[5] == 1
    assert _objects(world, pid) == ["visit"]
    (inst,) = _installs(world, pid)
    assert inst[0] == world.a and inst[1] == 1
    assert inst[2] == "private" and inst[4] == ANA


def test_r8_a_second_template_installs_with_its_own_object(world) -> None:
    """STU-K1c smoke: the support desk installs the same way, with its own object."""
    status, got = _run(world, lambda: _call("create_from_template", world.a, ANA,
                                            {"template": "support-desk"}))
    assert status == 200, got
    pid = got["package"]["id"]
    assert [o["name"] for o in got["objects"]] == ["ticket"]
    assert _objects(world, pid) == ["ticket"]
    (inst,) = _installs(world, pid)
    assert inst[1] == 1 and inst[2] == "private" and inst[4] == ANA


def test_r8_the_objects_are_synced_so_a_record_can_be_made(world) -> None:
    status, got = _run(world, lambda: _call("create_from_template", world.a, ANA,
                                            {"template": TEMPLATE}))
    assert status == 200, got
    pid = got["package"]["id"]

    async def make() -> Any:
        async with tenant_session(world.a) as db:
            obj = await objects_store.get_object_by_name(db, "visit", package_id=pid)
            assert obj is not None
            return await objects_store.create_record(
                db, ANA, obj.id, {"status": "planned", "customer": {"id": "acme-1"}}, package_id=pid,
                viewer=Viewer(ANA))

    rec = _run(world, make)
    assert rec is not None


def test_r8_another_member_and_org_b_see_nothing(world) -> None:
    status, got = _run(world, lambda: _call("create_from_template", world.a, ANA,
                                            {"template": TEMPLATE}))
    assert status == 200, got
    pid = got["package"]["id"]

    async def lists() -> Any:
        return (await _call("list_packages", world.a, BEN),
                await _call("list_packages", world.b, ZED),
                await _call("get_package", world.a, BEN, pid=pid),
                await _call("get_package", world.b, ZED, pid=pid))
    ben, org_b, ben_get, zed_get = _run(world, lists)
    assert ben_get[0] == 404 and zed_get[0] == 404
    assert ben[1]["packages"] == []
    assert org_b[1]["packages"] == []
    # Ben calls the route and gets his own package, never the one of Ana.
    status, mine = _run(world, lambda: _call("create_from_template", world.a, BEN,
                                             {"template": TEMPLATE}))
    assert status == 200 and mine["package"]["id"] != pid
    assert {i[4] for i in _installs(world, mine["package"]["id"])} == {BEN}
    assert {i[4] for i in _installs(world, pid)} == {ANA}


def test_r8_a_second_call_is_package_exists_and_writes_nothing(world) -> None:
    status, first = _run(world, lambda: _call("create_from_template", world.a, ANA,
                                              {"template": TEMPLATE}))
    assert status == 200, first
    before = _apps(world)
    status, got = _run(world, lambda: _call("create_from_template", world.a, ANA,
                                            {"template": TEMPLATE}))
    assert status == 409
    assert got["code"] == packages.PACKAGE_EXISTS
    assert got["package_id"] == first["package"]["id"]
    assert _apps(world) == before
    assert len(_installs(world, first["package"]["id"])) == 1


def test_r8_a_failed_publish_leaves_a_draft_and_the_retry_publishes_it(world, monkeypatch) -> None:
    real = objects_store.sync_objects
    calls = {"n": 0}

    async def flaky(*args: Any, **kwargs: Any) -> Any:
        calls["n"] += 1
        if calls["n"] == 1:
            raise objects_store.StoreBusy(objects_store._BUSY_MESSAGE)
        return await real(*args, **kwargs)

    monkeypatch.setattr(objects_store, "sync_objects", flaky)
    status, got = _run(world, lambda: _call("create_from_template", world.a, ANA,
                                            {"template": TEMPLATE}))
    assert status == 503 and got["code"] == packages.STORE_BUSY, got
    (draft,) = _apps(world)
    assert draft[1] == ANA and draft[4] == "draft" and draft[5] is None
    assert _installs(world, draft[0]) == []
    assert _versions(world, draft[0]) == []

    status, got = _run(world, lambda: _call("create_from_template", world.a, ANA,
                                            {"template": TEMPLATE}))
    assert status == 200, got
    assert got["package"]["id"] == draft[0]
    assert got["version"]["version"] == 1
    (app,) = _apps(world)
    assert app[0] == draft[0] and app[4] == "live" and app[5] == 1
    assert _versions(world, draft[0]) == [1]
    (inst,) = _installs(world, draft[0])
    assert inst[1] == 1 and inst[4] == ANA

    # A third call finds the live package, and the answer is 409 again.
    status, got = _run(world, lambda: _call("create_from_template", world.a, ANA,
                                            {"template": TEMPLATE}))
    assert status == 409 and got["code"] == packages.PACKAGE_EXISTS
    assert got["package_id"] == draft[0]
    assert len(_apps(world)) == 1


def _make_draft(world: Any, email: str, manifest: dict[str, Any]) -> str:
    async def go() -> str:
        token = bind_tenant(world.a)
        try:
            async with packages._tenant_session() as db:
                made = await packages.store.create_package(db, email, manifest, author=packages.store.NO_HISTORY)
                return str(made.id)
        finally:
            release_tenant(token)
    return _run(world, go)


def _put_manifest(world: Any, email: str, pid: str, manifest: dict[str, Any]) -> None:
    async def go() -> None:
        token = bind_tenant(world.a)
        try:
            async with packages._tenant_session() as db:
                assert await packages.store.update_manifest(db, email, pid, manifest, author=packages.store.NO_HISTORY)
        finally:
            release_tenant(token)
    _run(world, go)


def _assert_refused_and_untouched(world: Any, pid: str) -> None:
    status, got = _run(world, lambda: _call("create_from_template", world.a, ANA,
                                            {"template": TEMPLATE}))
    assert status == 409, got
    assert got["code"] == packages.PACKAGE_EXISTS and got["package_id"] == pid
    assert _versions(world, pid) == []
    assert _installs(world, pid) == []
    (app,) = _apps(world)
    assert app[0] == pid and app[4] == "draft" and app[5] is None


def test_r8_a_hand_made_draft_with_the_template_id_is_not_published(world) -> None:
    mine = dict(reg.get_template(TEMPLATE))
    mine["name"] = "My own field visits"
    mine["purpose"] = "Not the template."
    pid = _make_draft(world, ANA, mine)
    _assert_refused_and_untouched(world, pid)


def test_r8_a_leftover_draft_changed_by_put_is_not_published(world, monkeypatch) -> None:
    real = objects_store.sync_objects

    async def boom(*args: Any, **kwargs: Any) -> Any:
        raise objects_store.StoreBusy(objects_store._BUSY_MESSAGE)

    monkeypatch.setattr(objects_store, "sync_objects", boom)
    status, _ = _run(world, lambda: _call("create_from_template", world.a, ANA,
                                          {"template": TEMPLATE}))
    assert status == 503
    monkeypatch.setattr(objects_store, "sync_objects", real)
    (draft,) = _apps(world)
    changed = dict(reg.get_template(TEMPLATE))
    changed["purpose"] = "Changed after the failed call."
    _put_manifest(world, ANA, draft[0], changed)
    _assert_refused_and_untouched(world, draft[0])


def test_r8_the_retry_never_publishes_the_draft_of_another_member(world, monkeypatch) -> None:
    real = objects_store.sync_objects
    calls = {"n": 0}

    async def flaky(*args: Any, **kwargs: Any) -> Any:
        calls["n"] += 1
        if calls["n"] == 1:
            raise objects_store.StoreBusy(objects_store._BUSY_MESSAGE)
        return await real(*args, **kwargs)

    monkeypatch.setattr(objects_store, "sync_objects", flaky)
    status, _ = _run(world, lambda: _call("create_from_template", world.a, ANA,
                                          {"template": TEMPLATE}))
    assert status == 503
    (ana_draft,) = _apps(world)
    status, got = _run(world, lambda: _call("create_from_template", world.a, BEN,
                                            {"template": TEMPLATE}))
    assert status == 200, got
    assert got["package"]["id"] != ana_draft[0]
    after = {a[0]: a for a in _apps(world)}
    assert after[ana_draft[0]][4] == "draft" and after[ana_draft[0]][5] is None
    assert _installs(world, ana_draft[0]) == []


def test_r8_a_catalog_that_is_down_writes_nothing(world, monkeypatch) -> None:
    async def down(**_k: Any) -> Any:
        raise RuntimeError("catalog down")

    monkeypatch.setattr(packages.actions, "catalog_rows", down)
    status, got = _run(world, lambda: _call("create_from_template", world.a, ANA,
                                            {"template": TEMPLATE}))
    assert status == 503 and got["code"] == packages.CATALOG_UNAVAILABLE, got
    assert _apps(world) == []


def test_r8_two_parallel_calls_make_one_package_and_one_install(world) -> None:
    async def both() -> Any:
        return await asyncio.gather(
            _call("create_from_template", world.a, ANA, {"template": TEMPLATE}),
            _call("create_from_template", world.a, ANA, {"template": TEMPLATE}))

    answers = _run(world, both)
    statuses = sorted(a[0] for a in answers)
    assert statuses[0] == 200, answers
    assert statuses[1] in (409, 503), answers
    (app,) = _apps(world)
    assert app[4] == "live" and app[5] == 1
    assert _versions(world, app[0]) == [1]
    (inst,) = _installs(world, app[0])
    assert inst[4] == ANA


def test_r8_an_unknown_template_is_422_and_writes_nothing(world) -> None:
    for payload in ({"template": "nope"}, {}, {"template": ["field-visits"]}):
        status, got = _run(world, lambda p=payload: _call("create_from_template", world.a, ANA, p))
        assert status == 422, got
    assert _apps(world) == []


def test_r8_the_route_list_is_the_registry(world, monkeypatch) -> None:
    """WS-OPS OPM-1: with `OPS_APPS_ORGS` off (the default) the route serves the
    registry less the Operations listings. With the org on the flag it serves all.
    OPM-1c repair round 1: the Operations listings need `STUDIO_LOGIC_ORGS` too.
    Task 5554: the reference apps need `STUDIO_CODE_FIRST_ORGS`, off by default."""
    gated = reg.OPS_TEMPLATE_IDS | reg.CODE_TEMPLATE_IDS
    status, got = _run(world, lambda: _call("list_app_templates", world.a, ANA))
    assert status == 200
    assert got["templates"] == [dict(t) for t in reg.list_templates() if t["id"] not in gated]
    monkeypatch.setattr(get_settings(), "ops_apps_orgs", world.a)
    monkeypatch.setattr(get_settings(), "studio_logic_orgs", "")
    status, got = _run(world, lambda: _call("list_app_templates", world.a, ANA))
    assert status == 200
    assert [t["id"] for t in got["templates"]] == [
        t["id"] for t in reg.list_templates() if t["id"] not in gated]
    monkeypatch.setattr(get_settings(), "studio_logic_orgs", world.a)
    monkeypatch.setattr(get_settings(), "studio_code_first_orgs", world.a)
    status, got = _run(world, lambda: _call("list_app_templates", world.a, ANA))
    assert status == 200
    # Task 6415: a code-first org sees each reference app in place of the block template it replaces.
    assert got["templates"] == [dict(t) for t in reg.list_templates() if t["id"] not in reg.REPLACED_BY]
    # The reference apps come first in the gallery.
    assert {t["id"] for t in got["templates"][:len(reg.CODE_TEMPLATE_IDS)]} == reg.CODE_TEMPLATE_IDS
    status, got = _run(world, lambda: _call("list_app_templates", world.b, ZED))
    assert not {t["id"] for t in got["templates"]} & reg.CODE_TEMPLATE_IDS
    assert set(reg.REPLACED_BY) <= {t["id"] for t in got["templates"]}


# --- Task 5554 (STU-CF-EX): a reference app installs with its draft files ---------
# M8: in `create_from_template` skip the files. The files test goes red. M9: drop the
# files compare of a resumed draft. The changed-files test goes red. M10: drop the code
# gate from `_template_served`. The flag-off test goes red.

CODE = "quote-builder"


def _code_first(world: Any, monkeypatch: Any, *, code_right: bool) -> None:
    """Org A on code first. With *code_right*, each Studio member of org A writes code (D258).

    This world seeds no org role, so the resolver of ``feature:studio`` (``members_holding_studio``)
    would answer no for each member. ``test_studio_code_right_r8.py`` holds that resolver. Here the
    member holds Studio, and the code-right gate decides on the code setting alone."""
    async def held(_user: Any) -> bool:
        return True

    monkeypatch.setattr(packages, "_studio_held", held)
    monkeypatch.setattr(get_settings(), "studio_code_first_orgs", world.a)
    monkeypatch.setattr(get_settings(), "studio_code_open_orgs", world.a if code_right else "")


def _version_files(world: Any, pid: str) -> tuple[Any, Any]:
    with world.p.admin_engine.connect() as c:
        row = c.execute(text(
            "SELECT files, files_sha256 FROM app_versions WHERE app_id = CAST(:p AS uuid) AND version = 1"),
            {"p": pid}).first()
    return (None, None) if row is None else (row[0], row[1])


def test_r8_a_reference_app_installs_with_its_files(world, monkeypatch) -> None:
    _code_first(world, monkeypatch, code_right=True)
    status, got = _run(world, lambda: _call("create_from_template", world.a, ANA, {"template": CODE}))
    assert status == 200, got
    pid = got["package"]["id"]
    assert got["version"]["version"] == 1
    assert sorted(o["name"] for o in got["objects"]) == ["quote", "quote_line"]
    files, sha = _version_files(world, pid)
    assert files == reg.get_template_files(CODE)
    assert isinstance(sha, str) and len(sha) == 64
    (inst,) = _installs(world, pid)
    assert inst[1] == 1 and inst[4] == ANA


def test_r8_a_member_with_no_code_right_gets_403_and_nothing_is_written(world, monkeypatch) -> None:
    _code_first(world, monkeypatch, code_right=False)
    status, got = _run(world, lambda: _call("create_from_template", world.a, ANA, {"template": CODE}))
    assert status == 403, got
    assert got["code"] == "code_off"
    assert _apps(world) == []


def test_r8_off_the_flag_a_reference_app_is_422_and_writes_nothing(world, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "studio_code_open_orgs", world.a)
    status, got = _run(world, lambda: _call("create_from_template", world.a, ANA, {"template": CODE}))
    assert status == 422, got
    assert _apps(world) == []


def test_r8_a_failed_publish_of_a_reference_app_retries_with_the_same_files(world, monkeypatch) -> None:
    _code_first(world, monkeypatch, code_right=True)
    real = objects_store.sync_objects
    calls = {"n": 0}

    async def flaky(*args: Any, **kwargs: Any) -> Any:
        calls["n"] += 1
        if calls["n"] == 1:
            raise objects_store.StoreBusy(objects_store._BUSY_MESSAGE)
        return await real(*args, **kwargs)

    monkeypatch.setattr(objects_store, "sync_objects", flaky)
    status, _ = _run(world, lambda: _call("create_from_template", world.a, ANA, {"template": CODE}))
    assert status == 503
    (draft,) = _apps(world)
    assert draft[4] == "draft" and _versions(world, draft[0]) == []
    status, got = _run(world, lambda: _call("create_from_template", world.a, ANA, {"template": CODE}))
    assert status == 200, got
    assert got["package"]["id"] == draft[0]
    assert _version_files(world, draft[0])[0] == reg.get_template_files(CODE)


def test_r8_a_leftover_draft_with_other_files_is_not_published(world, monkeypatch) -> None:
    _code_first(world, monkeypatch, code_right=True)

    async def boom(*args: Any, **kwargs: Any) -> Any:
        raise objects_store.StoreBusy(objects_store._BUSY_MESSAGE)

    real = objects_store.sync_objects
    monkeypatch.setattr(objects_store, "sync_objects", boom)
    status, _ = _run(world, lambda: _call("create_from_template", world.a, ANA, {"template": CODE}))
    assert status == 503
    monkeypatch.setattr(objects_store, "sync_objects", real)
    (draft,) = _apps(world)
    changed = {**reg.get_template_files(CODE), "screens/quotes/extra.ts": "export const x = 1;\n"}

    async def edit() -> None:
        token = bind_tenant(world.a)
        try:
            held = await packages._studio_held(_user(world.a, ANA))
            async with packages._tenant_session() as db:
                found = await packages.store.get_draft_files(db, ANA, draft[0], studio_held=held)
                assert found is not None
                await packages.store.save_draft_files(db, ANA, draft[0], changed, author=packages.store.NO_HISTORY,
                                                      expected_hash=found.sha256, studio_held=held)
        finally:
            release_tenant(token)

    _run(world, edit)
    status, got = _run(world, lambda: _call("create_from_template", world.a, ANA, {"template": CODE}))
    assert status == 409, got
    assert got["code"] == packages.PACKAGE_EXISTS and got["package_id"] == draft[0]
    assert _versions(world, draft[0]) == []


def test_r8_the_switch_off_is_404_and_writes_nothing(world, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "studio_orgs", "")
    status, _ = _run(world, lambda: _call("create_from_template", world.a, ANA,
                                          {"template": TEMPLATE}))
    assert status == 404
    status, _ = _run(world, lambda: _call("list_app_templates", world.a, ANA))
    assert status == 404
    assert _apps(world) == []


def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    """An R8 suite that CI does not list still skips in silence when the
    database gate is disarmed. Match the argument line, not a mention."""
    assert "tests/unit/test_studio_templates_r8.py" in r8_lists.must_run()


def test_r8_a_reference_app_is_a_private_draft_of_its_member_in_its_org_only(world, monkeypatch) -> None:
    """Task 5554, the isolation of a code-first install. Ana installs a reference app in org A.
    (a) The package, its draft files and its version files live in org A only: Zed of org B sees
    nothing, by list and by id. (b) It is a private draft of Ana: one private install of hers,
    and no grant to anyone. (c) Ben, another member of org A, sees nothing by list or by id, and
    reads no file, because nobody shared it. A share of a code package needs an approved
    version (SBX-6c), and the share suites hold that path."""
    _code_first(world, monkeypatch, code_right=True)
    # Both orgs on code first and on the folder routes, so each 404 below is the isolation, not a flag.
    monkeypatch.setattr(get_settings(), "studio_code_first_orgs", f"{world.a},{world.b}")
    monkeypatch.setattr(get_settings(), "studio_folder_orgs", "*")
    status, got = _run(world, lambda: _call("create_from_template", world.a, ANA, {"template": CODE}))
    assert status == 200, got
    pid = got["package"]["id"]

    # (a) The rows sit in org A, and org B holds no row of a reference app.
    with world.p.admin_engine.connect() as c:
        org, visibility = c.execute(text(
            "SELECT organization_id::text, visibility FROM apps WHERE id = CAST(:p AS uuid)"), {"p": pid}).one()
        draft_files = c.execute(text(
            "SELECT draft_files FROM apps WHERE id = CAST(:p AS uuid)"), {"p": pid}).scalar()
        in_b = c.execute(text(
            "SELECT count(*) FROM apps WHERE organization_id = CAST(:b AS uuid) AND slug LIKE :s"),
            {"b": world.b, "s": f"{CODE}-%"}).scalar()
        version_orgs = {str(r[0]) for r in c.execute(text(
            "SELECT organization_id FROM app_versions WHERE app_id = CAST(:p AS uuid)"), {"p": pid}).all()}
        grants = c.execute(text(
            "SELECT count(*) FROM app_grants WHERE app_id = CAST(:p AS uuid)"), {"p": pid}).scalar()
    assert org == world.a and version_orgs == {world.a}
    assert draft_files == reg.get_template_files(CODE)
    assert in_b == 0

    async def reads(org_id: str, email: str) -> Any:
        return (await _call("list_packages", org_id, email),
                await _call("get_package", org_id, email, pid=pid),
                await _call("get_draft_files", org_id, email, pid=pid),
                await _call("get_draft_tree", org_id, email, pid=pid))

    zed_list, zed_get, zed_files, zed_tree = _run(world, lambda: reads(world.b, ZED))
    assert zed_list[1]["packages"] == []
    assert zed_get[0] == 404 and zed_files[0] == 404 and zed_tree[0] == 404

    # (b) A private draft of Ana: one private install, hers, and no grant.
    assert visibility == "private" and grants == 0
    (inst,) = _installs(world, pid)
    assert inst[0] == world.a and inst[2] == "private" and inst[4] == ANA
    ana_list, ana_get, ana_files, ana_tree = _run(world, lambda: reads(world.a, ANA))
    assert [p["id"] for p in ana_list[1]["packages"]] == [pid]
    assert ana_get[0] == 200 and ana_files[0] == 200 and ana_tree[0] == 200
    assert ana_files[1]["files"] == reg.get_template_files(CODE)

    # (c) Ben of org A sees nothing until somebody shares it.
    ben_list, ben_get, ben_files, ben_tree = _run(world, lambda: reads(world.a, BEN))
    assert ben_list[1]["packages"] == []
    assert ben_get[0] == 404 and ben_files[0] == 404 and ben_tree[0] == 404


# --- Tasks 6415, 6419, 6422, 6445, 6678, 6713, 6730 and 6746 (STU-CF-EX-3 to 6, 9, 11 to 13): a reference app replaces a block
# M11: serve a replaced block template to a code-first org. The 422 case goes red.
# M12: ask `_template_listed` in the publish. The republish case goes red.

#: Each reference app of a replace, with the objects that its install makes.
HEIRS: dict[str, list[str]] = {"purchasing": ["request", "request_item", "vendor_quote"],
                               "expenses": ["claim", "expense_line"],
                               "helpdesk": ["ticket", "ticket_reply"],
                               "recruiting": ["candidate", "candidate_note", "opening"],
                               "spare-parts": ["part", "part_move"],
                               "shipments": ["shipment", "shipment_event"],
                               "visits": ["visit", "visit_line"],
                               "surveys": ["survey", "survey_check", "survey_line", "survey_photo", "survey_reading"]}


@pytest.mark.parametrize("heir", sorted(HEIRS))
def test_r8_a_replacing_app_installs_with_its_files_and_its_objects(world, monkeypatch, heir: str) -> None:
    _code_first(world, monkeypatch, code_right=True)
    status, got = _run(world, lambda: _call("create_from_template", world.a, ANA, {"template": heir}))
    assert status == 200, got
    pid = got["package"]["id"]
    assert got["version"]["version"] == 1
    assert sorted(o["name"] for o in got["objects"]) == HEIRS[heir]
    files, sha = _version_files(world, pid)
    assert files == reg.get_template_files(heir)
    assert isinstance(sha, str) and len(sha) == 64


@pytest.mark.parametrize("replaced", sorted(reg.REPLACED_BY))
def test_r8_a_code_first_org_cannot_install_the_replaced_template(world, monkeypatch, replaced: str) -> None:
    _code_first(world, monkeypatch, code_right=True)
    status, got = _run(world, lambda: _call("create_from_template", world.a, ANA, {"template": replaced}))
    assert status == 422, got
    assert _apps(world) == []


@pytest.mark.parametrize("replaced", sorted(reg.REPLACED_BY))
def test_r8_a_package_of_the_replaced_template_still_publishes_after_the_flag(world, monkeypatch, replaced: str) -> None:
    """Off the flag, org A installs the block template as before. After the flag flip, the
    owner still publishes that package: the publish asks `_publish_served`, not
    `_template_listed`, so the answer is never 422 `template_off`."""
    status, got = _run(world, lambda: _call("create_from_template", world.a, ANA, {"template": replaced}))
    assert status == 200, got
    assert sorted(o["name"] for o in got["objects"]) == sorted(o["name"] for o in reg.get_template(replaced)["objects"])
    pid = got["package"]["id"]
    _code_first(world, monkeypatch, code_right=True)

    async def republish() -> tuple[int, Any]:
        token = bind_tenant(world.a)
        try:
            return 200, await packages._publish_draft(_user(world.a, ANA), pid, "", None, packages.ORIGIN_IDE)
        except HTTPException as exc:
            return exc.status_code, exc.detail
        finally:
            release_tenant(token)

    status, again = _run(world, republish)
    assert status == 200, again
    assert _versions(world, pid) == [1, 2]


# --- Task 6770: the id of an own app is free, also when a reference app has the same id -------------
# M15: ask `_template_served` in the publish. Each case of the first test goes red.
# M16: let `_publish_served` answer True for each id. `test_ops_listings_r8` goes red.


def _own_app(app_id: str) -> dict[str, Any]:
    """An app that a member made. Its id is only a word that the member chose."""
    return {"studio": 1, "id": app_id, "name": "My list", "purpose": "Keep my own list.",
            "objects": [{"name": "item", "fields": [{"key": "title", "type": "text"}]}]}


@pytest.mark.parametrize("app_id", sorted(reg.CODE_TEMPLATE_IDS))
def test_r8_off_the_flag_an_own_app_with_the_id_of_a_reference_app_publishes(world, app_id: str) -> None:
    """The gate hides the reference app in the gallery and at the install. It never blocks an app of the member."""
    assert get_settings().studio_code_first_orgs == ""

    async def make() -> str:
        status, got = await _call("create_package", world.a, ANA, payload=_own_app(app_id))
        assert status in (200, 201), got
        return str(got["package"]["id"])

    pid = _run(world, make)
    for version in (1, 2):
        status, got = _run(world, lambda: _call("publish", world.a, ANA, {}, pid))
        assert status == 200, got
        assert got["version"]["version"] == version
    # The reference app itself stays closed.
    status, got = _run(world, lambda: _call("create_from_template", world.a, ANA, {"template": app_id}))
    assert status == 422, got
    assert len(_apps(world)) == 1


# --- Task 6735: a lost reply of the Support desk and its second try never both land ----------------
# Mutation: drop the rule `one_entry_at_a_time` of `ticket_reply`. The test goes red.


def test_r8_one_reply_of_a_ticket_is_stored_once(world, monkeypatch) -> None:
    """The app names `<ticket id>:<place>` in each new reply. The write that comes second is refused as a whole:
    no reply, no count and no status. A reply from before the rule holds no slot, so many of them stay."""
    _code_first(world, monkeypatch, code_right=True)
    status, got = _run(world, lambda: _call("create_from_template", world.a, ANA, {"template": "helpdesk"}))
    assert status == 200, got
    pid = got["package"]["id"]

    async def go() -> None:
        async with tenant_session(world.a) as db:
            ticket = await objects_store.get_object_by_name(db, "ticket", package_id=pid)
            line = await objects_store.get_object_by_name(db, "ticket_reply", package_id=pid)
            who = Viewer(ANA)

            async def save(*writes: Any) -> Any:
                return await objects_store.apply_writes(db, ANA, package_id=pid, writes=writes, viewer=who)

            async def reply(rid: str, place: int, count: int, state: str = "open", **more: Any) -> Any:
                return await save(
                    objects_store.Write(op="update", object_id=ticket.id, record_id=rid,
                                        data={"reply_count": count, "status": state}),
                    objects_store.Write(op="create", object_id=line.id, parent=0, data={
                        "kind": "reply", "body": "Done.", "position": place, **more}))

            async def shown(rid: str) -> tuple[Any, Any, int]:
                t = await objects_store.get_record(db, ticket.id, rid, package_id=pid, viewer=who)
                page = await objects_store.query_records(
                    db, package_id=pid, object_id=line.id, viewer=who, limit=100, offset=0,
                    filter=[{"field": "ticket", "op": "eq", "value": rid}])
                return t.data["reply_count"], t.data["status"], len(page.records)

            one, two = [(await save(objects_store.Write(op="create", object_id=ticket.id, data={
                "number": f"TKT-2026-000{n}", "subject": "S", "status": "new", "reply_count": 0})))[0].id
                for n in (1, 2)]
            await reply(one, 1, 1)
            await reply(one, 2, 2)
            assert await shown(one) == (2, "open", 2)
            await reply(one, 3, 3, slot=f"{one}:3")
            with pytest.raises(objects_store.BatchError) as caught:
                await reply(one, 3, 4, "solved", slot=f"{one}:3")
            assert caught.value.cause.rule == "one_entry_at_a_time"
            assert await shown(one) == (3, "open", 3)
            await reply(one, 4, 4, slot=f"{one}:4")
            await reply(two, 3, 1, slot=f"{two}:3")
            assert (await shown(one), await shown(two)) == ((4, "open", 4), (1, "open", 1))

    _run(world, go)


# --- Task 6678 (STU-CF-EX-9): the stock of a part and its history never disagree ------------------
# The app saves the stock and its line in one write, and each line names its slot, `<part id>:<place>`.
# M13: drop the rule `one_change_at_a_time`. The race case goes red.
# M14: drop `hot` of `part_move.position` or of `part_move.part`. The long history case goes red.


def test_r8_two_changes_of_one_stock_never_both_land_and_a_long_history_opens(world, monkeypatch) -> None:
    from acb_common import studio_query

    _code_first(world, monkeypatch, code_right=True)
    status, got = _run(world, lambda: _call("create_from_template", world.a, ANA, {"template": "spare-parts"}))
    assert status == 200, got
    pid = got["package"]["id"]

    async def go() -> None:
        async with tenant_session(world.a) as db:
            part = await objects_store.get_object_by_name(db, "part", package_id=pid)
            move = await objects_store.get_object_by_name(db, "part_move", package_id=pid)
            who = Viewer(ANA)

            async def save(*writes: Any) -> Any:
                return await objects_store.apply_writes(db, ANA, package_id=pid, writes=writes, viewer=who)

            async def change(rid: str, after: float, place: int, email: str = ANA) -> Any:
                return await save(
                    objects_store.Write(op="update", object_id=part.id, record_id=rid,
                                        data={"on_hand": after, "move_count": place}),
                    objects_store.Write(op="create", object_id=move.id, parent=0, data={
                        "kind": "out", "quantity": 1, "stock_after": after, "position": place,
                        "slot": f"{rid}:{place}", "author_email": email}))

            async def refused(call: Any) -> str:
                with pytest.raises(objects_store.BatchError) as caught:
                    await call
                return str(caught.value.cause.rule)

            made = await save(objects_store.Write(op="create", object_id=part.id, data={
                "number": "BRG-6204", "name": "Bearing", "unit": "piece", "on_hand": 7, "move_count": 0}))
            rid = made[0].id

            async def now() -> tuple[Any, Any, int]:
                record = await objects_store.get_record(db, part.id, rid, package_id=pid, viewer=who)
                page = await objects_store.query_records(
                    db, package_id=pid, object_id=move.id, viewer=who, limit=100, offset=0,
                    filter=[{"field": "part", "op": "eq", "value": rid}], sort={"field": "position", "dir": "desc"})
                lines = page.records
                return record.data["on_hand"], lines[0].data["stock_after"], len(lines)

            await change(rid, 6, 1)
            assert await now() == (6, 6, 1)
            # Ben read a stock of 7 too. The store refuses his whole write, so the stock stays with its history.
            assert await refused(change(rid, 5, 1, BEN)) == "one_change_at_a_time"
            assert await now() == (6, 6, 1)
            assert await refused(change(rid, -1, 2)) == "no_stock_below_zero"
            assert await refused(save(objects_store.Write(op="create", object_id=part.id, data={
                "number": "BRG-6204", "name": "Second", "on_hand": 1}))) == "one_part_per_number"
            # Two parts that start with a stock hold a first line with no slot, and both land.
            for number in ("A", "B"):
                await save(objects_store.Write(op="create", object_id=part.id, data={"number": number, "name": number, "on_hand": 1}),
                           objects_store.Write(op="create", object_id=move.id, parent=0, data={"kind": "count", "quantity": 1, "position": 1}))
            for place in range(2, 7):
                await change(rid, 6 - place + 1, place)
            # Past the limit of a cold filter, the newest line still comes first.
            monkeypatch.setattr(studio_query, "SMALL_OBJECT", 3)
            assert await now() == (1, 1, 6)
            with pytest.raises(studio_query.QueryError):
                await objects_store.query_records(db, package_id=pid, object_id=move.id, viewer=who,
                                                  filter=[{"field": "reason", "op": "eq", "value": "x"}])

    _run(world, go)


def test_r8_a_part_whose_line_count_is_too_low_takes_the_next_change(world, monkeypatch) -> None:
    """Task 6678, D. Another door stores `move_count` 1 on a part with 3 lines. The slot after that count is
    taken, so the store refuses the change. The app counts from the newest line too (`lineCount` of `data.ts`, held by its own
    `tests/data.test.ts`), and that slot is free."""
    _code_first(world, monkeypatch, code_right=True)
    status, got = _run(world, lambda: _call("create_from_template", world.a, ANA, {"template": "spare-parts"}))
    assert status == 200, got
    pid = got["package"]["id"]

    async def go() -> None:
        async with tenant_session(world.a) as db:
            part = await objects_store.get_object_by_name(db, "part", package_id=pid)
            move = await objects_store.get_object_by_name(db, "part_move", package_id=pid)
            who = Viewer(ANA)

            async def use(rid: str, from_lines: bool = True) -> tuple[Any, Any]:
                record = await objects_store.get_record(db, part.id, rid, package_id=pid, viewer=who)
                page = await objects_store.query_records(
                    db, package_id=pid, object_id=move.id, viewer=who, limit=100, offset=0,
                    filter=[{"field": "part", "op": "eq", "value": rid}], sort={"field": "position", "dir": "desc"})
                newest = page.records[0].data["position"] if page.records and from_lines else 0
                place = max(record.data["move_count"], newest) + 1
                left = record.data["on_hand"] - 1
                await objects_store.apply_writes(db, ANA, package_id=pid, viewer=who, writes=(
                    objects_store.Write(op="update", object_id=part.id, record_id=rid, data={"on_hand": left, "move_count": place}),
                    objects_store.Write(op="create", object_id=move.id, parent=0, data={
                        "kind": "out", "quantity": 1, "stock_after": left, "position": place, "slot": f"{rid}:{place}"})))
                after = await objects_store.get_record(db, part.id, rid, package_id=pid, viewer=who)
                return after.data["on_hand"], after.data["move_count"]

            made = await objects_store.apply_writes(db, ANA, package_id=pid, viewer=who, writes=(
                objects_store.Write(op="create", object_id=part.id, data={
                    "number": "EDGE", "name": "Edge", "unit": "piece", "on_hand": 9, "move_count": 0}),))
            rid = made[0].id
            assert [await use(rid) for _ in range(3)] == [(8, 1), (7, 2), (6, 3)]
            await objects_store.apply_writes(db, ANA, package_id=pid, viewer=who, writes=(
                objects_store.Write(op="update", object_id=part.id, record_id=rid, data={"move_count": 1}),))
            with pytest.raises(objects_store.BatchError) as caught:
                await use(rid, from_lines=False)
            assert caught.value.cause.rule == "one_change_at_a_time"
            assert [await use(rid) for _ in range(2)] == [(5, 4), (4, 5)]

    _run(world, go)


# --- Task 6713 (STU-CF-EX-11): the shipments app ----------------------------------------------------
# The app saves the change of a shipment and its line in one write, and each line names its slot.
# M15: drop the rule `one_change_at_a_time` of `shipment_event`. The race cases go red.
# M16: drop the rule `delivered_has_a_receiver`. The receiver case goes red.
# M17: drop `hot` of `shipment.due` or of `shipment.work`. The due case goes red.


def _shipments(world: Any, monkeypatch: Any) -> str:
    _code_first(world, monkeypatch, code_right=True)
    status, got = _run(world, lambda: _call("create_from_template", world.a, ANA, {"template": "shipments"}))
    assert status == 200, got
    return got["package"]["id"]


async def _ship_objects(db: Any, pid: str) -> tuple[str, str]:
    ship = await objects_store.get_object_by_name(db, "shipment", package_id=pid)
    event = await objects_store.get_object_by_name(db, "shipment_event", package_id=pid)
    return ship.id, event.id


def _new_ship(oid: str, reference: str, **more: Any) -> Any:
    return objects_store.Write(op="create", object_id=oid, data={
        "reference": reference, "customer": "Lotus", "packages": 1, "stage": "booked", "due": "2026-12-23", "event_count": 1, **more})


def _ship_change(ids: tuple[str, str], rid: str, place: int, data: dict[str, Any], email: str = ANA) -> tuple[Any, ...]:
    return (objects_store.Write(op="update", object_id=ids[0], record_id=rid, data={**data, "event_count": place}),
            objects_store.Write(op="create", object_id=ids[1], parent=0, data={
                "kind": "moved", "stage": data.get("stage", "booked"), "position": place, "slot": f"{rid}:{place}", "author_email": email}))


async def _ship_save(db: Any, pid: str, *writes: Any, who: str = ANA) -> Any:
    return await objects_store.apply_writes(db, who, package_id=pid, writes=writes, viewer=Viewer(ANA))


async def _ship_refused(call: Any) -> str:
    with pytest.raises(objects_store.BatchError) as caught:
        await call
    return str(caught.value.cause.rule)


async def _ship_door(world: Any, pid: str, payload: Any, query: dict[str, str] | None = None) -> tuple[int, Any]:
    """The door of `shipment_update` for Ana: a click with its proof, or a card with its *query*."""
    from fastapi.responses import JSONResponse
    from gateway.routes.studio import invoke

    path = f"/studio/apps/{pid}/actions/shipment_update"
    request = _Request(payload)
    request.url = SimpleNamespace(path=path)
    request.query_params = query or {}  # type: ignore[attr-defined]
    if query is None:
        request.headers = {direct_proof.HEADER: direct_proof.sign(get_settings().studio_direct_key, ANA, "POST", path)}
    invoke._IN_FLIGHT.clear()
    token = bind_tenant(world.a)
    try:
        got = await invoke.invoke_action(pid, "shipment_update", request=request, user=_user(world.a, ANA))
    except HTTPException as exc:
        return exc.status_code, exc.detail
    finally:
        release_tenant(token)
    return (got.status_code, json.loads(got.body)) if isinstance(got, JSONResponse) else (200, got)


def test_r8_two_members_move_one_shipment_at_once_and_one_lands(world, monkeypatch) -> None:
    pid = _shipments(world, monkeypatch)

    async def go() -> None:
        async with tenant_session(world.a) as db:
            ids = await _ship_objects(db, pid)
            rid = (await _ship_save(db, pid, _new_ship(ids[0], "SO-1")))[0].id

        async def press(stage: str, email: str) -> str:
            # Each member has a session of their own, so the two writes meet in the store.
            async with tenant_session(world.a) as db:
                try:
                    await _ship_save(db, pid, *_ship_change(ids, rid, 2, {"stage": stage}, email), who=email)
                    return stage
                except objects_store.BatchError as exc:
                    return str(exc.cause.rule)

        ends = await asyncio.gather(press("picked up", ANA), press("customs", BEN))
        assert "one_change_at_a_time" in ends, ends
        won = next(e for e in ends if e != "one_change_at_a_time")
        async with tenant_session(world.a) as db:
            record = await objects_store.get_record(db, ids[0], rid, package_id=pid, viewer=Viewer(ANA))
            page = await objects_store.query_records(db, package_id=pid, object_id=ids[1], viewer=Viewer(ANA),
                                                     filter=[{"field": "shipment", "op": "eq", "value": rid}])
        # The stage is the stage of the one line that landed.
        assert record.data["stage"] == won and [r.data["stage"] for r in page.records] == [won]

    _run(world, go)


def test_r8_two_members_give_one_shipment_a_new_day_and_the_history_agrees(world, monkeypatch) -> None:
    """An update writes the place, the day and its line in one write. Two at once: the day of the shipment is the day of
    the one line that landed, and that line holds the day before it. M18: drop the option `updated`. This case goes red."""
    pid = _shipments(world, monkeypatch)

    async def go() -> None:
        async with tenant_session(world.a) as db:
            ids = await _ship_objects(db, pid)
            rid = (await _ship_save(db, pid, _new_ship(ids[0], "SO-1", due="2026-12-20")))[0].id

        async def press(day: str, place: str, email: str) -> str:
            async with tenant_session(world.a) as db:
                try:
                    await _ship_save(
                        db, pid,
                        objects_store.Write(op="update", object_id=ids[0], record_id=rid,
                                            data={"due": day, "last_place": place, "event_count": 2}),
                        objects_store.Write(op="create", object_id=ids[1], parent=0, data={
                            "kind": "updated", "stage": "booked", "due": day, "due_before": "2026-12-20", "place": place,
                            "position": 2, "slot": f"{rid}:2", "author_email": email}), who=email)
                    return day
                except objects_store.BatchError as exc:
                    return str(exc.cause.rule)

        ends = await asyncio.gather(press("2026-12-26", "Vapi", ANA), press("2026-12-28", "Surat", BEN))
        assert ends.count("one_change_at_a_time") == 1, ends
        won = next(e for e in ends if e != "one_change_at_a_time")
        async with tenant_session(world.a) as db:
            record = await objects_store.get_record(db, ids[0], rid, package_id=pid, viewer=Viewer(ANA))
            page = await objects_store.query_records(db, package_id=pid, object_id=ids[1], viewer=Viewer(ANA),
                                                     filter=[{"field": "shipment", "op": "eq", "value": rid}])
            late = await objects_store.query_records(db, package_id=pid, object_id=ids[0], viewer=Viewer(ANA),
                                                     filter=[{"field": "due", "op": "lt", "value": "2026-12-23"}])
        lines = [(r.data["due"], r.data["due_before"], r.data["place"]) for r in page.records]
        assert lines == [(won, "2026-12-20", record.data["last_place"])] and record.data["due"] == won
        assert len(late.records) == 0

    _run(world, go)


def test_r8_a_card_of_an_old_shipment_is_refused_after_approve(world, monkeypatch) -> None:
    """Ana presses, and her card waits. Ben moves the shipment. Then Ana approves. The card names `files`, so the door
    answers 409 ``record_changed``, and only the line of Ben is stored."""
    from gateway import app_requests

    pid = _shipments(world, monkeypatch)
    monkeypatch.setattr(get_settings(), "app_requests_orgs", "*")

    async def door(payload: Any, request_id: str | None = None) -> tuple[int, Any]:
        return await _ship_door(world, pid, payload, {"ask": "1"} if request_id is None else {"request_id": request_id})

    async def go() -> None:
        async with tenant_session(world.a) as db:
            ids = await _ship_objects(db, pid)
            rid = (await _ship_save(db, pid, _new_ship(ids[0], "SO-1")))[0].id

        async def ask(place: int, stage: str) -> str:
            status, asked = await door({"id": rid, "data": {
                "stage": stage, "files": [], "event_count": place,
                "events": [{"data": {"kind": "moved", "stage": stage, "position": place, "slot": f"{rid}:{place}"}}]}})
            assert status == 202, asked
            return str(asked["request_id"])

        async def approve(request_id: str) -> tuple[int, Any]:
            async with tenant_session(world.a) as db:
                await app_requests.decide(db, org=world.a, member=ANA, request_id=request_id, decision="approve",
                                          idempotency_key=uuid.uuid4().hex)
            return await door(None, request_id)

        async def stages() -> tuple[Any, list[Any]]:
            async with tenant_session(world.a) as db:
                record = await objects_store.get_record(db, ids[0], rid, package_id=pid, viewer=Viewer(ANA))
                page = await objects_store.query_records(db, package_id=pid, object_id=ids[1], viewer=Viewer(ANA),
                                                         filter=[{"field": "shipment", "op": "eq", "value": rid}],
                                                         sort={"field": "position", "dir": "asc"})
            return record.data["stage"], [r.data["stage"] for r in page.records]

        held = await ask(2, "picked up")
        async with tenant_session(world.a) as db:
            await _ship_save(db, pid, *_ship_change(ids, rid, 2, {"stage": "customs"}, BEN), who=BEN)
        status, detail = await approve(held)
        assert (status, detail["code"]) == (409, "record_changed"), detail
        assert await stages() == ("customs", ["customs"])
        # A card that rests on the shipment as it is lands whole.
        status, done = await approve(await ask(3, "in transit"))
        assert status == 200, done
        assert await stages() == ("in transit", ["customs", "in transit"])

    try:
        _run(world, go)
    finally:
        with world.p.admin_engine.begin() as c:
            c.execute(text("DELETE FROM pm_agent_runs WHERE app = 'studio' AND member_email = ANY(:o)"), {"o": [ANA, BEN]})


@pytest.mark.parametrize("path", ["click", "card"])
def test_r8_a_proof_stays_through_an_opening_again_and_a_second_delivery(world, monkeypatch, path) -> None:
    """The writes of `changePlan`: deliver with a file, open again, deliver with a second file. The store ties a file to one
    field of one record, so the opening again leaves `proof` alone. M19: send the proof in `files` on an opening again."""
    from gateway import app_requests
    from gateway.studio import files_store

    pid = _shipments(world, monkeypatch)
    monkeypatch.setattr(get_settings(), "app_requests_orgs", "*")
    monkeypatch.setattr(get_settings(), "studio_direct_key", "k" * 48)

    async def go() -> None:
        async with tenant_session(world.a) as db:
            ids = await _ship_objects(db, pid)
            rid = (await _ship_save(db, pid, _new_ship(ids[0], "SO-1")))[0].id

        async def upload(field: str = "proof") -> str:
            async with tenant_session(world.a) as db:
                return await files_store.stage_file(
                    db, ANA, package_id=pid, object_id=ids[0], field_key=field, name="sign.pdf", mime="application/pdf", size_bytes=4,
                    object_key=f"{world.a}/{files_store.UPLOAD_SLUG}/{uuid.uuid4().hex}", sha256="0" * 64)

        async def save(place: int, **data: Any) -> tuple[int, Any]:
            kind, stage = ("delivered", "delivered") if data["stage"] == "delivered" else ("opened again", data["stage"])
            payload = {"id": rid, "data": {**data, "event_count": place, "events": [
                {"data": {"kind": kind, "stage": stage, "position": place, "slot": f"{rid}:{place}"}}]}}
            if path == "click":
                return await _ship_door(world, pid, payload)
            status, asked = await _ship_door(world, pid, payload, {"ask": "1"})
            if status != 202:
                return status, asked
            async with tenant_session(world.a) as db:
                await app_requests.decide(db, org=world.a, member=ANA, request_id=str(asked["request_id"]), decision="approve",
                                          idempotency_key=uuid.uuid4().hex)
            return await _ship_door(world, pid, None, {"request_id": str(asked["request_id"])})

        async def held(*files: str) -> bool:
            async with tenant_session(world.a) as db:
                record = await objects_store.get_record(db, ids[0], rid, package_id=pid, viewer=Viewer(ANA))
                wanted = [("proof", f) for f in files]
                got = await files_store.held_files(db, package_id=pid, object_id=ids[0], record_id=rid, wanted=wanted)
            return got == set(wanted) and [f["id"] for f in record.data["proof"]] == list(files)

        first, second = await upload(), await upload()
        status, out = await save(2, stage="delivered", receiver="Farah", proof=[{"id": first}], earlier_proof=None, files=[])
        assert status == 200, out
        # The write of before this fix: the id of a proof in the documents. The store refuses it.
        status, out = await save(3, stage="customs", receiver=None, proof=[], files=[{"id": first}])
        assert status == 422 and "takes a file that you uploaded to this field" in json.dumps(out), out
        status, out = await save(3, stage="customs", receiver=None, delivered_at=None, files=[])
        assert status == 200, out
        assert await held(first)
        status, out = await save(4, stage="delivered", receiver="Rohan", proof=[{"id": first}, {"id": second}], earlier_proof=first, files=[])
        assert status == 200, out
        assert await held(first, second)

    try:
        _run(world, go)
    finally:
        with world.p.admin_engine.begin() as c:
            c.execute(text("DELETE FROM pm_agent_runs WHERE app = 'studio' AND member_email = ANY(:o)"), {"o": [ANA, BEN]})


def test_r8_the_store_holds_the_rules_of_a_shipment_from_each_door(world, monkeypatch) -> None:
    pid = _shipments(world, monkeypatch)

    async def go() -> None:
        async with tenant_session(world.a) as db:
            ids = await _ship_objects(db, pid)

            async def set_to(rid: str, **data: Any) -> Any:
                return await _ship_save(db, pid, objects_store.Write(op="update", object_id=ids[0], record_id=rid, data=data))

            async def work(rid: str) -> Any:
                return (await objects_store.get_record(db, ids[0], rid, package_id=pid, viewer=Viewer(ANA))).data["work"]

            rid = (await _ship_save(db, pid, _new_ship(ids[0], "SO-1")))[0].id
            assert await _ship_refused(_ship_save(db, pid, _new_ship(ids[0], "SO-1"))) == "one_shipment_per_reference"
            for count in (0, -1):
                assert await _ship_refused(_ship_save(db, pid, _new_ship(ids[0], "SO-2", packages=count))) == "at_least_one_package"
            assert await _ship_refused(_ship_save(db, pid, _new_ship(ids[0], "SO-3", stage="delivered"))) == "delivered_has_a_receiver"
            assert await _ship_refused(set_to(rid, stage="delivered")) == "delivered_has_a_receiver"
            assert await work(rid) == "open"
            await set_to(rid, stage="delivered", receiver="Farah Shaikh")
            assert await work(rid) == "done"
            # The rule holds later too, and not only on the move.
            assert await _ship_refused(set_to(rid, receiver=None)) == "delivered_has_a_receiver"
            await set_to(rid, problem="One box is wet")
            assert await work(rid) == "open"
            await set_to(rid, problem=None)
            assert await work(rid) == "done"
            await set_to(rid, stage="out for delivery", receiver=None)
            assert await work(rid) == "open"

    _run(world, go)


def test_r8_a_long_history_opens_and_the_due_day_has_a_sharp_edge(world, monkeypatch) -> None:
    from acb_common import studio_query

    pid = _shipments(world, monkeypatch)

    async def go() -> None:
        async with tenant_session(world.a) as db:
            ids = await _ship_objects(db, pid)

            async def read(oid: str, **args: Any) -> list[Any]:
                return (await objects_store.query_records(db, package_id=pid, object_id=oid, viewer=Viewer(ANA), **args)).records

            made = {}
            for reference, due in (("A", "2026-12-22"), ("B", "2026-12-23"), ("C", "2026-12-24"), ("D", None)):
                made[reference] = (await _ship_save(db, pid, _new_ship(ids[0], reference, due=due)))[0].id
            for place in range(2, 122):
                await _ship_save(db, pid, *_ship_change(ids, made["A"], place, {"stage": "in transit" if place % 2 else "customs"}))
            await _ship_save(db, pid, objects_store.Write(op="update", object_id=ids[0], record_id=made["C"], data={
                "stage": "delivered", "receiver": "Farah", "delivered_at": "2026-12-23T10:00:00Z"}))
            # Past the limit of a cold filter, each read of the page still answers.
            monkeypatch.setattr(studio_query, "SMALL_OBJECT", 3)
            of_a = {"filter": [{"field": "shipment", "op": "eq", "value": made["A"]}], "sort": {"field": "position", "dir": "desc"}, "limit": 100}
            newest, older = await read(ids[1], **of_a, offset=0), await read(ids[1], **of_a, offset=100)
            assert [r.data["position"] for r in newest + older] == list(range(121, 1, -1))

            async def due(op: str, day: str) -> list[str]:
                return [r.data["reference"] for r in await read(ids[0], filter=[
                    {"field": "work", "op": "eq", "value": "open"}, {"field": "due", "op": op, "value": day}], sort={"field": "due", "dir": "asc"})]

            # Late is before today, and today itself is not late. C is delivered.
            assert [await due("lt", "2026-12-23"), await due("eq", "2026-12-23"), await due("lt", "2026-12-24")] == [["A"], ["B"], ["A", "B"]]
            # The list of the page: the due day first, and a shipment with no day last.
            rows = await read(ids[0], filter=[{"field": "work", "op": "eq", "value": "open"}], sort={"field": "due", "dir": "asc"}, limit=100, offset=0)
            assert [r.data["reference"] for r in rows] == ["A", "B", "D"]
            rows = await read(ids[0], filter=[{"field": "tracking", "op": "in", "value": ["X"]}], limit=100, offset=0)
            assert len(rows) == 0

    _run(world, go)


# --- Task 6730 (STU-CF-EX-12): the field visits app --------------------------------------------------
# The app saves a step of a visit and its line in one write, and each line names its slot.
# M20: drop the rule `one_change_at_a_time` of `visit_line`. The race case goes red.
# M21: drop a rule of `visit`, or a move of `steps_in_order`. The case of the rules goes red.
# M22: drop `hot` of `visit.starts_at`, `work`, `asks_follow_up` or `follows`. The case of the lists goes red.


def _visits(world: Any, monkeypatch: Any) -> str:
    _code_first(world, monkeypatch, code_right=True)
    status, got = _run(world, lambda: _call("create_from_template", world.a, ANA, {"template": "visits"}))
    assert status == 200, got
    return got["package"]["id"]


async def _visit_objects(db: Any, pid: str) -> tuple[str, str]:
    visit = await objects_store.get_object_by_name(db, "visit", package_id=pid)
    line = await objects_store.get_object_by_name(db, "visit_line", package_id=pid)
    return visit.id, line.id


def _new_visit(oid: str, code: str, **more: Any) -> Any:
    return objects_store.Write(op="create", object_id=oid, data={
        "code": code, "customer": "Lotus", "engineer": ANA, "starts_at": "2026-12-23T05:30:00Z", "minutes": 60, "status": "planned",
        "line_count": 1, **more})


def _visit_change(ids: tuple[str, str], rid: str, place: int, data: dict[str, Any], email: str = ANA) -> tuple[Any, ...]:
    return (objects_store.Write(op="update", object_id=ids[0], record_id=rid, data={**data, "line_count": place}),
            objects_store.Write(op="create", object_id=ids[1], parent=0, data={
                "kind": "plan changed", "status": data.get("status", "planned"), "position": place, "slot": f"{rid}:{place}", "author_email": email}))


async def _visit_door(world: Any, pid: str, action: str, payload: Any, query: dict[str, str] | None = None) -> tuple[int, Any]:
    """The door of a write for Ana: a click with its proof, or a card with its *query*."""
    from fastapi.responses import JSONResponse
    from gateway.routes.studio import invoke

    path = f"/studio/apps/{pid}/actions/{action}"
    request = _Request(payload)
    request.url = SimpleNamespace(path=path)
    request.query_params = query or {}  # type: ignore[attr-defined]
    if query is None:
        request.headers = {direct_proof.HEADER: direct_proof.sign(get_settings().studio_direct_key, ANA, "POST", path)}
    invoke._IN_FLIGHT.clear()
    token = bind_tenant(world.a)
    try:
        got = await invoke.invoke_action(pid, action, request=request, user=_user(world.a, ANA))
    except HTTPException as exc:
        return exc.status_code, exc.detail
    finally:
        release_tenant(token)
    return (got.status_code, json.loads(got.body)) if isinstance(got, JSONResponse) else (200, got)


def test_r8_two_members_change_one_visit_at_once_and_one_lands(world, monkeypatch) -> None:
    pid = _visits(world, monkeypatch)

    async def go() -> None:
        async with tenant_session(world.a) as db:
            ids = await _visit_objects(db, pid)
            rid = (await _ship_save(db, pid, _new_visit(ids[0], "V-AAAA2")))[0].id

        async def press(data: dict[str, Any], email: str) -> str:
            # Each member has a session of their own, so the two writes meet in the store.
            async with tenant_session(world.a) as db:
                try:
                    await _ship_save(db, pid, *_visit_change(ids, rid, 2, data, email), who=email)
                    return str(data["status"])
                except objects_store.BatchError as exc:
                    return str(exc.cause.rule)

        ends = await asyncio.gather(press({"status": "on the way"}, ANA), press({"status": "cancelled", "why": "Fixed"}, BEN))
        assert ends.count("one_change_at_a_time") == 1, ends
        won = next(e for e in ends if e != "one_change_at_a_time")
        async with tenant_session(world.a) as db:
            record = await objects_store.get_record(db, ids[0], rid, package_id=pid, viewer=Viewer(ANA))
            page = await objects_store.query_records(db, package_id=pid, object_id=ids[1], viewer=Viewer(ANA),
                                                     filter=[{"field": "visit", "op": "eq", "value": rid}])
        assert record.data["status"] == won and [r.data["status"] for r in page.records] == [won]

    _run(world, go)


def test_r8_the_store_holds_the_steps_and_the_rules_of_a_visit_from_each_door(world, monkeypatch) -> None:
    pid = _visits(world, monkeypatch)

    async def go() -> None:
        async with tenant_session(world.a) as db:
            ids = await _visit_objects(db, pid)

            async def set_to(rid: str, **data: Any) -> Any:
                return await _ship_save(db, pid, objects_store.Write(op="update", object_id=ids[0], record_id=rid, data=data))

            async def reads(rid: str) -> tuple[Any, Any]:
                data = (await objects_store.get_record(db, ids[0], rid, package_id=pid, viewer=Viewer(ANA))).data
                return data["work"], data["asks_follow_up"]

            async def make(code: str, **more: Any) -> str:
                return (await _ship_save(db, pid, _new_visit(ids[0], code, **more)))[0].id

            rid = await make("V-AAAA2")
            assert await _ship_refused(_ship_save(db, pid, _new_visit(ids[0], "V-AAAA2"))) == "one_visit_per_number"
            for minutes in (0, 4, 1441):
                assert await _ship_refused(_ship_save(db, pid, _new_visit(ids[0], "V-BBBB2", minutes=minutes))) == "a_visit_has_a_length"
            assert await _ship_refused(_ship_save(db, pid, _new_visit(ids[0], "V-BBBB2", status="done", work_done="x"))) == "steps_in_order"
            # A step out of order, a report that is missing, and a reason that is missing.
            assert await _ship_refused(set_to(rid, status="done", work_done="All of it")) == "steps_in_order"
            assert await _ship_refused(set_to(rid, status="missed")) == "missed_has_a_reason"
            await set_to(rid, status="on the way")
            assert await _ship_refused(set_to(rid, engineer=None)) == "started_has_an_engineer"
            await set_to(rid, status="on site")
            assert await _ship_refused(set_to(rid, status="done")) == "done_has_a_report"
            assert await reads(rid) == ("open", "no")
            await set_to(rid, status="done", work_done="Changed the heater", follow_up="Replace the rail")
            assert await reads(rid) == ("closed", "yes")
            # The rules hold later too: a correction cannot empty the report, and a done visit stays done.
            assert await _ship_refused(set_to(rid, work_done=None)) == "done_has_a_report"
            assert await _ship_refused(set_to(rid, status="planned")) == "steps_in_order"
            await set_to(rid, follow_up=None)
            assert await reads(rid) == ("closed", "no")
            # One visit follows a report, and a visit that follows none never clashes.
            await make("V-CCCC2", follows={"id": rid})
            assert await _ship_refused(_ship_save(db, pid, _new_visit(ids[0], "V-DDDD2", follows={"id": rid}))) == "one_follow_up_visit"
            free = await make("V-DDDD2", engineer=None)
            assert await _ship_refused(set_to(free, status="on the way")) == "started_has_an_engineer"
            await set_to(free, status="cancelled", why="Fixed")
            assert await reads(free) == ("closed", "no")
            await set_to(free, status="planned", why=None)
            assert await reads(free) == ("open", "no")

    _run(world, go)


def test_r8_the_lists_of_the_visits_have_a_sharp_edge_past_the_cold_limit(world, monkeypatch) -> None:
    from acb_common import studio_query

    pid = _visits(world, monkeypatch)

    async def go() -> None:
        async with tenant_session(world.a) as db:
            ids = await _visit_objects(db, pid)

            async def codes(*filters: tuple[str, str, Any], way: str = "asc") -> list[str]:
                page = await objects_store.query_records(
                    db, package_id=pid, object_id=ids[0], viewer=Viewer(ANA), sort={"field": "starts_at", "dir": way}, limit=100, offset=0,
                    filter=[{"field": f, "op": op, "value": v} for f, op, v in filters])
                return [r.data["code"] for r in page.records]

            made = {}
            # The week of a member in India, from Monday 00:00 to the next Monday 00:00, in UTC.
            first, last = "2026-12-20T18:30:00Z", "2026-12-27T18:30:00Z"
            for code, start in (("A", "2026-12-20T18:29:59Z"), ("B", first), ("C", "2026-12-27T18:29:59Z"), ("D", last)):
                made[code] = (await _ship_save(db, pid, _new_visit(ids[0], code, starts_at=start)))[0].id
            for step in ({"status": "on site"}, {"status": "done", "work_done": "All", "follow_up": "More"}):
                await _ship_save(db, pid, objects_store.Write(op="update", object_id=ids[0], record_id=made["B"], data=step))
            await _ship_save(db, pid, objects_store.Write(op="update", object_id=ids[0], record_id=made["D"], data={"follows": {"id": made["B"]}}))
            for place in range(2, 122):
                await _ship_save(db, pid, *_visit_change(ids, made["A"], place, {"minutes": 30 + place % 2}))
            monkeypatch.setattr(studio_query, "SMALL_OBJECT", 3)
            assert await codes(("starts_at", "gte", first), ("starts_at", "lt", last)) == ["B", "C"]
            assert [await codes(("work", "eq", "open")), await codes(("work", "eq", "closed"), way="desc"), await codes(("asks_follow_up", "eq", "yes"))] == [["A", "C", "D"], ["B"], ["B"]]
            assert [await codes(("follows", "in", [made["B"], made["C"]])), await codes(("code", "eq", "C"))] == [["D"], ["C"]]
            got = []
            for offset in (0, 100):
                page = await objects_store.query_records(
                    db, package_id=pid, object_id=ids[1], viewer=Viewer(ANA), filter=[{"field": "visit", "op": "eq", "value": made["A"]}],
                    sort={"field": "position", "dir": "desc"}, limit=100, offset=offset)
                got += [r.data["position"] for r in page.records]
            assert got == list(range(121, 1, -1))

    _run(world, go)


@pytest.mark.parametrize("path", ["click", "card"])
def test_r8_a_visit_runs_from_the_plan_to_the_follow_up_through_the_door(world, monkeypatch, path) -> None:
    """The writes of `savePlan` and `changePlan` in one row, as a click and as a card: plan, on the way, on site, a draft
    with a photo, done, a correction, and the follow-up. A card of an old visit answers 409 ``record_changed``."""
    from gateway import app_requests
    from gateway.studio import files_store

    pid = _visits(world, monkeypatch)
    monkeypatch.setattr(get_settings(), "app_requests_orgs", "*")
    monkeypatch.setattr(get_settings(), "studio_direct_key", "k" * 48)

    async def save(action: str, payload: Any, between: Any = None) -> tuple[int, Any]:
        if path == "click":
            return await _visit_door(world, pid, action, payload)
        status, asked = await _visit_door(world, pid, action, payload, {"ask": "1"})
        if status != 202:
            return status, asked
        async with tenant_session(world.a) as db:
            await app_requests.decide(db, org=world.a, member=ANA, request_id=str(asked["request_id"]), decision="approve",
                                      idempotency_key=uuid.uuid4().hex)
        if between:
            await between()
        return await _visit_door(world, pid, action, None, {"request_id": str(asked["request_id"])})

    def new(code: str, **more: Any) -> dict[str, Any]:
        return {"data": {"code": code, "customer": "Lotus", "address": "Pune", "job": "Service", "starts_at": "2026-12-23T05:30:00Z", "minutes": 60,
                         "engineer": ANA, "engineer_name": "Ana", "status": "planned", "line_count": 1, "added_by_email": ANA,
                         "lines": [{"data": {"kind": "planned", "status": "planned", "position": 1, "starts_at": "2026-12-23T05:30:00Z"}}], **more}}

    async def go() -> None:
        async with tenant_session(world.a) as db:
            ids = await _visit_objects(db, pid)
        status, out = await save("visit_create", new("V-AAAA2"))
        assert status == 200, out

        async def by_code(code: str) -> Any:
            async with tenant_session(world.a) as db:
                page = await objects_store.query_records(db, package_id=pid, object_id=ids[0], viewer=Viewer(ANA),
                                                         filter=[{"field": "code", "op": "eq", "value": code}])
            return page.records[0]

        rid = (await by_code("V-AAAA2")).id
        async with tenant_session(world.a) as db:
            photo = await files_store.stage_file(
                db, ANA, package_id=pid, object_id=ids[0], field_key="photos", name="heater.png", mime="image/png", size_bytes=4,
                object_key=f"{world.a}/{files_store.UPLOAD_SLUG}/{uuid.uuid4().hex}", sha256="0" * 64)

        async def step(place: int, kind: str, after: str, between: Any = None, **data: Any) -> tuple[int, Any]:
            return await save("visit_update", {"id": rid, "data": {"photos": [], **data, "line_count": place, "lines": [
                {"data": {"kind": kind, "status": after, "position": place, "slot": f"{rid}:{place}"}}]}}, between)

        held = [{"id": photo}]
        for place, kind, after, data in (
            (2, "on the way", "on the way", {"status": "on the way"}), (3, "on site", "on site", {"status": "on site", "arrived_at": "2026-12-23T05:45:00Z"}),
            (4, "draft saved", "on site", {"parts_used": "1 heater", "photos": held}),
            (5, "done", "done", {"status": "done", "work_done": "Changed it", "follow_up": "More", "closed_at": "2026-12-23T07:00:00Z", "photos": held}),
            (6, "report corrected", "done", {"work_done": "Changed it twice", "photos": held}),
        ):
            status, out = await step(place, kind, after, **data)
            assert status == 200, (kind, out)
        got = (await by_code("V-AAAA2")).data
        # Mutation: drop the field `arrived_at` of the manifest. The step on site is refused.
        assert got["arrived_at"].startswith("2026-12-23T05:45:00"), got["arrived_at"]
        assert [got["status"], got["work_done"], got["parts_used"], [f["id"] for f in got["photos"]]] == ["done", "Changed it twice", "1 heater", [photo]]
        # The words of the store reach the page: a place that is taken, and a second follow-up.
        status, out = await step(6, "report corrected", "done", photos=held)
        assert status == 422 and out["rule"] == "one_change_at_a_time", out
        status, out = await save("visit_create", new("V-BBBB2", follows={"id": rid}))
        assert status == 200, out
        status, out = await save("visit_create", new("V-CCCC2", follows={"id": rid}))
        assert status == 422 and out["rule"] == "one_follow_up_visit", out
        if path == "card":
            async def other() -> None:
                async with tenant_session(world.a) as db:
                    await _ship_save(db, pid, objects_store.Write(op="update", object_id=ids[0], record_id=rid, data={"phone": "1"}), who=BEN)

            status, out = await step(7, "report corrected", "done", other, photos=held)
            assert (status, out["code"]) == (409, "record_changed"), out

    try:
        _run(world, go)
    finally:
        with world.p.admin_engine.begin() as c:
            c.execute(text("DELETE FROM pm_agent_runs WHERE app = 'studio' AND member_email = ANY(:o)"), {"o": [ANA, BEN]})


# --- Task 6746 (STU-CF-EX-13): the site survey app ---------------------------------------------------
# One save of a survey holds many answers, measurements and photos, with one line of the history in the same write.
# M23: drop the rule `one_change_at_a_time` of `survey_line`. The race case goes red.
# M24: drop `count_open_items` or `finish_needs_each_answer`. The case of the finish goes red.
# M25: drop `hot` of `survey_check.state`, of `survey.open_problems` or of a back field. The install or the case of the lists goes red.


def _surveys(world: Any, monkeypatch: Any) -> str:
    _code_first(world, monkeypatch, code_right=True)
    status, got = _run(world, lambda: _call("create_from_template", world.a, ANA, {"template": "surveys"}))
    assert status == 200, got
    return got["package"]["id"]


async def _survey_objects(db: Any, pid: str) -> dict[str, str]:
    return {n: (await objects_store.get_object_by_name(db, n, package_id=pid)).id
            for n in ("survey", "survey_check", "survey_reading", "survey_photo", "survey_line")}


def _survey_payload(code: str, items: int, **more: Any) -> dict[str, Any]:
    return {"data": {"code": code, "site": "Roof of plant 2", "customer": "Lotus", "day": "2026-12-24", "status": "planned", "surveyor": ANA,
                     "surveyor_name": "Ana", "line_count": 1, "added_by_email": ANA,
                     "checks": [{"data": {"label": f"Item {n}", "position": n}} for n in range(1, items + 1)],
                     "lines": [{"data": {"kind": "planned", "status": "planned", "position": 1, "day": "2026-12-24"}}], **more}}


async def _children(db: Any, pid: str, oid: str, rid: str) -> list[Any]:
    page = await objects_store.query_records(db, package_id=pid, object_id=oid, viewer=Viewer(ANA), limit=100, offset=0,
                                             filter=[{"field": "survey", "op": "eq", "value": rid}], sort={"field": "position", "dir": "asc"})
    return list(page.records)


@pytest.mark.parametrize("path", ["click", "card"])
def test_r8_one_save_of_a_survey_holds_the_work_of_the_site_through_the_door(world, monkeypatch, path) -> None:
    """The writes of `savePlan` and `changePlan`, as a click and as a card: a plan with 40 items, one save with 40 answers,
    4 measurements, 4 photos and a line (49 lines), the finish, a send back, a correction, and the review."""
    from gateway import app_requests
    from gateway.studio import files_store

    pid = _surveys(world, monkeypatch)
    monkeypatch.setattr(get_settings(), "app_requests_orgs", "*")
    monkeypatch.setattr(get_settings(), "studio_direct_key", "k" * 48)

    async def save(action: str, payload: Any, between: Any = None) -> tuple[int, Any]:
        if path == "click":
            return await _visit_door(world, pid, action, payload)
        status, asked = await _visit_door(world, pid, action, payload, {"ask": "1"})
        if status != 202:
            return status, asked
        async with tenant_session(world.a) as db:
            await app_requests.decide(db, org=world.a, member=ANA, request_id=str(asked["request_id"]), decision="approve",
                                      idempotency_key=uuid.uuid4().hex)
        if between:
            await between()
        return await _visit_door(world, pid, action, None, {"request_id": str(asked["request_id"])})

    async def go() -> None:
        async with tenant_session(world.a) as db:
            ids = await _survey_objects(db, pid)
        status, out = await save("survey_create", _survey_payload("S-AAAA2", 40))
        assert status == 200, out

        async def survey() -> Any:
            async with tenant_session(world.a) as db:
                page = await objects_store.query_records(db, package_id=pid, object_id=ids["survey"], viewer=Viewer(ANA),
                                                         filter=[{"field": "code", "op": "eq", "value": "S-AAAA2"}])
            return page.records[0]

        async def kids(name: str) -> list[Any]:
            async with tenant_session(world.a) as db:
                return await _children(db, pid, ids[name], rid)

        made = await survey()
        rid = made.id
        assert [made.data[k] for k in ("item_count", "open_items", "open_problems", "work")] == [40, 40, 0, "open"]
        async with tenant_session(world.a) as db:
            photos = [await files_store.stage_file(
                db, ANA, package_id=pid, object_id=ids["survey_photo"], field_key="photo", name=f"p{n}.png", mime="image/png", size_bytes=4,
                object_key=f"{world.a}/{files_store.UPLOAD_SLUG}/{uuid.uuid4().hex}", sha256="0" * 64) for n in range(4)]

        async def step(place: int, kind: str, between: Any = None, lists: dict[str, Any] | None = None, **data: Any) -> tuple[int, Any]:
            return await save("survey_update", {"id": rid, "data": {
                "files": [], **data, **(lists or {}), "line_count": place,
                "lines": [{"data": {"kind": kind, "status": data.get("status", "in progress"), "position": place, "slot": f"{rid}:{place}"}}]}}, between)

        checks = await kids("survey_check")
        answers = [{"id": c.id, "data": {"label": c.data["label"], "answer": "problem" if c.data["position"] == 7 else "ok", "answered_by_email": ANA}} for c in checks]
        work = {"checks": answers, "readings": [{"data": {"label": f"Side {n}", "value": 12.5 + n, "unit": "m", "position": n}} for n in range(1, 5)],
                "photos": [{"data": {"photo": {"id": f}, "label": "Roof", "item": {"id": checks[0].id}, "position": n}} for n, f in enumerate(photos, 1)]}
        # A finish with a problem that has no note is refused whole: no answer and no photo lands.
        status, out = await step(2, "finished", lists=work, status="in review")
        assert status == 422 and out["rule"] == "finish_needs_each_answer", out
        assert (await survey()).data["open_items"] == 40 and await kids("survey_photo") == []
        status, out = await step(2, "started", lists=work, status="in progress")
        assert status == 200, out
        got = (await survey()).data
        assert [got[k] for k in ("status", "item_count", "open_items", "open_problems")] == ["in progress", 40, 1, 1]
        assert [p.data["photo"]["id"] for p in await kids("survey_photo")] == photos
        assert [r.data["value"] for r in await kids("survey_reading")] == [13.5, 14.5, 15.5, 16.5]
        # One line more than a save holds.
        status, out = await step(3, "work saved", lists={"checks": answers, "readings": work["readings"] * 3})
        assert status == 422 and out["code"] == "too_many_lines", out
        note = {"checks": [{"id": checks[6].id, "data": {"label": "Item 7", "answer": "problem", "note": "Cracked sheet"}},
                           # An answer whose item left comes back as an item of its own, in the same save.
                           {"data": {"label": "Shade in the day", "answer": "ok", "position": 41, "answered_by_email": ANA}}]}
        status, out = await step(3, "finished", lists=note, status="in review")
        assert status == 200, out
        assert [c.data["label"] for c in await kids("survey_check")][-1] == "Shade in the day" and (await survey()).data["item_count"] == 41
        # The place is taken: nothing of the second save lands.
        fix = {"readings": [{"id": (await kids("survey_reading"))[0].id, "data": {"label": "Side 1", "value": 13.8, "was": "13.5 m", "corrected_by": "Ana"}}]}
        status, out = await step(3, "work saved", lists=fix)
        assert status == 422 and out["rule"] == "one_change_at_a_time", out
        assert (await kids("survey_reading"))[0].data["value"] == 13.5
        status, out = await step(4, "sent back", status="sent back", reason="Measure side 1 again")
        assert status == 200, out
        # A photo that leaves: its file goes, and its row stays with no file.
        gone = {"photos": [{"id": (await kids("survey_photo"))[0].id, "data": {"label": "Roof", "photo": None}}]}
        status, out = await step(5, "finished", lists={**fix, **gone}, status="in review")
        assert status == 200, out
        assert (await kids("survey_reading"))[0].data["value"] == 13.8 and not (await kids("survey_photo"))[0].data.get("photo")
        status, out = await step(6, "accepted", status="accepted", reason=None, reviewed_by_email=ANA)
        assert status == 200, out
        solved = {"checks": [{"id": checks[6].id, "data": {"label": "Item 7", "solved_note": "New sheet"}}]}
        status, out = await step(7, "problem solved", lists=solved)
        assert status == 200, out
        got = (await survey()).data
        assert [got[k] for k in ("status", "open_items", "open_problems", "work")] == ["accepted", 0, 0, "closed"]
        if path == "card":
            async def other() -> None:
                async with tenant_session(world.a) as db:
                    await _ship_save(db, pid, objects_store.Write(op="update", object_id=ids["survey"], record_id=rid, data={"phone": "1"}), who=BEN)

            status, out = await step(8, "sent back", other, status="sent back", reason="Look again")
            assert (status, out["code"]) == (409, "record_changed"), out

    try:
        _run(world, go)
    finally:
        with world.p.admin_engine.begin() as c:
            c.execute(text("DELETE FROM pm_agent_runs WHERE app = 'studio' AND member_email = ANY(:o)"), {"o": [ANA, BEN]})


def test_r8_two_members_save_one_survey_at_once_and_one_lands_whole(world, monkeypatch) -> None:
    pid = _surveys(world, monkeypatch)

    async def go() -> None:
        async with tenant_session(world.a) as db:
            ids = await _survey_objects(db, pid)
            data = {k: v for k, v in _survey_payload("S-AAAA2", 0)["data"].items() if k not in ("checks", "lines")}
            rid = (await _ship_save(db, pid, objects_store.Write(op="create", object_id=ids["survey"], data=data)))[0].id

        async def press(email: str, value: float) -> str:
            async with tenant_session(world.a) as db:
                try:
                    await _ship_save(db, pid, objects_store.Write(op="update", object_id=ids["survey"], record_id=rid, data={"status": "in progress", "line_count": 2}),
                                     objects_store.Write(op="create", object_id=ids["survey_reading"], parent=0, data={"label": "Side", "value": value, "position": 1}),
                                     objects_store.Write(op="create", object_id=ids["survey_line"], parent=0, data={"kind": "started", "position": 2, "slot": f"{rid}:2"}), who=email)
                    return str(value)
                except objects_store.BatchError as exc:
                    return str(exc.cause.rule)

        ends = await asyncio.gather(press(ANA, 1), press(BEN, 2))
        assert ends.count("one_change_at_a_time") == 1, ends
        async with tenant_session(world.a) as db:
            held = [str(int(r.data["value"])) for r in await _children(db, pid, ids["survey_reading"], rid)]
        assert held == [e for e in ends if e != "one_change_at_a_time"]

    _run(world, go)


def test_r8_the_store_holds_the_steps_and_the_rules_of_a_survey_from_each_door(world, monkeypatch) -> None:
    from acb_common import studio_query

    pid = _surveys(world, monkeypatch)

    async def go() -> None:
        async with tenant_session(world.a) as db:
            ids = await _survey_objects(db, pid)

            async def make(code: str, *items: dict[str, Any], **more: Any) -> str:
                data = {"code": code, "site": "Roof", "day": "2026-12-24", "status": "planned", "surveyor": ANA, **more}
                return (await _ship_save(db, pid, objects_store.Write(op="create", object_id=ids["survey"], data=data),
                                         *[objects_store.Write(op="create", object_id=ids["survey_check"], parent=0, data={"label": f"I{n}", "position": n, **i}) for n, i in enumerate(items, 1)]))[0].id

            async def set_to(rid: str, **data: Any) -> Any:
                return await _ship_save(db, pid, objects_store.Write(op="update", object_id=ids["survey"], record_id=rid, data=data))

            async def item(rid: str, at: int, **data: Any) -> Any:
                kid = (await _children(db, pid, ids["survey_check"], rid))[at]
                return await _ship_save(db, pid, objects_store.Write(op="update", object_id=ids["survey_check"], record_id=kid.id, data=data))

            async def codes(*filters: tuple[str, str, Any]) -> list[str]:
                page = await objects_store.query_records(db, package_id=pid, object_id=ids["survey"], viewer=Viewer(ANA), sort={"field": "day", "dir": "asc"}, limit=100,
                                                         offset=0, filter=[{"field": f, "op": op, "value": v} for f, op, v in filters])
                return sorted(r.data["code"] for r in page.records)

            rid = await make("S-AAAA2", {}, {"answer": "problem", "note": "Crack"}, {"removed": "yes"})
            assert await _ship_refused(make("S-AAAA2")) == "one_survey_per_number"
            assert await _ship_refused(make("S-BBBB2", status="accepted")) == "steps_in_order"
            assert await _ship_refused(set_to(rid, status="accepted")) == "steps_in_order"
            assert await _ship_refused(set_to(rid, status="in review")) == "finish_needs_each_answer"
            assert await _ship_refused(set_to(rid, status="cancelled")) == "sent_back_has_a_reason"
            await item(rid, 0, answer="not applicable")
            await set_to(rid, status="in review")
            # The rule holds after the finish too: nobody takes the answer or the note away again.
            assert await _ship_refused(item(rid, 0, answer=None)) == "finish_needs_each_answer"
            assert await _ship_refused(item(rid, 1, note=None)) == "finish_needs_each_answer"
            assert await _ship_refused(set_to(rid, surveyor=None)) == "started_has_a_surveyor"
            assert await _ship_refused(set_to(rid, status="sent back")) == "sent_back_has_a_reason"
            await set_to(rid, status="accepted")
            free = await make("S-BBBB2", surveyor=None)
            assert await _ship_refused(set_to(free, status="in progress")) == "started_has_a_surveyor"
            # Planned again: the dates, the review and the reason of the first visit go.
            again = await make("S-EEEE2", {})
            stamps = {"started_at": "2026-12-20T08:00:00Z", "finished_at": "2026-12-20T09:00:00Z", "reviewed_at": "2026-12-20T10:00:00Z", "reviewed_by": "Ben", "reviewed_by_email": BEN}
            await set_to(again, status="in progress", **stamps)
            await set_to(again, status="cancelled", reason="Rain")
            await set_to(again, status="planned", day="2026-12-28", reason=None, **dict.fromkeys(stamps))
            kept = (await objects_store.query_records(db, package_id=pid, object_id=ids["survey"], viewer=Viewer(ANA), filter=[{"field": "code", "op": "eq", "value": "S-EEEE2"}])).records[0].data
            assert kept["status"] == "planned" and [k for k in (*stamps, "reason") if kept.get(k) is not None] == []
            for n in range(6):
                await make(f"S-CCC{n}2", {"answer": "ok"})
            monkeypatch.setattr(studio_query, "SMALL_OBJECT", 3)
            assert [await codes(("open_problems", "gt", 0)), await codes(("work", "eq", "closed")), await codes(("surveyor", "is_empty", True))] == [["S-AAAA2"], ["S-AAAA2"], ["S-BBBB2"]]
            page = await objects_store.query_records(db, package_id=pid, object_id=ids["survey_check"], viewer=Viewer(ANA), limit=100, offset=0,
                                                     filter=[{"field": "state", "op": "in", "value": ["problem", "needs note"]}])
            assert [r.data["note"] for r in page.records] == ["Crack"]
            await item(rid, 1, solved_note="New sheet")
            assert await codes(("open_problems", "gt", 0)) == []

    _run(world, go)
