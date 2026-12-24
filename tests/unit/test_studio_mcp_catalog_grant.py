"""The action catalog shows an MCP server only to a member who may use it (STU-I11a-f1).

Spec: ``project-docs/specs/ai_studio_rows/I11a-f1.md``. Code:
``gateway/connections/mcp_tools.py`` (``catalog_tools``, ``visible_server``,
``grant_refused``), ``gateway/routes/studio/actions.py`` (``member_check``,
``catalog_rows``, ``MemberClasses``), ``routes/studio/packages.py``
(``_catalog``), ``routes/studio/skills.py`` (``_catalog_ids``) and
``routes/studio/invoke.py`` (``_catalog_class``). The R8 half is
``test_studio_mcp_catalog_grant_r8.py``.

The hermetic half. The fakes are the ones of ``test_studio_mcp_tools.py``: a
fake raw Redis under the REAL ``TenantRedis`` wrapper, a counting lister, a
fake registry and fake approvals. The member is a REAL ``UserContext`` with
a REAL ``build_access``, so a deny of ``integrations:use:mcp-github`` is the
real deny of the access model.

This file proves:

- a member whose access denies ``integrations:use:mcp-github`` gets no
  ``mcp:github`` row, no server name, no tool name and no ``stale`` of that
  server, and a member who may use it sees the rows;
- a server whose ``agent_scope`` is ``[]`` or a list of named agents shows
  to nobody, and gives nobody ``stale`` (open item b of I11a);
- a caller with no member check (None, not callable, ``system:internal``)
  gets no ``mcp`` row and reads nothing;
- ``may_use`` has no default in ``catalog_tools`` and ``catalog_rows``;
- a publish check and a skill save of a denied member that name an ``mcp:``
  action get the plain sentence of a missing right, and read no list of
  that server;
- the door gives a denied member ``not_in_catalog`` for an existing server
  and for a server that does not exist, so it says nothing of the server.

**The mutations (R7).** Each ran on 2026-11-15, then was restored. The
counts are of this file. The R8 file names its own.

* M1 (a). ``mcp_tools.visible_server``: drop the grant check (keep the
  scope). 10 tests go red, among them
  ``test_a_denied_member_sees_no_row_and_no_name_of_the_server`` and
  ``test_the_door_gives_a_denied_member_the_answer_of_no_server``.
* M2 (b). ``mcp_tools.visible_server``: drop the scope check. Both cases
  of ``test_a_server_that_no_agent_may_use_shows_to_nobody`` go red.
* M3 (c). ``mcp_tools.catalog_tools``: a ``may_use`` that is not callable
  becomes ``lambda _p: True``. 4 tests go red: the 3 cases of
  ``test_no_member_check_gives_no_mcp_row_and_reads_nothing`` and
  ``test_a_caller_with_no_member_gets_no_mcp_row``.
* M4 (d). ``packages._catalog``: pass ``may_use=lambda _p: True`` to
  ``catalog_rows`` (one caller skips the filter). 2 tests go red:
  ``test_the_publish_catalog_of_a_denied_member_holds_no_row`` and
  ``test_a_publish_of_a_denied_member_gets_the_plain_sentence[mcp:github.get_issue-deny]``.
"""

from __future__ import annotations

import ast
import copy
import inspect
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from acb_auth import UserContext, UserRole, build_access
from acb_common.studio_manifest import (
    CONNECTION_NOT_ALLOWED,
    CONNECTION_REFUSED,
    validate_manifest,
)
from fastapi import HTTPException
from gateway.connections import mcp_tools
from gateway.routes.studio import actions, invoke, packages, skills

from tests.unit.test_studio_manifest import EXAMPLE
from tests.unit.test_studio_mcp_tools import (  # noqa: F401  (``world`` is a fixture)
    ORG_A,
    READ,
    WRITE,
    _get,
    _give,
    _refresh,
    _tool,
    world,
)

GRANT = "integrations:use:mcp-github"


def _cached(w: SimpleNamespace) -> None:
    """github and linear each list two tools, and both are in the cache."""
    _give(w, ORG_A, "github", [_tool("get_issue", READ, "the issue"),
                               _tool("delete_repo", WRITE)])
    _give(w, ORG_A, "linear", [_tool("get_ticket", READ)])
    assert _refresh(w, "github").status_code == 200
    assert _refresh(w, "linear").status_code == 200


def _deny_github(w: SimpleNamespace) -> None:
    w.denies = [GRANT]


def _member(w: SimpleNamespace, email: str = "m@example.test") -> UserContext:
    return UserContext(email=email, role=UserRole.EMPLOYEE,
                       access=build_access(w.grants, [(d, "deny") for d in w.denies]),
                       organization_id=ORG_A)


def _mcp_ids(body: dict[str, Any]) -> list[str]:
    return [r["id"] for r in body["actions"] if r["source"] == "mcp"]


def _count_reads(w: SimpleNamespace) -> list[tuple[str, Any]]:
    """Record each ``hgetall`` and ``mget`` of the fake raw Redis."""
    reads: list[tuple[str, Any]] = []
    raw = w.raw
    hgetall, mget = raw.hgetall, raw.mget

    async def _hgetall(name: str) -> Any:
        reads.append(("hgetall", name))
        return await hgetall(name)

    async def _mget(names: Any) -> Any:
        reads.append(("mget", list(names)))
        return await mget(names)

    raw.hgetall, raw.mget = _hgetall, _mget
    return reads


# ── The grant ──────────────────────────────────────────────────────────────


def test_a_member_who_may_use_the_server_sees_its_rows(world) -> None:  # noqa: F811
    _cached(world)
    body = _get(world).json()
    assert _mcp_ids(body) == ["mcp:github.get_issue", "mcp:github.delete_repo",
                              "mcp:linear.get_ticket"]
    assert body["stale"] is False


def test_a_denied_member_sees_no_row_and_no_name_of_the_server(world) -> None:  # noqa: F811
    _cached(world)
    _deny_github(world)
    r = _get(world)
    assert r.status_code == 200
    body = r.json()
    assert _mcp_ids(body) == ["mcp:linear.get_ticket"]
    text = json.dumps(body)
    for word in ("github", "get_issue", "delete_repo", "the issue"):
        assert word not in text
    assert body["stale"] is False


def test_a_denied_server_gives_no_stale(world) -> None:  # noqa: F811
    """The list of github is old. Only a member who may use github sees
    ``stale``, because only that member can refresh it."""
    _cached(world)
    world.raw.now += mcp_tools.FRESH_S + 1
    assert _refresh(world, "linear").status_code == 200
    assert _get(world).json()["stale"] is True
    _deny_github(world)
    assert _get(world).json()["stale"] is False


def test_a_cold_cache_of_a_denied_server_reads_no_key_and_gives_no_stale(world) -> None:  # noqa: F811
    world.servers[ORG_A] = [s for s in world.servers[ORG_A] if s.name == "github"]
    _deny_github(world)
    reads = _count_reads(world)
    body = _get(world).json()
    assert _mcp_ids(body) == [] and body["stale"] is False
    assert reads == []
    assert world.calls == [] and world.approval_reads == []


def test_the_denied_server_is_dropped_before_the_cache_and_the_approvals(world) -> None:  # noqa: F811
    _cached(world)
    _deny_github(world)
    reads, before = _count_reads(world), list(world.approval_reads)
    _get(world)
    keys = [k for kind, names in reads if kind == "mget" for k in names]
    assert keys and not any(k.endswith(":tools:github") for k in keys)
    assert world.approval_reads == [*before, ORG_A]


@pytest.mark.parametrize("scope", [(), ("agent-sales",)], ids=["empty", "named"])
def test_a_server_that_no_agent_may_use_shows_to_nobody(world, scope) -> None:  # noqa: F811
    """Open item (b) of I11a. A server whose scope holds no ``*`` cannot be
    refreshed, so it must not show, and it must not set ``stale``."""
    _cached(world)
    world.raw.now += mcp_tools.FRESH_S + 1
    assert _refresh(world, "linear").status_code == 200
    github = next(s for s in world.servers[ORG_A] if s.name == "github")
    github.agent_scope = scope
    body = _get(world).json()
    assert _mcp_ids(body) == ["mcp:linear.get_ticket"]
    assert "github" not in json.dumps(body) and body["stale"] is False


# ── No member check ────────────────────────────────────────────────────────


@pytest.mark.parametrize("check", [None, "integrations:use:*", 0], ids=["none", "str", "int"])
async def test_no_member_check_gives_no_mcp_row_and_reads_nothing(world, check) -> None:  # noqa: F811
    _cached(world)
    reads, registry = _count_reads(world), len(world.registry_reads)
    assert await mcp_tools.catalog_tools(ORG_A, may_use=check) == ([], False)
    assert reads == [] and len(world.registry_reads) == registry


def test_a_caller_with_no_member_gets_no_mcp_row(world) -> None:  # noqa: F811
    """``system:internal`` holds ``*``, but it is no member. So the catalog
    gives it no MCP row, and the anonymous context neither."""
    _cached(world)
    service = UserContext(email="system:internal", role=UserRole.AGENT,
                          access=build_access(["*"]), organization_id=ORG_A)
    assert actions.member_check(service) is None
    assert actions.member_check(UserContext(email=None, role=UserRole.EMPLOYEE)) is None
    member = _member(world)
    assert actions.member_check(member) == member.has_permission

    async def go() -> Any:
        return await actions.list_actions(service)

    import asyncio
    body = asyncio.run(go())
    assert [r for r in body["actions"] if r["source"] == "mcp"] == []


def test_may_use_has_no_default() -> None:
    for fn in (mcp_tools.catalog_tools, actions.catalog_rows):
        param = inspect.signature(fn).parameters["may_use"]
        assert param.kind is inspect.Parameter.KEYWORD_ONLY
        assert param.default is inspect.Parameter.empty


def test_grant_refused_reads_only_the_name() -> None:
    no = lambda _p: False  # noqa: E731
    yes = lambda p: p == GRANT  # noqa: E731
    assert mcp_tools.grant_refused("mcp:github.get_issue", no) is True
    assert mcp_tools.grant_refused("mcp:never-was.x", no) is True
    assert mcp_tools.grant_refused("mcp:github.get_issue", yes) is False
    assert mcp_tools.grant_refused("mcp:github.get_issue", None) is True
    assert mcp_tools.grant_refused("crm.create_account", no) is False
    assert mcp_tools.grant_refused("object:items.list", no) is False


# ── A publish and a skill save ─────────────────────────────────────────────


def _manifest(uses: str) -> dict[str, Any]:
    d = copy.deepcopy(EXAMPLE)
    d["actions"][1]["uses"] = uses
    return d


async def test_the_publish_catalog_of_a_denied_member_holds_no_row(world) -> None:  # noqa: F811
    _cached(world)
    _deny_github(world)
    reads = _count_reads(world)
    known = await packages._catalog(_member(world))
    assert not any(k.startswith("mcp:github.") for k in known)
    assert known.get("mcp:github.get_issue") == CONNECTION_REFUSED
    assert known.get("mcp:github.no_such_tool") == CONNECTION_REFUSED
    assert known.get("mcp:linear.get_ticket") == "A"
    keys = [k for kind, names in reads if kind == "mget" for k in names]
    assert not any(k.endswith(":tools:github") for k in keys)


#: (the uses, how the member is refused). A tool that the server does not
#: list, and a server that does not exist, get the same answer as a real one.
DENIED_CASES = [("mcp:github.get_issue", "deny"), ("mcp:github.no_such_tool", "deny"),
                ("mcp:no-such-server.x", "no_grant")]


def _refuse(w: SimpleNamespace, how: str) -> None:
    if how == "deny":
        _deny_github(w)
    else:
        w.grants = ["feature:studio"]  # no ``integrations:use:*``


@pytest.mark.parametrize(("uses", "how"), DENIED_CASES)
async def test_a_publish_of_a_denied_member_gets_the_plain_sentence(world, uses, how) -> None:  # noqa: F811
    _cached(world)
    _refuse(world, how)
    errors = validate_manifest(_manifest(uses), catalog=await packages._catalog(_member(world)))
    assert [(e.path, e.message) for e in errors] == [("$.actions[1].uses", CONNECTION_NOT_ALLOWED)]
    assert "get_issue" not in CONNECTION_NOT_ALLOWED and "github" not in CONNECTION_NOT_ALLOWED


async def test_a_publish_of_an_allowed_member_keeps_the_old_answers(world) -> None:  # noqa: F811
    _cached(world)
    known = await packages._catalog(_member(world))
    assert validate_manifest(_manifest("mcp:github.get_issue"), catalog=known) == []
    [e] = validate_manifest(_manifest("mcp:github.no_tool"), catalog=known)
    assert "not in the catalog" in e.message


@pytest.mark.parametrize(("uses", "how"), DENIED_CASES)
async def test_a_skill_save_of_a_denied_member_gets_the_plain_sentence(world, uses, how) -> None:  # noqa: F811
    _cached(world)
    _refuse(world, how)
    reads = _count_reads(world)
    body = {"description": "Use it.", "instructions": "Read the issue.", "actions": [uses]}
    with pytest.raises(HTTPException) as caught:
        await skills._check_body(body, _member(world))
    assert caught.value.status_code == 422
    assert CONNECTION_NOT_ALLOWED in json.dumps(caught.value.detail)
    assert "get_issue" not in json.dumps(caught.value.detail).replace(uses, "")
    keys = [k for kind, names in reads if kind == "mget" for k in names]
    assert not any(k.endswith(":tools:github") for k in keys)


async def test_a_skill_save_of_an_allowed_member_passes(world) -> None:  # noqa: F811
    _cached(world)
    body = {"description": "Use it.", "instructions": "Read the issue.",
            "actions": ["mcp:github.get_issue"]}
    await skills._check_body(body, _member(world))


# ── The door ───────────────────────────────────────────────────────────────


async def test_the_door_gives_a_denied_member_the_answer_of_no_server(world) -> None:  # noqa: F811
    """A denied member gets None (``not_in_catalog``) for a server that
    exists and for one that does not. So the door says nothing of it."""
    _cached(world)
    allowed = _member(world)
    assert await invoke._catalog_class("mcp:github.get_issue", allowed) == "A"
    _deny_github(world)
    denied = _member(world)
    assert await invoke._catalog_class("mcp:github.get_issue", denied) is None
    assert await invoke._catalog_class("mcp:github.no_such_tool", denied) is None
    world.grants = ["feature:studio"]
    assert await invoke._catalog_class("mcp:no-such-server.x", _member(world)) is None
    ref = invoke.parse_uses("mcp:github.get_issue")
    assert invoke.refusal_for(ref, None, preview=True, live=True) == invoke.NOT_IN_CATALOG


# ── The callers outside the routes (rebuild of 2026-12-04) ──────────────────


def test_load_catalog_has_no_default() -> None:
    from gateway.studio import catalog

    param = inspect.signature(catalog.load_catalog).parameters["may_use"]
    assert param.default is inspect.Parameter.empty


def test_every_call_of_the_catalog_names_may_use() -> None:
    """A call with no ``may_use`` raises, and some callers swallow the error.
    So the source is the fence. A lambda that answers yes is refused too."""
    root = Path(__file__).resolve().parents[2]
    bad: list[str] = []
    seen = 0
    for top in ("apps", "packages"):
        for path in (root / top).rglob("*.py"):
            if "node_modules" in path.parts or ".venv" in path.parts:
                continue
            source = path.read_text(encoding="utf-8")
            if "catalog_rows" not in source and "load_catalog" not in source:
                continue
            for node in ast.walk(ast.parse(source)):
                if not isinstance(node, ast.Call):
                    continue
                name = getattr(node.func, "attr", getattr(node.func, "id", ""))
                if name not in ("catalog_rows", "load_catalog"):
                    continue
                seen += 1
                given = [k.value for k in node.keywords if k.arg == "may_use"]
                if len(given) != 1 or isinstance(given[0], ast.Lambda):
                    bad.append(f"{path.relative_to(root)}:{node.lineno}")
    assert seen >= 5
    assert bad == []


@pytest.mark.parametrize("who,active,expected", [
    ("m@example.test", True, True),
    ("m@example.test", False, False),
    ("", True, False),
])
async def test_the_run_member_check(monkeypatch, who, active, expected) -> None:
    """The check of the tool-gap hint is the access of the verified member of
    the run, and None when nobody is known or the member is not active."""
    import acb_auth
    from orchestrator import executor, in_app_path

    access = SimpleNamespace(is_active=active, has=lambda _p: False)

    async def _resolve(_member: str) -> Any:
        return access

    monkeypatch.setattr(executor, "_verified_run_member", lambda: who)
    monkeypatch.setattr(acb_auth, "resolve_access", _resolve)
    found = await in_app_path.member_permission_check()
    assert (found is access.has) if expected else (found is None)


@pytest.mark.parametrize("holder,move,kept", [
    (True, ("paused", "published"), ["mcp:github.gone_op"]),
    (False, ("paused", "published"), ["mcp:github.get_issue", "mcp:github.gone_op"]),
    (True, ("draft", "published"), ["mcp:github.get_issue", "mcp:github.gone_op"]),
])
def test_a_holder_resume_skips_only_the_refused_connection(holder, move, kept) -> None:
    """The resume of a stop does not ask for the holder's server grant. An id
    that the catalog does not know stays in the check."""
    from gateway.routes.studio import skills

    known = {"mcp:github.get_issue": skills.CONNECTION_REFUSED}
    ids = ["mcp:github.get_issue", "mcp:github.gone_op"]
    assert skills._resume_ids(ids, known, holder=holder, move=move) == kept
