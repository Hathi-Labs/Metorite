"""Task 6270 — each writer of ``pm_tasks`` says how it sets ``source``.

Spec: ``project-docs/specs/launch_surface.md`` §12 (ORG-USAGE). The usage
report (``routes/admin/usage.py``, ``TASKS_SQL`` and ``LAST_ACTIVE_SQL``)
counts a task as an act by hand only when ``pm_tasks.source = 'manual'``. The
column default is ``manual``. So a writer that no person drives must stamp
another source, or the report credits the member with the work of a machine.

This hermetic fence reads ``apps/`` with ``ast``. It finds each call that
makes a ``pm_tasks`` row: ``insert_row(<db>, "pm_tasks", ...)`` and each call
of the funnels above it (:data:`FUNNELS`). It holds the set of call sites
equal to :data:`WRITERS`. Each row says how that site sets ``source``, and
names a text that must stand in the function that decides it. A new site
fails :func:`test_every_writer_of_pm_tasks_is_listed` until a row says how it
sets ``source``.

The rest are unit tests of the one stamp, ``core.acting_task_source``, and
of ``tasks.check_task_values``, which calls it.

**Mutation (R7), run on 2026-12-21.** M1 removed the line of
``check_task_values`` that calls ``acting_task_source`` (task 6270). These
went red: ``test_check_task_values_stamps_agent_for_a_dispatched_run``,
``test_check_task_values_stamps_agent_for_a_sandbox_call``, the needle row
``routes/projects/tasks.py`` of
``test_each_writer_holds_the_text_that_sets_its_source``, and the R8 test
``test_n_a_task_of_a_dispatched_run_or_a_sandbox_call_is_not_counted`` of
``test_org_usage_r8.py``.
"""

from __future__ import annotations

import ast
import dataclasses
import pathlib

import pytest

pytest.importorskip("gateway.routes.projects", reason="gateway not installed")

APPS = pathlib.Path(__file__).resolve().parents[2] / "apps"
G = "services/gateway/gateway"

#: The calls that make a ``pm_tasks`` row, by the name of the callee. Each one
#: ends in ``insert_row(db, "pm_tasks", ...)``.
FUNNELS: frozenset[str] = frozenset({
    "create_task_in", "capture_task_in", "create_personal_task", "_new_task",
    "insert_capture", "plan_apply", "_create_task_from_action",
})

#: How each source is set.
STAMP = "stamp"  # core.acting_task_source of the request user
FIXED = "fixed"  # a literal non-manual source, or a value of the caller
HAND = "hand"  # a member's own click: `manual` is the truth
PASS = "pass"  # a funnel: it writes the source that its caller gives
COPY = "copy"  # a recurring copy: `recurrence_copy` marks it (task 6272)

#: ``(path under apps/, enclosing function, callee)`` → ``(calls, how,
#: (path, function, needle))``. The needle is a text that must stand in that
#: function, so a row cannot outlive the code that it describes.
WRITERS: dict[tuple[str, str, str], tuple[int, str, tuple[str, str, str]]] = {
    # ── The rows themselves ────────────────────────────────────────────────
    (f"{G}/routes/projects/tasks.py", "create_task_in", "insert_row"):
        (1, PASS, (f"{G}/routes/projects/tasks.py", "check_task_values",
                   "acting_task_source(")),
    (f"{G}/routes/projects/intake.py", "capture_task_in", "insert_row"):
        (1, PASS, (f"{G}/routes/projects/intake.py", "capture_task_in",
                   'task_source = "automation"')),
    (f"{G}/routes/projects/personal.py", "create_personal_task", "insert_row"):
        (1, PASS, (f"{G}/routes/projects/personal.py", "create_personal_task",
                   "**values")),
    (f"{G}/routes/projects/import_writer.py", "_write_tasks", "insert_row"):
        (1, FIXED, (f"{G}/routes/projects/import_writer.py", "_write_tasks",
                    '"source": "import"')),
    (f"{G}/routes/projects/recurrence.py", "spawn_successor", "insert_row"):
        (1, COPY, (f"{G}/routes/projects/recurrence.py", "spawn_successor",
                   'values["recurrence_copy"] = True')),
    # ── create_task_in: check_task_values stamps the source ───────────────
    (f"{G}/routes/projects/tasks.py", "create_task", "create_task_in"):
        (1, STAMP, (f"{G}/routes/projects/tasks.py", "create_task", "check_task_values(")),
    (f"{G}/routes/projects/templates.py", "_apply_tasks", "create_task_in"):
        (1, STAMP, (f"{G}/routes/projects/templates.py", "_apply_tasks",
                    "check_task_values(")),
    (f"{G}/routes/projects/plan_apply.py", "_Writer.make", "create_task_in"):
        (1, STAMP, (f"{G}/routes/projects/plan_apply.py", "_Writer.make",
                    "check_task_values(")),
    (f"{G}/failures/sync.py", "_create", "create_task_in"):
        (1, FIXED, (f"{G}/failures/sync.py", "_create", '"source": "automation"')),
    # ── capture_task_in: the route stamps, a server source is automation ──
    (f"{G}/routes/projects/intake.py", "capture_intake", "capture_task_in"):
        (1, STAMP, (f"{G}/routes/projects/intake.py", "capture_intake",
                    "acting_task_source(")),
    (f"{G}/github_issues.py", "_create", "capture_task_in"):
        (1, FIXED, (f"{G}/github_issues.py", "_create", "source=SOURCE")),
    (f"{G}/mail_health.py", "file_findings", "capture_task_in"):
        (1, FIXED, (f"{G}/mail_health.py", "file_findings", "source=SOURCE")),
    (f"{G}/routes/whatsapp/org_handover.py", "_open_handover", "capture_task_in"):
        (1, FIXED, (f"{G}/routes/whatsapp/org_handover.py", "_open_handover",
                    "source=SOURCE")),
    # ── create_personal_task ───────────────────────────────────────────────
    (f"{G}/routes/projects/personal.py", "capture", "create_personal_task"):
        (1, STAMP, (f"{G}/routes/projects/personal.py", "capture", "acting_task_source(")),
    (f"{G}/routes/projects/personal.py", "capture_batch", "create_personal_task"):
        (1, STAMP, (f"{G}/routes/projects/personal.py", "capture_batch",
                    "acting_task_source(")),
    (f"{G}/routes/projects/personal.py", "_add_subtasks", "create_personal_task"):
        (1, PASS, (f"{G}/routes/projects/personal.py", "_add_subtasks", '"source": source')),
    (f"{G}/routes/projects/reminders.py", "promote_reminder", "create_personal_task"):
        (1, STAMP, (f"{G}/routes/projects/reminders.py", "promote_reminder",
                    "acting_task_source(")),
    (f"{G}/routes/team_chats/my_day.py", "_make", "create_personal_task"):
        (1, STAMP, (f"{G}/routes/team_chats/my_day.py", "_make", "acting_task_source(")),
    (f"{G}/routes/projects/item_lens.py", "_PmLens._new_task", "create_personal_task"):
        (1, PASS, (f"{G}/routes/projects/item_lens.py", "_PmLens._new_task", "values")),
    (f"{G}/routes/workflows/park.py", "park_with_decision", "create_personal_task"):
        (1, FIXED, (f"{G}/routes/workflows/park.py", "park_with_decision",
                    '"source": "automation"')),
    (f"{G}/routes/workflows/park.py", "file_owner_report", "create_personal_task"):
        (1, FIXED, (f"{G}/routes/workflows/park.py", "file_owner_report",
                    '"source": "automation"')),
    (f"{G}/routes/workflows/human_step.py", "open_step", "create_personal_task"):
        (1, FIXED, (f"{G}/routes/workflows/human_step.py", "task_values",
                    '"source": "automation"')),
    (f"{G}/team_channels/acts.py", "park_act", "create_personal_task"):
        (1, FIXED, (f"{G}/team_channels/acts.py", "park_act", '"source": "automation"')),
    # The asker approved the act in the channel: a hand act.
    (f"{G}/team_channels/settle.py", "_make_task", "create_personal_task"):
        (1, HAND, (f"{G}/team_channels/settle.py", "_make_task", '"source": "manual"')),
    # ── item_lens: the capture seam of My Tasks ────────────────────────────
    # Each caller states `task_source`. An email capture says `email`.
    (f"{G}/routes/projects/item_lens.py", "_PmLens.insert_capture", "_new_task"):
        (2, PASS, (f"{G}/routes/projects/item_lens.py", "_PmLens.insert_capture",
                   'fields.get("task_source")')),
    (f"{G}/routes/projects/item_lens.py", "_PmLens.plan_apply", "_new_task"):
        (2, PASS, (f"{G}/routes/projects/item_lens.py", "_PmLens.plan_apply",
                   '"source": source')),
    (f"{G}/routes/tasks/planning.py", "apply_plan", "plan_apply"):
        (1, STAMP, (f"{G}/routes/tasks/planning.py", "apply_plan", "acting_task_source(")),
    # A member's click on an email: `email`, by the origin kind.
    (f"{G}/routes/tasks/capture_email.py", "capture_from_email", "insert_capture"):
        (1, FIXED, (f"{G}/routes/projects/item_lens.py", "_PmLens.insert_capture",
                    '"email" if kind == "email"')),
    (f"{G}/routes/tasks/capture_email.py", "_route_and_persist", "insert_capture"):
        (1, FIXED, (f"{G}/routes/projects/item_lens.py", "_PmLens.insert_capture",
                    '"email" if kind == "email"')),
    # A meeting's action item: its callers state the source. See
    # test_every_notes_dispatch_states_its_task_source.
    (f"{G}/routes/notes/actions.py", "_create_task_from_action", "insert_capture"):
        (1, PASS, (f"{G}/routes/notes/actions.py", "_create_task_from_action",
                   '"task_source": source')),
    (f"{G}/routes/notes/actions.py", "approve_action", "_create_task_from_action"):
        (1, STAMP, (f"{G}/routes/notes/actions.py", "approve_action",
                    "acting_task_source(")),
    (f"{G}/routes/notes/dispatch.py", "_dispatch", "_create_task_from_action"):
        (1, PASS, (f"{G}/routes/notes/dispatch.py", "_dispatch",
                   '"automation" if background else "manual"')),
    (f"{G}/routes/whatsapp/transport/capture.py", "capture_task", "insert_capture"):
        (1, STAMP, (f"{G}/routes/whatsapp/transport/capture.py", "capture_task",
                    "acting_task_source(")),
}


def _tree(path: pathlib.Path) -> ast.Module:
    return ast.parse(path.read_text(encoding="utf-8-sig"))


def _sources() -> list[pathlib.Path]:
    skip = {".venv", "tests", "node_modules"}
    return [p for p in APPS.rglob("*.py") if not skip & set(p.parts)]


def _writes(tree: ast.Module) -> list[tuple[str, str]]:
    """``(enclosing function, callee)`` of each ``pm_tasks`` write call."""
    found: list[tuple[str, str]] = []

    def walk(node: ast.AST, scope: str) -> None:
        for child in ast.iter_child_nodes(node):
            inner = scope
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                inner = f"{scope}.{child.name}" if scope else child.name
            if isinstance(child, ast.Call):
                fn = child.func
                name = fn.attr if isinstance(fn, ast.Attribute) else getattr(fn, "id", None)
                if (name == "insert_row" and len(child.args) >= 2
                        and isinstance(child.args[1], ast.Constant)
                        and child.args[1].value == "pm_tasks"):
                    found.append((scope, "insert_row"))
                elif name in FUNNELS:
                    found.append((scope, name))
            walk(child, inner)

    walk(tree, "")
    return found


def _scan() -> dict[tuple[str, str, str], int]:
    counts: dict[tuple[str, str, str], int] = {}
    for path in _sources():
        text = path.read_text(encoding="utf-8-sig")
        if "pm_tasks" not in text and not any(f in text for f in FUNNELS):
            continue
        rel = path.relative_to(APPS).as_posix()
        for scope, callee in _writes(_tree(path)):
            key = (rel, scope, callee)
            counts[key] = counts.get(key, 0) + 1
    return counts


def _function_text(rel: str, qualname: str) -> str:
    path = APPS / rel
    source = path.read_text(encoding="utf-8-sig")
    node: ast.AST = _tree(path)
    for part in qualname.split("."):
        node = next(
            n for n in ast.iter_child_nodes(node)
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
            and n.name == part
        )
    return ast.get_source_segment(source, node) or ""


def test_the_scan_sees_the_tree() -> None:
    assert len(_sources()) > 100


def test_every_writer_of_pm_tasks_is_listed() -> None:
    """A new writer must say how it sets ``source``. Add a row to WRITERS."""
    found = _scan()
    listed = {key: row[0] for key, row in WRITERS.items()}
    assert found == listed, (
        f"new or changed writers: {sorted(set(found.items()) - set(listed.items()))}; "
        f"listed but gone: {sorted(set(listed.items()) - set(found.items()))}"
    )


@pytest.mark.parametrize("key", sorted(WRITERS), ids=lambda k: f"{k[0]}:{k[1]}")
def test_each_writer_holds_the_text_that_sets_its_source(key) -> None:
    _calls, how, (rel, qualname, needle) = WRITERS[key]
    assert how in {STAMP, FIXED, HAND, PASS, COPY}
    assert needle in _function_text(rel, qualname), (key, how, needle)


def test_each_server_capture_source_stamps_automation() -> None:
    """The three server sources of ``capture_task_in`` are not CHECK words.
    ``capture_task_in`` stamps ``automation`` for each of them."""
    from gateway import github_issues, mail_health
    from gateway.routes.projects.core import TASK_SOURCES
    from gateway.routes.projects.intake import SERVER_INTAKE_SOURCES
    from gateway.routes.whatsapp import org_handover

    for module in (github_issues, mail_health, org_handover):
        assert module.SOURCE in SERVER_INTAKE_SOURCES
        assert module.SOURCE not in TASK_SOURCES


# ── The stamp ───────────────────────────────────────────────────────────────


def _user(**over):
    from acb_auth import UserContext, UserRole

    user = UserContext(email="me@source.test", role=UserRole.EMPLOYEE,
                       organization_id="00000000-0000-0000-0000-000000000001")
    return dataclasses.replace(user, **over)


def _agent():
    from acb_auth import AgentScope

    return AgentScope(connection_id="conn-1")


def _sandbox():
    from acb_auth import SandboxScope

    return SandboxScope(run_id="run-1", thread_id="thread-1", phase="run")


def _checked(user, **body) -> dict:
    from gateway.routes.projects.tasks import check_task_values

    values = {"title": "A task", "project_id": "00000000-0000-0000-0000-0000000000aa", **body}
    check_task_values(user, values, narrow=False)
    return values


def test_acting_task_source_by_who_acts() -> None:
    from gateway.routes.projects.core import acting_task_source

    assert acting_task_source(_user(), "manual") == "manual"
    assert acting_task_source(_user(), None) is None
    assert acting_task_source(_user(agent=_agent()), "manual") == "mcp"
    assert acting_task_source(_user(run_agent="projects-assistant"), "manual") == "agent"
    assert acting_task_source(_user(run_agent="projects-assistant"), None) == "agent"
    assert acting_task_source(_user(sandbox=_sandbox()), "manual") == "agent"
    # A run keeps a source that names where the task came from.
    assert acting_task_source(_user(run_agent="projects-assistant"), "email") == "email"
    assert acting_task_source(_user(sandbox=_sandbox()), "automation") == "automation"


def test_check_task_values_keeps_manual_for_a_human() -> None:
    assert "source" not in _checked(_user())
    assert _checked(_user(), source="manual")["source"] == "manual"


def test_check_task_values_stamps_mcp_for_a_signed_agent() -> None:
    assert _checked(_user(agent=_agent()))["source"] == "mcp"


def test_check_task_values_stamps_agent_for_a_dispatched_run() -> None:
    assert _checked(_user(run_agent="projects-assistant"))["source"] == "agent"
    assert _checked(_user(run_agent="projects-assistant"), source="manual")["source"] == "agent"


def test_check_task_values_stamps_agent_for_a_sandbox_call() -> None:
    assert _checked(_user(sandbox=_sandbox()))["source"] == "agent"


def test_check_task_values_keeps_a_named_source_of_a_dispatched_run() -> None:
    assert _checked(_user(run_agent="projects-assistant"), source="email")["source"] == "email"


#: Each call of ``notes/dispatch._dispatch`` and the source it states.
NOTES_DISPATCHES: dict[tuple[str, str], str] = {
    (f"{G}/routes/notes/actions.py", "approve_all"): "acting_task_source(",
    (f"{G}/routes/notes/dispatch.py", "dispatch_action"): "acting_task_source(",
    (f"{G}/routes/notes/dispatch.py", "auto_dispatch"): "'automation'",
}


def test_every_notes_dispatch_states_its_task_source() -> None:
    """``_dispatch`` falls back to ``manual`` for a run that is not in the
    background. So each caller must state ``task_source``: a member route the
    stamp of its user, and ``auto_dispatch`` ``automation``."""
    found: dict[tuple[str, str], ast.Call] = {}
    for rel in (f"{G}/routes/notes/actions.py", f"{G}/routes/notes/dispatch.py"):
        tree = _tree(APPS / rel)
        for fn in ast.walk(tree):
            if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            for call in ast.walk(fn):
                if not isinstance(call, ast.Call):
                    continue
                f = call.func
                name = f.attr if isinstance(f, ast.Attribute) else getattr(f, "id", None)
                if name == "_dispatch":
                    found[(rel, fn.name)] = call
    assert set(found) == set(NOTES_DISPATCHES)
    for key, needle in NOTES_DISPATCHES.items():
        kw = {k.arg: k.value for k in found[key].keywords}
        assert "task_source" in kw, key
        assert needle in ast.unparse(kw["task_source"]), (key, ast.unparse(kw["task_source"]))
