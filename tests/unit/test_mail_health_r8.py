"""DIG-2 — the hourly mail health check, on a real database (R8).

Spec: ``project-docs/specs/email_app_master_plan.md`` §24.2, §24.3 and §24.9
(D254). Code: ``gateway/mail_health.py``.

The R8 tests run on a phase-4 promoted scratch catalog as the role
``acb_app_h3rls``: not the owner, not a superuser and not BYPASSRLS. Org A is
the operator org, with the project that takes the tasks. Org B is a customer
with mailboxes. The tests pass the clock. No test calls a provider.

Run (a private ladder database)::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_mail_health_r8.py -q -rs

Without the database the R8 tests SKIP, and the run reads green. A skip is
not a pass. The hermetic tests at the top run with no database.

**Acceptance (§24.9), one test or more each.** 1 flag off. 2 one task for
each ``file`` finding. 3 a second run files none. 4 a done task files again.
5 a ``log`` class files no task. 6 no mail row changes. 7 no id in a task.
8 one hour gives one job, and two runs at once give one task. 9 the cap.
10 no target. 11 a failed class. 12 decline and snooze. 13 a member cannot
write the source.

**Cost.** The `EXPLAIN (ANALYZE)` of each statement at 80,000 rows is in
§24.3 "The cost" (2026-12-05). The slowest took 105 ms.

**Mutations (R7).** Run on 2026-12-05, each one red.

* M1. ``seed`` drops the ``queue.seen_key`` check -> ``test_8_...``.
* M2. ``_OPEN_SQL`` drops ``created_by`` -> ``test_a_forged_wrapper_...``.
* M3. ``scan`` drops ``db.begin_nested()`` -> ``test_11_...``.
* M4. ``file_findings`` drops the advisory lock -> ``test_8_...`` (3 of 3 runs).
* M5. ``file_findings`` drops the savepoint of a capture -> ``test_one_failed_capture_...``.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings
from fastapi import HTTPException
from gateway import mail_health as mh
from gateway.jobs import worker
from sqlalchemy import text

from tests.unit import _github_r8 as g
from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

NOW = datetime(2026, 12, 5, 10, 7, tzinfo=UTC)
OWNER = "mailhealth@dig2.test"


class _Rec:
    """A logger that keeps each call as (level, event, fields)."""

    def __init__(self) -> None:
        self.lines: list[tuple[str, str, dict[str, Any]]] = []

    def _add(self, level: str, event: str, **kw: Any) -> None:
        self.lines.append((level, event, kw))

    def info(self, event: str, **kw: Any) -> None:
        self._add("info", event, **kw)

    def warning(self, event: str, **kw: Any) -> None:
        self._add("warning", event, **kw)

    def events(self, name: str) -> list[dict[str, Any]]:
        return [kw for _, e, kw in self.lines if e == name]


# ══ Hermetic ════════════════════════════════════════════════════════════════


def test_the_severity_table_of_section_24_2() -> None:
    for klass in ("no_date", "no_sender", "empty_shell"):
        for provider in ("microsoft", "gmail", "imap"):
            assert mh.severity(klass, provider) == mh.FILE
    for klass in ("bad_id_form", "duplicate"):
        assert mh.severity(klass, "microsoft") == mh.FILE
        assert mh.severity(klass, "gmail") == mh.LOG
        assert mh.severity(klass, "imap") == mh.LOG
    for provider in ("microsoft", "gmail", "imap"):
        assert mh.severity("folder_key", provider) == mh.LOG
    assert [k for k, _ in mh.CHECKS] == list(mh.RULES)


def test_the_flag_and_the_target_fail_closed(monkeypatch) -> None:
    s = get_settings()
    org = str(uuid.uuid4())
    monkeypatch.setattr(s, "mail_health_orgs", "", raising=False)
    assert not mh.org_enabled(org)
    monkeypatch.setattr(s, "mail_health_orgs", f" {org.upper()} , other", raising=False)
    assert mh.org_enabled(org) and not mh.org_enabled(str(uuid.uuid4()))
    monkeypatch.setattr(s, "mail_health_orgs", "*", raising=False)
    assert mh.org_enabled(org) and not mh.org_enabled("")
    for o, p in (("", ""), (org, ""), ("", org), ("not-a-uuid", org)):
        monkeypatch.setattr(s, "mail_health_org_id", o, raising=False)
        monkeypatch.setattr(s, "mail_health_project_id", p, raising=False)
        assert mh.target() is None
    monkeypatch.setattr(s, "mail_health_org_id", org, raising=False)
    monkeypatch.setattr(s, "mail_health_project_id", org, raising=False)
    assert mh.target() == mh.Target(org=org, project=org)


def test_the_job_is_a_detached_idempotent_write_with_a_policy() -> None:
    entry = worker._HANDLERS[mh.KIND]
    assert entry.mode == "detached" and entry.idempotent
    assert entry.effect == "write" and entry.policy == mh.POLICY
    assert mh.seed in worker.seed_hooks


def test_the_hour_key_holds_one_hour() -> None:
    assert mh.hour_key(NOW) == "mail_health:2026-12-05T10"
    assert mh.hour_key(NOW.replace(minute=59)) == mh.hour_key(NOW.replace(minute=0))


def test_with_the_flag_off_the_seed_and_the_run_read_nothing(monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "mail_health_orgs", "", raising=False)

    def boom(*_a: Any, **_k: Any) -> Any:
        raise AssertionError("no session with the flag off")

    monkeypatch.setattr(mh, "tenant_session", boom)
    monkeypatch.setattr(mh, "scan", boom)
    org = str(uuid.uuid4())
    asyncio.run(mh.seed(org, NOW))
    assert asyncio.run(mh.check_org(org, NOW)) is None


def test_a_task_names_no_id_and_no_mail_field() -> None:
    org, account, row = (str(uuid.uuid4()) for _ in range(3))
    f = mh.Finding(account, "microsoft", "no_date", 3, [row])
    ref = mh.finding_ref(org, account, "no_date")
    words = mh.task_title(f) + mh.task_description(f, ref, NOW)
    for value in (org, account, row):
        assert value not in words
    assert ref in words and len(ref) == 32


class _PgError(Exception):
    def __init__(self, sqlstate: str, message: str) -> None:
        super().__init__(message)
        self.sqlstate = sqlstate


class _Wrapper(Exception):
    def __init__(self, orig: BaseException) -> None:
        super().__init__("wrapped")
        self.orig = orig


def test_only_a_statement_timeout_counts_as_a_timeout() -> None:
    timeout = _PgError("57014", "canceling statement due to statement timeout")
    operator = _PgError("57014", "canceling statement due to user request")
    assert mh._timed_out(timeout) is True
    assert mh._timed_out(_Wrapper(timeout)) is True
    assert mh._timed_out(operator) is False
    assert mh._timed_out(_Wrapper(operator)) is False
    assert mh._timed_out(_PgError("42703", "statement timeout")) is False


def test_a_member_cannot_capture_the_source_mail_health() -> None:
    from gateway.routes.projects import intake

    assert "mail_health" in intake.SERVER_INTAKE_SOURCES
    payload = intake.IntakeIn(title="x", project_id=str(uuid.uuid4()), source="Mail_Health")
    with pytest.raises(HTTPException) as err:
        asyncio.run(intake.capture_intake(payload, g.user(OWNER, str(uuid.uuid4()))))
    assert err.value.status_code == 422


# ══ R8: a real database ═════════════════════════════════════════════════════


@dataclass
class W:
    p: Any
    a: str
    b: str
    project: str
    lanes: dict[str, str]
    log: _Rec
    events: list[dict[str, Any]] = field(default_factory=list)
    accounts: dict[str, str] = field(default_factory=dict)


@pytest.fixture
def world(promoted, app_engine, monkeypatch):  # noqa: F811
    p = promoted
    project, lanes = seed_health_project(p, p.org_a)
    w = W(p=p, a=p.org_a, b=p.org_b, project=project, lanes=lanes, log=_Rec())
    with p.admin_engine.begin() as c:
        c.execute(text("DELETE FROM jobs"))
        c.execute(text("DELETE FROM email_accounts WHERE organization_id = CAST(:o AS uuid)"),
                  {"o": w.b})
    s = get_settings()
    monkeypatch.setattr(s, "mail_health_orgs", w.b, raising=False)
    monkeypatch.setattr(s, "mail_health_org_id", w.a, raising=False)
    monkeypatch.setattr(s, "mail_health_project_id", project, raising=False)
    monkeypatch.setattr(mh, "_log", w.log)

    async def record(name: str, payload: dict[str, Any]) -> None:
        w.events.append({"name": name, **payload})

    from gateway.routes.projects import core

    monkeypatch.setattr(core, "emit", record)
    yield w
    with p.admin_engine.begin() as c:
        c.execute(text("DELETE FROM jobs"))
        c.execute(text("DELETE FROM email_accounts WHERE organization_id = CAST(:o AS uuid)"),
                  {"o": w.b})


def seed_health_project(p: Any, org: str) -> tuple[str, dict[str, str]]:
    """The operator project: a child of a space, because a space holds no
    task (``assert_holds_tasks``), with its lanes by category."""
    space, _ = g.seed_project(p, org, OWNER, lanes=(("To do", "todo"),))
    project = str(uuid.uuid4())
    lanes: dict[str, str] = {}
    with p.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO pm_projects (id, organization_id, name, created_by, owns_statuses, "
            "parent_project_id) VALUES (:id, :o, 'Mail health', :e, true, :parent)"),
            {"id": project, "o": org, "e": OWNER, "parent": space})
        for position, (name, category) in enumerate((
                ("Triage", "triage"), ("To do", "todo"), ("Done", "done"),
                ("Cancelled", "cancelled"))):
            lanes[category] = str(uuid.uuid4())
            c.execute(text(
                "INSERT INTO pm_task_statuses (id, organization_id, project_id, name, "
                "category, position) VALUES (:id, :o, :p, :n, :c, :pos)"),
                {"id": lanes[category], "o": org, "p": project, "n": name, "c": category,
                 "pos": (position + 1) * 10})
    return project, lanes


def _run(w: W, fn: Callable[[], Awaitable[Any]]) -> Any:
    async def go() -> Any:
        async with tenant_engine_scope(g.app_dsn(w.p)):
            return await fn()
    return asyncio.run(go())


def _check(w: W) -> Any:
    return _run(w, lambda: mh.check_org(w.b, NOW))


def _account(w: W, name: str, provider: str = "microsoft") -> str:
    with w.p.admin_engine.begin() as c:
        aid = str(c.execute(text(
            "INSERT INTO email_accounts (user_id, provider, email_address, "
            "credentials_encrypted, initial_sync_done, organization_id) "
            "VALUES (:u, :prov, :m, 'x', true, CAST(:o AS uuid)) RETURNING id"),
            {"u": OWNER, "prov": provider, "m": f"{name}-{uuid.uuid4().hex[:6]}@dig2.test",
             "o": w.b}).scalar_one())
    w.accounts[name] = aid
    return aid


def _mail(w: W, account: str, *, pmid: str | None = None, folder: str = "inbox",
          sender: str | None = "a@dig2.test", subject: str | None = "Hello",
          body: str | None = "Body", imid: str | None = "auto",
          received: datetime | None = NOW) -> str:
    if imid == "auto":
        imid = f"<{uuid.uuid4().hex}@dig2.test>"
    with w.p.admin_engine.begin() as c:
        return str(c.execute(text(
            "INSERT INTO email_messages (account_id, provider_message_id, folder, "
            "from_address, to_addresses, subject, body_text, snippet, received_at, "
            "internet_message_id, organization_id) VALUES (CAST(:a AS uuid), :pm, :f, "
            "CAST(:frm AS jsonb), '[]'::jsonb, :s, :b, :b, :at, :imid, CAST(:o AS uuid)) "
            "RETURNING id"),
            {"a": account, "pm": pmid or f"AAMk{uuid.uuid4().hex}", "f": folder,
             "frm": json.dumps({"name": "", "email": sender or ""}), "s": subject,
             "b": body, "at": received, "imid": imid, "o": w.b}).scalar_one())


def _tasks(w: W) -> list[Any]:
    return g.rows(w.p, (
        "SELECT t.id, t.title, t.description, t.task_number, t.status_id, t.created_by, "
        "i.source, i.source_ref, i.created_by AS wrapper_by FROM pm_intake i "
        "JOIN pm_tasks t ON t.id = i.task_id WHERE t.project_id = CAST(:proj AS uuid) "
        "ORDER BY t.task_number"), proj=w.project)


def _refs(w: W, pairs: list[tuple[str, str]]) -> set[str]:
    return {mh.finding_ref(w.b, w.accounts[name], klass) for name, klass in pairs}


def _seed_file_classes(w: W) -> set[str]:
    """One mailbox for each shape of §24.2. Answers the refs that must file."""
    _mail(w, _account(w, "nodate"), received=None)
    a = _account(w, "nosender")
    _mail(w, a, sender=None)
    _mail(w, a, sender=None, folder="Drafts")  # a draft: not a no_sender row
    # DIG-7a (task 5258): the CHECK of migration 640 refuses an empty shell
    # unless its id has the EWS form (exemption E). So the shell gets such an
    # id, as each shell left on production has, and it also breaks bad_id_form.
    _mail(w, _account(w, "shell"), pmid=f"AAMk{uuid.uuid4().hex}/a+b=", sender=None,
          subject="(no subject)", body=None, imid=None, received=None)
    a = _account(w, "badid")
    _mail(w, a, pmid="AAMkQ/x+y")
    _mail(w, a, pmid="AAMkQ-x_y")  # the translate twin
    a = _account(w, "dupmid")
    _mail(w, a, imid="<same@dig2.test>")
    _mail(w, a, imid="<same@dig2.test>", folder="INBOX")  # one folder kind
    return _refs(w, [("nodate", "no_date"), ("nosender", "no_sender"),
                     ("shell", "no_date"), ("shell", "no_sender"), ("shell", "empty_shell"),
                     ("shell", "bad_id_form"),
                     ("badid", "bad_id_form"), ("badid", "duplicate"),
                     ("dupmid", "duplicate")])


def _table_hash(w: W) -> str:
    rows = g.rows(w.p, "SELECT * FROM email_messages WHERE organization_id = CAST(:o AS uuid) "
                  "ORDER BY id", o=w.b)
    return hashlib.sha256(repr([tuple(r) for r in rows]).encode()).hexdigest()


@_DB_GATE
def test_2_each_file_class_files_one_task_and_6_no_mail_row_changes(world) -> None:
    w = world
    expected = _seed_file_classes(w)
    before = _table_hash(w)
    result = _check(w)
    tasks = _tasks(w)
    assert {t.source_ref for t in tasks} == expected
    assert result.filed == len(expected) == len(tasks)
    for t in tasks:
        assert t.source == "mail_health" and t.wrapper_by == mh.ACTOR
        assert t.created_by == mh.ACTOR and str(t.status_id) == w.lanes["triage"]
    assert [e["name"] for e in w.events] == ["pm.intake.captured"] * len(tasks)
    assert {e["project_id"] for e in w.events} == {w.project}
    assert _table_hash(w) == before


@_DB_GATE
def test_3_a_second_run_files_no_task(world) -> None:
    w = world
    expected = _seed_file_classes(w)
    _check(w)
    result = _check(w)
    assert result.filed == 0 and result.open == len(expected)
    assert len(_tasks(w)) == len(expected)
    assert len(w.log.events("mail_health.finding_open")) == len(expected)


@_DB_GATE
def test_4_a_task_moved_to_done_files_again(world) -> None:
    w = world
    _mail(w, _account(w, "nodate"), received=None)
    _check(w)
    (first,) = _tasks(w)
    with w.p.admin_engine.begin() as c:
        c.execute(text("UPDATE pm_tasks SET status_id = :s WHERE id = :t"),
                  {"s": w.lanes["done"], "t": first.id})
    assert _check(w).filed == 1
    assert len({t.source_ref for t in _tasks(w)}) == 1 and len(_tasks(w)) == 2


@_DB_GATE
def test_5_a_log_class_files_no_task_and_writes_its_line(world) -> None:
    w = world
    _mail(w, _account(w, "gmail", provider="gmail"), pmid="NOT-HEX")
    _mail(w, _account(w, "imapcase", provider="imap"), pmid="77", folder="INBOX")
    _check(w)
    assert _tasks(w) == []
    found = {(f["class"], f["severity"]) for f in w.log.events("mail_health.finding")}
    assert ("bad_id_form", mh.LOG) in found and ("folder_key", mh.LOG) in found


@_DB_GATE
def test_7_a_filed_task_holds_no_id_and_no_mail_field(world) -> None:
    w = world
    a = _account(w, "nosender")
    row = _mail(w, a, sender=None, subject="Secret plan Zeta", body="Body Omega")
    _check(w)
    (t,) = _tasks(w)
    words = f"{t.title}\n{t.description}"
    for value in (w.b, a, row, "Secret plan Zeta", "Body Omega", "dig2.test"):
        assert value not in words
    (line,) = w.log.events("mail_health.finding")
    assert line["account"] == a and line["org"] == w.b and row in line["sample"]
    assert "Zeta" not in repr(w.log.lines)


@_DB_GATE
def test_8_one_job_each_hour_and_two_runs_at_once_file_one_task(world) -> None:
    w = world
    _mail(w, _account(w, "nodate"), received=None)

    def jobs() -> int:
        return int(g.scalar(w.p, "SELECT count(*) FROM jobs WHERE kind = :k "
                            "AND organization_id = CAST(:o AS uuid)", k=mh.KIND, o=w.b))

    _run(w, lambda: mh.seed(w.b, NOW))
    with w.p.admin_engine.begin() as c:  # the first job of the hour finished
        c.execute(text("UPDATE jobs SET state = 'done' WHERE kind = :k"), {"k": mh.KIND})
    _run(w, lambda: mh.seed(w.b, NOW.replace(minute=22)))
    _run(w, lambda: mh.seed(w.b, NOW.replace(minute=52)))
    assert jobs() == 1
    _run(w, lambda: mh.seed(w.b, NOW.replace(hour=11, minute=1)))
    assert jobs() == 2

    async def both() -> Any:
        return await asyncio.gather(mh.check_org(w.b, NOW), mh.check_org(w.b, NOW))

    _run(w, both)
    assert len(_tasks(w)) == 1


@_DB_GATE
def test_9_one_run_files_at_most_ten_tasks(world) -> None:
    w = world
    for n in range(mh.MAX_NEW_TASKS + 1):
        _mail(w, _account(w, f"cap{n}"), received=None)
    result = _check(w)
    assert result.filed == mh.MAX_NEW_TASKS and result.skipped == 1
    assert len(_tasks(w)) == mh.MAX_NEW_TASKS
    assert w.log.events("mail_health.cap") == [{"filed": 10, "skipped": 1}]


@_DB_GATE
def test_10_no_target_files_nothing(world, monkeypatch) -> None:
    w = world
    _mail(w, _account(w, "nodate"), received=None)
    monkeypatch.setattr(get_settings(), "mail_health_project_id", "", raising=False)
    assert _check(w) is None
    assert w.log.events("mail_health.no_target") == [{"reason": "unset"}]
    other, _ = seed_health_project(w.p, w.b)  # a project of another org
    monkeypatch.setattr(get_settings(), "mail_health_project_id", other, raising=False)
    result = _check(w)
    assert result.refused == "missing" and result.filed == 0
    assert _tasks(w) == []
    assert int(g.scalar(w.p, "SELECT count(*) FROM pm_tasks WHERE project_id = "
                        "CAST(:proj AS uuid)", proj=other)) == 0


@_DB_GATE
def test_11_a_class_that_times_out_lets_the_others_file(world, monkeypatch) -> None:
    w = world
    _mail(w, _account(w, "nodate"), received=None)

    async def slow(db: Any, _ctx: Any) -> list[Any]:
        await db.execute(text("SELECT pg_sleep(2)"))
        return []

    monkeypatch.setattr(mh, "STATEMENT_TIMEOUT_MS", 200)
    monkeypatch.setattr(mh, "CHECKS", (("slow", slow), *mh.CHECKS))
    assert _check(w).filed == 1
    (failed,) = w.log.events("mail_health.class_failed")
    assert failed["class"] == "slow" and failed["timeout"] is True


@_DB_GATE
def test_a_class_past_the_slow_mark_logs_its_time_and_a_plain_error_is_no_timeout(
        world, monkeypatch) -> None:
    w = world
    _mail(w, _account(w, "nodate"), received=None)

    async def sleepy(db: Any, _ctx: Any) -> list[Any]:
        await db.execute(text("SELECT pg_sleep(0.05)"))
        return []

    async def broken(db: Any, _ctx: Any) -> list[Any]:
        await db.execute(text("SELECT no_such_column FROM email_messages"))
        return []

    monkeypatch.setattr(mh, "SLOW_MS", 10)
    monkeypatch.setattr(mh, "CHECKS", (("sleepy", sleepy), ("broken", broken), *mh.CHECKS))
    assert _check(w).filed == 1
    assert "sleepy" in {f["class"] for f in w.log.events("mail_health.class_slow")}
    assert all(f["ms"] > 10 for f in w.log.events("mail_health.class_slow"))
    (failed,) = w.log.events("mail_health.class_failed")
    assert failed["class"] == "broken" and failed["timeout"] is False


@_DB_GATE
def test_12_a_declined_task_files_again_and_a_snoozed_one_does_not(world) -> None:
    w = world
    _mail(w, _account(w, "nodate"), received=None)
    _check(w)
    (first,) = _tasks(w)
    with w.p.admin_engine.begin() as c:
        c.execute(text("UPDATE pm_intake SET status = 'snoozed', "
                       "snoozed_until = now() + interval '7 days' WHERE task_id = :t"),
                  {"t": first.id})
    assert _check(w).filed == 0
    with w.p.admin_engine.begin() as c:  # a decline archives the task
        c.execute(text("UPDATE pm_intake SET status = 'declined', snoozed_until = NULL "
                       "WHERE task_id = :t"), {"t": first.id})
        c.execute(text("UPDATE pm_tasks SET archived_at = now() WHERE id = :t"),
                  {"t": first.id})
    assert _check(w).filed == 1
    assert len(_tasks(w)) == 2


@_DB_GATE
def test_a_forged_wrapper_of_another_author_does_not_hide_a_finding(world) -> None:
    """The dedupe reads ``created_by``, so a wrapper of a member with the same
    source and ref (a write before SERVER_INTAKE_SOURCES held the source)
    hides nothing."""
    w = world
    a = _account(w, "nodate")
    _mail(w, a, received=None)
    task = g.seed_task(w.p, w.a, OWNER, project=w.project, lanes=w.lanes)
    with w.p.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO pm_intake (task_id, status, source, source_ref, created_by, "
            "organization_id) VALUES (:t, 'pending', 'mail_health', :r, :e, CAST(:o AS uuid))"),
            {"t": task, "r": mh.finding_ref(w.b, a, "no_date"), "e": OWNER, "o": w.a})
    assert _check(w).filed == 1


@_DB_GATE
def test_a_mailbox_of_drafts_with_no_sender_files_nothing(world) -> None:
    w = world
    a = _account(w, "drafts")
    _mail(w, a, sender=None, folder="drafts")
    _mail(w, a, sender=None, folder="Drafts")
    _check(w)
    assert _tasks(w) == []
    assert not [f for f in w.log.events("mail_health.finding") if f["class"] == "no_sender"]


@_DB_GATE
def test_one_message_id_in_two_folder_kinds_is_no_duplicate(world) -> None:
    w = world
    a = _account(w, "twofolders")
    _mail(w, a, imid="<one@dig2.test>", folder="inbox")
    _mail(w, a, imid="<one@dig2.test>", folder="sent")
    _check(w)
    assert _tasks(w) == []
    assert not w.log.events("mail_health.finding")


@_DB_GATE
def test_the_worker_claims_the_seeded_job_and_settles_it_done(world) -> None:
    w = world
    _mail(w, _account(w, "nodate"), received=None)

    async def go() -> Any:
        await mh.seed(w.b, NOW)
        token = mh.bind_tenant(w.b)
        try:
            return await worker.run_one(w.b, NOW)
        finally:
            mh.release_tenant(token)

    assert _run(w, go) == "done"
    assert len(_tasks(w)) == 1
    assert g.scalar(w.p, "SELECT state FROM jobs WHERE kind = :k", k=mh.KIND) == "done"


@_DB_GATE
def test_a_failed_folder_read_skips_its_classes_and_the_rest_still_file(world, monkeypatch) -> None:
    w = world
    _mail(w, _account(w, "nodate"), received=None)
    monkeypatch.setattr(mh, "_FOLDERS_SQL", "SELECT no_such_column FROM email_messages")
    assert _check(w).filed == 1
    assert [f["class"] for f in w.log.events("mail_health.class_failed")] == ["folders"]
    skipped = {f["class"] for f in w.log.events("mail_health.class_skipped")}
    assert skipped == {"no_sender", "folder_key"}


@_DB_GATE
def test_a_slow_folder_read_logs_its_time(world, monkeypatch) -> None:
    w = world
    _mail(w, _account(w, "nodate"), received=None)
    slow = f"SELECT q.* FROM ({mh._FOLDERS_SQL}) q CROSS JOIN pg_sleep(0.05)"
    monkeypatch.setattr(mh, "_FOLDERS_SQL", slow)
    monkeypatch.setattr(mh, "SLOW_MS", 10)
    assert _check(w).filed == 1
    assert not w.log.events("mail_health.class_failed")
    folders = [f for f in w.log.events("mail_health.class_slow") if f["class"] == "folders"]
    assert len(folders) == 1 and folders[0]["ms"] > 10


@_DB_GATE
def test_one_failed_capture_does_not_hide_the_other_findings(world, monkeypatch) -> None:
    w = world
    for n in range(3):
        _mail(w, _account(w, f"cap{n}"), received=None)
    from gateway.routes.projects import intake

    real = intake.capture_task_in
    calls = {"n": 0}

    async def flaky(db: Any, **kw: Any) -> Any:
        calls["n"] += 1
        if calls["n"] == 2:
            await db.execute(text("SELECT 1/0"))
        return await real(db, **kw)

    monkeypatch.setattr(intake, "capture_task_in", flaky)
    result = _check(w)
    assert result.filed == 2 and result.failed == 1
    assert len(_tasks(w)) == 2
    assert len(w.log.events("mail_health.capture_failed")) == 1
