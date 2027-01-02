"""WS-STU D22c-1 — the link of a run to a record, and its door read, on a real database (R8).

Spec: ``project-docs/specs/ai_studio_rows/D22.md`` (D22c-1). Code: migration
625 (``workflow_runs.package_id`` and ``record_id``), ``service.start_run``,
``triggers.dispatch_event``, ``scheduler.scan_due_timers``,
``objects_store.record_gate``, ``routes/workflows/record_runs.py`` and the door
op ``object:<name>.runs`` in ``routes/studio/invoke.py``. The hermetic halves
are ``test_workflow_runs_record_link.py`` and ``test_studio_record_runs_read.py``.

The world is a dedicated copy of the promoted catalog, as a role that is NOT a
superuser, NOT the owner and has NO BYPASSRLS. Two orgs. The owner of org A has
a package with the object ``visit``: a hot person ``tech``, a hot datetime
``due`` and the timer ``sla``. The role ``tech`` reads the visits where
``tech = $me``, and the role ``lead`` reads all. A second package of the same
owner holds the object too.

**Acceptance (D22c-1).**

a. The owner reads three runs of a record in pages of two, oldest first. The
   answer holds six keys and no ``started_by``.
b. A viewer whose row rule does not read the record gets 404 and no run.
c. Org B reads no run of org A, through the door and through the statement.
d. Only the owner reads the runs of a deleted record.
e. A run of another package with the same record id is not in the answer.
f. A real record event of the door writes the link of its run.
g. A real timer breach writes the link of its run.
h. The promoted clone holds the two columns and the index.
i. Review P2 and fix round 3, the hide: each run names the history row of
   its write, and a strict viewer reads it only when the history shows that
   row. An update of only hidden keys is cut, also when its body named an
   unchanged shown key (the probe of the delta verify, end to end). A write
   with no row, a breach of a hidden timer, a breach with no row and each
   other event are cut. A walk of one run a page skips and repeats nothing,
   and a cut ``after`` is 422.
j. Review P2 and fix round 3, the scope start, by change id: a run of a write
   before the move is cut, also when it started after the move began.

**The mutations (R7).** Each was run before the commit.

* RM1. ``_PAGE_SQL`` drops ``package_id = ...``: e goes red.
* RM2. ``record_gate`` drops ``and not view.owner``: d goes red.
* RM3. ``scheduler.scan_due_timers`` passes no ``record_id``: g goes red.
* RM4. ``invoke._emit_record_event`` passes no ``link``: f goes red.
* RM5. ``_PAGE_SQL`` orders ``DESC``: a goes red.
* P1. ``record_gate`` never cuts by keys (``shown`` of each field): i goes red.
* P2. ``_VISIBLE`` drops the key test of the history row: i and the probe go red.
* P3. ``record_gate`` drops the scope start: j goes red.
* P4. ``_CURSOR_SQL`` drops ``_VISIBLE``: i and j go red.
* P5. Each timer shows: i goes red.
* P6. ``_VISIBLE`` drops the scope cut of a breach: j goes red.
* P7. The door passes no change id: the probe goes red.
* P8. The timer scan reads no change id: the real breach case goes red.
* P9. ``_record_change`` keeps no id: the probe and the real breach case go red.
* P10. ``_VISIBLE`` shows a create, update or delete run with no row: i and the probe go red.

Run (a PRIVATE database, because the fixture drops ``<db>_wfrecrun``)::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_studio_record_runs_read_r8.py -v -rs

Without the database each test SKIPS. A skip is not a pass.
"""

from __future__ import annotations

import asyncio
import itertools
import json
import os
import uuid
from types import SimpleNamespace
from typing import Any

import pytest

from tests.unit.r8_roles import alter_role

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.projects", reason="gateway not installed")

from acb_auth import UserContext, UserRole, build_access
from acb_common import get_settings
from acb_common.db import bind_tenant, release_tenant
from acb_common.studio_access import Viewer
from acb_common.studio_manifest import parse_uses
from fastapi import HTTPException
from gateway.routes.studio import invoke
from gateway.routes.workflows import record_runs, triggers, unattended
from gateway.routes.workflows.engine.graph import compile_graph
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

_SNAPSHOT = os.environ.get("_ACB_TENANT_LADDER_URL_AT_LAUNCH")
_URL = (
    _SNAPSHOT if _SNAPSHOT is not None else os.environ.get("TENANT_LADDER_DATABASE_URL", "")
).strip()

_DB_GATE = pytest.mark.skipif(
    not _URL,
    reason=(
        "TENANT_LADDER_DATABASE_URL unset — R8 requires a REAL Postgres with "
        "pgvector. A skip here is not a pass; CI must set it. Do NOT export "
        "it as DATABASE_URL."
    ),
)

pytestmark = _DB_GATE

#: Every bound on a wait. Broken code goes red and never hangs.
_WAIT = 60

_APP_ROLE = "acb_app_wfrecrun"
_APP_PW = "wfrecrun_scratch_pw"
_SUFFIX = "_wfrecrun"

OWNER_A = "owner@a.wfrecrun.test"
E1 = "e1@a.wfrecrun.test"
E2 = "e2@a.wfrecrun.test"
LEAD = "lead@a.wfrecrun.test"
OWNER_B = "owner@b.wfrecrun.test"

_FIELDS: list[dict[str, Any]] = [
    {"key": "title", "type": "text"},
    {"key": "tech", "type": "person", "hot": True},
    {"key": "due", "type": "datetime", "hot": True},
    {"key": "cost", "type": "number"},
    {"key": "secret_due", "type": "datetime", "hot": True},
]
_TIMER = {"name": "sla", "kind": "timer", "field": "due"}
#: A timer on a field that the role ``tech`` does not see (review P2).
_SECRET_TIMER = {"name": "secret", "kind": "timer", "field": "secret_due"}
_RULES = [_TIMER, _SECRET_TIMER]
_ACCESS: list[dict[str, Any]] = [
    {"role": "lead", "read": "all", "write": "all"},
    {"role": "tech", "read": {"where": "tech = $me"}, "write": "all",
     "hide": ["cost", "secret_due"]},
]
_ANSWER_KEYS = {"id", "workflow_name", "status", "trigger", "started_at", "finished_at"}


def _node(nid: str, ntype: str, config: dict | None = None) -> dict:
    return {"id": nid, "type": ntype, "position": {"x": 0, "y": 0},
            "data": {"label": nid, "config": config or {}}}


def _trivial() -> dict:
    nodes = [_node("start", "trigger", {"kind": "manual"}),
             _node("done", "output", {"value": "end"})]
    ids = [n["id"] for n in nodes]
    edges = [{"id": f"{a}->{b}", "source": a, "target": b} for a, b in itertools.pairwise(ids)]
    return compile_graph({"nodes": nodes, "edges": edges})


def _echo_draft() -> dict:
    """A trigger and two output steps. ``copy`` answers the whole payload, and
    ``done`` holds a copy deep in its value, beside a text."""
    nodes = [_node("start", "trigger", {"kind": "manual"}),
             _node("copy", "output", {"value": "{{trigger}}"}),
             _node("done", "output", {"value": {"text": "end", "deep": ["{{trigger}}"]}})]
    edges = [{"id": f"start->{n}", "source": "start", "target": n} for n in ("copy", "done")]
    return {"nodes": nodes, "edges": edges}


def _echo() -> dict:
    return compile_graph(_echo_draft())


def _manifest() -> dict[str, Any]:
    return {
        "studio": 1, "id": f"recrun-{uuid.uuid4().hex[:6]}", "name": "Visits",
        "purpose": "Track the visits of each tech.",
        "objects": [{"name": "visit", "fields": _FIELDS, "rules": _RULES}],
        "actions": [{"id": "runs", "uses": "object:visit.runs"}],
    }


def _drop_database(admin_url, name: str) -> None:
    maint = create_engine(admin_url, isolation_level="AUTOCOMMIT")
    with maint.connect() as c:
        c.execute(text(
            "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
            "WHERE datname = :d AND pid <> pg_backend_pid()"), {"d": name})
        c.execute(text(f'DROP DATABASE IF EXISTS "{name}"'))
    maint.dispose()


def _grant_app_role(ded_admin_url, dedicated: str) -> None:
    with create_engine(ded_admin_url, isolation_level="AUTOCOMMIT").connect() as c:
        c.execute(text(
            f"DO $$ BEGIN IF NOT EXISTS (SELECT FROM pg_roles WHERE "
            f"rolname='{_APP_ROLE}') THEN CREATE ROLE {_APP_ROLE} LOGIN; "
            f"END IF; END $$;"))
        alter_role(c, f"ALTER ROLE {_APP_ROLE} WITH LOGIN PASSWORD '{_APP_PW}' "
            f"NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS INHERIT")
        c.execute(text(f'GRANT CONNECT ON DATABASE "{dedicated}" TO {_APP_ROLE}'))
        c.execute(text(f"GRANT USAGE ON SCHEMA public TO {_APP_ROLE}"))
        c.execute(text("GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES "
                       f"IN SCHEMA public TO {_APP_ROLE}"))
        c.execute(text("GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public "
                       f"TO {_APP_ROLE}"))


def _seed_member(conn, org: str, email: str) -> None:
    uid = conn.execute(text(
        "INSERT INTO app_user (email, display_name, role, status, organization_id) "
        "VALUES (:e, :e, 'employee', 'active', CAST(:o AS uuid)) RETURNING id"),
        {"e": email, "o": org}).scalar()
    conn.execute(text(
        "INSERT INTO user_permission_override (user_id, permission, effect, reason, "
        "set_by, organization_id) VALUES (:u, 'feature:studio', 'allow', 'D22c-1 R8', "
        "'seed', CAST(:o AS uuid))"), {"u": uid, "o": org})


def _seed_workflow(conn, org: str, owner: str, name: str, graph: dict | None = None) -> str:
    wid = str(uuid.uuid4())
    conn.execute(text(
        "INSERT INTO workflows (id, name, description, owner_email, status, "
        "latest_version, organization_id) VALUES (:id, :n, '', :o, 'published', 1, "
        "CAST(:org AS uuid))"), {"id": wid, "n": name, "o": owner, "org": org})
    conn.execute(text(
        "INSERT INTO workflow_versions (workflow_id, version, serialized, published_by, "
        "organization_id) VALUES (:w, 1, CAST(:s AS jsonb), 'seed', CAST(:org AS uuid))"),
        {"w": wid, "s": json.dumps(graph or _trivial()), "org": org})
    return wid


async def _drain_runs() -> None:
    tasks = [t for t in asyncio.all_tasks()
             if t.get_name().startswith(("workflow-run:", "workflow-resume:"))]
    if tasks:
        await asyncio.wait(tasks, timeout=30)


def _on_app_role(w: Any, body: Any, ambient: str | None = None) -> Any:
    """Run *body* on the app-role engine, with *ambient* as the bound tenant."""
    from tests.unit._tenant_ladder import tenant_engine_scope

    async def _go() -> Any:
        async with tenant_engine_scope(w.app_dsn):
            token = bind_tenant(ambient) if ambient else None
            try:
                return await asyncio.wait_for(body(), _WAIT)
            finally:
                await _drain_runs()
                if token is not None:
                    release_tenant(token)

    return asyncio.run(_go())


async def _make_package(org: str, member: str, *, access: bool) -> SimpleNamespace:
    from gateway.db import tenant_session
    from gateway.studio import objects_store, packages_store

    from tests.unit.test_studio_draft_live_r8 import go_live

    async with tenant_session(org) as db:
        made = await packages_store.create_package(db, member, _manifest(),
                                                   author=packages_store.NO_HISTORY)
        await go_live(db, member, made.id)
        obj = await objects_store.define_object(db, member, package_id=made.id,
                                                name="visit", fields=_FIELDS)
        assert obj is not None
        assert await objects_store.set_constraints(db, obj.id, _RULES, package_id=made.id)
        if access:
            assert await objects_store.set_access(db, obj.id, _ACCESS, package_id=made.id)
    return SimpleNamespace(id=made.id, visit=obj.id)


@pytest.fixture(scope="module")
def world():
    from tests.unit.test_h3_rls_promotion_rehearsal import _clone_promoted_database

    admin_url = make_url(_URL)
    dedicated = f"{admin_url.database}{_SUFFIX}"
    _clone_promoted_database(admin_url, dedicated)
    ded_admin_url = admin_url.set(database=dedicated)
    eng = create_engine(ded_admin_url, future=True)
    _grant_app_role(ded_admin_url, dedicated)
    ns = SimpleNamespace(admin_engine=eng, wf={})
    ns.org = {"A": str(uuid.uuid4()), "B": str(uuid.uuid4())}
    ns.app_dsn = admin_url.set(
        database=dedicated, username=_APP_ROLE, password=_APP_PW,
    ).render_as_string(hide_password=False)
    with eng.begin() as conn:
        for tag, oid in ns.org.items():
            conn.execute(text(
                "INSERT INTO organization (id, slug, display_name) VALUES (:id, :s, :s)"),
                {"id": oid, "s": f"wfrecrun-{tag.lower()}"})
        for email in (OWNER_A, E1, E2, LEAD):
            _seed_member(conn, ns.org["A"], email)
        _seed_member(conn, ns.org["B"], OWNER_B)

    async def packages() -> None:
        ns.pkg = await _make_package(ns.org["A"], OWNER_A, access=True)
        ns.pkg2 = await _make_package(ns.org["A"], OWNER_A, access=False)
        ns.pkg_b = await _make_package(ns.org["B"], OWNER_B, access=False)

    _on_app_role(ns, packages)
    with eng.begin() as conn:
        ns.wf["On update"] = _seed_workflow(conn, ns.org["A"], OWNER_A, "On update")
        ns.wf["On breach"] = _seed_workflow(conn, ns.org["A"], OWNER_A, "On breach")
        ns.wf["Echo"] = _seed_workflow(conn, ns.org["A"], OWNER_A, "Echo", _echo())
        ns.wf["In B"] = _seed_workflow(conn, ns.org["B"], OWNER_B, "In B")
    yield ns
    eng.dispose()
    _drop_database(admin_url, dedicated)


@pytest.fixture
def w(world, monkeypatch):
    """Both orgs on both lists. No run, record or trigger is left from the
    last test."""
    from gateway.package_host import flags as host_flags
    from gateway.routes.workflows import scheduler
    from ingestion import event_hooks

    monkeypatch.delenv("WORKFLOW_SCHEDULER_ENABLED", raising=False)
    monkeypatch.setattr(get_settings(), "studio_orgs", ",".join(world.org.values()))
    monkeypatch.setattr(host_flags, "package_host_orgs", lambda: frozenset())
    monkeypatch.setattr(unattended, "get_settings", lambda: SimpleNamespace(
        workflow_unattended_orgs=",".join(world.org.values())))
    scheduler._timer_cursor.clear()
    event_hooks.clear_event_sinks()
    event_hooks.register_event_sink(triggers.dispatch_event)
    with world.admin_engine.begin() as c:
        c.execute(text("DELETE FROM workflow_runs"))
        c.execute(text("DELETE FROM studio_records"))
        c.execute(text("DELETE FROM workflow_triggers"))
    yield world
    event_hooks.clear_event_sinks()


def _create(w: Any, *, tech: str, due: str | None = None, pkg: Any = None) -> str:
    from gateway.db import tenant_session
    from gateway.studio import objects_store

    pkg = pkg or w.pkg

    async def body() -> str:
        async with tenant_session(w.org["A"]) as db:
            data: dict[str, Any] = {"title": "Visit", "tech": tech}
            if due is not None:
                data["due"] = due
            rec = await objects_store.create_record(db, OWNER_A, pkg.visit, data,
                                                    package_id=pkg.id, viewer=Viewer(OWNER_A))
            assert rec is not None
            return rec.id

    return _on_app_role(w, body)


def _delete(w: Any, rid: str) -> None:
    from gateway.db import tenant_session
    from gateway.studio import objects_store

    async def body() -> None:
        async with tenant_session(w.org["A"]) as db:
            assert await objects_store.delete_record(db, OWNER_A, w.pkg.visit, rid,
                                                     package_id=w.pkg.id,
                                                     viewer=Viewer(OWNER_A))

    _on_app_role(w, body)


_NO_CHANGED = object()


def _seed_runs(w: Any, rid: str, n: int, *, org: str | None = None, pkg: str | None = None,
               event: str = "studio.record.updated", changed: Any = ("title",),
               rule: str | None = None, at: int = 0, change: int | None = None,
               started: Any = None) -> list[str]:
    """*n* runs of the record *rid*, a second apart, oldest first, from *at*
    seconds after the DB clock, or after *started*. Each names a member in
    ``started_by`` and holds a payload, to show that neither leaves. *changed*
    is the ``changed`` of the payload, and ``_NO_CHANGED`` leaves it out.
    *change* is the ``change_id`` of each run (fix round 3)."""
    ids: list[str] = []
    with w.admin_engine.begin() as c:
        for i in range(n):
            rid_run = str(uuid.uuid4())
            c.execute(text(
                "INSERT INTO workflow_runs (id, workflow_id, workflow_name, version, "
                "trigger_kind, trigger_payload, status, started_by, started_at, "
                "organization_id, package_id, record_id, change_id) VALUES (CAST(:id AS uuid), "
                "CAST(:wf AS uuid), :name, 1, 'event', CAST(:tp AS jsonb), 'succeeded', "
                "'secret@a.wfrecrun.test', "
                "coalesce(CAST(:started AS timestamptz), now()) + make_interval(secs => :ago), "
                "CAST(:org AS uuid), CAST(:pkg AS uuid), CAST(:rid AS uuid), "
                "CAST(:chg AS bigint))"),
                {"id": rid_run, "wf": w.wf["On update"], "name": f"Run {i}",
                 "tp": json.dumps({"event_type": event, "secret": "payload text",
                                   **({} if changed is _NO_CHANGED else {"changed": (
                                       list(changed) if isinstance(changed, tuple | list)
                                       else changed)}),
                                   **({} if rule is None else {"rule": rule})}),
                 "ago": at + i, "org": org or w.org["A"], "pkg": pkg or w.pkg.id,
                 "rid": rid, "chg": change, "started": started})
            ids.append(rid_run)
    return ids


def _user(org: str, email: str) -> UserContext:
    return UserContext(email=email, role=UserRole.EMPLOYEE,
                       access=build_access(["feature:studio"]), organization_id=org)


class _Request:
    def __init__(self, payload: Any) -> None:
        self._raw = json.dumps(payload).encode("utf-8")
        self.method, self.headers = "POST", {}
        self.url = SimpleNamespace(path="/studio/apps/x/actions/runs")
        self.query_params: dict[str, str] = {}

    async def stream(self) -> Any:
        yield self._raw


def _door(w: Any, tag: str, email: str, pid: str, payload: Any) -> tuple[int, Any]:
    org = w.org[tag]

    async def body() -> tuple[int, Any]:
        try:
            found = await invoke.invoke_action(pid, "runs", request=_Request(payload),
                                               user=_user(org, email))
            return 200, json.loads(json.dumps(found, default=str))
        except HTTPException as exc:
            return exc.status_code, exc.detail

    return _on_app_role(w, body, ambient=org)


def _as_viewer(w: Any, viewer: Viewer, rid: str, *, pkg: Any = None, **page: Any) -> Any:
    """The executor of the door, in a session of org A, for a viewer with
    roles. C8b gives a member the roles of a role map, so the door path of a
    member with roles is the executor with that viewer."""
    from gateway.db import tenant_session
    from gateway.studio import packages_store

    pkg = pkg or w.pkg

    async def body() -> Any:
        async with tenant_session(w.org["A"]) as db:
            package = await packages_store.get_package(db, OWNER_A, pkg.id)
            assert package is not None
            out = invoke._Outcome(action="runs")
            ref = parse_uses("object:visit.runs")
            await invoke._run_object_runs(db, package, ref,
                                          json.dumps({"id": rid, **page}).encode(), out,
                                          viewer)
            return out

    return _on_app_role(w, body, ambient=w.org["A"])


# ── h. The clone ─────────────────────────────────────────────────────────────


def test_r8_the_promoted_clone_has_the_link_columns_and_the_index(w) -> None:
    with w.admin_engine.connect() as c:
        cols = dict(c.execute(text(
            "SELECT column_name, is_nullable FROM information_schema.columns "
            "WHERE table_name = 'workflow_runs' AND column_name IN "
            "('package_id', 'record_id', 'organization_id')")).fetchall())
        index = c.execute(text(
            "SELECT indexdef FROM pg_indexes WHERE indexname = 'workflow_runs_record_idx'"
        )).scalar()
        forced = c.execute(text(
            "SELECT relforcerowsecurity FROM pg_class WHERE relname = 'workflow_runs'")).scalar()
    assert cols == {"package_id": "YES", "record_id": "YES", "organization_id": "NO"}
    assert index is not None and "(package_id, record_id, started_at, id)" in index
    assert "WHERE (record_id IS NOT NULL)" in index
    assert forced is True


# ── a. The owner, in pages ───────────────────────────────────────────────────


def test_r8_the_owner_reads_three_runs_in_pages_of_two(w) -> None:
    rid = _create(w, tech=E1)
    ids = _seed_runs(w, rid, 3)
    status, first = _door(w, "A", OWNER_A, w.pkg.id, {"id": rid, "limit": 2})
    assert status == 200, first
    assert [r["id"] for r in first["runs"]] == ids[:2]
    assert first["next"] == ids[1]
    status, second = _door(w, "A", OWNER_A, w.pkg.id,
                           {"id": rid, "limit": 2, "after": first["next"]})
    assert status == 200, second
    assert [r["id"] for r in second["runs"]] == ids[2:] and second["next"] is None
    for row in (*first["runs"], *second["runs"]):
        assert set(row) == _ANSWER_KEYS
        assert row["trigger"] == "updated" and row["status"] == "succeeded"
    text_of = json.dumps([first, second])
    for word in ("secret", "payload text", "started_by", "trigger_payload", "delivery_key"):
        assert word not in text_of, word
    with w.admin_engine.connect() as c:
        rows = c.execute(text("SELECT detail FROM app_audit WHERE app_id = CAST(:p AS uuid) "
                              "ORDER BY id DESC LIMIT 2"), {"p": w.pkg.id}).scalars().all()
    for row in rows:
        detail = row if isinstance(row, dict) else json.loads(row)
        assert detail == {"action": "runs", "uses": "object:visit.runs", "class": "A",
                          "outcome": "ran"}


def test_r8_an_after_of_another_record_is_422(w) -> None:
    rid, other = _create(w, tech=E1), _create(w, tech=E1)
    [foreign] = _seed_runs(w, other, 1)
    _seed_runs(w, rid, 1)
    status, got = _door(w, "A", OWNER_A, w.pkg.id, {"id": rid, "after": foreign})
    assert status == 422, got
    assert got["code"] == "query_value_invalid"


# ── b. The row rule ──────────────────────────────────────────────────────────


def test_r8_a_viewer_whose_row_rule_does_not_read_the_record_gets_no_run(w) -> None:
    rid = _create(w, tech=E1)
    # Each run names the create row: a strict viewer reads only a run with a row.
    ids = _seed_runs(w, rid, 2, change=_changes_of(w, rid)[0][0])
    hidden = _as_viewer(w, Viewer(E2, frozenset({"tech"})), rid)
    assert hidden.missing is True and hidden.runs is None
    mine = _as_viewer(w, Viewer(E1, frozenset({"tech"})), rid)
    assert [r.id for r in mine.runs.runs] == ids
    lead = _as_viewer(w, Viewer(LEAD, frozenset({"lead"})), rid)
    assert [r.id for r in lead.runs.runs] == ids
    stranger = _as_viewer(w, Viewer(E2, frozenset({"intern"})), rid)
    assert stranger.missing is True
    # Another member reaches no package of the owner through the door.
    status, _ = _door(w, "A", E2, w.pkg.id, {"id": rid})
    assert status == 404


# ── c. The wall of the org ───────────────────────────────────────────────────


def test_r8_org_b_reads_no_run_of_org_a(w) -> None:
    rid = _create(w, tech=E1)
    _seed_runs(w, rid, 2)
    status, _ = _door(w, "B", OWNER_B, w.pkg.id, {"id": rid})
    assert status == 404
    status, got = _door(w, "B", OWNER_B, w.pkg_b.id, {"id": rid})
    assert status == 404, got
    # The statement itself, in a session of org B, with the ids of org A.
    from gateway.db import tenant_session

    async def body() -> Any:
        async with tenant_session(w.org["B"]) as db:
            return await record_runs.read_record_runs(
                db, organization_id=w.org["B"], package_id=w.pkg.id, record_id=rid)

    assert _on_app_role(w, body).runs == ()
    # A row of org B that names the package and the record of org A stays in org B.
    _seed_runs(w, rid, 1, org=w.org["B"])
    status, got = _door(w, "A", OWNER_A, w.pkg.id, {"id": rid})
    assert status == 200 and len(got["runs"]) == 2


# ── d. A deleted record ──────────────────────────────────────────────────────


def test_r8_only_the_owner_reads_the_runs_of_a_deleted_record(w) -> None:
    rid = _create(w, tech=E1)
    ids = _seed_runs(w, rid, 2, event="studio.record.deleted")
    _delete(w, rid)
    status, got = _door(w, "A", OWNER_A, w.pkg.id, {"id": rid})
    assert status == 200, got
    assert [r["id"] for r in got["runs"]] == ids
    assert {r["trigger"] for r in got["runs"]} == {"deleted"}
    for viewer in (Viewer(E1, frozenset({"tech"})), Viewer(LEAD, frozenset({"lead"}))):
        assert _as_viewer(w, viewer, rid).missing is True
    # A record id that never was, with no run, is 404 for the owner too.
    status, _ = _door(w, "A", OWNER_A, w.pkg.id, {"id": str(uuid.uuid4())})
    assert status == 404


# ── e. Another package ───────────────────────────────────────────────────────


def test_r8_a_run_of_another_package_with_the_same_record_id_is_hidden(w) -> None:
    rid = _create(w, tech=E1)
    mine = _seed_runs(w, rid, 1)
    _seed_runs(w, rid, 2, pkg=w.pkg2.id)
    status, got = _door(w, "A", OWNER_A, w.pkg.id, {"id": rid})
    assert status == 200 and [r["id"] for r in got["runs"]] == mine


# ── f. A real record event ───────────────────────────────────────────────────


def _listen_update(w: Any) -> None:
    with w.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO workflow_triggers (workflow_id, kind, config, enabled, "
            "organization_id) VALUES (CAST(:w AS uuid), 'event', CAST(:c AS jsonb), true, "
            "CAST(:o AS uuid))"),
            {"w": w.wf["On update"], "o": w.org["A"], "c": json.dumps({
                "source": "studio", "event_type": "studio.record.updated",
                "filter": {"package_id": w.pkg.id}})})


def _links(w: Any, name: str) -> list[tuple[Any, ...]]:
    with w.admin_engine.connect() as c:
        return [tuple(r) for r in c.execute(text(
            "SELECT CAST(package_id AS text), CAST(record_id AS text), status "
            "FROM workflow_runs WHERE workflow_id = CAST(:w AS uuid) ORDER BY started_at"),
            {"w": w.wf[name]}).fetchall()]


def test_r8_a_real_record_event_of_the_door_writes_the_link(w) -> None:
    """The emit of the door, after a write that committed. The run of the
    listening workflow names the package and the record. A webhook-shaped
    dispatch with the same payload starts a run with no link."""
    _listen_update(w)
    rid = _create(w, tech=E1)

    async def emit() -> None:
        from gateway.db import tenant_session
        from gateway.studio import objects_store, packages_store

        async with tenant_session(w.org["A"]) as db:
            package = await packages_store.get_package(db, OWNER_A, w.pkg.id)
            obj = await objects_store.get_object_by_name(db, "visit", package_id=w.pkg.id)
            rec = await objects_store.get_record(db, obj.id, rid, package_id=w.pkg.id,
                                                 viewer=Viewer(OWNER_A))
        out = invoke._Outcome(action="save")
        out.record = rec
        out.event = (invoke.RECORD_EVENT_TYPES["update"], invoke._record_payload(
            package, obj, "update", rid, OWNER_A, ["title"]))
        await invoke._emit_record_event(out, w.org["A"])

    _on_app_role(w, emit, ambient=w.org["A"])
    assert _links(w, "On update") == [(w.pkg.id, rid, "succeeded")]
    status, got = _door(w, "A", OWNER_A, w.pkg.id, {"id": rid})
    assert status == 200 and [r["trigger"] for r in got["runs"]] == ["updated"]
    assert got["runs"][0]["workflow_name"] == "On update"

    # The forged twin: the same payload through the dispatcher, as a webhook.
    _on_app_role(w, lambda: triggers.dispatch_event(
        "studio", "studio.record.updated",
        {"package_id": w.pkg.id, "record_id": rid, "object": "visit", "op": "update"}),
        ambient=w.org["A"])
    links = _links(w, "On update")
    assert len(links) == 2 and links[1][:2] == (None, None)


# ── g. A real timer breach ───────────────────────────────────────────────────


def test_r8_a_real_timer_breach_writes_the_link(w) -> None:
    from acb_common.studio_rules import parse_rule
    from gateway.routes.workflows import scheduler
    from gateway.studio.objects_store import timer_print

    config = {"source": "studio", "event_type": "studio.record.breached",
              "filter": {"package_id": w.pkg.id, "object": "visit", "op": "breach",
                         "timer": "sla"},
              "timer_arm": timer_print(parse_rule(_TIMER))}
    with w.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO workflow_triggers (workflow_id, kind, config, enabled, last_fired_at, "
            "organization_id) VALUES (CAST(:w AS uuid), 'event', CAST(:c AS jsonb), true, "
            "now() - interval '1 hour', CAST(:o AS uuid))"),
            {"w": w.wf["On breach"], "c": json.dumps(config), "o": w.org["A"]})
        due = str(c.execute(text(
            "SELECT to_char((now() - interval '1 minute') AT TIME ZONE 'UTC', "
            "'YYYY-MM-DD\"T\"HH24:MI:SS.US\"Z\"')")).scalar())
    rid = _create(w, tech=E1, due=due)
    _on_app_role(w, lambda: scheduler.scan_due_waits())
    assert _links(w, "On breach") == [(w.pkg.id, rid, "succeeded")]
    status, got = _door(w, "A", OWNER_A, w.pkg.id, {"id": rid})
    assert status == 200 and [r["trigger"] for r in got["runs"]] == ["breach"]


# ── i. The hide of the history (review P2, cut a) ────────────────────────────

AS_E1 = Viewer(E1, frozenset({"tech"}))
AS_E2 = Viewer(E2, frozenset({"tech"}))
AS_LEAD = Viewer(LEAD, frozenset({"lead"}))


def _walk(w: Any, viewer: Viewer, rid: str) -> list[tuple[str, str | None]]:
    """Each page of the runs of *rid* for *viewer*, with a limit of 1: the run
    of the page and its ``next``."""
    out: list[tuple[str, str | None]] = []
    after: str | None = None
    while True:
        page = {"limit": 1} if after is None else {"limit": 1, "after": after}
        got = _as_viewer(w, viewer, rid, **page)
        assert got.query_error is None and got.runs is not None, got
        assert len(got.runs.runs) == 1
        out.append((got.runs.runs[0].id, got.runs.next))
        if got.runs.next is None:
            return out
        after = got.runs.next


def _changes_of(w: Any, rid: str) -> list[tuple[int, str, list[str], Any]]:
    """The history rows of *rid*, oldest first: the id, the op, the keys and the time."""
    with w.admin_engine.connect() as c:
        return [(int(r[0]), str(r[1]), sorted(r[2]), r[3]) for r in c.execute(text(
            "SELECT id, op, (SELECT coalesce(array_agg(k), '{}') FROM jsonb_object_keys(changes) k), "
            "at FROM studio_record_changes WHERE record_id = CAST(:r AS uuid) ORDER BY id"),
            {"r": rid}).fetchall()]


def _update(w: Any, rid: str, data: dict[str, Any]) -> int | None:
    """The owner updates *rid* through the store. Answers the id of the history
    row of the write, or None when the write changed no value."""
    from gateway.db import tenant_session
    from gateway.studio import objects_store

    async def body() -> int | None:
        async with tenant_session(w.org["A"]) as db:
            with objects_store.collect_change_ids() as ids:
                assert await objects_store.update_record(
                    db, OWNER_A, w.pkg.visit, rid, data, package_id=w.pkg.id,
                    viewer=Viewer(OWNER_A))
            return ids[0]

    return _on_app_role(w, body)


def _door_update(w: Any, rid: str, data: dict[str, Any]) -> None:
    """The owner updates *rid* through the write of the door, and the door
    emits its record event after the commit: the real path of a run."""
    from gateway.db import tenant_session
    from gateway.studio import packages_store

    async def body() -> None:
        out = invoke._Outcome(action="save")
        async with tenant_session(w.org["A"]) as db:
            package = await packages_store.get_package(db, OWNER_A, w.pkg.id)
            await invoke._do_object_write(db, OWNER_A, package, parse_uses("object:visit.update"),
                                          json.dumps({"id": rid, "data": data}).encode(), out)
            assert out.fail is None and out.record is not None, out
        await invoke._emit_record_event(out, w.org["A"])

    _on_app_role(w, body, ambient=w.org["A"])


def test_r8_a_viewer_reads_a_run_only_when_the_history_shows_its_change(w) -> None:
    """``cost`` and ``secret_due`` are hidden from ``tech``. Each run names the
    history row of its write (fix round 3). E1 reads a run only when the history
    of E1 shows that row: the create, and an update that changed ``title``.
    E1 reads no run of an update that changed only hidden keys, also when the
    body named an unchanged shown key. E1 reads no run of a write with no row,
    no breach of the hidden timer, no breach with no row and no other event.
    A walk of one run on each page skips no run and repeats none. An ``after``
    that E1 cannot read is the 422 of a run of another record. The owner and
    ``lead`` read each run."""
    rid = _create(w, tech=E1)
    c_create = _changes_of(w, rid)[-1][0]
    c_hidden = _update(w, rid, {"cost": 5})
    c_shown = _update(w, rid, {"cost": 6, "title": "B"})
    c_probe = _update(w, rid, {"title": "B", "cost": 7})  # title is unchanged
    assert _update(w, rid, {"title": "B"}) is None  # no value changed, no row
    c_tail = _update(w, rid, {"secret_due": "2026-01-01T00:00:00Z"})
    keys = {i: k for i, _, k, _ in _changes_of(w, rid)}
    assert keys[c_hidden] == ["cost"] and keys[c_probe] == ["cost"]
    assert keys[c_shown] == ["cost", "title"] and keys[c_tail] == ["secret_due"]

    created = _seed_runs(w, rid, 1, event="studio.record.created", changed=_NO_CHANGED,
                         change=c_create)
    hidden = _seed_runs(w, rid, 1, changed=["cost"], at=1, change=c_hidden)
    shown = _seed_runs(w, rid, 1, changed=["cost", "title"], at=2, change=c_shown)
    probe = _seed_runs(w, rid, 1, changed=["cost", "title"], at=3, change=c_probe)
    noop = _seed_runs(w, rid, 1, changed=["title"], at=4)
    breach = _seed_runs(w, rid, 1, event="studio.record.breached", changed=_NO_CHANGED,
                        rule="sla", at=5, change=c_probe)
    secret = _seed_runs(w, rid, 1, event="studio.record.breached", changed=_NO_CHANGED,
                        rule="secret", at=6, change=c_probe)
    bare = _seed_runs(w, rid, 1, event="studio.record.breached", changed=_NO_CHANGED,
                      rule="sla", at=7)
    other = _seed_runs(w, rid, 1, event="studio.form.submitted", changed=_NO_CHANGED, at=8,
                       change=c_shown)
    foreign = _seed_runs(w, rid, 1, at=9, change=_changes_of(w, _create(w, tech=E1))[0][0])
    tail = _seed_runs(w, rid, 1, changed=["secret_due"], at=10, change=c_tail)
    every = (created + hidden + shown + probe + noop + breach + secret + bare + other
             + foreign + tail)
    visible = created + shown + breach

    mine = _as_viewer(w, AS_E1, rid)
    assert [r.id for r in mine.runs.runs] == visible and mine.runs.next is None
    assert [r.trigger for r in mine.runs.runs] == ["created", "updated", "breach"]
    walk = _walk(w, AS_E1, rid)
    assert [run for run, _ in walk] == visible
    assert [nxt for _, nxt in walk] == [*visible[:-1], None]
    for cut in (hidden, probe, noop, secret, bare, other, foreign, tail):
        refused = _as_viewer(w, AS_E1, rid, after=cut[0])
        assert refused.query_error is not None and refused.runs is None
        assert refused.query_error.code == "query_value_invalid"
    # The owner and lead read each run, in order.
    assert [r.id for r in _as_viewer(w, AS_LEAD, rid).runs.runs] == every
    status, got = _door(w, "A", OWNER_A, w.pkg.id, {"id": rid})
    assert status == 200 and [r["id"] for r in got["runs"]] == every


def test_r8_the_verifier_probe_an_unchanged_shown_key_beside_a_hidden_one(w) -> None:
    """The probe of the delta verify, end to end. The owner saves ``{title:
    unchanged, cost: 5}`` through the door, and a workflow listens. The run
    names the history row of the write, which holds only ``cost``. The event
    still names both keys in ``changed``. The history of E1 shows no row, so
    the runs of E1 show no run. The owner reads the run."""
    _listen_update(w)
    rid = _create(w, tech=E1)
    _door_update(w, rid, {"title": "Visit", "cost": 5})
    [(change, op, keys, _)] = _changes_of(w, rid)[1:]
    assert (op, keys) == ("update", ["cost"])
    with w.admin_engine.connect() as c:
        [(run_change, changed)] = c.execute(text(
            "SELECT change_id, trigger_payload->'changed' FROM workflow_runs "
            "WHERE record_id = CAST(:r AS uuid)"), {"r": rid}).fetchall()
    assert run_change == change and changed == ["cost", "title"]
    assert _as_viewer(w, AS_E1, rid).runs.runs == ()
    status, got = _door(w, "A", OWNER_A, w.pkg.id, {"id": rid})
    assert status == 200 and [r["trigger"] for r in got["runs"]] == ["updated"]
    # A save that changes no value writes no history row, and its run names none.
    _door_update(w, rid, {"title": "Visit"})
    with w.admin_engine.connect() as c:
        assert sorted(c.execute(text(
            "SELECT change_id IS NULL FROM workflow_runs WHERE record_id = CAST(:r AS uuid)"),
            {"r": rid}).scalars()) == [False, True]
    assert _as_viewer(w, AS_E1, rid).runs.runs == ()
    status, got = _door(w, "A", OWNER_A, w.pkg.id, {"id": rid})
    assert status == 200 and len(got["runs"]) == 2


# ── j. The scope start of a row rule (review P2, cut b) ──────────────────────


def test_r8_a_viewer_who_got_a_record_by_a_move_reads_runs_from_the_move_on(w) -> None:
    """The visit was E2's. A write ran then, and the owner moved the visit to
    E1. The run of the old write started AFTER the move began, but its change
    is before the move: the probe of the delta verify. E1 reads only the runs
    of the move and after, by change id and never by time. An ``after`` of a
    run before the move is 422. E2 now reads nothing, and ``lead`` and the
    owner read each run."""
    rid = _create(w, tech=E2)
    c_old = _update(w, rid, {"title": "Old"})
    c_move = _update(w, rid, {"tech": E1})
    move_at = next(at for i, _, _, at in _changes_of(w, rid) if i == c_move)
    late = _seed_runs(w, rid, 1, change=c_old, started=move_at, at=1)
    moved = _seed_runs(w, rid, 1, change=c_move, started=move_at, at=2)
    breach_old = _seed_runs(w, rid, 1, event="studio.record.breached", changed=_NO_CHANGED,
                            rule="sla", change=c_old, started=move_at, at=3)
    breach_new = _seed_runs(w, rid, 1, event="studio.record.breached", changed=_NO_CHANGED,
                            rule="sla", change=c_move, started=move_at, at=4)
    every = late + moved + breach_old + breach_new
    mine = _as_viewer(w, AS_E1, rid)
    assert [r.id for r in mine.runs.runs] == moved + breach_new
    for cut in (late, breach_old):
        refused = _as_viewer(w, AS_E1, rid, after=cut[0])
        assert refused.query_error is not None
        assert refused.query_error.code == "query_value_invalid"
    assert _as_viewer(w, AS_E2, rid).missing is True
    assert [r.id for r in _as_viewer(w, AS_LEAD, rid).runs.runs] == every
    status, got = _door(w, "A", OWNER_A, w.pkg.id, {"id": rid})
    assert status == 200 and [r["id"] for r in got["runs"]] == every


def test_r8_a_real_breach_names_the_last_change_of_the_record(w) -> None:
    """The timer scan reads the last history row in the statement of its due
    read, and its run names that row."""
    from acb_common.studio_rules import parse_rule
    from gateway.routes.workflows import scheduler
    from gateway.studio.objects_store import timer_print

    config = {"source": "studio", "event_type": "studio.record.breached",
              "filter": {"package_id": w.pkg.id, "object": "visit", "op": "breach",
                         "timer": "sla"},
              "timer_arm": timer_print(parse_rule(_TIMER))}
    with w.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO workflow_triggers (workflow_id, kind, config, enabled, last_fired_at, "
            "organization_id) VALUES (CAST(:w AS uuid), 'event', CAST(:c AS jsonb), true, "
            "now() - interval '1 hour', CAST(:o AS uuid))"),
            {"w": w.wf["On breach"], "c": json.dumps(config), "o": w.org["A"]})
        due = str(c.execute(text(
            "SELECT to_char((now() - interval '1 minute') AT TIME ZONE 'UTC', "
            "'YYYY-MM-DD\"T\"HH24:MI:SS.US\"Z\"')")).scalar())
    rid = _create(w, tech=E2, due=due)
    last = _update(w, rid, {"tech": E1})
    _on_app_role(w, lambda: scheduler.scan_due_waits())
    with w.admin_engine.connect() as c:
        assert c.execute(text(
            "SELECT change_id FROM workflow_runs WHERE record_id = CAST(:r AS uuid)"),
            {"r": rid}).scalars().all() == [last]
    assert [r.trigger for r in _as_viewer(w, AS_E1, rid).runs.runs] == ["breach"]


# ── SHARE-1e. The run read of the Workflows app ──────────────────────────────

_FULL = {"source": "studio", "event_type": "studio.record.updated", "object": "visit",
         "object_id": "obj-1", "op": "update", "actor": LEAD, "changed": ["cost"],
         "record_id": "11111111-0000-4000-8000-000000000001", "organization_id": "org-a"}


def _steps(payload: dict[str, Any]) -> dict[str, Any]:
    """The output of each step of :func:`_echo`."""
    return {"start": payload, "copy": {"value": payload},
            "done": {"value": {"text": "end", "deep": [payload]}}}


#: The hub events of each stored run, as the real engine sent them.
_HUB_EVENTS: dict[str, list[dict[str, Any]]] = {}


def _stored_run(w: Any, payload: dict[str, Any], *, by: str, kind: str = "event",
                link: str | None = None, version: int = 1) -> str:
    """One run of org A that the real engine ran with the full *payload*, as
    the owner's run and as each run of before the rule. It is over, so its hub
    is gone, and :data:`_HUB_EVENTS` keeps the events."""
    from gateway.routes.workflows import service

    async def body() -> str:
        return await service.start_run(
            workflow_id=w.wf["Echo"], workflow_name="Echo", version=version,
            serialized=_echo(), trigger_kind=kind, trigger_payload=payload, started_by=by,
            organization_id=w.org["A"], package_id=link,
            record_id=None if link is None else payload["record_id"])

    run_id: str = _on_app_role(w, body, ambient=w.org["A"])
    _HUB_EVENTS[run_id] = service._HUBS.pop(run_id).events
    return run_id


def _read_run(w: Any, run_id: str, email: str, tag: str = "A") -> Any:
    from gateway.routes.workflows import runs

    async def body() -> Any:
        try:
            got = await runs.get_run(run_id, user=_user(w.org[tag], email))
        except HTTPException as exc:
            return exc.status_code
        assert not {"package_id", "record_id", "change_id", "delivery_key"} & set(got)
        return got["trigger_payload"]

    return _on_app_role(w, body, ambient=w.org[tag])


@pytest.mark.parametrize(("by", "linked"), [
    ("event:studio", False), ("event:studio", True), ("event:studio.form", False),
    ("scheduler:timer", False), ("an old writer", True),
])
def test_r8_only_the_owner_reads_the_full_payload_of_a_stored_run(w, by, linked) -> None:
    payload = {**_FULL, "package_id": w.pkg.id, "rule": "secret", "view": "v", "action": "save"}
    run_id = _stored_run(w, payload, by=by, link=w.pkg.id if linked else None)
    assert _read_run(w, run_id, OWNER_A) == payload
    assert _read_run(w, run_id, E1) == {
        k: v for k, v in payload.items() if k not in ("record_id", "actor", "changed", "rule")}
    assert _read_run(w, run_id, OWNER_B, "B") == 404


def test_r8_the_link_decides_the_app_and_not_the_payload(w) -> None:
    """The owner of the app in the payload is not the owner of the linked app."""
    payload = {**_FULL, "package_id": w.pkg.id}
    run_id = _stored_run(w, payload, by="event:studio", link=w.pkg_b.id)
    assert "record_id" not in _read_run(w, run_id, OWNER_A)


@pytest.mark.parametrize("package_id", [
    None, "not-a-uuid", "6f0b2d3a-0000-4000-8000-0000000000ff"])
def test_r8_a_run_of_a_deleted_app_shows_the_short_payload_to_everyone(w, package_id) -> None:
    run_id = _stored_run(w, {**_FULL, "package_id": package_id}, by="event:studio")
    got = _read_run(w, run_id, OWNER_A)
    assert got["object"] == "visit"
    assert not {"record_id", "actor", "changed"} & set(got)


def test_r8_a_fault_of_the_owner_check_shows_the_short_payload(w, monkeypatch) -> None:
    from gateway.studio import access, packages_store

    run_id = _stored_run(w, {**_FULL, "package_id": w.pkg.id}, by="event:studio")

    async def dies(*_a: Any, **_k: Any) -> Any:
        raise RuntimeError("no database")

    for owner, name in ((packages_store, "get_package"), (access, "members_holding_studio")):
        with monkeypatch.context() as m:
            m.setattr(owner, name, dies)
            assert "record_id" not in _read_run(w, run_id, OWNER_A), name


def _run_again(w: Any, run_id: str, email: str) -> str:
    """"Run again" of the Workflows app: *email* starts a safe test with the stored
    input of *run_id*, on the draft of the workflow."""
    from gateway.routes.workflows import safe_test, service

    with w.admin_engine.begin() as conn:
        conn.execute(text("UPDATE workflows SET graph = CAST(:g AS jsonb) WHERE id = :w"),
                     {"g": json.dumps(_echo_draft()), "w": w.wf["Echo"]})

    async def body() -> str:
        got = await safe_test.safe_test_workflow(
            w.wf["Echo"], safe_test.SafeTestRequest(from_run_id=run_id),
            user=_user(w.org["A"], email))
        return str(got["run_id"])

    again: str = _on_app_role(w, body, ambient=w.org["A"])
    _HUB_EVENTS[again] = service._HUBS.pop(again).events
    return again


def test_r8_a_run_again_copies_no_more_than_the_member_may_read(w) -> None:
    """Without the cut, a member who does not own the app reads the whole event from a
    run of their own. The copy of the owner is as private as the first run."""
    payload = {**_FULL, "package_id": w.pkg.id}
    short = {k: v for k, v in payload.items() if k not in ("record_id", "actor", "changed")}
    first = _stored_run(w, payload, by="event:studio", link=w.pkg.id)
    mine = _run_again(w, first, E1)
    assert _read_run(w, mine, E1) == _read_run(w, mine, OWNER_A) == short
    owners = _run_again(w, first, OWNER_A)
    assert _outputs(_read_all(w, owners, OWNER_A)) == (_steps(payload), _steps(payload))
    for live in (False, True):
        found = _read_all(w, owners, E1, live=live)
        assert found[0]["trigger_payload"] == short and found[0]["run_mode"] == "safe"
        assert _is_short(payload, found)
    assert _is_short(payload, _by_chat(w, owners, E1))
    # A copy of the copy takes the cut too.
    assert _read_run(w, _run_again(w, owners, E1), OWNER_A) == short


def test_r8_the_output_of_a_run_again_is_short_for_another_member(w) -> None:
    """Task 7410. The stored input of the copy holds ``core.OTHER_INPUT``, and the output steps hold
    ``{{trigger}}``. The owner of the app reads the whole output, and another member reads the short
    one. Mutation: read ``row.trigger_payload`` in ``_cut_for`` with no ``_stored_input`` -> red."""
    from gateway.routes.workflows.core import OTHER_INPUT

    payload = {**_FULL, "package_id": w.pkg.id}
    short = {k: v for k, v in payload.items() if k not in ("record_id", "actor", "changed")}
    again = _run_again(w, _stored_run(w, payload, by="event:studio", link=w.pkg.id), OWNER_A)
    with w.admin_engine.connect() as c:
        stored = c.execute(text("SELECT trigger_payload FROM workflow_runs WHERE id = "
                                "CAST(:r AS uuid)"), {"r": again}).scalar_one()
    assert stored == {**payload, OTHER_INPUT: True}
    for email, wanted in ((OWNER_A, payload), (E1, short)):
        run, _events = _read_all(w, again, email)
        assert run["trigger_payload"] == wanted
        assert wanted in run["output"] and {"text": "end", "deep": [wanted]} in run["output"]
        assert OTHER_INPUT not in json.dumps(run)
    assert _is_short(payload, run)


@pytest.mark.parametrize("marks", [
    ("not_started",), ("no_card_since",), ("not_started", "told_at", "no_card_since")])
def test_r8_a_mark_on_the_stored_payload_does_not_open_its_copies(w, marks) -> None:
    """``record_loss`` marks the payload after the run. The copies in the later steps have
    no mark, and they take the cut all the same. In a copy of the owner they have one."""
    from gateway.routes.workflows import record_loss

    assert set(marks) <= record_loss.MARKS
    payload = {**_FULL, "package_id": w.pkg.id}
    short = {k: v for k, v in payload.items() if k not in ("record_id", "actor", "changed")}
    run_id = _stored_run(w, payload, by="event:studio", link=w.pkg.id)
    with w.admin_engine.begin() as conn:
        conn.execute(text("UPDATE workflow_runs SET trigger_payload = trigger_payload || "
                          "CAST(:m AS jsonb) WHERE id = CAST(:r AS uuid)"),
                     {"m": json.dumps(dict.fromkeys(marks, "full")), "r": run_id})
    for live in (False, True):
        found = _read_all(w, run_id, E1, live=live)
        assert _outputs(found) == (_steps(short), _steps(short))
        assert _is_short(payload, found)
    told = _by_chat(w, run_id, E1)
    assert _is_short(payload, told) and "hidden" in told
    again = _run_again(w, run_id, OWNER_A)
    assert _is_short(payload, _read_all(w, again, E1))
    assert _is_short(payload, _by_chat(w, again, E1))


def test_r8_the_row_of_a_lost_change_names_the_record_to_the_owner_only(w) -> None:
    """``triggers._record_skip`` names the record of a change that got no run."""
    payload = {"source": "studio", "event_type": "studio.record.updated",
               "package_id": w.pkg.id, "record_id": _FULL["record_id"], "change_id": 7}
    run_id = _stored_run(w, payload, by="scheduler")
    assert _read_run(w, run_id, OWNER_A) == payload
    assert _read_run(w, run_id, E1) == {
        k: v for k, v in payload.items() if k not in ("record_id", "change_id")}


@pytest.mark.parametrize(("kind", "by"), [
    ("manual", OWNER_A), ("webhook", "webhook"), ("event", "event:crm"),
    ("schedule", "scheduler"),
])
def test_r8_a_run_that_is_no_studio_event_keeps_its_payload(w, kind, by) -> None:
    payload = {**_FULL, "package_id": w.pkg.id}
    run_id = _stored_run(w, payload, by=by, kind=kind)
    assert _read_run(w, run_id, E1) == payload


def _read_all(w: Any, run_id: str, email: str, tag: str = "A",
              live: bool = False) -> tuple[Any, list[dict[str, Any]]]:
    """The answer of both routes: the run, and each event of the stream. With
    *live*, the run has a hub with the events of the engine. The end of the
    trigger step and all before it are past. The rest come live."""
    from gateway.routes.workflows import runs, service

    events = _HUB_EVENTS[run_id]
    before = json.dumps(events)
    cut = 1 + next(i for i, e in enumerate(events) if e.get("output") is not None)

    async def body() -> Any:
        user = _user(w.org[tag], email)
        try:
            got: Any = await runs.get_run(run_id, user=user)
        except HTTPException as exc:
            got = exc.status_code
        hub = service.RunHub(events=events[:cut])
        if live:
            service._HUBS[run_id] = hub
        try:
            seen: list[dict[str, Any]] = []
            async for part in (await runs.stream_run(run_id, user=user)).body_iterator:
                seen.append(json.loads(str(part).removeprefix("data: ")))
                if live and len(seen) == 1:
                    # Later, when the stream waits on its queue.
                    for event in events[cut:]:
                        asyncio.get_running_loop().call_later(
                            0.05, service._hub_emit, run_id, event)
                    asyncio.get_running_loop().call_later(0.1, service._hub_close, run_id)
            return got, seen
        finally:
            service._HUBS.pop(run_id, None)

    found = _on_app_role(w, body, ambient=w.org[tag])
    assert json.dumps(events) == before  # each reader of the hub shares the events
    return found


def _outputs(found: tuple[Any, list[dict[str, Any]]]) -> tuple[dict[str, Any], dict[str, Any]]:
    """The output of each step: from the run, and from the stream."""
    got, events = found
    return ({k: v["output"] for k, v in got["node_results"].items()},
            {e["node_id"]: e["output"] for e in events if e.get("output") is not None})


def _by_chat(w: Any, run_id: str, email: str | None, *, solo: bool = True,
             tag: str = "A") -> str:
    """The answer of the chat tool, in a chat of the verified member *email*."""
    from acb_common import bind_run_context, run_context_scope
    from orchestrator import executor, workflow_tools

    async def body() -> str:
        token = executor._RUN_SOLO_ROOM.set(solo)
        try:
            with run_context_scope():
                if email is not None:
                    bind_run_context(user=email, member_verified=True)
                return await workflow_tools.get_workflow_run(run_id)
        finally:
            executor._RUN_SOLO_ROOM.reset(token)

    out: str = _on_app_role(w, body, ambient=w.org[tag])
    return out


def _is_short(payload: dict[str, Any], shown: Any) -> bool:
    text_of = json.dumps(shown)
    return not any(x in text_of for x in (payload["record_id"], LEAD, "changed"))


@pytest.mark.parametrize("live", [False, True])
def test_r8_a_studio_run_of_the_owner_is_short_for_another_member(w, live) -> None:
    payload = {**_FULL, "package_id": w.pkg.id}
    short = {k: v for k, v in payload.items() if k not in ("record_id", "actor", "changed")}
    run_id = _stored_run(w, payload, by="event:studio", link=w.pkg.id)
    found = _read_all(w, run_id, E1, live=live)
    assert _outputs(found) == (_steps(short), _steps(short))
    assert short in found[0]["output"] and len(found[0]["output"]) == 2
    assert _is_short(payload, found)
    found = _read_all(w, run_id, OWNER_A, live=live)
    assert _outputs(found) == (_steps(payload), _steps(payload))
    assert payload in found[0]["output"]
    # Org B reads neither, also while the run is live.
    assert _read_all(w, run_id, OWNER_B, "B", live=live) == (
        404, [{"event": "error", "error": "run not found"}])


def test_r8_the_chat_tool_gives_the_full_output_to_the_owner_only(w) -> None:
    payload = {**_FULL, "package_id": w.pkg.id}
    run_id = _stored_run(w, payload, by="event:studio", link=w.pkg.id)
    from orchestrator.workflow_tools import HIDDEN_NOTE

    mine = _by_chat(w, run_id, OWNER_A)
    assert not _is_short(payload, mine) and HIDDEN_NOTE not in mine
    # Another member, a run with no member, and a chat that others can read.
    for email, solo in ((E1, True), (None, True), (OWNER_A, False)):
        out = _by_chat(w, run_id, email, solo=solo)
        assert _is_short(payload, out), (email, solo)
        assert "succeeded" in out and '"object": "visit"' in out and '"text": "end"' in out
        assert out.endswith(HIDDEN_NOTE)
    assert "lookup failed" in _by_chat(w, run_id, OWNER_B, tag="B")
    # A run of another source answers each reader as before.
    other = _stored_run(w, payload, by="event:crm")
    out = _by_chat(w, other, None)
    assert not _is_short(payload, out) and HIDDEN_NOTE not in out
    # A payload that is short already: the cut runs and hides nothing.
    short = {k: v for k, v in payload.items() if k not in ("record_id", "actor", "changed")}
    plain = _by_chat(w, _stored_run(w, short, by="event:studio"), E1)
    assert "succeeded" in plain and HIDDEN_NOTE not in plain


def test_r8_an_unknown_graph_or_a_fault_cuts_each_step(w, monkeypatch) -> None:
    from gateway.studio import access

    payload = {**_FULL, "package_id": w.pkg.id}
    lost = _stored_run(w, payload, by="event:studio", version=99)
    found = _read_all(w, lost, E1)
    assert [o["done"] for o in _outputs(found)] == [{}, {}] and _is_short(payload, found)

    async def dies(*_a: Any, **_k: Any) -> Any:
        raise RuntimeError("no database")

    monkeypatch.setattr(access, "members_holding_studio", dies)
    for live in (False, True):
        assert _is_short(payload, _read_all(w, lost, OWNER_A, live=live))
    assert _is_short(payload, _by_chat(w, lost, OWNER_A))


def test_r8_a_clamped_live_output_shows_no_preview_to_another_member(w) -> None:
    payload = {**_FULL, "package_id": w.pkg.id, "changed": [f"key_{i}" for i in range(1500)]}
    run_id = _stored_run(w, payload, by="event:studio")
    found = _read_all(w, run_id, E1, live=True)
    assert _outputs(found)[1]["copy"] == {"_truncated": True} and _is_short(payload, found)
    assert "preview" in _outputs(_read_all(w, run_id, OWNER_A, live=True))[1]["copy"]
    # A payload that is short already hides nothing, so its preview stays.
    short = {"object": "visit", "view": "v" * 9000, "package_id": w.pkg.id}
    run_id = _stored_run(w, short, by="event:studio.form")
    streamed = _outputs(_read_all(w, run_id, E1, live=True))[1]
    assert "preview" in streamed["copy"] and "preview" in streamed["start"]


def test_r8_a_run_of_another_source_asks_no_owner_and_keeps_each_step(w, monkeypatch) -> None:
    from gateway.studio import access

    asked: list[Any] = []
    monkeypatch.setattr(access, "members_holding_studio", lambda *a: asked.append(a))
    payload = {**_FULL, "package_id": w.pkg.id}
    run_id = _stored_run(w, payload, by="event:crm")
    for live in (False, True):
        assert _outputs(_read_all(w, run_id, E1, live=live)) == (_steps(payload), _steps(payload))
    assert asked == []
