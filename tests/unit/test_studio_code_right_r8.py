"""The code right of AI Studio on a real database (WS-STU J7a, R8).

Spec: ``project-docs/specs/ai_studio_rows/J7.md`` (section J7a). Code:
``gateway/studio/code_right.py`` (the store and the one gate) and
``gateway/routes/studio/code_settings.py`` (the admin routes). The hermetic
half is ``test_studio_code_right.py``.

Each member holds a REAL system role of org A, seeded by the real
``provision_org_roles``. The gate asks the real resolver
(``studio/access.members_holding_studio``), and reads the groups with the
real ``_MY_GROUPS_SQL``. Each statement runs on a phase-4 promoted scratch
database as the non-privileged app role, so FORCE RLS binds.

Run (a PRIVATE ladder database, one R8 suite at a time, because the
``promoted`` fixture drops ``<db>_h3rls``)::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_studio_code_right_r8.py -v -rs

Without the database every test here SKIPS, and the run reads green. A skip
is not a pass.

**Acceptance (J7a).**

1. With no stored setting, each member of org A gets ``code_off``, the admin
   too.
2. After the admin's ``PUT``, a member named by email and a member of the
   listed group get None. A member who leaves the group gets ``code_off`` at
   the next call. A suspended member and a member with a deny of
   ``feature:studio`` get ``code_off``.
3. A pause gives ``code_paused`` to each member, listed members too, and a
   resume restores the answers.
7. Org B reads the default, never the list of org A. A write of org B makes
   its own row and leaves the row of org A. A statement of org B that names
   org A writes nothing (FORCE RLS). A member of org A that the list of org
   B names gets ``code_off`` in org B.
8. Each write that changes the value writes one audit event with the org.
9. A member without the code right, with the switch on, still saves a
   draft and publishes a version.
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

from acb_auth import UserContext, UserRole, build_access
from acb_common import get_settings
from acb_common.db import bind_tenant, release_tenant, tenant_session
from gateway.routes.studio import code_settings, packages
from gateway.studio import code_right
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

TAG = uuid.uuid4().hex[:8]
GROUP = f"coders{TAG}"

#: The people of org A: a key, the system role, the overrides and the status.
PEOPLE: dict[str, tuple[str, tuple[tuple[str, str], ...], str]] = {
    "admin": ("admin", (), "active"),
    "ana": ("member", (), "active"),
    "gus": ("member", (), "active"),
    "out": ("member", (), "active"),
    "gone": ("member", (), "suspended"),
    "nostudio": ("member", (("feature:studio", "deny"),), "active"),
}


def _email(key: str) -> str:
    return f"{key}.{TAG}@stuj7a.test"


ADMIN_GRANTS = ["feature:studio", "admin:access:manage"]


@pytest.fixture(scope="module")
def world(promoted):  # noqa: F811 — a fixture
    p = promoted
    a, b = p.org_a, p.org_b
    with p.admin_engine.begin() as c:
        c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": a})
        c.execute(text("SELECT provision_org_roles(:o)"), {"o": a})
        roles = {str(slug): str(rid) for slug, rid in c.execute(text(
            "SELECT slug, id FROM org_role WHERE organization_id = CAST(:o AS uuid)"),
            {"o": a}).all()}
        ids: dict[str, str] = {}
        for key, (role, overrides, status) in PEOPLE.items():
            uid = c.execute(text(
                "INSERT INTO app_user (email, display_name, role, status, organization_id) "
                "VALUES (:e, :e, 'employee', :s, CAST(:o AS uuid)) RETURNING id"),
                {"e": _email(key), "s": status, "o": a}).scalar()
            ids[key] = str(uid)
            c.execute(text(
                "INSERT INTO user_role (user_id, role_id, organization_id) "
                "VALUES (:u, CAST(:r AS uuid), CAST(:o AS uuid))"),
                {"u": uid, "r": roles[role], "o": a})
            for permission, effect in overrides:
                c.execute(text(
                    "INSERT INTO user_permission_override (user_id, permission, effect, "
                    "reason, set_by, organization_id) VALUES (:u, :p, :x, 'J7a R8', "
                    "'seed@stuj7a.test', CAST(:o AS uuid))"),
                    {"u": uid, "p": permission, "x": effect, "o": a})
        gid = str(c.execute(text(
            "INSERT INTO org_group (organization_id, slug, display_name) "
            "VALUES (CAST(:o AS uuid), :s, :s) RETURNING id"), {"o": a, "s": GROUP}).scalar())
        for key in ("gus", "gone", "nostudio"):
            c.execute(text(
                "INSERT INTO org_group_member (group_id, user_id, organization_id) "
                "VALUES (CAST(:g AS uuid), CAST(:u AS uuid), CAST(:o AS uuid))"),
                {"g": gid, "u": ids[key], "o": a})
    yield SimpleNamespace(p=p, a=a, b=b, ids=ids, gid=gid)
    with p.admin_engine.begin() as c:
        c.execute(text("DELETE FROM org_group WHERE id = CAST(:g AS uuid)"), {"g": gid})
        c.execute(text("DELETE FROM app_user WHERE email LIKE :t"), {"t": f"%.{TAG}@stuj7a.test"})


@pytest.fixture(autouse=True)
def _each(world: Any, monkeypatch: pytest.MonkeyPatch) -> list[Any]:
    """The resolver reads ``app_user`` on a bound session, the setting starts
    empty in both orgs, and each audit event lands in the list."""
    import acb_auth.access as access_mod

    monkeypatch.setenv("IDENTITY_CUTOVER", "1")
    monkeypatch.delenv("ACCESS_LEGACY_FALLBACK", raising=False)
    monkeypatch.setattr(access_mod, "_tables_missing", False)
    monkeypatch.setattr(get_settings(), "studio_orgs", "*")
    access_mod.invalidate()
    _clear(world)
    audits: list[Any] = []
    monkeypatch.setattr(code_settings, "record", audits.append)
    world.audits = audits
    yield audits
    _clear(world)


def _clear(world: Any) -> None:
    with world.p.admin_engine.begin() as c:
        c.execute(text("DELETE FROM org_settings WHERE key = :k AND organization_id = ANY("
                       "CAST(:orgs AS uuid[]))"),
                  {"k": code_right.SETTING_KEY, "orgs": [world.a, world.b]})


def _run(world: Any, fn: Callable[[], Awaitable[Any]]) -> Any:
    async def go() -> Any:
        async with tenant_engine_scope(world.p.app_url.render_as_string(hide_password=False)):
            return await fn()
    return asyncio.run(go())


def _assert_non_priv(app_eng: Any) -> None:
    with app_eng.connect() as c:
        role = c.execute(text(
            "SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user")).first()
    assert role is not None and not role[0] and not role[1], "RLS is bypassed"


def _stored(world: Any, org: str) -> Any:
    with world.p.admin_engine.connect() as c:
        row = c.execute(text(
            "SELECT value FROM org_settings WHERE key = :k AND organization_id = CAST(:o AS uuid)"),
            {"k": code_right.SETTING_KEY, "o": org}).first()
    if row is None:
        return None
    return row[0] if isinstance(row[0], dict) else json.loads(row[0])


class _Request:
    """The parts of a request that a body handler reads."""

    def __init__(self, payload: Any = None) -> None:
        self._raw = b"" if payload is None else json.dumps(payload).encode("utf-8")
        self.method, self.headers = "POST", {}
        self.query_params: dict[str, str] = {}

    async def stream(self) -> Any:
        yield self._raw


def _admin(org: str, email: str | None = None) -> UserContext:
    return UserContext(email=email or _email("admin"), role=UserRole.EMPLOYEE,
                       access=build_access(ADMIN_GRANTS), organization_id=org)


async def _route(handler: str, user: UserContext, payload: Any = None) -> Any:
    """Call the real handler with the org of *user* bound, as the auth layer does."""
    fn = getattr(code_settings, handler)
    kwargs: dict[str, Any] = {"user": user}
    if handler == "put_code_writers":
        kwargs["request"] = _Request(payload)
    token = bind_tenant(user.organization_id)
    try:
        return await fn(**kwargs)
    finally:
        release_tenant(token)


async def _gate(org: str, key: str) -> Any:
    async with tenant_session(org) as db:
        return await code_right.code_refusal(db, _email(key))


async def _answers(world: Any) -> dict[str, Any]:
    return {key: await _gate(world.a, key) for key in PEOPLE}


# ── 1. Off by default ──────────────────────────────────────────────────────


def test_r8_the_code_right_is_off_by_default(world, app_engine) -> None:  # noqa: F811
    _assert_non_priv(app_engine)
    assert _run(world, lambda: _answers(world)) == {key: "code_off" for key in PEOPLE}
    assert _stored(world, world.a) is None


# ── 2. The list ────────────────────────────────────────────────────────────


def test_r8_the_list_admits_an_email_and_a_group_member(world) -> None:
    async def go() -> Any:
        got = await _route("put_code_writers", _admin(world.a),
                           {"writers": [_email("ana").upper(), f"group:{GROUP.upper()}"]})
        return got, await _answers(world)

    got, answers = _run(world, go)
    assert got["writers"] == [_email("ana"), f"group:{GROUP}"]
    assert _stored(world, world.a)["writers"] == [_email("ana"), f"group:{GROUP}"]
    assert answers == {"admin": "code_off", "ana": None, "gus": None, "out": "code_off",
                       "gone": "code_off", "nostudio": "code_off"}


def test_r8_a_member_who_leaves_the_group_is_refused_at_the_next_call(world) -> None:
    async def before() -> Any:
        await _route("put_code_writers", _admin(world.a), {"writers": [f"group:{GROUP}"]})
        return await _gate(world.a, "gus")

    assert _run(world, before) is None
    with world.p.admin_engine.begin() as c:
        c.execute(text("DELETE FROM org_group_member WHERE group_id = CAST(:g AS uuid) "
                       "AND user_id = CAST(:u AS uuid)"), {"g": world.gid, "u": world.ids["gus"]})
    try:
        assert _run(world, lambda: _gate(world.a, "gus")) == "code_off"
    finally:
        with world.p.admin_engine.begin() as c:
            c.execute(text(
                "INSERT INTO org_group_member (group_id, user_id, organization_id) "
                "VALUES (CAST(:g AS uuid), CAST(:u AS uuid), CAST(:o AS uuid))"),
                {"g": world.gid, "u": world.ids["gus"], "o": world.a})


def test_r8_a_suspended_member_and_a_denied_member_are_refused_by_email_too(world) -> None:
    async def go() -> Any:
        await _route("put_code_writers", _admin(world.a),
                     {"writers": [_email("gone"), _email("nostudio")]})
        return await _gate(world.a, "gone"), await _gate(world.a, "nostudio")

    assert _run(world, go) == ("code_off", "code_off")


# ── 3. The switch ──────────────────────────────────────────────────────────


def test_r8_the_org_code_switch_stops_each_code_path(world) -> None:
    listed = {"writers": [_email("ana"), f"group:{GROUP}"]}

    async def go() -> Any:
        await _route("put_code_writers", _admin(world.a), listed)
        before = await _answers(world)
        paused = await _route("post_code_pause", _admin(world.a))
        during = await _answers(world)
        await _route("post_code_resume", _admin(world.a))
        after = await _answers(world)
        return before, paused, during, after

    before, paused, during, after = _run(world, go)
    assert before["ana"] is None and before["gus"] is None
    assert paused["paused"] is True and paused["writers"] == listed["writers"]
    assert during == {key: "code_paused" for key in PEOPLE}
    assert after == before
    assert _stored(world, world.a) == {**listed, "paused_at": None, "paused_by": None}


# ── 7. Two orgs under FORCE RLS ────────────────────────────────────────────


def test_r8_org_b_never_reads_the_setting_of_org_a(world, app_engine) -> None:  # noqa: F811
    _assert_non_priv(app_engine)

    async def go() -> Any:
        await _route("put_code_writers", _admin(world.a), {"writers": [_email("ana")]})
        await _route("post_code_pause", _admin(world.a))
        async with tenant_session(world.b) as db:
            direct = await code_right.read_setting(db)
        via_route = await _route("get_code_setting", _admin(world.b, f"admin.{TAG}@stuj7b.test"))
        return direct, via_route

    direct, via_route = _run(world, go)
    assert direct == code_right.CodeSetting()
    assert via_route["writers"] == [] and via_route["paused"] is False


def test_r8_a_write_of_org_b_leaves_the_row_of_org_a(world) -> None:
    async def go() -> Any:
        await _route("put_code_writers", _admin(world.a), {"writers": [_email("ana")]})
        await _route("put_code_writers", _admin(world.b, f"admin.{TAG}@stuj7b.test"),
                     {"writers": [f"bob.{TAG}@stuj7b.test"]})
        await _route("post_code_pause", _admin(world.b, f"admin.{TAG}@stuj7b.test"))

    _run(world, go)
    assert _stored(world, world.a) == {"writers": [_email("ana")], "paused_at": None,
                                       "paused_by": None}
    b = _stored(world, world.b)
    assert b["writers"] == [f"bob.{TAG}@stuj7b.test"] and b["paused_at"]


def test_r8_a_statement_of_org_b_that_names_org_a_writes_nothing(world) -> None:
    async def setup() -> None:
        await _route("put_code_writers", _admin(world.a), {"writers": [_email("ana")]})

    _run(world, setup)
    evil = json.dumps({"writers": [f"evil.{TAG}@stuj7b.test"], "paused_at": None,
                       "paused_by": None})

    async def update() -> int:
        async with tenant_session(world.b) as db:
            r = await db.execute(text(
                "UPDATE org_settings SET value = CAST(:v AS JSONB) "
                "WHERE organization_id = CAST(:a AS uuid) AND key = :k"),
                {"v": evil, "a": world.a, "k": code_right.SETTING_KEY})
            return r.rowcount

    async def insert() -> None:
        async with tenant_session(world.b) as db:
            await db.execute(text(
                "INSERT INTO org_settings (organization_id, key, value) "
                "VALUES (CAST(:a AS uuid), :k, CAST(:v AS JSONB)) "
                "ON CONFLICT (organization_id, key) DO UPDATE SET value = EXCLUDED.value"),
                {"v": evil, "a": world.a, "k": code_right.SETTING_KEY})

    assert _run(world, update) == 0
    with pytest.raises(DBAPIError):
        _run(world, insert)
    assert _stored(world, world.a)["writers"] == [_email("ana")]


def test_r8_a_member_of_org_a_on_the_list_of_org_b_is_refused_in_org_b(world) -> None:
    async def go() -> Any:
        await _route("put_code_writers", _admin(world.b, f"admin.{TAG}@stuj7b.test"),
                     {"writers": [_email("ana")]})
        return await _gate(world.b, "ana"), await _gate(world.a, "ana")

    assert _run(world, go) == ("code_off", "code_off")


# ── 8. The audit ───────────────────────────────────────────────────────────


def test_r8_each_write_writes_one_audit_event_with_the_org(world) -> None:
    async def go() -> None:
        await _route("put_code_writers", _admin(world.a), {"writers": [_email("ana")]})
        await _route("put_code_writers", _admin(world.a), {"writers": [_email("ana")]})
        await _route("post_code_pause", _admin(world.a))
        await _route("post_code_pause", _admin(world.a))
        await _route("post_code_resume", _admin(world.a))

    _run(world, go)
    assert [e.action for e in world.audits] == [
        "studio.code_right.writers", "studio.code_right.pause", "studio.code_right.resume"]
    assert {e.organization_id for e in world.audits} == {world.a}
    assert world.audits[0].payload["new"]["writers"] == [_email("ana")]
    assert world.audits[0].payload["by"] == _email("admin")


# ── 9. Blocks need no code right ───────────────────────────────────────────


class _PackageRequest(_Request):
    def __init__(self, payload: Any = None) -> None:
        super().__init__(payload)
        self.url = SimpleNamespace(path="/studio/packages")


def _manifest(mid: str) -> dict[str, Any]:
    return {
        "studio": 1, "id": mid, "name": "Visits", "purpose": "Track install visits.",
        "objects": [{"name": "visit", "fields": [{"key": "site", "type": "text"}]}],
        "actions": [{"id": "find", "uses": "object:visit.list"},
                    *({"id": f"visit_{v}", "uses": f"object:visit.{v}"}
                      for v in ("get", "create", "update", "delete"))],
    }


def test_r8_a_member_without_the_code_right_saves_a_draft_and_publishes(world) -> None:
    member = UserContext(email=_email("out"), role=UserRole.EMPLOYEE,
                         access=build_access(["feature:studio"]), organization_id=world.a)
    mid = f"j7a{TAG}-app"

    async def go() -> Any:
        await _route("put_code_writers", _admin(world.a), {"writers": [_email("ana")]})
        await _route("post_code_pause", _admin(world.a))
        refusal = await _gate(world.a, "out")
        token = bind_tenant(world.a)
        try:
            made = await packages.create_package(request=_PackageRequest(_manifest(mid)),
                                                 user=member)
            pid = str(made["package"]["id"])
            draft = _manifest(mid)
            draft["name"] = "Visits two"
            saved = await packages.save_draft(package_id=pid, request=_PackageRequest(draft),
                                              user=member)
            published = await packages.publish(package_id=pid,
                                               request=_PackageRequest({"notes": ""}),
                                               user=member)
        finally:
            release_tenant(token)
        return refusal, pid, saved, published

    try:
        refusal, pid, saved, published = _run(world, go)
        assert refusal == "code_paused"
        assert saved is not None and published is not None
        with world.p.admin_engine.connect() as c:
            versions = c.execute(text(
                "SELECT count(*) FROM app_versions WHERE app_id = CAST(:p AS uuid)"),
                {"p": pid}).scalar()
        assert versions == 1
    finally:
        with world.p.admin_engine.begin() as c:
            ids = [str(r[0]) for r in c.execute(text(
                "SELECT id FROM apps WHERE slug LIKE :t"), {"t": f"j7a{TAG}-%"}).all()]
            for table, col in (("app_audit", "app_id"), ("studio_objects", "package_id"),
                               ("app_versions", "app_id")):
                c.execute(text(f"DELETE FROM {table} WHERE {col} = ANY(CAST(:ids AS uuid[]))"),
                          {"ids": ids})
            c.execute(text("DELETE FROM apps WHERE slug LIKE :t"), {"t": f"j7a{TAG}-%"})
