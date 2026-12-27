"""MCP task 1095 (R8) — the link, the tick line and the PATCH that stays out.

Spec: ``project-docs/specs/external_agent_access.md`` §19.10a.4, owner choice A
(2026-11-11): only the tick marks the email thread Done.

The calls go through the real ``/projects`` router as the non-privileged role
``acb_app_h3rls``, in one organization with two members. Row level security
does not hide the mailbox there. Only the owner check does (D-EM-4).

R7 fences named here:

* ``linked-email-owner-only``: ``GET /projects/tasks/{id}`` gives the owner
  ``{account_id, thread_id}`` and gives another member null.
* ``linked-email-patch-stays-out``: ``PATCH /projects/tasks/{id}`` to a done
  status leaves the thread NEEDS_REPLY and writes no thread line.
* ``linked-email-tick-line``: ``POST /projects/tasks/{id}/complete`` marks the
  thread DONE and writes one ``system`` line that names the client. Its
  ``meta`` holds ``kind`` and ``via`` only.
* ``linked-email-timeline-no-ids``: after the owner ticks, the timeline that
  another member reads holds no account id and no thread id.

Mutations. M1: ``email_link.linked_email_of`` skips the owner check, so
``test_the_owner_reads_the_link_and_another_member_reads_null`` goes red. M2:
``patch_task`` calls the Done hop for a move into done, so
``test_a_patch_to_done_leaves_the_thread_alone`` goes red. M3:
``complete_for_member`` writes no line, so
``test_the_tick_marks_the_thread_and_writes_one_line`` goes red. M4: the line
puts ``account_id`` or ``thread_id`` in ``meta``, so
``test_another_member_reads_no_mailbox_id_on_the_timeline`` goes red.

Run (real Postgres)::

    ~/lanes/r8run uv run pytest tests/unit/test_task_linked_email_r8.py -v -rs
"""
from __future__ import annotations

import json
import uuid
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from sqlalchemy import text

from tests.unit import _agent_board_r8 as board
from tests.unit.test_email_chat_context_owner import (
    _assert_non_priv,
    _purge,
    _seed_mailbox_of_a,
    _thread_status,
)
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

CLIENT = "chat:projects-assistant"
KIND = "email_thread_done"


def _link_task(admin: Any, task_id: str, account: str, thread: str) -> None:
    with admin.begin() as c:
        c.execute(text(
            "UPDATE pm_tasks SET origin = CAST(:o AS jsonb) WHERE id = CAST(:t AS uuid)"),
            {"t": task_id, "o": json.dumps({
                "kind": "email", "account_id": account, "thread_id": thread,
                "subject": "hello"})})


def _thread_lines(admin: Any, task_id: str) -> list:
    with admin.connect() as c:
        return list(c.execute(text(
            "SELECT type, body, meta, created_by FROM pm_activities "
            "WHERE task_id = CAST(:t AS uuid) AND meta->>'kind' = :k "
            "ORDER BY created_at"), {"t": task_id, "k": KIND}))


def _status_of(admin: Any, task_id: str) -> str:
    with admin.connect() as c:
        return str(c.execute(text(
            "SELECT status_id FROM pm_tasks WHERE id = CAST(:t AS uuid)"),
            {"t": task_id}).scalar_one())


async def _as(call: Any, user: Any, method: str, path: str, *,
              via: str = "", body: dict | None = None) -> Any:
    """One request as *user*, with an ``X-Actor-Via`` header when *via* is set."""
    key = str(id(user))
    call.users[key] = user
    headers = {"x-test-as": key}
    if via:
        headers["X-Actor-Via"] = via
    return await call.client.request(method, path, json=body, headers=headers)


@_DB_GATE
class TestTheLinkedEmail:

    @pytest.fixture()
    def world(self, promoted, app_engine, monkeypatch):  # noqa: F811
        _assert_non_priv(app_engine)
        p = promoted
        owner = f"a-{uuid.uuid4().hex[:8]}@em-1095.test"
        other = f"b-{uuid.uuid4().hex[:8]}@em-1095.test"
        board.member(p, p.org_b, other)
        acc, _, thread = _seed_mailbox_of_a(p.admin_engine, org=p.org_b, owner=owner)
        proj = board.project(p, p.org_b, owner)
        tid = board.task(p, p.org_b, owner, proj)
        _link_task(p.admin_engine, tid, acc, thread)
        reconciles: list = []

        async def _labels(account_id, thread_id, written_at):
            reconciles.append((account_id, thread_id, written_at))

        from gateway.routes.email import automation
        monkeypatch.setattr(automation, "settle_closed_task", _labels)
        yield {"p": p, "owner": board._principal(owner, p.org_b),
               "other": board._principal(other, p.org_b), "owner_email": owner,
               "acc": acc, "thread": thread, "tid": tid, "proj": proj,
               "reconciles": reconciles}
        _purge(p.admin_engine, [acc])

    async def test_the_owner_reads_the_link_and_another_member_reads_null(self, world):
        w = world
        async with board._session(w["p"]) as call:
            mine = await _as(call, w["owner"], "GET", f"/projects/tasks/{w['tid']}")
            theirs = await _as(call, w["other"], "GET", f"/projects/tasks/{w['tid']}")
        assert mine.status_code == 200, mine.text
        assert theirs.status_code == 200, theirs.text
        assert mine.json()["linked_email"] == {
            "account_id": w["acc"], "thread_id": w["thread"]}
        assert theirs.json()["linked_email"] is None

    async def test_a_task_with_no_email_origin_reads_null(self, world):
        w = world
        plain = board.task(w["p"], w["p"].org_b, w["owner_email"], w["proj"])
        async with board._session(w["p"]) as call:
            got = await _as(call, w["owner"], "GET", f"/projects/tasks/{plain}")
        assert got.status_code == 200, got.text
        assert got.json()["linked_email"] is None

    async def test_a_patch_to_done_leaves_the_thread_alone(self, world):
        """Option A. The owner moves the task to done through PATCH, as
        ``set_task_status`` and a board drag do. The task is done, and the
        thread still needs a reply."""
        w = world
        done = w["proj"]["lanes"]["done"]
        async with board._session(w["p"]) as call:
            moved = await _as(call, w["owner"], "PATCH", f"/projects/tasks/{w['tid']}",
                              via=CLIENT, body={"status_id": done})
        assert moved.status_code == 200, moved.text
        assert _status_of(w["p"].admin_engine, w["tid"]) == done
        assert _thread_status(w["p"].admin_engine, w["acc"], w["thread"]) == "NEEDS_REPLY"
        assert _thread_lines(w["p"].admin_engine, w["tid"]) == []
        assert w["reconciles"] == []

    async def test_the_tick_marks_the_thread_and_writes_one_line(self, world):
        w = world
        async with board._session(w["p"]) as call:
            ticked = await _as(call, w["owner"], "POST",
                               f"/projects/tasks/{w['tid']}/complete", via=CLIENT)
        assert ticked.status_code == 200, ticked.text
        assert _thread_status(w["p"].admin_engine, w["acc"], w["thread"]) == "DONE"
        [step] = w["reconciles"]
        assert step[:2] == (w["acc"], w["thread"]) and step[2] is not None
        [line] = _thread_lines(w["p"].admin_engine, w["tid"])
        assert line.type == "system"
        assert line.created_by == w["owner_email"].lower()
        assert line.body == f"Marked the linked email thread Done (client {CLIENT})"
        assert line.meta == {"kind": KIND, "via": CLIENT}
        assert "hello" not in json.dumps(line.meta) + line.body

    async def test_another_member_reads_no_mailbox_id_on_the_timeline(self, world):
        """The timeline route returns ``meta`` to every member who sees the
        task. So after the owner ticks, the other member reads the line, and
        no id of the owner's mailbox."""
        w = world
        async with board._session(w["p"]) as call:
            ticked = await _as(call, w["owner"], "POST",
                               f"/projects/tasks/{w['tid']}/complete", via=CLIENT)
            read = await _as(call, w["other"], "GET",
                             f"/projects/tasks/{w['tid']}/timeline")
        assert ticked.status_code == 200, ticked.text
        assert read.status_code == 200, read.text
        rows = read.json()["rows"]
        assert [r for r in rows if (r.get("meta") or {}).get("kind") == KIND], (
            "the other member does not see the line, so this test proves nothing")
        for row in rows:
            seen = json.dumps(row.get("meta")) + str(row.get("body"))
            assert w["acc"] not in seen and w["thread"] not in seen, row

    async def test_a_non_owner_tick_leaves_the_thread_and_writes_no_line(self, world):
        w = world
        async with board._session(w["p"]) as call:
            ticked = await _as(call, w["other"], "POST",
                               f"/projects/tasks/{w['tid']}/complete")
        assert ticked.status_code == 200, ticked.text
        assert _status_of(w["p"].admin_engine, w["tid"]) == w["proj"]["lanes"]["done"]
        assert w["reconciles"] == []
        assert _thread_status(w["p"].admin_engine, w["acc"], w["thread"]) == "NEEDS_REPLY"
        assert _thread_lines(w["p"].admin_engine, w["tid"]) == []
