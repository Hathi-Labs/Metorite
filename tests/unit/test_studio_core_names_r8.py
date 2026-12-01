"""WS-STU REL-R4a: the CRM names of a core relation, through the real door, on a real database (R8).

Spec: ``project-docs/specs/ai_studio_rows/REL-R4a.md``. Code: ``invoke._relation_names``
collects the CRM ids, and ``invoke._core_names`` reads their titles through
``retrieval.sources.REGISTRY["crm"].open_refs`` after the door session closes.
The hermetic half is ``test_studio_core_names.py``.

The real handler, the real CRM router (to make the records) and the real open
reader of the CRM run on a phase-4 promoted scratch database, as the
non-privileged app role, so FORCE RLS binds each statement. Two organizations.

Run (a PRIVATE ladder database, one R8 suite at a time, because the
``promoted`` fixture drops ``<db>_h3rls``)::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_studio_core_names_r8.py -v -rs

Without the database every test here SKIPS, and the run reads green. A skip is
not a pass.

**The world.** Org A holds a company, a contact, a lead and a deal in the CRM,
and org B holds one company. Owen owns a Studio app in org A. Its object
``visit`` has a relation to each CRM kind, and one to ``crm.account``. Record
``full`` names the four records of org A. Record ``odd`` names the company of
org B, a missing id and an id that is no UUID.

**The mutations (R7).** Each was run on 2026-12-01, and each turned a test red.

* M1. ``_run_executor``: call ``_core_names`` inside the session block.
  ``test_r8_the_door_holds_no_pool_connection_during_the_crm_read`` goes red.
* M2. ``_core_names``: read as a member with every CRM right in place of the
  caller. Three cases of the gate test go red: no feature, ``groups`` and the
  agent. The kill switch and the sandbox cases stay green, because neither
  gate reads the rights of the caller.
* M3. ``_collects_core_names``: drop the flag check.
  ``test_r8_flag_off_the_answer_equals_main`` goes red.
"""

from __future__ import annotations

import asyncio
import dataclasses
import json
import uuid
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_auth import UserContext, UserRole, build_access
from acb_auth.roles import AgentScope, SandboxScope
from acb_common import get_settings
from acb_common.db import bind_tenant, get_engine, release_tenant, tenant_session
from acb_common.studio_access import Viewer
from fastapi import HTTPException
from gateway.package_host import viewer as host_viewer
from gateway.retrieval import sources
from gateway.routes.studio import invoke
from gateway.studio import objects_store, packages_store
from sqlalchemy import event, text

from tests.unit import _r8_lists as r8_lists
from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_crm_find_and_page_r8 import _make, _native, ns  # noqa: F401
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

TAG = uuid.uuid4().hex[:8]
OWEN = f"owen.{TAG}@core-r8.test"
VERA = f"vera.{TAG}@core-r8.test"
_CRM_TABLES = ("crm_companies", "crm_contacts", "crm_leads", "crm_deals")

FIELDS: list[dict[str, Any]] = [
    {"key": "title", "type": "text"},
    {"key": "company", "type": "relation", "to": "crm.company"},
    {"key": "contact", "type": "relation", "to": "crm.contact"},
    {"key": "lead", "type": "relation", "to": "crm.lead"},
    {"key": "deal", "type": "relation", "to": "crm.deal"},
    {"key": "buyer", "type": "relation", "to": "crm.account"},
]


def _manifest(mid: str) -> dict[str, Any]:
    return {"studio": 1, "id": mid, "name": "Visits", "purpose": "Customer visits.",
            "objects": [{"name": "visit", "fields": FIELDS}],
            "actions": [{"id": "peek", "uses": "object:visit.get"},
                        {"id": "find", "uses": "object:visit.list"}]}


def _member(email: str, org: str, *perms: str, **kw: Any) -> UserContext:
    return UserContext(email=email, role=UserRole.EMPLOYEE, organization_id=org,
                       access=build_access(["feature:studio", *perms]), **kw)


class _Request:
    """The one part of a request that the door reads: the body stream."""

    def __init__(self, payload: Any) -> None:
        self._raw = json.dumps(payload).encode("utf-8")
        self.method, self.headers = "POST", {}
        self.url = SimpleNamespace(path="/studio/apps/x/actions/y")
        self.query_params: dict[str, str] = {}

    async def stream(self) -> Any:
        yield self._raw


async def _door(user: UserContext, pid: str, action: str, payload: Any) -> tuple[int, Any]:
    token = bind_tenant(user.organization_id)
    try:
        return 200, await invoke.invoke_action(pid, action, request=_Request(payload), user=user)
    except HTTPException as exc:
        return exc.status_code, exc.detail
    finally:
        release_tenant(token)


@pytest.fixture
async def world(ns, monkeypatch):  # noqa: F811
    """The CRM of org A and B, the app of Owen, and two records."""
    p = ns
    settings = get_settings()
    monkeypatch.setattr(settings, "studio_orgs", "*", raising=False)
    monkeypatch.setattr(settings, "studio_core_names_orgs", "*", raising=False)
    await _native(p, p.org_a)
    await _native(p, p.org_b)
    company = await _make(p, p.org_a, "/crm/organizations", {"name": f"Bitnib {TAG}"})
    contact = await _make(p, p.org_a, "/crm/contacts", {
        "first_name": "Priya", "last_name": f"Rao {TAG}", "email": f"priya.{TAG}@bitnib.test"})
    lead = await _make(p, p.org_a, "/crm/leads", {
        "first_name": "Sharat", "last_name": f"Iyer {TAG}", "email": f"sharat.{TAG}@np.test"})
    deal = await _make(p, p.org_a, "/crm/deals", {"name": f"Neuropeak order {TAG}",
                                                  "company_id": company})
    company_b = await _make(p, p.org_b, "/crm/organizations", {"name": f"Org B firm {TAG}"})
    mid = f"core-{TAG}-{uuid.uuid4().hex[:6]}"
    missing = str(uuid.uuid4())
    w = SimpleNamespace(p=p, a=p.org_a, b=p.org_b, company=company, contact=contact, lead=lead,
                        deal=deal, company_b=company_b, missing=missing, mid=mid)
    async with tenant_engine_scope(p.app_url.render_as_string(hide_password=False)):
        async with tenant_session(w.a) as db:
            # The save of a draft that holds crm.account (check_manifest, A2).
            made = await packages_store.create_package(db, OWEN, _manifest(mid))
            w.pkg = made.id
            obj = await objects_store.define_object(db, OWEN, package_id=w.pkg, name="visit",
                                                    fields=FIELDS)
            assert obj is not None
            w.obj = obj.id
            viewer = Viewer(OWEN)
            full = await objects_store.create_record(db, OWEN, obj.id, {
                "title": "Full", "company": {"id": company}, "contact": {"id": contact},
                "lead": {"id": lead}, "deal": {"id": deal}, "buyer": {"id": company}},
                package_id=w.pkg, viewer=viewer)
            # The writer reads no CRM, and the store asks no CRM: an id of org B
            # and a missing id save as any id does.
            odd = await objects_store.create_record(db, OWEN, obj.id, {
                "title": "Odd", "company": {"id": company_b}, "contact": {"id": missing},
                "lead": {"id": "not-a-uuid"}}, package_id=w.pkg, viewer=viewer)
            assert full is not None and odd is not None
            w.full, w.odd = full.id, odd.id
        async with tenant_session(w.a) as db:
            # The publish of the same draft (A4).
            version = await packages_store.publish_version(db, OWEN, w.pkg, "v1", catalog={})
            assert version is not None
    yield w
    with p.admin_engine.begin() as c:
        c.execute(text("DELETE FROM app_audit WHERE app_id = CAST(:i AS uuid)"), {"i": w.pkg})
        c.execute(text("DELETE FROM studio_objects WHERE package_id = CAST(:i AS uuid)"),
                  {"i": w.pkg})
        c.execute(text("DELETE FROM app_versions WHERE app_id = CAST(:i AS uuid)"), {"i": w.pkg})
        c.execute(text("DELETE FROM apps WHERE id = CAST(:i AS uuid)"), {"i": w.pkg})


def _owner(w: Any, *perms: str, **kw: Any) -> UserContext:
    return _member(OWEN, w.a, *perms, **kw)


#: The CRM rights of a member that the access rule always lets in.
CRM = ("feature:crm", "admin:access:manage")


async def _scoped(w: Any, fn: Any) -> Any:
    async with tenant_engine_scope(w.p.app_url.render_as_string(hide_password=False)):
        return await fn()


async def _calls(w: Any, user: UserContext) -> tuple[tuple[int, Any], tuple[int, Any], list[str]]:
    """A get of ``full`` and a list, as *user*, and the statements that read a
    CRM record table."""
    seen: list[str] = []

    async def go() -> Any:
        eng = get_engine().sync_engine

        def _on(conn: Any, cursor: Any, statement: str, *a: Any) -> None:
            if any(f"FROM {t}" in statement or f"from {t}" in statement for t in _CRM_TABLES):
                seen.append(statement)

        event.listen(eng, "before_cursor_execute", _on)
        try:
            got = await _door(user, w.pkg, "peek", {"id": w.full})
            listed = await _door(user, w.pkg, "find", {})
        finally:
            event.remove(eng, "before_cursor_execute", _on)
        return got, listed

    got, listed = await _scoped(w, go)
    return got, listed, seen


def _titles(w: Any) -> dict[str, str]:
    return {w.company: f"Bitnib {TAG}", w.contact: f"Priya Rao {TAG}",
            w.lead: f"Sharat Iyer {TAG}", w.deal: f"Neuropeak order {TAG}"}


def _nulls(w: Any) -> dict[str, None]:
    return dict.fromkeys([w.company, w.contact, w.lead, w.deal, w.company_b, w.missing,
                          "not-a-uuid"])


def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    assert "tests/unit/test_studio_core_names_r8.py" in r8_lists.must_run()


async def test_r8_a_member_with_the_crm_gets_the_four_titles_in_a_get_and_a_list(world) -> None:
    got, listed, seen = await _calls(world, _owner(world, *CRM))
    assert got[0] == 200 and listed[0] == 200, (got, listed)
    # The get: four kinds, and crm.account names the company again.
    assert got[1]["names"] == _titles(world)
    # The list: the same titles, and the same null for an id of org B, a
    # missing id and an id that is no UUID.
    assert listed[1]["names"] == {**_titles(world), world.company_b: None,
                                  world.missing: None, "not-a-uuid": None}
    assert seen  # non-vacuity: the CRM read ran
    # The id of org B and its name show nowhere as a name.
    assert f"Org B firm {TAG}" not in json.dumps(listed[1], default=str)


@pytest.mark.parametrize("case", ["no_feature", "groups", "kill_switch", "sandbox", "agent"])
async def test_r8_each_refused_caller_gets_the_same_null_and_reads_no_crm_record(
        world, monkeypatch, case) -> None:
    from tests.unit._crm_fakes import crm_switch_on

    user = _owner(world, *CRM)
    if case == "no_feature":
        user = _owner(world)
    elif case == "groups":
        with world.p.admin_engine.begin() as c:
            c.execute(text("UPDATE crm_settings SET access = 'groups', "
                           "access_groups = ARRAY['group:sales'] "
                           "WHERE organization_id = CAST(:o AS uuid)"), {"o": world.a})
        user = _owner(world, "feature:crm")
    elif case == "kill_switch":
        crm_switch_on(monkeypatch, world.b)
    elif case == "sandbox":
        user = dataclasses.replace(user, sandbox=SandboxScope(run_id="r", thread_id="t",
                                                              phase="run"))
    elif case == "agent":
        user = dataclasses.replace(user, agent=AgentScope(connection_id="c1",
                                                          scopes=("projects:read",)))
    got, listed, seen = await _calls(world, user)
    assert got[0] == 200 and listed[0] == 200, (got, listed)
    assert got[1]["names"] == dict.fromkeys(_titles(world))
    assert listed[1]["names"] == _nulls(world)
    assert seen == []


async def test_r8_a_member_of_org_b_never_reads_the_app_or_a_name(world) -> None:
    got = await _scoped(world, lambda: _door(_member(OWEN, world.b, *CRM), world.pkg, "peek",
                                             {"id": world.full}))
    assert got[0] == 404


async def test_r8_a_viewer_gets_names_by_the_viewer_rights_never_the_author(
        world, monkeypatch) -> None:
    """Vera reads the app of Owen through an install. Owen holds every CRM
    right. Vera without the CRM gets null, and Vera with the CRM gets the
    titles. The installed version declares no ``deal``, so its id is not named."""
    manifest = _manifest(world.mid)
    manifest["objects"] = [{"name": "visit", "fields": [f for f in FIELDS if f["key"] != "deal"]}]

    async def installed(db: Any, *, viewer: str, app_id: str) -> Any:
        if viewer != VERA or app_id != world.pkg:
            return None
        return host_viewer.InstalledApp(id=app_id, version=1, manifest=manifest)

    monkeypatch.setattr(invoke, "package_host_allowed", lambda org: True)
    monkeypatch.setattr(invoke._viewer, "installed_app", installed)
    plain, _, seen_plain = await _calls(world, _member(VERA, world.a))
    rights, listed, seen = await _calls(world, _member(VERA, world.a, *CRM))
    assert plain[0] == 200 and rights[0] == 200, (plain, rights)
    named = {k: v for k, v in _titles(world).items() if k != world.deal}
    assert plain[1]["names"] == dict.fromkeys(named) and seen_plain == []
    assert rights[1]["names"] == named and seen
    assert world.deal not in json.dumps(listed[1], default=str)


async def test_r8_flag_off_the_answer_equals_main(world, monkeypatch) -> None:
    """With the flag off, no CRM id is a key, no CRM read runs, and the object
    with no relation of its own app answers no ``names`` key, as before REL-R4a."""
    monkeypatch.setattr(get_settings(), "studio_core_names_orgs", "", raising=False)
    calls: list[Any] = []
    real = sources.Source.open_refs

    async def spy(self: Any, user: Any, refs: list[str]) -> Any:
        calls.append(refs)
        return await real(self, user, refs)

    monkeypatch.setattr(sources.Source, "open_refs", spy)
    got, listed, seen = await _calls(world, _owner(world, *CRM))
    assert got[0] == 200 and listed[0] == 200, (got, listed)
    assert "names" not in got[1] and "names" not in listed[1]
    assert calls == [] and seen == []


async def test_r8_the_door_holds_no_pool_connection_during_the_crm_read(world, monkeypatch) -> None:
    held: list[int] = []
    real = sources.Source.open_refs

    async def spy(self: Any, user: Any, refs: list[str]) -> Any:
        held.append(get_engine().pool.checkedout())
        return await real(self, user, refs)

    monkeypatch.setattr(sources.Source, "open_refs", spy)
    got, _, _ = await _calls(world, _owner(world, *CRM))
    assert got[1]["names"] == _titles(world)
    assert held == [0, 0]


async def test_r8_a_crm_read_error_gives_null_and_the_page_answers_200(world, monkeypatch) -> None:
    from gateway.routes.crm import records

    async def broken(user: Any, ids: Any) -> Any:
        async with tenant_session() as db:
            await db.execute(text("SELECT 1 / 0"))  # SQLSTATE 22012, a DataError

    monkeypatch.setattr(records, "open_records", broken)
    got, listed, _ = await _calls(world, _owner(world, *CRM))
    assert got[0] == 200 and listed[0] == 200, (got, listed)
    assert listed[1]["names"] == _nulls(world) and len(listed[1]["records"]) == 2


async def test_r8_a_crm_read_past_the_budget_gives_null_and_the_page_answers_200(
        world, monkeypatch) -> None:
    from gateway.routes.crm import records

    monkeypatch.setattr(invoke, "RELATION_NAMES_BUDGET_S", 0.2)

    async def slow(user: Any, ids: Any) -> Any:
        async with tenant_session() as db:
            await db.execute(text("SELECT pg_sleep(3)"))
        return []

    monkeypatch.setattr(records, "open_records", slow)
    got, listed, _ = await _calls(world, _owner(world, *CRM))
    assert got[0] == 200 and listed[0] == 200, (got, listed)
    assert got[1]["names"] == dict.fromkeys(_titles(world))


async def test_r8_run_as_read_carries_no_names(world, monkeypatch) -> None:
    """A run with no viewer (B6a) passes ``names=False`` to the read, so no
    core id is collected and no CRM read runs."""
    calls: list[Any] = []

    async def spy(self: Any, user: Any, refs: list[str]) -> Any:
        calls.append(refs)
        return []

    monkeypatch.setattr(sources.Source, "open_refs", spy)

    async def go() -> Any:
        async with tenant_session(world.a) as db:
            package = await packages_store.get_package(db, OWEN, world.pkg)
            out = invoke._Outcome(action="find", core_names=True)
            await invoke._run_object_list(db, package, invoke.parse_uses("object:visit.list"),
                                          b"{}", out, Viewer(OWEN), names=False)
            return out

    out = await _scoped(world, go)
    assert out.page is not None and out.names is None and out.core_pending is None
    assert calls == []


async def test_r8_a_write_of_a_core_id_the_writer_cannot_read_is_a_write_of_a_missing_id(
        world) -> None:
    """No write asks the CRM. A company of org B (which the writer cannot read)
    and a missing id save the same way, and each reads back as it was written."""
    async def go() -> Any:
        async with tenant_session(world.a) as db:
            viewer = Viewer(OWEN)
            foreign = await objects_store.create_record(
                db, OWEN, world.obj, {"title": "x", "company": {"id": world.company_b}},
                package_id=world.pkg, viewer=viewer)
            gone = await objects_store.create_record(
                db, OWEN, world.obj, {"title": "x", "company": {"id": world.missing}},
                package_id=world.pkg, viewer=viewer)
            return foreign, gone

    foreign, gone = await _scoped(world, go)
    assert foreign is not None and gone is not None
    assert foreign.data["company"] == {"id": world.company_b}
    assert gone.data["company"] == {"id": world.missing}
    assert set(foreign.data) == set(gone.data)


def test_r8_suite_is_async_safe() -> None:
    """The suite uses pytest-asyncio auto mode, as ``test_find_related_r8.py`` does."""
    assert asyncio.iscoroutinefunction(test_r8_flag_off_the_answer_equals_main)
