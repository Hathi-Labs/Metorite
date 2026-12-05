"""WS-54 IN-10a - what uses one connection, the rules that need no database.

Spec: ``project-docs/specs/integrations_console.md`` §3.7 rule 2 and §7.2
(IN-10a). ``tests/unit/test_integrations_used_by_r8.py`` holds the rules that
need a real Postgres: two orgs, the counts of a private item and the live
version of a workflow.

* ``connection_name_of`` maps a registry row to its provider and an MCP row to
  ``mcp:<name>``. A mailbox, a WhatsApp number and a key row have no name.
* A manifest, a skill body and a trigger config name a connection through the
  one parser, ``package_host/resolve.connection_names``.
* ``split`` shows a name only for an id that the caller may open.
* The route reads nothing with the flag off, and needs ``admin:members:read``.
* ``read_used_by`` passes the caller to each existing reader, and a caller with
  no ``feature:workflows`` gets a count of workflows.
"""

from __future__ import annotations

from typing import Any

import pytest
from acb_auth import UserContext, UserRole, build_access, get_current_user
from fastapi import FastAPI
from fastapi.testclient import TestClient
from gateway.connections import used_by
from gateway.routes import integrations_connections as mod

ORG = "00000000-0000-0000-0000-000000000001"
READ = ["feature:integrations", "admin:members:read"]


# ── The name of a row ───────────────────────────────────────────────────────


@pytest.mark.parametrize(("row", "name"), [
    ({"id": "zoho:3f0c", "kind": "oauth", "provider": "zoho"}, "zoho"),
    ({"id": "api:zoho_books:3f0c", "kind": "oauth", "provider": "api:zoho_books"},
     "api:zoho_books"),
    ({"id": "github:3f0c", "kind": "oauth", "provider": "github"}, "github"),
    ({"id": "mcp:tally", "kind": "mcp", "provider": "mcp"}, "mcp:tally"),
    ({"id": "mailbox:3f0c", "kind": "mailbox", "provider": "gmail"}, None),
    ({"id": "whatsapp:3f0c", "kind": "whatsapp", "provider": "whatsapp"}, None),
    ({"id": "key:apollo", "kind": "api_key", "provider": "apollo"}, None),
    ({"id": "zoho:3f0c", "kind": "oauth", "provider": "Not A Name!"}, None),
    ({"id": "mcp:Bad Name", "kind": "mcp", "provider": "mcp"}, None),
])
def test_the_name_of_each_row_kind(row: dict[str, Any], name: str | None) -> None:
    assert used_by.connection_name_of(row) == name


def test_a_manifest_names_a_connection_by_text_or_object() -> None:
    assert used_by.names_connection({"connections": ["zoho"]}, "zoho")
    assert used_by.names_connection({"connections": [{"name": "zoho", "as": "org"}]}, "zoho")
    assert not used_by.names_connection({"connections": ["github"]}, "zoho")
    assert not used_by.names_connection({}, "zoho")
    assert not used_by.names_connection(None, "zoho")
    # A value that the parser refuses names nothing.
    assert not used_by.names_connection({"connections": "zoho"}, "zoho")
    assert not used_by.names_connection({"connections": [{"name": "zoho", "as": "x"}]}, "zoho")


def test_a_graph_names_a_connection_only_in_a_trigger_config() -> None:
    trigger = {"id": "t", "type": "trigger", "data": {"config": {"connections": ["zoho"]}}}
    other = {"id": "a", "type": "agent", "data": {"config": {"connections": ["zoho"]}}}
    assert used_by.graph_names_connection({"nodes": [trigger]}, "zoho")
    assert not used_by.graph_names_connection({"nodes": [other]}, "zoho")
    # ``connections`` at the top level of a graph is the list of edges.
    assert not used_by.graph_names_connection({"nodes": [], "connections": ["zoho"]}, "zoho")
    assert not used_by.graph_names_connection(None, "zoho")


def test_split_names_only_what_the_caller_may_open() -> None:
    out = used_by.UsedBy()
    used_by.split("app", {"a1": "Board", "a2": "Ledger", "a3": "Secret"}, {"a1", "a2"}, out)
    assert [(i.kind, i.name) for i in out.items] == [("app", "Board"), ("app", "Ledger")]
    assert out.total["app"] == 3 and out.hidden["app"] == 1
    assert "Secret" not in repr(out.items)


# ── The read, with each reader faked ────────────────────────────────────────


class _Result:
    def __init__(self, rows: list[tuple[Any, ...]]) -> None:
        self._rows = rows

    def all(self) -> list[tuple[Any, ...]]:
        return self._rows


class _Db:
    """Answers each statement of ``used_by`` by its text."""

    def __init__(self, workflows: list[tuple[Any, ...]], skills: list[tuple[Any, ...]],
                 app_names: dict[str, str]) -> None:
        self.workflows = workflows
        self.skills = skills
        self.app_names = app_names
        self.sql: list[str] = []

    async def execute(self, stmt: Any, params: dict[str, Any] | None = None) -> _Result:
        sql = str(stmt)
        self.sql.append(sql)
        if sql == used_by.LIVE_WORKFLOWS_SQL:
            return _Result(self.workflows)
        if sql == used_by.RUNNING_SKILLS_SQL:
            return _Result(self.skills)
        if sql == used_by.APP_NAMES_SQL:
            ids = (params or {})["ids"]
            return _Result([(i, self.app_names[i]) for i in ids if i in self.app_names])
        raise AssertionError(f"unexpected SQL: {sql}")


def _install(app_id: str, manifest: Any) -> Any:
    from datetime import UTC, datetime

    from gateway.package_host.resolve import InstallRow

    return InstallRow(id=f"i-{app_id}", app_id=app_id, scope_kind="org", scope_subject="org",
                      created_at=datetime.now(UTC), manifest=manifest, version=1)


@pytest.fixture
def readers(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """Fake the three existing readers, and record who they were asked for."""
    from gateway.package_host import resolve
    from gateway.studio import skills_store

    asked: dict[str, Any] = {"visible": [], "loadable": []}
    org_apps = [_install("a1", {"connections": ["zoho"]}),
                _install("a2", {"connections": [{"name": "zoho"}]}),
                _install("a3", {"connections": ["zoho"]}),
                _install("a4", {"connections": ["github"]})]

    async def org_installs(_db: Any) -> list[Any]:
        return org_apps

    async def visible_installs(_db: Any, *, viewer: str) -> list[Any]:
        asked["visible"].append(viewer)
        return org_apps[:2] + org_apps[3:]

    async def loadable_versions(_db: Any, member: str, ids: list[str]) -> list[Any]:
        asked["loadable"].append((member, list(ids)))

        class _S:
            id = "s1"

        return [(_S(), None)] if "s1" in ids else []

    monkeypatch.setattr(resolve, "org_installs", org_installs)
    monkeypatch.setattr(resolve, "visible_installs", visible_installs)
    monkeypatch.setattr(skills_store, "loadable_versions", loadable_versions)
    return asked


def _db() -> _Db:
    trig = {"nodes": [{"id": "t", "type": "trigger",
                       "data": {"config": {"connections": ["zoho"]}}}]}
    return _Db(
        workflows=[("w1", "Flow", trig), ("w2", "Other", {"nodes": []})],
        skills=[("s1", "Mine", {"connections": ["zoho"]}),
                ("s2", "Theirs", {"connections": ["zoho"]}),
                ("s3", "Unrelated", {"connections": ["github"]})],
        app_names={"a1": "Board", "a2": "Ledger", "a3": "Private"},
    )


async def test_the_read_names_what_each_reader_lets_the_caller_open(readers) -> None:
    db = _db()
    out = await used_by.read_used_by(db, "zoho", viewer=" Admin@Acme.test ",
                                     can_open_workflows=True)
    assert [(i.kind, i.name) for i in out.items] == [
        ("app", "Board"), ("app", "Ledger"), ("workflow", "Flow"), ("skill", "Mine")]
    assert out.total == {"app": 3, "workflow": 1, "skill": 2}
    assert out.hidden == {"app": 1, "workflow": 0, "skill": 1}
    # The member goes to each reader, folded, and never from a request.
    assert readers["visible"] == ["admin@acme.test"]
    assert readers["loadable"] == [("admin@acme.test", ["s1", "s2"])]


async def test_no_workflows_feature_makes_each_workflow_a_count(readers) -> None:
    out = await used_by.read_used_by(_db(), "zoho", viewer="admin@acme.test",
                                     can_open_workflows=False)
    assert ("workflow", "Flow") not in [(i.kind, i.name) for i in out.items]
    assert out.hidden["workflow"] == 1


async def test_a_connection_with_no_users_reads_no_name(readers) -> None:
    db = _db()
    out = await used_by.read_used_by(db, "mcp:nobody", viewer="admin@acme.test",
                                     can_open_workflows=True)
    assert out.items == [] and sum(out.total.values()) == 0
    # No user, so no name read and no visibility read.
    assert used_by.APP_NAMES_SQL not in db.sql
    assert readers["visible"] == [] and readers["loadable"] == []


def test_the_workflow_read_takes_the_live_version_never_the_draft() -> None:
    sql = used_by.LIVE_WORKFLOWS_SQL
    assert "v.graph" in sql and "w.graph" not in sql
    assert "v.version = w.latest_version" in sql and "w.status = 'published'" in sql
    for stmt in (used_by.LIVE_WORKFLOWS_SQL, used_by.RUNNING_SKILLS_SQL,
                 used_by.APP_NAMES_SQL):
        assert "current_setting('app.tenant_id'" in stmt


# ── The route ───────────────────────────────────────────────────────────────


def _client(permissions: list[str], email: str = "admin@acme.test") -> TestClient:
    app = FastAPI()
    app.include_router(mod.router)
    app.dependency_overrides[get_current_user] = lambda: UserContext(
        email=email, role=UserRole.EMPLOYEE, access=build_access(permissions),
        organization_id=ORG,
    )
    return TestClient(app, raise_server_exceptions=False)


def _flag(monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    from acb_common import get_settings

    monkeypatch.setattr(get_settings(), "studio_connection_gate_orgs", value, raising=False)


def _no_session(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    opened: list[str] = []

    def refuse(org: str) -> Any:
        opened.append(org)
        raise AssertionError("the route opened a session")

    monkeypatch.setattr(mod, "tenant_session", refuse)
    return opened


def test_the_read_needs_admin_members_read() -> None:
    res = _client(["feature:integrations"]).get("/integrations/connections/zoho:x/users")
    assert res.status_code == 403 and "admin:members:read" in res.json()["detail"]


def test_the_flag_off_answers_unavailable_and_reads_nothing(monkeypatch) -> None:
    _flag(monkeypatch, "")
    opened = _no_session(monkeypatch)
    for row_id in ("zoho:3f0c", "mcp:tally", "mailbox:3f0c", "key:apollo"):
        res = _client(READ).get(f"/integrations/connections/{row_id}/users")
        assert res.status_code == 200 and res.json() == {"available": False}, row_id
    assert opened == []


@pytest.mark.parametrize("row_id", ["mailbox:3f0c", "whatsapp:3f0c", "key:apollo"])
def test_a_row_with_no_name_has_no_list(monkeypatch, row_id: str) -> None:
    _flag(monkeypatch, ORG)
    opened = _no_session(monkeypatch)
    body = _client(READ).get(f"/integrations/connections/{row_id}/users").json()
    assert body == {"available": True, "listable": False, "items": [],
                    "total": {"app": 0, "workflow": 0, "skill": 0},
                    "hidden": {"app": 0, "workflow": 0, "skill": 0}}
    assert opened == []


class _Session:
    async def __aenter__(self) -> object:
        return object()

    async def __aexit__(self, *exc: object) -> None:
        return None


def test_an_unknown_id_is_404(monkeypatch) -> None:
    from gateway.connections import store

    _flag(monkeypatch, ORG)
    monkeypatch.setattr(mod, "tenant_session", lambda org: _Session())

    async def none(*_a: Any, **_k: Any) -> Any:
        return None

    async def nothing(*_a: Any, **_k: Any) -> list[Any]:
        return []

    monkeypatch.setattr(store, "get_by_id", none)
    monkeypatch.setattr(store, "list_by_prefix", nothing)
    for row_id in ("zoho:3f0c0000-0000-0000-0000-000000000000", "mcp:tally", "nocolon"):
        res = _client(READ).get(f"/integrations/connections/{row_id}/users")
        assert res.status_code == 404, row_id


def test_the_route_passes_the_session_member_and_the_workflows_feature(monkeypatch) -> None:
    from gateway.connections import store

    _flag(monkeypatch, ORG)
    monkeypatch.setattr(mod, "tenant_session", lambda org: _Session())
    seen: dict[str, Any] = {}

    async def get_by_id(_db: Any, org: str, key: str) -> Any:
        seen["org"] = org
        return type("C", (), {"provider": "zoho", "owning_app": "crm"})()

    async def read(_db: Any, name: str, *, viewer: str, can_open_workflows: bool) -> Any:
        seen.update(name=name, viewer=viewer, workflows=can_open_workflows)
        out = used_by.UsedBy()
        used_by.split("app", {"a1": "Board", "a2": "Hidden"}, {"a1"}, out)
        return out

    monkeypatch.setattr(store, "get_by_id", get_by_id)
    monkeypatch.setattr(used_by, "read_used_by", read)
    res = _client([*READ, "feature:workflows"]).get(
        "/integrations/connections/zoho:3f0c0000-0000-0000-0000-000000000000/users")
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["items"] == [{"kind": "app", "id": "a1", "name": "Board"}]
    assert body["hidden"]["app"] == 1 and "Hidden" not in res.text
    assert seen == {"org": ORG, "name": "zoho", "viewer": "admin@acme.test", "workflows": True}
    _client(READ).get("/integrations/connections/zoho:3f0c0000-0000-0000-0000-000000000000/users")
    assert seen["workflows"] is False
