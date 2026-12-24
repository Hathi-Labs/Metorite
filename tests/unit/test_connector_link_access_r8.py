"""R8 — rule g: "Only these people" holds for a ``link`` row (WS-LNK LNK-3c).

Spec: ``project-docs/specs/integrations_console.md`` §3.8.7 rule g, §3.8.8
("Who may use it") and §3.9 (task 3985, "who may use a connection"), and §7.4
(LNK-3). Rule g uses the one rule of §3.9 and adds no access check of its own:

- the approval of a pairing writes the rule through
  ``routes/admin/integration_access.write_rule``, the one writer;
- each resolve narrows the access (``acb_auth.integration_access.narrow``): a
  member who fails the rule gets a deny of the exact permission
  ``integrations:use:mcp-<name>``. A later joiner is on no list;
- the shared session folds each member's access, and the fold keeps each
  deny (``EffectiveAccess.intersect``).

Every test runs on a phase-4-promoted catalog with two orgs, as the
NON-privileged app role (NOBYPASSRLS). A real pairing mints each credential
through the edge and the console routes of LNK-2. The program is the fake of
``test_connector_link_transport.py``, and it polls the real door. The run read
is the real ``mcp.servers_for_org``. The grant check is the real
``executor._integration_authorizer`` over the real resolver, and the chat path
is the real ``_tool_injection._inject_mcp_servers`` over the real link
transport. The Studio check is the real ``mcp_tools._may_use`` over
``UserContext.has_permission``.

Redis: ``LINK_R8_REDIS_URL`` names a real Redis 7, and then the link and the
health run on it. Without it, the fake of the hermetic half sits under the
REAL tenant wrapper. No test here skips for Redis.

What this proves, for one "Only these people" ``link`` row of org A:

- a member on the list gets the tool in the chat and in Studio;
- a member not on the list gets none, and nothing goes down the link;
- a LATER JOINER (added to org A after the rule, ``integrations:use:*``
  through the ``member`` role) gets none;
- a shared session with two listed members gets the tool. A shared session
  with one listed member and one refused member, or a later joiner, gets
  none (the fold);
- org B gets none of org A's row. Org B's own row of the same name, with no
  rule, reaches org B's member through org B's own connection.

Mutations (R7), measured on 2026-12-02:

| # | Mutation | Tests that fail |
|---|---|---|
| G1 | ``resolve_access`` skips ``_apply_rules`` | the not-listed, later-joiner, shared-session and other-org tests |
| G2 | ``EffectiveAccess.intersect`` drops the denies of the other side | the shared-session test |
| G3 | ``narrow`` passes a member who holds ``integrations:use:*`` | the not-listed, later-joiner, shared-session and other-org tests |

Run::

    export METORITE_SCRATCH_SLOT=<a free slot>
    eval "$(bash scripts/dev_db.sh --export)"
    LINK_R8_REDIS_URL=redis://127.0.0.1:16407/0 \\
        uv run pytest tests/unit/test_connector_link_access_r8.py -v -rs
"""
from __future__ import annotations

import asyncio
import contextlib
import json
import uuid
from collections.abc import AsyncIterator
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("agent_framework", reason="agent_framework not installed")

from sqlalchemy import text

from tests.unit.test_connector_link_transport import Program

# The fixtures below are used by name. The imports are load-bearing.
from tests.unit.test_connector_link_transport_r8 import (  # noqa: F401
    _poll_once,
    redis,
    run,
)
from tests.unit.test_connector_pairing_r8 import (  # noqa: F401
    ADMIN_A,
    ADMIN_B,
    _admin,
    _age,
    _approve,
    _name,
    _poll,
    _q,
    _start,
    lnk,
)
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_mcp_registry_r8 import (  # noqa: F401
    _assert_non_priv,
    ns,
)
from tests.unit.test_mcp_servers_org_scope import (  # noqa: F401
    graph_on_promoted,
    registry_on_promoted,
)

pytestmark = _DB_GATE

TAG = uuid.uuid4().hex[:8]
#: A service that no rule names: the positive control of a role grant.
OTHER = "integrations:use:mcp-unruled"


def _email(key: str) -> str:
    return f"{key}.{TAG}@lnk3c.test"


ALLOWED, ALLOWED_2, REFUSED = _email("allowed"), _email("allowed2"), _email("refused")
MEMBER_B = f"memberb.{TAG}@lnk3c-b.test"


def _seed_member(p: Any, org: str, email: str, role: str = "member") -> None:
    """One active member with a REAL system role of ``provision_org_roles``."""
    with p.admin_engine.begin() as c:
        rid = str(c.execute(text(
            "SELECT id FROM org_role WHERE organization_id = CAST(:o AS uuid) AND slug = :s"),
            {"o": org, "s": role}).scalar())
        uid = str(c.execute(text(
            "INSERT INTO app_user (email, display_name, role, status, organization_id) "
            "VALUES (:e, :e, 'employee', 'active', CAST(:o AS uuid)) RETURNING id"),
            {"e": email, "o": org}).scalar())
        c.execute(text(
            "INSERT INTO user_role (user_id, role_id, organization_id) "
            "VALUES (CAST(:u AS uuid), CAST(:r AS uuid), CAST(:o AS uuid))"),
            {"u": uid, "r": rid, "o": org})


@pytest.fixture(scope="module")
def people(promoted):  # noqa: F811 - a fixture
    """The real system roles of both orgs, three members of org A and one of
    org B. A later joiner is seeded inside its test, after the rule."""
    with promoted.admin_engine.begin() as c:
        for org in (promoted.org_a, promoted.org_b):
            c.execute(text("SELECT provision_org_roles(:o)"), {"o": org})
    for email in (ALLOWED, ALLOWED_2, REFUSED):
        _seed_member(promoted, promoted.org_a, email)
    _seed_member(promoted, promoted.org_b, MEMBER_B)
    yield promoted
    with promoted.admin_engine.begin() as c:
        c.execute(text("DELETE FROM chat_session WHERE user_id LIKE :t"), {"t": f"%.{TAG}@%"})
        c.execute(text("DELETE FROM app_user WHERE email LIKE :t"), {"t": f"%.{TAG}@%"})


@pytest.fixture
async def acc(run, people, monkeypatch) -> AsyncIterator[Any]:  # noqa: F811 - a fixture
    """``run`` of LNK-3b with the members, the cutover on, the access tables
    present, and an empty access cache."""
    import acb_auth.access as access_mod

    monkeypatch.setenv("IDENTITY_CUTOVER", "1")
    monkeypatch.delenv("ACCESS_LEGACY_FALLBACK", raising=False)
    monkeypatch.setattr(access_mod, "_tables_missing", False)
    access_mod.invalidate()
    try:
        yield run
    finally:
        access_mod.invalidate()


async def _pair(p: Any, org: str, name: str, *, access: dict[str, Any],
                admin: str = ADMIN_A) -> tuple[str, str]:
    """Start, approve with *access*, and poll once. ``(credential, connection id)``.
    The approver holds ``admin:access:manage``, so ``chosen`` is open to them."""
    started = await _start(domain="lnk2-a.example")
    res = await _approve(_admin(admin, org, "admin:access:manage"), started["user_code"], name,
                         access=access, confirm_other_domain=org != p.org_a)
    assert res.status_code == 200, res.text
    _age(p, started["device_code"])
    polled = await _poll(started["device_code"])
    assert polled.status_code == 200, polled.text
    body = polled.json()
    # The first poll of the door writes the health, so the run read keeps the row.
    assert (await _poll_once(body["credential"])).status_code == 200
    return body["credential"], body["connector_id"]


async def _only_these_people(p: Any, name: str, *people_: str) -> tuple[str, str]:
    return await _pair(p, p.org_a, name,
                       access={"mode": "chosen", "groups": [], "people": list(people_)})


def _rule(p: Any, org: str, name: str) -> Any:
    [row] = _q(p, "SELECT settings -> 'integration_access' -> :s AS r FROM organization "
                  "WHERE id = CAST(:o AS uuid)", o=org, s=f"mcp-{name}")
    return row["r"]


def _room(p: Any, actor: str, *others: str, org: str | None = None) -> str:
    """A shared chat session of *actor* and *others*."""
    org = org or p.org_a
    room = str(uuid.uuid4())
    with p.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO chat_session (id, user_id, agent_name, organization_id) "
            "VALUES (:s, :u, 'orchestrator', CAST(:o AS uuid))"),
            {"s": room, "u": actor, "o": org})
        for subject in (actor, *others):
            c.execute(text(
                "INSERT INTO chat_session_participant (session_id, subject, role, "
                "organization_id) VALUES (:s, :u, 'member', CAST(:o AS uuid))"),
                {"s": room, "u": subject, "o": org})
    return room


@contextlib.contextmanager
def _bound(org: str, member: str):
    """The org and the VERIFIED member of a run, as the stream route binds
    them. Neither comes from a request field."""
    from acb_common import run_context_scope
    from acb_common._log import bind_run_context
    from acb_common.db import bind_tenant, release_tenant

    token = bind_tenant(org)
    try:
        with run_context_scope():
            bind_run_context(user=member, member_verified=True)
            yield
    finally:
        release_tenant(token)


async def _authorizer(org: str, member: str, thread: str | None = None) -> Any:
    """The real grant check of the run (``executor._integration_authorizer``)."""
    import acb_auth.access as access_mod
    from orchestrator import executor

    access_mod.invalidate()
    with _bound(org, member):
        return await executor._integration_authorizer({}, thread, session_user=member)


async def _resolve(org: str, member: str) -> Any:
    import acb_auth.access as access_mod

    access_mod.invalidate()
    with _bound(org, member):
        return await access_mod.resolve_access(member, use_cache=False)


async def _studio_may_use(org: str, member: str, name: str) -> bool:
    """The Studio check (``mcp_tools._may_use``) over the member's resolved access."""
    from acb_auth import UserContext, UserRole
    from gateway.connections.mcp_tools import _may_use

    user = UserContext(email=member, role=UserRole.EMPLOYEE,
                       access=await _resolve(org, member), organization_id=org)
    return _may_use(user.has_permission, name)


async def _chat_tools(org: str, member: str, *, thread: str | None = None) -> list[Any]:
    """The MCP tools that the real injection gives the member's chat run."""
    from orchestrator import _maf_mcp
    from orchestrator import _tool_injection as ti

    from tests.unit._maf_mcp_fakes import native_agent

    authz = await _authorizer(org, member, thread)
    assert authz is not None, "the run has a member, so the grant check is never None"
    agent, opened = native_agent(), []
    try:
        with _bound(org, member):
            async with asyncio.timeout(30):  # a hang guard only
                # LNK-OPEN-k: the attach of a link row marks the chat
                # session, so the run names the session that it binds later.
                await ti._inject_mcp_servers(agent, "probe", organization_id=org,
                                             is_authorized=authz, opened=opened,
                                             member_present=True,
                                             session_ctx={"session_id": thread or "lnk3c-r8-chat"})
        return list(getattr(agent, "mcp_tools", None) or [])
    finally:
        await _maf_mcp.close_mcp_tools(opened)


def _link_names(tools: list[Any]) -> list[str]:
    from orchestrator import _maf_mcp

    return [t.name for t in tools if _maf_mcp.server_is_link(t)]


# ── The role ────────────────────────────────────────────────────────────────


async def test_the_suite_runs_as_the_app_role_with_no_bypass(acc, app_engine) -> None:  # noqa: F811
    _assert_non_priv(app_engine)


# ── Rule g ──────────────────────────────────────────────────────────────────


async def test_the_approval_writes_the_rule_of_section_3_9(acc) -> None:
    name = _name("rule")
    await _only_these_people(acc, name, ALLOWED, ALLOWED_2)
    rule = _rule(acc, acc.org_a, name)
    assert sorted(rule["subjects"]) == sorted([ALLOWED, ALLOWED_2])
    assert _rule(acc, acc.org_b, name) is None


async def test_a_listed_member_gets_the_link_tool_in_the_chat_and_in_studio(acc) -> None:
    name = _name("ok")
    credential, _ = await _only_these_people(acc, name, ALLOWED, ALLOWED_2)
    async with Program(cred=credential).running() as program:
        tools = await _chat_tools(acc.org_a, ALLOWED)
    assert _link_names(tools) == [name]
    assert "tools/list" in [json.loads(i["body"]).get("method") for i in program.seen]
    assert await _studio_may_use(acc.org_a, ALLOWED, name) is True


async def test_a_member_not_on_the_list_gets_none(acc) -> None:
    name = _name("no")
    credential, _ = await _only_these_people(acc, name, ALLOWED, ALLOWED_2)
    access = await _resolve(acc.org_a, REFUSED)
    assert access.is_active and access.has(OTHER), "the positive control: the role grants"
    assert not access.has(f"integrations:use:mcp-{name}")
    async with Program(cred=credential).running() as program:
        tools = await _chat_tools(acc.org_a, REFUSED)
    assert _link_names(tools) == []
    assert program.seen == [], "a refused member's run sent a request down the link"
    assert await _studio_may_use(acc.org_a, REFUSED, name) is False


async def test_a_later_joiner_gets_none(acc) -> None:
    """The member joins org A after the rule, and the ``member`` role gives
    ``integrations:use:*``. The rule still refuses the row (§3.9.2 rule 5)."""
    name = _name("late")
    credential, _ = await _only_these_people(acc, name, ALLOWED, ALLOWED_2)
    late = _email(f"late{uuid.uuid4().hex[:6]}")
    _seed_member(acc, acc.org_a, late)
    access = await _resolve(acc.org_a, late)
    assert access.is_active and access.has(OTHER), "the role gives integrations:use:*"
    assert not access.has(f"integrations:use:mcp-{name}")
    async with Program(cred=credential).running() as program:
        tools = await _chat_tools(acc.org_a, late)
    assert _link_names(tools) == []
    assert program.seen == []
    assert await _studio_may_use(acc.org_a, late, name) is False


async def test_the_shared_session_gets_the_intersection(acc) -> None:
    name = _name("room")
    credential, _ = await _only_these_people(acc, name, ALLOWED, ALLOWED_2)
    late = _email(f"late{uuid.uuid4().hex[:6]}")
    _seed_member(acc, acc.org_a, late)
    both_listed = _room(acc, ALLOWED, ALLOWED_2)
    with_refused = _room(acc, ALLOWED, REFUSED)
    with_late = _room(acc, ALLOWED, late)
    async with Program(cred=credential).running():
        assert _link_names(await _chat_tools(acc.org_a, ALLOWED, thread=both_listed)) == [name]
        assert _link_names(await _chat_tools(acc.org_a, ALLOWED, thread=with_refused)) == []
        assert _link_names(await _chat_tools(acc.org_a, ALLOWED, thread=with_late)) == []
    authz = await _authorizer(acc.org_a, ALLOWED, with_refused)
    assert authz(f"mcp-{name}") is False and authz("mcp-unruled") is True


async def test_another_org_gets_none_of_the_row(acc) -> None:
    """Org B never sees org A's row. Org B's own row of the same name, with no
    rule, reaches org B's member through org B's own connection."""
    from gateway.connections import mcp

    name = _name("org")
    credential_a, _ = await _only_these_people(acc, name, ALLOWED, ALLOWED_2)
    async with Program(cred=credential_a).running() as program_a:
        assert _link_names(await _chat_tools(acc.org_b, MEMBER_B)) == []
    assert program_a.seen == []
    assert name not in [s.name for s in await mcp.servers_for_org(acc.org_b)]
    credential_b, connection_b = await _pair(
        acc, acc.org_b, name, admin=ADMIN_B,
        access={"mode": "everyone", "groups": [], "people": []})
    async with Program(cred=credential_b).running(), Program(cred=credential_a).running() \
            as program_a:
        tools = await _chat_tools(acc.org_b, MEMBER_B)
        # Org A's refused member still gets none of org A's row.
        assert _link_names(await _chat_tools(acc.org_a, REFUSED)) == []
    assert _link_names(tools) == [name]
    from gateway.connections import link_transport

    [tool] = [t for t in tools if t.name == name]
    assert link_transport.describe(tool._httpx_client) == (acc.org_b, connection_b)
    assert program_a.seen == [], "org B's run or a refused member reached org A's program"
