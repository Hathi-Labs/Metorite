"""R8 - what uses one connection, against a real Postgres (WS-54 IN-10a).

Spec: ``project-docs/specs/integrations_console.md`` §3.7 rule 2 and §7.2
(IN-10a). The modules under test are ``connections/used_by.py`` and the route
``GET /integrations/connections/{id}/users`` of
``routes/integrations_connections.py``.

What this proves on a REAL Postgres, through the real router, as the
NON-privileged role of the phase-4 rehearsal (FORCE RLS, no BYPASSRLS), with
two organizations that each hold a Zoho connection and the apps, workflows and
skills that name it:

- the read lists the two apps, the one live workflow and the own skill of the
  caller, and no row of the other org;
- a private app and a private skill of another member are a count, never a
  name, and a caller with no ``feature:workflows`` gets a count of workflows;
- a workflow whose DRAFT names the connection, but whose live version does
  not, is not a user;
- with the flag off, the route answers ``available: false`` and reads nothing;
- a mailbox and a key row answer ``listable: false``;
- an id of the other org is 404.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from sqlalchemy import text

from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_integrations_connections_r8 import (  # noqa: F401
    PERMS,
    _assert_non_priv,
    _call,
    _seed,
    _user,
    ns,
)
from tests.unit.test_mcp_servers_org_scope import graph_on_promoted  # noqa: F401

pytestmark = _DB_GATE

ADMIN_A = "admin-a@in10-r8.test"
ADMIN_B = "admin-b@in10-r8.test"
OTHER_A = "other-a@in10-r8.test"
OTHER_B = "other-b@in10-r8.test"
WF_PERMS = [*PERMS, "feature:workflows"]


def _trigger_graph(*names: str) -> dict[str, Any]:
    """A graph with one trigger node that names *names*."""
    config: dict[str, Any] = {"connections": list(names)} if names else {}
    return {"nodes": [{"id": "t1", "type": "trigger", "data": {"config": config}}],
            "edges": []}


class Users:
    """The ids of what names the connection in one org."""

    def __init__(self) -> None:
        self.apps: dict[str, str] = {}
        self.workflows: dict[str, str] = {}
        self.skills: dict[str, str] = {}


def _seed_users(p: Any, org: str, tag: str, admin: str, other: str) -> Users:
    """Four apps, two workflows and two skills in *org*, through the admin
    role. Each name carries *tag*, so a leak of the other org shows."""
    out = Users()
    with p.admin_engine.begin() as c:
        def app(name: str, manifest: dict[str, Any], scope: str, subject: str,
                owner: str) -> None:
            app_id = str(c.execute(text(
                "INSERT INTO apps (slug, name, owner_email, workspace_path, format, "
                "status, manifest, live_version, organization_id) VALUES (:s, :n, :o, '', "
                "'manifest', 'live', CAST(:m AS jsonb), 1, CAST(:org AS uuid)) RETURNING id"),
                {"s": f"in10-{uuid.uuid4().hex[:10]}", "n": name, "o": owner,
                 "m": json.dumps({"studio": 1, **manifest}), "org": org}).scalar_one())
            c.execute(text(
                "INSERT INTO app_versions (app_id, version, manifest, bundle_html, "
                "bundle_sha256, published_by, organization_id) VALUES (CAST(:a AS uuid), 1, "
                "CAST(:m AS jsonb), '', '', :o, CAST(:org AS uuid))"),
                {"a": app_id, "m": json.dumps(manifest), "o": owner, "org": org})
            c.execute(text(
                "INSERT INTO package_install (app_id, version, scope_kind, scope_subject, "
                "installed_by, organization_id) VALUES (CAST(:a AS uuid), 1, :k, :s, :o, "
                "CAST(:org AS uuid))"),
                {"a": app_id, "k": scope, "s": subject, "o": owner, "org": org})
            out.apps[name] = app_id

        app(f"Board {tag}", {"connections": ["zoho"]}, "org", "org", admin)
        app(f"Ledger {tag}", {"connections": [{"name": "zoho", "as": "org"}]}, "org", "org",
            admin)
        app(f"Private {tag}", {"connections": ["zoho"]}, "private", other, other)
        app(f"Unrelated {tag}", {"connections": ["github"]}, "org", "org", admin)

        def workflow(name: str, live: dict[str, Any], draft: dict[str, Any]) -> None:
            wid = str(uuid.uuid4())
            c.execute(text(
                "INSERT INTO workflows (id, name, owner_email, status, graph, latest_version, "
                "organization_id) VALUES (CAST(:id AS uuid), :n, :o, 'published', "
                "CAST(:g AS jsonb), 1, CAST(:org AS uuid))"),
                {"id": wid, "n": name, "o": admin, "g": json.dumps(draft), "org": org})
            c.execute(text(
                "INSERT INTO workflow_versions (workflow_id, version, serialized, graph, "
                "published_by, organization_id) VALUES (CAST(:w AS uuid), 1, '{}'::jsonb, "
                "CAST(:g AS jsonb), :o, CAST(:org AS uuid))"),
                {"w": wid, "g": json.dumps(live), "o": admin, "org": org})
            out.workflows[name] = wid

        workflow(f"Flow {tag}", _trigger_graph("zoho"), _trigger_graph())
        # Only the DRAFT names it. The live version runs, so this is no user.
        workflow(f"Draft only {tag}", _trigger_graph(), _trigger_graph("zoho"))

        def skill(name: str, owner: str) -> None:
            body = {"description": "", "instructions": "x", "connections": ["zoho"]}
            sid = str(c.execute(text(
                "INSERT INTO studio_skills (name, slug, owner_email, visibility, state, "
                "organization_id) VALUES (:n, :s, :o, 'private', 'published', "
                "CAST(:org AS uuid)) RETURNING id"),
                {"n": name, "s": f"in10-{uuid.uuid4().hex[:8]}", "o": owner,
                 "org": org}).scalar_one())
            c.execute(text(
                "INSERT INTO studio_skill_versions (skill_id, version, body, content_hash, "
                "created_by, organization_id) VALUES (CAST(:s AS uuid), 1, CAST(:b AS jsonb), "
                ":h, :o, CAST(:org AS uuid))"),
                {"s": sid, "b": json.dumps(body), "h": hashlib.sha256(name.encode()).hexdigest(),
                 "o": owner, "org": org})
            c.execute(text(
                "UPDATE studio_skills SET current_version = 1 WHERE id = CAST(:s AS uuid)"),
                {"s": sid})
            out.skills[name] = sid

        skill(f"Mine {tag}", admin)
        skill(f"Theirs {tag}", other)
    return out


@pytest.fixture
def world(ns, monkeypatch):  # noqa: F811 - a fixture
    """``ns`` of the IN-1 suite, the flag on for both orgs, cleaned after."""
    from acb_common import get_settings

    monkeypatch.setattr(get_settings(), "studio_connection_gate_orgs",
                        f"{ns.org_a},{ns.org_b}", raising=False)
    yield ns
    with ns.admin_engine.begin() as c:
        for org in (ns.org_a, ns.org_b):
            for table in ("studio_skills", "workflows", "package_install", "app_versions",
                          "apps"):
                c.execute(text(
                    f"DELETE FROM {table} WHERE organization_id = CAST(:o AS uuid)"),
                    {"o": org})


async def _users(p: Any, user: Any, row_id: str) -> Any:
    return await _call(p, user, "GET", f"/integrations/connections/{row_id}/users")


def _names(body: dict[str, Any]) -> set[tuple[str, str]]:
    return {(i["kind"], i["name"]) for i in body["items"]}


async def test_the_read_lists_the_users_of_its_own_org_only(world, app_engine) -> None:  # noqa: F811
    """Acceptance 1, 4 and 5: two apps and one workflow, by name, plus the own
    skill. The private app and skill of another member are a count. No row of
    org B reaches org A, and no row of org A reaches org B."""
    _assert_non_priv(app_engine)
    a = await _seed(world, world.org_a, "a")
    b = await _seed(world, world.org_b, "b")
    ua = _seed_users(world, world.org_a, "a", ADMIN_A, OTHER_A)
    ub = _seed_users(world, world.org_b, "b", ADMIN_B, OTHER_B)

    res = await _users(world, _user(ADMIN_A, world.org_a, WF_PERMS), f"zoho:{a.zoho_id}")
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["available"] is True and body["listable"] is True
    assert _names(body) == {("app", "Board a"), ("app", "Ledger a"), ("workflow", "Flow a"),
                            ("skill", "Mine a")}
    assert body["total"] == {"app": 3, "workflow": 1, "skill": 2}
    assert body["hidden"] == {"app": 1, "workflow": 0, "skill": 1}
    ids = {i["id"] for i in body["items"]}
    assert ua.apps["Private a"] not in ids and ua.skills["Theirs a"] not in ids
    assert not ids & (set(ub.apps.values()) | set(ub.workflows.values())
                      | set(ub.skills.values()))
    assert "Private a" not in res.text and "Theirs a" not in res.text
    assert " b\"" not in res.text and "Draft only" not in res.text

    res_b = await _users(world, _user(ADMIN_B, world.org_b, WF_PERMS), f"zoho:{b.zoho_id}")
    assert _names(res_b.json()) == {("app", "Board b"), ("app", "Ledger b"),
                                    ("workflow", "Flow b"), ("skill", "Mine b")}
    # Org B asks for the row of org A: 404, and no name of org A.
    cross = await _users(world, _user(ADMIN_B, world.org_b, WF_PERMS), f"zoho:{a.zoho_id}")
    assert cross.status_code == 404 and "Board a" not in cross.text


async def test_a_member_with_no_workflows_feature_gets_a_count(world, app_engine) -> None:  # noqa: F811
    """Acceptance 5: the workflow rule is the Workflows router gate."""
    _assert_non_priv(app_engine)
    a = await _seed(world, world.org_a, "a")
    _seed_users(world, world.org_a, "a", ADMIN_A, OTHER_A)
    body = (await _users(world, _user(ADMIN_A, world.org_a), f"zoho:{a.zoho_id}")).json()
    assert ("workflow", "Flow a") not in _names(body)
    assert body["hidden"]["workflow"] == 1 and body["total"]["workflow"] == 1


async def test_another_member_sees_counts_of_what_they_cannot_open(world, app_engine) -> None:  # noqa: F811
    """Acceptance 5 from the other side: the owner of the private app sees its
    name, and the skill of the admin is a count for them."""
    _assert_non_priv(app_engine)
    a = await _seed(world, world.org_a, "a")
    _seed_users(world, world.org_a, "a", ADMIN_A, OTHER_A)
    body = (await _users(world, _user(OTHER_A, world.org_a, WF_PERMS),
                         f"zoho:{a.zoho_id}")).json()
    assert ("app", "Private a") in _names(body) and ("skill", "Theirs a") in _names(body)
    assert ("skill", "Mine a") not in _names(body)
    assert body["hidden"] == {"app": 0, "workflow": 0, "skill": 1}


async def test_the_flag_off_reads_nothing(world, app_engine, monkeypatch) -> None:  # noqa: F811
    """Acceptance 6: off, the answer is ``available: false`` and no session."""
    from acb_common import get_settings
    from gateway.routes import integrations_connections as mod

    _assert_non_priv(app_engine)
    a = await _seed(world, world.org_a, "a")
    _seed_users(world, world.org_a, "a", ADMIN_A, OTHER_A)
    monkeypatch.setattr(get_settings(), "studio_connection_gate_orgs", world.org_b,
                        raising=False)
    opened: list[str] = []
    real = mod.tenant_session

    def counting(org: str) -> Any:
        opened.append(org)
        return real(org)

    monkeypatch.setattr(mod, "tenant_session", counting)
    res = await _users(world, _user(ADMIN_A, world.org_a, WF_PERMS), f"zoho:{a.zoho_id}")
    assert res.status_code == 200 and res.json() == {"available": False}
    assert opened == []


async def test_a_mailbox_and_a_key_row_have_no_list(world, app_engine) -> None:  # noqa: F811
    """Acceptance 7."""
    _assert_non_priv(app_engine)
    a = await _seed(world, world.org_a, "a")
    user = _user(ADMIN_A, world.org_a, WF_PERMS)
    for row_id in (f"mailbox:{a.mailbox_id}", "key:apollo", f"whatsapp:{a.wa_id}"):
        body = (await _users(world, user, row_id)).json()
        assert body["listable"] is False and body["items"] == [], row_id


async def test_an_mcp_row_lists_what_names_it(world, app_engine) -> None:  # noqa: F811
    """An MCP row is ``mcp:<name>``, and an app names it so."""
    _assert_non_priv(app_engine)
    a = await _seed(world, world.org_a, "a")
    user = _user(ADMIN_A, world.org_a, WF_PERMS)
    # The list moves the old MCP row into the registry, as the console does.
    listed = await _call(world, user, "GET", "/integrations/connections")
    assert listed.status_code == 200
    with world.admin_engine.begin() as c:
        app_id = str(c.execute(text(
            "INSERT INTO apps (slug, name, owner_email, workspace_path, format, status, "
            "manifest, organization_id) VALUES (:s, 'Tools app', :o, '', 'manifest', 'live', "
            "CAST(:m AS jsonb), CAST(:org AS uuid)) RETURNING id"),
            {"s": f"in10-{uuid.uuid4().hex[:10]}", "o": ADMIN_A, "org": world.org_a,
             "m": json.dumps({"studio": 1, "connections": [f"mcp:{a.mcp}"]})}).scalar_one())
        c.execute(text(
            "INSERT INTO package_install (app_id, version, scope_kind, scope_subject, "
            "installed_by, organization_id) VALUES (CAST(:a AS uuid), NULL, 'private', :o, "
            ":o, CAST(:org AS uuid))"), {"a": app_id, "o": ADMIN_A, "org": world.org_a})
    body = (await _users(world, user, f"mcp:{a.mcp}")).json()
    assert _names(body) == {("app", "Tools app")}
    # The same name of org B is not a row of org A.
    other = await _users(world, _user(ADMIN_B, world.org_b, WF_PERMS), f"mcp:{a.mcp}")
    assert other.status_code == 404
