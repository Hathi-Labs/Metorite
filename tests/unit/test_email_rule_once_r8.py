"""ONCE-1, task 7002, R8: a one-time email rule acts on one mail, then ends.

Spec: ``project-docs/specs/email_app_master_plan.md`` §27. It runs the real
rules job as the app role on the world of ``test_mail_push_r8``.
"""

from __future__ import annotations

import asyncio
import json
import uuid
from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock

import pytest

pytest.importorskip("sqlalchemy")

from acb_common.db import tenant_session
from email_ingestion.providers.base import ProviderDidNotAnswer
from fastapi import HTTPException
from gateway.reach import mail_push, outbox
from gateway.routes.email.automation import (
    actions,
    cleanup,
    engine,
    learning,
    rule_copy,
    rule_once,
    rules,
    runner,
)
from gateway.routes.email.automation.rule_run import NO_DATABASE, RUN_NOT_ENDED, RunWaits
from sqlalchemy import text

from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_mail_push_r8 import _message, mail  # noqa: F401
from tests.unit.test_reach_push import (  # noqa: F401
    ALICE,
    _in_org,
    _outbox,
    _payloads,
    _ticks,
    _utc,
    world,
)

pytestmark = _DB_GATE
#: The mail of ``_utc`` arrives in 2099, and the end date reads the real clock.
ARMED = _utc(1, 1)
PAST = datetime.now(UTC) - timedelta(days=1)
SOON = datetime.now(UTC) + timedelta(days=20)


@pytest.fixture
def box(mail, monkeypatch):  # noqa: F811
    """The mailbox of Alice, with a provider that takes each act."""
    mail.provider = AsyncMock()
    monkeypatch.setattr(runner, "_rules_job_mailbox", AsyncMock(
        return_value=SimpleNamespace(provider=mail.provider, keep=AsyncMock())))
    monkeypatch.setattr(mail_push, "_now", lambda: _utc(10, 10))
    return mail


def _sql(w: Any, sql: str, **p: Any) -> list[Any]:
    with w.p.admin_engine.begin() as c:
        got = c.execute(text(sql), p)
        return list(got) if got.returns_rows else []


def _rule(w: Any, name: str = "Once", action: str = "NOTIFY_ME", label: str = "push",
          **cols: Any) -> str:
    rid = str(uuid.uuid4())
    cols = {"one_time": True, "expires_at": SOON, "armed_at": ARMED, **cols}
    names = ", ".join(cols)
    _sql(w, f"INSERT INTO email_rules (id, account_id, name, subject_pattern, created_at, "
            f"organization_id, {names}) VALUES (CAST(:r AS uuid), CAST(:a AS uuid), :n, "
            f"'statement', now() - interval '900 days', CAST(:o AS uuid), "
            f"{', '.join(':' + k for k in cols)})",
         r=rid, a=w.account, n=name, o=w.p.org_b, **cols)
    _sql(w, "INSERT INTO email_actions (rule_id, type, label, organization_id) VALUES "
            "(CAST(:r AS uuid), :t, :l, CAST(:o AS uuid))",
         r=rid, t=action, l=label, o=w.p.org_b)
    return rid


def _state(w: Any, rid: str) -> Any:
    return _sql(w, "SELECT enabled, one_time, expires_at, armed_at, used_message_id::text AS used "
                   "FROM email_rules WHERE id = CAST(:r AS uuid)", r=rid)[0]


def _log(w: Any) -> list[tuple[str, str]]:
    return [(r.rule_name, r.status) for r in _sql(
        w, "SELECT rule_name, status FROM email_executed_rules WHERE account_id = "
           "CAST(:a AS uuid) ORDER BY status, rule_name", a=w.account)]


def _job(w: Any) -> None:
    _in_org(w, w.p.org_b, lambda: runner._run_rules_job(w.account, 10, False, ALICE))


def _rows(w: Any) -> list[Any]:
    return [r for r in _outbox(w, ALICE.lower()) if mail_push.is_mail(r.dedupe_key)]


def test_r8_two_mails_give_one_act_and_the_rule_ends(box) -> None:
    rid = _rule(box)
    _message(box)
    newest = _message(box, at=_utc(10, 9, 30))
    _job(box)
    assert [r.dedupe_key for r in _rows(box)] == [mail_push.dedupe_key(newest, rid)]
    got = _state(box, rid)
    assert (got.enabled, got.used) == (False, newest)
    # The second mail of the same run read the rules after the first one ended.
    assert ("Once", "APPLIED") in _log(box) and ("Once", "FAILED") not in _log(box)
    _message(box, at=_utc(10, 9, 40))
    _job(box)
    assert len(_rows(box)) == 1


def test_r8_two_workers_with_two_mails_give_one_claim(box) -> None:
    rid = _rule(box)
    mids = [_message(box) for _ in range(6)]

    async def race() -> list[bool]:
        return await asyncio.gather(*(
            rule_once.claim({"id": rid}, m, job=True) for m in mids))
    got = _in_org(box, box.p.org_b, race)
    [held] = [g for g in got if g]
    assert _state(box, rid).used == mids[got.index(held)]


@pytest.mark.parametrize("first", ["job", "hand"])
def test_r8_two_runs_of_one_mail_never_share_a_claim(box, first) -> None:
    rid, mid = _rule(box), _message(box)

    async def claim(job: bool) -> Any:
        return await rule_once.claim({"id": rid}, mid, job=job)

    async def end(step: Any, *a: Any) -> None:
        async with tenant_session(box.p.org_b) as db:
            await step(db, *a)

    def run(fn: Any) -> Any:
        return _in_org(box, box.p.org_b, fn)
    held = run(lambda: claim(first == "job"))
    assert held.startswith(first)
    with pytest.raises(RunWaits):
        run(lambda: claim(True))  # the job takes the mail in its next cycle
    assert run(lambda: claim(False)) is None
    # A run that holds no claim never frees the claim of another run.
    run(lambda: end(rule_once.free, rid, "job:other"))
    assert _state(box, rid).used == mid

    _sql(box, "UPDATE email_rules SET used_at = now() - interval '11 minutes' "
              "WHERE id = CAST(:r AS uuid)", r=rid)
    again = run(lambda: claim(True))
    # A job that stopped starts again. A run by hand leaves no mark, so nobody
    # knows what it did, and no job repeats it.
    assert (again is not None) == (first == "job")
    if again:
        run(lambda: end(rule_once.free, rid, held))  # the old run frees nothing
        assert _state(box, rid).used == mid
        run(lambda: end(rule_once.done, rid, mid))  # but an act that ran counts
        assert not _state(box, rid).enabled


@pytest.mark.parametrize(("error", "ran"), [
    ({"type": "CALL_WEBHOOK", "error": "webhook refused: x.test timeout"}, True),
    ({"type": "CALL_WEBHOOK", "error": "webhook refused: x.test redirect 302"}, True),
    ({"type": "CALL_WEBHOOK", "error": ""}, True),
    ({"type": "CALL_WEBHOOK", "error": "All connection attempts failed"}, False),
    ({"type": "CALL_WEBHOOK", "error": "webhook refused: x.test unresolvable"}, False),
    ({"type": "DRAFT_EMAIL", "error": "The read operation timed out"}, True),
    ({"type": "DRAFT_EMAIL", "error": RUN_NOT_ENDED}, True),
    ({"type": "REPLY", "error": "Server error '502 Bad Gateway' for url"}, True),
    ({"type": "REPLY", "error": str(ProviderDidNotAnswer("Outlook", "send"))}, True),
    ({"type": "DRAFT_EMAIL", "error": str(ProviderDidNotAnswer("Gmail", "draft"))}, True),
    ({"type": "DRAFT_EMAIL", "error": "command: APPEND => socket error: EOF"}, True),
    ({"type": "DRAFT_EMAIL", "error": "[Errno 32] Broken pipe"}, True),
    ({"type": "REPLY", "error": "Outlook did not answer the sign-in check"}, False),
    ({"type": "REPLY", "error": "Client error '403 Forbidden' for url"}, False),
    ({"type": "DRAFT_EMAIL", "error": "the model gave no draft"}, False),
    ({"type": "LABEL", "error": NO_DATABASE}, False),
    # A label or a move is safe to repeat, so a timeout keeps the rule.
    ({"type": "ARCHIVE", "error": ""}, False),
    ({"type": "STAR", "error": "The read operation timed out"}, False),
    ({"type": "NOTIFY_ME", "error": mail_push.CAPPED}, False),
    ({"type": "NOTIFY_ME", "error": mail_push.NO_DEVICE}, False)])
def test_an_act_with_an_unknown_result_uses_the_rule(error, ran) -> None:
    assert rule_once.may_have_run([], [error]) is ran


def test_r8_a_run_that_waits_gives_its_claim_back(box, monkeypatch) -> None:
    rid = _rule(box, action="CALL_WEBHOOK", label=None)
    _sql(box, "UPDATE email_actions SET url = 'https://x.test/a' WHERE rule_id = CAST(:r AS uuid)", r=rid)

    async def waits(*a: Any, **kw: Any) -> bool:
        raise RunWaits("no connection")
    monkeypatch.setattr(runner.RuleRun, "start", waits)
    _message(box)
    _job(box)
    assert _state(box, rid).used is None and _state(box, rid).enabled


@pytest.mark.parametrize("first", ["CALL_WEBHOOK", "NOTIFY_ME"])
def test_r8_a_wait_after_an_act_never_gives_the_rule_a_second_mail(
        box, monkeypatch, first) -> None:
    """The first act runs, then the run waits at the draft, twice. The rule stays
    with its mail, because a second mail would send the act again."""
    sent: list[str] = []

    async def call(*a: Any, **kw: Any) -> None:
        sent.append("call")
    monkeypatch.setattr(actions.outbound_guard, "request", call)
    rid = _rule(box, action=first, label="push" if first == "NOTIFY_ME" else None)
    _sql(box, "UPDATE email_actions SET url = 'https://x.test/a' "
              "WHERE rule_id = CAST(:r AS uuid)", r=rid)
    _sql(box, "INSERT INTO email_actions (rule_id, type, content, organization_id, created_at) "
              "VALUES (CAST(:r AS uuid), 'DRAFT_EMAIL', 'Hi', CAST(:o AS uuid), "
              "now() + interval '1 second')", r=rid, o=box.p.org_b)
    real = runner.RuleRun.start

    async def start(self: Any, action: Any) -> bool:
        if action["type"] == "DRAFT_EMAIL":
            raise RunWaits("no connection")
        return await real(self, action)
    monkeypatch.setattr(runner.RuleRun, "start", start)
    mid = _message(box)
    for _ in range(2):
        _job(box)
        assert _state(box, rid).used == mid
        _sql(box, "UPDATE email_rules SET used_at = now() - interval '11 minutes' "
                  "WHERE id = CAST(:r AS uuid)", r=rid)
    _message(box, at=_utc(10, 9, 40))
    _job(box)
    assert _state(box, rid).used == mid
    assert len(sent) + len(_rows(box)) == 1


def test_r8_a_push_of_an_earlier_run_ends_the_rule_when_nothing_runs_now(
        box, monkeypatch) -> None:
    """The first run plans the push and waits. In the second run the tell and the
    draft both fail, so nothing ran in it. The rule still told the member once."""
    rid = _rule(box)
    _sql(box, "INSERT INTO email_actions (rule_id, type, content, organization_id, created_at) "
              "VALUES (CAST(:r AS uuid), 'DRAFT_EMAIL', 'Hi', CAST(:o AS uuid), "
              "now() + interval '1 second')", r=rid, o=box.p.org_b)
    real = runner.RuleRun.start

    async def start(self: Any, action: Any) -> bool:
        if action["type"] == "DRAFT_EMAIL":
            raise RunWaits("no connection")
        return await real(self, action)
    mid = _message(box)
    with monkeypatch.context() as m:
        m.setattr(runner.RuleRun, "start", start)
        _job(box)
    assert len(_rows(box)) == 1 and _state(box, rid).used == mid
    _sql(box, "UPDATE email_rules SET used_at = now() - interval '11 minutes' "
              "WHERE id = CAST(:r AS uuid)", r=rid)
    refuse = AsyncMock(side_effect=RuntimeError("the act was refused"))
    with monkeypatch.context() as m:
        m.setattr(mail_push, "plan", refuse)
        m.setattr(actions, "_split_reply_draft", refuse)
        _job(box)
    assert refuse.await_count == 2
    got = _state(box, rid)
    assert (got.enabled, got.used) == (False, mid)
    _message(box, at=_utc(10, 9, 40))
    _job(box)
    assert len(_rows(box)) == 1


def test_r8_the_mark_of_a_live_run_does_not_end_the_rule(box) -> None:
    mid = _message(box)
    rid = _rule(box, used_message_id=mid, used_at=datetime.now(UTC), claimed_by="job:x")

    async def end() -> None:
        async with tenant_session(box.p.org_b) as db:
            await rule_once.done_by_stopped(db, rid, mid)
    _in_org(box, box.p.org_b, end)
    assert _state(box, rid).enabled
    _sql(box, "UPDATE email_rules SET used_at = now() - interval '11 minutes' "
              "WHERE id = CAST(:r AS uuid)", r=rid)
    _in_org(box, box.p.org_b, end)
    assert not _state(box, rid).enabled


@pytest.mark.parametrize("answer", [302, "timeout"])
def test_r8_a_webhook_with_no_clean_answer_is_called_once(box, monkeypatch, answer) -> None:
    from gateway import outbound_guard
    from gateway.routes.email.automation import actions

    calls = []

    async def request(method: str, url: str, **kw: Any) -> None:
        calls.append(kw["json"]["message_id"])
        raise outbound_guard.OutboundRefused(
            "x.test", "timeout" if answer == "timeout" else f"redirect {answer}")
    monkeypatch.setattr(actions.outbound_guard, "request", request)
    rid = _rule(box, action="CALL_WEBHOOK", label=None)
    _sql(box, "UPDATE email_actions SET url = 'https://x.test/a' WHERE rule_id = CAST(:r AS uuid)",
         r=rid)
    _message(box)
    _message(box, at=_utc(10, 9, 30))
    _job(box)
    assert len(calls) == 1 and not _state(box, rid).enabled


def test_r8_the_loser_logs_a_skip_and_does_not_act(box, monkeypatch) -> None:
    _rule(box, action="LABEL", label="Bank")
    _message(box)
    monkeypatch.setattr(rule_once, "claim", AsyncMock(return_value=None))
    _job(box)
    assert _log(box) == [("Once", "SKIPPED")]


@pytest.mark.parametrize("acts", [False, True])
def test_r8_a_failed_act_gives_the_turn_back(box, monkeypatch, acts) -> None:
    rid = _rule(box, action="LABEL", label="Bank")

    async def act(*a: Any, errors_out: list[Any], **kw: Any) -> list[str]:
        errors_out.append({"type": "ARCHIVE", "error": "no"})
        return ["LABEL"] if acts else []
    monkeypatch.setattr(runner, "_apply_rule_actions", act)
    mid = _message(box)
    _job(box)
    got = _state(box, rid)
    assert (got.enabled, got.used) == ((False, mid) if acts else (True, None))


def test_r8_it_runs_beside_the_rule_that_files_the_mail(box) -> None:
    _rule(box, "Statements", "LABEL", "Bank", one_time=False, expires_at=None, armed_at=None)
    rid = _rule(box, "Star it", "STAR", None)
    _message(box)
    _job(box)
    assert _log(box) == [("Star it", "APPLIED"), ("Statements", "APPLIED")]
    assert not _state(box, rid).enabled


def test_r8_an_old_mail_and_an_ended_rule_never_act(box) -> None:
    late = _rule(box, "Late", armed_at=_utc(10, 9, 30))
    ended = _rule(box, "Ended", expires_at=PAST)
    always = _rule(box, "Until", one_time=False, armed_at=None, expires_at=PAST)
    _message(box)  # it arrived at 09:00
    _job(box)
    assert _rows(box) == [] and _state(box, late).used is None

    async def tidy() -> None:
        async with tenant_session(box.p.org_b) as db:
            await rule_once.tidy(db, box.account)
    _in_org(box, box.p.org_b, tidy)
    assert [_state(box, r).enabled for r in (late, ended, always)] == [True, False, False]


@pytest.mark.parametrize("proof", ["nothing", "mark", "push", "hand", "deleted"])
def test_r8_a_stale_claim_ends_or_becomes_free(box, proof) -> None:
    mid = _message(box)
    rid = _rule(box, used_message_id=mid, used_at=datetime.now(UTC) - timedelta(hours=2))
    if proof == "hand":
        _sql(box, "UPDATE email_rules SET claimed_by = 'hand:x' WHERE id = CAST(:r AS uuid)", r=rid)
    if proof == "deleted":
        _sql(box, "DELETE FROM email_messages WHERE id = CAST(:m AS uuid)", m=mid)
    if proof == "mark":
        _sql(box, "INSERT INTO email_executed_rules (account_id, rule_id, rule_name, message_id, "
                  "status, action_errors, organization_id) VALUES (CAST(:a AS uuid), "
                  "CAST(:r AS uuid), 'x', CAST(:m AS uuid), 'FAILED', CAST(:e AS jsonb), "
                  "CAST(:o AS uuid))", a=box.account, r=rid, m=mid, o=box.p.org_b,
             e=json.dumps([{"type": "REPLY", "error": RUN_NOT_ENDED}]))
    if proof == "push":
        async def push() -> None:
            async with tenant_session(box.p.org_b) as db:
                await outbox.plan_push(db, ALICE.lower(), kind=mail_push.KIND, signal_ids=[],
                                       key=mail_push.dedupe_key(mid, rid), body="mail",
                                       local_date=_utc(10, 10).date())
        _in_org(box, box.p.org_b, push)

    async def tidy() -> None:
        async with tenant_session(box.p.org_b) as db:
            await rule_once.tidy(db, box.account)
    _in_org(box, box.p.org_b, tidy)
    got = _state(box, rid)
    assert (got.enabled, got.used) == ((True, None) if proof == "nothing" else (False, mid))


def test_r8_a_push_in_quiet_hours_waits_for_the_morning(box, monkeypatch) -> None:
    rid = _rule(box)
    _message(box, at=_utc(10, 22, 30))
    monkeypatch.setattr(mail_push, "_now", lambda: _utc(10, 23))
    _job(box)
    [row] = _sql(box, "SELECT state, not_before, local_date FROM reach_outbox "
                      "WHERE dedupe_key LIKE 'mail:%'")
    assert row.state == "planned" and _utc(10, 23) < row.not_before <= _utc(11, 23)
    assert row.local_date == date(row.not_before.year, row.not_before.month, 11)
    assert not _state(box, rid).enabled

    _sql(box, "UPDATE reach_outbox SET not_before = now() + interval '1 hour'")
    _ticks(box, _utc(11, 10))
    assert _rows(box)[0].state == "planned" and _payloads(box, ALICE) == []
    # The row is old, and its age starts at ``not_before``.
    _sql(box, "UPDATE reach_outbox SET not_before = now() - interval '1 minute', "
              "created_at = now() - interval '11 hours'")
    _ticks(box, _utc(11, 10))
    _ticks(box, _utc(11, 10, 1))
    assert _rows(box)[0].state == "sent" and len(_payloads(box, ALICE)) == 1


@pytest.mark.parametrize("gone", ["trash", "rule"])
def test_r8_a_waiting_push_of_a_mail_in_the_trash_never_rings(box, monkeypatch, gone) -> None:
    rid, mid = _rule(box), _message(box, at=_utc(10, 22, 30))
    monkeypatch.setattr(mail_push, "_now", lambda: _utc(10, 23))
    _job(box)
    _sql(box, "UPDATE reach_outbox SET not_before = now() - interval '1 minute' "
              "WHERE dedupe_key LIKE 'mail:%'")
    if gone == "trash":
        _sql(box, "UPDATE email_messages SET folder = 'trash' WHERE id = CAST(:m AS uuid)", m=mid)
    else:
        _sql(box, "DELETE FROM email_rules WHERE id = CAST(:r AS uuid)", r=rid)
    _ticks(box, _utc(11, 10))
    _ticks(box, _utc(11, 10, 1))
    assert _rows(box)[0].state != "sent" and _payloads(box, ALICE) == []


# ── The routes ──────────────────────────────────────────────────────────────


def _me(w: Any) -> Any:
    return SimpleNamespace(email=ALICE, organization_id=w.p.org_b)


def _req(w: Any, **kw: Any) -> rules.RuleModel:
    base = {"account_id": w.account, "name": "Once", "subject_pattern": "statement",
            "actions": [{"type": "STAR"}]}
    return rules.RuleModel(**{**base, **kw})


def _save(w: Any, rid: str | None = None, **kw: Any) -> dict[str, Any]:
    async def go() -> Any:
        if rid is None:
            return await rules.create_rule(_req(w, **kw), _me(w))
        return await rules.update_rule(rid, _req(w, **kw), _me(w))
    return _in_org(w, w.p.org_b, go)


def test_r8_the_save_the_end_date_and_the_second_turn(box) -> None:
    made = _save(box, one_time=True)
    rid, end = made["id"], datetime.fromisoformat(made["expires_at"])
    assert made["one_time"] and made["armed_at"] and timedelta(days=29) < end - datetime.now(UTC)
    forever = _save(box, name="No end", one_time=True, expires_on=None)
    assert forever["expires_at"] is None
    day = (datetime.now(UTC) + timedelta(days=5)).date()
    dated = _save(box, rid, expires_on=day, one_time=True)
    assert datetime.fromisoformat(dated["expires_at"]).astimezone(UTC).date() >= day

    # An old client sends no new field, and nothing changes.
    same = _save(box, rid, name="Renamed")
    assert [same[k] for k in ("one_time", "expires_at", "armed_at")] == [
        dated[k] for k in ("one_time", "expires_at", "armed_at")]

    mid = _message(box, at=datetime.now(UTC))
    _sql(box, "UPDATE email_rules SET enabled = false, used_message_id = CAST(:m AS uuid), "
              "used_at = now(), expires_at = now() - interval '1 day' "
              "WHERE id = CAST(:r AS uuid)", m=mid, r=rid)
    # A client that sends the stored day again still saves an ended rule.
    stored = (datetime.now(UTC) - timedelta(days=1, seconds=1))
    zone = _in_org(box, box.p.org_b, lambda: _zone(box))
    last = date.fromisoformat(rule_once.last_day(stored, zone))
    assert _save(box, rid, name="Ended", enabled=False, expires_on=last)["enabled"] is False
    # An editor that was open while the rule ended does not turn it on.
    assert _save(box, rid, enabled=True, enabled_was=True)["enabled"] is False
    assert _state(box, rid).used == mid
    again = _save(box, rid, enabled=True, enabled_was=False)
    assert again["enabled"] and again["used_at"] is None
    assert datetime.fromisoformat(again["expires_at"]) > datetime.now(UTC)
    assert again["armed_at"] > made["armed_at"] and _state(box, rid).used is None


async def _zone(w: Any) -> Any:
    from gateway.reminders.loop import member_day

    async with tenant_session(w.p.org_b) as db:
        return (await member_day(db, ALICE)).tz


def test_r8_the_list_gives_the_last_day_of_the_member(box) -> None:
    day = (datetime.now(UTC) + timedelta(days=5)).date()
    _save(box, one_time=True, expires_on=day)
    got = _in_org(box, box.p.org_b, lambda: rules.list_rules(box.account, _me(box)))
    assert got["rules"][0]["ends_on"] == day.isoformat()


@pytest.mark.parametrize("bad", [
    {"one_time": True, "automated": False}, {"one_time": True, "system_type": "RECEIPT"},
    {"one_time": True, "name": "Reply"}, {"expires_on": "2026-01-01"},
    {"expires_on": "9999-12-31"},
    {"system_type": "RECEIPT", "expires_on": (datetime.now(UTC) + timedelta(days=9)).date()}])
def test_r8_a_rule_that_cannot_run_once_is_refused(box, bad) -> None:
    with pytest.raises(HTTPException) as got:
        _save(box, **bad)
    assert got.value.status_code == 422


def test_r8_a_test_row_and_a_repair_never_run_it(box) -> None:
    rid, mid = _rule(box, action="LABEL", label="Bank"), _message(box)
    ids = {}
    for status in ("PENDING", "FAILED"):
        ids[status] = _sql(
            box, "INSERT INTO email_executed_rules (account_id, rule_id, rule_name, message_id, "
                 "status, organization_id) VALUES (CAST(:a AS uuid), CAST(:r AS uuid), 'x', "
                 "CAST(:m AS uuid), :s, CAST(:o AS uuid)) RETURNING id::text",
            a=box.account, r=rid, m=mid, s=status, o=box.p.org_b)[0][0]

    async def approve() -> Any:
        return await runner.approve_execution(ids["PENDING"], _me(box))
    with pytest.raises(HTTPException) as got:
        _in_org(box, box.p.org_b, approve)
    assert got.value.status_code == 409
    repair = _in_org(box, box.p.org_b, lambda: runner.retry_failed_executions(box.account))
    assert repair["considered"] == 0


def test_r8_no_door_learns_from_it(box) -> None:
    rid = _rule(box, "Newsletter", "LABEL", "Newsletter")

    async def go() -> Any:
        async with tenant_session(box.p.org_b) as db:
            wrote = await rules._upsert_rule_pattern(
                db, box.account, rid, "bank@x.test", False, "user", None, None, None)
            return (wrote, await cleanup._rule_label_by_id(db, box.account),
                    await learning._sender_consistent_for_rule(
                        db, box.account, "bank@x.test", rid))
    assert _in_org(box, box.p.org_b, go) == (False, {}, False)


def test_r8_a_past_run_leaves_it_out_and_a_preview_shows_it(box) -> None:
    _rule(box)
    mail_ = {"from": "bank@x.test", "to": "", "subject": "Your statement", "body": ""}

    async def go() -> Any:
        async with tenant_session(box.p.org_b) as db:
            one = [await engine._match_email_to_rule(db, box.account, mail_, tells=t)
                   for t in (False, True)]
            return one, await engine._match_email_to_rules_multi(db, box.account, mail_)
    (past, shown), multi = _in_org(box, box.p.org_b, go)
    assert past is None and multi == [] and shown["rule"]["name"] == "Once"


def test_r8_a_copy_is_free_and_keeps_its_end(box) -> None:
    mid = _message(box)
    rid = _rule(box, armed_at=PAST, used_message_id=mid, used_at=datetime.now(UTC))

    async def go() -> str:
        async with tenant_session(box.p.org_b) as db:
            await rule_copy._copy_one(db, {"id": rid, "name": "Once"}, box.account, box.account,
                                      {"once"}, keep_draft=False)
            return str((await db.execute(text(
                "SELECT id FROM email_rules WHERE name = 'Once (copy)' AND account_id = "
                "CAST(:a AS uuid)"), {"a": box.account})).scalar())
    got = _state(box, _in_org(box, box.p.org_b, go))
    assert (got.one_time, got.used, got.expires_at) == (True, None, SOON)
    assert got.armed_at > PAST
