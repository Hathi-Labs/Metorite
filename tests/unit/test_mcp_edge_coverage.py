"""WS-55 EA-3 — the ``MCP_ROUTES`` allowlist fence (EA3-6, R7).

Spec: ``project-docs/specs/external_agent_access.md`` §9.5 and §15.2 D15.

``acb_auth.agent_oauth.MCP_ROUTES`` is the ONE list of gateway routes an
outside agent may reach. Branch 0 of ``get_current_user`` refuses every other
pair. This file holds the list to the gateway and to the Projects chat
manifest, so a change to any of the three cannot drift silently.

The four rules of §9.5. EA-3a built rules 1 and 2, the gateway half. EA-3b-1
adds rules 3 and 4, which read the edge's tool records
(``agent_edge/tools.py``). EA-6a widens each rule for a listed write pair.
EA-6d adds the task create pair, one non-idempotent write (``create_task``)
and one edge input (its ``idempotency_key``). EA-6c adds the comment pair and
the sixth edge input, the ``idempotency_key`` of ``add_comment``. EA-6g adds
the archive request pair, and it holds that the archive and its approval
stay OFF the edge (EA3-40). EA-15 adds two reads and no pair, and the
seventh edge input, the ``limit`` of ``my_work`` (§12.4). EA-6h adds the agent delete pair, the ONE class
X pair that the edge holds, and the read of the member's switch (EA3-51). It
holds that the plain task DELETE and the PUT of the switch stay OFF the edge.
MCP-G2 adds the ``PUT`` of the assignees (``set_assignees``) and the task
move, which ``update_task`` sends IN PLACE of its PATCH for ``parent_task_id``
(the tool record's ``alt_writes``). Rule 4 reads the move's parameters too.
MCP-G1 adds four pairs: the node POST and PATCH (``create_project`` and
``update_project``), the move preview and the move between projects
(``preview_move_tasks`` and ``move_tasks``). The preview is a POST that
writes nothing, so its tool keeps the hints of a read (``READ_ONLY_POST_TOOLS``).
``move_tasks`` sends the preview before its move (a prior write), and it has
``destructiveHint: true``. The grant routes stay OFF the edge. IMG-3 adds
one class X read, the bytes of a file (:data:`CLASS_X_READS`). Its tool,
``get_attachment``, names that route in ``param_routes``, and rule 4 reads it.

1. Each pair in ``MCP_ROUTES`` is a route the gateway serves. Its method is
   ``GET``, or ``PATCH``, ``POST`` or ``PUT`` for a pair of
   ``MCP_WRITE_ROUTES``, which is a subset of ``MCP_ROUTES`` and holds no GET
   (EA-6a, MCP-G2).
2. Each pair is class A in ``skill_projects.manifest.MANIFEST``, or it is a
   named exception. EA-3 has one exception, ``GET /auth/me``. A pair of
   ``MCP_WRITE_ROUTES`` may be class B (EA-6a). A class C or X pair appears
   only by name, in :data:`CLASS_C_WRITES` (MCP-G9, the comment delete),
   :data:`CLASS_X_WRITES` or :data:`CLASS_X_READS`.
3. Each tool of ``agent_edge.tools.TOOLS`` declares a ``required_scope`` (a
   resource scope, or ``None`` for any live token), the four annotations, an
   ``inputSchema`` and an ``outputSchema`` (EA-3b-1). A read has the hints of
   a read. A write has ``readOnlyHint: false`` and needs ``projects:write``.
4. Each tool input maps to a parameter of its route: a path, query or
   header parameter, or a field of a body model in ``dependant.body_params``
   (EA-6a). The parameters come from ``route.dependant``, as
   ``test_projects_field_parity.py`` reads them. Each route a tool reads or
   writes is in ``MCP_ROUTES`` (EA-3b-1). An input that the edge applies
   itself is a named exception, listed in the tool record's ``edge_inputs``
   and in :data:`NAMED_EDGE_INPUTS` (EA-3b-2).

Database-free. The gateway app imports, and the manifest is a tuple.
"""
from __future__ import annotations

import pytest

pytest.importorskip("skill_projects", reason="skill-projects not installed")

from acb_auth.agent_oauth import MCP_ROUTES, MCP_WRITE_ROUTES
from skill_projects import manifest as m

from tests.unit._routes import served_routes

#: The routes in ``MCP_ROUTES`` that the Projects manifest does not carry,
#: each with its reason. A new entry needs a spec amendment (§9.5).
NAMED_EXCEPTIONS: dict[tuple[str, str], str] = {
    ("GET", "/auth/me"): (
        "`whoami` reads the member's own identity. It is not a Projects route,"
        " so the Projects manifest does not carry it (spec §9.1)."
    ),
    ("GET", "/auth/me/agent-access"): (
        "EA-6h (EA3-51). The edge reads the member's delete switch at"
        " tools/list. It is not a Projects route. Its PUT stays off the edge."
    ),
    # WS-MCP SW-31a (agent_coordination.md SW-31): the guidance of a task and
    # the refs of `my_work`. They are not Projects routes (the editor is a
    # Settings screen, and the chat tool is a follow-up).
    ("GET", "/agent-guidance/tasks/{task_id}"): (
        "SW-31a. `get_task_context` and `claim_task` read the org's guidance for"
        " a task. It is not a Projects route (agent_coordination.md SW-31)."
    ),
    ("GET", "/agent-guidance/refs"): (
        "SW-31a. `my_work` reads the id and version of the nearest guidance block"
        " of each row. It is not a Projects route (agent_coordination.md SW-31)."
    ),
    # MCP-G19a: `board_stats` counts over the scope of `list_tasks`. The chat
    # tool for it is a follow-up, so the manifest holds no row yet.
    ("GET", "/projects/tasks/stats"): (
        "MCP-G19a. `board_stats` counts the tasks that `list_tasks` lists, with"
        " the same scope function. The Projects manifest has no chat tool for it"
        " yet (spec §9.1)."
    ),
    # MCP-G21: `list_members` reads the members a task of a project can go to.
    ("GET", "/projects/assignable-members"): (
        "MCP-G21. `list_members` reads the members that `set_assignees` would"
        " accept. The Projects manifest has no chat tool for it yet (task 2216)."
    ),
    # MCP-P1a (spec §19.5, "The new pairs"): the two list routes of the app
    # door. They hold no data of an app.
    ("GET", "/agent-access/apps"): (
        "MCP-P1a. `list_apps` reads the apps that the door serves to the member."
        " It is not a Projects route (spec §19.4)."
    ),
    ("GET", "/agent-access/apps/{app}"): (
        "MCP-P1a. `describe_app` reads the ops of one app and their args schema."
        " It is not a Projects route (spec §19.4)."
    ),
    # MCP-P1b-2 (spec §19.5, "The new pairs"): the ask and the wait of
    # `app_write`. Neither is a Projects route, and neither runs a write.
    ("POST", "/agent-access/apps/{app}/requests"): (
        "MCP-P1b-2. `app_write` asks the member to approve one door call. The"
        " route opens a request and runs nothing (spec §19.5, path 2)."
    ),
    ("GET", "/agent-access/requests/{request_id}"): (
        "MCP-P1b-2. `app_write` waits for the member. The route gives an agent"
        " only a request of its own connection (spec §19.5, AD-16)."
    ),
    # WS-MCP SW-77a (agent_coordination.md SW-77a): the heartbeat of a box. It
    # is not a Projects route, and the chat never reaches it.
    ("POST", "/agent-box-health"): (
        "SW-77a. `report_box_health` posts the health of a box. Only a box"
        " token with box:runner reaches it. It is not a Projects route."
    ),
    # FORGE-4a (metorite_forge.md §4.2): the call of the Foreman. It has no MCP
    # tool, and the edge door of FORGE-4b sends it.
    ("POST", "/foreman/sync"): (
        "FORGE-4a. The Foreman of a machine reports and takes its start orders."
        " Only a box token with box:runner reaches it. It is not a Projects route."
    ),
    # SRV-5a (metorite_forge.md §23.5): the work log of a machine. It has no MCP
    # tool, and the edge door `foreman_log_door` sends it.
    ("POST", "/foreman/log"): (
        "SRV-5a. The Foreman of a machine sends what its agents said and their"
        " steps. Only a box token with box:runner reaches it. It gives no log"
        " back, and it is not a Projects route."
    ),
    # FORGE-W12a (metorite_forge.md §4.2): the read of the Foreman screen. It
    # has no MCP tool, and the edge door `foreman_map_door` sends it.
    ("GET", "/foreman/map"): (
        "FORGE-W12a. The Foreman screen reads the agent map and the own machines"
        " of its member. Only a box token with box:runner reaches it."
        " It is not a Projects route."
    ),
    # WS-MCP SW-77b (agent_coordination.md SW-77b): the read of the machine
    # record. It is not a Projects route, and the chat never reaches it.
    ("GET", "/agent-machines"): (
        "SW-77b. `list_agent_machines` reads the health of the boxes that the"
        " member may see. It is not a Projects route."
    ),
    # WS-KG KG-8 (knowledge_graph.md §9 and §11 Q3): two named platform
    # tools. Neither route is a Projects route, and no manifest carries it.
    ("GET", "/search/company"): (
        "KG-8. `search_company` asks every app as the member. The edge keeps the"
        " records of the apps that the connection's scopes open (MCP-Q7, spec §9.1)."
    ),
    ("GET", "/search/names"): (
        "KG-8. `get_entity` reads the card mode of `resolve_name` (D-FIND-3). The"
        " edge asks only for the kinds of the apps that the scopes open (spec §9.1)."
    ),
}

#: STU-ONE-5 (``ai_studio.md`` §6.5, ``external_agent_access.md`` §9.5). The
#: six pairs of the three Studio folder tools. No Studio route is a pair of
#: the Projects manifest, so each is a named exception of rule 2.
STUDIO_EXCEPTIONS: dict[tuple[str, str], str] = {
    ("GET", "/studio/packages"): (
        "STU-ONE-5. `studio_pull` lists the drafts of the member. It is not a"
        " Projects route (ai_studio.md §6.5)."
    ),
    ("GET", "/studio/packages/{package_id}/tree"): (
        "STU-ONE-5. `studio_pull` reads one draft as a folder. Only the owner reads"
        " it (ai_studio.md §6.5)."
    ),
    ("PUT", "/studio/packages/{package_id}/tree"): (
        "STU-ONE-5. `studio_push` saves the changed files of a draft as one"
        " revision. It never publishes (ai_studio.md §6.5)."
    ),
    ("POST", "/studio/packages/tree"): (
        "STU-ONE-5. `studio_push` makes a new private draft from a folder. It"
        " shares, installs and publishes nothing (ai_studio.md §6.5 rule 3)."
    ),
    ("POST", "/studio/packages/{package_id}/tree/check"): (
        "STU-ONE-5. `studio_check` checks the changed files of a draft. It writes"
        " nothing (ai_studio.md §6.5 rule 1)."
    ),
    ("POST", "/studio/folder/check"): (
        "STU-ONE-5. `studio_check` checks a whole folder. It writes nothing"
        " (ai_studio.md §6.5 rule 1)."
    ),
    ("POST", "/studio/packages/{package_id}/versions"): (
        "STU-MCP S1. `studio_publish` publishes the draft that its tree_sha names,"
        " on the route of the Studio page (ai_studio.md §6.9)."
    ),
    ("POST", "/studio/packages/{package_id}/backups"): (
        "STU-MCP S3a. `studio_export_data` copies the records and files of an app"
        " of the member into a backup. It changes no record (ai_studio.md §6.9)."
    ),
    ("POST", "/studio/packages/{package_id}/backups/{backup_id}/import"): (
        "STU-MCP S3b-1. `studio_import_data` stages the records of a migration of the"
        " member's own app. It changes no live record (ai_studio.md §6.9)."
    ),
    ("POST", "/studio/packages/{package_id}/backups/{backup_id}/restore"): (
        "STU-MCP S3c. `studio_restore_data` puts the member's own app back to a backup,"
        " after a backup of now (ai_studio.md §6.9)."
    ),
    ("GET", "/studio/packages/{package_id}/backups/{backup_id}"): (
        "STU-MCP S3a. `studio_export_data` reads the state of a backup of the"
        " member's own app (ai_studio.md §6.9)."
    ),
    ("GET", "/studio/packages/{package_id}/backups/{backup_id}/records"): (
        "STU-MCP S3a. `studio_export_data` reads one page of the records of a"
        " backup of the member's own app (ai_studio.md §6.9)."
    ),
    ("GET", "/studio/packages/{package_id}/backups/{backup_id}/files"): (
        "STU-MCP S3a-2. `studio_export_data` lists one page of the files of a"
        " backup of the member's own app (ai_studio.md §6.9)."
    ),
    ("GET", "/studio/packages/{package_id}/backups/{backup_id}/files/{file_id}"): (
        "STU-MCP S3a-2. The download door of the edge reads one file of a backup of"
        " the member's own app, for a link of `studio_export_data` (ai_studio.md §6.9)."
    ),
}
NAMED_EXCEPTIONS.update(STUDIO_EXCEPTIONS)

#: STU-ONE-5 (§6.5 rule 11, owner answer 0b9c93d6). The tools whose scope is
#: ``studio:write`` in place of ``projects:write``. The one exception of
#: rule 3. A new entry needs a spec amendment.
#: STU-MCP S1 (§6.9) adds ``studio_publish``, S3a ``studio_export_data``
#: S3b ``studio_import_data`` and S3c ``studio_restore_data``.
STUDIO_TOOLS = frozenset({"studio_pull", "studio_check", "studio_push", "studio_publish",
                          "studio_export_data", "studio_import_data", "studio_restore_data"})

#: STU-ONE-5. The two check routes of ``studio_check``. Each is a POST that
#: writes nothing, and it is not a route of the Projects manifest.
STUDIO_READ_ONLY_POSTS = frozenset({
    ("POST", "/studio/packages/{package_id}/tree/check"),
    ("POST", "/studio/folder/check"),
})

#: SW-77a. The tools whose scope is a box scope (``agent_oauth.BOX_SCOPES``),
#: each with that scope. Rule 3 reads the scope from here, not from
#: ``RESOURCE_SCOPES``. A new entry needs a spec amendment.
BOX_TOOLS: dict[str, str] = {"report_box_health": "box:runner"}

#: The tools of the app door whose route is the route of the op in each call
#: (MCP-P1a, spec §19.4). Rules 3 and 4 cannot read a fixed route for them,
#: so they skip them, and ``tests/unit/test_mcp_edge_app_door.py`` holds
#: them instead. ``list_apps`` and ``describe_app`` have fixed routes, and
#: rules 3 and 4 read them as any other tool.
DOOR_ROUTED_TOOLS = frozenset({"app_read", "app_write"})

#: PB-3a (D186). ``read_playbook`` reads the ``acb_playbook`` package and makes
#: no gateway request, so it has no route. Each such tool leaves rules 3 and 4
#: by its name here, and :func:`test_only_read_playbook_has_no_route` pins it.
PLAYBOOK_TOOLS = frozenset({"read_playbook"})

#: EA-3c-5 (spec §12.5a). ``open_session`` mints a signed handle with the
#: signing key of the edge and makes no gateway request, so it has no route
#: and holds no pair of ``MCP_ROUTES``. It leaves rules 3 and 4 by its name
#: here, and :func:`test_open_session_has_no_route_and_no_pair` pins it.
SESSION_TOOLS = frozenset({"open_session"})

#: The pairs of ``MCP_WRITE_ROUTES`` that are class X in the manifest, each
#: with its reason. The chat never reaches them. A new entry needs a spec
#: amendment (§9.5).
CLASS_X_WRITES: dict[tuple[str, str], str] = {
    ("POST", "/projects/tasks/{task_id}/agent-delete"): (
        "EA-6h (EA3-51). The MCP door only: an outside agent deletes after the"
        " member's yes and with the member's switch on. The chat deletes"
        " through delete_task and its card."
    ),
    ("POST", "/projects/nodes/{project_id}/sequences/{name}/reserve"): (
        "SW-27b (task 3893, agent_coordination.md SW-27). The MCP door only:"
        " reserve_number gives an outside agent the next number of a project"
        " sequence. The chat has no need to reserve a number."
    ),
    ("POST", "/projects/reservations/{reservation_id}/mark"): (
        "SW-27c1 (task 3938). The MCP door only: mark_number marks a number of"
        " the agent's own run used or released. A person's release is SW-27c3."
    ),
    # WS-MCP SW-114 (agent_coordination.md SW-114, §3.12.7 rule 11).
    ("POST", "/projects/agent-runs/{run_id}/children"): (
        "SW-114. The MCP door only: a hook of the agent reports a sub-agent"
        " through report_subagent, under an open run of the same member and"
        " connection. The chat starts no sub-agent, and a person gets 422."
    ),
    # WS-MCP SW-116 (agent_coordination.md SW-116, §3.12.11).
    ("POST", "/projects/agent-runs/{run_id}/jobs"): (
        "SW-116. The MCP door only: a lane hook reports an external job"
        " through report_job, under an open run of the same member and"
        " connection. The chat runs no job, and a person gets 422."
    ),
    # WS-MCP SW-108b-1 (agent_coordination.md SW-108b-1, §3.12.10).
    ("POST", "/projects/agent-runs/{run_id}/dispatches"): (
        "SW-108b-1. The MCP door only: an orchestrator records a task that it"
        " gives out through dispatch_task, from its own open run. The chat gives"
        " out no task, and a person gets 403."
    ),
    # FORGE-STEER (metorite_forge.md §11.9).
    ("POST", "/projects/agent-runs/{run_id}/reach"): (
        "FORGE-STEER. The MCP door only: the program that started a session"
        " reports how to reach it through report_session_reach, for its own open"
        " run. The chat starts no session, and a person gets 403."
    ),
    # WS-55 MCP-G28b (external_agent_access.md §9.2, task 2541).
    ("POST", "/projects/tasks/batch"): (
        "MCP-G28b. The MCP door only: update_tasks sends its whole call as one"
        " signed write, up to 50 items of the seven plain fields. The chat"
        " edits many tasks through bulk_edit and its card."
    ),
}

#: The pairs of ``MCP_WRITE_ROUTES`` that are class C in the manifest, each
#: with its reason. A new entry needs a spec amendment (§9.5 rule 2).
CLASS_C_WRITES: dict[tuple[str, str], str] = {
    ("DELETE", "/projects/comments/{activity_id}"): (
        "MCP-G9 (task 843). The chat deletes a comment through delete_comment"
        " and its card. A signed agent deletes only a comment that its own client"
        " wrote, on a task in its reach, and the tool has destructiveHint true"
        " (spec §9.2)."
    ),
    ("POST", "/projects/tasks/{task_id}/attachments"): (
        "CIV-14b (spec §12.9). The chat attaches a file of its own chat through"
        " attach_to_task and its card, so the chat manifest keeps class C. For an"
        " outside agent the upload is a class B write: one png, jpeg, gif or webp"
        " image of 3.75 MB at most, dark behind mcp_image_upload_orgs, and the"
        " author removes it in the Files tab through the detach route. FORGE-W6"
        " (metorite_forge.md §11.7): or one file of the closed list of"
        " file_probe, of 10 MB at most, dark behind mcp_file_upload_orgs."
    ),
}


#: The GET pairs of ``MCP_ROUTES`` that are class X in the manifest, each with
#: its reason. The chat never reaches them. A new entry needs a spec
#: amendment (§9.5).
CLASS_X_READS: dict[tuple[str, str], str] = {
    ("GET", "/projects/attachments/{attachment_id}/{filename}"): (
        "IMG-3 (projects_ai_chat.md §30.4, owner answer 2026-11-07). The MCP door"
        " only: get_attachment reads the bytes of an image or a text file, after"
        " it finds the id in the list of the task. A chat answer carries text."
    ),
}


def _gateway_routes() -> set[tuple[str, str]]:
    from gateway import main

    out: set[tuple[str, str]] = set()
    for route in served_routes(main.app.routes):
        for method in getattr(route, "methods", None) or ():
            out.add((method, getattr(route, "path", "")))
    return out


#: The methods a write pair may have (EA-6a, §9.5 rule 1). MCP-G2 adds
#: ``PUT``, for the one PUT of the assignee set. SW-16a adds ``DELETE``, for
#: the DELETE of a task link (``remove_task_link``). MCP-G9 adds a second
#: DELETE, of one comment (``delete_comment``).
WRITE_METHODS = frozenset({"PATCH", "POST", "PUT", "DELETE"})


def test_the_allowlist_is_not_empty_and_is_get_only_outside_the_write_pairs():
    """Rule 1, the method half. Every pair outside ``MCP_WRITE_ROUTES`` is a
    GET. Every write pair is a PATCH, a POST, a PUT or a DELETE, and sits in
    ``MCP_ROUTES``."""
    assert MCP_ROUTES, "an empty allowlist would make every rule below vacuous"
    assert MCP_WRITE_ROUTES <= MCP_ROUTES
    assert {method for method, _ in MCP_ROUTES - MCP_WRITE_ROUTES} == {"GET"}
    assert {method for method, _ in MCP_WRITE_ROUTES} <= WRITE_METHODS


def test_the_write_pairs_are_those_of_ea_6a_ea_6d_and_ea_12a():
    """A new write pair needs a spec amendment (§9.2, EA3-31). EA-6a listed
    the PATCH and the references POST. EA-6d adds the task create. EA-12a
    adds the three POST pairs of the agent runs (§12.1, EA12-9). EA-6c adds
    the comment POST (EA3-35). EA-6b adds the claim (§9.2, EA3-34). EA-6g
    adds the archive request (§9.5, EA3-40). EA-6h adds the agent delete
    (EA3-51). EA-14a adds the release (§12.3). MCP-G2 adds the PUT of the
    assignees and the task move (§9.2). MCP-G1 adds the node POST and PATCH,
    the move preview and the move (§9.2). MCP-G15 adds the outside decision
    (§12.1): an agent records a decision that its member made outside
    Metorite, on its own awaiting run. SW-16a adds the link POST and the link
    DELETE, the routes of ``add_task_link`` and ``remove_task_link``. SP-8a
    adds the PUT of the epic contract, the route of the ``epic_contract``
    block of ``update_task``. MCP-G9 adds the comment PATCH and DELETE, the
    routes of ``update_comment`` and ``delete_comment``. The route takes only
    a comment of the agent's own client (``test_mcp_edge_comment_edit_r8.py``)."""
    expected = {
        ("POST", "/projects/nodes"),
        ("PATCH", "/projects/nodes/{project_id}"),
        ("POST", "/projects/tasks/move/preview"),
        ("POST", "/projects/tasks/move"),
        ("PATCH", "/projects/tasks/{task_id}"),
        ("PUT", "/projects/tasks/{task_id}/assignees"),
        ("POST", "/projects/tasks/{task_id}/move"),
        ("POST", "/projects/tasks/{task_id}/refs"),
        ("POST", "/projects/tasks"),
        ("POST", "/projects/tasks/{task_id}/comments"),
        ("PATCH", "/projects/comments/{activity_id}"),
        ("DELETE", "/projects/comments/{activity_id}"),
        ("POST", "/projects/tasks/{task_id}/claim"),
        ("POST", "/projects/tasks/{task_id}/agent-runs"),
        ("POST", "/projects/agent-runs/{run_id}/activities"),
        ("POST", "/projects/agent-runs/{run_id}/finish"),
        ("POST", "/projects/agent-runs/{run_id}/release"),
        ("POST", "/projects/agent-runs/{run_id}/outside-decision"),
        ("POST", "/projects/tasks/{task_id}/archive-request"),
        ("POST", "/projects/tasks/{task_id}/agent-delete"),
        ("POST", "/projects/tasks/{task_id}/links"),
        ("DELETE", "/projects/tasks/{task_id}/links/{link_id}"),
        # WS-39 LP-1a: `post_project_update` (project_management_app.md §14.2a).
        ("POST", "/projects/nodes/{project_id}/updates"),
        ("PUT", "/projects/tasks/{task_id}/epic-contract"),
        # WS-MCP SW-23: `report_check` (agent_coordination.md SW-23). A pass
        # closes the task only under the rule of a status move.
        ("POST", "/projects/tasks/{task_id}/check-result"),
        # MCP-P1b-2: the ask of `app_write` (spec §19.5). It runs nothing.
        ("POST", "/agent-access/apps/{app}/requests"),
        # CIV-14b: `upload_task_image` (spec §12.9). One image, multipart.
        # FORGE-W6: the upload door of `attach_task_file` sends it too.
        ("POST", "/projects/tasks/{task_id}/attachments"),
        # WS-MCP SW-114: `report_subagent` (agent_coordination.md SW-114).
        ("POST", "/projects/agent-runs/{run_id}/children"),
        # WS-MCP SW-116: `report_job` (agent_coordination.md SW-116).
        ("POST", "/projects/agent-runs/{run_id}/jobs"),
        # WS-MCP SW-108b-1: `dispatch_task` (agent_coordination.md SW-108b-1).
        ("POST", "/projects/agent-runs/{run_id}/dispatches"),
        # FORGE-STEER: `report_session_reach`.
        ("POST", "/projects/agent-runs/{run_id}/reach"),
        # WS-MCP SW-32: `set_run_plan` (agent_coordination.md SW-32). It
        # replaces the plan of the agent's own run.
        ("PUT", "/projects/agent-runs/{run_id}/plan"),
        # WS-MCP SW-27b: `reserve_number` (agent_coordination.md SW-27). Each
        # call takes the next number of a project sequence.
        ("POST", "/projects/nodes/{project_id}/sequences/{name}/reserve"),
        # WS-MCP SW-27c1: `mark_number`, dark behind `sequence_marks_orgs`.
        ("POST", "/projects/reservations/{reservation_id}/mark"),
        # WS-MCP SW-77a: `report_box_health`, for a box token with box:runner.
        ("POST", "/agent-box-health"),
        # FORGE-4a: the call of the Foreman, for the same token. No tool.
        ("POST", "/foreman/sync"),
        # SRV-5a: the work log of a machine, for the same token. No tool.
        ("POST", "/foreman/log"),
        # STU-ONE-5: `studio_push` and `studio_check` (ai_studio.md §6.5).
        ("PUT", "/studio/packages/{package_id}/tree"),
        ("POST", "/studio/packages/tree"),
        ("POST", "/studio/packages/{package_id}/tree/check"),
        ("POST", "/studio/folder/check"),
        # STU-MCP S1: `studio_publish` (ai_studio.md §6.9).
        ("POST", "/studio/packages/{package_id}/versions"),
        # STU-MCP S3a: `studio_export_data` (ai_studio.md §6.9).
        ("POST", "/studio/packages/{package_id}/backups"),
        # STU-MCP S3b-1: `studio_import_data` (ai_studio.md §6.9).
        ("POST", "/studio/packages/{package_id}/backups/{backup_id}/import"),
        # STU-MCP S3c: `studio_restore_data` (ai_studio.md §6.9).
        ("POST", "/studio/packages/{package_id}/backups/{backup_id}/restore"),
        # WS-55 MCP-G28b: `update_tasks` (spec §9.2). One write of the call.
        ("POST", "/projects/tasks/batch"),
    }
    assert expected == set(MCP_WRITE_ROUTES)


def _reached(tools) -> set[tuple[str, str]]:
    """Every ``(method, route)`` a tool may send: its route, its reads, its
    prior writes, and the writes it sends IN PLACE of its own (MCP-G2)."""
    out = {(t.method, r) for t in tools.values()
           for r in (t.route, *t.routes, *t.prior_writes)}
    return out | {pair for t in tools.values() for pair in t.alt_writes}


#: The pairs that an agent must never reach (EA-6h, EA3-51). The plain task
#: delete has no switch, no version and no title check. The PUT of the switch
#: would let an agent turn its own delete on.
NEVER_ON_THE_EDGE = (
    ("DELETE", "/projects/tasks/{task_id}"),
    ("PUT", "/auth/me/agent-access"),
    # MCP-G1: "No grant writes" (WS-55). An agent makes a node and edits it,
    # and it never changes who sees it, moves it or archives it.
    ("POST", "/projects/nodes/{project_id}/grants"),
    ("DELETE", "/projects/nodes/{project_id}/grants/{grant_id}"),
    ("POST", "/projects/nodes/{project_id}/move"),
    ("POST", "/projects/nodes/{project_id}/archive"),
    ("DELETE", "/projects/nodes/{project_id}"),
    # WS-39 LP-1a (project_management_app.md §14.2a): the delete of a project
    # update stays a member's act in this slice.
    ("DELETE", "/projects/nodes/{project_id}/updates/{update_id}"),
    # WS-MCP SW-18a (agent_coordination.md SW-18a): a person accepts agent
    # work. An agent never reaches the approve, so it cannot approve its own
    # work. The setting is a key of `POST /agent-policies`, which refuses a
    # signed agent (SW-94).
    ("POST", "/projects/tasks/{task_id}/agent-review"),
    # WS-MCP SW-121c (agent_coordination.md §5.13.8, Q24f): who may answer for a
    # member is an identity write of that member. Only a person writes it, in
    # the panel or on one chat card. The routes refuse an agent caller too.
    ("GET", "/projects/answer-stand-ins"),
    ("GET", "/projects/answer-stand-ins/candidates"),
    ("POST", "/projects/answer-stand-ins"),
    ("DELETE", "/projects/answer-stand-ins/{record_id}"),
    # STU-ONE-5 (ai_studio.md §6.5 rules 4 and 5): no MCP tool approves,
    # installs, shares, keeps or restores a Studio app, and no tool writes the
    # code files of a draft past the folder join. STU-MCP S1 (§6.9, D255 point
    # 5 as amended) took the publish out of this list, for `studio_publish`.
    ("POST", "/studio/packages/{package_id}/versions/{version}/approval"),
    ("POST", "/studio/packages/{package_id}/install"),
    ("DELETE", "/studio/packages/{package_id}/install"),
    ("PUT", "/studio/packages/{package_id}/install/run-as"),
    ("PUT", "/studio/packages/{package_id}/install/roles"),
    # SHARE-1g-1: the read gives the names of people too.
    ("GET", "/studio/packages/{package_id}/install/roles"),
    ("POST", "/studio/packages/{package_id}/share"),
    ("DELETE", "/studio/packages/{package_id}/share/{email}"),
    ("POST", "/studio/packages/{package_id}/keep"),
    ("POST", "/studio/packages/{package_id}/restore"),
    # STU-MCP S3d: only the owner reads and publishes a prepared version.
    ("GET", "/studio/packages/{package_id}/backups/{backup_id}/prepared"),
    ("POST", "/studio/packages/{package_id}/backups/{backup_id}/publish"),
    ("PUT", "/studio/packages/{package_id}/files"),
    # SBX-12d (agent_sandbox.md §12.12): a member drops their own repair pin.
    # An agent never writes it, as it never writes an install.
    ("DELETE", "/studio/packages/{package_id}/pin"),
    # SHARE-3a-1: the read gives the names and the addresses of people.
    ("GET", "/studio/packages/{package_id}/audience"),
    # SHARE-3a-3a: the check finds people by name, and it goes before a share.
    ("POST", "/studio/packages/{package_id}/share/check"),
    # SHARE-1c-3a: the same for a change of the roles.
    ("POST", "/studio/packages/{package_id}/install/roles/check"),
)


def test_the_plain_delete_and_the_switch_write_stay_off_the_edge():
    """EA-6h (H9). Mutation: put the plain DELETE in ``MCP_WRITE_ROUTES``,
    and this test fails."""
    served = _gateway_routes()
    for pair in NEVER_ON_THE_EDGE:
        assert pair in served, pair
        assert pair not in MCP_ROUTES, pair
    from agent_edge.tools import TOOLS

    reached = _reached(TOOLS)
    assert not reached & set(NEVER_ON_THE_EDGE), reached & set(NEVER_ON_THE_EDGE)
    classes = {(r.method, r.path): r.cls for r in m.MANIFEST}
    for pair in CLASS_X_WRITES:
        assert pair in MCP_WRITE_ROUTES and classes[pair] == "X", pair


#: The two routes that archive (EA-6g, EA3-40). Only the member archives, so
#: neither is a pair of the edge, and branch 0 refuses a signed request to
#: either with 401.
ARCHIVE_ROUTES = (
    ("POST", "/projects/tasks/{task_id}/archive"),
    ("POST", "/projects/agent-runs/{run_id}/archive-approval"),
)


def test_the_archive_and_its_approval_stay_off_the_edge():
    """EA-6g (§9.5, EA3-40 rules 2 and 6). Mutation: put the approval pair
    in ``MCP_WRITE_ROUTES``, and this test and rule 2 fail."""
    served = _gateway_routes()
    classes = {(r.method, r.path): r.cls for r in m.MANIFEST}
    for pair in ARCHIVE_ROUTES:
        assert pair in served, pair
        assert pair not in MCP_ROUTES, pair
        # WS-64 OP-6e (D-OP-13): the approval is class X, with a reason. The chat
        # lists the request and never answers it. The archive itself stays class C.
        assert classes[pair] == ("X" if pair[1].endswith("/archive-approval") else "C"), pair
    request = ("POST", "/projects/tasks/{task_id}/archive-request")
    assert request in MCP_WRITE_ROUTES and classes[request] == "B"
    from agent_edge.tools import TOOLS

    reached = _reached(TOOLS)
    assert not reached & set(ARCHIVE_ROUTES), reached & set(ARCHIVE_ROUTES)


#: MCP-P1b-1 (§19.5, "The member routes"). A person's decision on an app
#: request, and the member's list of requests. Neither is ever a pair of the
#: edge or of the app door, so branch 0 refuses a signed call to either.
MEMBER_ONLY_REQUEST_ROUTES = (
    ("POST", "/agent-access/requests/{request_id}/decision"),
    ("GET", "/agent-access/requests"),
)


def test_decision_route_not_in_door_sets():
    """MCP-P1b-1 (§19.5, §19.11). The decision route serves a member session
    only. It is in no set of the door: not ``MCP_ROUTES``, not
    ``MCP_WRITE_ROUTES`` and not ``door_routes()``, and no edge tool reaches
    it. Mutation: put the decision pair in ``MCP_WRITE_ROUTES``, and this
    test fails."""
    from acb_common import app_manifests

    served = _gateway_routes()
    door = set(app_manifests.door_routes())
    for pair in MEMBER_ONLY_REQUEST_ROUTES:
        assert pair in served, pair
        assert pair not in MCP_ROUTES and pair not in MCP_WRITE_ROUTES, pair
        assert pair not in door, pair
    from agent_edge.tools import TOOLS

    reached = _reached(TOOLS)
    assert not reached & set(MEMBER_ONLY_REQUEST_ROUTES)


def test_rule_1_each_pair_is_a_route_the_gateway_serves():
    served = _gateway_routes()
    missing = sorted(pair for pair in MCP_ROUTES if pair not in served)
    assert not missing, (
        "These MCP_ROUTES pairs name no route the gateway serves. A stale pair "
        "is a tool that will fail. Fix agent_oauth.MCP_ROUTES:\n  "
        + "\n  ".join(f"{method} {path}" for method, path in missing)
    )


def test_rule_2_each_pair_is_class_a_or_a_named_exception():
    classes = {(r.method, r.path): r.cls for r in m.MANIFEST}
    wrong: list[str] = []
    for pair in sorted(MCP_ROUTES):
        if pair in NAMED_EXCEPTIONS:
            assert pair not in classes or classes[pair] == "A", pair
            continue
        cls = classes.get(pair)
        allowed = {"A", "B"} if pair in MCP_WRITE_ROUTES else {"A"}
        if pair in CLASS_X_WRITES or pair in CLASS_X_READS:
            allowed = {"X"}
        if pair in CLASS_C_WRITES:
            allowed = {"C"}
        if cls not in allowed:
            wrong.append(f"{pair[0]} {pair[1]} (class {cls or 'none'})")
    assert not wrong, (
        "MCP_ROUTES may hold only class A reads of the Projects manifest, a "
        "class B write of MCP_WRITE_ROUTES, or a named exception:\n  "
        + "\n  ".join(wrong)
    )


def test_every_named_exception_is_still_in_the_allowlist():
    stale = sorted(set(NAMED_EXCEPTIONS) - set(MCP_ROUTES))
    assert not stale, stale
    assert set(CLASS_X_WRITES) <= set(MCP_WRITE_ROUTES)
    assert set(CLASS_C_WRITES) <= set(MCP_WRITE_ROUTES)
    assert set(CLASS_X_READS) <= set(MCP_ROUTES) - set(MCP_WRITE_ROUTES)


def test_the_bytes_read_is_the_one_class_x_read_and_only_get_attachment_reaches_it():
    """IMG-3. The bytes route is a GET of ``MCP_ROUTES`` and not a write
    pair, class X in the manifest, and one tool reaches it. Mutation: add the
    pair to the ``routes`` of ``get_task``, and this test fails."""
    from agent_edge.tools import TOOLS

    classes = {(r.method, r.path): r.cls for r in m.MANIFEST}
    assert set(CLASS_X_READS) == {("GET", "/projects/attachments/{attachment_id}/{filename}")}
    for pair in CLASS_X_READS:
        assert pair in MCP_ROUTES and pair not in MCP_WRITE_ROUTES, pair
        assert classes[pair] == "X", pair
        reaching = {t.name for t in TOOLS.values()
                    if pair in {(t.method, r) for r in (t.route, *t.routes)}}
        assert reaching == {"get_attachment"}, reaching


# ── Rules 3 and 4: the edge's tool records (EA-3b-1) ────────────────────────

#: The four annotations of every EA-3 tool, and their values (§9.5).
READ_HINTS = {
    "readOnlyHint": True,
    "destructiveHint": False,
    "idempotentHint": True,
    "openWorldHint": False,
}

#: The four annotations of a write tool of EA-6a (§9.2).
WRITE_HINTS = {**READ_HINTS, "readOnlyHint": False}

#: The write tools whose ``idempotentHint`` is false, each with its reason. A
#: new entry needs a spec amendment (§9.2).
NON_IDEMPOTENT_WRITES: dict[str, str] = {
    "reserve_number": (
        "SW-27b. Each call takes a new number of the sequence, and no number"
        " comes back (agent_coordination.md SW-27)."
    ),
    "studio_export_data": (
        "STU-MCP S3a. A call with no backup_id makes a new backup each time"
        " (ai_studio.md §6.9)."
    ),
    "create_task": (
        "EA-6d. The hint is one value for every call, and a call with no"
        " idempotency_key makes a new task each time (spec §9.2)."
    ),
    "create_project": (
        "MCP-G1. A call with no idempotency_key makes a new node each time, as"
        " for create_task (spec §9.2)."
    ),
}

#: The write tools that destroy data, each with its four hints. A new entry
#: needs a spec amendment (§9.2).
DESTRUCTIVE_WRITES: dict[str, dict[str, bool]] = {
    # EA-6h (EA3-51 layer 2). The client asks the person before each call.
    "delete_task": {"readOnlyHint": False, "destructiveHint": True,
                    "idempotentHint": False, "openWorldHint": False},
    # MCP-G2 fix round 1. It replaces the whole set, and an empty list
    # removes every assignee. The same call twice changes nothing more.
    "set_assignees": {"readOnlyHint": False, "destructiveHint": True,
                      "idempotentHint": True, "openWorldHint": False},
    # MCP-G1. A move drops each value with no field in the destination, and
    # it can change who sees a task. A second call moves nothing more.
    "move_tasks": {"readOnlyHint": False, "destructiveHint": True,
                   "idempotentHint": True, "openWorldHint": False},
    # MCP-G9. An edit replaces the words with no copy, and a delete removes
    # them. The required key makes the same call twice change nothing more.
    "update_comment": {"readOnlyHint": False, "destructiveHint": True,
                       "idempotentHint": True, "openWorldHint": False},
    "delete_comment": {"readOnlyHint": False, "destructiveHint": True,
                       "idempotentHint": True, "openWorldHint": False},
    # SW-27c1. A release burns the number for good. The same mark twice
    # changes nothing more.
    "mark_number": {"readOnlyHint": False, "destructiveHint": True,
                    "idempotentHint": True, "openWorldHint": False},
}

#: The tools of a write pair that write nothing, each with its reason. Each
#: keeps the hints of a read, and its route is a read-only POST of the
#: manifest. A new entry needs a spec amendment (§9.2).
READ_ONLY_POST_TOOLS: dict[str, str] = {
    "preview_move_tasks": (
        "MCP-G1. It posts the move preview, which writes nothing. Branch 0 admits"
        " a POST only for a pair of MCP_WRITE_ROUTES, so it needs projects:write."
    ),
    "studio_check": (
        "STU-ONE-5. It posts a folder to a check route, which writes nothing. Its"
        " routes are STUDIO_READ_ONLY_POSTS, and it needs studio:write."
    ),
}


def _tools() -> list:
    """Every tool with a fixed route. The two door-routed tools of MCP-P1a
    (:data:`DOOR_ROUTED_TOOLS`) are left out, and the next test pins them."""
    from agent_edge.tools import TOOLS

    assert TOOLS, "an empty tool list would make rules 3 and 4 vacuous"
    return [t for t in TOOLS.values()
            if t.name not in DOOR_ROUTED_TOOLS and t.name not in PLAYBOOK_TOOLS
            and t.name not in SESSION_TOOLS]


def _shapes() -> list:
    """:func:`_tools`, and the second shape of each tool that has one
    (STU-CAP-2 slice B1): the schemas and the text that an organization of
    ``studio_large_push_allowed`` gets. Rules 3 and 4 read both shapes."""
    from dataclasses import replace

    found = _tools()
    large = [t for t in found if t.large_input is not None]
    assert {t.name for t in large} == {"studio_check", "studio_pull", "studio_push"}
    return [*found, *(replace(
        t, input_schema=t.large_input, output_schema=t.large_output,
        description=t.large_description, edge_inputs=t.edge_inputs | t.large_edge_inputs,
        large_input=None) for t in large)]


def test_only_the_two_door_tools_leave_rules_3_and_4():
    """MCP-P1a. A tool leaves rules 3 and 4 only by its name in
    :data:`DOOR_ROUTED_TOOLS`, and each such tool has an app scope and no
    fixed route. Mutation: give ``get_task`` an ``app_scope``, or add a name
    to the set, and this test fails."""
    from agent_edge.tools import TOOLS

    routed = {name for name, tool in TOOLS.items() if tool.app_scope}
    assert routed == DOOR_ROUTED_TOOLS
    for name in DOOR_ROUTED_TOOLS:
        tool = TOOLS[name]
        assert tool.door and not tool.route and not tool.params, name
        assert tool.required_scope is None, name
    door = {name for name, tool in TOOLS.items() if tool.door}
    assert door == {"list_apps", "describe_app", *DOOR_ROUTED_TOOLS}


def test_only_read_playbook_has_no_route():
    """PB-3a. A tool with no gateway route is the playbook tool and nothing
    else. It needs ``projects:read``, it has the hints of a read, and it makes
    no gateway request but the read of the member for the Studio step (S0).
    Mutation: give ``get_task`` an empty route, or drop the
    ``playbook`` flag of ``read_playbook``, and this test fails."""
    from agent_edge.tools import READ_ANNOTATIONS, TOOLS

    no_route = {name for name, tool in TOOLS.items()
                if not tool.route and name not in DOOR_ROUTED_TOOLS}
    assert no_route == PLAYBOOK_TOOLS | SESSION_TOOLS
    for name in PLAYBOOK_TOOLS:
        tool = TOOLS[name]
        assert tool.playbook and not tool.door and not tool.app_scope, name
        assert tool.required_scope == "projects:read", name
        assert tool.method == "GET" and not tool.routes and not tool.params, name
        assert dict(tool.annotations) == dict(READ_ANNOTATIONS), name
    assert {n for n, t in TOOLS.items() if t.playbook} == PLAYBOOK_TOOLS


def test_open_session_has_no_route_and_no_pair():
    """EA-3c-5. ``open_session`` is the one tool of :data:`SESSION_TOOLS`. It
    is a read for any live token, with the hints of a read, no input, no
    route and no pair. Mutation: give it a route, or drop its
    ``session_handle`` flag, and this test fails."""
    from agent_edge.tools import READ_ANNOTATIONS, TOOLS

    assert {n for n, t in TOOLS.items() if t.session_handle} == SESSION_TOOLS
    for name in SESSION_TOOLS:
        tool = TOOLS[name]
        assert tool.required_scope is None, name
        assert tool.method == "GET" and not tool.route and not tool.routes, name
        assert not tool.params and not tool.edge_inputs, name
        assert not tool.input_schema["properties"], name
        assert dict(tool.annotations) == dict(READ_ANNOTATIONS), name
        assert not (tool.door or tool.playbook or tool.app_scope or tool.runs), name
        assert not any(route == "" for _, route in MCP_ROUTES), name


def _body_fields(dependant) -> set[str]:
    """The names a body may carry: each field of each body MODEL, or the
    alias of a body parameter that is not a model (EA-6a, rule 4)."""
    from pydantic import BaseModel

    names: set[str] = set()
    for field in dependant.body_params:
        kind = getattr(field, "type_", None) or field.field_info.annotation
        if isinstance(kind, type) and issubclass(kind, BaseModel):
            names |= {f.alias or n for n, f in kind.model_fields.items()}
        else:
            names.add(field.alias)
    return names


def _route_parameters() -> dict[tuple[str, str], set[str]]:
    """``{(method, template): names}`` of each route, from FastAPI's
    ``dependant``: the path, query and header parameters, its dependencies
    too, and the fields of its body models (EA-6a)."""
    from gateway import main

    def nested(dependant) -> set[str]:
        names = {q.alias for q in dependant.query_params}
        names |= {h.alias for h in dependant.header_params}
        for sub in dependant.dependencies:
            names |= nested(sub)
        return names

    out: dict[tuple[str, str], set[str]] = {}
    for route in served_routes(main.app.routes):
        dependant = getattr(route, "dependant", None)
        if dependant is None:  # a route with no FastAPI dependant, such as a mount
            continue
        names = ({p.alias for p in dependant.path_params} | nested(dependant)
                 | _body_fields(dependant))
        for method in getattr(route, "methods", None) or ():
            out[(method, route.path)] = names
    return out


def _scope_faults(tool, box_scope: str | None, resource_scopes) -> list[str]:
    """The scope faults of one tool record (rule 3). SW-77a: a box tool needs
    its box scope of :data:`BOX_TOOLS` and the mark ``box``. Any other tool
    needs a resource scope, or ``None``."""
    if box_scope is not None:
        if tool.required_scope != box_scope or not tool.box:
            return [f"{tool.name}: a box tool needs {box_scope}"]
        return []
    if tool.box:
        return [f"{tool.name}: a box tool that BOX_TOOLS does not name"]
    if tool.required_scope is not None and tool.required_scope not in resource_scopes:
        return [f"{tool.name}: required_scope {tool.required_scope!r}"]
    return []


def _write_scope_faults(tool: object, *, write: bool, box_scope: object) -> list[str]:
    """A write needs ``projects:write``. STU-ONE-5: the three Studio folder
    tools need ``studio:write`` and the Studio flag, and no other tool
    needs ``studio:write``."""
    from acb_auth.agent_oauth import PROJECTS_WRITE, STUDIO_RELEASE, STUDIO_WRITE

    if tool.name in STUDIO_TOOLS:
        need = (STUDIO_RELEASE if tool.name in ("studio_publish", "studio_export_data", "studio_import_data",
                                                 "studio_restore_data")
                else STUDIO_WRITE)
        if tool.required_scope != need or not tool.studio:
            return [f"{tool.name}: a Studio folder tool needs {need}"]
        return []
    if tool.required_scope in (STUDIO_WRITE, STUDIO_RELEASE):
        return [f"{tool.name}: {tool.required_scope}, and not a named Studio tool"]
    if write and box_scope is None and tool.required_scope != PROJECTS_WRITE:
        return [f"{tool.name}: a write needs {PROJECTS_WRITE}"]
    return []


def test_rule_3_each_tool_declares_its_scope_hints_and_schemas():
    from acb_auth.agent_oauth import RESOURCE_SCOPES

    wrong: list[str] = []
    for tool in _shapes():
        box_scope = BOX_TOOLS.get(tool.name)
        if not hasattr(tool, "required_scope"):
            wrong.append(f"{tool.name}: no required_scope")
        else:
            wrong.extend(_scope_faults(tool, box_scope, RESOURCE_SCOPES))
        write = tool.method != "GET"
        hints = WRITE_HINTS if write else READ_HINTS
        if write and tool.name in NON_IDEMPOTENT_WRITES:
            hints = {**WRITE_HINTS, "idempotentHint": False}
        if write and tool.name in DESTRUCTIVE_WRITES:
            hints = DESTRUCTIVE_WRITES[tool.name]
        if write and tool.name in READ_ONLY_POST_TOOLS:
            hints = READ_HINTS
            posts = set(m.READ_ONLY_POSTS) | STUDIO_READ_ONLY_POSTS
            if not {(tool.method, tool.route), *tool.alt_writes} <= posts:
                wrong.append(f"{tool.name}: {tool.route} is not a read-only POST")
        if tool.annotations.get("destructiveHint") and tool.name not in DESTRUCTIVE_WRITES:
            wrong.append(f"{tool.name}: destructive, and not a named exception")
        if dict(tool.annotations) != hints:
            wrong.append(f"{tool.name}: annotations {dict(tool.annotations)}")
        wrong.extend(_write_scope_faults(tool, write=write, box_scope=box_scope))
        for name in ("input_schema", "output_schema"):
            schema = getattr(tool, name, None)
            if not isinstance(schema, dict) or schema.get("type") != "object":
                wrong.append(f"{tool.name}: {name} is not an object schema")
        listed = tool.describe()
        for key in ("inputSchema", "outputSchema", "annotations", "title"):
            if not listed.get(key):
                wrong.append(f"{tool.name}: tools/list shows no {key}")
    assert not wrong, "\n  ".join(["A tool record breaks §9.5 rule 3:", *wrong])


def test_the_box_runner_scope_covers_only_its_named_pairs():
    """SW-77a (``agent_coordination.md`` SW-77a, Q18). ``box:runner`` is a box
    scope that consent never grants, and only the box tools of
    :data:`BOX_TOOLS` need it. Each one sends a pair of ``BOX_WRITE_ROUTES``
    that needs the scope at branch 0. Mutation: give ``get_task`` the scope
    ``box:runner``, drop the pair from ``BOX_WRITE_ROUTES``, or let
    ``parse_scope`` keep ``box:runner``, and this test fails."""
    from acb_auth import agent_oauth
    from agent_edge.tools import TOOLS

    assert agent_oauth.BOX_SCOPES == ("box:runner",)
    for scope in agent_oauth.BOX_SCOPES:
        assert scope not in agent_oauth.SUPPORTED_SCOPES
        assert scope not in agent_oauth.RESOURCE_SCOPES
        assert agent_oauth.parse_scope(scope) == ()
        assert agent_oauth.parse_scope(f"projects:read {scope}") == ("projects:read",)
    boxed = {t.name for t in TOOLS.values()
             if t.box or t.required_scope in agent_oauth.BOX_SCOPES}
    assert boxed == set(BOX_TOOLS)
    for name in boxed:
        tool = TOOLS[name]
        pair = (tool.method, tool.route)
        assert pair in MCP_WRITE_ROUTES, pair
        assert agent_oauth.BOX_WRITE_ROUTES[pair] == tool.required_scope, pair
        assert not tool.routes and not tool.prior_writes and not tool.alt_writes, name
    assert set(agent_oauth.BOX_WRITE_ROUTES) <= set(MCP_WRITE_ROUTES)


#: The inputs that the edge applies itself, because the route takes no such
#: parameter. Each one is a named exception of rule 4, and a new one needs a
#: spec amendment (§9.5 rule 4). ``GET /projects/tree`` takes no parameter.
NAMED_EDGE_INPUTS: frozenset[tuple[str, str]] = frozenset({
    ("list_projects", "parent_id"),
    ("list_projects", "text"),
    ("list_projects", "limit"),
    ("list_projects", "cursor"),
    # MCP-G19c. `compact` of `get_project` leaves out the reads of the field
    # definitions and the tags. `GET /projects/nodes/{project_id}` takes no
    # such parameter.
    ("get_project", "compact"),
    # STU-MCP S3a-2. `files` of `studio_export_data` chooses the route: the
    # files of the table in place of its records. No route takes it.
    ("studio_export_data", "files"),
    # STU-MCP S3b-1. The route reads a raw body, as `studio_push` does.
    ("studio_import_data", "tree_sha"),
    ("studio_import_data", "object"),
    ("studio_import_data", "records"),
    ("studio_import_data", "start_over"),
    ("studio_import_data", "idempotency_key"),
    ("studio_restore_data", "tree_sha"),
    ("studio_restore_data", "idempotency_key"),
    # MCP-G21. The gateway returns the whole list, and the edge pages it.
    ("list_members", "limit"),
    ("list_members", "cursor"),
    ("list_tags", "limit"),
    ("list_tags", "cursor"),
    # EA-6d. The edge keeps the key in its own slot (`agent_edge.idempotency`),
    # and the route takes no such field (spec §9.2 and §9.5 rule 4).
    ("create_task", "idempotency_key"),
    # EA-6c (EA3-35). The same slot, keyed by the tool name too. The comment
    # route takes no such field either.
    ("add_comment", "idempotency_key"),
    # EA-15b (§12.4). The edge cuts its merged rows to this length. No route
    # of `my_work` takes it.
    ("my_work", "limit"),
    # MCP-G4. The edge keeps the runs whose session key is the caller's. The
    # runs route takes no such parameter.
    ("list_agent_runs", "mine_only"),
    # MCP-G1. The edge checks the level against the parent, and the node
    # route takes no level. The key uses the slot of `create_task`.
    ("create_project", "level"),
    ("create_project", "idempotency_key"),
    # MCP-G1. The edge compares it with the id of the preview that it runs
    # again. The move route takes no such field.
    ("move_tasks", "preview_id"),
    # CIV-14c. The edge picks the page size and pages the timeline itself.
    ("get_task_context", "comments"),
    # MCP-G20, MCP-G28b. The edge sends the list as the `items` of the batch
    # route, one item for each entry. Each entry holds the task, its version
    # and the seven plain fields, each with the rule of `update_task`
    # (`test_rule_4_each_item_of_update_tasks_is_an_update_task_input`).
    ("update_tasks", "updates"),
    # MCP-G9. The slot of `add_comment`, keyed by the tool name. The comment
    # routes take no such field.
    ("update_comment", "idempotency_key"),
    ("delete_comment", "idempotency_key"),
    # WS-39 LP-1a. The slot of `add_comment`, keyed by the tool name. The
    # update route takes no such field.
    ("post_project_update", "idempotency_key"),
    # CIV-14b (spec §12.9). The slot of `add_comment`, keyed by the tool name.
    # The upload route takes a form with one file and no key.
    ("upload_task_image", "idempotency_key"),
    # FORGE-W6 (metorite_forge.md §11.7). The slot of `add_comment`, keyed by
    # the tool name. The upload route takes a form with one file. The size and
    # the SHA-256 are the promise that the upload door holds the file to.
    ("attach_task_file", "idempotency_key"),
    ("attach_task_file", "size_bytes"),
    ("attach_task_file", "sha256"),
    # STU-ONE-5 (ai_studio.md §6.5, spec §9.5 rule 4). The slot of
    # `add_comment` keeps the key of `studio_push`, with the tool name. The
    # edge picks the route from `package_id` and `new_name`. `PUT .../tree`
    # and the check routes read a raw body and no model, so rule 4 cannot read
    # `base` and `files` from the route.
    ("studio_push", "idempotency_key"),
    ("studio_push", "package_id"),
    ("studio_push", "new_name"),
    ("studio_push", "base"),
    ("studio_push", "files"),
    ("studio_push", "replace"),
    ("studio_check", "package_id"),
    ("studio_check", "files"),
    ("studio_check", "replace"),
    # STU-CAP-2 slice B1 (ai_studio.md §6.9). The size and the SHA-256 of a zip
    # that the shell sends to the upload door. No route takes them.
    ("studio_push", "zip"),
    ("studio_check", "zip"),
    # STU-CAP-2 slice B2. The edge gives a download link in place of the files.
    ("studio_pull", "as_zip"),
    # STU-MCP S1 (ai_studio.md §6.9). The publish route reads a raw body too.
    ("studio_publish", "tree_sha"),
    ("studio_publish", "notes"),
    # STU-MCP S3b-2: the publish that migrates. The route reads a raw body.
    ("studio_publish", "backup_id"),
    ("studio_publish", "remove_objects"),
})

#: The reads of EA-15 (§12.4). Each composes routes that are already in
#: ``MCP_ROUTES``, so EA-15 adds no pair.
EA15_READS = ("get_task_context", "my_work")


def test_the_ea15_reads_are_listed_and_add_no_pair():
    """EA-15a and EA-15b (§12.4). Both tools are reads of ``projects:read``,
    and each route they reach is a GET pair that EA-15 found in the list.
    Mutation: drop ``MY_WORK`` from ``TOOLS``, and this test fails."""
    from acb_auth.agent_oauth import PROJECTS_READ
    from agent_edge.tools import TOOLS

    for name in EA15_READS:
        tool = TOOLS[name]
        assert tool.method == "GET" and tool.required_scope == PROJECTS_READ, name
        assert dict(tool.annotations) == READ_HINTS, name
        assert tool.runs is False, name  # the queue of assigned tasks needs no runs
        assert not tool.prior_writes, name
        for route in (tool.route, *tool.routes):
            assert ("GET", route) in MCP_ROUTES, (name, route)
    assert TOOLS["my_work"].edge_inputs == frozenset({"limit"})
    assert TOOLS["get_task_context"].edge_inputs == frozenset({"comments"})


def test_ea5_the_company_context_reads_auth_me_and_adds_no_pair():
    """EA-5 (D-EA-6, corrected 2026-11-25). ``get_company_context`` reads
    ``GET /auth/me``, the pair of ``whoami``, and no other route. So the
    allowlist gains no entry: the branding pair stays out, and the tool's one
    route is a named exception that EA-3 already held. It needs
    ``context:read``, it has the hints of a read, and it is dark on
    ``agent_resources_orgs``. Mutation: give the tool the route
    ``/settings/branding``, or add that pair to ``MCP_ROUTES``, and this
    test fails."""
    from acb_auth.agent_oauth import CONTEXT_READ
    from agent_edge.tools import TOOLS

    tool = TOOLS["get_company_context"]
    pair = ("GET", "/auth/me")
    assert (tool.method, tool.route) == pair and tool.routes == (pair[1],)
    assert pair in MCP_ROUTES and pair in NAMED_EXCEPTIONS
    assert tool.required_scope == CONTEXT_READ
    assert dict(tool.annotations) == READ_HINTS
    assert tool.resources is True
    assert not tool.params and not tool.edge_inputs and not tool.prior_writes
    assert not tool.alt_writes and not tool.param_routes
    assert tool.input_schema["properties"] == {}
    assert ("GET", "/settings/branding") not in MCP_ROUTES
    assert not {p for _, p in MCP_ROUTES if p.startswith("/settings")}
    assert set(tool.output_schema["properties"]) == {"name", "slug"}
    assert tool.output_schema["additionalProperties"] is False


def test_only_get_company_context_needs_context_read():
    """EA-5. ``context:read`` reaches one tool. A second needs a spec
    amendment (§8)."""
    from acb_auth.agent_oauth import CONTEXT_READ
    from agent_edge.tools import TOOLS

    assert [n for n, t in TOOLS.items() if t.required_scope == CONTEXT_READ] == [
        "get_company_context"]
    assert [n for n, t in TOOLS.items() if t.resources] == ["get_company_context"]


def test_sw113_the_agent_map_is_a_read_of_the_one_overview_route():
    """WS-MCP SW-113 (``agent_coordination.md`` §3.12.7 rule 12). The tool
    reads the map of SW-102 through the overview route, and no other route.
    It needs ``projects:read``, it has the hints of a read, and it shows with
    the runs flag off too, as the gateway map answers then. The pair is
    class A in the Projects manifest, so rule 2 needs no exception. Mutation:
    drop the pair from ``MCP_ROUTES``, and this test and rule 4 fail."""
    from acb_auth.agent_oauth import PROJECTS_READ
    from agent_edge.tools import TOOLS

    tool = TOOLS["get_agent_map"]
    pair = ("GET", "/projects/agents/overview")
    assert (tool.method, tool.route) == pair and tool.routes == (pair[1],)
    assert pair in MCP_ROUTES and pair not in NAMED_EXCEPTIONS
    assert tool.required_scope == PROJECTS_READ
    assert dict(tool.annotations) == READ_HINTS
    assert tool.runs is False and not tool.edge_inputs and not tool.prior_writes
    assert dict(tool.params) == {"project_id": "project_id", "show_quiet": "show_quiet"}
    classes = {(r.method, r.path): r.cls for r in m.MANIFEST}
    assert classes[pair] == "A"


def test_kg8_company_search_and_the_card_are_reads_of_the_two_search_routes():
    """WS-KG KG-8 (``knowledge_graph.md`` §9). ``search_company`` reads
    ``GET /search/company`` and ``get_entity`` reads ``GET /search/names``,
    and no other route. Each needs ``projects:read``, has the hints of a read,
    shows with every flag off, and has no edge input. Both pairs are named
    exceptions of rule 2, because no manifest carries them. Mutation: drop a
    pair from ``MCP_ROUTES``, and this test and rule 4 fail."""
    from acb_auth.agent_oauth import PROJECTS_READ
    from agent_edge.tools import TOOLS

    for name, route, params in (
            ("search_company", "/search/company", {"query": "q", "per_app": "k"}),
            ("get_entity", "/search/names", {"name": "name"})):
        tool = TOOLS[name]
        pair = ("GET", route)
        assert (tool.method, tool.route) == pair and tool.routes == (route,), name
        assert pair in MCP_ROUTES and pair in NAMED_EXCEPTIONS, name
        assert pair not in MCP_WRITE_ROUTES, name
        assert tool.required_scope == PROJECTS_READ, name
        assert dict(tool.annotations) == READ_HINTS, name
        assert dict(tool.params) == params, name
        assert not tool.edge_inputs and not tool.prior_writes and not tool.alt_writes
        assert not (tool.runs or tool.door or tool.playbook or tool.resources
                    or tool.checks or tool.images or tool.marks or tool.switch), name


def test_sw114_report_subagent_is_the_one_write_of_the_children_route():
    """WS-MCP SW-114 (``agent_coordination.md`` §3.12.7 rule 11). The tool
    writes the POST of the children of a run, and no other route. It needs
    ``projects:write``, it has the hints of a write, and it shows only while
    the runs flag is on. The pair is class X in the chat manifest, so it is a
    named entry of :data:`CLASS_X_WRITES`. The GET of the children stays off
    the edge. Mutation: drop the pair from ``MCP_WRITE_ROUTES``, and this
    test and rule 4 fail."""
    from acb_auth.agent_oauth import PROJECTS_WRITE
    from agent_edge.tools import TOOLS, WRITE_ANNOTATIONS

    tool = TOOLS["report_subagent"]
    pair = ("POST", "/projects/agent-runs/{run_id}/children")
    assert (tool.method, tool.route) == pair and tool.routes == ()
    assert pair in MCP_WRITE_ROUTES and pair in CLASS_X_WRITES
    assert ("GET", pair[1]) not in MCP_ROUTES
    assert tool.required_scope == PROJECTS_WRITE
    assert dict(tool.annotations) == dict(WRITE_ANNOTATIONS)
    assert tool.runs is True and not tool.edge_inputs and not tool.prior_writes
    assert not tool.alt_writes
    assert dict(tool.params) == {"run_id": "run_id", "agent_id": "agent_id",
                                 "agent_type": "agent_label", "event": "event",
                                 "model": "model"}
    classes = {(r.method, r.path): r.cls for r in m.MANIFEST}
    assert classes[pair] == "X" and classes[("GET", pair[1])] == "X"
    reached = _reached(TOOLS)
    assert ("GET", pair[1]) not in reached
    # SW-114c: run_id is optional. With none, the edge sends the path word
    # `session`, and the pair's path shape takes only an id or that word.
    from acb_auth.agent_oauth import CHILD_RUN_PATH_PATTERN, path_shapes

    assert "run_id" not in tool.input_schema["required"]
    assert dict(path_shapes(*pair)) == {"run_id": CHILD_RUN_PATH_PATTERN}


def test_sw116_report_job_is_the_one_write_of_the_jobs_route():
    """WS-MCP SW-116 (``agent_coordination.md`` §3.12.11). The tool writes
    the POST of the jobs of a run, and no other route. It needs
    ``projects:write``, it has the hints of a write, and it shows only while
    the runs flag is on. The pair is class X in the chat manifest, so it is a
    named entry of :data:`CLASS_X_WRITES`. No GET of the jobs exists.
    Mutation: drop the pair from ``MCP_WRITE_ROUTES``, and this test and
    rule 4 fail."""
    from acb_auth.agent_oauth import PROJECTS_WRITE
    from agent_edge.tools import TOOLS, WRITE_ANNOTATIONS

    tool = TOOLS["report_job"]
    pair = ("POST", "/projects/agent-runs/{run_id}/jobs")
    assert (tool.method, tool.route) == pair and tool.routes == ()
    assert pair in MCP_WRITE_ROUTES and pair in CLASS_X_WRITES
    assert ("GET", pair[1]) not in MCP_ROUTES
    assert tool.required_scope == PROJECTS_WRITE
    assert dict(tool.annotations) == dict(WRITE_ANNOTATIONS)
    assert tool.runs is True and not tool.edge_inputs and not tool.prior_writes
    assert not tool.alt_writes
    assert dict(tool.params) == {"run_id": "run_id", "job_id": "job_id", "kind": "kind",
                                 "name": "name", "state": "state", "link": "link",
                                 "verdict": "verdict", "round": "round", "pr": "pr",
                                 # FLEET-9: the switch record.
                                 "box": "box", "from_account": "from_account",
                                 "to_account": "to_account", "test": "test"}
    classes = {(r.method, r.path): r.cls for r in m.MANIFEST}
    assert classes[pair] == "X"
    assert ("GET", pair[1]) not in classes


def test_sw108b_dispatch_task_is_the_one_write_of_the_dispatches_route():
    """WS-MCP SW-108b-1 (``agent_coordination.md`` §3.12.10). The tool writes
    the POST of the dispatch record of a run, and no other route. It needs
    ``projects:write``, it has the hints of a write, and it shows only while
    the runs flag is on. The pair is class X in the chat manifest, so it is a
    named entry of :data:`CLASS_X_WRITES`. No GET of the dispatch records
    exists. Mutation: drop the pair from ``MCP_WRITE_ROUTES``, and this test
    and rule 4 fail."""
    from acb_auth.agent_oauth import PROJECTS_WRITE
    from agent_edge.tools import TOOLS, WRITE_ANNOTATIONS

    tool = TOOLS["dispatch_task"]
    pair = ("POST", "/projects/agent-runs/{run_id}/dispatches")
    assert (tool.method, tool.route) == pair and tool.routes == ()
    assert pair in MCP_WRITE_ROUTES and pair in CLASS_X_WRITES
    assert ("GET", pair[1]) not in MCP_ROUTES
    assert tool.required_scope == PROJECTS_WRITE
    assert dict(tool.annotations) == dict(WRITE_ANNOTATIONS)
    assert tool.runs is True and not tool.edge_inputs and not tool.prior_writes
    assert not tool.alt_writes
    assert dict(tool.params) == {"run_id": "run_id", "task_id": "task_id",
                                 "agent_label": "agent_label"}
    classes = {(r.method, r.path): r.cls for r in m.MANIFEST}
    assert classes[pair] == "X"
    assert ("GET", pair[1]) not in classes


def test_rule_4_each_input_maps_to_a_parameter_of_its_route():
    params = _route_parameters()
    wrong: list[str] = []
    for tool in _shapes():
        inputs = set(tool.input_schema.get("properties", {}))
        edge = set(tool.edge_inputs)
        if set(tool.params) & edge:
            wrong.append(f"{tool.name}: {sorted(set(tool.params) & edge)} is both a "
                         f"route parameter and an edge input")
        if set(tool.params) | edge != inputs:
            wrong.append(f"{tool.name}: inputs {sorted(inputs)} but params "
                         f"{sorted(tool.params)} and edge inputs {sorted(edge)}")
        served = params.get((tool.method, tool.route))
        if served is None:
            wrong.append(f"{tool.name}: {tool.method} {tool.route} is not a gateway route")
            continue
        # EA-12b: an input may fill a parameter of a write that the tool sends
        # before its own (``prior_writes``). Only ``ask_on_task`` has one.
        served = set(served)
        for prior in tool.prior_writes:
            more = params.get((tool.method, prior))
            if more is None:
                wrong.append(f"{tool.name}: {tool.method} {prior} is not a gateway route")
                continue
            served |= more
        # MCP-G2: an input may fill a parameter of a write that the tool sends
        # IN PLACE of its own (``alt_writes``). Only ``update_task`` has one.
        for pair in tool.alt_writes:
            more = params.get(pair)
            if more is None:
                wrong.append(f"{tool.name}: {pair[0]} {pair[1]} is not a gateway route")
                continue
            served |= more
        # IMG-3: an input may fill a path parameter of another GET that the
        # tool reads (``param_routes``). Only ``get_attachment`` has one.
        for route in tool.param_routes:
            more = params.get(("GET", route))
            if more is None or route not in tool.routes:
                wrong.append(f"{tool.name}: GET {route} is not a route it reads")
                continue
            served |= more
        for name, parameter in sorted(tool.params.items()):
            if parameter not in served:
                wrong.append(f"{tool.name}: {name} maps to {parameter!r}, which "
                             f"{tool.method} {tool.route} does not take")
    assert not wrong, "\n  ".join(["A tool input breaks §9.5 rule 4:", *wrong])


def test_rule_4_reads_the_body_fields_of_a_write():
    """EA-6a. Rule 4 sees the body model of each write route, so a write
    input that names no field of the body fails it."""
    params = _route_parameters()
    assert "status_id" in params[("PATCH", "/projects/tasks/{task_id}")]
    assert "If-Match" in params[("PATCH", "/projects/tasks/{task_id}")]
    assert {"url", "title"} <= params[("POST", "/projects/tasks/{task_id}/refs")]
    assert "no_such_field" not in params[("PATCH", "/projects/tasks/{task_id}")]
    # EA-6d: the create body and the fields of `update_task`.
    assert {"project_id", "title", "parent_task_id", "status_id", "tags",
            "due_at"} <= params[("POST", "/projects/tasks")]
    assert {"title", "description", "tags", "due_at", "custom_fields"} <= (
        params[("PATCH", "/projects/tasks/{task_id}")])
    assert "idempotency_key" not in params[("POST", "/projects/tasks")]


def test_rule_4_the_edge_inputs_are_exactly_the_named_exceptions():
    """An edge input is a hole in rule 4, so the spec names each one."""
    declared = {(tool.name, name) for tool in _shapes() for name in tool.edge_inputs}
    assert declared == NAMED_EDGE_INPUTS, (
        "The edge inputs of the tool records differ from the named exceptions of"
        f" spec §9.5 rule 4. Extra: {sorted(declared - NAMED_EDGE_INPUTS)}."
        f" Missing: {sorted(NAMED_EDGE_INPUTS - declared)}.")


def test_rule_4_each_route_a_tool_reads_is_in_the_allowlist():
    for tool in _tools():
        pairs = [(tool.method, tool.route), *(("GET", r) for r in tool.routes)]
        missing = sorted(p for p in pairs if p not in MCP_ROUTES)
        assert not missing, f"{tool.name} reaches pairs outside MCP_ROUTES: {missing}"
        if tool.method != "GET":
            assert (tool.method, tool.route) in MCP_WRITE_ROUTES, tool.name
        for prior in tool.prior_writes:
            assert (tool.method, prior) in MCP_WRITE_ROUTES, (tool.name, prior)
        for pair in tool.alt_writes:
            assert pair in MCP_WRITE_ROUTES, (tool.name, pair)
        if tool.method == "GET":
            assert not tool.prior_writes, f"{tool.name} is a read and sends a write"


def test_rule_4_only_ask_on_task_sends_a_prior_write():
    """EA-12b. A prior write widens rule 4 for its tool, so the spec names
    each one (§12.1): ``ask_on_task`` starts the run, then writes the
    question. MCP-G1: ``move_tasks`` runs the preview again before its move
    (§9.2)."""
    declared = {(tool.name, prior) for tool in _tools() for prior in tool.prior_writes}
    assert declared == {("ask_on_task", "/projects/tasks/{task_id}/agent-runs"),
                        ("move_tasks", "/projects/tasks/move/preview")}


def test_rule_4_only_update_task_sends_a_write_in_place_of_its_own():
    """MCP-G2. A write in place of the tool's own widens rule 4 for that
    tool, so the spec names each one (§9.2): ``update_task`` sends the task
    move for ``parent_task_id``, because the PATCH refuses that field. SP-8a:
    it sends the PUT of the epic contract for ``epic_contract``. MCP-G20:
    ``update_tasks`` sends the same writes for an item, the move and the PUT
    of a contract. MCP-G28b removes them: ``update_tasks`` sends one batch
    write, and the edge refuses a parent or a contract in an item. Mutation:
    give ``set_assignees`` an alt write, and this test fails."""
    declared = {(tool.name, pair) for tool in _tools() for pair in tool.alt_writes}
    assert declared == {("update_task", ("POST", "/projects/tasks/{task_id}/move")),
                        ("update_task", ("PUT", "/projects/tasks/{task_id}/epic-contract")),
                        # STU-ONE-5: the edge picks the route from the inputs.
                        ("studio_check", ("POST", "/studio/folder/check")),
                        ("studio_push", ("POST", "/studio/packages/tree"))}
    params = _route_parameters()
    assert {"parent_task_id", "If-Match"} <= params[("POST", "/projects/tasks/{task_id}/move")]
    assert {"epic_contract", "If-Match"} <= (
        params[("PUT", "/projects/tasks/{task_id}/epic-contract")])
    assert "If-Match" in params[("PUT", "/projects/tasks/{task_id}/assignees")]


def test_rule_4_each_item_of_update_tasks_is_an_update_task_input():
    """MCP-G20, MCP-G28b (§9.2). Its one input ``updates`` is a list of
    items. Each item holds the task, its version and the seven plain fields,
    each the same rule as in the input of ``update_task``. It writes through the batch route only, and
    each field that an item sends is one of the seven plain fields, each a
    field of the PATCH of ``update_task``. Mutation: add a key to the item
    schema, give the tool another route, or add a field to
    ``BATCH_FIELDS``, and this test fails."""
    from agent_edge.tools import BATCH_FIELDS, BATCH_ROUTE, TOOLS

    bulk, one = TOOLS["update_tasks"], TOOLS["update_task"]
    item = bulk.input_schema["properties"]["updates"]["items"]
    assert set(item["properties"]) == {"task_id", "expected_version", *BATCH_FIELDS}
    assert all(rule is one.input_schema["properties"][name]
               for name, rule in item["properties"].items())
    # Decisions 2 and 6: another key fails its own item in the tool.
    assert item["additionalProperties"] is True
    assert set(bulk.input_schema["properties"]) == {"updates"}
    assert (bulk.method, bulk.route) == ("POST", BATCH_ROUTE)
    assert bulk.alt_writes == () and bulk.prior_writes == () and bulk.params == {}
    assert bulk.required_scope == one.required_scope
    assert set(BATCH_FIELDS) <= set(one.input_schema["properties"])
    assert set(BATCH_FIELDS) <= _route_parameters()[("PATCH", "/projects/tasks/{task_id}")]


def test_the_sequence_name_rule_is_one_rule():
    """SW-27b. The edge checks the reserve path with
    ``agent_oauth.SEQUENCE_NAME_PATTERN``. The route checks it with
    ``NAME_RE``, and the CHECK of migration 477 holds it too. If the edge
    rule were wider, a bad name would reach the route and answer 422; if it
    were narrower, the edge would refuse a name that the route takes."""
    from acb_auth.agent_oauth import SEQUENCE_NAME_PATTERN
    from gateway.routes.projects.sequences import NAME_RE

    assert NAME_RE.pattern == SEQUENCE_NAME_PATTERN


def test_the_sequence_route_texts_have_one_copy():
    """SW-27c1. The gateway sends the shared details of ``agent_oauth``, so
    the edge's map by detail matches them."""
    from acb_auth import agent_oauth
    from gateway.routes.projects import sequences

    assert sequences.RUN_NOT_YOURS is agent_oauth.SEQUENCE_RUN_NOT_YOURS
    assert sequences.NOT_YOUR_RUN is agent_oauth.SEQUENCE_NOT_YOUR_RUN


@pytest.mark.parametrize("detail,expected", [
    ("agent_writes_disabled", "other"),
    ("This number is not a number of your run.", "not_yours"),
    ("Feature not enabled", "other"),
])
def test_mark_number_maps_a_403_by_its_detail(monkeypatch, detail, expected):
    """Review P2. The tool's own mapping: a 403 of another cause keeps its
    own text. Before the fix, every 403 read as "not your run". Mutation:
    map ``texts={403: ...}`` again, and the "other" cases turn red."""
    import asyncio

    from acb_auth import agent_oauth
    from agent_edge import tools as edge_tools
    from agent_edge.gateway_client import Answer

    if detail == "agent_writes_disabled":
        detail = agent_oauth.WRITES_DISABLED_CODE
    answer = Answer(status=403, body={"detail": detail})

    async def fake_write(ctx, method, template, not_found, **kw):
        keep = {k: v for k, v in kw.items()
                if k in ("texts", "details", "coded", "prefixes", "coded_statuses")}
        return edge_tools._written(answer, not_found, **keep)

    monkeypatch.setattr(edge_tools, "_write", fake_write)
    with pytest.raises(edge_tools.ToolError) as exc:
        asyncio.run(edge_tools._mark_number(None, {
            "reservation_id": "00000000-0000-4000-8000-000000000001", "state": "used"}))
    if expected == "not_yours":
        assert str(exc.value) == edge_tools.TEXT_MARK_NOT_YOURS
    else:
        assert str(exc.value) != edge_tools.TEXT_MARK_NOT_YOURS


def test_each_tool_that_names_an_epic_says_that_a_member_reads_milestone() -> None:
    """WS-39 EM-5. The names of the wire stay. Mutation: drop
    ``EPIC_IS_MILESTONE`` from one description, and that tool is named here."""
    import json
    import re

    from agent_edge import tools as edge_tools

    named = {
        t.name: t.description for t in edge_tools.TOOLS.values()
        if re.search(r"\bepics?\b", t.description + json.dumps(t.input_schema, default=str), re.I)
    }
    assert {"get_task", "get_plan", "create_task", "update_task"} <= set(named)
    missing = sorted(n for n, text in named.items() if edge_tools.EPIC_IS_MILESTONE not in text)
    assert not missing, f"these tools name an epic and not the word of the member: {missing}"
