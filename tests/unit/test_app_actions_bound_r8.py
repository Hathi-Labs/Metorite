"""Task 566 S1 — app actions and the publish approval run in their own org (R8).

Code: ``gateway/routes/apps/actions.py`` (``execute_app_action`` and the three
``_run_storage_*`` helpers) and ``gateway/routes/apps/tools.py``
(``_apply_publish_review``).

**The fault.** Both opened an unbound session. ``apps``, ``app_grants``,
``app_versions`` and ``app_data`` have FORCE RLS, so as ``acb_app`` the session
saw no row. Each app action was a 404 for a person and for an agent. Each
approval of a publish changed 0 rows, and the queue said "applied".

**The fix.** Both read the bound tenant once and open
``tenant_session(<that org>)``. With none bound, an action is a 404 and an
approval raises. An approval that changes no row raises too.

**The mutations (R7).** Each one makes this suite red:

* ``_tenant_session(org)`` back to an unbound session, in any one function.
* Any one refusal of ``_apply_publish_review`` removed.
* The ``if not org`` check of ``execute_app_action`` removed.

Run::

    bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_app_actions_bound_r8.py -v -rs

Without the database every test here SKIPS. A skip is not a pass.
"""

from __future__ import annotations

import asyncio
import json
import uuid
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_auth import UserContext, UserRole
from acb_common import get_settings
from acb_common.db import TenantUnbound, bind_tenant, clear_tenant, release_tenant
from action_broker import ActionProposal, AuthorityTier, execute, register_action_handler
from fastapi import HTTPException
from gateway.routes.apps import actions, lifecycle, publish, tools
from sqlalchemy import text

from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    promoted,
)

TAG = uuid.uuid4().hex[:8]
ANA = f"ana.{TAG}@actions566.test"
BEN = f"ben.{TAG}@actions566.test"
AGENT = UserContext(email=f"agent-{TAG}", role=UserRole.AGENT)

MANIFEST = {"scopes": [], "actions": [
    {"name": "list_notes", "kind": "storage.list", "table": "notes"},
    {"name": "get_note", "kind": "storage.get", "table": "notes"},
    {"name": "set_note", "kind": "storage.set", "table": "notes"},
]}


def _run(world: Any, org: str | None, call: Any) -> Any:
    """Run ``call()`` as the app role, bound to *org*, or unbound for None."""
    async def go() -> Any:
        async with tenant_engine_scope(
                world.p.app_url.render_as_string(hide_password=False)):
            tok = bind_tenant(org) if org else clear_tenant()
            try:
                return await call()
            finally:
                release_tenant(tok)
    return asyncio.run(go())


@pytest.fixture
def world(promoted, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):  # noqa: F811
    """One live app in each org. An agent has a view grant on each."""
    monkeypatch.setattr(get_settings(), "custom_apps_root", str(tmp_path / "apps"))
    for mod in (lifecycle, publish):  # the activity feed is Redis
        monkeypatch.setattr(mod, "publish_app_activity", lambda *a, **k: None)
    w = SimpleNamespace(p=promoted, a=promoted.org_a, b=promoted.org_b, apps={})
    for org, member, name in ((w.a, ANA, f"Act A {TAG}"), (w.b, BEN, f"Act B {TAG}")):
        user = UserContext(email=member, role=UserRole.EMPLOYEE)
        detail = _run(w, org, lambda n=name, u=user: lifecycle.create_app(
            lifecycle.AppCreate(name=n), user=u))
        out = _run(w, org, lambda s=detail.slug, u=user: publish.publish_app(
            s, publish.PublishRequest(notes="one"), user=u))
        assert out["review"] == "auto", out
        with promoted.admin_engine.begin() as c:
            app_id = str(c.execute(text(
                "SELECT id FROM apps WHERE slug = :s AND organization_id = CAST(:o AS uuid)"),
                {"s": detail.slug, "o": org}).scalar_one())
            c.execute(text(
                "UPDATE app_versions SET manifest = CAST(:m AS jsonb) "
                "WHERE app_id = CAST(:id AS uuid)"), {"m": json.dumps(MANIFEST), "id": app_id})
            c.execute(text(
                "INSERT INTO app_grants (app_id, subject, role, granted_by, organization_id) "
                "VALUES (CAST(:id AS uuid), :s, 'use', :by, CAST(:o AS uuid))"),
                {"id": app_id, "s": f"agent:{AGENT.email}", "by": member, "o": org})
        w.apps[org] = SimpleNamespace(slug=detail.slug, id=app_id, user=user)
    yield w
    with promoted.admin_engine.begin() as c:
        ids = {"ids": [x.id for x in w.apps.values()]}
        c.execute(text("DELETE FROM app_audit WHERE app_id = ANY(CAST(:ids AS uuid[]))"), ids)
        c.execute(text("DELETE FROM apps WHERE id = ANY(CAST(:ids AS uuid[]))"), ids)


def _act(world: Any, org: str | None, slug: str, name: str, args: dict[str, Any],
         user: UserContext) -> Any:
    return _run(world, org, lambda: actions.execute_app_action(slug, name, args, user))


def _data(world: Any) -> list[tuple[str, str]]:
    """Every row of ``app_data`` of the two apps, as the superuser: org and app."""
    with world.p.admin_engine.connect() as c:
        return [(str(r[0]), str(r[1])) for r in c.execute(text(
            "SELECT organization_id, app_id FROM app_data "
            "WHERE app_id = ANY(CAST(:ids AS uuid[])) ORDER BY updated_at"),
            {"ids": [x.id for x in world.apps.values()]})]


@_DB_GATE
@pytest.mark.parametrize("caller", ["person", "agent"])
def test_r8_an_action_writes_and_reads_the_data_of_its_own_app(world, caller: str) -> None:
    for org, app in world.apps.items():
        user = app.user if caller == "person" else AGENT
        value = {"org": org}
        assert _act(world, org, app.slug, "set_note", {"key": "k", "value": value}, user) == {
            "result": {"key": "k", "value": value}}
        assert _act(world, org, app.slug, "get_note", {"key": "k"}, user) == {
            "result": {"key": "k", "value": value}}
        assert _act(world, org, app.slug, "list_notes", {}, user) == {
            "result": [{"key": "k", "value": value}]}
    assert _data(world) == [(org, app.id) for org, app in world.apps.items()]


@_DB_GATE
def test_r8_the_app_of_another_org_is_a_404(world) -> None:
    app = world.apps[world.a]
    for user in (app.user, AGENT):
        with pytest.raises(HTTPException) as exc:
            _act(world, world.b, app.slug, "set_note", {"key": "k", "value": 1}, user)
        assert exc.value.status_code == 404
    assert _data(world) == []


@_DB_GATE
def test_r8_with_no_bound_tenant_an_action_is_a_404(world) -> None:
    app = world.apps[world.a]
    with pytest.raises(HTTPException) as exc:
        _act(world, None, app.slug, "list_notes", {}, app.user)
    assert exc.value.status_code == 404


# ── The approval of a publish ─────────────────────────────────────────────


def _pending(world: Any, org: str) -> ActionProposal:
    """Version 2 of the app of *org* waits for a review."""
    app = world.apps[org]
    out = _run(world, org, lambda: publish.publish_app(
        app.slug, publish.PublishRequest(notes="two"), user=app.user))
    assert out["version"] == 2, out
    with world.p.admin_engine.begin() as c:
        c.execute(text("UPDATE app_versions SET review_status = 'pending' "
                       "WHERE app_id = CAST(:id AS uuid) AND version = 2"), {"id": app.id})
        c.execute(text("UPDATE apps SET live_version = 1 WHERE id = CAST(:id AS uuid)"),
                  {"id": app.id})
    return _proposal(app.id, 2)


def _proposal(app_id: str, version: int) -> ActionProposal:
    return ActionProposal(id=str(uuid.uuid4()),
        actor="app:x", action="app.publish_review", target="app:x",
        payload={"app_id": app_id, "version": version, "visibility": "org",
                 "visibility_before": "private"},
        authority=AuthorityTier.SUGGEST, destructive=True)


def _state(world: Any, app_id: str) -> tuple[int, str, str]:
    with world.p.admin_engine.connect() as c:
        return tuple(c.execute(text(
            "SELECT a.live_version, a.visibility, v.review_status FROM apps a "
            "JOIN app_versions v ON v.app_id = a.id AND v.version = 2 "
            "WHERE a.id = CAST(:id AS uuid)"), {"id": app_id}).one())


@_DB_GATE
def test_r8_an_approval_makes_the_version_live(world) -> None:
    proposal = _pending(world, world.a)
    app = world.apps[world.a]
    assert _state(world, app.id) == (1, "private", "pending")
    out = _run(world, world.a, lambda: tools._apply_publish_review(proposal))
    assert out["review_status"] == "approved"
    assert _state(world, app.id) == (2, "org", "approved")


@_DB_GATE
def test_r8_an_approval_in_another_org_changes_nothing_and_fails(world) -> None:
    proposal = _pending(world, world.a)
    app = world.apps[world.a]
    assert _refused_by(world, world.b, proposal)
    with pytest.raises(tools.ToolExecutionError):  # no org at all is a fault
        _run(world, None, lambda: tools._apply_publish_review(proposal))
    assert _state(world, app.id) == (1, "private", "pending")


@_DB_GATE
def test_r8_an_approval_of_a_missing_version_does_not_move_the_app(world) -> None:
    """The app row alone would match. Neither row may move."""
    _pending(world, world.a)
    app = world.apps[world.a]
    assert _refused_by(world, world.a, _proposal(app.id, 99))
    assert _state(world, app.id) == (1, "private", "pending")


@_DB_GATE
@pytest.mark.parametrize("change", [
    "UPDATE apps SET status = 'archived' WHERE id = CAST(:id AS uuid)",
    "UPDATE apps SET live_version = 3 WHERE id = CAST(:id AS uuid)",
    "UPDATE apps SET visibility = 'people' WHERE id = CAST(:id AS uuid)",
    "UPDATE app_versions SET review_status = 'approved' "
    "WHERE app_id = CAST(:id AS uuid) AND version = 2",
], ids=["archived", "newer-live", "sharing-changed", "not-pending"])
def test_r8_a_stale_approval_changes_nothing(world, change: str) -> None:
    """The owner acts between the publish and the approval, and the owner wins."""
    proposal = _pending(world, world.a)
    app = world.apps[world.a]
    with world.p.admin_engine.begin() as c:
        c.execute(text(change), {"id": app.id})
    before = (_state(world, app.id), _status(world, app.id))
    assert _refused_by(world, world.a, proposal)
    assert (_state(world, app.id), _status(world, app.id)) == before


def _refused_by(world: Any, org: str, proposal: Any) -> bool:
    """The real broker runs the handler, so the approver reads the reason."""
    # Another test file can clear the handlers of this process.
    register_action_handler("app.publish_review", tools._apply_publish_review)
    out = _run(world, org, lambda: execute(proposal))
    return out["ok"] is False and out["error"].endswith(".")


def _status(world: Any, app_id: str) -> str:
    with world.p.admin_engine.connect() as c:
        return str(c.execute(text("SELECT status FROM apps WHERE id = CAST(:id AS uuid)"),
                             {"id": app_id}).scalar_one())


def test_the_seam_still_refuses_an_unbound_session() -> None:
    """The 404 above rests on ``tenant_session`` raising for no tenant."""
    async def go() -> None:
        tok = clear_tenant()
        try:
            async with actions._tenant_session():
                pass
        finally:
            release_tenant(tok)
    with pytest.raises(TenantUnbound):
        asyncio.run(go())
