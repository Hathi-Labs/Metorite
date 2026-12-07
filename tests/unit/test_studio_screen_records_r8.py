"""STU-CF-R3 B1, R8 — the core reads of a custom screen, on a real database.

Spec: ``project-docs/specs/ai_studio.md`` §14 Group R3, row R3-B1 (task 5549).
Code: ``gateway/routes/studio/invoke.py`` (the checks and ``_core_op_of``),
``gateway/routes/studio/door_op.py`` (the loopback) and
``acb_common/app_manifests`` (``SCREEN_OPS``, the screen allowlist of the
``sandbox`` rows). The hermetic half is ``test_studio_screen_sdk.py``.

The member calls the REAL gateway app through ``httpx.ASGITransport``, with
the internal bearer and the member's email (branch 1a), as the BFF does. The
door then calls the same app in the process, with the inbound headers, so the
REAL CRM and Projects routers and their rules of who sees what decide. The
suite runs on a private, phase-4-promoted catalog, as a NON-privileged role (no
superuser, no BYPASSRLS).

What it proves:

a. A member reads the deals of org A through ``core:crm.deals.list`` and
   ``core:crm.deals.get``. No deal of org B is in the list.
b. A private task of another member gives no row in ``core:projects.tasks.list``
   and the 404 of Projects on ``core:projects.tasks.get``. The member's own task
   is in the list.
c. A member with a deny override of ``feature:crm`` gets the 403 of the CRM
   router, unchanged.
d. A member of org B reads no deal of org A, by id or in a list, and gets 404
   for the package of org A. A key ``organization_id`` in the body changes
   nothing.
e. With ``STUDIO_SCREEN_SDK_ORGS`` empty, nothing is read: the door refuses
   before the app is called, and ``GET /studio/screen/me`` answers 404.
f. A calendar create is no screen op (``not_in_catalog``), and the calendar
   list reads.
g. Each call writes one ``app_audit`` row with the ``uses``, the class and
   the status of the app, and no record data.
h. ``GET /studio/screen/me`` answers the name, the email, the role and the org
   name of the session member, and no id.
i. With 120 deals of the viewer, pages 1, 2 and 3 of ``page_size`` 100 give
   each deal exactly once. The door sets ``page_size`` to 50, so the route
   counts ``page`` in pages of 50 and skips no row. The deals sit in a third
   org C, so the default page of the other tests stays small. A page size
   that the route reads loosely, such as ``"+100"``, is the 422 of the door,
   and no row comes back.
j. ``GET /studio/screen/me`` takes no org and no member from the query or a
   header. A query and headers that name org B still give the session member
   and org A.

**The mutations (R7).** Commit before each, and restore with git after. The
results of 2026-12-07 are in the report of task 5549.

* M1. ``door_op.forwarded``: forward the email of another member. The private
  task test and the audit test go red.
* M2. ``load_visible_task`` of Projects: drop its row rule. The same two go red.
* M3. ``invoke_action`` and ``actions._core_rows``: take the flag as on. Both
  flag-off tests go red.
* M4. ``screen_op`` and ``screen_ids``: let ``calendar.create`` resolve to the
  list row. The calendar test goes red. ``screen_op`` alone is caught by
  ``test_studio_screen_sdk.py``, because the catalog still refuses it here.
* M5. ``door_op._limited``: the old body, which read only the key ``limit``
  for a screen read. The paging test of i goes red, and so do the page size
  tests of ``test_studio_screen_sdk.py``.
* M6. ``door_op._screen_page``: let text that does not match the digits pass
  on unchanged. The ``"+100"`` test of i goes red, and so do the refusal
  tests of ``test_studio_screen_sdk.py``.
* M7. ``screen_sdk.screen_me``: take the org from ``?organization_id=``. The
  test of j goes red.

Run (one R8 suite at a time)::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_studio_screen_records_r8.py -v -rs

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

pytestmark = _DB_GATE

INTERNAL = "studio-screen-records-internal-token"
DOMAIN = "stucfr3.test"
OWNER = f"owner@{DOMAIN}"
PEER = f"peer@{DOMAIN}"
DENIED = f"denied@{DOMAIN}"
STRANGER = f"stranger@{DOMAIN}"
PAGER = f"pager@{DOMAIN}"
#: The deals of the viewer in org C, for the paging test (i).
MANY_DEALS = 120
AUTHOR = f"author@{DOMAIN}"

_APP_ROLE = "acb_app_stucfr3"
_APP_PW = "stucfr3_scratch_pw"

MANIFEST: dict[str, Any] = {
    "studio": 1, "id": "salespulse", "name": "Sales pulse",
    "purpose": "Read the deals and the tasks of the viewer.",
    "objects": [],
    "actions": [
        {"id": "deals", "uses": "core:crm.deals.list"},
        {"id": "deal", "uses": "core:crm.deals.get"},
        {"id": "companies", "uses": "core:crm.companies.list"},
        {"id": "tasks", "uses": "core:projects.tasks.list"},
        {"id": "task", "uses": "core:projects.tasks.get"},
        {"id": "calendar", "uses": "core:projects.calendar.list"},
        {"id": "calmake", "uses": "core:projects.calendar.create"},
    ],
}


class _Seeder:
    """Admin writes with the tenant GUC set, as ``test_studio_door_op_r8.py``."""

    def __init__(self, engine: Any, org: str) -> None:
        self.engine = engine
        self.org = org

    def one(self, sql: str, **params: Any) -> Any:
        with self.engine.begin() as c:
            c.execute(text("SELECT set_config('app.tenant_id', :t, true)"), {"t": self.org})
            row = c.execute(text(sql), params).first()
        return row[0] if row is not None else None

    def member(self, email: str, permissions: list[str], deny: tuple[str, ...] = ()) -> None:
        identity = self.one(
            "INSERT INTO user_identity (email, display_name) VALUES (:e, :n)"
            " ON CONFLICT DO NOTHING RETURNING id", e=email, n=email.split("@")[0].title())
        if identity is None:
            identity = self.one("SELECT id FROM user_identity WHERE email = :e", e=email)
        self.one("INSERT INTO org_membership (organization_id, user_id, status)"
                 " VALUES (CAST(:o AS uuid), CAST(:u AS uuid), 'active') RETURNING user_id",
                 o=self.org, u=str(identity))
        app_user = self.one(
            "INSERT INTO app_user (email, display_name, organization_id, status)"
            " VALUES (:e, :n, CAST(:o AS uuid), 'active') RETURNING id",
            e=email, n=email.split("@")[0].title(), o=self.org)
        role = self.one(
            "INSERT INTO org_role (organization_id, slug, display_name)"
            " VALUES (CAST(:o AS uuid), :s, :s) RETURNING id",
            o=self.org, s="screen-" + email.split("@")[0])
        for permission in permissions:
            self.one("INSERT INTO org_role_permission (role_id, permission)"
                     " VALUES (CAST(:r AS uuid), :p) RETURNING role_id", r=str(role), p=permission)
        self.one("INSERT INTO user_role (user_id, role_id) VALUES (CAST(:u AS uuid),"
                 " CAST(:r AS uuid)) RETURNING user_id", u=str(app_user), r=str(role))
        for permission in deny:
            self.one("INSERT INTO user_permission_override (user_id, permission, effect,"
                     " reason, set_by, organization_id) VALUES (CAST(:u AS uuid), :p, 'deny',"
                     " 'R3-B1 R8', :by, CAST(:o AS uuid)) RETURNING user_id",
                     u=str(app_user), p=permission, by=AUTHOR, o=self.org)

    def crm(self) -> None:
        """The CRM settings and the deal stages of the org."""
        from gateway.routes.crm import seed as crm_seed

        self.one("INSERT INTO crm_settings (organization_id, mode, access) VALUES "
                 "(CAST(:o AS uuid), 'native', 'everyone') RETURNING organization_id", o=self.org)
        for name, color, position, kind, is_default, probability in crm_seed.DEAL_STATUSES:
            with self.engine.begin() as c:
                c.execute(text("SELECT set_config('app.tenant_id', :t, true)"), {"t": self.org})
                c.execute(text(crm_seed._DEAL_SQL), {
                    "organization_id": self.org, "name": name, "color": color,
                    "position": position, "type": kind, "is_default": is_default,
                    "probability": probability})

    def deals(self, count: int, owner: str) -> set[str]:
        """*count* deals of *owner* in one statement, and their ids."""
        with self.engine.begin() as c:
            c.execute(text("SELECT set_config('app.tenant_id', :t, true)"), {"t": self.org})
            rows = c.execute(text(
                "INSERT INTO crm_deals (organization_id, name, status_id, amount, currency, "
                "owner_email) SELECT CAST(:o AS uuid), 'Gamma deal ' || g, (SELECT id FROM "
                "crm_deal_statuses WHERE organization_id = CAST(:o AS uuid) ORDER BY position "
                "LIMIT 1), 1000, 'INR', :w FROM generate_series(1, :n) AS g RETURNING id"),
                {"o": self.org, "w": owner, "n": count}).all()
        return {str(r[0]) for r in rows}

    def deal(self, name: str, owner: str) -> str:
        return str(self.one(
            "INSERT INTO crm_deals (organization_id, name, status_id, amount, currency, "
            "owner_email) VALUES (CAST(:o AS uuid), :n, (SELECT id FROM crm_deal_statuses "
            "WHERE organization_id = CAST(:o AS uuid) ORDER BY position LIMIT 1), 1000, "
            "'INR', :w) RETURNING id", o=self.org, n=name, w=owner))


@pytest.fixture(scope="module")
def world():
    """A private promoted catalog. Org A: an owner, a peer with a private task,
    a member with a deny of ``feature:crm``, and two deals. Org B: one member,
    one deal and one package."""
    if not _URL:
        pytest.skip("TENANT_LADDER_DATABASE_URL unset")
    admin_url = make_url(_URL)
    dedicated = f"{admin_url.database}_stucfr3"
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

    org_a, org_b, org_c = str(uuid.uuid4()), str(uuid.uuid4()), str(uuid.uuid4())
    with eng.begin() as c:
        for org, slug, name in ((org_a, "stucfr3a", "Acme Alpha"), (org_b, "stucfr3b", "Beta Co"),
                                (org_c, "stucfr3c", "Gamma Co")):
            c.execute(text("INSERT INTO organization (id, slug, display_name) "
                           "VALUES (:id, :s, :n)"), {"id": org, "s": slug, "n": name})
    a, b, gamma = _Seeder(eng, org_a), _Seeder(eng, org_b), _Seeder(eng, org_c)
    reader = ["feature:studio", "feature:crm", "feature:projects"]
    a.member(OWNER, reader)
    a.member(PEER, reader)
    a.member(DENIED, reader, deny=("feature:crm",))
    b.member(STRANGER, reader)
    gamma.member(PAGER, reader)
    a.crm()
    b.crm()
    gamma.crm()
    w = SimpleNamespace(
        admin=eng, a=org_a, b=org_b, c=org_c, dedicated=dedicated,
        many_deals=gamma.deals(MANY_DEALS, PAGER),
        deal_a=a.deal("Alpha turbine order", OWNER),
        deal_a2=a.deal("Alpha spares", PEER),
        deal_b=b.deal("Beta secret merger", STRANGER))
    w.app_dsn = admin_url.set(
        database=dedicated, username=_APP_ROLE, password=_APP_PW,
    ).render_as_string(hide_password=False)

    async def _setup() -> None:
        from acb_auth import UserContext, UserRole, build_access
        from gateway.routes.projects.personal import ensure_personal_project
        from gateway.routes.projects.tasks import create_task_in

        async with tenant_engine_scope(w.app_dsn):
            for name, org, member in (("pkg", org_a, OWNER), ("pkg_peer", org_a, PEER),
                                      ("pkg_denied", org_a, DENIED),
                                      ("pkg_b", org_b, STRANGER), ("pkg_c", org_c, PAGER)):
                async with tenant_session(org) as db:
                    made = await packages_store.create_package(
                        db, member, MANIFEST, author=packages_store.NO_HISTORY)
                setattr(w, name, made.id)
            for attr, member in (("task_mine", OWNER), ("task_hidden", PEER)):
                user = UserContext(email=member, role=UserRole.EMPLOYEE,
                                   access=build_access(reader), organization_id=org_a)
                async with tenant_session(org_a) as db:
                    project = await ensure_personal_project(db, member)
                    made = await create_task_in(
                        db, user, {"project_id": str(project.id), "created_by": member,
                                   "title": f"Private plan of {member.split('@')[0]}"}, set(), align=False)
                setattr(w, attr, str(made.row.id))

    asyncio.run(_setup())
    yield w

    eng.dispose()
    _drop_database(admin_url, dedicated)


@pytest.fixture
def live(monkeypatch, world):
    """The real gateway app, Studio, the screen SDK, the CRM and Projects on."""
    settings = get_settings()
    for name, value in (("studio_orgs", "*"), ("studio_screen_sdk_orgs", "*"),
                        ("studio_door_ops_orgs", ""), ("package_host_orgs", "")):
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


async def _in_scope(world: Any, work: Any) -> Any:
    """Run *work* in its own task, on the suite's non-privileged DSN."""
    async with tenant_engine_scope(world.app_dsn):
        return await asyncio.create_task(work())


async def _send(world: Any, who: str, method: str, path: str, body: Any = None,
                params: Any = None) -> httpx.Response:
    """One request as the member *who*: the internal bearer and the member's
    email (branch 1a), as the BFF sends it."""
    from gateway.main import app as gateway_app

    async def go() -> httpx.Response:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=gateway_app),
                                     base_url="http://gateway.test") as client:
            return await client.request(
                method, path, json=body, params=params,
                headers={"Authorization": f"Bearer {INTERNAL}", "X-User-Email": who})
    return await _in_scope(world, go)


async def _door(world: Any, who: str, pid: str, action: str, args: Any = None) -> httpx.Response:
    return await _send(world, who, "POST", f"/studio/apps/{pid}/actions/{action}",
                       {} if args is None else args)


def _audits(world: Any, pid: str) -> list[tuple[str, str, dict[str, Any]]]:
    """The audit rows of *pid*, read as the superuser, oldest first."""
    with world.admin.connect() as c:
        rows = c.execute(text(
            "SELECT organization_id::text, user_email, detail FROM app_audit "
            "WHERE app_id = CAST(:p AS uuid) AND kind = 'action' ORDER BY id"),
            {"p": pid}).all()
    return [(org, email, d if isinstance(d, dict) else json.loads(d)) for org, email, d in rows]


def _ids(result: Any) -> set[str]:
    """Each ``id`` of each row of each list in *result*, at the top level or
    one level down."""
    found: set[str] = set()

    def rows(value: Any) -> None:
        if isinstance(value, list):
            for row in value:
                if isinstance(row, dict) and isinstance(row.get("id"), str):
                    found.add(row["id"])
        elif isinstance(value, dict):
            for inner in value.values():
                if isinstance(inner, list):
                    rows(inner)

    rows(result)
    return found


class TestTheCoreReads:

    async def test_the_owner_lists_and_gets_the_deals_of_org_a(self, live):
        r = await _door(live, OWNER, live.pkg, "deals")
        assert r.status_code == 200, r.text
        got = r.json()
        assert {live.deal_a, live.deal_a2} <= _ids(got["result"])
        assert live.deal_b not in _ids(got["result"]) and "Beta" not in r.text
        one = await _door(live, OWNER, live.pkg, "deal", {"record_id": live.deal_a})
        assert one.status_code == 200, one.text
        assert "Alpha turbine order" in one.text

    async def test_the_answer_equals_the_crm_route_of_the_member(self, live):
        direct = await _send(live, OWNER, "GET", "/crm/deals")
        r = await _door(live, OWNER, live.pkg, "deals")
        assert direct.status_code == 200
        assert _ids(r.json()["result"]) == _ids(direct.json())

    async def test_a_private_task_of_another_member_is_hidden(self, live):
        r = await _door(live, OWNER, live.pkg, "tasks")
        assert r.status_code == 200, r.text
        ids = _ids(r.json()["result"])
        assert live.task_mine in ids
        assert live.task_hidden not in ids and "Private plan of peer" not in r.text
        direct = await _send(live, OWNER, "GET", f"/projects/tasks/{live.task_hidden}")
        hidden = await _door(live, OWNER, live.pkg, "task", {"task_id": live.task_hidden})
        assert direct.status_code == 404
        assert (hidden.status_code, hidden.json()) == (404, direct.json())
        mine = await _door(live, OWNER, live.pkg, "task", {"task_id": live.task_mine})
        assert mine.status_code == 200 and "Private plan of owner" in mine.text
        # The peer reads its own task through its own package.
        peer = await _door(live, PEER, live.pkg_peer, "task", {"task_id": live.task_hidden})
        assert peer.status_code == 200, peer.text

    async def test_a_crm_deny_is_the_403_of_the_crm(self, live):
        direct = await _send(live, DENIED, "GET", "/crm/deals")
        r = await _door(live, DENIED, live.pkg_denied, "deals")
        assert direct.status_code == 403
        assert (r.status_code, r.json()) == (403, direct.json())
        assert "Alpha" not in r.text

    async def test_no_row_of_org_a_reaches_org_b(self, live):
        r = await _door(live, STRANGER, live.pkg, "deals")
        assert (r.status_code, r.json()) == (404, {"detail": "Not found"})
        listed = await _door(live, STRANGER, live.pkg_b, "deals")
        assert listed.status_code == 200, listed.text
        assert _ids(listed.json()["result"]) == {live.deal_b}
        assert "Alpha" not in listed.text
        by_id = await _door(live, STRANGER, live.pkg_b, "deal", {"record_id": live.deal_a})
        assert by_id.status_code == 404 and "Alpha" not in by_id.text
        task = await _door(live, STRANGER, live.pkg_b, "task", {"task_id": live.task_mine})
        assert task.status_code == 404 and "Private plan" not in task.text
        # A key that names an org changes nothing: the org is the session.
        named = await _door(live, STRANGER, live.pkg_b, "deals", {"organization_id": live.a})
        assert named.status_code == 200
        assert _ids(named.json()["result"]) == {live.deal_b} and "Alpha" not in named.text

    async def test_a_calendar_create_is_no_screen_op_and_the_list_reads(self, live):
        r = await _door(live, OWNER, live.pkg, "calmake", {"title": "x"})
        assert (r.status_code, r.json()["detail"]["code"]) == (403, "not_in_catalog")
        # The calendar route needs its window. With none, its own 422 passes.
        bare = await _door(live, OWNER, live.pkg, "calendar")
        assert bare.status_code == 422 and "from" in bare.text
        listed = await _door(live, OWNER, live.pkg, "calendar",
                             {"from": "2026-12-01", "to": "2026-12-31"})
        assert listed.status_code == 200, listed.text
        assert "Private plan of peer" not in listed.text

    async def test_each_call_writes_one_audit_row_with_no_record_data(self, live):
        before = len(_audits(live, live.pkg))
        await _door(live, OWNER, live.pkg, "deals")
        await _door(live, OWNER, live.pkg, "task", {"task_id": live.task_hidden})
        rows = _audits(live, live.pkg)[before:]
        assert len(rows) == 2
        assert all(org == live.a and email == OWNER for org, email, _ in rows)
        details = [d for _, _, d in rows]
        assert [(d["uses"], d["class"], d["outcome"], d.get("status")) for d in details] == [
            ("core:crm.deals.list", "A", "ran", 200),
            ("core:projects.tasks.get", "A", "refused", 404)]
        assert "Alpha" not in json.dumps(details) and "Private" not in json.dumps(details)


class TestThePages:

    async def test_pages_of_100_give_each_of_120_deals_exactly_once(self, live):
        seen: list[str] = []
        for page in (1, 2, 3):
            r = await _door(live, PAGER, live.pkg_c, "deals", {"page_size": 100, "page": page})
            assert r.status_code == 200, r.text
            got = r.json()
            rows = got["result"]["rows"]
            assert got["result"]["total"] == MANY_DEALS
            assert len(rows) <= door_op.MAX_ROWS
            seen.extend(row["id"] for row in rows)
        assert len(seen) == MANY_DEALS and set(seen) == live.many_deals

    async def test_a_list_with_no_page_size_reads_50_rows(self, live):
        r = await _door(live, PAGER, live.pkg_c, "deals")
        assert r.status_code == 200, r.text
        got = r.json()
        assert len(got["result"]["rows"]) == door_op.MAX_ROWS
        assert got["result"]["total"] == MANY_DEALS and got["truncated"] is False


    @pytest.mark.parametrize("size", ["+100", " 100", "100.0", 100.5, True, 0, -1])
    async def test_a_loose_page_size_is_refused_and_reads_no_row(self, live, size):
        before = len(_audits(live, live.pkg_c))
        r = await _door(live, PAGER, live.pkg_c, "deals", {"page_size": size, "page": 1})
        assert r.status_code == 422, r.text
        detail = r.json()["detail"]
        assert (detail["code"], detail["field"]) == ("bad_args", "page_size")
        assert "Gamma deal" not in r.text and "result" not in r.json()
        rows = _audits(live, live.pkg_c)[before:]
        assert [d.get("status") for _, _, d in rows] == [None]


class TestTheFlagOff:

    async def test_with_the_flag_off_nothing_is_read(self, live, monkeypatch):
        calls: list[Any] = []

        async def _never(*a: Any, **k: Any) -> Any:
            calls.append(a)
            raise AssertionError("the flag is off, and the door called the app")

        monkeypatch.setattr(get_settings(), "studio_screen_sdk_orgs", "")
        monkeypatch.setattr(door_op, "_send", _never)
        for action, args in (("deals", None), ("deal", {"record_id": live.deal_a}),
                             ("tasks", None), ("calendar", None)):
            r = await _door(live, OWNER, live.pkg, action, args)
            assert r.status_code == 403, r.text
            assert r.json()["detail"]["code"] in ("not_in_catalog", "source_not_open")
            assert "Alpha" not in r.text
        assert calls == []

    async def test_with_the_flag_on_for_org_b_only_org_a_reads_nothing(self, live, monkeypatch):
        monkeypatch.setattr(get_settings(), "studio_screen_sdk_orgs", live.b)
        r = await _door(live, OWNER, live.pkg, "deals")
        assert r.status_code == 403 and "Alpha" not in r.text
        ok = await _door(live, STRANGER, live.pkg_b, "deals")
        assert ok.status_code == 200, ok.text

    async def test_the_me_read_is_404_with_the_flag_off(self, live, monkeypatch):
        monkeypatch.setattr(get_settings(), "studio_screen_sdk_orgs", "")
        r = await _send(live, OWNER, "GET", "/studio/screen/me")
        assert (r.status_code, r.json()) == (404, {"detail": "Not found"})


class TestTheViewer:

    async def test_me_takes_no_org_or_member_from_the_query_or_a_header(self, live):
        from gateway.main import app as gateway_app

        async def go() -> httpx.Response:
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=gateway_app),
                                         base_url="http://gateway.test") as client:
                return await client.get(
                    "/studio/screen/me",
                    params={"organization_id": live.b, "org_id": live.b, "email": STRANGER},
                    headers={"Authorization": f"Bearer {INTERNAL}", "X-User-Email": OWNER,
                             "X-Organization-Id": live.b, "X-Tenant-Id": live.b})
        r = await _in_scope(live, go)
        assert r.status_code == 200, r.text
        got = r.json()
        assert (got["email"], got["org_name"]) == (OWNER, "Acme Alpha")
        assert "Beta" not in r.text and STRANGER not in r.text

    async def test_me_names_the_session_member_and_no_id(self, live):
        r = await _send(live, OWNER, "GET", "/studio/screen/me")
        assert r.status_code == 200, r.text
        got = r.json()
        assert set(got) == {"name", "email", "role", "org_name"}
        assert (got["name"], got["email"], got["org_name"]) == ("Owner", OWNER, "Acme Alpha")
        assert live.a not in r.text and live.b not in r.text
        b = await _send(live, STRANGER, "GET", "/studio/screen/me")
        assert (b.json()["email"], b.json()["org_name"]) == (STRANGER, "Beta Co")
