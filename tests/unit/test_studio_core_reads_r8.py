"""STU BRAIN-8a (task 6541), R8: a Studio app reads CRM and Projects as the viewer.

Spec: ``project-docs/specs/ai_studio_rows/BRAIN-8a.md``. The seeder and the
calls are those of ``test_studio_door_op_r8.py``: the REAL gateway app through
``httpx.ASGITransport``, on a private promoted catalog, as a role with no
superuser right and no BYPASSRLS.

Run (one R8 suite at a time)::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_studio_core_reads_r8.py -v -rs

Without the database every test SKIPS. A skip is not a pass.
"""
from __future__ import annotations

import asyncio
import json
import uuid
from types import SimpleNamespace
from typing import Any

import pytest

from tests.unit.r8_roles import alter_role

pytest.importorskip("sqlalchemy")

import gateway.routes.crm
import gateway.routes.projects  # noqa: F401
from acb_auth import access as access_module
from acb_auth.access import invalidate as invalidate_access
from acb_common import get_settings
from acb_common.db import tenant_session
from gateway.studio import packages_store
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_h3_rls_promotion_rehearsal import _clone_promoted_database
from tests.unit.test_mcp_edge_writes import _DB_GATE, _URL, _drop_database
from tests.unit.test_studio_door_op_r8 import INTERNAL, _audits, _door, _Seeder, _send
from tests.unit.test_studio_draft_live_r8 import go_live

pytestmark = _DB_GATE

DOMAIN = "stubrain8.test"
OWNER, VIEWER, NOCRM, STRANGER, LONG = (
    f"{n}@{DOMAIN}" for n in ("owner", "viewer", "nocrm", "stranger", "long"))
_ROLE, _PW = "acb_app_stubrain8", "stubrain8_scratch_pw"

MANIFEST: dict[str, Any] = {
    "studio": 1, "id": "claims", "name": "Claims", "purpose": "Read deals and tasks.",
    "objects": [],
    "actions": [{"id": "deal", "uses": "crm.get_deal"}, {"id": "deals", "uses": "crm.list_deals"},
                {"id": "task", "uses": "projects.get_task"},
                {"id": "tasks", "uses": "projects.list_tasks"}],
    # BRAIN-8b-2: two table views of core lists. ``go_live`` publishes them.
    "views": [{"id": "deals", "block": "table", "source": {"action": "deals"},
               "columns": ["name", "status_name", "amount", "owner_email"]},
              {"id": "tasks", "block": "table", "source": {"action": "tasks"},
               "columns": ["task_number", "title", "status_category", "due_at"]}],
}


def _deal(s: _Seeder, name: str) -> str:
    stage = s.one("INSERT INTO crm_deal_statuses (organization_id, name, type, position,"
                  " probability) VALUES (CAST(:o AS uuid), :n, 'ongoing', 600, 50)"
                  " RETURNING id", o=s.org, n=f"Stage {uuid.uuid4().hex[:6]}")
    return str(s.one("INSERT INTO crm_deals (organization_id, name, status_id, amount)"
                     " VALUES (CAST(:o AS uuid), :n, CAST(:s AS uuid), 12000) RETURNING id",
                     o=s.org, n=name, s=str(stage)))


def _task(s: _Seeder, email: str, title: str, number: int) -> str:
    """A task in a project that only *email* can open."""
    project = str(s.one("INSERT INTO pm_projects (organization_id, name, created_by,"
                        " owns_statuses) VALUES (CAST(:o AS uuid), :n, :e, true) RETURNING id",
                        o=s.org, n=f"Board {number}", e=email))
    lane = str(s.one("INSERT INTO pm_task_statuses (organization_id, project_id, name, category,"
                     " position) VALUES (CAST(:o AS uuid), CAST(:p AS uuid), 'To do', 'todo', 10)"
                     " RETURNING id", o=s.org, p=project))
    s.one("INSERT INTO pm_project_grants (organization_id, project_id, subject, created_by)"
          " VALUES (CAST(:o AS uuid), CAST(:p AS uuid), :s, :e) RETURNING project_id",
          o=s.org, p=project, s=email, e=email)
    return str(s.one("INSERT INTO pm_tasks (organization_id, project_id, root_project_id,"
                     " task_number, status_id, title, created_by) VALUES (CAST(:o AS uuid),"
                     " CAST(:p AS uuid), CAST(:p AS uuid), :n, CAST(:l AS uuid), :t, :e)"
                     " RETURNING id", o=s.org, p=project, n=number, l=lane, t=title, e=email))


@pytest.fixture(scope="module")
def world():
    if not _URL:
        pytest.skip("TENANT_LADDER_DATABASE_URL unset")
    admin_url = make_url(_URL)
    dedicated = f"{admin_url.database}_stubrain8"
    _clone_promoted_database(admin_url, dedicated)
    url = admin_url.set(database=dedicated)
    eng = create_engine(url, future=True)
    with create_engine(url, isolation_level="AUTOCOMMIT").connect() as c:
        c.execute(text(f"DO $$ BEGIN IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname='{_ROLE}')"
                       f" THEN CREATE ROLE {_ROLE} LOGIN; END IF; END $$;"))
        alter_role(c, f"ALTER ROLE {_ROLE} WITH LOGIN PASSWORD '{_PW}' "
                      "NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS INHERIT")
        for grant in (f'CONNECT ON DATABASE "{dedicated}"', "USAGE ON SCHEMA public",
                      "SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public",
                      "USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public",
                      "EXECUTE ON ALL FUNCTIONS IN SCHEMA public"):
            c.execute(text(f"GRANT {grant} TO {_ROLE}"))
    org_a, org_b = str(uuid.uuid4()), str(uuid.uuid4())
    with eng.begin() as c:
        for org, slug in ((org_a, "stubrain8a"), (org_b, "stubrain8b")):
            c.execute(text("INSERT INTO organization (id, slug, display_name)"
                           " VALUES (:id, :s, :s)"), {"id": org, "s": slug})
    a, b = _Seeder(eng, org_a), _Seeder(eng, org_b)
    full = ["feature:studio", "feature:crm", "feature:projects"]
    a.member(OWNER, full)
    a.member(VIEWER, full)
    a.member(LONG, full)
    a.member(NOCRM, ["feature:studio", "feature:projects"])
    b.member(STRANGER, full)
    for s in (a, b):
        s.one("INSERT INTO crm_settings (organization_id, access) VALUES (CAST(:o AS uuid),"
              " 'everyone') ON CONFLICT (organization_id) DO UPDATE SET access = 'everyone'"
              " RETURNING organization_id", o=s.org)
    w = SimpleNamespace(admin=eng, a=org_a, b=org_b, dedicated=dedicated, deal=_deal(a, "Oven order"),
                        owner_task=_task(a, OWNER, "Owner private job", 9001),
                        viewer_task=_task(a, VIEWER, "Viewer private job", 9002))
    for n in range(60):
        _deal(a, f"Bulk {n:02d}")
        long_task = _task(a, LONG, f"Long job {n:02d}", 9100 + n)
        a.one("UPDATE pm_tasks SET description = repeat('x', 9000) WHERE id = CAST(:t AS uuid)"
              " RETURNING id", t=long_task)
    w.app_dsn = admin_url.set(database=dedicated, username=_ROLE,
                              password=_PW).render_as_string(hide_password=False)

    async def _setup() -> None:
        async with tenant_engine_scope(w.app_dsn):
            for name, org, member in (("pkg", org_a, OWNER), ("pkg_nocrm", org_a, NOCRM),
                                      ("pkg_b", org_b, STRANGER)):
                async with tenant_session(org) as db:
                    made = await packages_store.create_package(
                        db, member, MANIFEST, author=packages_store.NO_HISTORY)
                    await go_live(db, member, made.id)
                setattr(w, name, str(made.id))

    asyncio.run(_setup())
    version = a.one("SELECT max(version) FROM app_versions WHERE app_id = CAST(:p AS uuid)", p=w.pkg)
    a.one("INSERT INTO package_install (organization_id, app_id, version, scope_kind,"
          " scope_subject, installed_by) VALUES (CAST(:o AS uuid), CAST(:p AS uuid), :v, 'org',"
          " 'org', :e) RETURNING id", o=org_a, p=w.pkg, v=version, e=OWNER)
    yield w
    eng.dispose()
    _drop_database(admin_url, dedicated)


@pytest.fixture
def live(monkeypatch, world):
    settings = get_settings()
    for name in ("studio_orgs", "studio_door_ops_orgs", "studio_core_reads_orgs", "crm_orgs",
                 "package_host_orgs"):
        monkeypatch.setattr(settings, name, "*", raising=False)
    monkeypatch.setattr(settings, "crm_enabled", True, raising=False)
    monkeypatch.setenv("GATEWAY_INTERNAL_TOKEN", INTERNAL)
    monkeypatch.setenv("IDENTITY_CUTOVER", "1")
    monkeypatch.setenv("ALLOWED_EMAIL_DOMAIN", DOMAIN)
    monkeypatch.delenv("GATEWAY_TRUST_UNVERIFIED_SSO_HEADERS", raising=False)
    monkeypatch.delenv("ACCESS_LEGACY_FALLBACK", raising=False)
    monkeypatch.setattr(access_module, "_tables_missing", False)
    invalidate_access()
    yield world
    invalidate_access()


async def test_the_app_reads_a_deal_and_a_task_as_the_routes_give_them(live):
    for action, args, path in (("deal", {"record_id": live.deal}, f"/crm/deals/{live.deal}"),
                               ("task", {"task_id": live.owner_task},
                                f"/projects/tasks/{live.owner_task}")):
        direct = await _send(live, OWNER, "GET", path)
        r = await _door(live, OWNER, live.pkg, action, args)
        assert (direct.status_code, r.status_code) == (200, 200), (direct.text, r.text)
        assert r.json()["result"] == direct.json()


async def test_a_viewer_reads_as_the_viewer_and_never_as_the_owner(live):
    own = await _door(live, VIEWER, live.pkg, "task", {"task_id": live.viewer_task})
    assert own.status_code == 200, own.text
    other = await _door(live, VIEWER, live.pkg, "task", {"task_id": live.owner_task})
    assert other.status_code == 404 and "private job" not in other.text
    owner = await _door(live, OWNER, live.pkg, "task", {"task_id": live.viewer_task})
    assert owner.status_code == 404 and "private job" not in owner.text
    titles = [t["title"] for t in (await _door(live, VIEWER, live.pkg, "tasks"))
              .json()["result"]["rows"]]
    assert "Viewer private job" in titles and "Owner private job" not in titles


async def test_a_member_with_no_crm_gets_the_refusal_of_the_crm(live):
    direct = await _send(live, NOCRM, "GET", f"/crm/deals/{live.deal}")
    r = await _door(live, NOCRM, live.pkg_nocrm, "deal", {"record_id": live.deal})
    assert direct.status_code == 403
    assert (r.status_code, r.json()) == (403, direct.json())


async def test_the_access_rule_of_the_crm_holds_too(live):
    s = _Seeder(live.admin, live.a)
    sql = ("UPDATE crm_settings SET access = :x WHERE organization_id = CAST(:o AS uuid)"
           " RETURNING organization_id")
    s.one(sql, x="admins", o=live.a)
    try:
        r = await _door(live, OWNER, live.pkg, "deal", {"record_id": live.deal})
        assert r.status_code == 403 and "Oven" not in r.text
    finally:
        s.one(sql, x="everyone", o=live.a)


async def test_another_org_reads_no_record_of_org_a(live):
    for action, args in (("deal", {"record_id": live.deal}), ("task", {"task_id": live.owner_task})):
        r = await _door(live, STRANGER, live.pkg_b, action, args)
        assert r.status_code == 404 and "Oven" not in r.text and "job" not in r.text


async def test_two_pages_of_a_long_list_skip_no_row(live):
    seen: list[str] = []
    for page in (1, 2):
        r = await _door(live, OWNER, live.pkg, "deals", {"page": page, "page_size": 200})
        assert r.status_code == 200, r.text
        seen += [d["id"] for d in r.json()["result"]["rows"]]
    assert len(seen) == len(set(seen)) == 61


@pytest.mark.parametrize("args", [{}, {"page_size": 200}])
async def test_long_tasks_lose_no_row_when_the_caller_follows_the_answer(live, args):
    """The real route, with descriptions that push one page over the byte cap."""
    r = await _door(live, LONG, live.pkg, "tasks", {"q": "Long job", **args})
    assert r.status_code == 200, r.text
    fits = r.json()["page_size_fits"]
    assert r.json()["truncated"] is True and 1 <= fits < 50
    seen: list[str] = []
    for page in range(1, 60 // fits + 2):
        r = await _door(live, LONG, live.pkg, "tasks",
                        {"q": "Long job", "page": page, "page_size": fits})
        assert "page_size_fits" not in r.json()
        seen += [t["id"] for t in r.json()["result"]["rows"]]
    assert len(seen) == len(set(seen)) == 60


async def test_with_the_flag_off_the_door_answers_as_before(live, monkeypatch):
    monkeypatch.setattr(get_settings(), "studio_core_reads_orgs", "")
    r = await _door(live, OWNER, live.pkg, "deal", {"record_id": live.deal})
    assert (r.status_code, r.json()["detail"]["code"]) == (403, "not_in_catalog")


async def test_each_call_writes_one_audit_row_with_no_record_data(live):
    before = len(_audits(live, live.pkg))
    await _door(live, VIEWER, live.pkg, "deal", {"record_id": live.deal})
    [(org, email, detail)] = _audits(live, live.pkg)[before:]
    assert (org, email, detail["uses"], detail["status"]) == (live.a, VIEWER, "crm.get_deal", 200)
    assert "Oven" not in json.dumps(detail)


# ── BRAIN-8b-2: the read of a table view, as ``StudioCoreTable.tsx`` sends it ──


def _view(name: str) -> dict[str, Any]:
    return next(v for v in MANIFEST["views"] if v["id"] == name)


async def _table(live, email: str, pkg: str, name: str, page: int = 1):
    return await _door(live, email, pkg, _view(name)["source"]["action"], {"page": page, "page_size": 25})


async def test_a_table_view_gives_each_column_that_it_names(live):
    """Each named column is a key of the row, so no cell is blank by mistake."""
    for name in ("deals", "tasks"):
        r = await _table(live, OWNER, live.pkg, name)
        assert r.status_code == 200, r.text
        rows = r.json()["result"]["rows"]
        assert rows and all(set(_view(name)["columns"]) <= set(row) for row in rows)
    assert all(row["status_category"] for row in rows)


async def test_the_pages_of_a_table_view_hold_each_deal_once(live):
    seen: list[str] = []
    for page, count in ((1, 25), (2, 25), (3, 11)):
        got = (await _table(live, OWNER, live.pkg, "deals", page)).json()["result"]
        assert (len(got["rows"]), got["total"]) == (count, 61)
        seen += [d["id"] for d in got["rows"]]
    assert len(set(seen)) == 61


async def test_a_table_view_reads_as_the_member_who_looks(live):
    async def titles(email: str, pkg: str) -> set[str]:
        r = await _table(live, email, pkg, "tasks")
        assert r.status_code == 200, r.text
        return {t["title"] for t in r.json()["result"]["rows"]}

    assert await titles(OWNER, live.pkg) == {"Owner private job"}
    assert await titles(VIEWER, live.pkg) == {"Viewer private job"}
    assert await titles(STRANGER, live.pkg_b) == set()
    assert (await _table(live, STRANGER, live.pkg_b, "deals")).json()["result"]["rows"] == []


async def test_a_member_with_no_crm_gets_one_refusal_and_the_other_table_reads(live):
    refused = await _table(live, NOCRM, live.pkg_nocrm, "deals")
    assert refused.status_code == 403 and "Bulk" not in refused.text
    assert (await _table(live, NOCRM, live.pkg_nocrm, "tasks")).status_code == 200


async def test_with_the_flag_off_a_table_view_reads_no_row(live, monkeypatch):
    monkeypatch.setattr(get_settings(), "studio_core_reads_orgs", "")
    for name in ("deals", "tasks"):
        r = await _table(live, OWNER, live.pkg, name)
        assert (r.status_code, r.json()["detail"]["code"]) == (403, "not_in_catalog")
