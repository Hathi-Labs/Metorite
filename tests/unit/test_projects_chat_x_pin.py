"""The class X pin (WS-64 OP-6, D-OP-9, owner 2026-10-23).

Spec: ``project-docs/specs/one_projects_app.md`` §5a and §9 OP-6.

D-OP-9 says every act of the Projects app is reachable from the chat. So the
routes that stay class X are a short, named list, and each has a reason.
``test_projects_chat_coverage.py`` already refuses a route that the manifest
does not carry. This file refuses a route that moves to class X (or leaves it)
without somebody editing this list.

Three dicts hold the whole class X set, keyed ``"METHOD path"``:

* :data:`STAYS_X` is where OP-6 ends. These routes are client plumbing, a
  second door to a read the chat has, another app's feature, or a door for
  another caller. The groups are the three "Stays X" rows of §5a.
* :data:`PENDING_OP6` is the work that later slices of OP-6 still owe, each
  with the slice id. Every slice that ships deletes its lines here. The last
  slice leaves the dict empty, and then the pin is exactly :data:`STAYS_X`.
* :data:`PENDING_TOOL` holds the routes of another workstream that ship
  before their chat tools, each with the slice that adds the tools.

R7 fence: the test fails on a route in the manifest that no dict names, on a
route a dict names that is no longer class X, and on a route in two dicts.
Mutation: set one ``Route(..., "X")`` row to class B in ``manifest.py`` and
the first test fails. Add a new class X row and the first test fails.
"""

from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("skill_projects", reason="skill-projects not installed")

from skill_projects import manifest as m

SPEC = Path(__file__).resolve().parents[2] / "project-docs/specs/one_projects_app.md"

#: The groups of §5a. A value in the dicts below must be one of these.
GROUPS = frozenset({
    "plumbing",       # view state, positions, delta, raw bytes, /nodes, /search/refs, /vocabulary
    "import",         # the import wizard
    "planner",        # the Calendar planner routes
    "personal-doors", # My Tasks' own capture, organize, checklist, and purge doors
    "admin-count",    # the count shown before an admin deletes a shared entry
    "mcp-door",       # a door for an outside agent only
    "card-answer",    # the answer to an agent request, given on the task card only
    "map-dock",       # a member act in the dock of the Agents map, until its chat tool exists
    "map-read",       # a read of figures that only the Agents map draws
    "card-log",       # the work log of an agent session: display data, and never a tool
    "card-mark",      # a member marks an agent run seen, from the board card only
})

#: Where OP-6 ends. 28 routes, WS-64 OP-11 adds the My tasks Overview,
#: SW-39 adds the two child-run routes, SW-27a adds the reserve route, and
#: SW-62 item 4 adds the release of a session.
STAYS_X: dict[str, str] = {
    # client plumbing, or a second door to a read the chat has
    "GET /projects/nodes": "plumbing",
    "GET /projects/views/{view_id}/state": "plumbing",
    "PUT /projects/views/{view_id}/state": "plumbing",
    "GET /projects/views/{view_id}/positions": "plumbing",
    "PUT /projects/views/{view_id}/positions": "plumbing",
    "GET /projects/search/refs": "plumbing",
    "GET /projects/delta/tasks": "plumbing",
    "GET /projects/vocabulary": "plumbing",
    # WS-64 PJM-3 (task 6513): the sidebar switch of an org admin. It is a
    # view state of the screen, and it gives no permission.
    "PUT /projects/my/scope": "plumbing",
    "GET /projects/attachments/{attachment_id}/{filename}": "plumbing",
    # WS-64 OP-11: the Overview counts. my_work and list_tasks read the set.
    "GET /projects/my/summary": "plumbing",
    # DOC-6 (task 4144): the Excel file of a task query. make_document
    # (format spreadsheet) calls it as the member. list_tasks reads the set.
    "GET /projects/export/workbook.xlsx": "plumbing",
    # Task 4139: the Excel twin of the CSV export, for the Export menu.
    "GET /projects/export/tasks.xlsx": "plumbing",
    # the import wizard needs the review grid
    "POST /projects/import/runs": "import",
    "GET /projects/import/runs": "import",
    "GET /projects/import/runs/{run_id}": "import",
    "PUT /projects/import/runs/{run_id}/mapping": "import",
    "POST /projects/import/runs/{run_id}/apply": "import",
    "POST /projects/import/runs/{run_id}/discard": "import",
    # the Calendar app owns the planner
    "POST /projects/my/calendar/plan": "planner",
    "POST /projects/my/calendar/replan": "planner",
    "POST /projects/my/calendar/rollover": "planner",
    "GET /projects/my/calendar/estimate-stats": "planner",
    # My Tasks' own doors. The chat has create_personal_task, update_task,
    # add_subtasks and delete_task, which give the same acts.
    "POST /projects/my/project": "personal-doors",
    "POST /projects/my/tasks/batch": "personal-doors",
    "POST /projects/my/tasks/{task_id}/organize": "personal-doors",
    "POST /projects/my/tasks/{task_id}/subtasks": "personal-doors",
    "DELETE /projects/my/tasks/{task_id}": "personal-doors",
    # WS-64 PF-2 (task 6577): the guess under the capture box. The chat finds
    # the project itself, with projects_tree and find_tasks.
    "POST /projects/my/guess": "personal-doors",
    # the count an admin reads in Projects settings
    "GET /projects/vocabulary/{kind}/{row_id}/impact": "admin-count",
    # EA3-51, pinned by test_mcp_edge_coverage.py
    "POST /projects/tasks/{task_id}/agent-delete": "mcp-door",
    # SW-39 (task 3799): a child run is a sub-agent of an open run. Only a
    # signed agent starts one, through its hook. SW-114 adds the edge tool
    # `report_subagent` over the POST, and the chat still never reaches it.
    "GET /projects/agent-runs/{run_id}/children": "mcp-door",
    "POST /projects/agent-runs/{run_id}/children": "mcp-door",
    # SW-116 (task 4206): a job of a run is a child run with a job kind. Only
    # a signed agent reports one, through the edge tool `report_job`.
    "POST /projects/agent-runs/{run_id}/jobs": "mcp-door",
    # SW-108b-1 (task 4152): the dispatch record of an orchestrator. Only a
    # signed agent records one, through the edge tool `dispatch_task`.
    "POST /projects/agent-runs/{run_id}/dispatches": "mcp-door",
    # FORGE-STEER (task 6526): how to reach a live session. Only a signed agent
    # reports it, through the edge tool `report_session_reach`.
    "POST /projects/agent-runs/{run_id}/reach": "mcp-door",
    # SW-27a (task 861): an agent reserves a number through the MCP tool
    # reserve_number (SW-27b, task 3893). The chat has no need to.
    "POST /projects/nodes/{project_id}/sequences/{name}/reserve": "mcp-door",
    # SW-27c1 (task 3938): the agent of the run marks its number.
    "POST /projects/reservations/{reservation_id}/mark": "mcp-door",
    # MCP-G28b (task 2541): the batch path is the gateway side of the MCP
    # tool update_tasks. The chat edits many tasks through bulk_edit.
    "POST /projects/tasks/batch": "mcp-door",
    # WS-64 OP-6e, D-OP-13 and EA3-40: only the run's member answers, on the card
    "POST /projects/agent-runs/{run_id}/archive-approval": "card-answer",
    # AP-16 (task 5284): a person takes a question in the Everyone tab.
    "POST /projects/agent-runs/{run_id}/questions/{question_id}/take": "card-answer",
    # SW-62 item 4 (task 4137): the release of the open runs of one session of
    # the Agents map. A member acts in the map dock. SW-62 item 5 builds the
    # chat tool and then moves the route out of class X.
    "POST /projects/agents/sessions/{node_id}/release": "map-dock",
    # SW-64 (task 5462): a person steers a running agent. SW-86 builds the
    # Steer control of the run panel and the map, and SW-65 gives agents their
    # own notices. The chat has no run of its own to steer.
    "POST /projects/agent-runs/{run_id}/notices": "map-dock",
    # EOS-3 (task 5463): the same message to each run of a target.
    "POST /projects/agent-notices": "map-dock",
    # WS-39 EM-5 (task 7177): Undo on the receipt of the plan card. The member
    # presses it, and the browser calls the route under the member's session.
    "POST /projects/plan/undo": "card-answer",
    # WS-SF SF-9 (task 4317): the stage entry times of a scope. Only the flow
    # figures of the Agents map read them (AMR-14).
    "GET /projects/analytics/stage-times": "map-read",
    # FORGE-W8 (task 6065): a member marks the end of an agent run as seen, so
    # the board card stops saying Ready. The route refuses an agent caller,
    # and the chat has no card to mark. Dark behind AGENT_READY_ORGS.
    "POST /projects/agent-runs/{run_id}/seen": "card-mark",
    # SRV-5a (task 7391): the work log of an agent session. An agent wrote the
    # text, so it is display data for the card, and no tool may ever read it
    # (metorite_forge.md §23.5 E). Dark behind FORGE_LOG_ORGS.
    "GET /projects/agent-runs/{run_id}/log": "card-log",
}

#: Routes that later slices of OP-6 move out of class X. Each value is the slice.
#: Empty since WS-64 OP-6d, the last slice that owned a route. The pin is now
#: exactly :data:`STAYS_X`.
PENDING_OP6: dict[str, str] = {}

#: Routes that a later slice OUTSIDE OP-6 gives a chat tool. Each value names
#: the slice that moves the route to class A. Keep this list short: a route
#: waits here only while its chat tool is being built.
PENDING_TOOL: dict[str, str] = {
    # Empty since SP-12 (task 2295): the plan route of PJP-6a got its chat
    # tool, get_plan, and is class A.
    # PKG-14a (task 1252) built the dark door of the extension values.
    "GET /projects/tasks/{task_id}/package-fields": "PKG-14b",
    "PUT /projects/tasks/{task_id}/package-fields/{install_id}/{field_key}": "PKG-14b",
    # WS-MDC CC-5a ships the focus-session log, and CC-10 adds its tools
    # (``my_day_command_centre.md`` §9.3). CC-10 deletes these lines.
    "POST /projects/my/focus-sessions": "CC-10",
    "PATCH /projects/my/focus-sessions/{session_id}": "CC-10",
    "GET /projects/my/focus-sessions": "CC-10",
    # FORGE-3 (task 5956) ships the start order of Metorite Forge dark, and
    # FORGE-9 (task 5962) adds its chat twin. FORGE-9 deletes these lines.
    "POST /projects/tasks/{task_id}/starts": "FORGE-9",
    "GET /projects/tasks/{task_id}/starts": "FORGE-9",
    # SW-121c (task 5039) built the chat tools of the stand-in record of
    # SW-121a, so its four routes are class A and C, and their lines left here.
    # SF-5b (task 4385) built the tool of the verdict read of SF-4d, so the
    # route is class A and its line left this dict.
}

#: The slices that may own a pending route. OP-6e (agent runs) owns no route.
SLICES: frozenset[str] = frozenset()

#: The slices that may own a route of :data:`PENDING_TOOL`.
TOOL_SLICES: frozenset[str] = frozenset({"PKG-14b", "CC-10", "FORGE-9"})


def _class_x() -> dict[str, str]:
    return {f"{r.method} {r.path}": r.reason for r in m.MANIFEST if r.cls == "X"}


def test_the_class_x_routes_are_exactly_the_pinned_lists() -> None:
    now = set(_class_x())
    pinned = set(STAYS_X) | set(PENDING_OP6) | set(PENDING_TOOL)
    assert now - pinned == set(), (
        "a route is class X and no list names it. D-OP-9: give it a chat tool, or "
        f"add it to STAYS_X in this file with a reason in the spec: {sorted(now - pinned)}"
    )
    assert pinned - now == set(), (
        "a pinned route is no longer class X. Delete its line here: "
        f"{sorted(pinned - now)}"
    )


def test_no_route_is_in_both_lists_and_every_value_is_known() -> None:
    assert set(STAYS_X) & set(PENDING_OP6) == set()
    assert set(STAYS_X) & set(PENDING_TOOL) == set()
    assert set(PENDING_OP6) & set(PENDING_TOOL) == set()
    assert set(STAYS_X.values()) <= GROUPS
    assert set(PENDING_OP6.values()) <= SLICES
    assert set(PENDING_TOOL.values()) <= TOOL_SLICES
    # A pending route names its slice in its manifest reason.
    for key, slice_id in PENDING_TOOL.items():
        assert slice_id in _class_x()[key], (key, _class_x()[key])
    # Every group is used, so a group nobody needs leaves the list.
    assert set(STAYS_X.values()) == GROUPS


def test_the_counts_the_spec_states() -> None:
    """39 routes were class X on 2026-10-23. OP-6a took 3, OP-6c took 3, OP-6b
    took 2 and OP-6d took 4. The 27 that remain all stay. OP-6e moved the
    archive approval INTO class X (D-OP-13), so 28 stay. WS-64 OP-11 added
    the Overview of My tasks, a second door to a read the chat has: 29. Task
    3865 moved the task lanes read to class A, for the chat's status lookup: 28.
    SW-39 added the two child-run routes of an agent: 30. SW-27a (task 861)
    added the sequence reserve door, for an agent: 31. SW-27c1 (task 3938)
    added the mark door, for an agent: 32. The two PKG-14a routes wait for a
    chat tool (PKG-14b): 32 + 2 = 34. WS-MDC CC-5a added three routes that
    wait for the tools of CC-10: 37. SW-116 (task 4206) added the job route
    of an agent: 38. DOC-6 (task 4144) added the Excel file of a task query,
    a second door to a read the chat has: 39. Task 4139 added the Excel twin
    of the tasks CSV for the Export menu: 35 stay, and 40 in all. SW-62 item 4
    (task 4137) added the release of a session of the Agents map, a member
    act in the map dock until SW-62 item 5 gives the chat a tool: 36 stay, and
    41 in all. WS-SF SF-9 (task 4317) added the stage times read of the Agents
    map: 37 stay, and 42 in all. SW-108b-1 (task 4152) added the dispatch
    record of an agent: 38 stay, and 43 in all. SF-4d (task 4649) added the verdict read of the Triage rail, which
    waited for the tool of SF-5b: 38 stay, and 44 in all. SF-5b (task 4385)
    built that tool, triage_verdict, and the route left class X: 38 stay, and
    43 in all. AP-16 (task 5284) added the take of a question, a person act
    in the Everyone tab: 39 stay, and 44 in all. SW-121a (task 5037) added
    the four routes of the stand-in record, which wait for the tools of
    SW-121c: 39 stay, and 48 in all. SW-64 (task 5462) added the steer of a
    running agent, a person act on the run panel and the map: 40 stay, and
    49 in all. EOS-3 (task 5463) added the same steer to each run of a
    target, a person act too: 41 stay, and 50 in all. SW-121c (task 5039)
    built the chat tools of the stand-in record, and its four routes left
    class X: 41 stay, and 46 in all. MCP-G28b (task 2541) then added the
    batch path of the MCP tool update_tasks, a door for an outside agent:
    42 stay, and 47 in all. FORGE-3 (task 5956) added the two routes of the
    start order, which wait for the chat twin of FORGE-9: 42 stay, and 49 in
    all. FORGE-W8 (task 6065) added the seen mark of an agent run, a person
    act on the board card: 43 stay, and 50 in all. FORGE-STEER (task 6526) added
    the session reach door of an agent: 44 stay, and 51 in all. PJM-3 (task
    6513) added the sidebar switch: 45 stay, and 52 in all. WS-64 PF-2 (task
    6577) added the guess of the capture box: 46 stay, and 53 in all.
    FORGE-10a (task 5963) added the read and the press of the lost jobs, which
    waited for the chat twin of FORGE-10b: 46 stay, and 55 in all. FORGE-10b
    (task 5963) built that twin, stopped_agents and restart_agents, and both
    routes left class X: 46 stay, and 53 in all. FORGE-4c-1 (task 6139) added
    the read and the press of a silent machine, which waited for the chat tool of
    FORGE-4c-2: 46 stay, and 55 in all. FORGE-4c-2 (task 6139) built that tool,
    restart_silent_agent, and both routes left class X: 46 stay, and 53 in all.
    WS-39 EM-2 (task 7174) added the plan door, its undo and its read, which
    waited for the plan card of EM-5: 46 stay, and 56 in all. EM-5 (task 7177)
    built propose_plan and get_plan over the door and the read, and both left
    class X. The undo stays, because the member presses it on the receipt:
    47 stay, and 54 in all. SRV-5a (task 7391) added the work log of an agent
    session, which only the card may read: 48 stay, and 55 in all."""
    assert len(STAYS_X) == 48
    assert len(PENDING_OP6) == 0
    assert len(PENDING_TOOL) == 7
    assert len(_class_x()) == len(STAYS_X) + len(PENDING_TOOL) == 55


def test_the_routes_of_the_stopped_agents_left_class_x_for_their_tools() -> None:
    """FORGE-10b. The read has no card. The press has one."""
    for verb, tool, cls in (("GET", "stopped_agents", "A"), ("POST", "restart_agents", "B")):
        row = m.route_for(verb, "/projects/agent-seats/{connection_id}/lost-jobs")
        assert row is not None and (row.tool, row.cls) == (tool, cls)


def test_the_routes_of_a_silent_machine_left_class_x_for_their_tools() -> None:
    """FORGE-4c-2 (K12). The read has no card. The press has one."""
    for verb, path, tool, cls in (
        ("GET", "/projects/agent-seats/silent-jobs", "stopped_agents", "A"),
        ("POST", "/projects/agent-runs/{run_id}/restart-silent", "restart_silent_agent", "B"),
    ):
        row = m.route_for(verb, path)
        assert row is not None and (row.tool, row.cls) == (tool, cls)


def test_the_area_routes_left_class_x_for_their_tools() -> None:
    for verb, path, tool, cls in (
        ("POST", "/projects/my/areas", "create_area", "B"),
        ("PATCH", "/projects/my/areas/{area_id}", "rename_area", "C"),
        ("DELETE", "/projects/my/areas/{area_id}", "delete_area", "C"),
    ):
        row = m.route_for(verb, path)
        assert row is not None and (row.tool, row.cls) == (tool, cls)


def test_the_nudge_export_and_attach_routes_left_class_x_for_their_tools() -> None:
    """WS-64 OP-6c. The nudge and the attach take a card. The export is a read."""
    for verb, path, tool, cls in (
        ("POST", "/projects/tasks/{task_id}/nudge", "nudge_task", "C"),
        ("GET", "/projects/export/tasks.csv", "export_tasks", "A"),
        ("POST", "/projects/tasks/{task_id}/attachments", "attach_to_task", "C"),
    ):
        row = m.route_for(verb, path)
        assert row is not None and (row.tool, row.cls) == (tool, cls)


def test_the_grant_routes_left_class_x_for_their_tools() -> None:
    """WS-64 OP-6b (D-OP-9 reverses D-PM-40). Each grant write takes a card, and
    the route decides who may write it (D-OP-11)."""
    for verb, path, tool in (
        ("POST", "/projects/nodes/{project_id}/grants", "grant_access"),
        ("DELETE", "/projects/nodes/{project_id}/grants/{grant_id}", "revoke_access"),
    ):
        row = m.route_for(verb, path)
        assert row is not None and (row.tool, row.cls) == (tool, "C")
    assert not hasattr(m, "_GRANT_REASON")


def test_the_report_delivery_routes_left_class_x_for_their_tools() -> None:
    """WS-64 OP-6d (D-OP-9). The list is a read. The three writes take a card, and
    the route decides who may change a report (the author or an admin)."""
    for verb, path, tool, cls in (
        ("GET", "/projects/reports/{report_id}/recipients", "report_recipients", "A"),
        ("POST", "/projects/reports/{report_id}/recipients", "add_report_recipient", "C"),
        ("DELETE", "/projects/reports/{report_id}/recipients/{email}",
         "remove_report_recipient", "C"),
        ("PATCH", "/projects/reports/{report_id}/schedule", "set_report_schedule", "C"),
    ):
        row = m.route_for(verb, path)
        assert row is not None and (row.tool, row.cls) == (tool, cls)
    assert not hasattr(m, "_DELIVERY_REASON")


def test_the_agent_request_list_is_a_read_and_the_answer_stays_class_x() -> None:
    """WS-64 OP-6e (D-OP-13, EA3-40). The chat lists the waiting requests. The
    answer route is class X, so no chat tool answers one."""
    row = m.route_for("GET", "/projects/agent-runs")
    assert row is not None and (row.tool, row.cls) == ("waiting_agent_requests", "A")
    answer = m.route_for("POST", "/projects/agent-runs/{run_id}/archive-approval")
    assert answer is not None and answer.cls == "X" and "D-OP-13" in answer.reason
    assert "approve_task_archive" not in m.PLANNED
    assert "approve_task_archive" not in {r.tool for r in m.MANIFEST}


def test_op6_is_finished_so_no_route_is_pending() -> None:
    """The last slice that owned a route has shipped (OP-6e owns none)."""
    assert PENDING_OP6 == {}


def test_the_spec_names_every_stays_x_group() -> None:
    """§5a carries the three "Stays X" rows, so a reader finds the reason there."""
    text = SPEC.read_text(encoding="utf-8")
    assert text.count("| Stays X |") == 3
