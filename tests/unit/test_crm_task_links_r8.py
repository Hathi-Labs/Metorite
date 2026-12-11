"""R8 — a task names its customer (CRX rung 8a, task 6141).

Spec: ``project-docs/specs/crm_complete.md`` §14 8a. Code: ``routes/crm/task_links.py``
and ``routes/projects/refs.py``.

What this proves against a REAL Postgres, as the NON-privileged role of the phase-4
rehearsal, through the real ``/crm`` and ``/projects`` routers, with two organizations:

1. The migration runs again with no change, it keeps each old kind, and it refuses a
   kind outside the list. Old code and an old row pass it.
2. Dark: off the flag, a CRM link on a task is the link of before, each path is 404, and
   no answer holds a key or a row of the slice.
3. A member links a task to a lead, a deal, a contact and a company. The task shows the
   name and the record shows the task. The unlink and its Undo work.
4. A member who cannot see the task reads the answer of a record with no task.
5. A member with no CRM sees the link with no name, and adds none.
6. A record of another org is 404, and its tasks never show.
7. A deleted record leaves the task whole. From the Recycle bin, its link works again.
   The name of a record is in no row of the task.
8. An outside agent, a run and a script get the answer of an org off the flag.

Without the database every test here SKIPS, and the run reads green. A skip is not a
pass. The mutations that turn this file red are in the pull request.
"""

# ruff: noqa: F811 - the fixtures come in by import and are used as arguments
from __future__ import annotations

import dataclasses
import json
import subprocess
import uuid
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings
from gateway.package_host.field_values import HOST_RECORD_KINDS
from gateway.routes.crm import task_links

from tests.unit import _r8_lists as r8_lists
from tests.unit.test_crm_product_r8 import _call as _crm
from tests.unit.test_crm_recycle_r8 import _back, _make, _run, ns  # noqa: F401
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_task_refs_route import _call as _pm
from tests.unit.test_task_refs_route import _seed_task

pytestmark = _DB_GATE

_ROOT = Path(__file__).resolve().parents[2]
#: slug → (table, link parameter, record kind, the values, the name).
KINDS: dict[str, tuple[str, str, str, dict[str, str], str]] = {
    "leads": ("crm_leads", "lead", "crm.lead", {"lead_name": "Asha Zed"}, "Asha Zed"),
    "deals": ("crm_deals", "deal", "crm.deal", {"name": "Zed pump order"}, "Zed pump order"),
    "contacts": ("crm_contacts", "contact", "crm.contact",
                 {"first_name": "Ravi", "last_name": "Zed"}, "Ravi Zed"),
    "organizations": ("crm_companies", "organization", "crm.company",
                      {"name": "Zed Traders"}, "Zed Traders"),
}


def _flag(monkeypatch: Any, value: str) -> None:
    monkeypatch.setattr(get_settings(), "crm_task_links_orgs", value, raising=False)


def _user(org: str, email: str, *perms: str) -> Any:
    from acb_auth import UserContext, UserRole, build_access

    return UserContext(email=email, role=UserRole.EMPLOYEE, organization_id=org,
                       access=build_access(list(perms)))


BOTH = ("feature:crm", "feature:projects")


class _World:
    """Two Native orgs with the flag on, one task in each, and a member of each."""

    def __init__(self, p: Any) -> None:
        self.p, self.a, self.b = p, p.org_a, p.org_b
        self.task_a = _seed_task(p, self.a, "own.a@bin.test", grant="rep.a@bin.test")
        self.task_b = _seed_task(p, self.b, "own.b@bin.test", grant="rep.b@bin.test")
        # A second member of org A, who holds no grant on the project of task A.
        _seed_task(p, self.a, "new.a@bin.test", grant="new.a@bin.test")
        for org, email in ((self.a, "rep.a@bin.test"), (self.b, "rep.b@bin.test")):
            _run(p, "INSERT INTO app_user (email, display_name, role, status, organization_id) "
                    "VALUES (:e, :e, 'employee', 'active', CAST(:o AS uuid)) "
                    "ON CONFLICT DO NOTHING", e=email, o=org)
        self.rep = _user(self.a, "rep.a@bin.test", *BOTH)
        self.new = _user(self.a, "new.a@bin.test", *BOTH)
        self.rep_b = _user(self.b, "rep.b@bin.test", *BOTH)

    def record(self, org: str, slug: str) -> str:
        table, _param, _kind, values, _name = KINDS[slug]
        return _make(self.p, org, table, **values)

    async def link(self, task: str, slug: str, record: str, user: Any = None,
                   url: str | None = None) -> Any:
        param = KINDS[slug][1]
        return await _pm(self.p, user or self.rep, "POST",
                         f"/projects/tasks/{task}/refs?refresh=false",
                         {"url": url or f"/crm?tab={slug}&{param}={record}", "title": "Typed"})

    async def refs(self, task: str, user: Any = None, query: str = "?refresh=false") -> Any:
        r = await _pm(self.p, user or self.rep, "GET", f"/projects/tasks/{task}/refs{query}")
        assert r.status_code == 200, r.text
        return r.json()

    async def unlink(self, task: str, ref: str, user: Any = None) -> Any:
        return await _pm(self.p, user or self.rep, "DELETE", f"/projects/tasks/{task}/refs/{ref}")

    async def tasks(self, slug: str, record: str, user: Any = None, status: int = 200) -> Any:
        r = await _crm(self.p, user or self.rep, "GET", f"/crm/{slug}/{record}/tasks")
        assert r.status_code == status, r.text
        return r.json()

    async def timeline(self, slug: str, record: str, user: Any = None) -> Any:
        r = await _crm(self.p, user or self.rep, "GET",
                       f"/crm/{slug}/{record}/timeline?offset=0&limit=20")
        assert r.status_code == 200, r.text
        return r.json()


@pytest.fixture
def w(ns, monkeypatch):
    _flag(monkeypatch, "*")

    def wipe() -> None:
        for org in (ns.org_a, ns.org_b):
            _run(ns, "DELETE FROM pm_projects WHERE organization_id = CAST(:o AS uuid) "
                     "AND created_by LIKE '%@bin.test'", o=org)

    wipe()
    yield _World(ns)
    wipe()


def _task(p: Any, task: str) -> Any:
    """The row of the task. Each timeline line moves its `updated_at`."""
    return _run(p, "SELECT to_jsonb(t) - 'updated_at' FROM pm_tasks t WHERE id = CAST(:t AS uuid)", t=task)[0][0]


def _stored(p: Any, task: str) -> str:
    """Each row that the link left on the task, as text."""
    out = []
    for table in ("pm_task_refs", "pm_activities"):
        out += _run(p, f"SELECT to_jsonb(t) FROM {table} t WHERE task_id = CAST(:t AS uuid)",
                    t=task)
    return json.dumps([r[0] for r in out])


def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    assert "tests/unit/test_crm_task_links_r8.py" in r8_lists.must_run()


# ── 1. The migration ────────────────────────────────────────────────────────


def _migration() -> Path:
    found = [f for f in (_ROOT / "infra" / "postgres").glob("*.sql")
             if f.name != "schema.generated.sql"
             and "pm_task_refs" in (said := f.read_text()) and "'crm_record'" in said]
    assert len(found) == 1, found
    return found[0]


def test_the_migration_only_widens_the_list_of_kinds(w) -> None:
    from gateway.routes.projects.refs_classify import KINDS as URL_KINDS

    raw = w.p.admin_engine.url.set(drivername="postgresql").render_as_string(
        hide_password=False)
    before = _run(w.p, "SELECT pg_get_constraintdef(oid), convalidated FROM pg_constraint "
                       "WHERE conname = 'pm_task_refs_kind_check'")
    assert len(before) == 1 and before[0][1] is True
    for _ in range(2):
        done = subprocess.run(["psql", raw, "-v", "ON_ERROR_STOP=1", "-f", str(_migration())],
                              capture_output=True, text=True)
        assert done.returncode == 0, done.stderr
    assert _run(w.p, "SELECT pg_get_constraintdef(oid), convalidated FROM pg_constraint "
                     "WHERE conname = 'pm_task_refs_kind_check'") == before

    def insert(kind: str) -> None:
        _run(w.p, "INSERT INTO pm_task_refs (organization_id, task_id, kind, provider, ref, url, "
                  "created_by) VALUES (CAST(:o AS uuid), CAST(:t AS uuid), :k, 'other', "
                  ":k, 'https://x.test/', 'a@bin.test')", o=w.a, t=w.task_a, k=kind)

    for kind in (*URL_KINDS, "crm_record"):
        insert(kind)
    with pytest.raises(Exception, match="pm_task_refs_kind_check"):
        insert("crm_deal")


def test_the_kinds_are_the_crm_kinds_of_the_host() -> None:
    assert set(task_links.RECORD_KINDS) == {k for k in HOST_RECORD_KINDS if k.startswith("crm.")}


# ── 2. Dark ─────────────────────────────────────────────────────────────────


async def test_off_the_flag_each_answer_is_the_answer_of_before(w, monkeypatch) -> None:
    deal = w.record(w.a, "deals")
    assert (await w.link(w.task_a, "deals", deal)).status_code == 201
    mode_on = (await _crm(w.p, w.rep, "GET", "/crm/mode")).json()
    assert mode_on.pop("task_links") is True

    _flag(monkeypatch, w.b)  # another org is on the list
    assert (await _crm(w.p, w.rep, "GET", "/crm/mode")).json() == mode_on
    # A link of a day with the flag on does not show, and it is not deleted.
    assert await w.refs(w.task_a) == {"rows": []}
    assert await w.refs(w.task_a, query="") == {"rows": []}
    await w.tasks("deals", deal, status=404)
    assert "tasks" not in await w.timeline("deals", deal)
    # The relative link is refused in the words of before. The whole link is a plain one.
    r = await w.link(w.task_a, "deals", deal)
    assert (r.status_code, r.json()["detail"]) == (
        422, "Only http and https links can be added to a task.")
    whole = f"https://app.metorite.com/crm?tab=deals&deal={deal}"
    r = await w.link(w.task_a, "deals", deal, url=whole)
    assert (r.status_code, r.json()["kind"], r.json()["title"]) == (201, "url", "Typed")
    _flag(monkeypatch, "*")
    assert {x["kind"] for x in (await w.refs(w.task_a))["rows"]} == {"crm_record", "url"}


# ── 3. Link, unlink, Undo ───────────────────────────────────────────────────


@pytest.mark.parametrize("slug", sorted(KINDS))
async def test_a_member_links_a_task_to_a_record(w, slug) -> None:
    _table, param, kind, _values, name = KINDS[slug]
    record = w.record(w.a, slug)
    before = _task(w.p, w.task_a)
    made = await w.link(w.task_a, slug, record)
    assert made.status_code == 201, made.text
    row = made.json()
    assert (row["kind"], row["provider"], row["ref"], row["title"]) == (
        "crm_record", "other", f"{kind}:{record}", name)
    assert row["url"] == f"/crm?tab={slug}&{param}={record}"
    # A second add, from a whole link and with other parameters, finds the first row.
    again = await w.link(w.task_a, slug, record,
                         url=f"https://App.metorite.com/crm/?rtab=timeline&{param}={record}")
    assert (again.status_code, again.json()["id"]) == (200, row["id"])
    # The task shows the record, and the member may link one more.
    shown = await w.refs(w.task_a, query="")
    assert shown["crm"] is True and [x["title"] for x in shown["rows"]] == [name]
    # The record shows the task. The chat reads the same list.
    said = await w.tasks(slug, record)
    assert said["available"] is True and said["has_more"] is False
    (task,) = said["rows"]
    assert (task["id"], task["ref_id"], task["title"], task["number"], task["category"]) == (
        w.task_a, row["id"], "Fix the extruder", 1, "todo")
    assert (await w.timeline(slug, record))["tasks"] == {"rows": [task], "has_more": False}
    # Another record of the kind shows none of it.
    assert (await w.tasks(slug, w.record(w.a, slug)))["rows"] == []
    # Unlink, and the Undo of it.
    assert (await w.unlink(w.task_a, row["id"])).status_code == 200
    assert (await w.tasks(slug, record))["rows"] == []
    assert (await w.link(w.task_a, slug, record)).status_code == 201
    assert len((await w.tasks(slug, record))["rows"]) == 1
    # Nothing on the task holds the name, and the task is the task of before. No
    # timeline line of the task holds the id of the record.
    assert "Zed" not in _stored(w.p, w.task_a) and "Typed" not in _stored(w.p, w.task_a)
    lines = _run(w.p, "SELECT meta FROM pm_activities WHERE task_id = CAST(:t AS uuid) "
                      "AND type = 'link'", t=w.task_a)
    assert len(lines) == 3 and record not in json.dumps([m for m, in lines])
    assert _task(w.p, w.task_a) == before


@pytest.mark.parametrize("url", [
    "https://evil.test/crm?deal={id}", "//app.metorite.com/crm?deal={id}", "/crm?deal=12",
    "/crm/x?deal={id}", "/crm?form={id}", "javascript:/crm?deal={id}", "/crm?deal={id}\x00",
])
def test_a_link_that_is_no_crm_record_is_left_alone(url) -> None:
    assert task_links.parse_link(url.format(id=uuid.uuid4())) is None


# ── 4. A hidden task ────────────────────────────────────────────────────────


async def test_a_member_who_cannot_see_the_task_reads_the_answer_of_no_task(w, monkeypatch) -> None:
    monkeypatch.setattr(task_links, "MAX_TASKS", 1)
    deal, empty = w.record(w.a, "deals"), w.record(w.a, "deals")
    for task in (w.task_a, _seed_task(w.p, w.a, "own.a@bin.test", grant="rep.a@bin.test")):
        assert (await w.link(task, "deals", deal)).status_code == 201
    assert (await w.tasks("deals", deal, w.rep))["has_more"] is True
    for read in (w.tasks, w.timeline):
        seen, none = await read("deals", deal, w.new), await read("deals", empty, w.new)
        assert json.dumps(seen).replace(deal, "") == json.dumps(none).replace(empty, "")
    assert await w.tasks("deals", deal, w.new) == {
        "available": True, "rows": [], "has_more": False}
    # They cannot read, add or take off the link of the task.
    ref = (await w.refs(w.task_a))["rows"][0]["id"]
    assert (await _pm(w.p, w.new, "GET", f"/projects/tasks/{w.task_a}/refs")).status_code == 404
    assert (await w.link(w.task_a, "deals", empty, w.new)).status_code == 404
    assert (await w.unlink(w.task_a, ref, w.new)).status_code == 404
    # A task that they get is in the list.
    _run(w.p, "INSERT INTO pm_task_assignees (organization_id, task_id, assignee, assigned_by) "
              "VALUES (CAST(:o AS uuid), CAST(:t AS uuid), 'new.a@bin.test', 'own.a@bin.test')", o=w.a, t=w.task_a)
    assert [r["id"] for r in (await w.tasks("deals", deal, w.new))["rows"]] == [w.task_a]


async def test_an_archived_task_and_a_parked_one_do_not_show(w) -> None:
    deal = w.record(w.a, "deals")
    await w.link(w.task_a, "deals", deal)
    _run(w.p, "UPDATE pm_tasks SET archived_at = now() WHERE id = CAST(:t AS uuid)", t=w.task_a)
    assert (await w.tasks("deals", deal))["rows"] == []
    _run(w.p, "UPDATE pm_tasks SET archived_at = NULL WHERE id = CAST(:t AS uuid)", t=w.task_a)
    _run(w.p, "UPDATE pm_task_statuses SET category = 'triage' WHERE id = (SELECT status_id "
              "FROM pm_tasks WHERE id = CAST(:t AS uuid))", t=w.task_a)
    assert (await w.tasks("deals", deal))["rows"] == []


async def test_a_member_with_no_projects_gets_no_section(w) -> None:
    deal = w.record(w.a, "deals")
    await w.link(w.task_a, "deals", deal)
    crm_only = _user(w.a, "rep.a@bin.test", "feature:crm")
    assert await w.tasks("deals", deal, crm_only) == {
        "available": False, "rows": [], "has_more": False}
    assert "tasks" not in await w.timeline("deals", deal, crm_only)


# ── 5. No CRM ───────────────────────────────────────────────────────────────


async def test_a_member_with_no_crm_sees_no_name(w) -> None:
    deal = w.record(w.a, "deals")
    await w.link(w.task_a, "deals", deal)
    no_feature = _user(w.a, "rep.a@bin.test", "feature:projects")

    async def check(user: Any) -> None:
        for query in ("", "?refresh=false"):
            got = await w.refs(w.task_a, user, query)
            assert "crm" not in got
            (row,) = got["rows"]
            assert (row["title"], row["label"]) == (None, "CRM deal")
            assert "Zed" not in json.dumps(got)
        for record in (deal, w.record(w.a, "deals"), str(uuid.uuid4())):
            r = await w.link(w.task_a, "deals", record, user)
            assert (r.status_code, r.json()["detail"]) == (404, "Record not found")

    await check(no_feature)
    # The access rule of the CRM settings, for a member who has the feature.
    _run(w.p, "UPDATE crm_settings SET access = 'admins' WHERE organization_id = "
              "CAST(:o AS uuid)", o=w.a)
    await check(w.rep)
    # A deleted record does not say so to them.
    _run(w.p, "DELETE FROM crm_deals WHERE id = CAST(:i AS uuid)", i=deal)
    assert (await w.refs(w.task_a, no_feature))["rows"][0]["label"] == "CRM deal"


# ── 6. Another org ──────────────────────────────────────────────────────────


async def test_a_record_of_another_org_is_404(w) -> None:
    theirs = w.record(w.b, "deals")
    for record in (theirs, str(uuid.uuid4())):
        r = await w.link(w.task_a, "deals", record)
        assert (r.status_code, r.json()["detail"]) == (404, "Record not found")
        await w.tasks("deals", record, status=404)
    # The id of their record on a task of ours, and the reverse, shows nothing.
    assert (await w.link(w.task_b, "deals", theirs, w.rep_b)).status_code == 201
    ours = w.record(w.a, "deals")
    for org, task, record in ((w.a, w.task_a, theirs), (w.b, w.task_b, ours)):
        _run(w.p, "INSERT INTO pm_task_refs (organization_id, task_id, kind, provider, ref, url, "
                  "created_by) VALUES (CAST(:o AS uuid), CAST(:t AS uuid), 'crm_record', 'other', "
                  ":r, '/crm', 'x@bin.test')", o=org, t=task, r=f"crm.deal:{record}")
    assert [r["title"] for r in (await w.refs(w.task_a))["rows"]] == [None]
    assert (await w.tasks("deals", ours))["rows"] == []
    assert [r["id"] for r in (await w.tasks("deals", theirs, w.rep_b))["rows"]] == [w.task_b]


# ── 7. A deleted record ─────────────────────────────────────────────────────


@pytest.mark.parametrize("slug", sorted(KINDS))
async def test_a_deleted_record_leaves_the_task_whole(w, slug) -> None:
    record = w.record(w.a, slug)
    row = (await w.link(w.task_a, slug, record)).json()
    before = _task(w.p, w.task_a)
    r = await _crm(w.p, w.rep, "DELETE", f"/crm/{slug}/{record}")
    assert r.status_code == 200, r.text
    assert _task(w.p, w.task_a) == before
    (shown,) = (await w.refs(w.task_a))["rows"]
    word = {"organizations": "company"}.get(slug, slug[:-1])
    assert (shown["id"], shown["title"], shown["label"]) == (
        row["id"], None, f"Deleted CRM {word}")
    await w.tasks(slug, record, status=404)
    # From the Recycle bin it has its id again, so the link works again.
    await _back(w.p, w.a, r.json()["recycle_id"], user=w.rep)
    (shown,) = (await w.refs(w.task_a))["rows"]
    assert shown["title"] == KINDS[slug][4]
    assert [t["id"] for t in (await w.tasks(slug, record))["rows"]] == [w.task_a]
    # Erased for good: no row of the task ever held the name, and the unlink works.
    _run(w.p, f"DELETE FROM {KINDS[slug][0]} WHERE id = CAST(:i AS uuid)", i=record)
    assert "Zed" not in _stored(w.p, w.task_a)
    assert "Zed" not in json.dumps(await w.refs(w.task_a))
    assert (await w.unlink(w.task_a, row["id"])).status_code == 200
    assert "Zed" not in _stored(w.p, w.task_a)


async def test_a_member_with_no_crm_takes_off_no_crm_link(w) -> None:
    """P2-1: the unlink follows the list. The link stays, and so do the other links."""
    deal = w.record(w.a, "deals")
    ref = (await w.link(w.task_a, "deals", deal)).json()["id"]
    plain = (await _pm(w.p, w.rep, "POST", f"/projects/tasks/{w.task_a}/refs?refresh=false",
                       {"url": "https://docs.example.test/a"})).json()["id"]
    no_feature = _user(w.a, "rep.a@bin.test", "feature:projects")
    r = await w.unlink(w.task_a, ref, no_feature)
    assert (r.status_code, r.json()["detail"]) == (403, task_links.NO_UNLINK)
    assert (await w.unlink(w.task_a, plain, no_feature)).status_code == 200
    assert [x["id"] for x in (await w.refs(w.task_a))["rows"]] == [ref]
    assert len((await w.tasks("deals", deal))["rows"]) == 1


async def test_off_the_flag_a_crm_link_is_not_there_for_the_unlink(w, monkeypatch) -> None:
    deal = w.record(w.a, "deals")
    ref = (await w.link(w.task_a, "deals", deal)).json()["id"]
    _flag(monkeypatch, w.b)
    r = await w.unlink(w.task_a, ref)
    assert (r.status_code, r.json()["detail"]) == (404, "Reference not found")
    _flag(monkeypatch, "*")
    assert [x["id"] for x in (await w.refs(w.task_a))["rows"]] == [ref]


# ── 8. Who is a person ──────────────────────────────────────────────────────


@pytest.mark.parametrize("field", ["agent", "run_agent", "sandbox"])
async def test_an_agent_a_run_and_a_script_get_the_answer_of_before(w, field, monkeypatch) -> None:
    from types import SimpleNamespace

    deal = w.record(w.a, "deals")
    await w.link(w.task_a, "deals", deal)
    caller = dataclasses.replace(w.rep, **{field: SimpleNamespace(stamp="")})
    assert not task_links.person_on(caller) and task_links.person_on(w.rep)
    rows = [{"kind": "crm_record", "ref": f"crm.deal:{deal}"}, {"kind": "url", "ref": "x"}]
    assert await task_links.dress(None, caller, rows) == rows[1:]
    if field != "agent":  # Projects reads the fields of a real scope for this one
        monkeypatch.setattr("gateway.routes.projects.core.run_scope", _no_scope)
        assert await w.refs(w.task_a, caller) == {"rows": []}
        assert (await w.link(w.task_a, "deals", deal, caller)).status_code == 422
        ref = (await w.refs(w.task_a))["rows"][0]["id"]
        assert (await w.unlink(w.task_a, ref, caller)).status_code == 404


async def _no_scope(*_args: Any) -> None:
    return None
