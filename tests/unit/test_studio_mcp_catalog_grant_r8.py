"""R8 — the action catalog shows an MCP server only to a member who may use it (STU-I11a-f1).

Spec: ``project-docs/specs/ai_studio_rows/I11a-f1.md``. Code:
``gateway/connections/mcp_tools.py`` (``catalog_tools``) and its callers
``GET /studio/actions``, the publish of ``routes/studio/packages.py``, the
skill save of ``routes/studio/skills.py`` and the catalog lookup of the
action door (``routes/studio/invoke.py``).

This file runs the REAL handlers, the REAL registry readers and REAL
approval rows on a phase-4 promoted scratch database, as the NON-privileged
role (the ``two_orgs`` fixture of ``test_studio_mcp_tools_r8.py``). The cache
is a fake raw Redis under the REAL ``TenantRedis`` wrapper, because CI has
no Redis. The MCP client is a counting fake: no test makes a network call.

Org A holds four servers: ``github`` (scope ``*``), ``closed`` (scope
``[]``), ``named`` (scope ``["agent-sales"]``) and the fixture servers. Org
B holds a ``github`` of its own. Two members of org A: ANA may use every
server, and BEN has a REAL ``build_access`` deny of
``integrations:use:mcp-github``.

**Acceptance.**

a. BEN's ``GET /studio/actions`` holds no ``mcp:github`` row, no server name,
   no tool name and no ``stale`` of github. ANA sees the rows.
b. ``closed`` and ``named`` show to nobody, and give nobody ``stale``.
c. The rows of org B never reach org A, and the rows of org A never reach
   org B (not vacuous: org B sees its own github).
d. A publish and a skill save of BEN that name ``mcp:github.get_issue`` get
   the plain sentence, read no list of github, and write nothing.
e. The door lookup gives BEN None for github and for a server that does not
   exist, so it says nothing of the server.

**The mutations (R7).** Each ran on 2026-11-15, then was restored.

* M1. ``mcp_tools.visible_server``: drop the grant check. 4 tests go red:
  ``test_r8_a_denied_member_sees_no_row_of_the_server``,
  ``test_r8_a_denied_server_gives_no_stale``,
  ``test_r8_a_denied_publish_and_skill_save_get_the_plain_sentence`` and
  ``test_r8_the_door_lookup_of_a_denied_member_says_nothing``.
* M2. ``mcp_tools.visible_server``: drop the scope check. 3 tests go red:
  ``test_r8_a_server_that_no_agent_may_use_shows_to_nobody``,
  ``test_r8_a_denied_server_gives_no_stale`` and
  ``test_r8_the_door_lookup_of_a_denied_member_says_nothing``.
* M4. ``packages._catalog``: pass ``may_use=lambda _p: True``.
  ``test_r8_a_denied_publish_and_skill_save_get_the_plain_sentence`` goes red.
* M3 (no member check sees everything) has no case here. The hermetic
  file fences it.

Run (one R8 suite at a time on the shared scratch database)::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_studio_mcp_catalog_grant_r8.py -v -rs -p no:xdist

Without the database every test here SKIPS. A skip is not a pass.
"""

from __future__ import annotations

import json
import uuid
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_auth import UserContext, UserRole, build_access
from acb_common.db import bind_tenant, release_tenant
from acb_common.studio_manifest import CONNECTION_NOT_ALLOWED
from fastapi import HTTPException
from sqlalchemy import text

# ``promoted``, ``registry_on_promoted`` and ``two_orgs`` are fixtures, used
# by name. The imports are load-bearing.
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    promoted,
)
from tests.unit.test_mcp_servers_org_scope import (  # noqa: F401
    graph_on_promoted,
    registry_on_promoted,
)
from tests.unit.test_studio_mcp_tools_r8 import SHARED, _approve_real, two_orgs  # noqa: F401

pytestmark = _DB_GATE

TAG = uuid.uuid4().hex[:6]
ANA = f"ana.{TAG}@stuf1.test"
BEN = f"ben.{TAG}@stuf1.test"
_LIKE = f"%.{TAG}@stuf1.test"
GRANT = "integrations:use:mcp-github"
URL = "https://github-{side}-" + TAG + ".example.com/mcp"


def _user(org: str, email: str) -> UserContext:
    denies = [(GRANT, "deny")] if email == BEN else []
    return UserContext(email=email, role=UserRole.EMPLOYEE,
                       access=build_access(["feature:studio", "integrations:use:*"], denies),
                       organization_id=org)


class _Request:
    """The stream of a body, as a handler reads it."""

    def __init__(self, payload: Any) -> None:
        self._raw = json.dumps(payload).encode("utf-8")
        self.method, self.headers = "POST", {}
        self.url = SimpleNamespace(path="/studio/packages")
        self.query_params: dict[str, str] = {}

    async def stream(self) -> Any:
        yield self._raw


async def _bound(org: str, fn: Any) -> Any:
    token = bind_tenant(org)
    try:
        return await fn()
    except HTTPException as exc:
        return exc.status_code, exc.detail
    finally:
        release_tenant(token)


async def _catalog(org: str, email: str) -> dict[str, Any]:
    from gateway.routes.studio import actions

    return await _bound(org, lambda: actions.list_actions(_user(org, email)))


def _mcp(body: dict[str, Any]) -> set[str]:
    return {str(r["id"]) for r in body["actions"] if r["source"] == "mcp"}


def _reads(raw: Any) -> list[str]:
    """Record each key that ``mget`` of the fake raw Redis reads."""
    keys: list[str] = []
    mget = raw.mget

    async def _mget(names: Any) -> Any:
        keys.extend(names)
        return await mget(names)

    raw.mget = _mget
    return keys


@pytest.fixture
async def grant_world(two_orgs, monkeypatch):  # noqa: F811
    """``two_orgs``, plus ``github``, ``closed`` and ``named`` in org A and a
    ``github`` in org B, each with a fresh, approved list in the cache."""
    from gateway.connections import mcp, mcp_tools

    p, names, raw, calls, _tag = two_orgs
    # The age of a list comes from the clock of the fake Redis, so a test can
    # make every list old.
    monkeypatch.setattr(mcp_tools, "_now", lambda: raw.now)
    servers = {p.org_a: [("github", URL.format(side="a"), ("*",)),
                         ("closed", f"https://closed-{TAG}.example.com/mcp", ()),
                         ("named", f"https://named-{TAG}.example.com/mcp", ("agent-sales",))],
               p.org_b: [("github", URL.format(side="b"), ("*",))]}
    for org, rows in servers.items():
        for name, url, scope in rows:
            await mcp.save(org, name=name, url=url, headers={}, connected_by="r8-seed",
                           always_confirm=False, agent_scope=scope)

    def _items(url: str) -> list[dict[str, Any]]:
        return [{"name": "get_issue", "annotations": {"readOnlyHint": True},
                 "description": f"from {url}"}]

    async def _lister(server: Any) -> list[dict[str, Any]]:
        calls.append(server.url)
        return _items(server.url)

    monkeypatch.setattr(mcp_tools, "_sdk_list", _lister)
    await _approve_real(p, {org: [(n, u) for n, u, _s in rows]
                            for org, rows in servers.items()}, _items)
    # Fill each cache with the one store of a refresh. ``list_tools`` and
    # ``_store`` check no scope, so ``closed`` and ``named`` get a list too.
    for org, rows in servers.items():
        for name, _u, _s in rows:
            await mcp_tools._store(org, name, await mcp_tools.list_tools(org, name))
    mine = [names["reg_a"], names["old_a"], SHARED]
    await _refresh_all(p.org_a, mine)
    try:
        yield SimpleNamespace(p=p, raw=raw, calls=calls, mine=mine)
    finally:
        with p.admin_engine.begin() as c:
            ids = [str(r[0]) for r in c.execute(text(
                "SELECT id FROM apps WHERE owner_email LIKE :t"), {"t": _LIKE}).all()]
            c.execute(text("DELETE FROM app_audit WHERE app_id = ANY(CAST(:ids AS uuid[]))"),
                      {"ids": ids})
            c.execute(text("DELETE FROM app_versions WHERE app_id = ANY(CAST(:ids AS uuid[]))"),
                      {"ids": ids})
            c.execute(text("DELETE FROM apps WHERE owner_email LIKE :t"), {"t": _LIKE})
            c.execute(text("DELETE FROM studio_skills WHERE owner_email LIKE :t"),
                      {"t": _LIKE})


async def _refresh_all(org: str, servers: list[str]) -> None:
    """A refresh of each server in *servers* by ANA, through the real route."""
    from gateway.routes.studio import actions

    for server in servers:
        got = await _bound(org, lambda s=server: actions.refresh_mcp_tools(s, _user(org, ANA)))
        assert isinstance(got, dict) and got["ok"] is True, got


async def test_r8_a_denied_member_sees_no_row_of_the_server(grant_world) -> None:
    w = grant_world
    ana = await _catalog(w.p.org_a, ANA)
    ben = await _catalog(w.p.org_a, BEN)
    assert "mcp:github.get_issue" in _mcp(ana)
    assert "mcp:github.get_issue" not in _mcp(ben) and _mcp(ben)
    words = json.dumps([r for r in ben["actions"] if r["source"] == "mcp"])
    assert "github" not in words and URL.format(side="a") not in json.dumps(ben)
    assert ana["stale"] is False and ben["stale"] is False


async def test_r8_a_denied_server_gives_no_stale(grant_world) -> None:
    """Every list is old. ANA and BEN refresh what they may use, but only ANA
    may refresh github. So only ANA sees ``stale``."""
    w = grant_world
    w.raw.now += 301
    assert (await _catalog(w.p.org_a, BEN))["stale"] is True
    await _refresh_all(w.p.org_a, w.mine)
    assert (await _catalog(w.p.org_a, BEN))["stale"] is False
    assert (await _catalog(w.p.org_a, ANA))["stale"] is True


async def test_r8_a_server_that_no_agent_may_use_shows_to_nobody(grant_world) -> None:
    """Open item (b) of I11a. The lists of ``closed`` and ``named`` are old,
    and no refresh can renew them. They give no row and no ``stale``."""
    w = grant_world
    w.raw.now += 301
    await _refresh_all(w.p.org_a, [*w.mine, "github"])
    for email in (ANA, BEN):
        body = await _catalog(w.p.org_a, email)
        servers = {r["server"] for r in body["actions"] if r["source"] == "mcp"}
        assert servers and "closed" not in servers and "named" not in servers
        assert body["stale"] is False


async def test_r8_org_b_never_sees_org_a_and_org_a_never_sees_org_b(grant_world) -> None:
    w = grant_world
    a = await _catalog(w.p.org_a, ANA)
    b = await _catalog(w.p.org_b, ANA)
    assert URL.format(side="b") not in json.dumps(a)
    assert URL.format(side="a") not in json.dumps(b)
    # Not vacuous: org B sees its own github, with the text of its own url.
    descr = {r["description"] for r in b["actions"] if r.get("server") == "github"}
    assert descr == {f"from {URL.format(side='b')}"}
    assert {r["server"] for r in b["actions"] if r["source"] == "mcp"} == {"github"}
    assert "closed" not in json.dumps(b)


async def test_r8_servers_name_a_server_with_no_list_to_its_members_only(grant_world) -> None:
    """STU-B1b-5. A connected server with no cached list is named with no tool
    data. BEN never sees github, and org B never sees a server of org A."""
    from gateway.connections import mcp

    w = grant_world
    new = f"fresh-{TAG}"
    await mcp.save(w.p.org_a, name=new, url=f"https://{new}.example.com/mcp", headers={},
                   connected_by="r8-seed", always_confirm=False, agent_scope=("*",))
    seen = len(w.calls)
    ana = {s["server"]: s for s in (await _catalog(w.p.org_a, ANA))["servers"]}
    ben = {s["server"]: s for s in (await _catalog(w.p.org_a, BEN))["servers"]}
    other = (await _catalog(w.p.org_b, ANA))["servers"]
    assert ana[new] == {"server": new, "listed": False, "fetched_at": None, "stale": True}
    assert ana["github"]["listed"] is True and ana["github"]["stale"] is False
    assert set(ana["github"]) == {"server", "listed", "fetched_at", "stale"}
    assert new in ben and "github" not in ben
    assert "closed" not in ana and "named" not in ana
    names = {s["server"] for s in other}
    assert "github" in names and new not in names and w.mine[0] not in names
    assert len(w.calls) == seen, "the catalog never calls a server"


async def test_r8_a_denied_publish_and_skill_save_get_the_plain_sentence(grant_world) -> None:
    from gateway.routes.studio import packages, skills

    w = grant_world
    org = w.p.org_a
    mid = f"f1{TAG}-peek"
    manifest = {"studio": 1, "id": mid, "name": "Peek", "purpose": "Read one issue.",
                "objects": [], "actions": [{"id": "peek", "uses": "mcp:github.get_issue"}]}
    created = await _bound(org, lambda: packages.create_package(
        request=_Request(manifest), user=_user(org, BEN)))
    pid = created["package"]["id"]
    keys = _reads(w.raw)
    calls = len(w.calls)
    got = await _bound(org, lambda: packages.publish(
        package_id=pid, request=_Request({"notes": ""}), user=_user(org, BEN)))
    status, detail = got
    assert status == 422
    text_ = json.dumps(detail)
    assert CONNECTION_NOT_ALLOWED in text_
    assert "not in the catalog" not in text_
    assert not any(k.endswith(":tools:github") for k in keys)
    with w.p.admin_engine.connect() as c:
        versions = c.execute(text(
            "SELECT count(*) FROM app_versions WHERE app_id = CAST(:p AS uuid)"),
            {"p": pid}).scalar_one()
    assert versions == 0

    body = {"description": "Use this to read an issue.", "instructions": "Read the issue.",
            "actions": ["mcp:github.get_issue"]}
    got = await _bound(org, lambda: skills.create_skill(
        payload={"name": "Peek", "slug": f"peek-{TAG}", "body": body}, user=_user(org, BEN)))
    status, detail = got
    assert status == 422 and CONNECTION_NOT_ALLOWED in json.dumps(detail)
    assert not any(k.endswith(":tools:github") for k in keys)
    assert len(w.calls) == calls
    with w.p.admin_engine.connect() as c:
        assert c.execute(text("SELECT count(*) FROM studio_skills WHERE owner_email = :e"),
                         {"e": BEN}).scalar_one() == 0

    # ANA may use github: the same publish passes the catalog check.
    created = await _bound(org, lambda: packages.create_package(
        request=_Request({**manifest, "id": f"f1{TAG}-peek2"}), user=_user(org, ANA)))
    got = await _bound(org, lambda: packages.publish(
        package_id=created["package"]["id"], request=_Request({"notes": ""}),
        user=_user(org, ANA)))
    assert "version" in got, got


async def test_r8_the_door_lookup_of_a_denied_member_says_nothing(grant_world) -> None:
    from gateway.routes.studio import invoke

    w = grant_world
    org = w.p.org_a
    assert await _bound(org, lambda: invoke._catalog_class(
        "mcp:github.get_issue", _user(org, ANA))) == "A"
    assert await _bound(org, lambda: invoke._catalog_class(
        "mcp:github.get_issue", _user(org, BEN))) is None
    assert await _bound(org, lambda: invoke._catalog_class(
        "mcp:no-such-server.get_issue", _user(org, BEN))) is None
    assert await _bound(org, lambda: invoke._catalog_class(
        "mcp:closed.get_issue", _user(org, ANA))) is None
