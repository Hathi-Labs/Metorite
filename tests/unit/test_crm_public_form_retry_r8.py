"""R8 — the retry of a failed form write (CRM-FORMS UX-1b, task 5557).

Spec: ``project-docs/specs/crm_conversational.md`` "UX-1b build notes" and
FX-57. Code: ``gateway/routes/crm/public_form.py`` (``_queue_retry``,
``retry_one``), ``gateway/routes/crm/form_retry.py`` (the handler),
``gateway/routes/crm/forms.py`` (``STUCK_FAILED_SQL``) and migration 651
(found by CONTENT, so a renumber at merge keeps this suite green).

What this proves against a REAL Postgres, as the NON-privileged role of the
phase-4 rehearsal (no superuser, no BYPASSRLS), through the real door routes
and the real worker (``worker.run_one``, under ``no_person_scope``):

1. With the queue on, a write that fails at the door gives the thank-you,
   one ``retrying`` row, its consent rows and one job whose payload holds
   the id only. With the queue off, the row is ``failed`` and no job exists.
2. A try that works makes one lead, its task, at most one mail row and one
   event. The worker runs it with no tenant bound by the test, so the
   handler binds the org of the job itself.
3. Five failed tries leave the row ``failed`` and the job ``done``. No answer
   reaches ``jobs.last_error``, ``jobs.payload`` or a log line, also when a
   SQL error carries a bound answer.
4. Two workers on one job, two jobs on one row, a lost lease and a try that
   dies before its commit each give one lead.
5. A job of org A with the id of a row of org B writes nothing in org B.
6. A person who exists gets ``linked`` with no field change. A twin post
   within 10 minutes gives ``duplicate``. A late try counts the window from
   the post of its row, so it sees the twin that the door saw, for a lead
   form and for a deal form. A second job on a settled row changes nothing.
7. A deleted form, an org off the flag, a Mirror org and a row older than 1
   hour (``RETRY_STUCK``, the one age) give ``failed`` with no write. A paused or closed form gets the
   record. A broken mapping gives ``needs_fix``.
8. A replay with the retry key during ``retrying`` writes nothing and adds no
   job. A retry adds no submission and no count.
9. The migration runs twice with no change, and its CHECK refuses an unknown
   outcome.
10. When the match of the full write raises, the minimal write makes no
    second record for a twin, at the door and in a retry (task 5569). With no
    twin, with a failed twin check, with a gone record or with a post that has
    no email and no phone, the minimal record goes in.

Without the database every test here SKIPS, and the run reads green. A skip
is not a pass.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

import structlog
from acb_common import get_settings
from sqlalchemy import text

from tests.unit import _r8_lists as r8_lists
from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_crm_forms_r8 import _app_dsn, _exec, _q, _set_mode
from tests.unit.test_crm_public_form_deal import ASHA as DEAL_ASHA
from tests.unit.test_crm_public_form_deal import _form as _deal_form
from tests.unit.test_crm_public_form_deal import deal_ns  # noqa: F401 — a fixture
from tests.unit.test_crm_public_form_r8 import (  # noqa: F401 — fixtures
    _form,
    _post_body,
    _submit,
    events,
    ns,
)
from tests.unit.test_crm_thank_you_queue import _mail_form, mail  # noqa: F401 — a fixture
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401 — fixtures
    _DB_GATE,
    app_engine,
    promoted,
)

_ROOT = Path(__file__).resolve().parents[2]
KIND = "crm.form_retry"
SENTINEL = "Zq7-visitor-answer-4417"
KEY = "k3y-Of_A-Retry-Page-0001"
ASHA = {"first_name": "Asha", "email": "asha@retry.test", "message": SENTINEL}
_STATUSES = (("Lost", "lost", 0, False), ("New", "open", 1, True), ("Working", "ongoing", 2, False))


def _migration() -> tuple[Path, str]:
    hits = [p for p in (_ROOT / "infra" / "postgres").glob("[0-9]*_*.sql")
            if "ADD CONSTRAINT crm_form_submissions_outcome_v2" in p.read_text(encoding="utf-8")]
    assert len(hits) == 1, hits
    return hits[0], hits[0].read_text(encoding="utf-8")


# ── Helpers ─────────────────────────────────────────────────────────────────


def _n(p: Any, table: str, org: str) -> int:
    return int(_q(p, f"SELECT count(*) AS n FROM {table} WHERE organization_id = CAST(:o AS uuid)",
                  o=org)[0].n)


def _jobs(p: Any, org: str) -> list[Any]:
    return _q(p, "SELECT id, payload, state, attempts, max_attempts, last_error, dedupe_key, "
                 "run_at, created_at FROM jobs WHERE organization_id = CAST(:o AS uuid) "
                 "AND kind = :k ORDER BY created_at, id", o=org, k=KIND)


def _subs(p: Any, form_id: str) -> list[Any]:
    return _q(p, "SELECT id, outcome, record_kind, record_id, answers, created_at "
                 "FROM crm_form_submissions WHERE form_id = CAST(:f AS uuid) "
                 "ORDER BY created_at, id", f=form_id)


def _break(p: Any, org: str) -> None:
    """No lead status, so each lead write of *org* fails (the full and the
    minimal one). Call it before *org* has a lead."""
    _exec(p, "DELETE FROM crm_lead_statuses WHERE organization_id = CAST(:o AS uuid)", o=org)


def _mend(p: Any, org: str) -> None:
    for name, typ, pos, default in _STATUSES:
        _exec(p, "INSERT INTO crm_lead_statuses (organization_id, name, type, position, "
                 "is_default) VALUES (CAST(:o AS uuid), :n, :t, :pos, :d) ON CONFLICT DO NOTHING",
              o=org, n=name, t=typ, pos=pos, d=default)


#: The clock of the worker: each try runs 2 hours after the last one, so
#: each backoff (at most 1 hour) has passed. The age rules read the database
#: clock, so this clock moves none of them. ``_pin_t0`` sets it at the start
#: of each test, not at import: CI runs a file up to 30 minutes after import
#: (the clock-flake fence, ``test_no_new_clock_flakes.py`` rule A).
_T0: datetime


@pytest.fixture(autouse=True)
def _pin_t0() -> None:
    global _T0
    _T0 = datetime.now(UTC) + timedelta(minutes=5)


def _at(n: int) -> datetime:
    return _T0 + timedelta(hours=2 * n)


async def _run(p: Any, org: str, n: int, *, workers: int = 1) -> Any:
    """``worker.run_one`` as the app role, with NO tenant bound by the caller,
    at the clock of try *n*. With *workers* above 1, that many run at once on
    one engine, and the answer is their list."""
    from acb_common.db import clear_tenant, release_tenant
    from gateway.jobs import worker

    scope = clear_tenant()
    try:
        async with tenant_engine_scope(_app_dsn(p)):
            if workers == 1:
                return await worker.run_one(org, _at(n))
            return list(await asyncio.gather(*(worker.run_one(org, _at(n))
                                               for _ in range(workers))))
    finally:
        release_tenant(scope)


async def _failed_post(p: Any, form: dict[str, Any], fields: dict[str, Any] | None = None,
                       **over: Any) -> Any:
    res = await _submit(p, form, fields or ASHA, **over)
    assert res.status_code == 200, res.text
    return res


@pytest.fixture
def rq(ns, monkeypatch):  # noqa: F811 — a fixture
    """The form suite with ``JOB_QUEUE`` on and the kind registered. The jobs
    of both orgs go after each test."""
    from gateway.routes.crm import form_retry

    monkeypatch.setattr(get_settings(), "job_queue", True, raising=False)
    form_retry.register_jobs(replace=True)
    yield ns
    with ns.admin_engine.begin() as c:
        for org in (ns.org_a, ns.org_b):
            c.execute(text("DELETE FROM jobs WHERE organization_id = CAST(:o AS uuid)"), {"o": org})


# ── Static ──────────────────────────────────────────────────────────────────


def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    assert "tests/unit/test_crm_public_form_retry_r8.py" in r8_lists.must_run()


def test_the_migration_is_expand_only_and_holds_every_outcome() -> None:
    from gateway.routes.crm import public_form

    _, sql = _migration()
    code = "\n".join(line for line in sql.splitlines() if not line.lstrip().startswith("--"))
    assert "SET lock_timeout" in code
    assert "NOT VALID;" in code
    assert "VALIDATE CONSTRAINT crm_form_submissions_outcome_v2" in code
    assert "DROP CONSTRAINT IF EXISTS crm_form_submissions_outcome;" in code
    assert code.index("VALIDATE CONSTRAINT") < code.index("DROP CONSTRAINT"), \
        "the old CHECK goes only after the new one is valid"
    listed = code.split("CHECK (outcome IN (", 1)[1].split(")", 1)[0]
    words = tuple(w.strip().strip("'") for w in listed.replace("\n", " ").split(","))
    assert set(words) == set(public_form.SUBMISSION_OUTCOMES)
    for word in ("RENAME", "SET NOT NULL", "ADD COLUMN", "DROP TABLE", "DROP COLUMN"):
        assert word not in code.upper(), word


def test_the_kind_states_its_effect_and_its_policy() -> None:
    from gateway.jobs import worker
    from gateway.routes.crm import form_retry

    form_retry.register_jobs(replace=True)
    effect, policy = worker.effects()[KIND]
    assert effect == "write" and policy
    entry = worker._HANDLERS[KIND]
    assert (entry.mode, entry.idempotent) == ("detached", True)


# ── 1. The door ─────────────────────────────────────────────────────────────


@_DB_GATE
class TestTheDoor:

    async def test_a_failed_write_is_retrying_with_one_job_that_holds_the_id_only(
            self, rq, events) -> None:  # noqa: F811
        a = rq.org_a
        good = await _form(rq, a, name="Good")
        ok = await _submit(rq, good, {"first_name": "Ok", "email": "ok@retry.test"})
        form = await _form(rq, a)
        _exec(rq, "DELETE FROM crm_activities WHERE organization_id = CAST(:o AS uuid)", o=a)
        _exec(rq, "DELETE FROM crm_leads WHERE organization_id = CAST(:o AS uuid)", o=a)
        _break(rq, a)
        events.clear()
        before = datetime.now(UTC)
        res = await _failed_post(rq, form)
        assert (res.status_code, res.content) == (ok.status_code, ok.content), "the same thanks"
        (sub,) = _subs(rq, form["id"])
        assert (sub.outcome, sub.record_id) == ("retrying", None)
        assert _q(rq, "SELECT count(*) AS n FROM crm_consents WHERE submission_id = "
                      "CAST(:s AS uuid)", s=str(sub.id))[0].n == 1
        (job,) = _jobs(rq, a)
        assert job.payload == {"submission_id": str(sub.id)}, "the id only, no answer, no org"
        assert job.dedupe_key == f"form_retry:{sub.id}"
        assert (job.state, job.attempts, job.max_attempts) == ("queued", 0, 5)
        assert before + timedelta(seconds=50) <= job.run_at <= datetime.now(UTC) + timedelta(seconds=70)
        assert SENTINEL not in json.dumps(job.payload)
        assert events == [], "a failed write emits nothing"
        assert _n(rq, "crm_form_mails", a) == 0

    async def test_with_the_queue_off_the_row_is_failed_and_no_job_exists(
            self, rq, monkeypatch) -> None:
        a = rq.org_a
        monkeypatch.setattr(get_settings(), "job_queue", False, raising=False)
        form = await _form(rq, a)
        _break(rq, a)
        await _failed_post(rq, form)
        assert [s.outcome for s in _subs(rq, form["id"])] == ["failed"]
        assert _jobs(rq, a) == []

    async def test_a_failed_enqueue_keeps_failed_and_still_thanks(self, rq, monkeypatch) -> None:
        from gateway.routes.crm import public_form

        a = rq.org_a
        form = await _form(rq, a)
        _break(rq, a)
        monkeypatch.setattr(public_form, "_RETRYING_SQL",
                            public_form._RETRYING_SQL.replace("outcome = 'retrying'",
                                                              "no_such_column = 1"))
        res = await _failed_post(rq, form)
        assert res.json()["ok"] is True
        assert [s.outcome for s in _subs(rq, form["id"])] == ["failed"]
        assert _jobs(rq, a) == [], "the job rolls back with its savepoint"


# ── 2 and 3. The tries ──────────────────────────────────────────────────────


@_DB_GATE
class TestTheTries:

    async def test_a_try_that_works_makes_one_lead_and_one_event(self, rq, events) -> None:  # noqa: F811
        a = rq.org_a
        form = await _form(rq, a)
        _break(rq, a)
        await _failed_post(rq, form)
        assert await _run(rq, a, 1) == "retry"
        assert await _run(rq, a, 2) == "retry"
        (job,) = _jobs(rq, a)
        assert (job.state, job.attempts, job.last_error) == (
            "queued", 2, "RetryFailed: create_failed")
        assert _n(rq, "crm_leads", a) == 0 and events == []
        _mend(rq, a)
        assert await _run(rq, a, 3) == "done"
        assert await _run(rq, a, 4) is None, "no second job"
        (lead,) = _q(rq, "SELECT id, first_name, email, source FROM crm_leads "
                         "WHERE organization_id = CAST(:o AS uuid)", o=a)
        assert (lead.first_name, lead.email, lead.source) == ("Asha", "asha@retry.test", "form")
        (sub,) = _subs(rq, form["id"])
        assert (sub.outcome, sub.record_kind, str(sub.record_id)) == ("created", "lead", str(lead.id))
        assert _n(rq, "crm_activities", a) == 1, "the first task"
        (job,) = _jobs(rq, a)
        assert (job.state, job.attempts) == ("done", 3)
        assert [(e[2]["outcome"], e[2]["record_id"], e[3]) for e in events] == [
            ("created", str(lead.id), a)], "one event, bound to org A"
        assert events[0][4] == (1, ["created"]), "the event goes out after the commit"
        assert _n(rq, "crm_leads", rq.org_b) == 0

    async def test_a_retry_queues_at_most_one_mail(self, rq, mail) -> None:  # noqa: F811
        a = rq.org_a
        form = await _mail_form(mail, a)
        _break(rq, a)
        await _failed_post(rq, form)
        assert _n(rq, "crm_form_mails", a) == 0
        _mend(rq, a)
        assert await _run(rq, a, 1) == "done"
        assert _n(rq, "crm_form_mails", a) == 1
        # A second job on the row finds no `retrying` row and writes nothing.
        (sub,) = _subs(rq, form["id"])
        await _enqueue(rq, a, str(sub.id), dedupe="form_retry:again")
        assert await _run(rq, a, 2) == "done"
        assert _n(rq, "crm_form_mails", a) == 1

    async def test_five_failed_tries_leave_failed_and_no_answer_in_the_job_or_a_log(
            self, rq, caplog) -> None:
        a = rq.org_a
        caplog.set_level(logging.DEBUG)
        form = await _form(rq, a)
        _break(rq, a)
        with structlog.testing.capture_logs() as logs:
            await _failed_post(rq, form)
            outcomes = [await _run(rq, a, n) for n in range(1, 6)]
        assert outcomes == ["retry", "retry", "retry", "retry", "done"]
        (sub,) = _subs(rq, form["id"])
        assert (sub.outcome, sub.record_id) == ("failed", None)
        (job,) = _jobs(rq, a)
        assert (job.state, job.attempts) == ("done", 5)
        assert SENTINEL not in (job.last_error or "")
        assert SENTINEL not in json.dumps(job.payload)
        assert SENTINEL not in repr(logs) and SENTINEL not in caplog.text
        assert SENTINEL in json.dumps(sub.answers), "the answers stay on the submission"
        assert _n(rq, "crm_leads", a) == 0

    async def test_a_sql_error_that_carries_an_answer_never_reaches_last_error(
            self, rq, monkeypatch, caplog) -> None:
        """A driver error holds its bound values in its text. The handler keeps
        the class only."""
        from gateway.routes.crm import form_mail

        a = rq.org_a
        caplog.set_level(logging.DEBUG)
        form = await _form(rq, a)
        _break(rq, a)
        await _failed_post(rq, form)
        _mend(rq, a)

        async def leaky(db: Any, org: str, form: Any, sid: str, outcome: str,
                        fields: Any, answers: dict[str, Any]) -> None:
            await db.execute(text("SELECT CAST(:a AS integer)"), {"a": answers["message"]})

        monkeypatch.setattr(form_mail, "enqueue", leaky)
        with structlog.testing.capture_logs() as logs:
            assert await _run(rq, a, 1) == "retry"
        (job,) = _jobs(rq, a)
        assert job.last_error.startswith("RetryFailed: "), job.last_error
        assert SENTINEL not in job.last_error
        assert SENTINEL not in repr(logs) and SENTINEL not in caplog.text
        assert _n(rq, "crm_leads", a) == 0, "the lead rolls back with the try"
        assert _subs(rq, form["id"])[0].outcome == "retrying"


async def _enqueue(p: Any, org: str, submission_id: str, *, dedupe: str) -> str:
    from acb_common.db import tenant_session
    from gateway.jobs import queue

    async with tenant_engine_scope(_app_dsn(p)), tenant_session(org) as db:
        return (await queue.enqueue(db, KIND, {"submission_id": submission_id},
                                    dedupe_key=dedupe, max_attempts=5,
                                    now=_at(0))).id


# ── 4 and 5. One lead, and one org ──────────────────────────────────────────


@_DB_GATE
class TestOneLead:

    async def test_two_workers_on_one_job_make_one_lead(self, rq) -> None:
        a = rq.org_a
        form = await _form(rq, a)
        _break(rq, a)
        await _failed_post(rq, form)
        _mend(rq, a)
        got = await _run(rq, a, 1, workers=2)
        assert sorted(got, key=str) == sorted(["done", None], key=str)
        assert _n(rq, "crm_leads", a) == 1

    async def test_two_jobs_on_one_row_make_one_lead(self, rq) -> None:
        a = rq.org_a
        form = await _form(rq, a)
        _break(rq, a)
        await _failed_post(rq, form)
        (sub,) = _subs(rq, form["id"])
        await _enqueue(rq, a, str(sub.id), dedupe="form_retry:twin")
        _mend(rq, a)
        got = await _run(rq, a, 1, workers=2)
        assert got == ["done", "done"]
        assert _n(rq, "crm_leads", a) == 1
        assert _n(rq, "crm_form_submissions", a) == 1
        assert _subs(rq, form["id"])[0].outcome == "created"

    async def test_a_lost_lease_writes_nothing_and_the_new_claim_makes_one_lead(self, rq) -> None:
        from acb_common.db import tenant_session
        from gateway.jobs import queue
        from gateway.routes.crm import form_retry

        a = rq.org_a
        form = await _form(rq, a)
        _break(rq, a)
        await _failed_post(rq, form)
        _mend(rq, a)
        async with tenant_engine_scope(_app_dsn(rq)):
            async with tenant_session(a) as db:
                first = await queue.claim(db, [KIND], now=_at(1))
            _exec(rq, "UPDATE jobs SET lease_until = now() - interval '1 minute' "
                      "WHERE id = CAST(:i AS uuid)", i=first.id)
            async with tenant_session(a) as db:
                second = await queue.claim(db, [KIND], now=datetime.now(UTC))
            assert second is not None and second.id == first.id and second.token != first.token
            await form_retry.retry(a, dict(first.payload), first)
            assert _n(rq, "crm_leads", a) == 0, "the old claim writes nothing"
            await form_retry.retry(a, dict(second.payload), second)
        assert _n(rq, "crm_leads", a) == 1
        assert _jobs(rq, a)[0].state == "done"

    async def test_a_try_that_dies_before_its_commit_leaves_no_lead(self, rq, monkeypatch) -> None:
        """The record, the outcome and `done` commit together. A try that
        breaks after the write leaves no lead, and the next try makes one."""
        from gateway.jobs import queue

        a = rq.org_a
        form = await _form(rq, a)
        _break(rq, a)
        await _failed_post(rq, form)
        _mend(rq, a)
        real = queue.complete

        async def dies(db: Any, job: Any, *, now: datetime) -> int:
            raise ConnectionResetError("the worker died")

        monkeypatch.setattr(queue, "complete", dies)
        assert await _run(rq, a, 1) == "retry"
        assert _n(rq, "crm_leads", a) == 0
        assert _subs(rq, form["id"])[0].outcome == "retrying"
        monkeypatch.setattr(queue, "complete", real)
        assert await _run(rq, a, 2) == "done"
        assert _n(rq, "crm_leads", a) == 1

    async def test_a_job_of_org_a_with_a_row_of_org_b_writes_nothing_in_b(self, rq) -> None:
        a, b = rq.org_a, rq.org_b
        form_b = await _form(rq, b)
        _break(rq, b)
        await _failed_post(rq, form_b)
        (sub_b,) = _subs(rq, form_b["id"])
        _exec(rq, "DELETE FROM jobs WHERE organization_id = CAST(:o AS uuid)", o=b)
        _mend(rq, b)
        await _enqueue(rq, a, str(sub_b.id), dedupe="form_retry:cross")
        assert await _run(rq, a, 1) == "done"
        assert _subs(rq, form_b["id"])[0].outcome == "retrying", "org B is untouched"
        assert _n(rq, "crm_leads", b) == 0 and _n(rq, "crm_leads", a) == 0


# ── 6 to 8. The dedupe, the form state, the key and the counts ──────────────


@_DB_GATE
class TestTheRules:

    async def test_a_person_who_exists_is_linked_and_a_twin_is_a_duplicate(self, rq) -> None:
        a = rq.org_a
        form = await _form(rq, a)
        _break(rq, a)
        await _failed_post(rq, form, {"first_name": "Asha", "email": "asha@retry.test",
                                      "message": "First post"})
        await _failed_post(rq, form, {"first_name": "Ravi", "email": "ravi@retry.test"})
        _mend(rq, a)
        await _failed_post(rq, form, {"first_name": "Asha B", "email": "asha@retry.test",
                                      "message": "Second post"})
        await _failed_post(rq, form, {"first_name": "Ravi", "email": "ravi@retry.test"})
        assert _n(rq, "crm_leads", a) == 2
        before = _q(rq, "SELECT id, first_name FROM crm_leads WHERE email = 'asha@retry.test'")
        assert await _run(rq, a, 1) == "done"
        assert await _run(rq, a, 1) == "done"
        assert _n(rq, "crm_leads", a) == 2, "no second record"
        after = _q(rq, "SELECT id, first_name FROM crm_leads WHERE email = 'asha@retry.test'")
        assert [(r.id, r.first_name) for r in after] == [(r.id, r.first_name) for r in before]
        outcomes = [s.outcome for s in _subs(rq, form["id"])]
        assert outcomes == ["linked", "duplicate", "created", "created"]

    @pytest.mark.parametrize("change", ["deleted", "flag_off", "mirror", "too_old"])
    async def test_a_closed_org_a_deleted_form_and_a_row_past_one_hour_stop_with_no_write(
            self, rq, monkeypatch, change) -> None:
        a = rq.org_a
        form = await _form(rq, a)
        _break(rq, a)
        await _failed_post(rq, form)
        _mend(rq, a)
        if change == "deleted":
            _exec(rq, "UPDATE crm_forms SET deleted_at = now() WHERE id = CAST(:f AS uuid)",
                  f=form["id"])
        elif change == "flag_off":
            monkeypatch.setattr(get_settings(), "crm_forms_orgs", rq.org_b, raising=False)
        elif change == "mirror":
            _set_mode(rq, a, "mirror")
        else:
            _exec(rq, "UPDATE crm_form_submissions SET created_at = now() - interval '61 minutes' "
                      "WHERE form_id = CAST(:f AS uuid)", f=form["id"])
        assert await _run(rq, a, 1) == "done"
        (sub,) = _subs(rq, form["id"])
        assert (sub.outcome, sub.record_id) == ("failed", None)
        assert _n(rq, "crm_leads", a) == 0 and _n(rq, "crm_activities", a) == 0
        assert _jobs(rq, a)[0].state == "done"

    @pytest.mark.parametrize("status", ["paused", "closed", "past"])
    async def test_a_paused_or_closed_form_still_gets_the_record(self, rq, status) -> None:
        a = rq.org_a
        form = await _form(rq, a)
        _break(rq, a)
        await _failed_post(rq, form)
        _mend(rq, a)
        if status == "past":
            _exec(rq, "UPDATE crm_forms SET closes_at = now() - interval '1 minute' "
                      "WHERE id = CAST(:f AS uuid)", f=form["id"])
        else:
            _exec(rq, "UPDATE crm_forms SET status = :s WHERE id = CAST(:f AS uuid)",
                  s=status, f=form["id"])
        assert await _run(rq, a, 1) == "done"
        assert _subs(rq, form["id"])[0].outcome == "created"
        assert _n(rq, "crm_leads", a) == 1

    async def test_a_mapping_that_broke_after_the_post_gives_needs_fix(self, rq) -> None:
        a = rq.org_a
        form = await _form(rq, a)
        _break(rq, a)
        await _failed_post(rq, form)
        _mend(rq, a)
        fields = _q(rq, "SELECT fields FROM crm_forms WHERE id = CAST(:f AS uuid)",
                    f=form["id"])[0].fields
        for field in fields:
            if field["key"] == "email":
                field["maps_to"] = {"target_id": "lead", "field_key": "cf_gone_field"}
        _exec(rq, "UPDATE crm_forms SET fields = CAST(:x AS jsonb) WHERE id = CAST(:f AS uuid)",
              x=json.dumps(fields), f=form["id"])
        assert await _run(rq, a, 1) == "done"
        (sub,) = _subs(rq, form["id"])
        assert sub.outcome == "needs_fix" and sub.record_id is not None
        assert sub.answers["email"] == "asha@retry.test", "the answer stays on the submission"

    async def test_a_replay_during_retrying_writes_nothing_and_adds_no_job(self, rq) -> None:
        a = rq.org_a
        form = await _form(rq, a)
        _break(rq, a)
        first = await _failed_post(rq, form, idem=KEY)
        again = await _failed_post(rq, form, idem=KEY)
        assert (again.status_code, again.content) == (first.status_code, first.content)
        assert len(_subs(rq, form["id"])) == 1
        assert len(_jobs(rq, a)) == 1

    async def test_a_retry_adds_no_submission_and_no_count(self, rq) -> None:
        a = rq.org_a
        form = await _form(rq, a, daily_cap=1)
        _break(rq, a)
        await _failed_post(rq, form)
        total = _q(rq, "SELECT submissions_total FROM crm_forms WHERE id = CAST(:f AS uuid)",
                   f=form["id"])[0].submissions_total
        assert total == 1
        _mend(rq, a)
        assert await _run(rq, a, 1) == "done", "the cap of 1 does not refuse the retry"
        assert len(_subs(rq, form["id"])) == 1
        assert _q(rq, "SELECT submissions_total FROM crm_forms WHERE id = CAST(:f AS uuid)",
                  f=form["id"])[0].submissions_total == 1


# ── 9. The migration ────────────────────────────────────────────────────────


@_DB_GATE
class TestTheMigration:

    async def test_it_runs_twice_and_its_check_refuses_an_unknown_outcome(self, ns) -> None:  # noqa: F811
        _, sql = _migration()

        def checks() -> list[tuple[str, str]]:
            return [(r.conname, r.d) for r in _q(
                ns, "SELECT conname, pg_get_constraintdef(oid) AS d FROM pg_constraint "
                    "WHERE conrelid = to_regclass('crm_form_submissions') "
                    "AND conname LIKE 'crm_form_submissions_outcome%' ORDER BY conname")]

        for _ in range(2):
            with ns.admin_engine.connect() as c:
                c.execution_options(isolation_level="AUTOCOMMIT").exec_driver_sql(sql)
        (only,) = checks()
        assert only[0] == "crm_form_submissions_outcome_v2" and "retrying" in only[1]
        assert "NOT VALID" not in only[1]
        form_id = (await _form(ns, ns.org_a))["id"]
        _exec(ns, "INSERT INTO crm_form_submissions (organization_id, form_id, outcome) "
                  "VALUES (CAST(:o AS uuid), CAST(:f AS uuid), 'retrying')",
              o=ns.org_a, f=str(form_id))
        with pytest.raises(Exception, match="crm_form_submissions_outcome_v2"):
            _exec(ns, "INSERT INTO crm_form_submissions (organization_id, form_id, outcome) "
                      "VALUES (CAST(:o AS uuid), CAST(:f AS uuid), 'pending')",
                  o=ns.org_a, f=str(form_id))


def _age(p: Any, form_id: str, minutes: float, *, nth: int) -> None:
    """Move the *nth* submission of *form_id* (0 is the oldest) *minutes* back."""
    sid = str(_subs(p, form_id)[nth].id)
    _exec(p, "UPDATE crm_form_submissions SET created_at = now() - make_interval(secs => :s) "
             "WHERE id = CAST(:i AS uuid)", s=minutes * 60, i=sid)


TWIN = {"first_name": "Tara", "email": "tara@retry.test", "message": "Same words"}
#: The tables of a record that a late try reads, each with ``created_at``.
_RECORD_TABLES = ("crm_leads", "crm_contacts", "crm_companies", "crm_deals", "crm_activities")


def _age_row(p: Any, submission_id: str, minutes: float) -> None:
    _exec(p, "UPDATE crm_form_submissions SET created_at = now() - make_interval(secs => :s) "
             "WHERE id = CAST(:i AS uuid)", s=minutes * 60, i=submission_id)


def _age_records(p: Any, org: str, minutes: float) -> None:
    """Every record row of *org* (lead, contact, company, deal, task, note)
    made *minutes* ago, as a real late try finds them."""
    for table in _RECORD_TABLES:
        _exec(p, f"UPDATE {table} SET created_at = now() - make_interval(secs => :s) "
                 "WHERE organization_id = CAST(:o AS uuid)", s=minutes * 60, o=org)


def _record_counts(p: Any, org: str) -> tuple[int, ...]:
    return tuple(_n(p, t, org) for t in _RECORD_TABLES)


@contextlib.contextmanager
def _broken_target(monkeypatch: Any, target_id: str) -> Any:
    """The fields read of *target_id* fails, so the door stores the post as a
    failed write BEFORE any dedupe. The target works again on exit."""
    from dataclasses import replace

    from gateway import form_targets

    real = form_targets.target_for(target_id)

    async def broken(db: Any) -> Any:
        raise RuntimeError("the target is down")

    monkeypatch.setitem(form_targets._TARGETS, target_id, replace(real, fields=broken))
    try:
        yield
    finally:
        monkeypatch.setitem(form_targets._TARGETS, target_id, real)


@_DB_GATE
class TestTheTwinWindow:

    @pytest.mark.parametrize("target", ["lead", "deal"])
    @pytest.mark.parametrize("order", ["twin_after", "twin_before"])
    async def test_a_late_try_sees_the_twin_that_the_door_saw(
            self, rq, deal_ns, events, monkeypatch, target, order) -> None:  # noqa: F811
        """A real late try finds every row of the twin old: its submission,
        its record, its contact, its company and its task.

        * ``twin_after``: the failed post at -15 min, its twin 2 minutes
          later (-13 min). The try runs now, 15 minutes after the post.
        * ``twin_before``: the twin at -13 min, the failed post 5 minutes
          later (-8 min). The try runs now, 8 minutes after the post, inside
          the normal schedule of 5 tries.

        A window from now misses the twin in both. The window of a retry
        counts from the post of its row, for the submissions and for the
        candidate deals."""
        a = rq.org_a
        answers = dict(TWIN) if target == "lead" else dict(DEAL_ASHA)
        form = await (_form(rq, a) if target == "lead" else _deal_form(deal_ns, a))
        if order == "twin_before":
            twin = await _submit(rq, form, dict(answers))
            assert twin.status_code == 200
            with _broken_target(monkeypatch, target):
                await _failed_post(rq, form, dict(answers))
            post_age, twin_age = 8, 13
        else:
            with _broken_target(monkeypatch, target):
                await _failed_post(rq, form, dict(answers))
            await _submit(rq, form, dict(answers))
            post_age, twin_age = 15, 13
        subs = _subs(rq, form["id"])
        failed = next(s for s in subs if s.outcome == "retrying")
        twin_row = next(s for s in subs if s.outcome == "created")
        _age_records(rq, a, twin_age)
        _age_row(rq, str(twin_row.id), twin_age)
        _age_row(rq, str(failed.id), post_age)
        counts = _record_counts(rq, a)
        events.clear()
        assert await _run(rq, a, 1) == "done"
        assert _q(rq, "SELECT outcome FROM crm_form_submissions WHERE id = CAST(:i AS uuid)",
                  i=str(failed.id))[0].outcome == "duplicate"
        assert _record_counts(rq, a) == counts, "no second record, note or task"
        assert events == [], "a duplicate emits nothing"

    async def test_the_door_window_still_counts_from_now(self, rq) -> None:
        """The door keeps its own window: a twin 11 minutes old is no twin."""
        a = rq.org_a
        form = await _form(rq, a)
        await _failed_post(rq, form, dict(TWIN))
        _age(rq, form["id"], 11, nth=0)
        await _failed_post(rq, form, dict(TWIN))
        assert [s.outcome for s in _subs(rq, form["id"])] == ["created", "linked"]

    async def test_a_second_job_on_a_settled_row_changes_nothing(self, rq, events) -> None:  # noqa: F811
        a = rq.org_a
        form = await _form(rq, a)
        _break(rq, a)
        await _failed_post(rq, form)
        _mend(rq, a)
        assert await _run(rq, a, 1) == "done"
        _age(rq, form["id"], 20, nth=0)
        before = (_n(rq, "crm_leads", a), _n(rq, "crm_activities", a),
                  _n(rq, "crm_form_mails", a), len(events))
        (sub,) = _subs(rq, form["id"])
        await _enqueue(rq, a, str(sub.id), dedupe="form_retry:settled")
        assert await _run(rq, a, 2) == "done"
        after = (_n(rq, "crm_leads", a), _n(rq, "crm_activities", a),
                 _n(rq, "crm_form_mails", a), len(events))
        assert after == before
        assert _subs(rq, form["id"])[0].outcome == "created"


def _break_match(monkeypatch: Any, target: str) -> list[int]:
    """The match of the full write of *target* raises a real SQL error. The
    deal match raises one time only, because the minimal deal runs it too."""
    from gateway.routes.crm import form_deal, form_lead

    module, name = ((form_lead, "find_match") if target == "lead"
                    else (form_deal, "find_contact"))
    real = getattr(module, name)
    calls: list[int] = []

    async def broken(db: Any, *args: Any) -> Any:
        calls.append(1)
        if target == "lead" or len(calls) == 1:
            await db.execute(text("SELECT 1 / 0"))
        return await real(db, *args)

    monkeypatch.setattr(module, name, broken)
    return calls


async def _target_form(rq: Any, deal_ns: Any, target: str) -> tuple[Any, dict[str, Any]]:  # noqa: F811
    if target == "lead":
        return await _form(rq, rq.org_a), dict(TWIN)
    return await _deal_form(deal_ns, rq.org_a), dict(DEAL_ASHA)


def _made(p: Any, org: str, target: str) -> int:
    return _n(p, "crm_leads" if target == "lead" else "crm_deals", org)


def _outcomes(p: Any, form: dict[str, Any]) -> list[str]:
    return [s.outcome for s in _subs(p, form["id"])]


@_DB_GATE
@pytest.mark.parametrize("target", ["lead", "deal"])
class TestTheMinimalTwin:

    async def test_a_twin_at_the_door_makes_no_second_record(
            self, rq, deal_ns, events, monkeypatch, target) -> None:  # noqa: F811
        a = rq.org_a
        form, answers = await _target_form(rq, deal_ns, target)
        await _failed_post(rq, form, dict(answers))
        counts = _record_counts(rq, a)
        events.clear()
        calls = _break_match(monkeypatch, target)
        await _failed_post(rq, form, dict(answers))
        assert calls == [1], "the full match raised, and the twin needs no match"
        assert _outcomes(rq, form) == ["created", "duplicate"]
        first, second = _subs(rq, form["id"])
        assert (second.record_kind, second.record_id) == (first.record_kind, first.record_id)
        assert _record_counts(rq, a) == counts, "no second record, note or task"
        assert events == [], "a duplicate emits nothing"

    @pytest.mark.parametrize("before", ["nothing", "other_answers", "old_twin"])
    async def test_no_twin_at_the_door_makes_the_minimal_record(
            self, rq, deal_ns, monkeypatch, target, before) -> None:  # noqa: F811
        a = rq.org_a
        form, answers = await _target_form(rq, deal_ns, target)
        if before == "other_answers":
            await _failed_post(rq, form, {**answers, "message": "Other words"})
        elif before == "old_twin":
            await _failed_post(rq, form, dict(answers))
            _age_records(rq, a, 11)
            _age(rq, form["id"], 11, nth=0)
        had = _made(rq, a, target)
        _break_match(monkeypatch, target)
        await _failed_post(rq, form, dict(answers))
        assert _outcomes(rq, form)[-1] == "needs_fix"
        assert _made(rq, a, target) == had + 1

    async def test_a_failed_twin_check_still_makes_the_record(
            self, rq, deal_ns, monkeypatch, target) -> None:  # noqa: F811
        """A real SQL error in the check. Its savepoint keeps the transaction
        usable, so the record and the submission go in."""
        from gateway.routes.crm import public_form

        a = rq.org_a
        form, answers = await _target_form(rq, deal_ns, target)
        await _failed_post(rq, form, dict(answers))
        _break_match(monkeypatch, target)
        monkeypatch.setattr(public_form, "_TWINS_SQL", "SELECT 1 / 0")
        await _failed_post(rq, form, dict(answers))
        assert _outcomes(rq, form) == ["created", "needs_fix"]
        assert _made(rq, a, target) == 2

    async def test_a_twin_whose_record_is_gone_makes_the_record(
            self, rq, deal_ns, monkeypatch, target) -> None:  # noqa: F811
        a = rq.org_a
        form, answers = await _target_form(rq, deal_ns, target)
        await _failed_post(rq, form, dict(answers))
        table = "crm_leads" if target == "lead" else "crm_deals"
        _exec(rq, f"DELETE FROM {table} WHERE organization_id = CAST(:o AS uuid)", o=a)
        _break_match(monkeypatch, target)
        await _failed_post(rq, form, dict(answers))
        assert _outcomes(rq, form) == ["created", "needs_fix"]
        assert _made(rq, a, target) == 1

    @pytest.mark.parametrize("order", ["twin_after", "twin_before"])
    async def test_a_late_try_with_a_twin_makes_no_second_record(
            self, rq, deal_ns, events, monkeypatch, target, order) -> None:  # noqa: F811
        """The ages of ``TestTheTwinWindow``: only a window that counts from
        the post of the retried row sees the twin."""
        a = rq.org_a
        form, answers = await _target_form(rq, deal_ns, target)
        if order == "twin_before":
            await _submit(rq, form, dict(answers))
            with _broken_target(monkeypatch, target):
                await _failed_post(rq, form, dict(answers))
            post_age, twin_age = 8, 13
        else:
            with _broken_target(monkeypatch, target):
                await _failed_post(rq, form, dict(answers))
            await _submit(rq, form, dict(answers))
            post_age, twin_age = 15, 13
        subs = _subs(rq, form["id"])
        failed = next(s for s in subs if s.outcome == "retrying")
        twin_row = next(s for s in subs if s.outcome == "created")
        _age_records(rq, a, twin_age)
        _age_row(rq, str(twin_row.id), twin_age)
        _age_row(rq, str(failed.id), post_age)
        counts = _record_counts(rq, a)
        events.clear()
        calls = _break_match(monkeypatch, target)
        assert await _run(rq, a, 1) == "done"
        assert calls == [1]
        row = _q(rq, "SELECT outcome, record_id FROM crm_form_submissions "
                     "WHERE id = CAST(:i AS uuid)", i=str(failed.id))[0]
        assert (row.outcome, row.record_id) == ("duplicate", twin_row.record_id)
        assert _record_counts(rq, a) == counts, "no second record, note or task"
        assert events == []

    async def test_a_try_with_no_twin_makes_the_minimal_record(
            self, rq, deal_ns, monkeypatch, target) -> None:  # noqa: F811
        """The row of the try itself is never its own twin."""
        a = rq.org_a
        form, answers = await _target_form(rq, deal_ns, target)
        with _broken_target(monkeypatch, target):
            await _failed_post(rq, form, dict(answers))
        _break_match(monkeypatch, target)
        assert await _run(rq, a, 1) == "done"
        assert _outcomes(rq, form) == ["needs_fix"]
        assert _made(rq, a, target) == 1


    async def test_the_same_answers_on_a_second_form_are_no_twin(
            self, rq, deal_ns, monkeypatch, target) -> None:  # noqa: F811
        a = rq.org_a
        one, answers = await _target_form(rq, deal_ns, target)
        two, _ = await _target_form(rq, deal_ns, target)
        await _failed_post(rq, one, dict(answers))
        _break_match(monkeypatch, target)
        await _failed_post(rq, two, dict(answers))
        assert _outcomes(rq, two) == ["needs_fix"]
        assert _made(rq, a, target) == 2


@_DB_GATE
class TestTheMinimalTwinOfADeal:

    async def test_a_post_with_no_email_and_no_phone_has_no_twin(
            self, rq, deal_ns, monkeypatch) -> None:  # noqa: F811
        """A publish needs an email or a phone mapping, so the test takes the
        mappings off the stored form, as a broken form reads."""
        a = rq.org_a
        form = await _deal_form(deal_ns, a)
        _exec(rq, "UPDATE crm_forms SET fields = (SELECT jsonb_agg(CASE WHEN f->>'key' IN "
                  "('email', 'phone') THEN f - 'maps_to' ELSE f END ORDER BY n) "
                  "FROM jsonb_array_elements(fields) WITH ORDINALITY AS t(f, n)) "
                  "WHERE id = CAST(:f AS uuid)", f=form["id"])
        await _failed_post(rq, form, dict(DEAL_ASHA))
        _break_match(monkeypatch, "deal")
        await _failed_post(rq, form, dict(DEAL_ASHA))
        assert _outcomes(rq, form) == ["created", "needs_fix"]
        assert _n(rq, "crm_deals", a) == 2

    async def test_a_deal_that_no_form_made_is_no_twin(
            self, rq, deal_ns, monkeypatch) -> None:  # noqa: F811
        a = rq.org_a
        form = await _deal_form(deal_ns, a)
        await _failed_post(rq, form, dict(DEAL_ASHA))
        _exec(rq, "UPDATE crm_deals SET source = 'manual' "
                  "WHERE organization_id = CAST(:o AS uuid)", o=a)
        _break_match(monkeypatch, "deal")
        await _failed_post(rq, form, dict(DEAL_ASHA))
        assert _outcomes(rq, form) == ["created", "needs_fix"]
        assert _n(rq, "crm_deals", a) == 2


@_DB_GATE
class TestTheMinimalTwinOfALead:

    async def test_a_converted_lead_is_no_twin(self, rq, monkeypatch) -> None:
        a = rq.org_a
        form = await _form(rq, a)
        await _failed_post(rq, form, dict(TWIN))
        _exec(rq, "UPDATE crm_leads SET converted_at = now() "
                  "WHERE organization_id = CAST(:o AS uuid)", o=a)
        _break_match(monkeypatch, "lead")
        await _failed_post(rq, form, dict(TWIN))
        assert _outcomes(rq, form) == ["created", "needs_fix"]
        assert _n(rq, "crm_leads", a) == 2

    async def test_a_post_with_no_email_and_no_phone_has_no_twin(self, rq, monkeypatch) -> None:
        """The full write never calls such a post a twin: two visitors can
        send the same name. So the minimal write keeps each one."""
        a = rq.org_a
        form = await _form(rq, a)
        await _failed_post(rq, form, {"first_name": "Mo"})
        _break_match(monkeypatch, "lead")
        await _failed_post(rq, form, {"first_name": "Mo"})
        assert _outcomes(rq, form) == ["created", "needs_fix"]
        assert _n(rq, "crm_leads", a) == 2


@_DB_GATE
class TestTheBinding:

    async def test_the_handler_binds_the_org_of_the_job(self, rq, monkeypatch) -> None:
        """``core.insert_row`` reads the Mirror guard of the BOUND org. The
        test binds no tenant, so only the handler can bind it."""
        from acb_common.db import current_tenant
        from gateway.routes.crm import public_form

        a = rq.org_a
        seen: list[Any] = []
        real = public_form.retry_one

        async def spy(db: Any, org: str, sid: str, *, last: bool) -> Any:
            seen.append(current_tenant())
            return await real(db, org, sid, last=last)

        monkeypatch.setattr(public_form, "retry_one", spy)
        form = await _form(rq, a)
        _break(rq, a)
        await _failed_post(rq, form)
        _mend(rq, a)
        assert await _run(rq, a, 1) == "done"
        assert seen == [a]
