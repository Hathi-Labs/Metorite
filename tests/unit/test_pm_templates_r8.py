"""WS-39 TPL-1a: the template store of Projects, on a real Postgres (R8).

Spec: ``project-docs/specs/project_management_app.md`` §14.2 (row TPL-1a) and
§14.8. Migration: the file that creates ``pm_templates``, found by CONTENT
(R1). Routes: ``gateway/routes/projects/templates.py``.

**Hermetic** (no database). The migration text, the flag reader, the three
places of a flag, the flag on each route, the manifest rows, and the payload
check: the version, an extra key, each cap, a payload nested past any parser.

**R8** (the class carries ``_DB_GATE``). The real ``/projects`` router runs
as the non-privileged role of the phase-4 rehearsal, on a database with the
whole ladder and two organizations. It proves:

* a round trip: a project with its statuses, types, custom fields, tags and a
  task tree of three levels with dates is saved and applied, and the new
  project holds each, with each date at the start plus its offset, and with
  no id of the source, no assignee and no comment;
* the same key twice makes one project, a race of two makes one project, and
  the same key with another body is 409;
* org B cannot list, read or apply a template of org A, through the routes
  and through SQL under RLS;
* the private-source rule: a project that the whole org cannot see is no
  source, and an agent with pins sees only a template whose source it sees;
* the caps refuse an oversized template on the save, on the apply and in the
  database, and a date past the range is a 422, never a 500;
* a task create in the same space does not wait for a long apply, because
  the apply reserves its task numbers first (review P1-b);
* a rename of the parent and of the space does not wait for the fill,
  because a short transaction of its own makes the project, and a move of
  the parent during the fill makes the apply answer 409 (task 2454);
* a replay during the fill waits for it and answers its project, a failed
  fill leaves nothing and the same key works again, a replay fills the
  project of a fill that died, and a refused apply spends no task number
  (task 2454);
* a status-set switch of the parent, and a move of the parent under another
  set, during the fill make the apply answer 409. A stopped fill leaves
  nothing, a failed fill keeps a task of another member, and the save clamps
  a far offset (task 2454, repair 1);
* two applies of the same moment into a space that lacks a type and a field
  both land, with one row of each (review P2-b);
* a caller without ``projects:settings:write`` keeps the parent's status set,
  and each task maps to the lane of its stage (review P2-c);
* one template reads by its id (review P3-b);
* each route answers 404 with the flag off, and writes nothing;
* each new table has FORCE row level security.

**Mutations this suite catches.** Commit first, and restore from HEAD.

* M1. ``save_template``: drop the check of ``_org_reader`` ->
  ``test_a_project_that_the_whole_org_cannot_see_is_no_source``.
* M2. ``apply_template``: answer a claimed key as a new apply (skip
  ``_replay``) -> ``test_the_same_key_twice_makes_one_project``.
* M3. ``require_templates``: do nothing ->
  ``test_with_the_flag_off_every_route_answers_404``.
* M4. ``_reach_clause``: answer nothing for an agent ->
  ``test_an_agent_with_pins_sees_only_a_template_whose_source_it_sees``.
* M5. ``parse_payload``: drop the depth check ->
  ``test_the_caps_refuse_an_oversized_template``.
* M10. ``_apply_tasks``: pass no reserved number (``task_number=None``) ->
  ``test_a_task_create_in_the_space_does_not_wait_for_an_apply``.
* M11. ``_TYPE_INSERT_SQL`` and ``_FIELD_INSERT_SQL``: drop ``ON CONFLICT DO
  NOTHING`` -> ``test_two_applies_of_one_moment_both_land``.
* M12. ``_apply_statuses``: drop the test of ``can_manage_settings`` ->
  ``test_without_the_settings_right_the_project_keeps_the_parent_set``.
* M13. ``_offset_day``: no range check ->
  ``test_a_date_past_the_range_is_a_422``.
* M14. ``_fill_project``: make the project there with ``create_node_in`` ->
  ``test_a_rename_above_the_project_does_not_wait_for_the_fill`` and
  ``test_the_fill_never_makes_the_project``.
* M15. ``_CLAIMED_UPDATE_SQL``: drop ``FOR UPDATE`` ->
  ``test_a_replay_during_the_fill_waits_and_answers_its_project``.
* M16. ``_discard``: do nothing ->
  ``test_a_failed_fill_leaves_nothing_and_the_key_works_again``.
* M17. ``_settled``: answer True for a claim with a project ->
  ``test_a_replay_fills_the_project_of_a_fill_that_died``.
* M18. ``_reserve``: drop ``check_new_child`` ->
  ``test_a_refused_apply_spends_no_task_number``.
* M19. ``_fill_project``: drop the root check at its end ->
  ``test_a_move_above_the_project_during_the_fill_answers_409``.
* M20. ``_fill_project``: drop the status owner check at its end ->
  ``test_a_status_set_switch_above_the_project_during_the_fill_answers_409``
  and ``test_a_move_under_another_set_during_the_fill_answers_409``.
* M21. ``_fill``: catch ``Exception`` only ->
  ``test_a_stopped_fill_leaves_nothing_and_the_key_works_again``.
* M22. ``_DISCARD_SQL``: drop the task test ->
  ``test_a_failed_fill_keeps_the_work_of_another_member``.
* M23. ``build_payload``: no clamp ->
  ``test_the_payload_of_a_save_clamps_a_far_offset``.

Run::

    TENANT_LADDER_DATABASE_URL=... uv run pytest tests/unit/test_pm_templates_r8.py -v -rs
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import re
import typing
import uuid
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.projects", reason="gateway not installed")

from fastapi import HTTPException
from gateway.routes.projects import templates
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError

from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_decisions import _app, _principal
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

_REPO = Path(__file__).resolve().parents[2]
_MIGRATIONS = _REPO / "infra" / "postgres"
_TABLES = ("pm_templates", "pm_template_applies")

#: Every bound on a wait. Broken code goes red and never hangs.
_WAIT = 120
#: How long the probe of the counter lock waits for a task create. The
#: create takes well under a second. With the old code it waits for the
#: apply, which the test holds open until this ends.
_PROBE = 30

#: The three routes of TPL-1a, as the router mounts them.
ROUTES = {
    ("GET", "/projects/templates"),
    ("POST", "/projects/templates"),
    ("POST", "/projects/templates/{template_id}/apply"),
}


def _migration() -> Path:
    """The migration that creates ``pm_templates``, found by content (R1)."""
    found = [
        p for p in sorted(_MIGRATIONS.glob("*.sql"))
        if "CREATE TABLE IF NOT EXISTS pm_templates (" in p.read_text(encoding="utf-8")
    ]
    assert len(found) == 1, [p.name for p in found]
    return found[0]


def _sql() -> str:
    return re.sub(r"--.*", "", _migration().read_text(encoding="utf-8"))


# ── Hermetic ────────────────────────────────────────────────────────────────


def test_the_migration_is_expand_only_and_forces_rls_on_each_table() -> None:
    sql = _sql()
    assert "SET LOCAL lock_timeout" in sql
    assert not re.search(r"\bDROP\s+(TABLE|COLUMN)\b|\bRENAME\b", sql, re.IGNORECASE)
    assert not re.search(r"\bGRANT\b", sql)
    for table in _TABLES:
        assert f"CREATE TABLE IF NOT EXISTS {table} (" in sql, table
        assert f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY;" in sql, table
        assert f"ALTER TABLE {table} FORCE  ROW LEVEL SECURITY;" in sql, table
        assert f"CREATE POLICY {table}_tenant_isolation ON {table}" in sql, table
        body = sql.split(f"CREATE TABLE IF NOT EXISTS {table} (", 1)[1].split("\n);", 1)[0]
        # REFERENCES before DEFAULT, so the tenancy ratchet matches the pair.
        assert re.search(
            r"organization_id\s+UUID NOT NULL\s+REFERENCES organization \(id\) ON DELETE "
            r"CASCADE\s+DEFAULT current_setting\('app.tenant_id', true\)::uuid", body), table
    assert re.search(
        r"CREATE UNIQUE INDEX IF NOT EXISTS uq_pm_templates_name\s+"
        r"ON pm_templates \(organization_id, lower\(name\), kind\);", sql)
    assert re.search(
        r"CREATE UNIQUE INDEX IF NOT EXISTS uq_pm_template_applies_key\s+"
        r"ON pm_template_applies \(organization_id, applied_by, idempotency_key\);", sql)
    assert "CHECK (kind IN ('project', 'task'))" in sql
    assert "IS NOT DISTINCT FROM '1'::jsonb" in sql
    assert f"octet_length(payload::text) <= {templates.MAX_PAYLOAD_BYTES}" in sql
    assert "source_project_id  UUID NULL REFERENCES pm_projects (id) ON DELETE SET NULL" in sql


def test_the_flag_is_off_by_default_and_reads_a_list_or_a_star(monkeypatch) -> None:
    from acb_common import get_settings

    org, other = str(uuid.uuid4()), str(uuid.uuid4())
    settings = get_settings()
    assert type(settings).model_fields["projects_templates_orgs"].default == ""
    for raw, org_on, other_on in (
        ("", False, False),
        (f" {org.upper()} , x", True, False),
        ("*", True, True),
        (other, False, True),
    ):
        monkeypatch.setattr(settings, "projects_templates_orgs", raw)
        assert templates.templates_allowed(org) is org_on, raw
        assert templates.templates_allowed(other) is other_on, raw
    monkeypatch.setattr(settings, "projects_templates_orgs", "*")
    for nobody in (None, "", "  "):
        assert templates.templates_allowed(nobody) is False


def test_the_flag_is_named_in_the_three_places_of_a_flag() -> None:
    from acb_common.env_guard import is_platform_env
    from gateway.flag_reload import reloadable

    env = (_REPO / ".env.example").read_text(encoding="utf-8")
    assert re.search(r"^PROJECTS_TEMPLATES_ORGS=$", env, re.MULTILINE)
    assert is_platform_env("PROJECTS_TEMPLATES_ORGS")
    assert reloadable("PROJECTS_TEMPLATES_ORGS")


def test_each_route_is_mounted_and_reads_the_flag() -> None:
    from gateway.routes.projects import router

    mounted = {
        (m, r.path): r for r in router.routes for m in getattr(r, "methods", set())
        if r.path.startswith("/projects/templates")
    }
    assert set(mounted) == ROUTES, set(mounted) ^ ROUTES
    for key, route in mounted.items():
        calls = {d.call for d in route.dependant.dependencies}
        assert templates.require_templates in calls, key


def test_each_route_has_its_manifest_row_and_class() -> None:
    """A read is class A. A save and an apply are class C: hard to undo, one
    card each (§14.3)."""
    from skill_projects import manifest as m

    rows = {(r.method, r.path): r for r in m.MANIFEST}
    assert (rows[("GET", "/projects/templates")].tool,
            rows[("GET", "/projects/templates")].cls) == ("list_templates", "A")
    assert (rows[("POST", "/projects/templates")].tool,
            rows[("POST", "/projects/templates")].cls) == ("save_as_template", "C")
    apply = rows[("POST", "/projects/templates/{template_id}/apply")]
    assert (apply.tool, apply.cls) == ("create_project_from_template", "C")


def test_the_payload_literals_mirror_the_vocabularies() -> None:
    from gateway.routes.projects.core import STATUS_CATEGORIES
    from gateway.routes.projects.custom_fields import FIELD_TYPES

    category = templates.StatusSpec.model_fields["category"].annotation
    field_type = templates.FieldSpec.model_fields["field_type"].annotation
    assert set(typing.get_args(category)) == set(STATUS_CATEGORIES)
    assert set(typing.get_args(field_type)) == set(FIELD_TYPES)


def test_a_date_that_is_not_real_is_a_422_not_a_500() -> None:
    """The pattern of the body passes 2026-02-30. The parse refuses it."""
    assert templates._day(None) is None
    assert str(templates._day("2026-12-01")) == "2026-12-01"
    with pytest.raises(HTTPException) as caught:
        templates._day("2026-02-30")
    assert caught.value.status_code == 422


def _task(title: str, children: list[dict] | None = None, **extra: Any) -> dict[str, Any]:
    return {"title": title, "children": children or [], **extra}


def _payload(tasks: list[dict] | None = None, **extra: Any) -> dict[str, Any]:
    tasks = tasks or []

    def count(nodes: list[dict]) -> int:
        return sum(1 + count(n.get("children") or []) for n in nodes)

    body: dict[str, Any] = {
        "schema_version": 1,
        "work_style": None,
        "statuses": [{"name": "To do", "category": "todo", "color": "gray", "position": 10},
                     {"name": "Done", "category": "done", "color": "green", "position": 20}],
        "types": [], "fields": [], "tags": [], "tasks": tasks,
    }
    body.update(extra)
    body["counts"] = {"statuses": len(body["statuses"]), "types": len(body["types"]),
                      "fields": len(body["fields"]), "tags": len(body["tags"]),
                      "tasks": count(body["tasks"])}
    return body


def _refused(raw: Any) -> dict[str, Any]:
    with pytest.raises(HTTPException) as caught:
        templates.parse_payload(raw)
    assert caught.value.status_code == 422
    return caught.value.detail


def test_the_payload_check_takes_a_valid_payload_and_refuses_each_bad_one() -> None:
    good = _payload([_task("A", [_task("A1", [_task("A1a")])], status="To do",
                           start_offset_days=0, due_offset_days=3)])
    parsed = templates.parse_payload(good)
    assert parsed.counts.tasks == 3
    assert templates.parse_payload(json.dumps(good)).counts.tasks == 3
    assert _refused({**good, "schema_version": 2})["error"] == templates.INVALID
    assert _refused({**good, "script": "rm -rf /"})["error"] == templates.INVALID
    assert _refused(_payload([_task("A", status="Nowhere")]))["error"] == templates.INVALID
    no_done = _payload(statuses=[{"name": "To do", "category": "todo", "position": 1}])
    assert _refused(no_done)["error"] == templates.INVALID
    wrong_count = {**good, "counts": {**good["counts"], "tasks": 9}}
    assert _refused(wrong_count)["error"] == templates.INVALID
    # strict: a string is not a number, and a number is not a flag
    assert _refused(_payload([_task("A", estimate_mins="30")]))["error"] == templates.INVALID


def test_each_cap_refuses_a_payload_one_past_it() -> None:
    many = _payload([_task(f"T{i}") for i in range(templates.MAX_TASKS + 1)])
    assert _refused(many)["error"] == templates.TOO_LARGE
    deep: dict[str, Any] = _task("leaf")
    for i in range(templates.MAX_TASK_DEPTH):
        deep = _task(f"L{i}", [deep])
    assert _refused(_payload([deep]))["error"] == templates.TOO_LARGE
    wide = _payload([_task("A", description="x" * 20_000) for _ in range(60)])
    assert _refused(wide)["error"] == templates.TOO_LARGE
    statuses = [{"name": f"S{i}", "category": "done", "position": i}
                for i in range(templates.MAX_STATUSES + 1)]
    assert _refused(_payload(statuses=statuses))["error"] == templates.TOO_LARGE


def test_a_payload_nested_past_any_parser_is_refused_by_its_depth() -> None:
    """A stored payload a million levels deep never reaches a recursive
    parser: the stack walk counts its depth first."""
    deep: dict[str, Any] = {"title": "leaf", "children": []}
    for _ in range(100_000):
        deep = {"title": "n", "children": [deep]}
    detail = _refused({**_payload(), "tasks": [deep]})
    assert detail["error"] == templates.TOO_LARGE


def _calls_by_function() -> dict[str, list[tuple[int, str]]]:
    """Each top-level function of ``templates.py`` with the names it calls,
    in the order of their lines."""
    import ast

    tree = ast.parse(Path(templates.__file__).read_text(encoding="utf-8"))
    out: dict[str, list[tuple[int, str]]] = {}
    for fn in tree.body:
        if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        calls = []
        for node in ast.walk(fn):
            if isinstance(node, ast.Call):
                callee = node.func
                name = callee.id if isinstance(callee, ast.Name) else getattr(callee, "attr", "")
                calls.append((node.lineno, name))
        out[fn.name] = sorted(calls)
    return out


def test_the_fill_never_makes_the_project() -> None:
    """R7 fence of task 2454. ``create_node_in`` share-locks the parent and
    each node above it to the end of its transaction. So only the short
    ``_make_node`` may call it, in a session of its own, and the long fill
    never does. Before the repair a rename of the parent waited 11.0 s for
    an apply of 500 tasks."""
    calls = _calls_by_function()
    makers = {fn for fn, names in calls.items() if any(n == "create_node_in" for _, n in names)}
    assert makers == {"_make_node"}, makers
    node_side = {n for _, n in calls["_make_node"]}
    assert "_tenant_session" in node_side
    assert node_side.isdisjoint({"_fill_project", "_apply_tasks", "_apply_statuses",
                                 "_apply_types", "_apply_fields", "_apply_tags"}), node_side
    for fill in ("_fill", "_fill_project"):
        names = {n for _, n in calls[fill]}
        assert names.isdisjoint({"create_node_in", "check_node_values", "_lock_ancestor_chain",
                                 "_make_node"}), (fill, names)
    assert "_tenant_session" in {n for _, n in calls["_fill"]}
    # The fill locks the chain only at its end, after its last task, and it
    # reads the root and the status owner again under that lock.
    fill_order = [n for _, n in calls["_fill_project"]]
    held = fill_order.index("hold_ancestor_chain")
    assert held > fill_order.index("_apply_tasks")
    assert "root_project_id" in fill_order[held:] and "status_owner_id" in fill_order[held:]
    # The route makes the project first, then fills it, in two sessions.
    route = [n for _, n in calls["apply_template"]]
    assert route.index("_reserve") < route.index("_make_node") < route.index("_fill")
    assert "_tenant_session" not in route


async def test_the_payload_of_a_save_clamps_a_far_offset(monkeypatch) -> None:
    """``build_payload`` clamps each offset to ``MAX_OFFSET_DAYS`` (task 2454
    P3). A source date far from the anchor gives the farthest offset, and the
    payload passes ``parse_payload``, so the save never refuses it."""
    from datetime import date, timedelta

    anchor = date(2026, 1, 1)
    far = templates.MAX_OFFSET_DAYS + 1500

    def row(title: str, start: date) -> SimpleNamespace:
        return SimpleNamespace(
            id=uuid.uuid4(), title=title, description=None, category="todo",
            status_name="To do", type_id=None, tags=[], custom_fields=None,
            importance=None, leveraged=False, estimate_mins=None,
            start_date=start, due_at=None, parent_task_id=None,
        )

    rows = [row("Late", anchor + timedelta(days=far)),
            row("Early", anchor - timedelta(days=far)),
            row("Near", anchor + timedelta(days=7))]

    class _Db:
        async def execute(self, *_args: Any, **_kwargs: Any) -> Any:
            return SimpleNamespace(fetchall=lambda: rows)

    lanes = [SimpleNamespace(name="To do", category="todo", color="gray", position=10),
             SimpleNamespace(name="Done", category="done", color="green", position=20)]

    async def vocabulary(_db: Any, _source: str) -> dict[str, list[Any]]:
        return {"all_types": [], "types": [], "fields": [], "tags": [], "statuses": lanes}

    async def zone(_db: Any, _who: str) -> str:
        return "UTC"

    monkeypatch.setattr(templates, "_source_vocabulary", vocabulary)
    monkeypatch.setattr(templates, "stored_zone", zone)
    built = await templates.build_payload(_Db(), str(uuid.uuid4()), str(uuid.uuid4()),
                                          "a@b.test", anchor)
    offsets = {t["title"]: t["start_offset_days"] for t in built["tasks"]}
    assert offsets == {"Late": templates.MAX_OFFSET_DAYS,
                       "Early": -templates.MAX_OFFSET_DAYS, "Near": 7}
    templates.parse_payload(built)


# ── R8: the helpers ─────────────────────────────────────────────────────────


class _Client:
    def __init__(self, client: httpx.AsyncClient, users: dict[str, Any]) -> None:
        self.client = client
        self.users = users

    async def __call__(
        self, user: Any, method: str, path: str, body: dict | None = None,
    ) -> httpx.Response:
        key = str(id(user))
        self.users[key] = user
        return await asyncio.wait_for(
            self.client.request(method, path, json=body, headers={"x-test-as": key}), _WAIT,
        )


@contextlib.asynccontextmanager
async def _session(p: Any):
    from acb_common.db import clear_tenant, release_tenant

    users: dict[str, Any] = {}
    scope = clear_tenant()
    try:
        async with (
            tenant_engine_scope(p.app_url.render_as_string(hide_password=False)),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=_app(users)), base_url="http://templates.test",
            ) as client,
        ):
            yield _Client(client, users)
    finally:
        release_tenant(scope)


def _member(p: Any, org: str, email: str) -> None:
    with p.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO app_user (email, display_name, role, status, organization_id) "
            "VALUES (:e, :e, 'employee', 'active', CAST(:o AS uuid)) ON CONFLICT DO NOTHING"),
            {"e": email, "o": org})


def _one(p: Any, sql: str, **params: Any) -> Any:
    with p.admin_engine.connect() as c:
        return c.execute(text(sql), params).fetchone()


def _all(p: Any, sql: str, **params: Any) -> list[Any]:
    with p.admin_engine.connect() as c:
        return list(c.execute(text(sql), params))


def _count(p: Any, sql: str, **params: Any) -> int:
    with p.admin_engine.connect() as c:
        return int(c.execute(text(sql), params).scalar())


def _exec(p: Any, sql: str, **params: Any) -> None:
    with p.admin_engine.begin() as c:
        c.execute(text(sql), params)


def _tag() -> str:
    return uuid.uuid4().hex[:8]


async def _space(call: Any, user: Any, name: str) -> str:
    made = await call(user, "POST", "/projects/nodes", {"name": name})
    assert made.status_code == 201, made.text
    return made.json()["id"]


async def _project(call: Any, user: Any, parent: str, name: str) -> str:
    made = await call(user, "POST", "/projects/nodes",
                      {"name": name, "parent_project_id": parent})
    assert made.status_code == 201, made.text
    return made.json()["id"]


def _lanes(p: Any, owner: str) -> dict[str, str]:
    return {r.name: str(r.id) for r in _all(
        p, "SELECT id, name FROM pm_task_statuses WHERE project_id = CAST(:o AS uuid)", o=owner)}


def _types(p: Any, root: str) -> dict[str, str]:
    return {r.name: str(r.id) for r in _all(
        p, "SELECT id, name FROM pm_task_types WHERE project_id = CAST(:r AS uuid)", r=root)}


async def _make_task(call: Any, user: Any, body: dict[str, Any]) -> str:
    made = await call(user, "POST", "/projects/tasks", body)
    assert made.status_code == 201, made.text
    return made.json()["id"]


async def _source(call: Any, w: Any, *, org_wide: bool = True) -> SimpleNamespace:
    """A space S with its own lane, type, two fields and two tags, a project
    P under it, and a task tree of three levels in P, through the routes."""
    ns = SimpleNamespace(tag=_tag())
    ns.space = await _space(call, w.u_alice, f"Space {ns.tag}")
    org = w.p.org_a
    _exec(w.p, "INSERT INTO pm_task_statuses (organization_id, project_id, name, color, position,"
          " category) VALUES (:o, :s, 'Review', 'purple', 35, 'in_progress')", o=org, s=ns.space)
    _exec(w.p, "INSERT INTO pm_task_types (organization_id, project_id, name, icon, is_default,"
          " is_system, is_epic) VALUES (:o, :s, 'Feature', 'star', false, false, false)",
          o=org, s=ns.space)
    _exec(w.p, "INSERT INTO pm_custom_fields (organization_id, project_id, field_key, name,"
          " field_type, options, position, created_by) VALUES"
          " (:o, :s, 'customer_po', 'Customer PO', 'text', '[]'::jsonb, 0, :e),"
          " (:o, :s, 'size', 'Size', 'select', '[\"S\", \"M\", \"L\"]'::jsonb, 1, :e)",
          o=org, s=ns.space, e=w.alice)
    _exec(w.p, "INSERT INTO pm_tags (organization_id, project_id, name, color, created_by) VALUES"
          " (:o, :s, 'urgent', 'red', :e), (:o, :s, 'client', 'blue', :e)",
          o=org, s=ns.space, e=w.alice)
    if not org_wide:
        _exec(w.p, "DELETE FROM pm_project_grants WHERE project_id = CAST(:s AS uuid)", s=ns.space)
        _exec(w.p, "INSERT INTO pm_project_grants (organization_id, project_id, subject, created_by)"
              " VALUES (:o, :s, :e, :e)", o=org, s=ns.space, e=w.alice)
    ns.project = await _project(call, w.u_alice, ns.space, f"Install {ns.tag}")
    ns.lanes = _lanes(w.p, ns.space)
    ns.types = _types(w.p, ns.space)
    ns.a = await _make_task(call, w.u_alice, {
        "project_id": ns.project, "title": "Survey the site", "description": "Walk the floor.",
        "status_id": ns.lanes["Review"], "type_id": ns.types["Feature"],
        "tags": ["urgent"], "custom_fields": {"customer_po": "PO-77", "size": "M"},
        "importance": 2, "estimate_mins": 90,
        "start_date": "2026-11-10", "due_at": "2026-11-15", "assignees": [w.alice],
    })
    ns.a1 = await _make_task(call, w.u_alice, {
        "project_id": ns.project, "title": "Measure the room", "parent_task_id": ns.a,
        "status_id": ns.lanes["To do"], "due_at": "2026-11-12",
    })
    ns.a1a = await _make_task(call, w.u_alice, {
        "project_id": ns.project, "title": "Bring the laser", "parent_task_id": ns.a1,
        "start_date": "2026-11-11", "tags": ["client"],
    })
    ns.b = await _make_task(call, w.u_alice, {
        "project_id": ns.project, "title": "Ship the kit", "status_id": ns.lanes["Done"],
    })
    gone = await _make_task(call, w.u_alice, {"project_id": ns.project, "title": "Old work"})
    filed = await call(w.u_alice, "POST", f"/projects/tasks/{gone}/archive", {})
    assert filed.status_code == 200, filed.text
    said = await call(w.u_alice, "POST", f"/projects/tasks/{ns.a}/comments",
                      {"body": "A comment that must not travel."})
    assert said.status_code == 201, said.text
    return ns


async def _save(call: Any, user: Any, project: str, name: str, **extra: Any) -> httpx.Response:
    return await call(user, "POST", "/projects/templates",
                      {"project_id": project, "name": name, **extra})


async def _apply(call: Any, user: Any, template: str, parent: str, key: str,
                 **extra: Any) -> httpx.Response:
    return await call(user, "POST", f"/projects/templates/{template}/apply",
                      {"idempotency_key": key, "parent_project_id": parent, **extra})


def _error(response: httpx.Response) -> str:
    detail = response.json()["detail"]
    return detail["error"] if isinstance(detail, dict) else str(detail)


def _lead(email: str, org: str) -> Any:
    """A member who holds ``projects:settings:write`` (``core.SETTINGS_WRITE``)."""
    from acb_auth import UserContext, UserRole, build_access

    return UserContext(
        email=email, role=UserRole.EMPLOYEE,
        access=build_access(["feature:projects", "projects:settings:write"]),
        organization_id=org,
    )


def _store(p: Any, org: str, by: str, name: str, payload: dict[str, Any]) -> str:
    """A template written straight into the table, for a shape no save makes."""
    tid = str(uuid.uuid4())
    _exec(p, "INSERT INTO pm_templates (id, organization_id, name, payload, created_by)"
          " VALUES (:id, :o, :n, CAST(:b AS jsonb), :e)",
          id=tid, o=org, n=name, b=json.dumps(payload), e=by)
    return tid


def _flat(n: int, **extra: Any) -> list[dict[str, Any]]:
    return [_task(f"Step {i}", **extra) for i in range(n)]


def _hold_fill(monkeypatch: Any) -> tuple[asyncio.Event, asyncio.Event]:
    """Hold each fill after its tasks are made and before its commit, until
    *release* is set. ``reached`` is set at the first hold."""
    reached, release = asyncio.Event(), asyncio.Event()
    real = templates._apply_tasks

    async def held(*args: Any, **kwargs: Any) -> Any:
        made = await real(*args, **kwargs)
        reached.set()
        await release.wait()
        return made

    monkeypatch.setattr(templates, "_apply_tasks", held)
    return reached, release


async def _until_held(reached: asyncio.Event, applying: asyncio.Future) -> None:
    at_hold = asyncio.ensure_future(reached.wait())
    await asyncio.wait({at_hold, applying}, timeout=_WAIT, return_when=asyncio.FIRST_COMPLETED)
    at_hold.cancel()
    assert reached.is_set(), (
        applying.result().text if applying.done() else "the apply never made its tasks")


async def _settle(*futures: Any) -> None:
    left = [f for f in futures if f is not None and not f.done()]
    if left:
        await asyncio.wait(left, timeout=_WAIT)


def _fail_first_fill(monkeypatch: Any) -> None:
    """The first fill makes its tasks, then a statement of it fails, as a
    deadlock or a lock timeout fails in production. The fill then raises an
    injected 409. Each later fill runs as it is."""
    real = templates._apply_tasks
    seen = {"fills": 0}

    async def failing(*args: Any, **kwargs: Any) -> Any:
        seen["fills"] += 1
        made = await real(*args, **kwargs)
        if seen["fills"] == 1:
            try:
                await args[0].execute(text("SELECT 1 / 0"))
            except DBAPIError as exc:
                raise HTTPException(status_code=409, detail={
                    "error": "injected", "message": "The test failed this fill."}) from exc
        return made

    monkeypatch.setattr(templates, "_apply_tasks", failing)


def _hold_then_fail_fill(monkeypatch: Any) -> tuple[asyncio.Event, asyncio.Event]:
    """Hold the fill after its tasks are made, as :func:`_hold_fill` does.
    After *release*, a statement of the fill fails, and the fill raises an
    injected 409."""
    reached, release = asyncio.Event(), asyncio.Event()
    real = templates._apply_tasks

    async def held(*args: Any, **kwargs: Any) -> Any:
        await real(*args, **kwargs)
        reached.set()
        await release.wait()
        try:
            await args[0].execute(text("SELECT 1 / 0"))
        except DBAPIError as exc:
            raise HTTPException(status_code=409, detail={
                "error": "injected", "message": "The test failed this fill."}) from exc

    monkeypatch.setattr(templates, "_apply_tasks", held)
    return reached, release


class _Stopped(BaseException):
    """Not an ``Exception``, as a cancel of the request is not."""


def _stop_first_fill(monkeypatch: Any) -> None:
    """The first fill makes its tasks, then stops with :class:`_Stopped`."""
    real = templates._apply_tasks
    seen = {"fills": 0}

    async def stopping(*args: Any, **kwargs: Any) -> Any:
        seen["fills"] += 1
        made = await real(*args, **kwargs)
        if seen["fills"] == 1:
            raise _Stopped("the test stopped this fill")
        return made

    monkeypatch.setattr(templates, "_apply_tasks", stopping)


def _task_lanes(p: Any, project: str) -> list[str]:
    return [str(r.status_id) for r in _all(
        p, "SELECT status_id FROM pm_tasks WHERE project_id = CAST(:n AS uuid)", n=project)]


def _children(p: Any, parent: str) -> list[Any]:
    return _all(p, "SELECT id, name FROM pm_projects WHERE parent_project_id = CAST(:up AS uuid)",
                up=parent)


def _claims(p: Any, key: str) -> list[Any]:
    return _all(p, "SELECT project_id, template_id FROM pm_template_applies"
                " WHERE idempotency_key = :k", k=key)


def _tasks_of(p: Any, project: str) -> int:
    return _count(p, "SELECT count(*) FROM pm_tasks WHERE project_id = CAST(:n AS uuid)", n=project)


def _counter(p: Any, space: str) -> int:
    return _count(p, "SELECT coalesce((SELECT last_value FROM pm_task_counters"
                  " WHERE project_id = CAST(:s AS uuid)), 0)", s=space)


@pytest.fixture(scope="module")
def world(promoted):  # noqa: F811 — a fixture
    ns = SimpleNamespace(p=promoted)
    ns.alice = "alice@templates-r8.test"
    ns.bob = "bob@templates-r8.test"
    ns.zed = "zed@templates-r8-b.test"
    for email in (ns.alice, ns.bob):
        _member(promoted, promoted.org_a, email)
    _member(promoted, promoted.org_b, ns.zed)
    ns.u_alice = _principal(ns.alice, promoted.org_a)
    # Alice with the right that gives a project a status set of its own.
    ns.u_lead = _lead(ns.alice, promoted.org_a)
    ns.u_bob = _principal(ns.bob, promoted.org_a)
    ns.u_zed = _principal(ns.zed, promoted.org_b)
    return ns


@pytest.fixture
def w(world, monkeypatch):
    """The flag on for both orgs."""
    from acb_common import get_settings

    monkeypatch.setattr(get_settings(), "projects_templates_orgs",
                        f"{world.p.org_a},{world.p.org_b}")
    return world


@_DB_GATE
class TestTheTemplateStoreOnARealDatabase:
    async def test_the_role_cannot_bypass_rls_and_each_table_forces_it(self, w, app_engine):  # noqa: F811
        with app_engine.connect() as c:
            role = c.execute(text(
                "SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user"
            )).first()
            assert role is not None and not role[0] and not role[1]
            for table in _TABLES:
                forced = c.execute(text(
                    "SELECT relrowsecurity, relforcerowsecurity FROM pg_class"
                    " WHERE oid = to_regclass(:t)"), {"t": table}).first()
                assert forced is not None and forced[0] and forced[1], table
                policy = c.execute(text(
                    "SELECT qual, with_check FROM pg_policies WHERE policyname <> 'r8_owner_parity' AND tablename = :t"),
                    {"t": table}).first()
                assert policy is not None and "app.tenant_id" in policy[0], table
                assert "app.tenant_id" in policy[1], table

    # ── The flag ────────────────────────────────────────────────────────

    async def test_with_the_flag_off_every_route_answers_404(self, w, monkeypatch):
        from acb_common import get_settings

        async with _session(w.p) as call:
            src = await _source(call, w)
            saved = await _save(call, w.u_alice, src.project, f"Flag {src.tag}")
            assert saved.status_code == 201, saved.text
            tid = saved.json()["id"]
            monkeypatch.setattr(get_settings(), "projects_templates_orgs", w.p.org_b)
            before = [_count(w.p, f"SELECT count(*) FROM {t}") for t in _TABLES]
            projects = _count(w.p, "SELECT count(*) FROM pm_projects")
            calls = [
                ("GET", "/projects/templates", None),
                ("POST", "/projects/templates", {"project_id": src.project, "name": "Off"}),
                ("POST", f"/projects/templates/{tid}/apply",
                 {"idempotency_key": "off-1", "parent_project_id": src.space}),
            ]
            assert {(m, re.sub(r"/[0-9a-f-]{36}", "/{}", path)) for m, path, _ in calls} == {
                (m, re.sub(r"\{[a-z_]+\}", "{}", path)) for m, path in ROUTES}
            for method, path, body in calls:
                refused = await call(w.u_alice, method, path, body)
                assert refused.status_code == 404, (method, path, refused.text)
                assert refused.json() == {"detail": "Not Found"}, (method, path)
            assert [_count(w.p, f"SELECT count(*) FROM {t}") for t in _TABLES] == before
            assert _count(w.p, "SELECT count(*) FROM pm_projects") == projects
            ok = await call(w.u_zed, "GET", "/projects/templates")
            assert ok.status_code == 200 and ok.json()["rows"] == []

    # ── The round trip ──────────────────────────────────────────────────

    async def test_a_round_trip_recreates_the_project_with_its_dates(self, w):
        async with _session(w.p) as call:
            src = await _source(call, w)
            saved = await _save(call, w.u_alice, src.project, f"Install kit {src.tag}",
                                description="The steps of one install.")
            assert saved.status_code == 201, saved.text
            out = saved.json()
            assert out["kind"] == "project" and out["name"] == f"Install kit {src.tag}"
            assert out["counts"] == {"statuses": 5, "types": 4, "fields": 2, "tags": 2, "tasks": 4}
            assert "payload" not in out and out["created_by"] == w.alice

            # The payload holds no id of the source, no person and no comment.
            stored = _one(w.p, "SELECT payload::text AS body, organization_id, source_project_id"
                          " FROM pm_templates WHERE id = CAST(:t AS uuid)", t=out["id"])
            assert str(stored.organization_id) == w.p.org_a
            assert str(stored.source_project_id) == src.project
            for secret in (src.space, src.project, src.a, src.a1, src.a1a, src.b,
                           *src.lanes.values(), *src.types.values(), w.alice,
                           "A comment that must not travel.", "Old work"):
                assert secret not in stored.body, secret
            body = json.loads(stored.body)
            assert body["schema_version"] == 1 and body["work_style"] is None
            [root_a, root_b] = body["tasks"]
            assert root_a["title"] == "Survey the site" and root_a["status"] == "Review"
            assert (root_a["start_offset_days"], root_a["due_offset_days"]) == (0, 5)
            assert root_b["title"] == "Ship the kit" and root_b["status"] is None  # done -> open

            listed = await call(w.u_bob, "GET", "/projects/templates")
            assert listed.status_code == 200
            assert out["id"] in {r["id"] for r in listed.json()["rows"]}

            # Apply in another space, whose lanes differ. The caller holds the
            # settings right, so the project owns a copy (review P2-c).
            other = await _space(call, w.u_alice, f"Other {src.tag}")
            made = await _apply(call, w.u_lead, out["id"], other, f"k-{src.tag}",
                                start_date="2026-12-01")
            assert made.status_code == 201, made.text
            result = made.json()
            new = result["project"]["id"]
            assert result["replayed"] is False and result["own_statuses"] is True
            assert result["project"]["parent_project_id"] == other
            assert result["project"]["name"] == f"Install kit {src.tag}"
            assert result["created"] == {"statuses": 5, "types": 1, "fields": 2, "tags": 2,
                                         "tasks": 4}
            node = _one(w.p, "SELECT owns_statuses, organization_id FROM pm_projects"
                        " WHERE id = CAST(:n AS uuid)", n=new)
            assert node.owns_statuses is True and str(node.organization_id) == w.p.org_a
            assert set(_lanes(w.p, new)) == {"Backlog", "To do", "In progress", "Review", "Done"}
            assert {"Feature", "Bug", "Task", "Epic"} <= set(_types(w.p, other))
            fields = {r.field_key: (r.field_type, r.required, json.loads(r.options)
                                    if isinstance(r.options, str) else r.options)
                      for r in _all(w.p, "SELECT field_key, field_type, required, options"
                                    " FROM pm_custom_fields WHERE project_id = CAST(:r AS uuid)",
                                    r=other)}
            assert fields == {"customer_po": ("text", False, []),
                              "size": ("select", False, ["S", "M", "L"])}
            tags = {r.name: r.color for r in _all(
                w.p, "SELECT name, color FROM pm_tags WHERE project_id = CAST(:r AS uuid)", r=other)}
            assert tags == {"urgent": "red", "client": "blue"}

            rows = {r.title: r for r in _all(
                w.p,
                "SELECT t.id, t.title, t.description, t.parent_task_id, t.root_project_id,"
                "       t.start_date, (t.due_at AT TIME ZONE 'UTC')::date AS due_day,"
                "       t.tags, t.custom_fields, t.importance, t.estimate_mins, t.created_by,"
                "       t.source, s.name AS lane, ty.name AS type_name"
                "  FROM pm_tasks t JOIN pm_task_statuses s ON s.id = t.status_id"
                "  LEFT JOIN pm_task_types ty ON ty.id = t.type_id"
                " WHERE t.project_id = CAST(:n AS uuid)", n=new)}
            assert set(rows) == {"Survey the site", "Measure the room", "Bring the laser",
                                 "Ship the kit"}
            a, a1, a1a, b = (rows["Survey the site"], rows["Measure the room"],
                             rows["Bring the laser"], rows["Ship the kit"])
            assert a.parent_task_id is None and b.parent_task_id is None
            assert str(a1.parent_task_id) == str(a.id) and str(a1a.parent_task_id) == str(a1.id)
            assert str(a.start_date) == "2026-12-01" and str(a.due_day) == "2026-12-06"
            assert str(a1.due_day) == "2026-12-03" and a1.start_date is None
            assert str(a1a.start_date) == "2026-12-02" and a1a.due_day is None
            assert (a.lane, a1.lane, a1a.lane) == ("Review", "To do", "To do")
            assert b.lane == "Backlog"  # a done task of the source starts open
            assert a.type_name == "Feature" and a.description == "Walk the floor."
            assert list(a.tags) == ["urgent"] and list(a1a.tags) == ["client"]
            values = a.custom_fields if isinstance(a.custom_fields, dict) else json.loads(a.custom_fields)
            assert values == {"customer_po": "PO-77", "size": "M"}
            assert (a.importance, a.estimate_mins) == (2, 90)
            for row in rows.values():
                assert row.created_by == w.alice and row.source == "manual"
                assert str(row.root_project_id) == other
            ids = [str(r.id) for r in rows.values()]
            assert _count(w.p, "SELECT count(*) FROM pm_task_assignees"
                          " WHERE task_id = ANY(CAST(:ids AS uuid[]))", ids=ids) == 0
            assert _count(w.p, "SELECT count(*) FROM pm_activities WHERE type = 'comment'"
                          " AND task_id = ANY(CAST(:ids AS uuid[]))", ids=ids) == 0
            note = _one(w.p, "SELECT body, meta FROM pm_activities WHERE project_id ="
                        " CAST(:n AS uuid) AND body LIKE 'Made from the template%'", n=new)
            assert note is not None

            # Apply in the source's own space: the lanes match, so it inherits.
            again = await _apply(call, w.u_alice, out["id"], src.space, f"k2-{src.tag}",
                                 name="Install two", start_date="2026-12-01")
            assert again.status_code == 201, again.text
            assert again.json()["own_statuses"] is False
            assert again.json()["created"]["statuses"] == 0
            assert again.json()["created"]["types"] == 0
            twin = again.json()["project"]["id"]
            assert _lanes(w.p, twin) == {}
            assert _count(w.p, "SELECT count(*) FROM pm_tasks WHERE project_id = CAST(:n AS uuid)",
                          n=twin) == 4
            # The space gained no second copy of anything.
            assert len(_types(w.p, src.space)) == 4
            assert _count(w.p, "SELECT count(*) FROM pm_custom_fields WHERE project_id ="
                          " CAST(:s AS uuid)", s=src.space) == 2

    async def test_a_name_is_taken_once_in_each_org(self, w):
        async with _session(w.p) as call:
            src = await _source(call, w)
            first = await _save(call, w.u_alice, src.project, f"Same {src.tag}")
            assert first.status_code == 201, first.text
            second = await _save(call, w.u_bob, src.project, f"SAME {src.tag}")
            assert second.status_code == 409 and _error(second) == templates.NAME_TAKEN
            extra = await call(w.u_alice, "POST", "/projects/templates",
                               {"project_id": src.project, "name": "x",
                                "organization_id": w.p.org_b})
            assert extra.status_code == 422  # the org never comes from the body

    # ── Idempotency ─────────────────────────────────────────────────────

    async def test_the_same_key_twice_makes_one_project(self, w):
        async with _session(w.p) as call:
            src = await _source(call, w)
            saved = await _save(call, w.u_alice, src.project, f"Once {src.tag}")
            tid = saved.json()["id"]
            target = await _space(call, w.u_alice, f"Target {src.tag}")
            count = "SELECT count(*) FROM pm_projects WHERE parent_project_id = CAST(:t AS uuid)"
            key = f"once-{src.tag}"
            first = await _apply(call, w.u_alice, tid, target, key)
            assert first.status_code == 201, first.text
            second = await _apply(call, w.u_alice, tid, target, key)
            assert second.status_code == 200, second.text
            assert second.json()["replayed"] is True
            assert second.json()["project"]["id"] == first.json()["project"]["id"]
            assert _count(w.p, count, t=target) == 1
            other_body = await _apply(call, w.u_alice, tid, target, key, name="Another")
            assert other_body.status_code == 409 and _error(other_body) == templates.KEY_USED
            assert _count(w.p, count, t=target) == 1
            # Another member may use the same key: a key is the member's own.
            bob = await _apply(call, w.u_bob, tid, target, key)
            assert bob.status_code == 201, bob.text
            assert _count(w.p, count, t=target) == 2

    async def test_a_race_of_two_applies_with_one_key_makes_one_project(self, w):
        async with _session(w.p) as call:
            src = await _source(call, w)
            tid = (await _save(call, w.u_alice, src.project, f"Race {src.tag}")).json()["id"]
            target = await _space(call, w.u_alice, f"Race target {src.tag}")
            key = f"race-{src.tag}"
            one, two = await asyncio.gather(
                _apply(call, w.u_alice, tid, target, key),
                _apply(call, w.u_alice, tid, target, key),
            )
            assert sorted([one.status_code, two.status_code]) == [200, 201], (one.text, two.text)
            assert one.json()["project"]["id"] == two.json()["project"]["id"]
            assert _count(w.p, "SELECT count(*) FROM pm_projects WHERE parent_project_id ="
                          " CAST(:t AS uuid)", t=target) == 1
            # The index holds under a direct second row too.
            with pytest.raises(IntegrityError):
                _exec(w.p, "INSERT INTO pm_template_applies (organization_id, applied_by,"
                      " idempotency_key, request_hash) VALUES (:o, :e, :k, :h)",
                      o=w.p.org_a, e=w.alice, k=key, h="0" * 64)

    # ── Tenancy ─────────────────────────────────────────────────────────

    async def test_org_b_cannot_list_read_or_apply_a_template_of_org_a(self, w, app_engine):  # noqa: F811
        async with _session(w.p) as call:
            src = await _source(call, w)
            tid = (await _save(call, w.u_alice, src.project, f"Tenant {src.tag}")).json()["id"]
            space_b = await _space(call, w.u_zed, f"B space {src.tag}")
            listed = await call(w.u_zed, "GET", "/projects/templates")
            assert listed.status_code == 200
            assert tid not in {r["id"] for r in listed.json()["rows"]}
            applied = await _apply(call, w.u_zed, tid, space_b, f"b-{src.tag}")
            assert applied.status_code == 404, applied.text
            saved = await _save(call, w.u_zed, src.project, f"Steal {src.tag}")
            assert saved.status_code == 404, saved.text
            assert _count(w.p, "SELECT count(*) FROM pm_projects WHERE parent_project_id ="
                          " CAST(:s AS uuid)", s=space_b) == 0
        # Under RLS, the app role bound to org B reads no row of org A, and
        # cannot write a row stamped with org A.
        with app_engine.begin() as c:
            c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": w.p.org_b})
            seen = c.execute(text("SELECT count(*) FROM pm_templates WHERE id = CAST(:t AS uuid)"),
                             {"t": tid}).scalar()
            assert seen == 0
            assert c.execute(text("SELECT count(*) FROM pm_template_applies")).scalar() == 0
        with app_engine.connect() as c, pytest.raises(DBAPIError):
            c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": w.p.org_b})
            c.execute(text(
                "INSERT INTO pm_templates (organization_id, name, payload, created_by)"
                " VALUES (:o, 'forged', '{\"schema_version\": 1}'::jsonb, 'x@y.z')"),
                {"o": w.p.org_a})

    # ── The private-source rule ─────────────────────────────────────────

    async def test_a_project_that_the_whole_org_cannot_see_is_no_source(self, w):
        async with _session(w.p) as call:
            src = await _source(call, w, org_wide=False)
            before = _count(w.p, "SELECT count(*) FROM pm_templates")
            refused = await _save(call, w.u_alice, src.project, f"Private {src.tag}")
            assert refused.status_code == 403, refused.text
            assert _error(refused) == templates.SOURCE_NOT_ORG_WIDE
            # Bob cannot see the project at all, so he gets 404 and learns nothing.
            hidden = await _save(call, w.u_bob, src.project, f"Hidden {src.tag}")
            assert hidden.status_code == 404
            # A space holds no tasks, so it is no source either.
            space = await _save(call, w.u_alice, src.space, f"Space {src.tag}")
            assert space.status_code == 422 and _error(space) == templates.SOURCE_NOT_A_PROJECT
            assert _count(w.p, "SELECT count(*) FROM pm_templates") == before

    async def test_an_agent_with_pins_sees_only_a_template_whose_source_it_sees(self, w):
        from acb_auth import AgentScope

        async with _session(w.p) as call:
            src = await _source(call, w)
            tid = (await _save(call, w.u_alice, src.project, f"Agent {src.tag}")).json()["id"]
            elsewhere = await _space(call, w.u_alice, f"Elsewhere {src.tag}")
            outside = _principal(w.alice, w.p.org_a, agent=AgentScope(
                connection_id=str(uuid.uuid4()), pinned_projects=(elsewhere,),
                actor_via="mcp:test"))
            listed = await call(outside, "GET", "/projects/templates")
            assert listed.status_code == 200
            assert tid not in {r["id"] for r in listed.json()["rows"]}
            refused = await _apply(call, outside, tid, elsewhere, f"pin-{src.tag}")
            assert refused.status_code == 404, refused.text
            # Pinned to the source's space: it sees the template and applies it
            # under the space, and each task carries the agent's source.
            inside = _principal(w.alice, w.p.org_a, agent=AgentScope(
                connection_id=str(uuid.uuid4()), pinned_projects=(src.space,),
                actor_via="mcp:test"))
            listed = await call(inside, "GET", "/projects/templates")
            assert tid in {r["id"] for r in listed.json()["rows"]}
            made = await _apply(call, inside, tid, src.space, f"pin-in-{src.tag}")
            assert made.status_code == 201, made.text
            sources = {r.source for r in _all(
                w.p, "SELECT source FROM pm_tasks WHERE project_id = CAST(:n AS uuid)",
                n=made.json()["project"]["id"])}
            assert sources == {"mcp"}

    # ── The caps ────────────────────────────────────────────────────────

    async def test_the_caps_refuse_an_oversized_template(self, w):
        async with _session(w.p) as call:
            src = await _source(call, w)
            # The save refuses a source with more tasks than the cap.
            big = await _project(call, w.u_alice, src.space, f"Big {src.tag}")
            _exec(w.p,
                  "INSERT INTO pm_tasks (organization_id, project_id, root_project_id, task_number,"
                  " status_id, title, created_by) SELECT CAST(:o AS uuid), CAST(:pid AS uuid),"
                  " CAST(:r AS uuid), 100000 + g, CAST(:s AS uuid), 'T' || g, :e"
                  " FROM generate_series(1, :n) g",
                  o=w.p.org_a, pid=big, r=src.space, s=src.lanes["To do"], e=w.alice,
                  n=templates.MAX_TASKS + 1)
            refused = await _save(call, w.u_alice, big, f"Big {src.tag}")
            assert refused.status_code == 422 and _error(refused) == templates.TOO_LARGE
            # The apply refuses a stored payload past a cap, and makes nothing.
            deep: dict[str, Any] = _task("leaf")
            for i in range(templates.MAX_TASK_DEPTH):
                deep = _task(f"L{i}", [deep])
            tid = str(uuid.uuid4())
            _exec(w.p, "INSERT INTO pm_templates (id, organization_id, name, payload, created_by)"
                  " VALUES (:id, :o, :n, CAST(:b AS jsonb), :e)",
                  id=tid, o=w.p.org_a, n=f"Deep {src.tag}", b=json.dumps(_payload([deep])),
                  e=w.alice)
            projects = _count(w.p, "SELECT count(*) FROM pm_projects")
            applied = await _apply(call, w.u_alice, tid, src.space, f"deep-{src.tag}")
            assert applied.status_code == 422 and _error(applied) == templates.TOO_LARGE
            assert _count(w.p, "SELECT count(*) FROM pm_projects") == projects
            assert _count(w.p, "SELECT count(*) FROM pm_template_applies WHERE idempotency_key"
                          " = :k", k=f"deep-{src.tag}") == 0
            # The database refuses a payload past the byte cap, and a wrong version.
            with pytest.raises(IntegrityError):
                _exec(w.p, "INSERT INTO pm_templates (organization_id, name, payload, created_by)"
                      " VALUES (:o, :n, CAST(:b AS jsonb), :e)", o=w.p.org_a, n=f"Huge {src.tag}",
                      b=json.dumps({"schema_version": 1, "pad": "x" * templates.MAX_PAYLOAD_BYTES}),
                      e=w.alice)
            with pytest.raises(IntegrityError):
                _exec(w.p, "INSERT INTO pm_templates (organization_id, name, payload, created_by)"
                      " VALUES (:o, :n, '{}'::jsonb, :e)", o=w.p.org_a, n=f"Bare {src.tag}",
                      e=w.alice)

    # ── The settings right (review P2-c) ────────────────────────────────

    async def test_without_the_settings_right_the_project_keeps_the_parent_set(self, w):
        async with _session(w.p) as call:
            src = await _source(call, w)
            tid = (await _save(call, w.u_alice, src.project, f"Plain {src.tag}")).json()["id"]
            other = await _space(call, w.u_alice, f"Plain other {src.tag}")
            made = await _apply(call, w.u_alice, tid, other, f"plain-{src.tag}",
                                start_date="2026-12-01")
            assert made.status_code == 201, made.text
            new = made.json()["project"]["id"]
            assert made.json()["own_statuses"] is False
            assert made.json()["created"]["statuses"] == 0
            assert _one(w.p, "SELECT owns_statuses FROM pm_projects WHERE id = CAST(:n AS uuid)",
                        n=new).owns_statuses is False
            assert _lanes(w.p, new) == {}
            lanes = {r.title: r.lane for r in _all(
                w.p, "SELECT t.title, s.name AS lane FROM pm_tasks t"
                " JOIN pm_task_statuses s ON s.id = t.status_id"
                " WHERE t.project_id = CAST(:n AS uuid)", n=new)}
            # "Review" is an in-progress lane the space lacks: it maps by stage.
            assert lanes == {"Survey the site": "In progress", "Measure the room": "To do",
                             "Bring the laser": "To do", "Ship the kit": "Backlog"}
            assert set(_lanes(w.p, other)) == {"Backlog", "To do", "In progress", "Done"}

    # ── The counter lock (review P1-b) ──────────────────────────────────

    async def test_a_task_create_in_the_space_does_not_wait_for_an_apply(self, w, monkeypatch):
        """The apply reserves its numbers in a short transaction of its own.
        A task create of another member in the same space finishes while the
        apply still holds its main transaction open. Before the repair it
        waited for the whole apply (48.7 s in the review).

        The test holds the apply at a known point: after its tasks are made,
        before its commit. With the old code the counter row is locked there,
        so the create waits. A timer decided this before, and a fast runner
        ended the apply before the probe (CI shard 5)."""
        reached = asyncio.Event()
        release = asyncio.Event()
        real = templates._apply_tasks

        async def held(*args: Any, **kwargs: Any) -> Any:
            made = await real(*args, **kwargs)
            reached.set()
            await release.wait()
            return made

        monkeypatch.setattr(templates, "_apply_tasks", held)
        count = 20
        async with _session(w.p) as call:
            tag = _tag()
            space = await _space(call, w.u_alice, f"Busy {tag}")
            here = await _project(call, w.u_alice, space, f"Busy work {tag}")
            await _make_task(call, w.u_alice, {"project_id": here, "title": "The first"})
            tid = _store(w.p, w.p.org_a, w.alice, f"Long {tag}", _payload(_flat(count)))
            applying = asyncio.ensure_future(_apply(call, w.u_alice, tid, space, f"long-{tag}"))
            creating = None
            try:
                at_hold = asyncio.ensure_future(reached.wait())
                await asyncio.wait({at_hold, applying}, timeout=_WAIT,
                                   return_when=asyncio.FIRST_COMPLETED)
                at_hold.cancel()
                assert reached.is_set(), (
                    applying.result().text if applying.done() else "the apply never made its tasks")
                creating = asyncio.ensure_future(
                    _make_task(call, w.u_bob, {"project_id": here, "title": "Meanwhile"}))
                await asyncio.wait({creating}, timeout=_PROBE)
                finished_first = creating.done()
            finally:
                release.set()
                left = [f for f in (applying, creating) if f is not None and not f.done()]
                if left:
                    await asyncio.wait(left, timeout=_WAIT)
            assert finished_first, (
                f"the create waited more than {_PROBE} s for the open transaction of the apply")
            creating.result()
            made = applying.result()
            assert made.status_code == 201, made.text
            assert made.json()["created"]["tasks"] == count
            numbers = [r.task_number for r in _all(
                w.p, "SELECT task_number FROM pm_tasks WHERE root_project_id = CAST(:s AS uuid)",
                s=space)]
            assert len(numbers) == len(set(numbers)) == count + 2

    # ── Two applies of one moment (review P2-b) ─────────────────────────

    async def test_two_applies_of_one_moment_both_land(self, w):
        async with _session(w.p) as call:
            tag = _tag()
            space = await _space(call, w.u_alice, f"Twin {tag}")
            payload = _payload(
                _flat(150, type="Feature"),
                types=[{"name": "Feature", "icon": "star", "color": None, "is_epic": False}],
                fields=[{"field_key": "customer_po", "name": "Customer PO", "description": None,
                         "field_type": "text", "options": [], "position": 0, "required": False}],
            )
            tid = _store(w.p, w.p.org_a, w.alice, f"Twin {tag}", payload)
            one, two = await asyncio.gather(
                _apply(call, w.u_alice, tid, space, f"twin-a-{tag}"),
                _apply(call, w.u_bob, tid, space, f"twin-b-{tag}"),
            )
            assert (one.status_code, two.status_code) == (201, 201), (one.text, two.text)
            assert _count(w.p, "SELECT count(*) FROM pm_task_types WHERE project_id ="
                          " CAST(:s AS uuid) AND name = 'Feature'", s=space) == 1
            assert _count(w.p, "SELECT count(*) FROM pm_custom_fields WHERE project_id ="
                          " CAST(:s AS uuid) AND field_key = 'customer_po'", s=space) == 1
            assert sorted([one.json()["created"]["types"], two.json()["created"]["types"]]) == [0, 1]
            feature = _one(w.p, "SELECT id FROM pm_task_types WHERE project_id = CAST(:s AS uuid)"
                           " AND name = 'Feature'", s=space).id
            assert _count(w.p, "SELECT count(*) FROM pm_tasks WHERE root_project_id ="
                          " CAST(:s AS uuid) AND type_id = CAST(:f AS uuid)",
                          s=space, f=str(feature)) == 300

    # ── The date range (review P2-a) ────────────────────────────────────

    async def test_a_date_past_the_range_is_a_422(self, w):
        async with _session(w.p) as call:
            tag = _tag()
            space = await _space(call, w.u_alice, f"Far {tag}")
            tid = _store(w.p, w.p.org_a, w.alice, f"Far {tag}",
                         _payload([_task("Late", due_offset_days=templates.MAX_OFFSET_DAYS)]))
            before = _count(w.p, "SELECT count(*) FROM pm_projects")
            far = await _apply(call, w.u_alice, tid, space, f"far-{tag}", start_date="9999-12-31")
            assert far.status_code == 422 and _error(far) == templates.DATE_OUT_OF_RANGE, far.text
            edge = await _apply(call, w.u_alice, tid, space, f"edge-{tag}", start_date="2999-06-01")
            assert edge.status_code == 422 and _error(edge) == templates.DATE_OUT_OF_RANGE, edge.text
            assert _count(w.p, "SELECT count(*) FROM pm_projects") == before
            assert _count(w.p, "SELECT count(*) FROM pm_template_applies WHERE idempotency_key"
                          " IN (:a, :b)", a=f"far-{tag}", b=f"edge-{tag}") == 0

    # ── One template by its id (review P3-b) ────────────────────────────

    async def test_one_template_reads_by_its_id(self, w):
        async with _session(w.p) as call:
            src = await _source(call, w)
            tid = (await _save(call, w.u_alice, src.project, f"By id {src.tag}")).json()["id"]
            one = await call(w.u_bob, "GET", f"/projects/templates?template_id={tid}")
            assert one.status_code == 200 and [r["id"] for r in one.json()["rows"]] == [tid]
            hidden = await call(w.u_zed, "GET", f"/projects/templates?template_id={tid}")
            assert hidden.status_code == 200 and hidden.json()["rows"] == []
            bad = await call(w.u_bob, "GET", "/projects/templates?template_id=not-an-id")
            assert bad.status_code == 422

    # ── The short transaction of the project (task 2454) ────────────────

    async def test_a_rename_above_the_project_does_not_wait_for_the_fill(self, w, monkeypatch):
        """``create_node_in`` share-locks the parent and the space to the end
        of its transaction. Before the repair the fill ran in that
        transaction, so a rename of either waited for the whole apply (11.0 s
        with 500 tasks). Now a short transaction makes the project and
        commits, and each rename ends while the fill is held open."""
        reached, release = _hold_fill(monkeypatch)
        count = 20
        async with _session(w.p) as call:
            tag = _tag()
            space = await _space(call, w.u_alice, f"Calm {tag}")
            parent = await _project(call, w.u_alice, space, f"Calm parent {tag}")
            tid = _store(w.p, w.p.org_a, w.alice, f"Calm {tag}", _payload(_flat(count)))
            applying = asyncio.ensure_future(_apply(call, w.u_alice, tid, parent, f"calm-{tag}"))
            renames: list[asyncio.Future] = []
            try:
                await _until_held(reached, applying)
                renames = [
                    asyncio.ensure_future(call(w.u_alice, "PATCH", f"/projects/nodes/{node}",
                                               {"name": f"Renamed {label} {tag}"}))
                    for node, label in ((parent, "parent"), (space, "space"))
                ]
                await asyncio.wait(renames, timeout=_PROBE)
                finished_first = all(r.done() for r in renames)
            finally:
                release.set()
                await _settle(applying, *renames)
            assert finished_first, (
                f"a rename waited more than {_PROBE} s for the open fill of the apply")
            for renamed in renames:
                assert renamed.result().status_code == 200, renamed.result().text
            made = applying.result()
            assert made.status_code == 201, made.text
            assert made.json()["created"]["tasks"] == count
            assert made.json()["project"]["parent_project_id"] == parent
            assert _tasks_of(w.p, made.json()["project"]["id"]) == count
            assert {r.name for r in _all(w.p, "SELECT name FROM pm_projects WHERE id ="
                                         " ANY(CAST(:ids AS uuid[]))", ids=[parent, space])} == {
                f"Renamed parent {tag}", f"Renamed space {tag}"}

    async def test_a_move_above_the_project_during_the_fill_answers_409(self, w, monkeypatch):
        """The fill holds no lock on the parent, so a move of the parent to
        another space ends while the fill is open. The root check at the end
        of the fill sees the move: the apply answers 409, leaves nothing and
        gives the key back. The same key then makes the project in the new
        space, and each task has the new root."""
        reached, release = _hold_fill(monkeypatch)
        count = 3
        async with _session(w.p) as call:
            tag = _tag()
            space_a = await _space(call, w.u_alice, f"Move A {tag}")
            space_b = await _space(call, w.u_alice, f"Move B {tag}")
            parent = await _project(call, w.u_alice, space_a, f"Move parent {tag}")
            tid = _store(w.p, w.p.org_a, w.alice, f"Move {tag}", _payload(_flat(count)))
            key = f"move-{tag}"
            applying = asyncio.ensure_future(_apply(call, w.u_alice, tid, parent, key))
            moving = None
            try:
                await _until_held(reached, applying)
                # The lead holds the right to re-parent (D-OP-14).
                moving = asyncio.ensure_future(call(
                    w.u_lead, "POST", f"/projects/nodes/{parent}/move",
                    {"parent_project_id": space_b}))
                await asyncio.wait({moving}, timeout=_PROBE)
                moved_first = moving.done()
            finally:
                release.set()
                await _settle(applying, moving)
            assert moved_first, f"the move waited more than {_PROBE} s for the open fill"
            assert moving.result().status_code == 200, moving.result().text
            refused = applying.result()
            assert refused.status_code == 409, refused.text
            assert refused.json()["detail"] == templates.TREE_RACE_DETAIL
            assert _children(w.p, parent) == []
            assert _claims(w.p, key) == []
            again = await _apply(call, w.u_alice, tid, parent, key)
            assert again.status_code == 201, again.text
            new = again.json()["project"]["id"]
            assert _tasks_of(w.p, new) == count
            roots = {str(r.root_project_id) for r in _all(
                w.p, "SELECT root_project_id FROM pm_tasks WHERE project_id = CAST(:n AS uuid)",
                n=new)}
            assert roots == {space_b}

    async def test_a_replay_during_the_fill_waits_and_answers_its_project(self, w, monkeypatch):
        """The claim commits with the project, before the fill. A replay of
        the key during the fill must wait for it, then answer the one
        project with every task, and never fill it a second time."""
        reached, release = _hold_fill(monkeypatch)
        count = 5
        async with _session(w.p) as call:
            tag = _tag()
            space = await _space(call, w.u_alice, f"Replay {tag}")
            tid = _store(w.p, w.p.org_a, w.alice, f"Replay {tag}", _payload(_flat(count)))
            key = f"replay-{tag}"
            first = asyncio.ensure_future(_apply(call, w.u_alice, tid, space, key))
            second = None
            try:
                await _until_held(reached, first)
                second = asyncio.ensure_future(_apply(call, w.u_alice, tid, space, key))
                await asyncio.wait({second}, timeout=3)
                early = second.done()
            finally:
                release.set()
                await _settle(first, second)
            assert not early, second.result().text
            one, two = first.result(), second.result()
            assert one.status_code == 201, one.text
            assert two.status_code == 200, two.text
            assert two.json()["replayed"] is True
            assert two.json()["project"]["id"] == one.json()["project"]["id"]
            assert len(_children(w.p, space)) == 1
            assert _tasks_of(w.p, one.json()["project"]["id"]) == count

    async def test_a_failed_fill_leaves_nothing_and_the_key_works_again(self, w, monkeypatch):
        """A fill fails after the short transaction made the project. The
        fill removes the empty project and gives the key back, so the apply
        leaves nothing, as before the repair. The same key then makes one
        project with every task."""
        _fail_first_fill(monkeypatch)
        count = 6
        async with _session(w.p) as call:
            tag = _tag()
            space = await _space(call, w.u_alice, f"Fail {tag}")
            tid = _store(w.p, w.p.org_a, w.alice, f"Fail {tag}", _payload(_flat(count)))
            key = f"fail-{tag}"
            failed = await _apply(call, w.u_alice, tid, space, key)
            assert failed.status_code == 409 and _error(failed) == "injected", failed.text
            assert _children(w.p, space) == []
            assert _claims(w.p, key) == []
            assert _count(w.p, "SELECT count(*) FROM pm_tasks WHERE root_project_id ="
                          " CAST(:s AS uuid)", s=space) == 0
            again = await _apply(call, w.u_alice, tid, space, key)
            assert again.status_code == 201, again.text
            assert again.json()["created"]["tasks"] == count
            [only] = _children(w.p, space)
            assert str(only.id) == again.json()["project"]["id"]
            assert _tasks_of(w.p, str(only.id)) == count

    async def test_a_replay_fills_the_project_of_a_fill_that_died(self, w, monkeypatch):
        """A fill that dies with its process removes nothing: the project
        stays empty, and its claim has no template. The test makes that
        state with a failed fill and no clean-up. A replay of the key fills
        that project once, and makes no second one."""
        _fail_first_fill(monkeypatch)

        async def no_clean_up(*_args: Any, **_kwargs: Any) -> None:
            return None

        monkeypatch.setattr(templates, "_discard", no_clean_up)
        count = 4
        async with _session(w.p) as call:
            tag = _tag()
            space = await _space(call, w.u_alice, f"Died {tag}")
            tid = _store(w.p, w.p.org_a, w.alice, f"Died {tag}", _payload(_flat(count)))
            key = f"died-{tag}"
            failed = await _apply(call, w.u_alice, tid, space, key)
            assert failed.status_code == 409, failed.text
            [left] = _children(w.p, space)
            assert _tasks_of(w.p, str(left.id)) == 0
            [claim] = _claims(w.p, key)
            assert str(claim.project_id) == str(left.id) and claim.template_id is None
            resumed = await _apply(call, w.u_alice, tid, space, key)
            assert resumed.status_code == 201, resumed.text
            assert resumed.json()["project"]["id"] == str(left.id)
            assert resumed.json()["created"]["tasks"] == count
            assert len(_children(w.p, space)) == 1
            assert _tasks_of(w.p, str(left.id)) == count
            [claim] = _claims(w.p, key)
            assert str(claim.template_id) == tid
            replay = await _apply(call, w.u_alice, tid, space, key)
            assert replay.status_code == 200 and replay.json()["replayed"] is True, replay.text
            assert _tasks_of(w.p, str(left.id)) == count

    async def test_a_refused_apply_spends_no_task_number(self, w):
        """The archived check, the tree grammar and the dates run before the
        reserve (task 2454 P3). So an apply that they refuse leaves the
        counter of the space where it was, and writes no claim."""
        async with _session(w.p) as call:
            tag = _tag()
            space = await _space(call, w.u_alice, f"Spend {tag}")
            project = await _project(call, w.u_alice, space, f"Spend project {tag}")
            sub = await _project(call, w.u_alice, project, f"Spend sub {tag}")
            filed = await _project(call, w.u_alice, space, f"Spend filed {tag}")
            archived = await call(w.u_alice, "POST", f"/projects/nodes/{filed}/archive")
            assert archived.status_code == 200, archived.text
            await _make_task(call, w.u_alice, {"project_id": project, "title": "The first"})
            tid = _store(w.p, w.p.org_a, w.alice, f"Spend {tag}", _payload(_flat(4)))
            far = _store(w.p, w.p.org_a, w.alice, f"Spend far {tag}",
                         _payload([_task("Late", due_offset_days=templates.MAX_OFFSET_DAYS)]))
            before = _counter(w.p, space)
            assert before >= 1
            under_filed = await _apply(call, w.u_alice, tid, filed, f"spend-a-{tag}")
            assert under_filed.status_code == 422 and "archived" in under_filed.text, under_filed.text
            under_sub = await _apply(call, w.u_alice, tid, sub, f"spend-b-{tag}")
            assert under_sub.status_code == 422, under_sub.text
            too_far = await _apply(call, w.u_alice, far, space, f"spend-c-{tag}",
                                   start_date="2999-06-01")
            assert too_far.status_code == 422 and _error(too_far) == templates.DATE_OUT_OF_RANGE
            assert _counter(w.p, space) == before
            for key in (f"spend-a-{tag}", f"spend-b-{tag}", f"spend-c-{tag}"):
                assert _claims(w.p, key) == []
            assert _children(w.p, sub) == [] and _children(w.p, filed) == []

    # ── The status set at the end of the fill (task 2454, repair 1) ─────

    async def test_a_status_set_switch_above_the_project_during_the_fill_answers_409(
        self, w, monkeypatch,
    ):
        """The parent inherits its set. A switch of the parent to a set of
        its own commits during the fill. Its remap cannot see the new tasks,
        so their lanes belong to the old set. The status owner check at the
        end of the fill sees the switch: the apply answers 409 and leaves
        nothing. The same key then puts each task in a lane of the parent."""
        reached, release = _hold_fill(monkeypatch)
        count = 3
        async with _session(w.p) as call:
            tag = _tag()
            space = await _space(call, w.u_alice, f"Switch {tag}")
            parent = await _project(call, w.u_alice, space, f"Switch parent {tag}")
            tid = _store(w.p, w.p.org_a, w.alice, f"Switch {tag}", _payload(_flat(count)))
            key = f"switch-{tag}"
            applying = asyncio.ensure_future(_apply(call, w.u_alice, tid, parent, key))
            switching = None
            try:
                await _until_held(reached, applying)
                switching = asyncio.ensure_future(call(
                    w.u_lead, "POST", f"/projects/nodes/{parent}/status-set", {"mode": "own"}))
                await asyncio.wait({switching}, timeout=_PROBE)
                switched_first = switching.done()
            finally:
                release.set()
                await _settle(applying, switching)
            assert switched_first, f"the switch waited more than {_PROBE} s for the fill"
            assert switching.result().status_code == 200, switching.result().text
            refused = applying.result()
            assert refused.status_code == 409, refused.text
            assert refused.json()["detail"] == templates.TREE_RACE_DETAIL
            assert _children(w.p, parent) == []
            assert _claims(w.p, key) == []
            again = await _apply(call, w.u_alice, tid, parent, key)
            assert again.status_code == 201, again.text
            lanes = _task_lanes(w.p, again.json()["project"]["id"])
            assert len(lanes) == count
            assert set(lanes) <= set(_lanes(w.p, parent).values()), lanes

    async def test_a_move_under_another_set_during_the_fill_answers_409(self, w, monkeypatch):
        """The parent sits in a folder with a set of its own. A move of the
        parent to the space commits during the fill. The root stays the same,
        but the status owner changes, and the move's remap cannot see the new
        tasks. The apply answers 409 and leaves nothing. The same key then
        puts each task in a lane of the space."""
        reached, release = _hold_fill(monkeypatch)
        count = 3
        async with _session(w.p) as call:
            tag = _tag()
            space = await _space(call, w.u_alice, f"Folder move {tag}")
            made = await call(w.u_alice, "POST", "/projects/nodes", {
                "name": f"Folder {tag}", "parent_project_id": space, "kind": "folder"})
            assert made.status_code == 201, made.text
            folder = made.json()["id"]
            owned = await call(w.u_lead, "POST", f"/projects/nodes/{folder}/status-set",
                               {"mode": "own"})
            assert owned.status_code == 200, owned.text
            parent = await _project(call, w.u_alice, folder, f"Folder parent {tag}")
            tid = _store(w.p, w.p.org_a, w.alice, f"Folder move {tag}", _payload(_flat(count)))
            key = f"folder-move-{tag}"
            applying = asyncio.ensure_future(_apply(call, w.u_alice, tid, parent, key))
            moving = None
            try:
                await _until_held(reached, applying)
                moving = asyncio.ensure_future(call(
                    w.u_lead, "POST", f"/projects/nodes/{parent}/move",
                    {"parent_project_id": space}))
                await asyncio.wait({moving}, timeout=_PROBE)
                moved_first = moving.done()
            finally:
                release.set()
                await _settle(applying, moving)
            assert moved_first, f"the move waited more than {_PROBE} s for the open fill"
            assert moving.result().status_code == 200, moving.result().text
            refused = applying.result()
            assert refused.status_code == 409, refused.text
            assert _children(w.p, parent) == []
            assert _claims(w.p, key) == []
            again = await _apply(call, w.u_alice, tid, parent, key)
            assert again.status_code == 201, again.text
            lanes = _task_lanes(w.p, again.json()["project"]["id"])
            assert len(lanes) == count
            assert set(lanes) <= set(_lanes(w.p, space).values()), lanes

    async def test_a_stopped_fill_leaves_nothing_and_the_key_works_again(self, w, monkeypatch):
        """A cancel of the request is a ``BaseException``, not an
        ``Exception``. The fill gives the key back for it too, so a stopped
        apply leaves no empty project, and the same key works again."""
        _stop_first_fill(monkeypatch)
        count = 2
        async with _session(w.p) as call:
            tag = _tag()
            space = await _space(call, w.u_alice, f"Stop {tag}")
            tid = _store(w.p, w.p.org_a, w.alice, f"Stop {tag}", _payload(_flat(count)))
            key = f"stop-{tag}"
            caught: BaseException | None = None
            try:
                await _apply(call, w.u_alice, tid, space, key)
            except BaseException as exc:  # the stop is the point
                caught = exc
            assert caught is not None, "the stop did not reach the caller"
            assert _children(w.p, space) == []
            assert _claims(w.p, key) == []
            again = await _apply(call, w.u_alice, tid, space, key)
            assert again.status_code == 201, again.text
            assert _tasks_of(w.p, again.json()["project"]["id"]) == count

    async def test_a_failed_fill_keeps_the_work_of_another_member(self, w, monkeypatch):
        """The empty project is committed before the fill, so another member
        can add a task to it during the fill. When the fill then fails, the
        fill gives the key back and keeps the project with that task."""
        reached, release = _hold_then_fail_fill(monkeypatch)
        count = 2
        async with _session(w.p) as call:
            tag = _tag()
            space = await _space(call, w.u_alice, f"Keep {tag}")
            tid = _store(w.p, w.p.org_a, w.alice, f"Keep {tag}", _payload(_flat(count)))
            key = f"keep-{tag}"
            applying = asyncio.ensure_future(_apply(call, w.u_alice, tid, space, key))
            adding = None
            try:
                await _until_held(reached, applying)
                [made] = _children(w.p, space)
                adding = asyncio.ensure_future(call(w.u_bob, "POST", "/projects/tasks", {
                    "project_id": str(made.id), "title": f"Bob's work {tag}"}))
                await asyncio.wait({adding}, timeout=_PROBE)
                added_first = adding.done()
            finally:
                release.set()
                await _settle(applying, adding)
            assert added_first, f"the task create waited more than {_PROBE} s for the fill"
            assert adding.result().status_code == 201, adding.result().text
            failed = applying.result()
            assert failed.status_code == 409 and _error(failed) == "injected", failed.text
            assert [str(r.id) for r in _children(w.p, space)] == [str(made.id)]
            assert _tasks_of(w.p, str(made.id)) == 1
            assert _claims(w.p, key) == []
