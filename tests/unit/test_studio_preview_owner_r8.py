"""WS-STU I9c-1 and I9c-2 — the owner's preview counts the org MCP row, on a real database (R8).

Spec: ``project-docs/specs/ai_studio_rows/I9c.md`` (decisions D1 to D8 and
"Done when"). Code: ``gateway/package_host/resolve.py`` (``need_reason`` and
the one builder ``preview_owner_names``) and
``gateway/routes/studio/invoke.py`` (``_needs_connection``, ``_check``,
``_held_live_read``, ``_live_unmet`` and ``_run_live``). The hermetic twin is
``tests/unit/test_studio_preview_owner.py``.

The real door, the real package routes, the real MCP registry and the real
connection store run on a phase-4 promoted scratch database, as the
non-privileged app role, so FORCE RLS binds each statement. It reuses the
world of ``test_studio_connections_whose_r8.py``: org A has Owen (the owner),
Ada (an admin) and Mel (a member). Org B has Zed. Both flags are on:
``STUDIO_CONNECTION_GATE_ORGS`` and ``STUDIO_LIVE_PREVIEW_ORGS``. The MCP
client is a counting fake, so no test makes a network call. The cache is a
fake raw Redis under the REAL ``TenantRedis`` wrapper.

**Acceptance (I9c-1).**

a. The owner with the grant previews a class A tool of the draft, with a
   proven connected ``mcp:<s>`` org row. The answer is 200 with
   ``live_from``, and the counting client sees one ``tools/call``.
b. Each refused case answers 409 ``needs_connection`` (or 404 for a member
   who cannot read the draft), and nothing reaches ``tools/list`` or
   ``tools/call``.
c. The install paths do not change: the sidebar of the owner, a ``run_as``
   run, a workflow publish and a skill load.

**Acceptance (I9c-2, D9).** The read ``GET /studio/packages/{id}/connections``
and the ask ``POST .../connections/ask`` of ``routes/studio/connections.py``.

d. The owner with the grant reads ``met`` True and ``reason`` ``ok`` on the
   line of a proven connected ``mcp:<s>`` org row. An ask of that line
   answers 409 ``already_met``. Each negative line reads as before: another
   member gets 404, the owner with no grant and the flag off read
   ``org_approval``, a keyless row, a ``needs_reconnect`` row and a row of
   org B read ``missing``, a ``zoho`` org need reads ``org_approval``, an
   ``as: member`` mcp need reads ``missing``, and a need with more scopes
   reads ``reconnect``. D10: an owner who also holds
   ``integrations:manage`` reads an unmet owner line with ``can_connect``
   False, so the IDE draws the ask line (I8f is parked).

**The mutations (R7), each ran by hand on 2026-12-06.** The build report
names the red tests of each.

* N1. ``_needs_connection``: drop ``install is None``.
  ``test_r8_another_member_with_an_install_gets_org_approval`` goes red.
* N2. ``preview_owner_names``: drop the grant test.
  ``test_r8_the_owner_without_the_grant_gets_org_approval`` goes red.
* N3. ``preview_owner_names``: drop the flag test.
  ``test_r8_with_the_flag_off_the_answer_is_org_approval`` goes red.
* N4. ``need_reason``: drop the ``mcp:`` prefix test, with the prefix test
  of the builder. ``test_r8_a_zoho_org_need_gives_org_approval`` goes red.
* N5. ``need_reason``: drop the ``org_approved is False`` test. The
  hermetic ``test_an_install_keeps_the_pin_rule`` goes red. Here the door
  passes the pins only with an install, and then builds no set.
* N6. ``_needs_connection``: drop the ``preview`` test.
  ``test_r8_a_direct_run_of_the_draft_gives_org_approval`` goes red.

**The mutations of I9c-2 (R7), each ran by hand on 2026-12-06.**

* C1. ``connections._need_reason``: drop ``preview_owner=owner``.
  ``test_r8_i9c2_the_owner_with_the_grant_reads_a_met_line`` and
  ``test_r8_i9c2_an_ask_of_the_met_line_answers_already_met`` go red.
* C1b. ``package_connections``: drop ``owner`` from the call of
  ``connection_rows``. ``test_r8_i9c2_the_owner_with_the_grant_reads_a_met_line``
  goes red, and so do the keyless, reconnect, org B, zoho and scope lines.
* C2. ``preview_owner_names``: drop the grant test.
  ``test_r8_i9c2_the_owner_without_the_grant_reads_org_approval`` and
  ``test_r8_i9c2_an_ask_of_the_met_line_answers_already_met`` go red.
* C3. ``_owner_line_connect``: drop the owner-set guard (D10).
  ``test_r8_i9c2_an_owner_admin_with_no_row_gets_no_connect`` goes red.

Run (one R8 suite at a time on the shared scratch database)::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_studio_preview_owner_r8.py -v -rs -p no:randomly

Without the database every test here SKIPS, and the run reads green. A skip
is not a pass.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_auth import UserContext, UserRole, build_access
from acb_common import get_settings
from acb_common.db import bind_tenant, release_tenant, tenant_session
from acb_common.tenant_redis import TenantRedis
from fastapi import HTTPException
from gateway.routes.studio import invoke
from sqlalchemy import text

from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    promoted,
)
from tests.unit.test_studio_connections_whose_r8 import (
    _approve_account,
    _connect,
    _run,
    _sidebar,
)
from tests.unit.test_studio_connections_whose_r8 import (  # noqa: F401
    world as _whose_world,
)
from tests.unit.test_studio_mcp_tools import RawRedis
from tests.unit.test_studio_package_approval_routes_r8 import (  # noqa: F401
    MEL,
    OWEN,
    TAG,
    ZED,
    _ask,
    _decide,
    _install_org,
)
from tests.unit.test_studio_package_approval_routes_r8 import (
    _call as _pkg_call,
)
from tests.unit.test_studio_package_approval_routes_r8 import (  # noqa: F401
    world as _base_world,
)

pytestmark = _DB_GATE

_COUNTER = iter(range(10_000))
_FIELDS = [{"key": "site", "type": "text"}]
#: The publisher grants, with each MCP server, so the publish check finds the
#: class of the MCP action in the catalog of the publisher.
_PUBLISHER = ("feature:studio", "studio:publish", "integrations:use:*")


def _tools(_url: str) -> list[dict[str, Any]]:
    return [{"name": "get_issue", "annotations": {"readOnlyHint": True}}]


def _grant(server: str) -> str:
    return f"integrations:use:mcp-{server}"


def _manifest(mid: str, connections: list[Any], server: str) -> dict[str, Any]:
    return {
        "studio": 1, "id": mid, "name": "Issue reader", "purpose": "Read one issue.",
        "connections": connections,
        "objects": [{"name": "visit", "fields": _FIELDS}],
        "actions": [{"id": "find", "uses": "object:visit.list"},
                    {"id": "peek", "uses": f"mcp:{server}.get_issue"}],
    }


class _Req:
    """The parts of a request that the door reads."""

    def __init__(self, preview: bool) -> None:
        self.method, self.headers = "POST", {}
        self.url = SimpleNamespace(path="/studio/apps/x/actions/peek")
        self.query_params: dict[str, str] = {"preview": "1"} if preview else {}

    async def stream(self) -> Any:
        yield b""


async def _door(org: str, email: str, pid: str, *, grants: tuple[str, ...],
                preview: bool = True, action: str = "peek") -> tuple[int, Any]:
    user = UserContext(email=email, role=UserRole.EMPLOYEE,
                       access=build_access(["feature:studio", *grants]), organization_id=org)
    token = bind_tenant(org)
    try:
        return 200, await invoke.invoke_action(pid, action, request=_Req(preview),  # type: ignore[arg-type]
                                              user=user)
    except HTTPException as exc:
        return exc.status_code, exc.detail
    finally:
        release_tenant(token)


async def _draft(org: str, who: str, connections: list[Any], server: str) -> str:
    """A draft of *who* with no version: the owner's own draft."""
    mid = f"i9c{TAG}-app{next(_COUNTER)}"
    made = await _pkg_call("create_package", org, who, _PUBLISHER,
                           payload=_manifest(mid, connections, server))
    assert made[0] == 200, made
    return str(made[1]["package"]["id"])


async def _installed(org: str, who: str, connections: list[Any], server: str) -> str:
    """A package of *who* with an approved version 1 and an ORG install."""
    pid = await _draft(org, who, connections, server)
    published = await _pkg_call("publish", org, who, _PUBLISHER, package_id=pid, payload={})
    assert published[0] == 200, published
    assert (await _ask(org, pid, 1, who))[0] == 202
    assert (await _decide("approve", org, pid, 1))[0] == 200
    assert (await _install_org(org, pid))[0] == 201
    return pid


@pytest.fixture
def live(_whose_world, monkeypatch):  # noqa: F811
    """The world of I9a with the live preview on, the real MCP registry, a
    counting MCP client and a fake raw Redis. ``server(org)`` saves a server
    with a header (a proven row), approves its tools and warms its list. The
    counts start empty after the warm."""
    import acb_llm.key_store as key_store
    from acb_graph import db as graph_db
    from gateway import outbound_guard
    from gateway.connections import mcp_tools
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import NullPool

    from tests.unit.test_mcp_servers_org_scope import R8_MASTER_KEY

    w = _whose_world
    dsn = w.p.app_url.render_as_string(hide_password=False)
    settings = get_settings()
    monkeypatch.setattr(settings, "studio_live_preview_orgs", "*")
    monkeypatch.setattr(settings, "acb_master_key", R8_MASTER_KEY, raising=False)
    monkeypatch.setattr(settings, "database_url", dsn, raising=False)
    monkeypatch.setattr(key_store, "_store", None)
    eng = create_engine(dsn, future=True, poolclass=NullPool)
    factory = sessionmaker(bind=eng, expire_on_commit=False, future=True)
    monkeypatch.setattr(graph_db, "_session_factory", lambda: factory)
    monkeypatch.setattr(outbound_guard, "_resolve", lambda _h, _p: ["93.184.216.34"])
    monkeypatch.setattr(outbound_guard, "_is_local_address", lambda _a: False)

    async def _no_client(*_a: Any, **_k: Any) -> Any:
        raise AssertionError("a real MCP client was built")

    monkeypatch.setattr(outbound_guard, "mcp_client", _no_client)
    raw = RawRedis()
    w.lists, w.calls, w.extra = [], [], []
    monkeypatch.setattr(mcp_tools, "_redis", lambda: TenantRedis(raw))
    monkeypatch.setattr(mcp_tools, "_now", lambda: raw.now)
    mcp_tools._LIVE_IN_FLIGHT.clear()

    async def _lister(server: Any) -> list[dict[str, Any]]:
        w.lists.append(server.url)
        return _tools(server.url)

    async def _caller(server: Any, tool: str, args: dict[str, Any]) -> dict[str, Any]:
        w.calls.append((server.url, tool))
        return {"content": [{"type": "text", "text": f"from {server.url}"}], "isError": False}

    monkeypatch.setattr(mcp_tools, "_sdk_list", _lister)
    monkeypatch.setattr(mcp_tools, "_sdk_call", _caller)

    async def server(org: str, *, headers: dict[str, str] | None = None) -> str:
        from gateway.connections import mcp
        from gateway.studio import mcp_actions, mcp_approvals

        name = f"pv-{TAG}-{next(_COUNTER)}"
        url = f"https://{name}.example.com/mcp"
        await mcp.save(org, name=name, url=url,
                       headers={"Authorization": f"Bearer {name}"} if headers is None
                       else headers, connected_by="r8-seed", always_confirm=False)
        async with tenant_session(org) as db:
            for t in _tools(url):
                await mcp_approvals.upsert(db, server=name, tool=t["name"],
                                           text_hash=mcp_actions.tool_text_hash_v2(t),
                                           member="r8-seed@example.test")
        if headers is None:
            assert (await mcp_tools.refresh(org, name, may_use=lambda _p: True)).ok is True
        w.lists.clear()
        w.calls.clear()
        return name

    w.server = server
    try:
        yield w
    finally:
        mcp_tools._LIVE_IN_FLIGHT.clear()
        with w.p.admin_engine.begin() as c:
            c.execute(text("DELETE FROM studio_mcp_tool_approvals WHERE server LIKE :s"),
                      {"s": f"pv-{TAG}-%"})
            for rid in w.extra:
                c.execute(text("DELETE FROM integration_connections WHERE id = CAST(:i AS uuid)"),
                          {"i": rid})
        eng.dispose()


def _nothing_sent(w: Any) -> None:
    assert w.lists == [] and w.calls == []


def _refused(got: tuple[int, Any], reason: str, provider: str, whose: str = "org") -> None:
    status, detail = got
    assert status == 409, got
    assert detail["code"] == invoke.NEEDS_CONNECTION, got
    assert (detail["provider"], detail["as"], detail["reason"]) == (provider, whose, reason), got


# ── a. The owner with the grant reads the org row ─────────────────────────


def test_r8_the_owner_with_the_grant_reads_live(live) -> None:
    async def go() -> tuple[str, tuple[int, Any]]:
        s = await live.server(live.a)
        pid = await _draft(live.a, OWEN, [f"mcp:{s}"], s)
        return s, await _door(live.a, OWEN, pid, grants=(_grant(s),))

    s, (status, body) = _run(live, go)
    assert status == 200, body
    assert body["live_from"]["server"] == s
    assert live.calls == [(f"https://{s}.example.com/mcp", "get_issue")]
    assert live.lists == []


# ── b. Each other case is refused, and nothing is sent ───────────────────


def test_r8_another_member_with_the_grant_and_no_install_gets_404(live) -> None:
    async def go() -> tuple[int, Any]:
        s = await live.server(live.a)
        pid = await _draft(live.a, OWEN, [f"mcp:{s}"], s)
        return await _door(live.a, MEL, pid, grants=(_grant(s),))

    assert _run(live, go)[0] == 404
    _nothing_sent(live)


def test_r8_another_member_with_an_install_gets_org_approval(live) -> None:
    """Mel sees the approved org install and holds the grant, with no
    account approval: ``org_approval``. With the version back in
    ``pending``, the install gives no pin at all (``org_approved`` False),
    and the answer is still ``org_approval``: an install never builds the
    set (N1)."""
    async def go() -> tuple[str, tuple[int, Any], tuple[int, Any]]:
        s = await live.server(live.a)
        pid = await _installed(live.a, OWEN, [f"mcp:{s}"], s)
        live.lists.clear()
        live.calls.clear()
        approved = await _door(live.a, MEL, pid, grants=(_grant(s),))
        with live.p.admin_engine.begin() as c:
            c.execute(text("UPDATE app_versions SET review_status = 'pending' "
                           "WHERE app_id = CAST(:p AS uuid)"), {"p": pid})
        return s, approved, await _door(live.a, MEL, pid, grants=(_grant(s),))

    s, approved, pending = _run(live, go)
    _refused(approved, "org_approval", f"mcp:{s}")
    _refused(pending, "org_approval", f"mcp:{s}")
    _nothing_sent(live)


def test_r8_the_owner_without_the_grant_gets_org_approval(live) -> None:
    async def go() -> tuple[str, tuple[int, Any]]:
        s = await live.server(live.a)
        pid = await _draft(live.a, OWEN, [f"mcp:{s}"], s)
        return s, await _door(live.a, OWEN, pid, grants=())

    s, got = _run(live, go)
    _refused(got, "org_approval", f"mcp:{s}")
    assert got[1]["message"] == invoke.ORG_APPROVAL_TEXT
    _nothing_sent(live)


def test_r8_a_keyless_unproven_row_gives_missing(live) -> None:
    async def go() -> tuple[str, tuple[int, Any]]:
        s = await live.server(live.a, headers={})
        pid = await _draft(live.a, OWEN, [f"mcp:{s}"], s)
        return s, await _door(live.a, OWEN, pid, grants=(_grant(s),))

    s, got = _run(live, go)
    _refused(got, "missing", f"mcp:{s}")
    _nothing_sent(live)


def test_r8_a_row_that_needs_a_reconnect_gives_missing(live) -> None:
    async def go() -> tuple[str, tuple[int, Any]]:
        s = await live.server(live.a)
        with live.p.admin_engine.begin() as c:
            c.execute(text("UPDATE integration_connections SET status = 'needs_reconnect' "
                           "WHERE organization_id = CAST(:o AS uuid) AND provider = :p"),
                      {"o": live.a, "p": f"mcp:{s}"})
        pid = await _draft(live.a, OWEN, [f"mcp:{s}"], s)
        return s, await _door(live.a, OWEN, pid, grants=(_grant(s),))

    s, got = _run(live, go)
    _refused(got, "missing", f"mcp:{s}")
    _nothing_sent(live)


def test_r8_a_row_of_org_b_gives_missing_in_org_a(live) -> None:
    async def go() -> tuple[str, tuple[int, Any]]:
        s = await live.server(live.b)
        pid = await _draft(live.a, OWEN, [f"mcp:{s}"], s)
        return s, await _door(live.a, OWEN, pid, grants=(_grant(s),))

    s, got = _run(live, go)
    _refused(got, "missing", f"mcp:{s}")
    _nothing_sent(live)


def test_r8_with_the_flag_off_the_answer_is_org_approval(live, monkeypatch) -> None:
    async def go() -> tuple[str, tuple[int, Any]]:
        s = await live.server(live.a)
        pid = await _draft(live.a, OWEN, [f"mcp:{s}"], s)
        monkeypatch.setattr(get_settings(), "studio_live_preview_orgs", live.b)
        return s, await _door(live.a, OWEN, pid, grants=(_grant(s),))

    s, got = _run(live, go)
    _refused(got, "org_approval", f"mcp:{s}")
    _nothing_sent(live)


def test_r8_a_direct_run_gives_org_approval_and_a_draft_never_runs(live) -> None:
    """STU-RUN-2 (task 6019): the preview is the one call that runs the draft. A
    direct run of the draft is refused, and one of the published version still
    needs the approval of an admin."""
    async def go() -> tuple[str, tuple[int, Any], tuple[int, Any]]:
        s = await live.server(live.a)
        pid = await _draft(live.a, OWEN, [f"mcp:{s}"], s)
        draft = await _door(live.a, OWEN, pid, grants=(_grant(s),), preview=False)
        published = await _pkg_call("publish", live.a, OWEN, _PUBLISHER, package_id=pid, payload={})
        assert published[0] == 200, published
        return s, draft, await _door(live.a, OWEN, pid, grants=(_grant(s),), preview=False)

    s, draft, got = _run(live, go)
    assert (draft[0], draft[1]["code"]) == (409, invoke.NOT_PUBLISHED), draft
    _refused(got, "org_approval", f"mcp:{s}")
    _nothing_sent(live)


def test_r8_a_zoho_org_need_gives_org_approval(live) -> None:
    async def go() -> tuple[str, tuple[int, Any]]:
        s = await live.server(live.a)
        with live.p.admin_engine.begin() as c:
            live.extra.append(str(c.execute(text(
                "INSERT INTO integration_connections (organization_id, provider, owning_app, "
                "scope_kind, status) VALUES (CAST(:o AS uuid), 'zoho', 'integrations', 'org', "
                "'connected') RETURNING id"), {"o": live.a}).scalar_one()))
        pid = await _draft(live.a, OWEN, [f"mcp:{s}", "zoho"], s)
        return s, await _door(live.a, OWEN, pid,
                              grants=(_grant(s), "integrations:use:*"))

    _s, got = _run(live, go)
    _refused(got, "org_approval", "zoho")
    _nothing_sent(live)


def test_r8_an_mcp_need_as_member_stays_unmet(live) -> None:
    """D5: the owner holds a member row of ``mcp:<s>``, so the door's first
    check meets the ``member`` need. The live rule still refuses it."""
    async def go() -> tuple[str, tuple[int, Any]]:
        s = await live.server(live.a)
        _connect(live, live.a, member=OWEN, provider=f"mcp:{s}")
        pid = await _draft(live.a, OWEN, [{"name": f"mcp:{s}", "as": "member"}], s)
        return s, await _door(live.a, OWEN, pid, grants=(_grant(s),))

    s, got = _run(live, go)
    _refused(got, "missing", f"mcp:{s}", whose="member")
    _nothing_sent(live)


def test_r8_a_need_with_more_scopes_than_the_row_gives_reconnect(live) -> None:
    async def go() -> tuple[str, tuple[int, Any]]:
        s = await live.server(live.a)
        need = [{"name": f"mcp:{s}", "as": "org", "scopes": ["admin"]}]
        pid = await _draft(live.a, OWEN, need, s)
        return s, await _door(live.a, OWEN, pid, grants=(_grant(s),))

    s, got = _run(live, go)
    _refused(got, "reconnect", f"mcp:{s}")
    _nothing_sent(live)


# ── c. The install paths do not change (D8) ───────────────────────────────


def test_r8_the_sidebar_keeps_needs_setup_for_the_owner(live) -> None:
    async def go() -> bool:
        s = await live.server(live.a)
        await _installed(live.a, OWEN, [f"mcp:{s}"], s)
        return await _sidebar(live.a, OWEN)

    assert _run(live, go) is True


def test_r8_a_run_as_run_is_unchanged(live) -> None:
    """The ``run_as`` run of the owner's org install, with no account
    approval, still refuses the org need. Then an approval opens it."""
    from gateway.routes.studio import packages

    class _Body:
        def __init__(self, raw: bytes) -> None:
            self._raw = raw

        async def stream(self) -> Any:
            yield self._raw

    # A run reads the access of its member from the database: one override
    # row gives Owen ``feature:studio`` in org A, as the B6a suite does.
    with live.p.admin_engine.begin() as c:
        override = str(c.execute(text(
            "INSERT INTO user_permission_override (user_id, permission, effect, reason, "
            "set_by, organization_id) SELECT id, 'feature:studio', 'allow', 'I9c R8', 'seed', "
            "organization_id FROM app_user WHERE email = :e AND organization_id = "
            "CAST(:o AS uuid) RETURNING user_id"), {"e": OWEN, "o": live.a}).scalar_one())

    async def go() -> tuple[dict[str, Any], dict[str, Any]]:
        s = await live.server(live.a)
        pid = await _installed(live.a, OWEN, [f"mcp:{s}"], s)
        user = UserContext(email=OWEN, role=UserRole.EMPLOYEE,
                           access=build_access(list(_PUBLISHER)), organization_id=live.a)
        token = bind_tenant(live.a)
        try:
            await packages.set_install_run_as(
                package_id=pid, user=user,
                request=_Body(b'{"scope": "org", "run_as": "' + OWEN.encode() + b'"}'))
        finally:
            release_tenant(token)
        with live.p.admin_engine.connect() as c:
            iid = str(c.execute(text(
                "SELECT id FROM package_install WHERE app_id = CAST(:p AS uuid) "
                "AND scope_kind = 'org'"), {"p": pid}).scalar_one())
        first = await invoke.run_as_read(organization_id=live.a, install_id=iid,
                                         action="find", body={}, run_id="i9c-run-1")
        assert (await _approve_account(live, live.a, pid, 1, provider=f"mcp:{s}"))[0] == 200
        second = await invoke.run_as_read(organization_id=live.a, install_id=iid,
                                          action="find", body={}, run_id="i9c-run-2")
        return first, second

    try:
        first, second = _run(live, go)
    finally:
        with live.p.admin_engine.begin() as c:
            c.execute(text("DELETE FROM user_permission_override WHERE user_id = "
                           "CAST(:i AS uuid) AND reason = 'I9c R8'"), {"i": override})
    assert first["code"] == invoke.NEEDS_CONNECTION, first
    assert second["outcome"] == "ran", second
    _nothing_sent(live)


def test_r8_a_workflow_publish_and_a_skill_load_still_refuse(live) -> None:
    """The trigger rule of a workflow publish and the skill gate read the
    same org row for the owner, with both flags on. Each still refuses."""
    from gateway.routes.workflows import publish
    from orchestrator import _tool_injection

    async def go() -> tuple[Any, list[Any], str]:
        s = await live.server(live.a)
        cfg = {"connections": [f"mcp:{s}"]}
        async with tenant_session(live.a) as db:
            trigger = await publish._first_unmet_trigger(db, [("t1", cfg)], OWEN, active=True)
        skill = SimpleNamespace(id="skill-1")
        version = SimpleNamespace(body=cfg, version=1)
        async with tenant_session(live.a) as db:
            kept = await _tool_injection._connection_gated(db, live.a, OWEN, [(skill, version)])
        return trigger, kept, s

    trigger, kept, s = _run(live, go)
    assert trigger == ("t1", "org_approval", f"mcp:{s}")
    assert kept == []
    _nothing_sent(live)


# ── d. I9c-2: the read and the ask of connections.py ──────────────────────


class _AskBody:
    """The body stream that the ask reads."""

    def __init__(self, name: str) -> None:
        self._raw = ('{"name": "' + name + '"}').encode("utf-8")

    async def stream(self) -> Any:
        yield self._raw


def _route_user(org: str, email: str, grants: tuple[str, ...]) -> UserContext:
    return UserContext(email=email, role=UserRole.EMPLOYEE,
                       access=build_access(["feature:studio", *grants]), organization_id=org)


async def _bound(org: str, fn: Any) -> tuple[int, Any]:
    token = bind_tenant(org)
    try:
        return 200, await fn()
    except HTTPException as exc:
        return exc.status_code, exc.detail
    finally:
        release_tenant(token)


async def _line(org: str, email: str, pid: str, *, grants: tuple[str, ...]) -> tuple[int, Any]:
    from gateway.routes.studio import connections

    return await _bound(org, lambda: connections.package_connections(
        package_id=pid, user=_route_user(org, email, grants)))


async def _ask_line(org: str, email: str, pid: str, name: str, *,
                    grants: tuple[str, ...]) -> tuple[int, Any]:
    from gateway.routes.studio import connections

    return await _bound(org, lambda: connections.ask_admin(
        package_id=pid, request=_AskBody(name),  # type: ignore[arg-type]
        user=_route_user(org, email, grants)))


def _one(got: tuple[int, Any], name: str) -> dict[str, Any]:
    status, body = got
    assert status == 200, got
    return next(r for r in body["connections"] if r["name"] == name)


def _reads(got: tuple[int, Any], name: str, met: bool, reason: str) -> None:
    row = _one(got, name)
    assert (row["met"], row["reason"]) == (met, reason), row


def test_r8_i9c2_the_owner_with_the_grant_reads_a_met_line(live) -> None:
    async def go() -> tuple[str, tuple[int, Any]]:
        s = await live.server(live.a)
        pid = await _draft(live.a, OWEN, [f"mcp:{s}"], s)
        return s, await _line(live.a, OWEN, pid, grants=(_grant(s),))

    s, got = _run(live, go)
    row = _one(got, f"mcp:{s}")
    assert (row["met"], row["reason"], row["asked"]) == (True, "ok", False), row
    _nothing_sent(live)


def test_r8_i9c2_an_ask_of_the_met_line_answers_already_met(live) -> None:
    """The ask of the met line refuses, and stores no ask. With no grant the
    same ask passes the check of ``already_met`` (the I9b-1 line)."""
    from gateway.routes.studio import connections

    async def go() -> tuple[str, tuple[int, Any], tuple[int, Any]]:
        s = await live.server(live.a)
        pid = await _draft(live.a, OWEN, [f"mcp:{s}"], s)
        met = await _ask_line(live.a, OWEN, pid, f"mcp:{s}", grants=(_grant(s),))
        unmet = await _ask_line(live.a, OWEN, pid, f"mcp:{s}", grants=())
        return s, met, unmet

    s, met, unmet = _run(live, go)
    assert met[0] == 409 and met[1]["code"] == connections.ALREADY_MET, met
    assert unmet == (200, {"asked": True, "new": True}), unmet
    with live.p.admin_engine.begin() as c:
        c.execute(text("DELETE FROM integration_attention WHERE provider = :p"),
                  {"p": f"mcp:{s}"})
    _nothing_sent(live)


def test_r8_i9c2_another_member_with_the_grant_gets_404(live) -> None:
    async def go() -> tuple[tuple[int, Any], tuple[int, Any]]:
        s = await live.server(live.a)
        pid = await _draft(live.a, OWEN, [f"mcp:{s}"], s)
        return (await _line(live.a, MEL, pid, grants=(_grant(s),)),
                await _ask_line(live.a, MEL, pid, f"mcp:{s}", grants=(_grant(s),)))

    read, ask = _run(live, go)
    assert read[0] == 404 and ask[0] == 404, (read, ask)


def test_r8_i9c2_the_owner_without_the_grant_reads_org_approval(live) -> None:
    async def go() -> tuple[str, tuple[int, Any]]:
        s = await live.server(live.a)
        pid = await _draft(live.a, OWEN, [f"mcp:{s}"], s)
        return s, await _line(live.a, OWEN, pid, grants=())

    s, got = _run(live, go)
    _reads(got, f"mcp:{s}", False, "org_approval")


def test_r8_i9c2_a_keyless_unproven_row_reads_missing(live) -> None:
    async def go() -> tuple[str, tuple[int, Any]]:
        s = await live.server(live.a, headers={})
        pid = await _draft(live.a, OWEN, [f"mcp:{s}"], s)
        return s, await _line(live.a, OWEN, pid, grants=(_grant(s),))

    s, got = _run(live, go)
    _reads(got, f"mcp:{s}", False, "missing")


def test_r8_i9c2_a_row_that_needs_a_reconnect_reads_missing(live) -> None:
    async def go() -> tuple[str, tuple[int, Any]]:
        s = await live.server(live.a)
        with live.p.admin_engine.begin() as c:
            c.execute(text("UPDATE integration_connections SET status = 'needs_reconnect' "
                           "WHERE organization_id = CAST(:o AS uuid) AND provider = :p"),
                      {"o": live.a, "p": f"mcp:{s}"})
        pid = await _draft(live.a, OWEN, [f"mcp:{s}"], s)
        return s, await _line(live.a, OWEN, pid, grants=(_grant(s),))

    s, got = _run(live, go)
    _reads(got, f"mcp:{s}", False, "missing")


def test_r8_i9c2_a_row_of_org_b_reads_missing_in_org_a(live) -> None:
    async def go() -> tuple[str, tuple[int, Any]]:
        s = await live.server(live.b)
        pid = await _draft(live.a, OWEN, [f"mcp:{s}"], s)
        return s, await _line(live.a, OWEN, pid, grants=(_grant(s),))

    s, got = _run(live, go)
    _reads(got, f"mcp:{s}", False, "missing")


def test_r8_i9c2_with_the_flag_off_the_line_reads_org_approval(live, monkeypatch) -> None:
    async def go() -> tuple[str, tuple[int, Any]]:
        s = await live.server(live.a)
        pid = await _draft(live.a, OWEN, [f"mcp:{s}"], s)
        monkeypatch.setattr(get_settings(), "studio_live_preview_orgs", live.b)
        return s, await _line(live.a, OWEN, pid, grants=(_grant(s),))

    s, got = _run(live, go)
    _reads(got, f"mcp:{s}", False, "org_approval")


def test_r8_i9c2_a_zoho_org_need_reads_org_approval(live) -> None:
    async def go() -> tuple[str, tuple[int, Any]]:
        s = await live.server(live.a)
        with live.p.admin_engine.begin() as c:
            live.extra.append(str(c.execute(text(
                "INSERT INTO integration_connections (organization_id, provider, owning_app, "
                "scope_kind, status) VALUES (CAST(:o AS uuid), 'zoho', 'integrations', 'org', "
                "'connected') RETURNING id"), {"o": live.a}).scalar_one()))
        pid = await _draft(live.a, OWEN, [f"mcp:{s}", "zoho"], s)
        return s, await _line(live.a, OWEN, pid, grants=(_grant(s), "integrations:use:*"))

    s, got = _run(live, go)
    _reads(got, "zoho", False, "org_approval")
    _reads(got, f"mcp:{s}", True, "ok")


def test_r8_i9c2_an_mcp_need_as_member_reads_missing(live) -> None:
    """The org row of the server never meets an ``as: member`` need of the
    same name, with the grant and the flag on."""
    async def go() -> tuple[str, tuple[int, Any]]:
        s = await live.server(live.a)
        pid = await _draft(live.a, OWEN, [{"name": f"mcp:{s}", "as": "member"}], s)
        return s, await _line(live.a, OWEN, pid, grants=(_grant(s),))

    s, got = _run(live, go)
    _reads(got, f"mcp:{s}", False, "missing")


def test_r8_i9c2_a_need_with_more_scopes_than_the_row_reads_reconnect(live) -> None:
    async def go() -> tuple[str, tuple[int, Any]]:
        s = await live.server(live.a)
        need = [{"name": f"mcp:{s}", "as": "org", "scopes": ["admin"]}]
        pid = await _draft(live.a, OWEN, need, s)
        return s, await _line(live.a, OWEN, pid, grants=(_grant(s),))

    s, got = _run(live, go)
    _reads(got, f"mcp:{s}", False, "reconnect")


def test_r8_i9c2_an_owner_admin_with_no_row_gets_no_connect(live) -> None:
    """D10. The owner holds the grant and ``integrations:manage``. A keyless
    unproven row and a row of org B each read ``missing`` in org A, with
    ``can_connect`` False. The ask reads the same rule."""
    async def go() -> tuple[str, str, tuple[int, Any], tuple[int, Any], tuple[int, Any]]:
        s = await live.server(live.a, headers={})
        b = await live.server(live.b)
        pid = await _draft(live.a, OWEN, [f"mcp:{s}"], s)
        pid_b = await _draft(live.a, OWEN, [f"mcp:{b}"], b)
        manage = (_grant(s), _grant(b), "integrations:manage")
        keyless = await _line(live.a, OWEN, pid, grants=manage)
        other = await _line(live.a, OWEN, pid_b, grants=manage)
        unmet_ask = await _ask_line(live.a, OWEN, pid, f"mcp:{s}", grants=manage)
        return s, b, keyless, other, unmet_ask

    s, b, keyless, other, unmet_ask = _run(live, go)
    with live.p.admin_engine.begin() as c:
        c.execute(text("DELETE FROM integration_attention WHERE provider = :p"),
                  {"p": f"mcp:{s}"})
    for got, name in ((keyless, f"mcp:{s}"), (other, f"mcp:{b}")):
        row = _one(got, name)
        assert (row["met"], row["reason"], row["can_connect"]) == (False, "missing", False), row
    # No ``can_connect`` refusal, because the line shows no Connect. The ask is stored.
    assert unmet_ask == (200, {"asked": True, "new": True}), unmet_ask
