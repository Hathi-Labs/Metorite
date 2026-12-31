"""WS-CRM CRM-M2a — every CRM route has a row, and the planned rows only go down.

Spec: ``project-docs/specs/crm_conversational.md`` §8 (CRM-M2a) and
``external_agent_access.md`` §19.3 and §19.9. The model is
``tests/unit/test_projects_ui_actions.py`` (the ratchet) and
``tests/unit/test_knowledge_chat_coverage.py`` (the router walk).

``acb_common.app_manifests.crm`` is the one route manifest of the CRM. This
file walks the REAL ``gateway.routes.crm.router`` and the CRM client files of
the control plane, and holds the manifest to both:

1. A route with no row fails, and the message names it.
2. A row that names a route the router does not serve fails.
3. A request of a CRM client file (``app/crm/lib``) that lands on no row
   fails, and the message names the file and the function. So a new client
   method cannot hide.
4. A row that claims a chat tool fails when the source of the tool does not
   send that route. A row that names a planned slice fails when the slice is
   not a row of the slice table of the spec.
5. The count of planned rows equals its ceiling. A new gap fails, and a paid
   gap must lower the ceiling in the same change. So the count only goes down.
6. Every row is ``off_door`` (CRM-M2a). MCP-P2a sets the first door op and
   changes this test with it.

No database, no gateway process and no node runtime.

Mutations this file catches (R7). Each has a test below that drives the check
on altered data, so the red is proven on every run:

* a route added to the router and not to the table -> ``test_a_new_route_fails``;
* a row for a route that is gone -> ``test_a_stale_row_fails``;
* a new client method with no row -> ``test_a_new_client_method_fails``;
* a tool that does not send the route of its row -> ``test_a_false_claim_fails``;
* a new planned row -> ``test_a_new_planned_row_fails``.
"""

from __future__ import annotations

import functools
import re
from collections import Counter
from pathlib import Path

import pytest

pytest.importorskip("gateway.routes.crm", reason="gateway not installed")
pytest.importorskip("skill_projects", reason="skill-projects not installed")

from acb_common.app_manifests.base import Route
from acb_common.app_manifests.crm import CRM
from acb_skills import chat_parity as cp

from tests.unit import _chat_parity_reader as r

REPO_ROOT = Path(__file__).resolve().parents[2]
SPEC = REPO_ROOT / "project-docs" / "specs" / "crm_conversational.md"

#: The most planned rows the manifest may hold. A paid row lowers it in the
#: same change. CRM-M2a set it from the count of the router (2026-11-08).
#: Task 3951 (CRM-M2e) paid five rows of the stages and lost reasons (90 to 85).
#: Task 3954 (P-3) paid seven rows of the suggestions and the analysis (85 to 78).
#: CRM-M3b (task 2041) raised it by one, for the dark route
#: ``PATCH /crm/pipelines/{pipeline_id}/stages/{status_id}``, a CRM-M2j row.
#: The spec records why (crm_conversational.md "Built as (CRM-M3b)").
#: Task 3953 (CRM-M2f, CRM-M2i) paid eight rows of the Field map and the plan (79 to 71).
#: Task 3955 (CRM-M2h) paid six rows of the setup questions (71 to 65).
#: Task 3994 (CRM-M2e) paid the two DELETE rows and the PUT of the order (65 to 62).
#: P-3e (task 3955) paid the Undo of a dismissal, the clear of a pick and the PUT
#: of the catalogue (62 to 59).
#: Task 3952 (CRM-M2f, CRM-M2i) paid nine rows of the Field studio and the lead
#: conversion map (59 to 50).
#: P-3f (task 3956, CRM-M2g, CRM-M2h, CRM-M2l) paid nine rows of the business
#: rules, the saved views and the digests (50 to 41).
#: P-3g (task 3957, CRM-M2c, CRM-M2d, CRM-M2l) paid eight rows of the records
#: (the four deletes, the module timeline and edit, and the two deal contact
#: writes), and the four CSV export rows became class X (41 to 29).
#: P-3h (task 3958, CRM-M2k, CRM-M2l) paid five rows of the Zoho connection and
#: the sync: three reads, Sync now and the hold of a module (29 to 24). The
#: owner answer e060acd8 on task 3958 paid the disconnect with the org-admin
#: tool disconnect_integration, and made the Zoho stage import class X (24 to 22).
#: P-3i (task 3959, CRM-M2g, CRM-M2l) paid five rows: the reads of the cutover
#: preview and status, the settings and the record counts, and the rename of
#: the record types (22 to 17). Then the cutover start, the switch, the reset and
#: the settings PATCH became class X (question 61a5bd20, task 3959) (17 to 13).
#: CRM-FORMS S2 (task 4936) raised it by the 11 routes of the web forms, each
#: planned for slice S10 (task 4943) of CRM-M10 (13 to 24). A planned row
#: needs no tool, and each new route is a row, so the reads count too. This
#: is the recorded exception of crm_conversational.md CRM-M10, "S2 build
#: notes", "Route ledger". S10 brings the ceiling down again.
#: CRM-FORMS S3 (task 4937) raised it by one, for the preview page of a form
#: (24 to 25), as the "S3 build notes" record ("Page and preview").
#: CRM-FORMS S6 (task 4939) raised it by two, for the codes and the QR image
#: of a form (25 to 27). S10 (task 4943) pays both.
#: CRM-M10 S10a (task 4943) paid the five reads of the web forms: the list,
#: the targets, one form, the submissions and the codes (27 to 22).
#: CRM-M10 S10b (task 5352) paid the seven writes of the web forms, and made
#: the preview page and the QR image class X (22 to 13).
#: CRM-M4b (task 2045) gave the PATCH of a pipeline a tool, for the feed of a
#: lead pipeline (13 to 12). Task 6102 gave the same tool the rename (CRM-M2j).
#: CRM-M3c (task 2042) paid the three stage routes of a pipeline: the three
#: stage tools take a `pipeline` (12 to 9).
#: CRM-M10-UX-7b (task 5017) raised it by one, for the delete of one
#: submission, planned for the chat tools of S10 (owner answer D5) (9 to 10).
#: The "UX-7 build notes" record why.
#: CRX 10g-2 (task 7295) raised it by two, for the list and the create of the
#: quotes of a deal (10 to 12). CRX 10g-4 (task 7297) paid both (12 to 10).
PLANNED_CEILING = 10

#: The directory of the CRM client files, relative to ``src``.
CLIENT_DIR = "app/crm/lib/"

#: A planned slice is a row of the slice table of the spec: a CRM-M2 slice,
#: a slice of the CRM-M10 ladder (CRM-FORMS S2, task 4936: ``CRM-M10 S10``), or a
#: slice of the quotes (CRX 10g-2, task 7295: ``CRX 10g-4``).
PLANNED_ID = re.compile(r"CRM-M2[c-l]|CRM-M10 S(?:[1-9]|1[0-9])|CRX 10g-[1-9]")


# ── The readers ─────────────────────────────────────────────────────────────


def _router_routes() -> set[tuple[str, str]]:
    from gateway.routes.crm import router

    out: set[tuple[str, str]] = set()
    for route in router.routes:
        for method in getattr(route, "methods", None) or set():
            if method in ("HEAD", "OPTIONS"):
                continue
            out.add((method, getattr(route, "path", "")))
    return out


def _rows() -> tuple[Route, ...]:
    return CRM.routes


def _pairs(rows: tuple[Route, ...]) -> set[tuple[str, str]]:
    return {(row.method, row.path) for row in rows}


@functools.cache
def _client_actions() -> dict[str, r.Action]:
    """Each request of the CRM client files, by its action key."""
    acts, _ = r.inventory(r.Project(), cp.F3_FILES)
    return {
        key: act
        for key, act in acts.items()
        if act.app == "crm" and any(site.file.startswith(CLIENT_DIR) for site in act.sites)
    }


def _slices() -> set[str]:
    """The slice ids of the table of CRM-M2 in the spec, and each slice of the
    ladder of CRM-M10 as ``CRM-M10 S<n>`` (the rows ``| S<n>. ... |``)."""
    text = SPEC.read_text(encoding="utf-8")
    found = set(re.findall(r"^\| (CRM-M2[a-z]) \|", text, flags=re.MULTILINE))
    m10 = text.split("### CRM-M10.", 1)[1].split("\n### ", 1)[0]
    found |= {f"CRM-M10 {n}" for n in re.findall(r"^\| (S[0-9]+)\. ", m10, flags=re.MULTILINE)}
    # The quotes have their own table, in the plan of the complete CRM.
    crx = (SPEC.parent / "crm_complete.md").read_text(encoding="utf-8")
    found |= {f"CRX {n}" for n in re.findall(r"^\| (10g-[0-9]) \|", crx, flags=re.MULTILINE)}
    return found


def _shape(path: str) -> str:
    return re.sub(r"\{[^}]+\}", "{}", path)


# ── The checks, as pure functions, so a mutation can drive each one ─────────


def unrowed(routes: set[tuple[str, str]], rows: tuple[Route, ...]) -> list[str]:
    return sorted(f"{m} {p}" for m, p in routes - _pairs(rows))


def stale(routes: set[tuple[str, str]], rows: tuple[Route, ...]) -> list[str]:
    return sorted(f"{m} {p}" for m, p in _pairs(rows) - routes)


def unrouted(acts: dict[str, r.Action], rows: tuple[Route, ...]) -> list[str]:
    """Each client request that lands on no row. The rows are matched as
    ``r.crm_rows`` matches them, so the check reads the table it is given."""
    keep = {(row.method, row.path) for row in rows}
    out: list[str] = []
    for key, act in sorted(acts.items()):
        found = [
            row
            for gw in act.gateway or ()
            for row in r.crm_rows(act.verb, gw)
            if (row.method, row.path) in keep
        ]
        if not found:
            out.append(f"{key} ({act.where()}) -> {act.gateway}")
    return out


#: A CRM row whose tool sends ANOTHER route that runs the same one function.
#: Each entry is ``(row) -> (the route that the tool sends, the function that
#: both handlers call)``. P-3h (task 3958, owner answer e060acd8): the org-admin
#: tool disconnect_integration sends the Integrations disconnect, and its
#: handler calls ``connection.disconnect_zoho`` for the Zoho row, as the CRM
#: route does. ``test_a_shared_logic_row_runs_one_function`` proves each entry.
#: CRX 5f: get_timeline sends the timeline, whose first page holds the journey of
#: the journey route (``journey_of``). crm_funnel sends the funnel, and the list of
#: the records of a drop reads the one cohort of it (``_open``).
SHARED_LOGIC: dict[tuple[str, str], tuple[str, str, str]] = {
    ("POST", "/crm/connection/disconnect"): (
        "POST", "/integrations/connections/{}/disconnect", "disconnect_zoho"),
    ("GET", "/crm/leads/{record_id}/journey"): (
        "GET", "/crm/leads/{}/timeline", "journey_of"),
    ("GET", "/crm/deals/{record_id}/journey"): (
        "GET", "/crm/deals/{}/timeline", "journey_of"),
    ("GET", "/crm/reports/funnel/v2/dropped"): (
        "GET", "/crm/reports/funnel/v2", "_open"),
    # CRX 8a (task 6141): the first page of the timeline holds the tasks of the record.
    **{("GET", f"/crm/{slug}/{{record_id}}/tasks"): (
        "GET", f"/crm/{slug}/{{}}/timeline", "tasks_of")
       for slug in ("leads", "deals", "contacts", "organizations")},
}


def false_claims(rows: tuple[Route, ...]) -> list[str]:
    """Each tool of a row whose own source does not send the route, or the
    route of its :data:`SHARED_LOGIC` entry."""
    registered = r.registered_tools()
    bad: list[str] = []
    for row in rows:
        for tool in (row.tool, *row.also):
            if not tool:
                continue
            where = f"{row.method} {row.path}"
            if tool not in registered:
                bad.append(f"{where}: {tool} is not a registered chat tool")
            elif r.tool_routes(tool) is None:
                bad.append(f"{where}: no file of TOOL_SOURCES defines {tool}")
            elif not r.reaches(tool, row.method, _shape(row.path)) and not (
                (row.method, row.path) in SHARED_LOGIC
                and r.reaches(tool, *SHARED_LOGIC[(row.method, row.path)][:2])
            ):
                bad.append(f"{where}: {tool} does not send this route")
    return bad


def bad_planned(rows: tuple[Route, ...], slices: set[str]) -> list[str]:
    out: list[str] = []
    for row in rows:
        if not row.planned:
            continue
        where = f"{row.method} {row.path}"
        if not PLANNED_ID.fullmatch(row.planned):
            out.append(f"{where}: {row.planned!r} is not a slice from CRM-M2c to CRM-M2l, "
                       "or a CRM-M10 slice")
        elif row.planned not in slices:
            out.append(f"{where}: {row.planned} is not a row of the slice table of the spec")
    return out


def planned_count(rows: tuple[Route, ...]) -> int:
    return sum(1 for row in rows if row.planned)


def ratchet(count: int, ceiling: int) -> list[str]:
    if count > ceiling:
        return [f"{count} planned rows, over the ceiling of {ceiling}"]
    if count < ceiling:
        return [f"{count} planned rows, under the ceiling of {ceiling}. Lower it to {count}."]
    return []


# ── 1 and 2. The router and the table agree ─────────────────────────────────


def test_every_crm_route_has_a_row() -> None:
    missing = unrowed(_router_routes(), _rows())
    assert not missing, (
        "These CRM routes have no row. Add one row each to "
        "packages/acb_common/acb_common/app_manifests/crm.py: a class, and a "
        "chat tool, a planned slice (CRM-M2c to CRM-M2l) or a reason:\n  "
        + "\n  ".join(missing)
    )


def test_no_row_names_a_route_the_router_does_not_serve() -> None:
    gone = stale(_router_routes(), _rows())
    assert not gone, "These rows name routes that the CRM router does not serve:\n  " + "\n  ".join(gone)


def test_the_router_is_read_and_the_table_has_no_duplicate() -> None:
    """Non-vacuity: a reader that found nothing would pass every check."""
    assert len(_router_routes()) >= 140
    pairs = [(row.method, row.path) for row in _rows()]
    assert len(pairs) == len(set(pairs)) == len(_router_routes())


def test_a_new_route_fails() -> None:
    """Mutation: a route in the router and not in the table."""
    routes = _router_routes() | {("POST", "/crm/zz-new")}
    assert unrowed(routes, _rows()) == ["POST /crm/zz-new"]


def test_a_stale_row_fails() -> None:
    """Mutation: a row whose route is gone."""
    routes = _router_routes() - {("GET", "/crm/owners")}
    assert stale(routes, _rows()) == ["GET /crm/owners"]


# ── 3. Each client request lands on a row ───────────────────────────────────


def test_the_client_files_are_read() -> None:
    acts = _client_actions()
    assert len(acts) >= 80, len(acts)
    files = {site.file for act in acts.values() for site in act.sites}
    assert "app/crm/lib/api.ts" in files


def test_every_client_request_lands_on_a_row() -> None:
    bad = unrouted(_client_actions(), _rows())
    assert not bad, (
        "These requests of the CRM client have no row in "
        "packages/acb_common/acb_common/app_manifests/crm.py:\n  " + "\n  ".join(bad)
    )


def test_a_new_client_method_fails() -> None:
    """Mutation: a new client function for a route with no row."""
    rel = "app/crm/lib/api.ts"
    src = (r.SRC / rel).read_text(encoding="utf-8")
    fake = (
        "\nexport async function zzFakeMergeAll(): Promise<void> {\n"
        '  await call("/zz-fake/merge-all", { method: "POST" });\n'
        "}\n"
    )
    project = r.Project({rel: src + fake}, base=r.Project())
    acts, _ = r.inventory(project, cp.F3_FILES)
    acts = {
        k: a
        for k, a in acts.items()
        if a.app == "crm" and any(s.file.startswith(CLIENT_DIR) for s in a.sites)
    }
    bad = unrouted(acts, _rows())
    assert len(bad) == 1 and bad[0].startswith("POST /api/crm/zz-fake/merge-all "), bad


# ── 4. Each claim is true ───────────────────────────────────────────────────


def test_every_tool_claim_is_true() -> None:
    bad = false_claims(_rows())
    assert not bad, "These tool claims are false:\n  " + "\n  ".join(bad)


def _calls_of(fn: object) -> set[str]:
    import ast
    import inspect
    import textwrap

    tree = ast.parse(textwrap.dedent(inspect.getsource(fn)))
    return {getattr(node.func, "id", None) or getattr(node.func, "attr", "")
            for node in ast.walk(tree) if isinstance(node, ast.Call)}


def test_a_shared_logic_row_runs_one_function() -> None:
    """Each entry of SHARED_LOGIC: the CRM handler and the handler of the other
    route both call the one function. Mutation: the Integrations disconnect
    gets its own Zoho logic -> red."""
    pytest.importorskip("gateway.routes.crm", reason="gateway not installed")
    from gateway.routes import integrations_connections as ic
    from gateway.routes.crm import activities, connection, funnel, journey, task_links

    assert set(SHARED_LOGIC) == {
        ("POST", "/crm/connection/disconnect"),
        ("GET", "/crm/leads/{record_id}/journey"),
        ("GET", "/crm/deals/{record_id}/journey"),
        ("GET", "/crm/reports/funnel/v2/dropped"),
        ("GET", "/crm/leads/{record_id}/tasks"),
        ("GET", "/crm/deals/{record_id}/tasks"),
        ("GET", "/crm/contacts/{record_id}/tasks"),
        ("GET", "/crm/organizations/{record_id}/tasks"),
    }
    assert "tasks_of" in _calls_of(task_links._tasks) & _calls_of(activities._linked_tasks)
    for handler in (task_links.lead_tasks, task_links.deal_tasks, task_links.contact_tasks,
                    task_links.organization_tasks):
        assert "_tasks" in _calls_of(handler)
    assert "journey_of" in _calls_of(journey._read)
    assert "_read" in _calls_of(journey.lead_journey) & _calls_of(journey.deal_journey)
    assert "journey_of" in _calls_of(activities._journey)
    assert "_open" in _calls_of(funnel.funnel_v2)
    assert "_open" in _calls_of(funnel.funnel_v2_dropped)
    assert "disconnect_zoho" in _calls_of(connection.disconnect_crm_connection)
    assert "disconnect_zoho" in _calls_of(ic._disconnect_registry)
    assert "_disconnect_registry" in _calls_of(ic.disconnect_connection)


def test_a_shared_logic_entry_does_not_open_another_row() -> None:
    """Mutation: the map accepts any row -> red."""
    other = Route("POST", "/crm/reset", "disconnect_integration", "C", off_door="x")
    assert false_claims((other,)) == [
        "POST /crm/reset: disconnect_integration does not send this route"]


def test_a_false_claim_fails() -> None:
    """Mutation: a tool that sends another route, and a name that is no tool."""
    wrong = Route("GET", "/crm/owners", "crm_change_history", "A", off_door="x")
    nobody = Route("GET", "/crm/owners", "zz_no_such_tool", "A", off_door="x")
    assert false_claims((wrong,)) == ["GET /crm/owners: crm_change_history does not send this route"]
    assert false_claims((nobody,)) == ["GET /crm/owners: zz_no_such_tool is not a registered chat tool"]


def test_every_planned_slice_is_a_row_of_the_spec() -> None:
    bad = bad_planned(_rows(), _slices())
    assert not bad, "\n  ".join(["These planned rows name no slice:", *bad])


def test_a_planned_slice_must_exist() -> None:
    """Mutation: a slice that the table of the spec does not hold."""
    row = Route("GET", "/crm/owners", "", "A", planned="CRM-M2z", off_door="x")
    assert len(bad_planned((row,), _slices())) == 1
    row = Route("GET", "/crm/owners", "", "A", planned="CRM-M2c", off_door="x")
    assert bad_planned((row,), _slices()) == []
    # CRM-FORMS S2: a slice of the CRM-M10 ladder that the table holds, and one
    # that it does not hold.
    row = Route("GET", "/crm/owners", "", "A", planned="CRM-M10 S10", off_door="x")
    assert bad_planned((row,), _slices()) == []
    row = Route("GET", "/crm/owners", "", "A", planned="CRM-M10 S19", off_door="x")
    assert len(bad_planned((row,), _slices())) == 1
    # CRX 10g-2: a slice of the quotes that the table holds, and one that it does not hold.
    row = Route("GET", "/crm/owners", "", "A", planned="CRX 10g-4", off_door="x")
    assert bad_planned((row,), _slices()) == []
    row = Route("GET", "/crm/owners", "", "A", planned="CRX 10g-9", off_door="x")
    assert len(bad_planned((row,), _slices())) == 1


def test_every_class_x_row_says_why_and_names_no_tool() -> None:
    for row in _rows():
        if row.cls == "X":
            assert row.reason and not row.tool and not row.planned, (row.method, row.path)


# ── 5. The ratchet ──────────────────────────────────────────────────────────


def test_the_planned_rows_equal_their_ceiling() -> None:
    bad = ratchet(planned_count(_rows()), PLANNED_CEILING)
    assert not bad, "\n  ".join(bad)


def test_a_new_planned_row_fails() -> None:
    """Mutation: one more planned row than the ceiling holds."""
    extra = Route("GET", "/crm/zz", "", "A", planned="CRM-M2l", off_door="x")
    assert ratchet(planned_count((*_rows(), extra)), PLANNED_CEILING) != []
    assert ratchet(planned_count(_rows()), PLANNED_CEILING + 1) != []


# ── 6. The door is off ──────────────────────────────────────────────────────


def test_no_crm_row_has_a_door_op_yet() -> None:
    """CRM-M2a builds the table with the door off. MCP-P2a sets the first op,
    adds ``crm`` to ``APPS`` and changes this test with it."""
    from acb_common import app_manifests as am

    assert [row.op for row in _rows() if row.op] == []
    assert all(row.off_door for row in _rows() if row.cls != "X")
    assert CRM.id not in {app.id for app in am.APPS}


def test_the_classes_are_spread() -> None:
    """Non-vacuity: the table holds reads, writes, hard writes and exclusions."""
    seen = Counter(row.cls for row in _rows())
    assert set(seen) == {"A", "B", "C", "X"}, seen
