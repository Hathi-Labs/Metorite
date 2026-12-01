"""The routes a dispatched agent run may reach (H-444 gap 4, task 4692).

Spec: ``project-docs/specs/project_management_app.md`` §6.4, gap 4. The
owner's rule (answer 88bdf55e, §9.12.10): a dispatched run reads only the
assigned task and the project tree of that task.

``acb_auth.require_authenticated`` is the ONE gate. The gateway app attaches
it to every route (``main.py``). When the request is a call of a dispatched
run (``UserContext.run_agent``, set only by branch 1a of
``get_current_user``), the gate lets it through only to a route on this
list. Every other route answers 404. So a route that nobody narrowed for a
run is closed by default, and a new route stays closed until somebody
narrows it, tests it and adds it here.

Each key is ``(METHOD, full route template)``. Each value names the R8 test
in ``tests/unit/test_projects_agent_dispatch_reach_r8.py`` (or the gap 5
suite ``test_projects_agent_dispatch_actor_r8.py``) that shows the route is
narrowed to the run's reach. The fence
``tests/unit/test_run_gate_covers_every_route.py`` fails when a key names
no route of the app, or a test that does not exist.
"""

from __future__ import annotations

#: The allowlist. A read here goes through ``Visibility`` (``core.run_scope``
#: narrows it) or ANDs ``core.run_reach``. A write here reads its task through
#: ``load_visible_task``, so it reaches no task out of the run's reach, and
#: gap 5 attributes it to the agent.
RUN_ALLOWED_ROUTES: dict[tuple[str, str], str] = {
    # The run's own task, and the reads of its tree.
    ("GET", "/projects/tasks"): "test_a_run_reads_its_task_and_the_rest_of_its_tree",
    ("GET", "/projects/tasks/{task_id}"): "test_a_run_cannot_read_a_task_in_another_tree",
    ("GET", "/projects/tasks/{task_id}/timeline"): "test_the_timeline_of_a_run_holds_only_its_reach",
    ("GET", "/projects/nodes"): "test_the_nodes_of_a_run_hold_only_its_tree",
    ("GET", "/projects/nodes/{project_id}"): "test_the_nodes_of_a_run_hold_only_its_tree",
    # The personal lens, through `core.run_reach`.
    ("GET", "/projects/my/inbox"): "test_the_my_tasks_lens_of_a_run_is_narrowed_the_same_way",
    ("GET", "/projects/my/tasks/{task_id}"): "test_the_my_tasks_lens_of_a_run_is_narrowed_the_same_way",
    ("GET", "/projects/my/tasks/{task_id}/lanes"): "test_the_my_tasks_lens_of_a_run_is_narrowed_the_same_way",
    ("GET", "/projects/my/project"): "test_the_my_tasks_lens_of_a_run_is_narrowed_the_same_way",
    ("GET", "/projects/my/areas"): "test_the_my_tasks_lens_of_a_run_is_narrowed_the_same_way",
    ("GET", "/projects/assigned-to-me"): "test_assigned_to_me_of_a_run_holds_only_its_reach",
    ("GET", "/projects/my/led"): "test_my_led_of_a_run_holds_only_its_reach",
    ("GET", "/projects/my/contexts"): "test_my_contexts_of_a_run_count_only_its_reach",
    ("GET", "/projects/my/calendar"): "test_the_calendar_of_a_run_holds_no_entries",
    ("GET", "/projects/my/calendar/estimate-stats"): "test_the_planner_of_a_run_reads_only_its_reach",
    # The gap 5 writes. Each reads its task through the seam first.
    ("POST", "/projects/tasks/{task_id}/comments"): "test_a_run_writes_nothing_out_of_its_reach",
    ("PATCH", "/projects/comments/{activity_id}"): "test_a_run_writes_nothing_out_of_its_reach",
    ("DELETE", "/projects/comments/{activity_id}"): "test_a_run_writes_nothing_out_of_its_reach",
    ("PATCH", "/projects/tasks/{task_id}"): "test_a_run_writes_nothing_out_of_its_reach",
    ("POST", "/projects/tasks/{task_id}/refs"): "test_a_run_writes_nothing_out_of_its_reach",
}
