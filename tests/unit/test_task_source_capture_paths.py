"""Task 6270, fix round 1 — the plan apply and the WhatsApp capture stamp the run.

Spec: ``project-docs/specs/launch_surface.md`` §12 (ORG-USAGE). A dispatched
run of ``agent-task-manager`` posts to ``/tasks/plan/apply``, and a run of
``agent-whatsapp-assistant`` posts to ``/whatsapp/capture-task``. Both reach
the capture seam of My Tasks (``item_lens``). Before this round, both wrote
``source = 'manual'``, so the usage report counted the task of a machine as
the member's act by hand.

Hermetic. The routes run with a fake store, and the store runs with its
helpers patched, so each test reads the ``source`` that reaches the write.

**Mutations (R7), run on 2026-12-21.** Each one made its tests go red:

* M1. ``planning.apply_plan`` passes ``source="manual"``:
  ``test_apply_plan_of_a_run_or_a_sandbox_call_stamps_agent``.
* M2. ``capture.capture_task`` drops ``task_source``:
  ``test_a_whatsapp_capture_of_a_run_or_a_sandbox_call_stamps_agent``.
* M3. ``item_lens.insert_capture`` ignores ``task_source``:
  ``test_insert_capture_writes_the_source_it_gets``.
* M4. ``item_lens.plan_apply`` writes ``manual``:
  ``test_plan_apply_writes_the_source_it_gets``.
"""

from __future__ import annotations

import dataclasses
from contextlib import asynccontextmanager
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock

import pytest

pytest.importorskip("gateway.routes.projects", reason="gateway not installed")

ME = "me@source.test"


def _user(**over: Any) -> Any:
    from acb_auth import UserContext, UserRole

    return dataclasses.replace(UserContext(email=ME, role=UserRole.EMPLOYEE), **over)


def _sandbox() -> Any:
    from acb_auth import SandboxScope

    return SandboxScope(run_id="run-1", thread_id="thread-1", phase="run")


WHO = [
    ("member", {}, "manual"),
    ("run", {"run_agent": "agent-task-manager"}, "agent"),
    ("sandbox", {"sandbox": "SANDBOX"}, "agent"),
]


def _who(over: dict[str, Any]) -> Any:
    return _user(**{k: (_sandbox() if v == "SANDBOX" else v) for k, v in over.items()})


class _NoDb:
    """A session that the fake store never reads."""

    async def execute(self, *_a: Any, **_k: Any) -> Any:
        return SimpleNamespace(fetchone=lambda: None, scalar=lambda: None)


def _session(db: Any) -> Any:
    @asynccontextmanager
    async def _tenant_session(*_a: Any, **_k: Any):
        yield db

    return _tenant_session


# ── The routes pass the stamp ───────────────────────────────────────────────


@pytest.mark.parametrize(("name", "over", "want"), WHO, ids=[w[0] for w in WHO])
async def test_apply_plan_of_a_run_or_a_sandbox_call_stamps_agent(
    monkeypatch, name, over, want,
) -> None:
    from gateway.routes.tasks import planning

    seen: list[Any] = []

    class _Store:
        async def plan_apply(self, db, uid, plan, tasks, *, source):
            seen.append(source)
            return {"project_id": "p-1", "tasks_created": len(tasks), "subtasks_created": 0}

    monkeypatch.setattr(planning, "_tenant_session", _session(_NoDb()))
    monkeypatch.setattr(planning, "item_source", lambda: _Store())
    req = planning.ApplyRequest(plan=planning.ProjectPlan(
        name="Launch", phases=[planning.PlanPhase(
            name="One", tasks=[planning.PlanTask(title="Write the brief")])]))
    out = await planning.apply_plan(req, user=_who(over))
    assert out.tasks_created == 1
    assert seen == [want]


class _MsgDb:
    """The one read of ``capture_task``: the message of the member."""

    async def execute(self, *_a: Any, **_k: Any) -> Any:
        row = SimpleNamespace(
            id="m-1", chat_id="c-1", wa_message_id="wam-1", body_text="Call back",
            sender={"name": "Ravi"}, chat_name="Ravi", wa_chat_id="wac-1")
        return SimpleNamespace(fetchone=lambda: row)


@pytest.mark.parametrize(("name", "over", "want"), WHO, ids=[w[0] for w in WHO])
async def test_a_whatsapp_capture_of_a_run_or_a_sandbox_call_stamps_agent(
    monkeypatch, name, over, want,
) -> None:
    from gateway.routes.whatsapp.transport import capture

    seen: list[dict[str, Any]] = []

    class _Store:
        async def find_by_origin(self, *_a: Any, **_k: Any) -> None:
            return None

        async def insert_capture(self, db, uid, fields, origin):
            seen.append(dict(fields))
            return "task-1"

    monkeypatch.setattr(capture, "_tenant_session", _session(_MsgDb()))
    monkeypatch.setattr(capture, "item_source", lambda: _Store())
    out = await capture.capture_task(
        capture.CaptureTaskRequest(message_id="m-1"), user=_who(over))
    assert out.created is True
    assert [f["task_source"] for f in seen] == [want]


# ── The store writes the source it gets ─────────────────────────────────────


def _patch_lens(monkeypatch) -> list[dict[str, Any]]:
    from gateway.routes.projects import item_lens

    written: list[dict[str, Any]] = []

    async def create_personal_task(db, who, project_id, root_id, status_id, values,
                                   overlay=None, **_k):
        written.append(dict(values))
        return SimpleNamespace(id=f"t-{len(written)}")

    monkeypatch.setattr(item_lens, "create_personal_task", create_personal_task)
    monkeypatch.setattr(item_lens, "ensure_personal_project",
                        AsyncMock(return_value=SimpleNamespace(id="root-1")))
    monkeypatch.setattr(item_lens, "load_default_status",
                        AsyncMock(return_value=SimpleNamespace(id="lane-1")))
    monkeypatch.setattr(item_lens, "status_owner_id", AsyncMock(return_value="p-1"))
    monkeypatch.setattr(item_lens, "require_organization_of",
                        AsyncMock(return_value="00000000-0000-0000-0000-000000000001"))
    monkeypatch.setattr(item_lens, "insert_row",
                        AsyncMock(return_value=SimpleNamespace(id="p-1")))
    return written


@pytest.mark.parametrize(("kind", "stated", "want"), [
    ("whatsapp", "agent", "agent"),
    ("whatsapp", "manual", "manual"),
    ("whatsapp", None, "manual"),
    ("meeting", "automation", "automation"),
    ("meeting", "manual", "manual"),
    # An email capture names where it came from, for every caller.
    ("email", "agent", "email"),
])
async def test_insert_capture_writes_the_source_it_gets(
    monkeypatch, kind, stated, want,
) -> None:
    from gateway.routes.projects.item_lens import PM_ITEMS

    written = _patch_lens(monkeypatch)
    fields: dict[str, Any] = {"title": "A capture", "disposition": "INBOX",
                              "subtasks": ["a step"]}
    if stated is not None:
        fields["task_source"] = stated
    await PM_ITEMS.insert_capture(_NoDb(), ME, fields, {"kind": kind})
    assert [w["source"] for w in written] == [want, want]


async def test_plan_apply_writes_the_source_it_gets(monkeypatch) -> None:
    from gateway.routes.projects.item_lens import PM_ITEMS
    from gateway.routes.tasks import planning

    written = _patch_lens(monkeypatch)
    plan = planning.ProjectPlan(name="Launch")
    tasks = [planning.PlanTask(title="Write the brief", subtasks=["Draft"])]
    out = await PM_ITEMS.plan_apply(_NoDb(), ME, plan, tasks, source="agent")
    assert (out["tasks_created"], out["subtasks_created"]) == (1, 1)
    assert [w["source"] for w in written] == ["agent", "agent"]
