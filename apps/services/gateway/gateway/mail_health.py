"""The hourly mail health check (DIG-2, task 5253, D254).

Spec: ``project-docs/specs/email_app_master_plan.md`` §24.2, §24.3 and §24.9.
Fence: ``tests/unit/test_mail_health_r8.py`` (R8).

**The writer.** :func:`seed` is a hook of ``worker.seed_hooks``. For an org in
``MAIL_HEALTH_ORGS`` it enqueues one :data:`KIND` job for each UTC hour. The
queue dedupes a key only while its job is live, so the seed asks
``queue.seen_key`` first, as ``connections/profile_job.seed_week`` does. It
starts no loop and no scheduler.

**The read.** :func:`scan` reads each class of :data:`CHECKS` inside
``tenant_session(org)``, so RLS binds each statement (R5). Each class runs in
its own savepoint, because a caught error aborts the transaction (H-249). Each
statement has a timeout of :data:`STATEMENT_TIMEOUT_MS`. One run reads at most
:data:`MAX_MAILBOXES` mailboxes. The job never changes a mail row.

**The task.** A finding of a ``file`` class files one triage task in the
operator project (``MAIL_HEALTH_ORG_ID``, ``MAIL_HEALTH_PROJECT_ID``) through
the one capture core ``intake.capture_task_in``. With either setting empty,
the job files nothing and logs ``mail_health.no_target``. There is no fallback
to another org. The write runs in ``tenant_session(<operator org>)`` with the
operator org bound, as ``github_issues.reconcile_org`` binds its org.

**What crosses the tenant boundary (D225 shape, DIG-Q1).** The task holds the
class, the provider, the count, the date and the ``ref``. It holds no org id,
mailbox id, row id or mail field. The log line holds the ids beside the same
``ref``. No mail field reaches the log either.

**One task for each (org, mailbox, class).** An advisory lock on the ``ref``,
then a read of an open wrapper with ``source='mail_health'``, that ``ref`` and
``created_by='system:mail_health'``. A member cannot write that source
(``intake.SERVER_INTAKE_SOURCES``). A declined task is archived, so the next
run files again. A snoozed wrapper keeps its task open, so it files nothing.
"""

from __future__ import annotations

import hashlib
import time
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from acb_common import get_logger, get_settings
from acb_common.db import bind_tenant, release_tenant, tenant_session
from email_ingestion.providers.base import canonical_folder
from sqlalchemy import text

from gateway.jobs import queue, worker

_log = get_logger("gateway.mail_health")

KIND = "mail_health.check"
#: The policy of the ``write`` effect (BR-7a).
POLICY = (
    "D254: files at most 10 triage tasks a run, one for each (org, mailbox, "
    "class), in the operator project MAIL_HEALTH_PROJECT_ID of "
    "MAIL_HEALTH_ORG_ID, through intake.capture_task_in. No org id, mailbox id, "
    "row id or mail field enters a task. It never changes a mail row."
)
ACTOR = "system:mail_health"
SOURCE = "mail_health"
#: The most mailboxes one run reads (§24.3 step 2).
MAX_MAILBOXES = 200
#: The most new tasks one run files (§24.3).
MAX_NEW_TASKS = 10
#: The timeout of each statement, in milliseconds (§24.3 step 2).
STATEMENT_TIMEOUT_MS = 10_000
#: A class that runs longer logs ``mail_health.class_slow``: the trigger to
#: weigh a partial index (§24.3 "The cost").
SLOW_MS = 1_000
#: The SQLSTATE of a statement that ``statement_timeout`` cancelled.
_QUERY_CANCELED = "57014"
# The message of a cancel by statement_timeout. An operator cancel says
# "canceling statement due to user request" under the same SQLSTATE.
_TIMEOUT_MESSAGE = "statement timeout"
#: The sample row ids of one finding, in the log only.
SAMPLES = 5
#: The most rows that the duplicate read takes for one run.
DUPLICATE_ROWS = 5_000
#: The section that a task links to.
SPEC = "project-docs/specs/email_app_master_plan.md §24"

FILE = "file"
LOG = "log"


def _now() -> datetime:
    """The one clock of this module. A test passes ``now`` instead."""
    return datetime.now(UTC)


def _uuid(value: object) -> str:
    raw = str(value or "").strip().lower()
    try:
        return str(uuid.UUID(raw)) if raw else ""
    except ValueError:
        return ""


# ── The flag and the settings ───────────────────────────────────────────────


def health_orgs() -> frozenset[str]:
    """The org ids of ``MAIL_HEALTH_ORGS``, trimmed and in lower case, or
    ``{"*"}``. The ONE reader of the flag. Empty is off, the default. A SIGHUP
    reload applies a change, because each call reads the settings again."""
    raw = str(getattr(get_settings(), "mail_health_orgs", "") or "")
    return frozenset(p.strip().lower() for p in raw.split(",") if p.strip())


def org_enabled(org: object) -> bool:
    """True when ``MAIL_HEALTH_ORGS`` lists *org*, or holds ``*``."""
    orgs = health_orgs()
    key = str(org or "").strip().lower()
    return bool(key) and ("*" in orgs or key in orgs)


@dataclass(frozen=True)
class Target:
    """The operator org and project that take the tasks."""

    org: str
    project: str


def target() -> Target | None:
    """The target of the tasks, or None when ``MAIL_HEALTH_ORG_ID`` or
    ``MAIL_HEALTH_PROJECT_ID`` is empty or not a UUID. The ONE reader of the
    two settings. None files no task: no fallback to another org."""
    s = get_settings()
    org = _uuid(getattr(s, "mail_health_org_id", ""))
    project = _uuid(getattr(s, "mail_health_project_id", ""))
    if not org or not project:
        return None
    return Target(org=org, project=project)


# ── The classes (§24.2) ─────────────────────────────────────────────────────


@dataclass
class Finding:
    """The broken rows of one class in one mailbox."""

    account_id: str
    provider: str
    klass: str
    count: int
    samples: list[str] = field(default_factory=list)

    @property
    def severity(self) -> str:
        return severity(self.klass, self.provider)


def severity(klass: str, provider: str) -> str:
    """``file`` or ``log`` for *klass* on *provider* (§24.2). A ``log`` class
    becomes ``file`` only by an edit of the table in the spec."""
    if klass == "folder_key":
        return LOG
    if klass in ("bad_id_form", "duplicate"):
        return FILE if provider == "microsoft" else LOG
    return FILE


#: The rule of each class, in the words of a task.
RULES: dict[str, str] = {
    "no_date": "Each row has a date: the received time, or the last change of a draft.",
    "no_sender": "Each row that is not a draft has a sender address.",
    "empty_shell": "No row is empty in every field.",
    "bad_id_form": "The provider message id has the form of its provider.",
    "duplicate": "One message has one row in one folder.",
    "folder_key": "The stored folder is a canonical key.",
}


@dataclass
class _Ctx:
    """What one scan knows before the class reads: the mailboxes and the
    stored folders with their row counts."""

    ids: list[str]
    providers: dict[str, str]
    #: None when the folder read failed. The classes that need it then skip.
    folders: list[tuple[str, str, int]] | None

    def draft_pairs(self) -> tuple[list[str], list[str]]:
        """The (account, folder) pairs whose folder maps to ``drafts``."""
        pairs = [(a, f) for a, f, _ in self.folders or () if canonical_folder(f) == "drafts"]
        return [a for a, _ in pairs], [f for _, f in pairs]


_ACCOUNTS_SQL = (
    "SELECT id, provider FROM email_accounts ORDER BY id LIMIT :cap"
)
_FOLDERS_SQL = (
    "SELECT account_id, folder, count(*) AS n FROM email_messages "
    "WHERE account_id = ANY(CAST(:ids AS uuid[])) GROUP BY account_id, folder"
)
_AGG = (
    "SELECT m.account_id, count(*) AS n, "
    f"(array_agg(m.id ORDER BY m.id))[1:{SAMPLES}] AS sample "
    "FROM email_messages m "
)
_NO_DATE_SQL = (
    _AGG + "WHERE m.account_id = ANY(CAST(:ids AS uuid[])) AND m.received_at IS NULL "
    "GROUP BY m.account_id"
)
_NO_SENDER_SQL = (
    _AGG + "WHERE m.account_id = ANY(CAST(:ids AS uuid[])) "
    "AND coalesce(m.from_address->>'email', '') = '' "
    "AND NOT EXISTS (SELECT 1 FROM unnest(CAST(:da AS uuid[]), CAST(:df AS text[])) "
    "AS d(a, f) WHERE d.a = m.account_id AND d.f = m.folder) "
    "GROUP BY m.account_id"
)
_EMPTY_SHELL_SQL = (
    _AGG + "WHERE m.account_id = ANY(CAST(:ids AS uuid[])) "
    "AND m.received_at IS NULL AND m.internet_message_id IS NULL "
    "AND coalesce(m.subject, '') IN ('', '(no subject)') "
    "AND coalesce(m.body_text, '') = '' AND coalesce(m.body_html, '') = '' "
    "AND coalesce(m.snippet, '') = '' "
    "GROUP BY m.account_id"
)
_BAD_ID_SQL = (
    _AGG + "JOIN email_accounts a ON a.id = m.account_id "
    "WHERE m.account_id = ANY(CAST(:ids AS uuid[])) AND ("
    "(a.provider = 'microsoft' AND m.provider_message_id ~ '[/+]') OR "
    "(a.provider = 'gmail' AND m.provider_message_id !~ '^[0-9a-f]+$') OR "
    "(a.provider = 'imap' AND m.provider_message_id !~ '^(.+:)?[0-9]+$')) "
    "GROUP BY m.account_id"
)
#: Rule (a): the rows of the accounts that hold one Message-ID more than once.
#: Python then groups them by folder kind.
_DUP_MID_SQL = (
    "WITH d AS (SELECT account_id, internet_message_id FROM email_messages "
    "WHERE account_id = ANY(CAST(:ids AS uuid[])) AND internet_message_id IS NOT NULL "
    "GROUP BY account_id, internet_message_id HAVING count(*) > 1) "
    "SELECT m.account_id, m.folder, m.internet_message_id, m.id FROM email_messages m "
    "JOIN d ON d.account_id = m.account_id "
    "AND d.internet_message_id = m.internet_message_id "
    "ORDER BY m.account_id, m.id LIMIT :cap"
)
#: Rule (b): a Microsoft row whose id with ``/+`` translated names another row.
_DUP_TWIN_SQL = (
    "SELECT m.account_id, m.id FROM email_messages m "
    "JOIN email_accounts a ON a.id = m.account_id "
    "WHERE m.account_id = ANY(CAST(:ids AS uuid[])) AND a.provider = 'microsoft' "
    "AND m.provider_message_id ~ '[/+]' AND EXISTS (SELECT 1 FROM email_messages t "
    "WHERE t.account_id = m.account_id "
    "AND t.provider_message_id = translate(m.provider_message_id, '/+', '-_')) "
    "ORDER BY m.account_id, m.id LIMIT :cap"
)


class _NeedsFolders(Exception):
    """A class that needs the folder read, after that read failed."""


async def _agg(db: Any, ctx: _Ctx, klass: str, sql: str,
               extra: dict[str, Any] | None = None) -> list[Finding]:
    rows = (await db.execute(text(sql), {"ids": ctx.ids, **(extra or {})})).fetchall()
    return [Finding(str(r.account_id), ctx.providers.get(str(r.account_id), ""), klass,
                    int(r.n), [str(x) for x in (r.sample or [])]) for r in rows]


async def _no_date(db: Any, ctx: _Ctx) -> list[Finding]:
    return await _agg(db, ctx, "no_date", _NO_DATE_SQL)


async def _no_sender(db: Any, ctx: _Ctx) -> list[Finding]:
    if ctx.folders is None:  # no draft list: a draft would read as broken
        raise _NeedsFolders
    da, df = ctx.draft_pairs()
    return await _agg(db, ctx, "no_sender", _NO_SENDER_SQL, {"da": da, "df": df})


async def _empty_shell(db: Any, ctx: _Ctx) -> list[Finding]:
    return await _agg(db, ctx, "empty_shell", _EMPTY_SHELL_SQL)


async def _bad_id_form(db: Any, ctx: _Ctx) -> list[Finding]:
    return await _agg(db, ctx, "bad_id_form", _BAD_ID_SQL)


async def _duplicate(db: Any, ctx: _Ctx) -> list[Finding]:
    groups: dict[tuple[str, str, str], list[str]] = {}
    rows = (await db.execute(text(_DUP_MID_SQL),
                             {"ids": ctx.ids, "cap": DUPLICATE_ROWS})).fetchall()
    if len(rows) >= DUPLICATE_ROWS:
        # The count of this run is a lower bound, and later mailboxes drop out.
        _log.warning("mail_health.duplicate_cap", rows=len(rows))
    for r in rows:
        key = (str(r.account_id), canonical_folder(r.folder), str(r.internet_message_id))
        groups.setdefault(key, []).append(str(r.id))
    broken: dict[str, set[str]] = {}
    for (account, _kind, _mid), ids in groups.items():
        if len(ids) > 1:
            broken.setdefault(account, set()).update(ids)
    for r in (await db.execute(text(_DUP_TWIN_SQL),
                               {"ids": ctx.ids, "cap": DUPLICATE_ROWS})).fetchall():
        broken.setdefault(str(r.account_id), set()).add(str(r.id))
    return [Finding(a, ctx.providers.get(a, ""), "duplicate", len(ids), sorted(ids)[:SAMPLES])
            for a, ids in sorted(broken.items())]


async def _folder_key(db: Any, ctx: _Ctx) -> list[Finding]:
    if ctx.folders is None:
        raise _NeedsFolders
    counts: dict[str, int] = {}
    for account, folder, n in ctx.folders:
        if folder != canonical_folder(folder):
            counts[account] = counts.get(account, 0) + n
    return [Finding(a, ctx.providers.get(a, ""), "folder_key", n)
            for a, n in sorted(counts.items())]


#: One entry for each class of §24.2: its key and its read. DIG-6 extends this
#: list to the other synced stores.
CHECKS: tuple[tuple[str, Callable[[Any, _Ctx], Awaitable[list[Finding]]]], ...] = (
    ("no_date", _no_date),
    ("no_sender", _no_sender),
    ("empty_shell", _empty_shell),
    ("bad_id_form", _bad_id_form),
    ("duplicate", _duplicate),
    ("folder_key", _folder_key),
)


async def scan(org: str) -> list[Finding]:
    """Read each class of :data:`CHECKS` for the mailboxes of *org*. A class
    that fails logs ``mail_health.class_failed``, and the other classes still
    run. Reads only."""
    findings: list[Finding] = []
    async with tenant_session(org) as db:
        await db.execute(text(f"SET LOCAL statement_timeout = {int(STATEMENT_TIMEOUT_MS)}"))
        accounts = (await db.execute(text(_ACCOUNTS_SQL),
                                     {"cap": MAX_MAILBOXES})).fetchall()
        if not accounts:
            return findings
        if len(accounts) >= MAX_MAILBOXES:
            # The same first mailboxes each hour: the rest wait for a later slice.
            _log.warning("mail_health.mailbox_cap", org=org, read=len(accounts))
        ids = [str(a.id) for a in accounts]
        folders: list[tuple[str, str, int]] | None = None
        started = time.monotonic()
        try:
            async with db.begin_nested():
                folders = [(str(r.account_id), str(r.folder), int(r.n)) for r in (
                    await db.execute(text(_FOLDERS_SQL), {"ids": ids})).fetchall()]
        except Exception as exc:  # the class only: a DB message can echo a value
            _log.warning("mail_health.class_failed", org=org, **{"class": "folders"},
                         error=type(exc).__name__, timeout=_timed_out(exc))
        else:
            _log_slow(org, "folders", started)
        ctx = _Ctx(ids=ids, providers={str(a.id): str(a.provider) for a in accounts},
                   folders=folders)
        for klass, read in CHECKS:
            started = time.monotonic()
            try:
                async with db.begin_nested():
                    findings.extend(await read(db, ctx))
            except _NeedsFolders:
                _log.warning("mail_health.class_skipped", org=org, **{"class": klass},
                             reason="folders")
                continue
            except Exception as exc:  # the class only: a DB message can echo a value
                _log.warning("mail_health.class_failed", org=org, **{"class": klass},
                             error=type(exc).__name__, timeout=_timed_out(exc))
                continue
            _log_slow(org, klass, started)
    # One order, so two runs take the advisory locks in the same order.
    findings.sort(key=lambda f: (f.account_id, f.klass))
    return findings


# ── The task ────────────────────────────────────────────────────────────────


def _log_slow(org: str, klass: str, started: float) -> None:
    """Log one read that took longer than SLOW_MS: the sign that the
    query needs an index (§24.3)."""
    ms = int((time.monotonic() - started) * 1000)
    if ms > SLOW_MS:
        _log.warning("mail_health.class_slow", org=org, **{"class": klass}, ms=ms)


def _timed_out(exc: BaseException) -> bool:
    """True when *exc* is a statement that the timeout cancelled. The
    asyncpg dialect wraps it, so the SQLSTATE sits on the cause. An
    operator's cancel has the same SQLSTATE, so the message decides: only
    "statement timeout" counts. The message is read, never logged."""
    for err in (exc, getattr(exc, "orig", None), getattr(exc, "__cause__", None)):
        if (err is not None and getattr(err, "sqlstate", None) == _QUERY_CANCELED
                and _TIMEOUT_MESSAGE in str(err)):
            return True
    return False


def finding_ref(org: str, account_id: str, klass: str) -> str:
    """The key of one (org, mailbox, class): 32 hex characters. It names no
    id, so it may enter a task."""
    return hashlib.sha256(f"{org}:{account_id}:{klass}".encode()).hexdigest()[:32]


def task_title(f: Finding) -> str:
    return f"Mail health: {f.count} `{f.provider}` rows break `{f.klass}`"


def task_description(f: Finding, ref: str, now: datetime) -> str:
    """Every word comes from this module. No id and no mail field."""
    return "\n".join([
        f"**Rule.** {RULES.get(f.klass, f.klass)}",
        f"**Count.** {f.count} rows of one `{f.provider}` mailbox.",
        f"**Date.** {now.astimezone(UTC).date().isoformat()}",
        f"**Ref.** `{ref}`. The log line `mail_health.finding` with this ref names "
        "the org and the mailbox.",
        f"**Spec.** `{SPEC}`",
        "",
        "Fix production rows with a migration or a job, never by hand (epic 5250).",
    ])


_PROJECT_SQL = (
    "SELECT * FROM pm_projects WHERE id = CAST(:p AS uuid) "
    "AND organization_id = CAST(:o AS uuid) FOR SHARE"
)
_LOCK_SQL = "SELECT pg_advisory_xact_lock(hashtextextended(:k, 0))"
#: An open task of the ref: not archived, and not in a done or cancelled lane.
_OPEN_SQL = (
    "SELECT t.task_number FROM pm_intake i JOIN pm_tasks t ON t.id = i.task_id "
    "LEFT JOIN pm_task_statuses s ON s.id = t.status_id "
    "WHERE i.source = :src AND i.source_ref = :ref AND i.created_by = :actor "
    "AND t.archived_at IS NULL "
    "AND coalesce(s.category, '') NOT IN ('done', 'cancelled') "
    "ORDER BY t.created_at DESC LIMIT 1"
)


@dataclass
class FileResult:
    filed: int = 0
    open: int = 0
    skipped: int = 0
    failed: int = 0
    refused: str | None = None


async def file_findings(tgt: Target, org: str, findings: list[Finding],
                        now: datetime) -> FileResult:
    """File one task for each finding with no open task, at most
    :data:`MAX_NEW_TASKS`. One transaction in the operator org, with that org
    bound. Emits ``pm.intake.captured`` for each task after the commit."""
    from gateway.github_issues import intake_refusal
    from gateway.routes.projects.core import emit
    from gateway.routes.projects.intake import capture_task_in

    result = FileResult()
    events: list[dict[str, Any]] = []
    token = bind_tenant(tgt.org)
    try:
        async with tenant_session(tgt.org) as db:
            project = (await db.execute(text(_PROJECT_SQL),
                                        {"o": tgt.org, "p": tgt.project})).fetchone()
            refusal = intake_refusal(project)
            if refusal is not None:
                _log.warning("mail_health.no_target", reason=refusal)
                result.refused = refusal
                return result
            for f in findings:
                if result.filed >= MAX_NEW_TASKS:
                    result.skipped += 1
                    continue
                ref = finding_ref(org, f.account_id, f.klass)
                # The lock lives to the end of the transaction, past the savepoint.
                await db.execute(text(_LOCK_SQL), {"k": f"mail_health:{ref}"})
                number = (await db.execute(text(_OPEN_SQL), {
                    "src": SOURCE, "ref": ref, "actor": ACTOR})).scalar()
                if number is not None:
                    _log.info("mail_health.finding_open", task=int(number), ref=ref)
                    result.open += 1
                    continue
                try:
                    # One finding must not hide the others (github_issues).
                    async with db.begin_nested():
                        task, _wrapper = await capture_task_in(
                            db, target=project, org=tgt.org, title=task_title(f),
                            description=task_description(f, ref, now), created_by=ACTOR,
                            source=SOURCE, source_ref=ref,
                        )
                except Exception as exc:  # the class only
                    _log.warning("mail_health.capture_failed", ref=ref,
                                 error=type(exc).__name__)
                    result.failed += 1
                    continue
                result.filed += 1
                events.append({"task_id": str(task.id), "project_id": tgt.project,
                               "source": SOURCE})
        for payload in events:
            await emit("pm.intake.captured", payload)
    finally:
        release_tenant(token)
    if result.skipped:
        _log.warning("mail_health.cap", filed=result.filed, skipped=result.skipped)
    return result


# ── The run, the job and the seed ───────────────────────────────────────────


def _log_findings(org: str, findings: list[Finding]) -> None:
    if not findings:
        _log.info("mail_health.clean", org=org)
        return
    for f in findings:
        _log.warning("mail_health.finding", org=org, account=f.account_id,
                     provider=f.provider, count=f.count, severity=f.severity,
                     ref=finding_ref(org, f.account_id, f.klass), sample=f.samples,
                     **{"class": f.klass})


async def check_org(org: str, now: datetime | None = None) -> FileResult | None:
    """One run for *org*: read, log, and file the ``file`` findings. None when
    the flag does not list *org*, or when nothing is filed for want of a
    target."""
    if not org_enabled(org):
        return None
    at = now or _now()
    findings = await scan(org)
    _log_findings(org, findings)
    to_file = [f for f in findings if f.severity == FILE]
    if not to_file:
        return FileResult()
    tgt = target()
    if tgt is None:
        _log.warning("mail_health.no_target", reason="unset")
        return None
    return await file_findings(tgt, org, to_file, at)


async def run_job(org: str, payload: dict[str, Any], claim: queue.Claim) -> None:
    """The detached handler of :data:`KIND`. The org comes from the worker,
    never from the payload. A second try reads the open tasks, so it files no
    second task."""
    await check_org(org)
    async with tenant_session(org) as db:
        if not await queue.hold(db, claim):
            return
        await queue.complete(db, claim, now=_now())


def hour_key(now: datetime) -> str:
    """The dedupe key of the hour of *now*: ``mail_health:YYYY-MM-DDTHH``."""
    return f"mail_health:{now.astimezone(UTC).strftime('%Y-%m-%dT%H')}"


async def seed(org: str, now: datetime) -> None:
    """The ``worker.seed_hooks`` hook: one :data:`KIND` job for each org and
    UTC hour. The queue dedupes a live job only, so a key that a job of this
    hour already used enqueues nothing."""
    if not org_enabled(org):
        return
    key = hour_key(now)
    async with tenant_session(org) as db:
        if await queue.seen_key(db, KIND, key):
            return
        await queue.enqueue(db, KIND, {}, dedupe_key=key, now=now)


def register(*, replace: bool = False) -> None:
    """Register the kind and the seed hook, once."""
    worker.register(KIND, run_job, mode="detached", idempotent=True, replace=replace,
                    effect="write", policy=POLICY)
    if seed not in worker.seed_hooks:
        worker.seed_hooks.append(seed)


register()
