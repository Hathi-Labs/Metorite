"""STU-CF-R3 B2, R8 — the core writes of a custom screen, on a real database.

Spec: ``project-docs/specs/ai_studio.md`` §14 Group R3, row R3-B2 (task 5549).
Code: ``gateway/routes/studio/invoke.py`` (``_core_write_refusal``,
``_core_op_of`` and ``_run_door_op``), ``gateway/routes/studio/door_op.py``
(``screen_write_args`` and the loopback) and ``acb_common/app_manifests``
(``SCREEN_WRITE_OPS``). The hermetic half is ``test_studio_screen_core_writes.py``.

The member calls the REAL gateway app through ``httpx.ASGITransport``, with
the internal bearer, the member's email and the proof of the BFF, as the BFF
sends a call after a click. The door then calls the same app in the process,
with the inbound identity headers and no proof, so the REAL CRM and Projects
routers decide. The suite runs on a private, phase-4-promoted catalog, as a
NON-privileged role (no superuser, no BYPASSRLS), with two orgs.

What it proves:

a. A member with a deny of ``feature:projects`` gets the 403 of Projects on a
   task update. Nothing is written, and the audit row holds ``outcome:
   refused``. Projects has no edit right of its own inside a project: a
   member who cannot see the task gets the 404 of Projects (R5), and the same
   holds.
b. A member of org B gets 404 on a deal update of org A, through the package
   of org B and through the package of org A. Nothing is written.
c. A deal update by the owner lands, with ONE audit row that says ``ran``.
d. A task create lands in a project that the viewer may edit, in the org of
   the session, with ``created_by`` the viewer.
e. With ``STUDIO_SCREEN_SDK_ORGS`` off, nothing is written and the app is not
   called. With no proof (no click), nothing is written.
f. A key that names an org or an owner is the 422 of the door, and an
   assignee of another org is the refusal of Projects. Nothing is written.

**The mutations (R7).** See the hermetic half. B2-M3 (``door_op.forwarded``
sends the email of the owner of org A) turns b and a red. B2-M5 (no flag
check) turns e red.

Run (one R8 suite at a time)::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_studio_screen_core_writes_r8.py -v -rs

Without the database every test here SKIPS, and the run reads green. A skip
is not a pass.
"""
from __future__ import annotations

import asyncio
import json
import uuid
from types import SimpleNamespace
from typing import Any

import httpx
import pytest

from tests.unit.r8_roles import alter_role

pytest.importorskip("sqlalchemy")

from acb_auth import access as access_module
from acb_auth import direct_proof
from acb_auth.access import invalidate as invalidate_access
from acb_common import get_settings
from acb_common.db import tenant_session
from gateway.routes.studio import door_op
from gateway.studio import packages_store
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from tests.unit._crm_fakes import crm_switch_on
from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_h3_rls_promotion_rehearsal import _clone_promoted_database
from tests.unit.test_mcp_edge_writes import _DB_GATE, _URL, _drop_database
from tests.unit.test_studio_screen_records_r8 import _Seeder

pytestmark = _DB_GATE

INTERNAL = "studio-screen-core-writes-internal-token"
DIRECT_KEY = "r8-screen-core-writes-key-" + "k" * 30
DOMAIN = "stucfb2.test"
OWNER = f"owner@{DOMAIN}"
PEER = f"peer@{DOMAIN}"
NOPROJ = f"noproj@{DOMAIN}"
STRANGER = f"stranger@{DOMAIN}"

_APP_ROLE = "acb_app_stucfb2"
_APP_PW = "stucfb2_scratch_pw"

MANIFEST: dict[str, Any] = {
    "studio": 1, "id": "dealdesk", "name": "Deal desk",
    "purpose": "Change the deals and the tasks of the viewer.",
    "objects": [],
    "actions": [
        {"id": "deal_edit", "uses": "core:crm.deals.update"},
        {"id": "task_add", "uses": "core:projects.tasks.create"},
        {"id": "task_edit", "uses": "core:projects.tasks.update"},
        {"id": "deal_add", "uses": "core:crm.deals.create"},
    ],
}


@pytest.fixture(scope="module")
def world():
    """A private promoted catalog. Org A: an owner with a deal and a task, a
    peer with a private task, and a member with a deny of
    ``feature:projects``. Org B: one member and one deal. Each member has one
    package of :data:`MANIFEST`."""
    if not _URL:
        pytest.skip("TENANT_LADDER_DATABASE_URL unset")
    admin_url = make_url(_URL)
    dedicated = f"{admin_url.database}_stucfb2"
    _clone_promoted_database(admin_url, dedicated)
    ded_admin_url = admin_url.set(database=dedicated)
    eng = create_engine(ded_admin_url, future=True)
    with create_engine(ded_admin_url, isolation_level="AUTOCOMMIT").connect() as c:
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
        c.execute(text(f"GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA public TO {_APP_ROLE}"))

    org_a, org_b = str(uuid.uuid4()), str(uuid.uuid4())
    with eng.begin() as c:
        for org, slug, name in ((org_a, "stucfb2a", "Acme Alpha"), (org_b, "stucfb2b", "Beta Co")):
            c.execute(text("INSERT INTO organization (id, slug, display_name) "
                           "VALUES (:id, :s, :n)"), {"id": org, "s": slug, "n": name})
    a, b = _Seeder(eng, org_a), _Seeder(eng, org_b)
    member = ["feature:studio", "feature:crm", "feature:projects"]
    a.member(OWNER, member)
    a.member(PEER, member)
    a.member(NOPROJ, member, deny=("feature:projects",))
    b.member(STRANGER, member)
    a.crm()
    b.crm()
    w = SimpleNamespace(
        admin=eng, a=org_a, b=org_b, dedicated=dedicated,
        deal_a=a.deal("Alpha turbine order", OWNER),
        deal_b=b.deal("Beta secret merger", STRANGER))
    w.app_dsn = admin_url.set(
        database=dedicated, username=_APP_ROLE, password=_APP_PW,
    ).render_as_string(hide_password=False)

    async def _setup() -> None:
        from acb_auth import UserContext, UserRole, build_access
        from gateway.routes.projects.personal import ensure_personal_project
        from gateway.routes.projects.tasks import create_task_in

        async with tenant_engine_scope(w.app_dsn):
            for name, org, who in (("pkg", org_a, OWNER), ("pkg_noproj", org_a, NOPROJ),
                                   ("pkg_b", org_b, STRANGER)):
                async with tenant_session(org) as db:
                    made = await packages_store.create_package(
                        db, who, MANIFEST, author=packages_store.NO_HISTORY)
                setattr(w, name, made.id)
            for attr, who in (("task_mine", OWNER), ("task_hidden", PEER)):
                user = UserContext(email=who, role=UserRole.EMPLOYEE,
                                   access=build_access(member), organization_id=org_a)
                async with tenant_session(org_a) as db:
                    project = await ensure_personal_project(db, who)
                    made = await create_task_in(
                        db, user, {"project_id": str(project.id), "created_by": who,
                                   "title": f"Plan of {who.split('@')[0]}"}, set(), align=False)
                setattr(w, attr, str(made.row.id))
                setattr(w, attr.replace("task", "project"), str(project.id))

    asyncio.run(_setup())
    yield w

    eng.dispose()
    _drop_database(admin_url, dedicated)


@pytest.fixture
def live(monkeypatch, world):
    """The real gateway app, Studio, the screen SDK, a direct key, the CRM and
    Projects on."""
    settings = get_settings()
    for name, value in (("studio_orgs", "*"), ("studio_screen_sdk_orgs", "*"),
                        ("studio_door_ops_orgs", ""), ("package_host_orgs", ""),
                        ("studio_direct_key", DIRECT_KEY)):
        monkeypatch.setattr(settings, name, value, raising=False)
    crm_switch_on(monkeypatch, "*")
    monkeypatch.setenv("GATEWAY_INTERNAL_TOKEN", INTERNAL)
    monkeypatch.setenv("IDENTITY_CUTOVER", "1")
    monkeypatch.setenv("ALLOWED_EMAIL_DOMAIN", DOMAIN)
    monkeypatch.delenv("GATEWAY_TRUST_UNVERIFIED_SSO_HEADERS", raising=False)
    monkeypatch.delenv("ACCESS_LEGACY_FALLBACK", raising=False)
    monkeypatch.setattr(access_module, "_tables_missing", False)
    invalidate_access()
    try:
        yield world
    finally:
        invalidate_access()


async def _write(world: Any, who: str, pid: str, action: str, body: Any, *,
                 signed: bool = True) -> httpx.Response:
    """One core write as the member *who*: the internal bearer, the member's
    email (branch 1a) and, when *signed*, the proof of the BFF for the path."""
    from gateway.main import app as gateway_app

    path = f"/studio/apps/{pid}/actions/{action}"
    headers = {"Authorization": f"Bearer {INTERNAL}", "X-User-Email": who}
    if signed:
        headers[direct_proof.HEADER] = direct_proof.sign(DIRECT_KEY, who, "POST", path)

    async def go() -> httpx.Response:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=gateway_app),
                                     base_url="http://gateway.test") as client:
            return await client.post(path, json=body, headers=headers)

    async with tenant_engine_scope(world.app_dsn):
        return await asyncio.create_task(go())


def _one(world: Any, sql: str, **params: Any) -> Any:
    """One value, read as the superuser."""
    with world.admin.connect() as c:
        row = c.execute(text(sql), params).first()
    return row[0] if row is not None else None


def _next_step(world: Any, deal: str) -> Any:
    return _one(world, "SELECT next_step FROM crm_deals WHERE id = CAST(:d AS uuid)", d=deal)


def _title(world: Any, task: str) -> Any:
    return _one(world, "SELECT title FROM pm_tasks WHERE id = CAST(:t AS uuid)", t=task)


def _audits(world: Any, pid: str) -> list[dict[str, Any]]:
    """The audit details of *pid*, read as the superuser, oldest first."""
    with world.admin.connect() as c:
        rows = c.execute(text(
            "SELECT detail FROM app_audit WHERE app_id = CAST(:p AS uuid) AND kind = 'action' "
            "ORDER BY id"), {"p": pid}).all()
    return [d if isinstance(d, dict) else json.loads(d) for (d,) in rows]


class TestTheRefusals:

    async def test_a_task_update_without_the_right_is_the_403_of_projects(self, live):
        before = len(_audits(live, live.pkg_noproj))
        r = await _write(live, NOPROJ, live.pkg_noproj, "task_edit",
                         {"id": live.task_mine, "values": {"title": "Taken over"}})
        assert r.status_code == 403, r.text
        assert r.json()["detail"]["code"] == "app_refused" and "Plan of" not in r.text
        assert _title(live, live.task_mine) == "Plan of owner"
        rows = _audits(live, live.pkg_noproj)[before:]
        assert [(d["uses"], d["outcome"], d["reason"], d["status"], d["surface"])
                for d in rows] == [
            ("core:projects.tasks.update", "refused", "app_refused", 403, "screen")]

    async def test_a_task_update_of_a_task_the_member_cannot_see_is_the_404(self, live):
        before = len(_audits(live, live.pkg))
        r = await _write(live, OWNER, live.pkg, "task_edit",
                         {"id": live.task_hidden, "values": {"title": "Taken over"}})
        assert r.status_code == 404, r.text
        assert "Plan of peer" not in r.text
        assert _title(live, live.task_hidden) == "Plan of peer"
        rows = _audits(live, live.pkg)[before:]
        assert [(d["outcome"], d["status"]) for d in rows] == [("refused", 404)]

    async def test_a_member_of_org_b_cannot_update_a_deal_of_org_a(self, live):
        r = await _write(live, STRANGER, live.pkg_b, "deal_edit",
                         {"id": live.deal_a, "values": {"next_step": "Stolen"}})
        assert r.status_code == 404, r.text
        assert "Alpha" not in r.text
        assert _next_step(live, live.deal_a) is None
        # The package of org A names nothing for a member of org B.
        named = await _write(live, STRANGER, live.pkg, "deal_edit",
                             {"id": live.deal_a, "values": {"next_step": "Stolen"}})
        assert (named.status_code, named.json()) == (404, {"detail": "Not found"})
        assert _next_step(live, live.deal_a) is None

    async def test_no_click_writes_nothing(self, live):
        r = await _write(live, OWNER, live.pkg, "deal_edit",
                         {"id": live.deal_a, "values": {"next_step": "No click"}}, signed=False)
        assert r.status_code == 403 and r.json()["detail"]["code"] == "approval_required"
        assert _next_step(live, live.deal_a) != "No click"

    async def test_a_deal_create_is_no_screen_write(self, live):
        before = _one(live, "SELECT count(*) FROM crm_deals")
        r = await _write(live, OWNER, live.pkg, "deal_add", {"values": {"name": "New"}})
        assert r.status_code == 403 and r.json()["detail"]["code"] == "not_in_catalog"
        assert _one(live, "SELECT count(*) FROM crm_deals") == before

    @pytest.mark.parametrize("key", ["organization_id", "owner_email", "created_by"])
    async def test_a_key_that_names_an_org_or_an_owner_writes_nothing(self, live, key):
        value = live.b if key == "organization_id" else STRANGER
        r = await _write(live, OWNER, live.pkg, "deal_edit",
                         {"id": live.deal_a, "values": {"next_step": "Moved", key: value}})
        assert r.status_code == 422, r.text
        assert r.json()["detail"]["field"] == key
        assert _next_step(live, live.deal_a) != "Moved"
        assert _one(live, "SELECT owner_email FROM crm_deals WHERE id = CAST(:d AS uuid)",
                    d=live.deal_a) == OWNER

    async def test_an_assignee_of_another_org_is_refused_by_projects(self, live):
        before = _one(live, "SELECT count(*) FROM pm_tasks")
        r = await _write(live, OWNER, live.pkg, "task_add", {"values": {
            "project_id": live.project_mine, "title": "Ask Beta", "assignees": [STRANGER]}})
        assert 400 <= r.status_code < 500, r.text
        assert r.json()["detail"]["code"] == "app_refused"
        assert _one(live, "SELECT count(*) FROM pm_tasks") == before


class TestTheWrites:

    async def test_the_owner_updates_a_deal_and_one_row_says_ran(self, live):
        before = len(_audits(live, live.pkg))
        r = await _write(live, OWNER, live.pkg, "deal_edit",
                         {"id": live.deal_a, "values": {"next_step": "Call the buyer"}})
        assert r.status_code == 200, r.text
        got = r.json()
        assert got["result"]["id"] == live.deal_a
        assert got["result"]["next_step"] == "Call the buyer"
        assert _next_step(live, live.deal_a) == "Call the buyer"
        rows = _audits(live, live.pkg)[before:]
        assert rows == [{"action": "deal_edit", "uses": "core:crm.deals.update", "class": "B",
                         "outcome": "ran", "surface": "screen", "status": 200,
                         "record_id": live.deal_a}]
        assert "Call the buyer" not in json.dumps(rows)

    async def test_a_task_create_lands_in_a_project_the_viewer_may_edit(self, live):
        r = await _write(live, OWNER, live.pkg, "task_add", {"values": {
            "project_id": live.project_mine, "title": "Send the quote"}})
        assert r.status_code == 200, r.text
        made = r.json()["result"]["id"]
        with live.admin.connect() as c:
            row = c.execute(text(
                "SELECT organization_id::text, created_by, title, project_id::text FROM pm_tasks "
                "WHERE id = CAST(:t AS uuid)"), {"t": made}).first()
        assert tuple(row) == (live.a, OWNER, "Send the quote", live.project_mine)
        assert _audits(live, live.pkg)[-1]["record_id"] == made

    async def test_a_task_create_in_a_project_the_viewer_cannot_see_writes_nothing(self, live):
        before = _one(live, "SELECT count(*) FROM pm_tasks")
        r = await _write(live, OWNER, live.pkg, "task_add", {"values": {
            "project_id": live.project_hidden, "title": "Sneak in"}})
        assert r.status_code == 404, r.text
        assert _one(live, "SELECT count(*) FROM pm_tasks") == before

    async def test_the_owner_updates_a_task_of_its_own(self, live):
        r = await _write(live, OWNER, live.pkg, "task_edit",
                         {"id": live.task_mine, "values": {"title": "Plan of owner"}})
        assert r.status_code == 200, r.text
        assert _title(live, live.task_mine) == "Plan of owner"


class TestTheFlagOff:

    async def test_with_the_flag_off_nothing_is_written(self, live, monkeypatch):
        calls: list[Any] = []

        async def _never(*a: Any, **k: Any) -> Any:
            calls.append(a)
            raise AssertionError("the flag is off, and the door called the app")

        monkeypatch.setattr(get_settings(), "studio_screen_sdk_orgs", "")
        monkeypatch.setattr(door_op, "_send", _never)
        before = _one(live, "SELECT count(*) FROM pm_tasks")
        for action, body in (
                ("deal_edit", {"id": live.deal_a, "values": {"next_step": "Flag off"}}),
                ("task_add", {"values": {"project_id": live.project_mine, "title": "Off"}}),
                ("task_edit", {"id": live.task_mine, "values": {"title": "Off"}})):
            r = await _write(live, OWNER, live.pkg, action, body)
            assert r.status_code == 403, r.text
            assert r.json()["detail"]["code"] in ("not_in_catalog", "source_not_open")
        assert calls == []
        assert _next_step(live, live.deal_a) != "Flag off"
        assert _title(live, live.task_mine) == "Plan of owner"
        assert _one(live, "SELECT count(*) FROM pm_tasks") == before
