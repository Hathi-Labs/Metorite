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

**The repair round (findings 1, 2, 4 and 5).** Each statement names the bound
org without RLS too (a superuser on CI, the tables' owner with FORCE lifted for
one transaction on Cloud SQL, task 5373). A paused org answers
``code_paused`` for an empty list and for a bad address. A write answers the
stored ``updated_by`` and ``updated_at``. A ``PUT`` with a stale ``If-Match``
answers 412 and writes nothing.
"""

from __future__ import annotations

import asyncio
import contextlib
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
from fastapi import HTTPException
from gateway.routes.studio import code_settings, packages
from gateway.studio import code_right
from gateway.studio.access import members_holding_studio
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


async def _route(handler: str, user: UserContext, payload: Any = None,
                 if_match: str | None = None) -> Any:
    """Call the real handler with the org of *user* bound, as the auth layer does."""
    fn = getattr(code_settings, handler)
    kwargs: dict[str, Any] = {"user": user}
    if handler == "put_code_writers":
        kwargs["request"] = _Request(payload)
        if if_match is not None:
            kwargs["if_match"] = if_match
    token = bind_tenant(user.organization_id)
    try:
        return await fn(**kwargs)
    finally:
        release_tenant(token)


async def _gate(org: str, key: str | None = None, *, member: Any = None) -> Any:
    """The gate as a caller calls it. The real resolver answers first, outside
    the session, and the caller passes that answer (finding 6)."""
    who = _email(key) if key else member
    held = (await members_holding_studio([who], org)).get(str(who or "").strip().lower())
    async with tenant_session(org) as db:
        return await code_right.code_refusal(db, who, studio_held=held)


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


def test_r8_a_paused_org_answers_paused_for_an_empty_list_and_a_bad_address(world) -> None:
    """Finding 2: the switch comes before the list and the address checks."""
    async def go() -> Any:
        await _route("put_code_writers", _admin(world.a), {"writers": []})
        await _route("post_code_pause", _admin(world.a))
        answers = await _answers(world)
        bad = [await _gate(world.a, member=m) for m in ("", "no-at-sign", None)]
        return answers, bad

    answers, bad = _run(world, go)
    assert answers == {key: "code_paused" for key in PEOPLE}
    assert bad == ["code_paused"] * 3
    assert _stored(world, world.a)["writers"] == []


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


# ── Finding 1: the bound org without RLS ───────────────────────────────────


class _SyncDB:
    """A sync connection with the async surface that the store calls."""

    def __init__(self, conn: Any) -> None:
        self.conn = conn

    async def execute(self, stmt: Any, params: dict[str, Any] | None = None) -> Any:
        return self.conn.execute(stmt, params or {})

    @contextlib.asynccontextmanager
    async def begin_nested(self) -> Any:
        with self.conn.begin_nested():
            yield self


#: The tables that the store's statements read: the setting, and the groups
#: of ``_MY_GROUPS_SQL``. On CI the admin is a superuser, and RLS binds it on
#: none of them. On Cloud SQL the admin is their OWNER and not a superuser,
#: and FORCE binds it where a table has it (task 5373). ``NO FORCE``, inside a
#: transaction that rolls back, frees the owner in the same way, and the
#: rollback restores each flag.
_STORE_TABLES = ("org_settings", "org_group", "org_group_member", "app_user")


def _value(raw: Any) -> Any:
    return raw if isinstance(raw, dict) or raw is None else json.loads(raw)


def _forced(world: Any) -> dict[str, bool]:
    """The FORCE flag of each store table, as committed."""
    with world.p.admin_engine.connect() as c:
        return dict(c.execute(text(
            "SELECT relname, relforcerowsecurity FROM pg_class "
            "WHERE relname = ANY(:t) AND relkind = 'r'"), {"t": list(_STORE_TABLES)}).all())


def test_r8_each_statement_names_the_bound_org_without_rls(world) -> None:
    """A session that RLS does not bind, bound to org B. The read, the gate and
    the update still reach only the row of org B, because each statement names
    the bound org. Drop the clause, and org B reads or writes the row of org A.

    The session is the admin: a superuser on CI, or the owner of the store's
    tables with FORCE lifted for one transaction on Cloud SQL (task 5373).
    """
    async def seed() -> None:
        await _route("put_code_writers", _admin(world.a), {"writers": [_email("ana")]})
        await _route("post_code_pause", _admin(world.a))

    _run(world, seed)
    a_before = _stored(world, world.a)
    forced_before = _forced(world)
    assert set(forced_before) == set(_STORE_TABLES)
    bob = f"bob.{TAG}@stuj7b.test"
    seen: dict[str, Any] = {}
    with world.p.admin_engine.connect() as c:
        tx = c.begin()
        try:
            bypass = c.execute(text(
                "SELECT rolsuper OR rolbypassrls FROM pg_roles "
                "WHERE rolname = current_user")).scalar()
            if not bypass:
                for table in _STORE_TABLES:
                    c.execute(text(f"ALTER TABLE {table} NO FORCE ROW LEVEL SECURITY"))
            c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": world.b})
            # Non-vacuity: bound to org B, this session still sees the row of
            # org A, so RLS binds nothing here and only the statements can.
            visible = c.execute(text(
                "SELECT count(*) FROM org_settings WHERE key = :k "
                "AND organization_id = CAST(:o AS uuid)"),
                {"k": code_right.SETTING_KEY, "o": world.a}).scalar()
            assert visible == 1, "RLS still binds this session, so the case proves nothing"
            db = _SyncDB(c)
            read = asyncio.run(code_right.read_setting(db))
            refusal = asyncio.run(code_right.code_refusal(db, _email("ana"), studio_held=True))
            old, new = asyncio.run(code_right.save_writers(db, writers=[bob], by=_email("admin")))
            for org in (world.a, world.b):
                seen[org] = _value(c.execute(text(
                    "SELECT value FROM org_settings WHERE key = :k "
                    "AND organization_id = CAST(:o AS uuid)"),
                    {"k": code_right.SETTING_KEY, "o": org}).scalar())
        finally:
            tx.rollback()
    assert read == code_right.CodeSetting()
    assert refusal == "code_off"  # org A is paused, so a read of org A says code_paused
    assert old.writers == () and new.writers == (bob,)
    assert seen[world.a] == a_before
    assert seen[world.b] == {"writers": [bob], "paused_at": None, "paused_by": None}
    # The rollback kept nothing, and each table has its FORCE flag back.
    assert _stored(world, world.a) == a_before and _stored(world, world.b) is None
    assert _forced(world) == forced_before


# ── Finding 4: a write answers the stored writer and time ──────────────────


def _row(world: Any, org: str) -> Any:
    with world.p.admin_engine.connect() as c:
        return c.execute(text(
            "SELECT updated_by, updated_at FROM org_settings WHERE key = :k "
            "AND organization_id = CAST(:o AS uuid)"),
            {"k": code_right.SETTING_KEY, "o": org}).first()


def test_r8_each_write_answers_the_stored_writer_and_time(world) -> None:
    admin = _admin(world.a)
    for handler, payload in (("put_code_writers", {"writers": [_email("ana")]}),
                             ("post_code_pause", None), ("post_code_resume", None)):
        got = _run(world, lambda h=handler, p=payload: _route(h, admin, p))
        row = _row(world, world.a)
        assert got["changed"] is True, handler
        assert got["updated_by"] == row.updated_by == _email("admin"), handler
        assert got["updated_at"] == row.updated_at.isoformat(), handler
    read = _run(world, lambda: _route("get_code_setting", admin))
    assert read["updated_at"] == _row(world, world.a).updated_at.isoformat()


# ── Finding 5: If-Match on PUT ─────────────────────────────────────────────


def test_r8_a_stale_if_match_answers_412_and_writes_nothing(world) -> None:
    admin, other = _admin(world.a), _admin(world.a, f"other.{TAG}@stuj7a.test")

    async def go() -> Any:
        await _route("put_code_writers", admin, {"writers": [_email("ana"), _email("gus")]})
        page = await _route("get_code_setting", admin)
        # The other admin removes gus.
        await _route("put_code_writers", other, {"writers": [_email("ana")]}, page["updated_at"])
        try:
            await _route("put_code_writers", admin,
                         {"writers": [_email("ana"), _email("gus")]}, page["updated_at"])
        except HTTPException as exc:
            return exc
        return None

    audits_before = len(world.audits)
    exc = _run(world, go)
    assert isinstance(exc, HTTPException) and exc.status_code == 412
    assert exc.detail["code"] == "precondition_failed"
    assert exc.detail["current"]["writers"] == [_email("ana")]
    assert _stored(world, world.a)["writers"] == [_email("ana")]
    assert len(world.audits) == audits_before + 2
    assert _row(world, world.a).updated_by == f"other.{TAG}@stuj7a.test"


def test_r8_put_with_the_read_time_or_no_header_writes(world) -> None:
    admin = _admin(world.a)

    async def go() -> Any:
        first = await _route("put_code_writers", admin, {"writers": [_email("ana")]})
        second = await _route("put_code_writers", admin,
                              {"writers": [_email("gus")]}, first["updated_at"])
        third = await _route("put_code_writers", admin, {"writers": [_email("out")]})
        return first, second, third

    first, second, third = _run(world, go)
    assert second["changed"] is True and second["updated_at"] != first["updated_at"]
    assert third["writers"] == [_email("out")]
    assert _stored(world, world.a)["writers"] == [_email("out")]


# ── Task 5540, D258: code opens to each holder of Studio (dark) ────────────


_HOLDERS = ("admin", "ana", "gus", "out")


def test_r8_the_open_flag_gives_code_to_each_studio_holder(
        world, app_engine, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    """On the real resolver, as the app role. Flag off: as before. Flag on
    for org A: each active holder of the feature passes with no row, a
    suspended member and a member with a deny do not. A pause answers
    ``code_paused``. The flag of org B alone leaves org A as before."""
    _assert_non_priv(app_engine)
    monkeypatch.setattr(get_settings(), "studio_code_open_orgs", "")
    off = _run(world, lambda: _answers(world))
    monkeypatch.setattr(get_settings(), "studio_code_open_orgs", world.b)
    other = _run(world, lambda: _answers(world))
    monkeypatch.setattr(get_settings(), "studio_code_open_orgs", world.a)
    on = _run(world, lambda: _answers(world))
    mine = _run(world, lambda: _route("get_my_code_right", UserContext(
        email=_email("out"), role=UserRole.EMPLOYEE,
        access=build_access(["feature:studio"]), organization_id=world.a)))
    read = _run(world, lambda: _route("get_code_setting", _admin(world.a)))

    async def paused() -> Any:
        await _route("post_code_pause", _admin(world.a))
        return await _answers(world)

    stopped = _run(world, paused)
    assert off == {key: "code_off" for key in PEOPLE}
    assert other == off, "the flag of org B opens nothing in org A"
    assert on == {**{k: None for k in _HOLDERS}, "gone": "code_off", "nostudio": "code_off"}
    assert mine == {"writable": True, "code": None}
    assert read["restricted"] is False and read["writers"] == []
    # The pause wrote the row, and it keeps the absent key (no new byte).
    assert "restricted" not in _stored(world, world.a)
    assert stopped == {key: "code_paused" for key in PEOPLE}
    assert _stored(world, world.b) is None, "org B has no row"


def test_r8_a_restricted_org_reads_the_list(world, monkeypatch: pytest.MonkeyPatch) -> None:
    """Flag on. Restricted with an empty list is nobody. A save without the
    key keeps the restriction. Opening again lets each holder in."""
    monkeypatch.setattr(get_settings(), "studio_code_open_orgs", world.a)

    async def go() -> Any:
        out: dict[str, Any] = {}
        out["put"] = await _route("put_code_writers", _admin(world.a),
                                  {"writers": [], "restricted": True})
        out["nobody"] = await _answers(world)
        await _route("put_code_writers", _admin(world.a), {"writers": [_email("ana")]})
        out["listed"] = await _answers(world)
        out["stored"] = _stored(world, world.a)
        await _route("put_code_writers", _admin(world.a), {"writers": []})
        out["emptied"] = await _answers(world)
        out["reopen"] = await _route("put_code_writers", _admin(world.a),
                                     {"writers": [], "restricted": False})
        out["open"] = await _answers(world)
        return out

    got = _run(world, go)
    assert got["put"]["restricted"] is True
    assert got["nobody"] == {key: "code_off" for key in PEOPLE}
    assert got["listed"] == {key: (None if key == "ana" else "code_off") for key in PEOPLE}
    assert got["stored"] == {"writers": [_email("ana")], "paused_at": None,
                             "paused_by": None, "restricted": True}
    assert got["emptied"] == {key: "code_off" for key in PEOPLE}, \
        "removing the last name never opens the org"
    assert got["reopen"]["restricted"] is False
    assert got["open"] == {**{k: None for k in _HOLDERS}, "gone": "code_off",
                           "nostudio": "code_off"}


def test_r8_a_list_from_before_the_flag_stays_restricted(
        world, monkeypatch: pytest.MonkeyPatch) -> None:
    """A list that an admin saved with the flag off has no key. With the flag
    on, its names keep the restriction. The flag off answers no key and
    refuses one in a body."""
    monkeypatch.setattr(get_settings(), "studio_code_open_orgs", "")

    async def before() -> Any:
        saved = await _route("put_code_writers", _admin(world.a),
                             {"writers": [f"group:{GROUP}"]})
        try:
            refused = await _route("put_code_writers", _admin(world.a),
                                   {"writers": [], "restricted": False})
        except HTTPException as exc:
            refused = exc
        return saved, refused

    saved, refused = _run(world, before)
    assert "restricted" not in saved
    assert isinstance(refused, HTTPException) and refused.status_code == 422
    assert _stored(world, world.a) == {"writers": [f"group:{GROUP}"], "paused_at": None,
                                       "paused_by": None}
    monkeypatch.setattr(get_settings(), "studio_code_open_orgs", world.a)
    on = _run(world, lambda: _answers(world))
    assert on == {key: (None if key == "gus" else "code_off") for key in PEOPLE}
