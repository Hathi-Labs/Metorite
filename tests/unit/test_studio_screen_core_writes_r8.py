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
f. A key off the allowlist of the row is the 422 of the door: an org, an
   owner, an assignee (an agent or a person), a Check, a relation id, and a
   key that the CRM model drops. No task, no assignee row and no agent run.
g. An install viewer (J2a) gets ``read_only`` for each core write, live and
   in a preview, and the loopback never runs.
h. An @mention in a task description is the 422 of the door, on an update
   and on a create. The task sits in a project that PEER can see (a space of
   the owner with an ``org`` grant), and a direct PATCH with the same text
   rings PEER: that is the control. Through the door, no ``pm_notifications``
   row, no watcher row and no change of the task. Mutation M-mention (no
   mention check in ``door_op.screen_write_args``) turned both door cases red
   on 2026-12-08.

**The mutations (R7).** See the hermetic half. B2-M3b (``door_op.run`` sends
``system:internal`` as the email) turns a, b and c red. B2-M6 (the old
denylist in place of the allowlist) turns f red.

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

from tests.unit import test_studio_package_viewer_r8 as j2a
from tests.unit._crm_fakes import crm_switch_on
from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _clone_promoted_database,
    app_engine,
    promoted,
)
from tests.unit.test_mcp_edge_writes import _DB_GATE, _URL, _drop_database
from tests.unit.test_studio_screen_records_r8 import _Seeder

pytestmark = _DB_GATE

j2a_world = j2a.world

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

    @pytest.mark.parametrize("extra,field", [
        ({"assignees": ["agent:x"]}, "assignees"),
        ({"assignees": [PEER]}, "assignees"),
        ({"assignees": [STRANGER]}, "assignees"),
        ({"check_text": "echo hi"}, "check_text"),
    ])
    async def test_a_task_create_with_a_left_out_key_is_422_and_writes_nothing(
            self, live, extra, field):
        """The B2 review, P1: an assignee (an agent or a person) and a Check
        are off the allowlist. No task, no assignee row and no agent run."""
        counts = ("SELECT count(*) FROM pm_tasks", "SELECT count(*) FROM pm_task_assignees",
                  "SELECT count(*) FROM pm_agent_runs")
        before = [_one(live, q) for q in counts]
        r = await _write(live, OWNER, live.pkg, "task_add", {"values": {
            "project_id": live.project_mine, "title": "Ask someone", **extra}})
        assert r.status_code == 422, r.text
        assert (r.json()["detail"]["code"], r.json()["detail"]["field"]) == ("bad_args", field)
        assert [_one(live, q) for q in counts] == before
        assert _one(live, "SELECT count(*) FROM pm_tasks WHERE title = 'Ask someone'") == 0
        assert _audits(live, live.pkg)[-1]["outcome"] == "refused"

    @pytest.mark.parametrize("key", ["owner", "email", "updated_by", "Organization_ID",
                                     "company_id", "lead_id", "custom"])
    async def test_a_deal_update_with_an_unknown_key_is_422(self, live, key):
        """The probe P5 of the verifier: a key that the CRM model drops, or a
        relation id that the CRM does not check for the tenant."""
        r = await _write(live, OWNER, live.pkg, "deal_edit",
                         {"id": live.deal_a, "values": {"next_step": "Probe", key: "x"}})
        assert r.status_code == 422, r.text
        assert r.json()["detail"]["field"] == key
        assert _next_step(live, live.deal_a) != "Probe"


async def _api(world: Any, who: str, method: str, path: str, body: Any = None) -> httpx.Response:
    """One call of the REAL gateway app as the member *who*, with no proof:
    the call of the app's own page, not of a screen."""
    from gateway.main import app as gateway_app

    headers = {"Authorization": f"Bearer {INTERNAL}", "X-User-Email": who}

    async def go() -> httpx.Response:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=gateway_app),
                                     base_url="http://gateway.test") as client:
            return await client.request(method, path, json=body, headers=headers)

    async with tenant_engine_scope(world.app_dsn):
        return await asyncio.create_task(go())


async def _shared(world: Any) -> SimpleNamespace:
    """A space of the owner with an ``org`` grant, and a child project with two
    tasks, made through the real Projects routes. PEER sees each task. It is
    made once for the module."""
    found = getattr(world, "shared", None)
    if found is not None:
        return found
    space = await _api(world, OWNER, "POST", "/projects/nodes", {"name": "Shared desk", "lead": OWNER})
    assert space.status_code == 201, space.text
    sid = space.json()["id"]
    grant = await _api(world, OWNER, "POST", f"/projects/nodes/{sid}/grants", {"subject": "org"})
    assert grant.status_code == 201, grant.text
    child = await _api(world, OWNER, "POST", "/projects/nodes",
                       {"name": "Shared work", "parent_project_id": sid, "kind": "project"})
    assert child.status_code == 201, child.text
    pid = child.json()["id"]
    tasks = []
    for title in ("Shared control task", "Shared door task"):
        made = await _api(world, OWNER, "POST", "/projects/tasks", {"project_id": pid, "title": title})
        assert made.status_code == 201, made.text
        tasks.append(made.json()["id"])
    for tid in tasks:
        seen = await _api(world, PEER, "GET", f"/projects/tasks/{tid}")
        assert seen.status_code == 200, seen.text
    world.shared = SimpleNamespace(project=pid, control=tasks[0], door=tasks[1])
    return world.shared


def _row(world: Any, task: str) -> Any:
    """The description, the title and the last change of *task*, read as the superuser."""
    with world.admin.connect() as c:
        return tuple(c.execute(text(
            "SELECT description, title, updated_at FROM pm_tasks WHERE id = CAST(:t AS uuid)"),
            {"t": task}).one())


def _bells(world: Any, who: str) -> int:
    return _one(world, "SELECT count(*) FROM pm_notifications WHERE recipient = :r AND kind = 'mention'",
                r=who)


def _watches(world: Any, task: str, who: str) -> int:
    return _one(world, "SELECT count(*) FROM pm_task_watchers WHERE task_id = CAST(:t AS uuid) "
                "AND watcher = :w", t=task, w=who)


class TestTheMention:
    """The B2 fix review, P1, hardened (verifier P3): Projects notifies each
    @mention of a task description. A screen writes with no card, so the door
    refuses a mention before the app runs. Each task here sits in a project
    that PEER can see, so a bell would reach PEER: the control proves it."""

    async def test_a_direct_patch_with_a_mention_notifies_the_peer(self, live):
        """The control: the Projects route itself, with no door, rings PEER."""
        shared = await _shared(live)
        before = _bells(live, PEER)
        r = await _api(live, OWNER, "PATCH", f"/projects/tasks/{shared.control}",
                       {"description": f"Ask @{PEER} today"})
        assert r.status_code == 200, r.text
        assert _bells(live, PEER) == before + 1
        assert _watches(live, shared.control, PEER) == 1

    async def test_a_task_description_with_a_mention_is_422_and_notifies_no_one(self, live):
        shared = await _shared(live)
        before = (_bells(live, PEER), _one(live, "SELECT count(*) FROM pm_notifications"))
        task = _row(live, shared.door)
        r = await _write(live, OWNER, live.pkg, "task_edit", {
            "id": shared.door, "values": {"description": f"Ask @{PEER} today"}})
        assert r.status_code == 422, r.text
        assert (r.json()["detail"]["code"], r.json()["detail"]["field"]) == (
            "bad_args", "description")
        assert (_bells(live, PEER), _one(live, "SELECT count(*) FROM pm_notifications")) == before
        assert _watches(live, shared.door, PEER) == 0
        assert _row(live, shared.door) == task
        assert _audits(live, live.pkg)[-1]["outcome"] == "refused"

    async def test_a_direct_create_with_a_mention_lands(self, live):
        """The control of the create: the Projects route takes the same body. It
        rings no one on a create today (``tasks.py`` rings the mentions of a
        PATCH only). The door refuses the create anyway, so a later bell on a
        create cannot reach a screen."""
        shared = await _shared(live)
        r = await _api(live, OWNER, "POST", "/projects/tasks", {
            "project_id": shared.project, "title": "Made by hand",
            "description": f"Ask @{PEER} today"})
        assert r.status_code == 201, r.text
        assert _one(live, "SELECT description FROM pm_tasks WHERE id = CAST(:t AS uuid)",
                    t=r.json()["id"]) == f"Ask @{PEER} today"

    async def test_a_task_create_with_a_mention_is_422_and_notifies_no_one(self, live):
        shared = await _shared(live)
        before = (_bells(live, PEER), _one(live, "SELECT count(*) FROM pm_tasks"),
                  _one(live, "SELECT count(*) FROM pm_task_watchers"))
        r = await _write(live, OWNER, live.pkg, "task_add", {"values": {
            "project_id": shared.project, "title": "Made by a screen",
            "description": f"Ask @{PEER} today"}})
        assert r.status_code == 422, r.text
        assert (r.json()["detail"]["code"], r.json()["detail"]["field"]) == (
            "bad_args", "description")
        assert (_bells(live, PEER), _one(live, "SELECT count(*) FROM pm_tasks"),
                _one(live, "SELECT count(*) FROM pm_task_watchers")) == before
        assert _one(live, "SELECT count(*) FROM pm_tasks WHERE title = 'Made by a screen'") == 0
        assert _audits(live, live.pkg)[-1]["outcome"] == "refused"

    async def test_a_task_description_with_no_mention_lands(self, live):
        shared = await _shared(live)
        r = await _write(live, OWNER, live.pkg, "task_edit", {
            "id": shared.door, "values": {"description": "Ask the buyer today"}})
        assert r.status_code == 200, r.text
        assert _one(live, "SELECT description FROM pm_tasks WHERE id = CAST(:t AS uuid)",
                    t=shared.door) == "Ask the buyer today"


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


# ── J2a: an install viewer (the verifier, MEDIUM) ─────────────────────────

_VIEW_KEY = DIRECT_KEY
_J2A_PATH = "/studio/apps/x/actions/y"


@pytest.fixture
def j2a_core(j2a_world, monkeypatch):
    """The J2a world, and one more app of Owen with the core writes,
    published and installed for ``ops`` while the screen SDK is on."""
    w = j2a_world
    monkeypatch.setattr(get_settings(), "studio_direct_key", DIRECT_KEY)
    monkeypatch.setattr(get_settings(), "studio_screen_sdk_orgs", "*")
    extra = [{"id": "deal_edit", "uses": "core:crm.deals.update"},
             {"id": "task_add", "uses": "core:projects.tasks.create"}]

    async def setup() -> None:
        status, got = await j2a._call("create_package", w.a, j2a.OWEN,
                                      payload=j2a._manifest(j2a._mid(), "Desk", extra))
        assert status == 200, got
        w.core_pid = str(got["package"]["id"])
        status, got = await j2a._call("publish", w.a, j2a.OWEN, w.core_pid, payload={})
        assert status == 200, got
        status, got = await j2a._call("install_package", w.a, j2a.OWEN, w.core_pid,
                                      payload={"scope": j2a.OPS}, grants=j2a.PUBLISHER)
        assert status == 201, got

    j2a._run(w, setup)
    return w


@pytest.mark.parametrize("preview", [False, True])
def test_r8_an_install_viewer_gets_read_only_for_a_core_write(j2a_core, monkeypatch, preview):
    """J2a. Ana runs Owen's app through the group install. Each core write is
    403 ``read_only``, live and in a preview, and the loopback never runs."""
    w = j2a_core
    sent: list[Any] = []

    async def _never(*a: Any, **k: Any) -> Any:
        sent.append(a)
        raise AssertionError("a viewer reached the loopback")

    monkeypatch.setattr(door_op, "run", _never)
    for action, body in (("deal_edit", {"id": str(uuid.uuid4()), "values": {"name": "x"}}),
                         ("task_add", {"values": {"project_id": str(uuid.uuid4()),
                                                  "title": "x"}})):
        request = j2a._Request(body)
        request.headers = {direct_proof.HEADER: direct_proof.sign(
            DIRECT_KEY, j2a.ANA, "POST", _J2A_PATH)}
        if preview:
            request.query_params = {"preview": "1"}
        status, got = j2a._run(w, lambda a=action, q=request: j2a._door(
            w.a, j2a.ANA, w.core_pid, a, request=q))
        assert status == 403, got
        assert got["code"] == "read_only"
    assert sent == []
    with w.p.admin_engine.connect() as c:
        rows = c.execute(text(
            "SELECT detail FROM app_audit WHERE app_id = CAST(:p AS uuid) "
            "AND lower(user_email) = :e AND kind = 'action'"),
            {"p": w.core_pid, "e": j2a.ANA_LOW}).scalars().all()
    details = [r if isinstance(r, dict) else json.loads(r) for r in rows]
    assert [(d["reason"], d["viewer"], d["surface"]) for d in details] == [
        ("read_only", True, "screen")] * 2
