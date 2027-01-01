"""The read-only door of the edge, ``/mcp/readonly`` (SW-34b). R7: this file
is the fence.

Spec ``project-docs/specs/agent_coordination.md`` SW-34b. The edge serves a
second path. For each call there, it narrows the caller's scopes to the read
scopes (``agent_oauth.read_only``) right after the bearer check. So
``tools/list`` and check 8 of ``mcp.py`` do the work, and no second scope
rule exists. The same token works on both paths, and the path can only
narrow it.

Database-free, through the real edge app, with the fake store and the fake
gateway of ``test_mcp_edge_protocol.py``. Each flag that shows a write tool
is on: the writes flag, the runs flag and the door of Knowledge.

**The mutations (R7).** Each one turned the named tests red. ``E`` is
``apps/services/agent_edge/agent_edge``.

* R1. ``E/mcp.py`` ``_serve``: no narrowing on the read-only path.
  ``test_each_write_tool_is_refused_on_the_readonly_path``,
  ``test_the_readonly_list_holds_only_reads`` and four more.
* R2. ``E/mcp.py``: narrow only for ``tools/list``, and run check 8 on the
  full scopes. ``test_each_write_tool_is_refused_on_the_readonly_path``.
* R3. ``acb_auth/agent_oauth.py`` ``READ_SCOPES``: holds ``projects:write``.
  ``test_read_only_never_keeps_a_write_scope`` and the walk.
* R4. ``E/tools.py`` ``_covered``: no write-scope check for ``app_write``.
  ``test_the_readonly_list_holds_only_reads`` and
  ``test_app_write_hides_from_a_connection_with_no_write_scope``.
"""
from __future__ import annotations

import dataclasses
import itertools
import json
from typing import Any

import httpx
import pytest

pytest.importorskip("sqlalchemy")

from acb_auth import agent_oauth
from acb_auth.agent_oauth import MCP_WRITE_ROUTES
from acb_common import get_settings
from agent_edge import app as edge_app_module
from agent_edge import mcp, tools

from tests.unit.test_mcp_edge_protocol import (  # noqa: F401 — fixtures
    GOOD,
    ISSUER,
    _call,
    _lookup,
    _rpc,
    armed,
    gateway,
    store,
)

READONLY = "/mcp/readonly"
NORMAL = "/mcp"

#: A token and a connection that hold every write scope of the walk.
FULL = "full-token"
#: STU-ONE-5: ``studio:write``, the scope of the three Studio folder tools.
FULL_SCOPES = ("projects:write", "studio:write", "studio:release", "context:read", "knowledge:write")

#: The same reach with the read scopes only.
READ = "read-token"
READ_SCOPES = ("projects:read", "context:read", "knowledge:read")

DOOR_APP = "knowledge"


def _writes_of(tool: tools.Tool) -> set[tuple[str, str]]:
    """The pairs of ``MCP_WRITE_ROUTES`` that *tool* may send."""
    pairs = {(tool.method, r) for r in (tool.route, *tool.routes, *tool.prior_writes)}
    pairs |= set(tool.alt_writes)
    return pairs & MCP_WRITE_ROUTES


def _is_write(tool: tools.Tool) -> bool:
    """A tool that sends a write pair, or whose scope is a write scope."""
    scope = tool.required_scope
    return (bool(_writes_of(tool))
            or (scope is not None and agent_oauth.covered_by(scope) is not None)
            or tool.app_scope == "write")


#: Every write tool of the edge, in the order of ``tools/list``. SW-77a: a box
#: tool (``report_box_health``) is not in the walk. No sign-in gives its scope,
#: so check 8 never asks for it, and :class:`TestTheRunnerScope` holds it.
WRITE_TOOLS = [t.name for t in tools.TOOLS.values() if _is_write(t) and not t.box]

#: SW-77a. The box tools, whose scope is ``box:runner``.
BOX_TOOLS = [t.name for t in tools.TOOLS.values() if t.box]

#: The write pairs that no MCP tool sends (FORGE-4a, ``metorite_forge.md``
#: §4.2). Only an edge door sends each one: `foreman_door` (FORGE-4b) and
#: `foreman_log_door` (SRV-5a, §23.5).
TOOLLESS = frozenset({
    ("POST", agent_oauth.FOREMAN_SYNC_ROUTE), ("POST", agent_oauth.FOREMAN_LOG_ROUTE)})

#: SW-77a. A box token with the runner scope alone.
RUNNER = "runner-token"


def _arguments(name: str) -> dict[str, Any]:
    """The door write names its app, so check 8 knows its scope. Check 8
    runs before the input check, so no other tool needs an argument."""
    return {"app": DOOR_APP, "op": "x", "body": {}} if name == "app_write" else {}


@pytest.fixture
def open_edge(armed, monkeypatch):  # noqa: F811 — a fixture
    """Every flag that shows a write tool, and the two tokens."""
    settings = get_settings()
    monkeypatch.setattr(settings, "agent_access_writes_enabled", True)
    monkeypatch.setattr(settings, "agent_runs_enabled", True)
    monkeypatch.setattr(settings, "agent_door_apps", DOOR_APP)
    # WS-MCP SW-23: `report_check` shows only while the Check flag is on.
    monkeypatch.setattr(settings, "agent_task_checks_enabled", True)
    # CIV-14b fix round 1: `upload_task_image` shows only for an organization
    # of `mcp_image_upload_orgs`.
    monkeypatch.setattr(settings, "mcp_image_upload_orgs", "*")
    # FORGE-W6: `attach_task_file` shows only for an organization of
    # `mcp_file_upload_orgs`.
    monkeypatch.setattr(settings, "mcp_file_upload_orgs", "*")
    # SW-27c1: `mark_number` shows only for an organization of
    # `sequence_marks_orgs`.
    monkeypatch.setattr(settings, "sequence_marks_orgs", "*")
    # EA-5: `get_company_context` shows only for an organization of
    # `agent_resources_orgs`.
    monkeypatch.setattr(settings, "agent_resources_orgs", "*")
    # SW-77a: `report_box_health` shows only for an organization of
    # `agent_box_health_orgs`.
    monkeypatch.setattr(settings, "agent_box_health_orgs", "*")
    # SW-108b-1: `dispatch_task` shows only for an organization of
    # `agent_dispatch_record_orgs`.
    monkeypatch.setattr(settings, "agent_dispatch_record_orgs", "*")
    # FORGE-STEER: `report_session_reach` shows only for an organization of
    # `forge_steer_orgs`.
    monkeypatch.setattr(settings, "forge_steer_orgs", "*")
    # STU-ONE-5: the three Studio folder tools show only for an organization
    # of `studio_folder_allowed`, which reads both flags.
    monkeypatch.setattr(settings, "studio_orgs", "*")
    monkeypatch.setattr(settings, "studio_folder_orgs", "*")
    # STU-MCP S1: `studio_publish` also needs `studio_mcp_publish_orgs`.
    monkeypatch.setattr(settings, "studio_mcp_publish_orgs", "*")
    # STU-MCP S3a: `studio_export_data` also needs `studio_data_handover_orgs`.
    monkeypatch.setattr(settings, "studio_data_handover_orgs", "*")
    # STU-MCP S3b: `studio_import_data` also needs `studio_data_migrate_orgs`.
    monkeypatch.setattr(settings, "studio_data_migrate_orgs", "*")
    monkeypatch.setattr(settings, "agent_box_tokens_enabled", True)
    runner = (agent_oauth.BOX_RUNNER,)
    armed.store.tokens[RUNNER] = dataclasses.replace(
        _lookup(scope=" ".join(runner), scopes=runner),
        credential=agent_oauth.BOX_CREDENTIAL)
    armed.store.tokens[FULL] = _lookup(scope=" ".join(FULL_SCOPES), scopes=FULL_SCOPES)
    armed.store.tokens[READ] = _lookup(scope=" ".join(READ_SCOPES), scopes=READ_SCOPES)
    return armed


async def _post(path: str, body: Any, *, token: str | None = FULL,
                headers: dict[str, str] | None = None,
                method: str = "POST") -> httpx.Response:
    sent = {"content-type": "application/json", "mcp-protocol-version": "2025-11-25"}
    if token is not None:
        sent["authorization"] = f"Bearer {token}"
    sent.update(headers or {})
    async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=edge_app_module.create_app()),
            base_url=ISSUER) as client:
        return await client.request(method, path, content=json.dumps(body), headers=sent)


async def _result(path: str, method: str, params: dict[str, Any] | None = None,
                  token: str = FULL) -> dict[str, Any]:
    r = await _post(path, _rpc(method, params), token=token)
    assert r.status_code == 200, r.text
    return r.json()["result"]


async def _names(path: str, token: str = FULL) -> list[str]:
    return [t["name"] for t in (await _result(path, "tools/list", token=token))["tools"]]


class TestTheWalk:
    """Done when: a call of each write tool gets 403 at the edge."""

    def test_the_walk_covers_every_write_route(self):
        walked = set().union(*(_writes_of(tools.TOOLS[n]) for n in WRITE_TOOLS))
        boxed = set().union(*(_writes_of(tools.TOOLS[n]) for n in BOX_TOOLS))
        # FORGE-4a: the call of the Foreman has no MCP tool, so no walk sends it.
        assert set(agent_oauth.BOX_WRITE_ROUTES) >= TOOLLESS
        assert boxed == set(agent_oauth.BOX_WRITE_ROUTES) - TOOLLESS
        assert walked | boxed | TOOLLESS == set(MCP_WRITE_ROUTES), (
            "a pair of MCP_WRITE_ROUTES has no write tool in the walk")
        assert "app_write" in WRITE_TOOLS

    @pytest.mark.parametrize("name", WRITE_TOOLS)
    async def test_each_write_tool_is_refused_on_the_readonly_path(self, open_edge, name):
        tool = tools.TOOLS[name]
        # CIV-14b fix round 1: `upload_task_image` is offered for each org of
        # its flag, so the walk asks for the org of the token.
        assert tools.offered(tool, _lookup().organization_id), (
            "the walk needs each write tool offered")
        r = await _post(READONLY, _call(name, _arguments(name)))
        assert r.status_code == 403, r.text
        challenge = r.headers["www-authenticate"]
        assert 'error="insufficient_scope"' in challenge
        assert f'scope="{tools.scope_of(tool, _arguments(name))}"' in challenge
        assert open_edge.gateway.requests == [], "a refused write reached the gateway"

    @pytest.mark.parametrize("name", WRITE_TOOLS)
    async def test_the_same_token_passes_check_8_on_the_normal_path(self, open_edge, name):
        r = await _post(NORMAL, _call(name, _arguments(name)))
        assert r.status_code == 200, r.text


class TestTheList:
    """Done when: a connection through the read-only path lists only reads."""

    async def test_the_readonly_list_holds_only_reads(self, open_edge):
        names = await _names(READONLY)
        assert names, "the read-only path lists no tool"
        assert not set(names) & set(WRITE_TOOLS)
        for name in names:
            scope = tools.TOOLS[name].required_scope
            assert scope is None or agent_oauth.covered_by(scope) is None

    async def test_the_readonly_list_is_the_list_of_a_read_token(self, open_edge):
        assert await _names(READONLY) == await _names(NORMAL, token=READ)

    async def test_the_full_token_still_lists_the_write_tools_on_the_normal_path(self, open_edge):
        names = set(await _names(NORMAL))
        expected = {n for n in WRITE_TOOLS if not tools.TOOLS[n].switch}
        assert expected <= names
        assert {"claim_task", "create_task", "app_write"} <= names

    async def test_a_read_token_lists_the_same_on_both_paths(self, open_edge):
        assert await _names(READONLY, token=READ) == await _names(NORMAL, token=READ)

    async def test_the_company_context_stays_on_the_readonly_path(self, open_edge):
        """EA-5. ``get_company_context`` is a read of ``context:read``, a read
        scope, so the read-only door keeps it for both tokens and serves it."""
        from tests.unit.test_mcp_edge_resources import ME_OF_ORG
        assert "get_company_context" in await _names(READONLY)
        assert "get_company_context" in await _names(READONLY, token=READ)
        open_edge.gateway.me = dict(ME_OF_ORG)
        result = await _result(READONLY, "tools/call",
                               {"name": "get_company_context", "arguments": {}})
        assert result["isError"] is False
        assert set(result["structuredContent"]) == {"name", "slug"}

    async def test_app_write_hides_from_a_connection_with_no_write_scope(self, open_edge):
        """``app_write`` has no fixed scope, so ``tools._covered`` hides it
        when the scopes hold no write scope. ``app_read`` still shows."""
        names = await _names(NORMAL, token=READ)
        assert "app_write" not in names
        assert "app_read" in names


class TestEverySurfaceFollowsTheDoor:

    async def test_whoami_names_the_read_scopes_only(self, open_edge):
        result = await _result(READONLY, "tools/call", {"name": "whoami", "arguments": {}})
        assert result["structuredContent"]["scopes"] == sorted(READ_SCOPES)

    async def test_the_prompt_hides_on_the_readonly_path(self, open_edge):
        assert (await _result(NORMAL, "prompts/list"))["prompts"]
        assert (await _result(READONLY, "prompts/list"))["prompts"] == []

    async def test_the_instructions_name_no_write_tool(self, open_edge):
        params = {"protocolVersion": "2025-11-25"}
        readonly = (await _result(READONLY, "initialize", params))["instructions"]
        assert readonly == (await _result(NORMAL, "initialize", params, token=READ))["instructions"]
        assert "claim_task" in (await _result(NORMAL, "initialize", params))["instructions"]
        assert "claim_task" not in readonly


class TestTheTransport:

    async def test_no_token_is_401_on_the_readonly_path(self, open_edge):
        r = await _post(READONLY, _rpc("tools/list"), token=None)
        assert r.status_code == 401
        assert "resource_metadata=" in r.headers["www-authenticate"]

    async def test_a_foreign_origin_is_403_on_the_readonly_path(self, open_edge):
        r = await _post(READONLY, _rpc("tools/list"),
                        headers={"origin": "https://evil.example"})
        assert r.status_code == 403
        assert "www-authenticate" not in r.headers

    async def test_a_wrong_method_is_405_on_the_readonly_path(self, open_edge):
        r = await _post(READONLY, _rpc("tools/list"), method="GET")
        assert r.status_code == 405

    async def test_the_flag_off_is_404_on_the_readonly_path(self, open_edge, monkeypatch):
        monkeypatch.setattr(get_settings(), "agent_access_enabled", False)
        r = await _post(READONLY, _rpc("tools/list"))
        assert r.status_code == 404

    def test_the_readonly_path_sits_below_the_resource(self, open_edge):
        assert mcp.readonly_path() == READONLY


class TestTheRule:

    def test_read_only_never_keeps_a_write_scope(self):
        assert agent_oauth.PROJECTS_WRITE not in agent_oauth.READ_SCOPES
        assert all(agent_oauth.covered_by(s) is None for s in agent_oauth.READ_SCOPES)
        assert agent_oauth.PROJECTS_READ in agent_oauth.READ_SCOPES

    def test_read_only_never_widens(self):
        scopes = agent_oauth.RESOURCE_SCOPES
        for size in range(len(scopes) + 1):
            for held in itertools.combinations(scopes, size):
                narrowed = agent_oauth.read_only(held)
                assert narrowed <= set(held)
                assert not any(agent_oauth.covered_by(s) for s in narrowed)


class TestTheRunnerScope:
    """SW-77a (Q18). ``agent_oauth.read_only`` drops ``box:runner``, so the
    read-only door never lists or runs ``report_box_health``. A tool error
    answers the call, and no request reaches the gateway. Mutation: put
    ``box:runner`` in ``READ_SCOPES``, and these tests fail."""

    def test_read_only_drops_the_runner_scope(self):
        assert agent_oauth.read_only({agent_oauth.BOX_RUNNER}) == frozenset()
        assert agent_oauth.BOX_RUNNER not in agent_oauth.READ_SCOPES

    async def test_the_runner_lists_its_tool_on_the_normal_path_only(self, open_edge):
        assert await _names(NORMAL, token=RUNNER) == BOX_TOOLS
        for token in (FULL, READ):
            assert not set(await _names(READONLY, token=token)) & set(BOX_TOOLS), token

    async def test_a_runner_token_gets_nothing_on_the_readonly_door(self, open_edge):
        """Narrowed, a runner's scopes would be empty, and the box gate would
        then list the tools for any live token. The door refuses it first
        (review of 789c00085f)."""
        listed = await _post(READONLY, {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}, token=RUNNER)
        called = await _post(READONLY, _call("whoami", {}), token=RUNNER)
        assert listed.status_code == 403 and called.status_code == 403
        assert "box_runner_only" in listed.text
        assert open_edge.gateway.requests == []

    @pytest.mark.parametrize("token", [FULL])
    async def test_the_readonly_path_never_runs_the_box_tool(self, open_edge, token):
        for name in BOX_TOOLS:
            r = await _post(READONLY, _call(name, {"sessions": 1}), token=token)
            assert r.status_code == 200, r.text
            result = r.json()["result"]
            assert result["isError"] is True
            assert result["content"][0]["text"] == tools.TEXT_BOX_ONLY
        assert open_edge.gateway.requests == []
