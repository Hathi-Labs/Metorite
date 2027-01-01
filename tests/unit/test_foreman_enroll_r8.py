"""SRV-2a (task 7469): the one-time code of a machine, on a real database (R8).

Spec: ``project-docs/specs/metorite_forge.md`` §23.3 A and B, and the SRV-2a row
of §23.6.

The REAL gateway app makes a code, and the REAL edge app trades it, as a role
with NOBYPASSRLS, on a phase-4-promoted catalog of its own.

**The mutations (R7).** ``S`` is ``acb_auth/foreman_enroll.py``, ``A`` is
``routes/agent_access.py`` and ``T`` is ``acb_auth/agent_tokens.py``.

* M1. ``S`` ``_SPEND_SQL`` without ``used_at IS NULL``.
  ``test_two_trades_at_the_same_moment_give_one_pair``.
* M2. ``S`` ``_SPEND_SQL`` without ``expires_at > now()``.
  ``test_each_bad_code_gives_the_same_bytes_and_makes_no_row``.
* M3. ``S`` returns a refusal in place of a raise.
  ``test_a_full_cap_at_the_trade_keeps_the_code_good``.
* M4. ``T`` ``create_machine_pair_in`` in two transactions, or ``S`` commits
  after the spend. ``test_a_failure_between_the_two_connections_leaves_no_row``.
* M5. ``S`` drops ``active_member_in``.
  ``test_a_person_who_left_the_organization_gets_the_400``.
* M6. ``S`` opens a second session in the trade.
  ``test_the_trade_needs_one_database_connection``.
* M7. ``A`` ``_enroll_person`` without the agent check.
  ``test_an_agent_cannot_make_a_code``.
* M8. ``A`` ``make_enroll_code`` skips ``_take_ticket``.
  ``test_the_ticket_binds_each_field_and_its_purpose``.
* M9. ``S`` ``create_code`` without the lock.
  ``test_two_makings_at_once_cannot_pass_the_five``.
* M10. ``S`` ``_PRUNE_SQL`` without the organization.
  ``test_the_daily_delete_takes_old_rows_of_its_organization_only``.

The gate is ``TENANT_LADDER_DATABASE_URL``. A skip is not a pass. Run::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_foreman_enroll_r8.py -v -rs
"""
from __future__ import annotations

import asyncio
import json
import os
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import pytest

pytest.importorskip("sqlalchemy")

from acb_auth import (
    AgentScope,
    EffectiveAccess,
    UserContext,
    UserRole,
    agent_oauth,
    agent_tokens,
    foreman_enroll,
)
from acb_common import get_settings
from acb_common.db import bind_tenant, release_tenant
from agent_edge import app as edge_app_module
from agent_edge import oauth_limit
from fastapi import HTTPException
from gateway.routes import agent_access
from gateway.routes.admin import members
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from structlog.testing import capture_logs

from tests.unit import test_agent_box_token_routes as br
from tests.unit import test_mcp_edge_writes as w
from tests.unit._tenant_ladder import (
    apply_ladder,
    create_scratch_db,
    owner_parity,
    tenant_engine_scope,
)
from tests.unit.r8_roles import alter_role
from tests.unit.test_agent_box_token_routes import audits, redis_fake  # noqa: F401

pytestmark = w._DB_GATE

_ROOT = Path(__file__).resolve().parents[2]
MEMBER, OTHER, B_MEMBER = br.MEMBER, br.OTHER, br.B_MEMBER
CHECK = "/agent-access/enroll-codes/check"
MAKE = "/agent-access/enroll-codes"
ENROLL = "/foreman/enroll"
REFUSED = (400, b'{"error":"invalid_code"}')

_APP_ROLE = "acb_app_enrollcode"
_APP_PW = "enrollcode_scratch_pw"


@pytest.fixture(scope="module")
def world():
    """A promoted catalog. Org A holds the member, another member, a team
    project and a hidden one. Org B holds one member, and the member of A too."""
    if not w._URL:
        pytest.skip("TENANT_LADDER_DATABASE_URL unset")
    admin_url = make_url(w._URL)
    dedicated = f"{admin_url.database}_enrollcode"
    w._drop_database(admin_url, dedicated)
    with create_engine(admin_url, isolation_level="AUTOCOMMIT").connect() as c:
        create_scratch_db(c, dedicated)
    ded = admin_url.set(database=dedicated)
    eng = create_engine(ded, future=True)
    with eng.begin() as conn:
        apply_ladder(conn)
    for phase in ("01_add_columns.sql", "02_backfill.sql", "03_constraints.sql",
                  "04_policies.sql"):
        with eng.begin() as conn, open(os.path.join(w._GENERATED, phase),
                                       encoding="utf-8") as fh:
            w._exec_sql_file(conn, fh.read())
    with eng.begin() as conn:
        owner_parity(conn)
    with create_engine(ded, isolation_level="AUTOCOMMIT").connect() as c:
        c.execute(text(
            f"DO $$ BEGIN IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname='{_APP_ROLE}')"
            f" THEN CREATE ROLE {_APP_ROLE} LOGIN; END IF; END $$;"))
        alter_role(c, f"ALTER ROLE {_APP_ROLE} WITH LOGIN PASSWORD '{_APP_PW}' "
                      "NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS INHERIT")
        c.execute(text(f'GRANT CONNECT ON DATABASE "{dedicated}" TO {_APP_ROLE}'))
        c.execute(text(f"GRANT USAGE ON SCHEMA public TO {_APP_ROLE}"))
        c.execute(text("GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES "
                       f"IN SCHEMA public TO {_APP_ROLE}"))
        c.execute(text(f"GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO {_APP_ROLE}"))

    org, org_b = str(uuid.uuid4()), str(uuid.uuid4())
    with eng.begin() as c:
        for oid, slug in ((org, "enroll-a"), (org_b, "enroll-b")):
            c.execute(text("INSERT INTO organization (id, slug, display_name) "
                           "VALUES (:id, :s, :s)"), {"id": oid, "s": slug})
    a, b = w._Seeder(eng, org), w._Seeder(eng, org_b)
    a.member(MEMBER, ["feature:projects"])
    a.member(OTHER, ["feature:projects"])
    a.member(br.ADMIN, ["feature:projects", "feature:integrations", "integrations:manage"])
    b.member(B_MEMBER, ["feature:projects"])
    team = a.project("Team")
    hidden = str(a.one(
        "INSERT INTO pm_projects (name, status, source, created_by, organization_id,"
        " timezone, owns_statuses) VALUES ('Hidden', 'active', 'manual', :a,"
        " CAST(:o AS uuid), 'Asia/Kolkata', true) RETURNING id", a=w.OWNER, o=org))
    a.one("INSERT INTO pm_project_grants (project_id, subject, created_by, organization_id)"
          " VALUES (CAST(:p AS uuid), :s, :a, CAST(:o AS uuid)) RETURNING project_id",
          p=hidden, s=OTHER, a=w.OWNER, o=org)
    made = SimpleNamespace(admin=eng, org=org, org_b=org_b, team=team, hidden=hidden,
                           c={}, tok={})
    made.c["oauth"], made.tok["oauth"] = a.connection(scopes=w.WRITE_SCOPES)
    made.app_dsn = admin_url.set(
        database=dedicated, username=_APP_ROLE, password=_APP_PW,
    ).render_as_string(hide_password=False)
    yield made
    eng.dispose()
    w._drop_database(admin_url, dedicated)


#: The gateway app with the box flags, and no live box of an older test.
live = br.live


@pytest.fixture
def on(live, monkeypatch):
    """The four flags on, and an empty table of codes and audit rows."""
    for name, value in (("forge_enroll_orgs", "*"), ("forge_orgs", "*"),
                        ("agent_box_health_orgs", "*"), ("agent_oauth_limit_enabled", True)):
        monkeypatch.setattr(get_settings(), name, value)

    async def no_wait(counts: Any) -> int:
        return 0

    # The real count has its test in test_agent_oauth_limit.py.
    monkeypatch.setattr(oauth_limit, "_seconds_to_wait", no_wait)
    with live.admin.begin() as c:
        c.execute(text("DELETE FROM agent_enroll_code"))
        c.execute(text("DELETE FROM agent_token"
                       " WHERE connection_id IN (SELECT id FROM agent_connection"
                       " WHERE credential = 'box')"))
        c.execute(text("DELETE FROM agent_connection WHERE credential = 'box'"))
    live.audit_from = _admin(live, "SELECT now()")[0]
    return live


def _admin(world, sql: str, **params: Any) -> Any:
    with world.admin.begin() as c:
        return c.execute(text(sql), params).first()


def _all(world, sql: str, **params: Any) -> list[Any]:
    with world.admin.begin() as c:
        return list(c.execute(text(sql), params).all())


def _change(world, sql: str, **params: Any) -> int:
    with world.admin.begin() as c:
        return c.execute(text(sql), params).rowcount


def _fields(world, name: str = "new-server", **kw: Any) -> dict[str, Any]:
    return {"name": name, "project_id": world.team, "days": 30, **kw}


async def _ask(world, body: dict[str, Any], email: str = MEMBER) -> httpx.Response:
    r = await br._as(world, email, "POST", CHECK, body)
    assert r.status_code == 200, r.text
    assert r.headers["cache-control"] == "no-store"
    return await br._as(world, email, "POST", MAKE, {**body, "ticket": r.json()["ticket"]})


async def _make(world, email: str = MEMBER, **kw: Any) -> dict[str, Any]:
    r = await _ask(world, _fields(world, **kw), email)
    assert r.status_code == 200, r.text
    assert r.headers["cache-control"] == "no-store"
    return r.json()


async def _enroll(world, code: Any, **extra: Any) -> httpx.Response:
    """One trade at the REAL edge app, as a new server sends it."""
    async def go() -> httpx.Response:
        async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=edge_app_module.create_app()),
                base_url=w.ISSUER) as c:
            return await c.post(ENROLL, json={"code": code, **extra})
    return await br._in_scope(world, go)


def _row(world, code_id: str) -> Any:
    return _admin(world, "SELECT * FROM agent_enroll_code WHERE id = CAST(:i AS uuid)", i=code_id)


def _rows(world) -> tuple[int, int]:
    """The box connections and their tokens, live or not."""
    return (int(_admin(world, "SELECT count(*) FROM agent_connection"
                              " WHERE credential = 'box'")[0]),
            int(_admin(world, "SELECT count(*) FROM agent_token t JOIN agent_connection c"
                              " ON c.id = t.connection_id WHERE c.credential = 'box'")[0]))


def _audit_rows(world) -> list[Any]:
    return _all(world, "SELECT actor, action, target, payload, organization_id FROM audit_event"
                       " WHERE action LIKE 'foreman_enroll.%' AND at >= :t ORDER BY at", t=world.audit_from)


async def _works(world, code: str) -> None:
    r = await _enroll(world, code)
    assert r.status_code == 200, r.text
    assert _rows(world) == (2, 2)


# ── A. The code ─────────────────────────────────────────────────────────────


async def test_a_code_is_stored_as_its_hash_and_lives_ten_minutes(on) -> None:
    made = await _make(on)
    assert set(made) == {"id", "code", "name", "project_id", "days", "expires_at"}
    assert foreman_enroll.well_formed(made["code"])
    row = _row(on, made["id"])
    assert row.code_hash == agent_tokens.hash_token(made["code"])
    assert made["code"] not in repr(tuple(row))
    assert (str(row.organization_id), row.member_email, row.name, str(row.project_id),
            row.days, row.used_at) == (on.org, MEMBER, "new-server", on.team, 30, None)
    assert row.expires_at - row.created_at == timedelta(seconds=foreman_enroll.CODE_LIFE_S)
    assert _rows(on) == (0, 0)


async def test_an_agent_cannot_make_a_code(on, monkeypatch) -> None:
    for method, path, body in (("POST", CHECK, _fields(on)),
                               ("POST", MAKE, {**_fields(on), "ticket": "x"}),
                               ("DELETE", f"{MAKE}/{uuid.uuid4()}", None)):
        r = await br._signed(on, method, path, body)
        assert r.status_code in (401, 403, 404), (path, r.status_code)
    for pair in agent_oauth.MCP_ROUTES:
        assert "enroll" not in pair[1]
    # The second lock: a user with ``agent`` set never reaches the act.
    monkeypatch.setattr(agent_access, "current_tenant", lambda: on.org)
    user = UserContext(
        email=MEMBER, role=UserRole.EMPLOYEE, organization_id=on.org,
        access=EffectiveAccess(is_active=True), agent=AgentScope(connection_id=str(uuid.uuid4())))
    for call in (lambda: agent_access.check_enroll_code(None, user),
                 lambda: agent_access.make_enroll_code(None, user),
                 lambda: agent_access.end_enroll_code(uuid.uuid4(), user)):
        with pytest.raises(HTTPException) as caught:
            await call()
        assert caught.value.status_code == 404
    assert _admin(on, "SELECT count(*) FROM agent_enroll_code")[0] == 0


async def test_the_ticket_binds_each_field_and_its_purpose(on) -> None:
    body = _fields(on)

    async def ticket() -> str:
        return (await br._as(on, MEMBER, "POST", CHECK, body)).json()["ticket"]

    async def make(fields: dict[str, Any], t: str | None, email: str = MEMBER) -> int:
        return (await br._as(on, email, "POST", MAKE, {**fields, "ticket": t})).status_code

    assert await make(body, None) == 400
    assert await make({**body, "name": "other"}, await ticket()) == 400
    assert await make({**body, "days": 31}, await ticket()) == 400
    assert await make({**body, "project_id": on.hidden}, await ticket()) == 400
    assert await make(body, await ticket(), OTHER) == 400
    # A ticket of a box mint makes no code, and a ticket of a code mints no box.
    box = {"name": body["name"], "scopes": ["projects:read"], "days": 30,
           "pinned_projects": [on.team]}
    assert await make(body, await br._ticket(on, box)) == 400
    r = await br._as(on, MEMBER, "POST", br.MINT, {**box, "ticket": await ticket()})
    assert r.status_code == 400
    assert _admin(on, "SELECT count(*) FROM agent_enroll_code")[0] == 0
    good = await ticket()
    assert await make(body, good) == 200
    assert await make(body, good) == 400
    assert _admin(on, "SELECT count(*) FROM agent_enroll_code")[0] == 1


async def test_the_reach_the_allowlist_and_the_form_bind_the_making(on, monkeypatch) -> None:
    for bad in (_fields(on, project_id=on.hidden), _fields(on, project_id=str(uuid.uuid4())),
                _fields(on, project_id="x"), _fields(on, days=0), _fields(on, days=366),
                _fields(on, days="30"), _fields(on, name=" "), _fields(on, name="mbt_" + "A" * 43),
                _fields(on, organization_id=on.org_b), _fields(on, member_email=OTHER),
                _fields(on, scopes=["projects:read"])):
        r = await br._as(on, MEMBER, "POST", CHECK, bad)
        assert r.status_code == 422, (bad, r.text)
    monkeypatch.setattr(get_settings(), "agent_access_writes_enabled", False)
    assert (await br._as(on, MEMBER, "POST", CHECK, _fields(on))).status_code == 422
    monkeypatch.setattr(get_settings(), "agent_access_writes_enabled", True)
    monkeypatch.setattr(get_settings(), "agent_access_orgs", on.org_b)
    assert (await br._as(on, MEMBER, "POST", CHECK, _fields(on))).status_code == 403
    assert _admin(on, "SELECT count(*) FROM agent_enroll_code")[0] == 0


async def test_with_the_flag_off_only_the_end_of_a_code_stays(on, monkeypatch) -> None:
    made = await _make(on)
    for off in ({"forge_enroll_orgs": ""}, {"forge_enroll_orgs": on.org_b}, {"forge_orgs": ""},
                {"agent_box_health_orgs": ""}, {"agent_oauth_limit_enabled": False}):
        with monkeypatch.context() as m:
            for name, value in off.items():
                m.setattr(get_settings(), name, value)
            for path in (CHECK, MAKE):
                r = await br._as(on, MEMBER, "POST", path, _fields(on))
                assert r.status_code == 404, (off, path)
    monkeypatch.setattr(get_settings(), "forge_enroll_orgs", "")
    r = await br._as(on, MEMBER, "DELETE", f"{MAKE}/{made['id']}")
    assert r.status_code == 204


async def test_five_live_codes_at_most_and_a_person_ends_one(on) -> None:
    codes = [await _make(on, name=f"box-{i}") for i in range(5)]
    full = await _ask(on, _fields(on))
    assert full.status_code == 409 and full.json()["detail"]["error"] == "enroll_codes_full"
    await _make(on, email=OTHER, project_id=on.hidden)  # the count is for each person
    one = f"{MAKE}/{codes[0]['id']}"
    assert (await br._as(on, OTHER, "DELETE", one)).status_code == 404
    assert (await br._as(on, MEMBER, "DELETE", one)).status_code == 204
    assert (await br._as(on, MEMBER, "DELETE", one)).status_code == 404
    ended = await _enroll(on, codes[0]["code"])
    assert (ended.status_code, ended.content) == REFUSED
    await _make(on)
    assert (await _ask(on, _fields(on))).status_code == 409
    # A late code and a used one leave room too.
    _change(on, "UPDATE agent_enroll_code SET created_at = now() - interval '1 hour',"
                " expires_at = now() - interval '1 second' WHERE id = CAST(:i AS uuid)",
            i=codes[1]["id"])
    await _make(on)
    await _works(on, codes[2]["code"])
    assert (await br._as(on, MEMBER, "DELETE", f"{MAKE}/{codes[2]['id']}")).status_code == 404
    await _make(on)


@contextmanager
def _bound(org: str) -> Iterator[None]:
    """The tenant of a request, as ``get_current_user`` binds it."""
    token = bind_tenant(org)
    try:
        yield
    finally:
        release_tenant(token)


async def _waiting(world, on_what: str) -> bool:
    """True when a backend of the app role waits for a lock within 10 s."""
    for _ in range(200):
        if _admin(world, "SELECT 1 FROM pg_stat_activity a JOIN pg_locks l ON l.pid = a.pid"
                         " WHERE a.usename = :u AND a.datname = current_database()"
                         " AND NOT l.granted AND l.locktype = :t",
                  u=_APP_ROLE, t=on_what) is not None:
            return True
        await asyncio.sleep(0.05)
    return False


async def test_two_makings_at_once_cannot_pass_the_five(on, monkeypatch) -> None:
    """The first making holds the lock of the person after its count. The
    second one waits for it, and then it counts five."""
    for i in range(4):
        await _make(on, name=f"box-{i}")
    counted, go = asyncio.Event(), asyncio.Event()
    real = foreman_enroll._exec

    async def held(session: Any, sql: str, **params: Any) -> Any:
        got = await real(session, sql, **params)
        if sql is foreman_enroll._LIVE_COUNT_SQL and not counted.is_set():
            counted.set()
            await go.wait()
        return got

    monkeypatch.setattr(foreman_enroll, "_exec", held)

    async def one() -> Any:
        with _bound(on.org):
            return await foreman_enroll.create_code(MEMBER, "x", project_id=on.team, days=1)

    async with tenant_engine_scope(on.app_dsn):
        first = asyncio.create_task(one())
        await asyncio.wait_for(counted.wait(), 20)
        second = asyncio.create_task(one())
        waited = await _waiting(on, "advisory")
        go.set()
        got = await asyncio.wait_for(asyncio.gather(first, second), 30)
    assert waited and [g is None for g in got] == [False, True]
    assert _admin(on, "SELECT count(*) FROM agent_enroll_code")[0] == 5


# ── B. The trade ────────────────────────────────────────────────────────────


async def test_a_trade_gives_the_two_tokens_of_the_machine(on) -> None:
    made = await _make(on, days=12)
    r = await _enroll(on, made["code"])
    assert r.status_code == 200 and set(r.json()) == {"setup_code"}
    assert r.headers["cache-control"] == "no-store"
    agent, runner, project = r.json()["setup_code"].split(".")
    assert project == on.team
    row = _row(on, made["id"])
    assert row.used_at is not None

    async def look() -> Any:
        return await agent_tokens.lookup_token(agent), await agent_tokens.lookup_token(runner)
    looked = await br._in_scope(on, look)
    for token, cid, scopes, pins in (
            (looked[0], row.agent_connection_id, ["projects:read", "projects:write"], [on.team]),
            (looked[1], row.runner_connection_id, ["box:runner"], [])):
        assert token is not None
        c = br._conn(on, str(cid))
        assert (str(c.organization_id), c.member_email, c.client_name, c.credential) == (
            on.org, MEMBER, "new-server", "box")
        assert list(c.scopes) == scopes and [str(p) for p in c.pinned_projects] == pins
        assert c.include_personal is False and (c.expires_at - c.created_at).days == 12
        assert br._live_tokens(on, str(cid)) == 1
    assert (await br._edge(on, agent)).status_code == 200
    assert _rows(on) == (2, 2)


async def _two_trades(world, code: str, monkeypatch, *, first_fails: bool) -> list[Any]:
    """Two trades on two connections. The first one holds its spend until the
    database shows that the second one waits for it."""
    spent, go = asyncio.Event(), asyncio.Event()
    real = agent_tokens.create_machine_pair_in

    async def held(*a: Any, **k: Any) -> Any:
        if not spent.is_set():
            spent.set()
            await go.wait()
            if first_fails:
                raise RuntimeError("the first trade ends here")
        return await real(*a, **k)

    monkeypatch.setattr(agent_tokens, "create_machine_pair_in", held)
    async with tenant_engine_scope(world.app_dsn):
        first = asyncio.create_task(foreman_enroll.trade(code))
        await asyncio.wait_for(spent.wait(), 20)
        second = asyncio.create_task(foreman_enroll.trade(code))
        waited = await _waiting(world, "transactionid")
        go.set()
        got = await asyncio.wait_for(
            asyncio.gather(first, second, return_exceptions=True), 30)
    assert waited, "the second trade did not wait for the first one"
    return got


async def test_two_trades_at_the_same_moment_give_one_pair(on, monkeypatch) -> None:
    made = await _make(on)
    first, second = await _two_trades(on, made["code"], monkeypatch, first_fails=False)
    assert isinstance(first, foreman_enroll.Traded) and second is None
    assert _rows(on) == (2, 2)
    assert str(_row(on, made["id"]).agent_connection_id) == first.agent_connection_id


async def test_a_trade_that_waits_wins_when_the_first_one_fails(on, monkeypatch) -> None:
    made = await _make(on)
    first, second = await _two_trades(on, made["code"], monkeypatch, first_fails=True)
    assert isinstance(first, RuntimeError) and isinstance(second, foreman_enroll.Traded)
    assert _rows(on) == (2, 2)


async def test_many_trades_at_once_give_one_pair(on) -> None:
    made = await _make(on)
    async with tenant_engine_scope(on.app_dsn):
        got = await asyncio.gather(*(foreman_enroll.trade(made["code"]) for _ in range(12)))
    assert len([g for g in got if g is not None]) == 1
    assert _rows(on) == (2, 2)


async def test_each_bad_code_gives_the_same_bytes_and_makes_no_row(on, monkeypatch) -> None:
    used, late, ended, edge_case, flag = [await _make(on, name=f"n{i}") for i in range(5)]
    await _works(on, used["code"])
    for made, when in ((late, "1 hour"), (edge_case, "0 seconds")):
        _change(on, "UPDATE agent_enroll_code SET created_at = now() - interval '2 hours',"
                    " expires_at = now() - CAST(:w AS interval) WHERE id = CAST(:i AS uuid)",
                w=when, i=made["id"])
    assert (await br._as(on, MEMBER, "DELETE", f"{MAKE}/{ended['id']}")).status_code == 204
    answers = [await _enroll(on, code) for code in (
        used["code"], late["code"], edge_case["code"], ended["code"],
        foreman_enroll.new_code(), "mec_short", "")]
    for off in ({"forge_enroll_orgs": on.org_b}, {"forge_orgs": on.org_b},
                {"agent_box_health_orgs": ""}, {"agent_box_tokens_enabled": False},
                {"agent_access_orgs": on.org_b}, {"agent_access_writes_enabled": False}):
        with monkeypatch.context() as m:
            for name, value in off.items():
                m.setattr(get_settings(), name, value)
            answers.append(await _enroll(on, flag["code"]))
    assert {(r.status_code, r.content) for r in answers} == {REFUSED}
    assert len({tuple(sorted(r.headers.items())) for r in answers}) == 1
    assert _rows(on) == (2, 2)
    assert len(_audit_rows(on)) == 6  # five makings and one trade
    # A live code that Metorite refused is still good, and an empty flag is 404.
    with monkeypatch.context() as m:
        m.setattr(get_settings(), "forge_enroll_orgs", "")
        assert (await _enroll(on, flag["code"])).status_code == 404
    assert (await _enroll(on, flag["code"])).status_code == 200


async def test_a_failure_between_the_two_connections_leaves_no_row(on, monkeypatch) -> None:
    made = await _make(on)
    real, calls = agent_tokens._insert_box_in, []

    async def second_fails(*a: Any, **k: Any) -> Any:
        calls.append(1)
        if len(calls) == 2:
            raise OSError("the database went away")
        return await real(*a, **k)

    with monkeypatch.context() as m:
        m.setattr(agent_tokens, "_insert_box_in", second_fails)
        r = await _enroll(on, made["code"])
    assert r.status_code == 503 and int(r.headers["retry-after"]) > 0 and len(calls) == 2
    assert _rows(on) == (0, 0) and _row(on, made["id"]).used_at is None
    assert [a.action for a in _audit_rows(on)] == [foreman_enroll.CREATE_ACTION]
    await _works(on, made["code"])


async def test_a_full_cap_at_the_trade_keeps_the_code_good(on, monkeypatch) -> None:
    """The cap has room for one connection. So the first insert goes in and the
    second one is refused, and neither stays."""
    made = await _make(on)
    with monkeypatch.context() as m:
        m.setattr(agent_tokens, "BOX_MEMBER_CAP", 1)
        r = await _enroll(on, made["code"])
    assert (r.status_code, r.content) == REFUSED
    assert _rows(on) == (0, 0) and _row(on, made["id"]).used_at is None
    await _works(on, made["code"])


async def test_a_code_of_one_organization_makes_rows_of_it_only(on) -> None:
    made = await _make(on)
    for extra in ({"organization_id": on.org_b}, {"org": on.org_b},
                  {"member_email": B_MEMBER}, {"project_id": on.hidden}):
        r = await _enroll(on, made["code"], **extra)
        assert r.status_code == 400 and r.json() == {"error": "invalid_request"}
    assert _rows(on) == (0, 0)

    # The tenant of another organization around the trade changes nothing.
    async def go() -> Any:
        with _bound(on.org_b):
            return await foreman_enroll.trade(made["code"])
    traded = await br._in_scope(on, go)
    assert traded is not None and traded.organization_id == on.org
    for sql in ("SELECT DISTINCT organization_id FROM agent_connection WHERE credential = 'box'",
                "SELECT DISTINCT t.organization_id FROM agent_token t JOIN agent_connection c"
                " ON c.id = t.connection_id WHERE c.credential = 'box'"):
        assert [str(r[0]) for r in _all(on, sql)] == [on.org]
    assert {str(a.organization_id) for a in _audit_rows(on)} == {on.org}


@pytest.mark.parametrize(("cutover", "tables"), [
    ("1", ("org_membership", "app_user")), ("0", ("org_membership", "app_user")),
    # One of the two alone. The identity tables can be late (review, P3-2).
    ("1", ("app_user",)), ("1", ("org_membership",)), ("0", ("app_user",))])
async def test_a_person_who_left_the_organization_gets_the_400(
        on, monkeypatch, cutover, tables) -> None:
    made = await _make(on)
    monkeypatch.setenv("IDENTITY_CUTOVER", cutover)
    member = ("UPDATE org_membership SET status = :s WHERE organization_id = CAST(:o AS uuid)"
              " AND user_id = (SELECT id FROM user_identity WHERE email = :e)")
    user = ("UPDATE app_user SET status = :s WHERE organization_id = CAST(:o AS uuid)"
            " AND email = :e")
    try:
        for sql in [{"org_membership": member, "app_user": user}[t] for t in tables]:
            assert _change(on, sql, s="suspended", o=on.org, e=MEMBER) == 1
        r = await _enroll(on, made["code"])
        assert (r.status_code, r.content) == REFUSED
        assert _rows(on) == (0, 0) and _row(on, made["id"]).used_at is None
    finally:
        for sql in (member, user):
            _change(on, sql, s="active", o=on.org, e=MEMBER)
    await _works(on, made["code"])


async def test_revoke_all_ends_each_live_code_first(on) -> None:
    """Review, P2-1. After "Revoke all box tokens", a code that leaked gives no
    token. A code of another organization stays good. Mutation: the route
    without ``first=foreman_enroll.end_codes_in`` -> red."""
    mine, theirs = await _make(on), await _make(on, email=OTHER, project_id=on.hidden)
    elsewhere = _plant(on, on.org_b, B_MEMBER, "-5 minutes")
    r = await br._as(on, br.ADMIN, "POST", br.REVOKE_ALL)
    assert r.status_code == 200, r.text
    for code in (mine, theirs):
        got = await _enroll(on, code["code"])
        assert (got.status_code, got.content) == REFUSED
    assert _rows(on) == (0, 0)
    assert _admin(on, "SELECT expires_at > now() FROM agent_enroll_code"
                      " WHERE id = CAST(:i AS uuid)", i=elsewhere)[0] is True


async def test_revoke_all_beside_a_trade_leaves_no_live_token(on, monkeypatch) -> None:
    """The trade holds its code. So the revoke waits for it, and then it finds
    the two new connections. Mutation: the codes after the connections -> red."""
    made = await _make(on)
    spent, go = asyncio.Event(), asyncio.Event()
    real = agent_tokens.create_machine_pair_in

    async def held(*a: Any, **k: Any) -> Any:
        spent.set()
        await go.wait()
        return await real(*a, **k)

    monkeypatch.setattr(agent_tokens, "create_machine_pair_in", held)
    async with tenant_engine_scope(on.app_dsn):
        trade = asyncio.create_task(foreman_enroll.trade(made["code"]))
        await asyncio.wait_for(spent.wait(), 20)
        revoke = asyncio.create_task(agent_tokens.revoke_box_connections(
            on.org, reason=agent_tokens.REVOKE_FLAG_OFF, first=foreman_enroll.end_codes_in))
        waited = await _waiting(on, "transactionid")
        go.set()
        traded, ids = await asyncio.wait_for(asyncio.gather(trade, revoke), 30)
    assert waited and traded is not None
    assert set(ids) == {traded.agent_connection_id, traded.runner_connection_id}
    assert _admin(on, "SELECT count(*) FROM agent_token t JOIN agent_connection c"
                      " ON c.id = t.connection_id WHERE c.credential = 'box'"
                      " AND (t.revoked_at IS NULL OR c.revoked_at IS NULL)")[0] == 0


@pytest.mark.parametrize("order", ["the end is first", "the trade waits for the end"])
async def test_a_trade_cannot_spend_a_code_that_the_person_just_ended(
        on, monkeypatch, order) -> None:
    """Review, P3-1. The transaction of the trade starts before the end of the
    code. Two real connections. Mutation: ``now()`` in ``_SPEND_SQL`` -> red."""
    made = await _make(on)
    real = foreman_enroll._exec
    started, spend, ended, commit = (asyncio.Event() for _ in range(4))

    async def held(session: Any, sql: str, **params: Any) -> Any:
        if sql is foreman_enroll._SPEND_SQL:
            await real(session, "SELECT now()")  # the transaction has its time
            started.set()
            await spend.wait()
        got = await real(session, sql, **params)
        if sql is foreman_enroll._END_SQL:
            ended.set()
            await commit.wait()
        return got

    monkeypatch.setattr(foreman_enroll, "_exec", held)
    async with tenant_engine_scope(on.app_dsn):
        trade = asyncio.create_task(foreman_enroll.trade(made["code"]))
        await asyncio.wait_for(started.wait(), 20)
        end = asyncio.create_task(foreman_enroll.end_code(on.org, MEMBER, made["id"]))
        await asyncio.wait_for(ended.wait(), 20)
        if order == "the end is first":
            commit.set()
            assert await asyncio.wait_for(end, 20) is True
            spend.set()
        else:
            spend.set()
            assert await _waiting(on, "transactionid")
            commit.set()
            assert await asyncio.wait_for(end, 20) is True
        assert await asyncio.wait_for(trade, 20) is None
    assert _rows(on) == (0, 0) and _row(on, made["id"]).used_at is None


async def test_the_trade_needs_one_database_connection(on, monkeypatch) -> None:
    """The edge has ONE connection (``DB_POOL_SIZE=1`` and no overflow). A
    second session in the trade would wait for the first one."""
    made = await _make(on)
    for name, value in (("db_pool_size", 1), ("db_max_overflow", 0), ("db_pool_timeout", 2)):
        monkeypatch.setattr(get_settings(), name, value)
    await _works(on, made["code"])


async def test_no_log_line_and_no_audit_row_holds_a_secret(on) -> None:
    with capture_logs() as logs:
        made = await _make(on)
        r = await _enroll(on, made["code"])
        await _enroll(on, made["code"])
    agent, runner, _ = r.json()["setup_code"].split(".")
    rows = _audit_rows(on)
    assert [(a.action, a.actor, a.target) for a in rows] == [
        (action, f"user:{MEMBER}", f"agent_enroll_code:{made['id']}")
        for action in (foreman_enroll.CREATE_ACTION, foreman_enroll.TRADE_ACTION)]
    row = _row(on, made["id"])
    assert rows[1].payload["agent_connection_id"] == str(row.agent_connection_id)
    assert rows[1].payload["runner_connection_id"] == str(row.runner_connection_id)
    told = json.dumps(logs, default=repr) + repr([tuple(a) for a in rows]) + repr(on.audits)
    assert "foreman_enroll.traded" in told and "foreman_enroll.trade_refused" in told
    for secret in (made["code"], agent, runner):
        assert secret not in told and agent_tokens.hash_token(secret) not in told


# ── The life of the rows ────────────────────────────────────────────────────


def _plant(world, org: str, member: str, age: str) -> str:
    return str(_admin(
        world, "INSERT INTO agent_enroll_code (organization_id, member_email, name, project_id,"
               " days, code_hash, created_at, expires_at) VALUES (CAST(:o AS uuid), :m, 'n',"
               " gen_random_uuid(), 1, :h, LEAST(now(), now() - CAST(:a AS interval)),"
               " now() - CAST(:a AS interval)) RETURNING id",
        o=org, m=member, a=age, h=agent_tokens.hash_token(uuid.uuid4().hex))[0])


async def test_the_daily_delete_takes_old_rows_of_its_organization_only(on) -> None:
    from datetime import date

    from acb_common.db import tenant_session
    from gateway.enroll_code_prune import prune_hook

    old, young = _plant(on, on.org, MEMBER, "8 days"), _plant(on, on.org, MEMBER, "6 days")
    other = _plant(on, on.org_b, B_MEMBER, "8 days")

    async def go() -> None:
        async with tenant_session(on.org) as db:
            await prune_hook(db, date(2027, 1, 1))
    await br._in_scope(on, go)
    assert _row(on, old) is None
    assert _row(on, young) is not None and _row(on, other) is not None


async def test_a_purge_deletes_the_rows_of_the_member_only(on) -> None:
    from acb_common.db import tenant_session

    [rows] = [r for r in members._PURGE_DELETES if r.key == "enroll_codes"]
    mine, theirs = _plant(on, on.org, MEMBER, "1 hour"), _plant(on, on.org, OTHER, "1 hour")
    elsewhere = _plant(on, on.org_b, MEMBER, "1 hour")

    async def go() -> None:
        async with tenant_session(on.org) as db:
            await db.execute(text(rows.delete_sql), {"email": MEMBER})
    await br._in_scope(on, go)
    assert _row(on, mine) is None
    assert _row(on, theirs) is not None and _row(on, elsewhere) is not None


def test_a_second_replay_of_the_migration_changes_nothing(on) -> None:
    [path] = [p for p in (_ROOT / "infra/postgres").glob("[0-9]*.sql")
              if "CREATE TABLE IF NOT EXISTS agent_enroll_code" in p.read_text("utf-8")]
    kept = _plant(on, on.org, MEMBER, "1 hour")

    def shape() -> list[Any]:
        out: list[Any] = []
        for sql in (
                "SELECT attname, atttypid::regtype::text, attnotnull, attnum FROM pg_attribute"
                " WHERE attrelid = 'agent_enroll_code'::regclass AND attnum > 0 ORDER BY attnum",
                "SELECT conname, pg_get_constraintdef(oid), oid FROM pg_constraint"
                " WHERE conrelid = 'agent_enroll_code'::regclass ORDER BY conname",
                "SELECT indexrelid, pg_get_indexdef(indexrelid) FROM pg_index"
                " WHERE indrelid = 'agent_enroll_code'::regclass ORDER BY 1",
                "SELECT oid, relrowsecurity, relacl::text FROM pg_class"
                " WHERE oid = 'agent_enroll_code'::regclass",
                "SELECT * FROM agent_enroll_code"):
            out.append([tuple(r) for r in _all(on, sql)])
        return out

    before = shape()
    with on.admin.begin() as conn:
        w._exec_sql_file(conn, path.read_text(encoding="utf-8"))
    assert shape() == before and _row(on, kept) is not None
    assert len(before[0]) == 12 and before[3][0][1] is False
