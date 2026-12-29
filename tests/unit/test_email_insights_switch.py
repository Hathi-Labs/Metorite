"""The settings read tells the page if Insights exists (task 6933).

Spec: ``project-docs/specs/email_app_master_plan.md`` §13.9.4, EM-T14d-2a.
``GET`` and ``PUT /email/assistant/settings`` answer ``insights_available``,
and the AI settings tab draws the Insights switch only for True. Hermetic. The
R8 half is ``test_email_insights_switch_r8.py``.
"""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterator
from contextlib import contextmanager

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings
from acb_common.db import bind_tenant, release_tenant
from gateway.routes.email.automation import insights_job as job

from tests.unit.test_email_auto_draft_defaults import _db, _executed, _get, _put

_ORG = "11111111-1111-4111-8111-111111111111"


@contextmanager
def _as_org(org: str) -> Iterator[None]:
    token = bind_tenant(org)
    try:
        yield
    finally:
        release_tenant(token)


@pytest.mark.parametrize(("flag", "orgs", "available"), [
    (False, "*", False),
    (True, "", False),
    (True, "22222222-2222-4222-8222-222222222222", False),
    (True, _ORG, True),
    (True, "*", True),
], ids=["flag-off", "no-org-listed", "another-org", "this-org", "all-orgs"])
async def test_the_get_and_the_put_say_if_insights_exists(
    monkeypatch, flag, orgs, available,
) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "email_insights", flag, raising=False)
    monkeypatch.setattr(settings, "email_insights_orgs", orgs, raising=False)
    with _as_org(_ORG):
        got = await _get(_db())
        put = await _put(_db(), got)
    assert got["insights_available"] is available
    assert put["insights_available"] is available


async def test_a_save_of_the_get_body_is_no_insights_choice(monkeypatch) -> None:
    """The page and the chat tool send the GET body back. With the new field
    in it, the PUT still binds no choice."""
    monkeypatch.setattr(get_settings(), "email_insights", True, raising=False)
    monkeypatch.setattr(get_settings(), "email_insights_orgs", "*", raising=False)
    with _as_org(_ORG):
        body = await _get(_db())
        db = _db()
        await _put(db, {**body, "about": "New text"})
    (_sql, params), = _executed(db, "INSERT INTO email_assistant_settings")
    assert params["ins_choice"] is False


async def test_a_choice_that_cannot_be_read_stops_the_batch(monkeypatch):
    """One database fault between two mails ends the batch. No model call, no
    mark and no try for the mail that waits."""
    mail = job._Mail("m1", "s", "a@b.test", None, "words", True)

    async def _plan(*_a, **_k):
        return "owner@b.test", [(mail, [])]

    async def _budget(_aid):
        return True, True

    def _down():
        raise ConnectionError("the database did not answer")

    async def _never(*_a, **_k):
        raise AssertionError("the batch went on")

    monkeypatch.setattr(job, "_plan", _plan)
    monkeypatch.setattr(job, "_budget", _budget)
    monkeypatch.setattr(job, "_tenant_session", _down)
    for name in ("_one_message", "_mark_read", "_add_try", "_note_busy"):
        monkeypatch.setattr(job, name, _never)
    stats = await job.run_batch("a1")
    assert (stats.stopped, stats.calls, stats.failed, stats.busy) == ("choice_unread", 0, 0, 0)


async def test_the_backfill_script_does_not_call_such_a_mailbox_done(monkeypatch, capsys):
    """It ends that mailbox, counts it, and says to run again. It asks for no
    second batch, which would loop while the fault lasts."""
    from gateway.routes.email import scheduler_hooks

    from tests.unit.test_email_insights_backfill_r8 import bf

    batches: list[str] = []

    async def _run_batch(acct, **_kw):
        assert not batches, "a second batch"
        batches.append(acct)
        return job.BatchStats(read=3, stopped="choice_unread")

    monkeypatch.setattr(job, "run_batch", _run_batch)
    monkeypatch.setattr(scheduler_hooks, "as_mailbox_owner", lambda fn: fn)
    got: dict[str, int] = defaultdict(int)
    await bf._run_mailbox("a1", batch=10, pause_s=0, budget=100, got=got)
    assert (batches, got["faulted"], got["capped"]) == (["a1"], 1, 0)
    bf._last_lines({**got, "no_text": 0, "waiting_text": 0})
    out = capsys.readouterr().out
    assert "1 mailbox(es) stopped on a database fault" in out
    assert "email.insights.choice_unread" in out
