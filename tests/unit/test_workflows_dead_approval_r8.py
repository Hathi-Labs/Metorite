"""Task 6742: a run whose approval ended with no resume stops, on a REAL database (R8).

Spec: ``project-docs/specs/workflows_app.md`` row F11. The approval row is
``waiting_on_me.md`` §8 (AP-BUG-4). Code:
``runs._reconcile_rejected_pause``.

The person approves a step and the resume fails. The approval row then reads
``failed``, and nobody can approve it again. The run read ``paused`` for ever.
The world is the one of ``test_workflows_run_steps_r8.py``: two orgs and a role
with no BYPASSRLS. Each read goes through the REAL Workflows router.

Mutations that these tests catch (R7): drop ``failed`` from
``_DEAD_APPROVALS``. End a run whose approval is only ``approved``. Drop the
``status = 'paused'`` of the run UPDATE, or the rollback after it. The ``status =
'pending'`` of the pause UPDATE is a second guard, and no test needs it alone.
"""
from __future__ import annotations

import json
import threading
import time
import uuid
from typing import Any

import pytest
from gateway.routes.workflows import conversation, runs, service
from sqlalchemy import text

from tests.unit import test_workflows_run_steps_r8 as steps
from tests.unit.test_workflows_human_step_r8 import _on_app_role, _pauses, _run, _start

pytestmark = steps._DB_GATE
world, w = steps.world, steps.w


def _paused_run(w: Any, card: str) -> tuple[str, str]:
    """A run that waits at an approval, and its approval row in the state *card*."""
    run_id = _start(w, "No step in A")
    return run_id, _card(w, run_id, card)


def _card(w: Any, run_id: str, card: str) -> str:
    """The approval row and the pause of one gate. The run waits at it."""
    action = str(uuid.uuid4())
    with w.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO pending_actions (id, organization_id, actor, action, target, "
            "authority, disposition, status, payload) VALUES (CAST(:i AS uuid), "
            "CAST(:o AS uuid), 'workflow:x', 'workflow.resume_run', :t, 'suggest', "
            "'needs_approval', :s, CAST(:p AS jsonb))"),
            {"i": action, "o": w.org_a, "t": f"workflow_run:{run_id}", "s": card,
             "p": json.dumps({"run_id": run_id})})
        c.execute(text(
            "INSERT INTO workflow_run_pauses (organization_id, run_id, node_id, snapshot, "
            "reason, status) VALUES (CAST(:o AS uuid), CAST(:r AS uuid), 'done', "
            "CAST(:s AS jsonb), 'approval', 'pending')"),
            {"o": w.org_a, "r": run_id, "s": json.dumps({"action_id": action})})
        c.execute(text("UPDATE workflow_runs SET status = 'paused', finished_at = NULL, "
                       "error = NULL WHERE id = CAST(:r AS uuid)"), {"r": run_id})
    return action


def _read(w: Any, run_id: str) -> tuple[str, str | None]:
    r = steps._get(w, steps.OWNER_A, w.org_a, f"/workflows/runs/{run_id}")
    assert r.status_code == 200, r.text
    return r.json()["status"], r.json()["error"]


@pytest.mark.parametrize("card, words", [
    ("failed", runs.APPROVAL_FAILED),
    ("rejected", runs.APPROVAL_REJECTED),
])
def test_a_dead_approval_ends_the_run(w, card, words) -> None:
    run_id, _ = _paused_run(w, card)
    assert _read(w, run_id) == ("cancelled", words)
    # The rows say it too, and a second read changes nothing.
    assert (_run(w, run_id).status, _run(w, run_id).error) == ("cancelled", words)
    assert [p.status for p in _pauses(w, run_id)] == ["rejected"]
    assert _read(w, run_id) == ("cancelled", words)


@pytest.mark.parametrize("card", ["pending", "approved"])
def test_an_approval_that_can_still_resume_keeps_the_run(w, card) -> None:
    """``approved`` is the state while the resume runs."""
    run_id, _ = _paused_run(w, card)
    assert _read(w, run_id) == ("paused", None)
    assert [p.status for p in _pauses(w, run_id)] == ["pending"]


def test_an_old_failed_approval_never_ends_a_newer_gate(w) -> None:
    """A run with two gates. The first card failed after its resume had started,
    and now the run waits at the second card."""
    run_id, _ = _paused_run(w, "failed")
    with w.admin_engine.begin() as c:
        c.execute(text("UPDATE workflow_run_pauses SET status = 'resolved', "
                       "created_at = now() - interval '1 hour' "
                       "WHERE run_id = CAST(:r AS uuid)"), {"r": run_id})
    _card(w, run_id, "pending")
    assert _read(w, run_id) == ("paused", None)
    assert [p.status for p in _pauses(w, run_id)] == ["resolved", "pending"]


def test_the_words_never_send_a_person_to_a_blind_second_run() -> None:
    """A new run does the steps before the gate again, and one can send a mail."""
    assert "check their results before" in runs.APPROVAL_FAILED


def test_a_member_of_another_org_ends_nothing(w) -> None:
    run_id, _ = _paused_run(w, "failed")
    r = steps._get(w, steps.OWNER_B, w.org_b, f"/workflows/runs/{run_id}")
    assert r.status_code == 404
    assert _run(w, run_id).status == "paused"


@pytest.mark.parametrize("won", ["pause", "run"])
def test_a_resume_that_wins_keeps_its_run(w, won) -> None:
    """The read sees the waiting pause. Then another session claims the row and
    commits while the read waits on the lock. The read changes nothing."""
    run_id, _ = _paused_run(w, "failed")
    conn = w.admin_engine.connect()
    if won == "pause":
        conn.execute(text("UPDATE workflow_run_pauses SET status = 'resolved' "
                          "WHERE run_id = CAST(:r AS uuid)"), {"r": run_id})
    conn.execute(text("UPDATE workflow_runs SET status = 'running' "
                      "WHERE id = CAST(:r AS uuid)"), {"r": run_id})

    def _commit() -> None:
        # Commit only when the read really waits on the row.
        end = time.monotonic() + 20
        with w.admin_engine.connect() as look:
            while time.monotonic() < end:
                waits = look.execute(text(
                    "SELECT count(*) FROM pg_stat_activity WHERE datname = current_database() "
                    "AND wait_event_type = 'Lock'")).scalar_one()
                look.rollback()
                if waits:
                    seen.append(waits)
                    break
                time.sleep(0.05)
        conn.commit()
        conn.close()

    seen: list[int] = []
    other = threading.Thread(target=_commit)
    other.start()
    _read(w, run_id)
    other.join()
    assert seen, "the read never waited, so this run proved nothing"
    assert _run(w, run_id).status == "running"
    assert [p.status for p in _pauses(w, run_id)] == [
        "resolved" if won == "pause" else "pending"]


def test_the_words_of_a_refusal_are_one() -> None:
    """The scan of a chat run writes the same words for a refused card."""
    assert conversation.REFUSED_ERROR == runs.APPROVAL_REJECTED


def test_a_resume_claims_the_pause_and_the_run_together(w) -> None:
    """``APPROVAL_FAILED`` says that no step after the approval ran. This is why:
    a resume that starts leaves no pending pause behind."""
    run_id, _ = _paused_run(w, "approved")

    async def body() -> Any:
        return await service.resume_run(run_id, resumed_by="t", organization_id=w.org_a)

    _on_app_role(w, body)
    assert [p.status for p in _pauses(w, run_id)] != ["pending"]
