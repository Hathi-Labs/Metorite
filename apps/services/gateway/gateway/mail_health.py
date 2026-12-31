"""The hourly health check of each synced store (DIG-2, task 5253, D254).

Spec: ``project-docs/specs/email_app_master_plan.md`` §24.2, §24.3 and §24.9.
Fences: ``tests/unit/test_mail_health_r8.py``, ``test_crm_health_r8.py``,
``test_calendar_health_r8.py``, ``test_salesforce_health_r8.py`` and
``test_zoho_books_health_r8.py`` (R8), ``tests/unit/test_data_health_coverage.py``.

**The stores (DIG-6, task 5257).** :data:`STORES` holds one :class:`Store`
for each synced store: its key, its flag, its subject read and its classes.
Mail is the first entry. CRM is the second. Calendar is the third. Salesforce is the fourth.
Zoho Books is the fifth. The ONE
job, the ONE seed hook and the ONE task writer below serve each store. A store adds an entry, never a
second job.

**The writer.** :func:`seed` is a hook of ``worker.seed_hooks``. For an org in
the flag of any store (``MAIL_HEALTH_ORGS``, ``CRM_HEALTH_ORGS``,
``CALENDAR_HEALTH_ORGS``, ``SALESFORCE_HEALTH_ORGS``, ``ZOHO_BOOKS_HEALTH_ORGS``)
it enqueues one :data:`KIND` job for each UTC hour. The queue dedupes a key only while its
job is live, so the seed asks
``queue.seen_key`` first, as ``connections/profile_job.seed_week`` does. It
starts no loop and no scheduler.

**The read.** :func:`scan` reads each class of one store inside
``tenant_session(org)``, so RLS binds each statement (R5). Each class runs in
its own savepoint, because a caught error aborts the transaction (H-249). Each
statement has a timeout of :data:`STATEMENT_TIMEOUT_MS`. One run reads at most
:data:`MAX_MAILBOXES` mailboxes. The job never changes a row of a store. A
run reads only the stores whose flag lists the org.

**The task.** A finding of a ``file`` class files one triage task in the
operator project (``MAIL_HEALTH_ORG_ID``, ``MAIL_HEALTH_PROJECT_ID``) through
the one capture core ``intake.capture_task_in``. With either setting empty,
the job files nothing and logs ``mail_health.no_target``. There is no fallback
to another org. The write runs in ``tenant_session(<operator org>)`` with the
operator org bound, as ``github_issues.reconcile_org`` binds its org.

**What crosses the tenant boundary (D225 shape, DIG-Q1).** The task holds the
class, the provider or source, the count, the date and the ``ref``. It holds
no org id, subject id, row id or field value. The log line holds the ids
beside the same ``ref``. No field value reaches the log either.

**One task for each (org, store, subject, class).** An advisory lock on the
``ref``, then a read of an open wrapper with ``source='mail_health'``, that ``ref`` and
``created_by='system:mail_health'``. A member cannot write that source
(``intake.SERVER_INTAKE_SOURCES``). A declined task is archived, so the next
run files again. A snoozed wrapper keeps its task open, so it files nothing.
"""

from __future__ import annotations

import hashlib
import time
import uuid
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from acb_common import get_logger, get_settings
from acb_common.db import bind_actor, bind_tenant, release_tenant, tenant_session
from email_ingestion.providers.base import canonical_folder
from sqlalchemy import text

from gateway.crm_sync.runs import STALE_AFTER_SECONDS
from gateway.jobs import queue, worker

_log = get_logger("gateway.mail_health")

KIND = "mail_health.check"
#: The policy of the ``write`` effect (BR-7a).
POLICY = (
    "D254: files at most 10 triage tasks a run, one for each (org, store, "
    "subject, class), in the operator project MAIL_HEALTH_PROJECT_ID of "
    "MAIL_HEALTH_ORG_ID, through intake.capture_task_in. No org id, subject id, "
    "row id or field value enters a task. It never changes a row of a store."
)
MAIL = "mail"
CRM = "crm"
CALENDAR = "calendar"
SALESFORCE = "salesforce"
ZOHO_BOOKS = "zoho_books"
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


def _orgs(setting: str) -> frozenset[str]:
    raw = str(getattr(get_settings(), setting, "") or "")
    return frozenset(p.strip().lower() for p in raw.split(",") if p.strip())


def _listed(orgs: frozenset[str], org: object) -> bool:
    key = str(org or "").strip().lower()
    return bool(key) and ("*" in orgs or key in orgs)


def health_orgs() -> frozenset[str]:
    """The org ids of ``MAIL_HEALTH_ORGS``, trimmed and in lower case, or
    ``{"*"}``. The ONE reader of the flag. Empty is off, the default. A SIGHUP
    reload applies a change, because each call reads the settings again."""
    return _orgs("mail_health_orgs")


def org_enabled(org: object) -> bool:
    """True when ``MAIL_HEALTH_ORGS`` lists *org*, or holds ``*``."""
    return _listed(health_orgs(), org)


def crm_health_orgs() -> frozenset[str]:
    """The org ids of ``CRM_HEALTH_ORGS``, as :func:`health_orgs` reads its
    flag. The ONE reader of the CRM flag. Empty is off, the default."""
    return _orgs("crm_health_orgs")


def crm_org_enabled(org: object) -> bool:
    """True when ``CRM_HEALTH_ORGS`` lists *org*, or holds ``*``."""
    return _listed(crm_health_orgs(), org)


def calendar_health_orgs() -> frozenset[str]:
    """The org ids of ``CALENDAR_HEALTH_ORGS``, as :func:`health_orgs` reads its
    flag. The ONE reader of the Calendar flag. Empty is off, the default."""
    return _orgs("calendar_health_orgs")


def calendar_org_enabled(org: object) -> bool:
    """True when ``CALENDAR_HEALTH_ORGS`` lists *org*, or holds ``*``."""
    return _listed(calendar_health_orgs(), org)


def salesforce_health_orgs() -> frozenset[str]:
    """The org ids of ``SALESFORCE_HEALTH_ORGS``, as :func:`health_orgs` reads
    its flag. The ONE reader of the Salesforce flag. Empty is off, the default."""
    return _orgs("salesforce_health_orgs")


def salesforce_org_enabled(org: object) -> bool:
    """True when ``SALESFORCE_HEALTH_ORGS`` lists *org*, or holds ``*``."""
    return _listed(salesforce_health_orgs(), org)


def zoho_books_health_orgs() -> frozenset[str]:
    """The org ids of ``ZOHO_BOOKS_HEALTH_ORGS``, as :func:`health_orgs` reads
    its own list."""
    return _orgs("zoho_books_health_orgs")


def zoho_books_org_enabled(org: object) -> bool:
    """True when ``ZOHO_BOOKS_HEALTH_ORGS`` lists *org*, or holds ``*``."""
    return _listed(zoho_books_health_orgs(), org)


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
    """The broken rows of one class in one subject of a store. For mail, the
    subject is a mailbox and ``provider`` is its provider. For CRM, the
    subject is a source, and ``provider`` names it too."""

    account_id: str
    provider: str
    klass: str
    count: int
    samples: list[str] = field(default_factory=list)
    store: str = MAIL

    @property
    def severity(self) -> str:
        return STORES[self.store].severity(self.klass, self.provider)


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
    """What one scan knows before the class reads: the subjects and their
    labels, and for mail the stored folders with their row counts."""

    ids: list[str]
    providers: dict[str, str]
    #: None when the folder read failed. The classes that need it then skip.
    folders: list[tuple[str, str, int]] | None
    store: str = MAIL
    #: The org of the scan. Only the Calendar store reads it.
    org: str = ""
    #: The connection of each subject id. Only the Calendar store fills it.
    subjects: dict[str, Any] = field(default_factory=dict)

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
                    int(r.n), [str(x) for x in (r.sample or [])], ctx.store) for r in rows]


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


Read = Callable[[Any, _Ctx], Awaitable[list[Finding]]]

#: One entry for each class of §24.2: its key and its read.
CHECKS: tuple[tuple[str, Read], ...] = (
    ("no_date", _no_date),
    ("no_sender", _no_sender),
    ("empty_shell", _empty_shell),
    ("bad_id_form", _bad_id_form),
    ("duplicate", _duplicate),
    ("folder_key", _folder_key),
)


async def _mail_context(db: Any, org: str) -> _Ctx | None:
    """The subject read of mail: the mailboxes, then the stored folders."""
    accounts = (await db.execute(text(_ACCOUNTS_SQL), {"cap": MAX_MAILBOXES})).fetchall()
    if not accounts:
        return None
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
        _log_slow(org, "folders", started, MAIL)
    return _Ctx(ids=ids, providers={str(a.id): str(a.provider) for a in accounts},
                folders=folders)


# ── The CRM store (DIG-6, task 5257, §24.2a) ────────────────────────────────

#: The tables that the CRM sync fills (``crm_sync/engine.py``), and the
#: predicate of an empty row in each. A Zoho record always has its required
#: name field, so the fallback name of ``crm_sources/zoho/mapping.py`` with no
#: other value marks a row that the source sent empty.
_CRM_EMPTY: dict[str, str] = {
    "crm_companies": "coalesce(name, '') IN ('', 'Account ' || ext_id) "
                     "AND coalesce(website, '') = '' AND coalesce(phone, '') = '' "
                     "AND coalesce(email, '') = '' AND coalesce(description, '') = ''",
    "crm_contacts": "coalesce(first_name, '') IN ('', 'Contact') "
                    "AND coalesce(last_name, '') = '' AND coalesce(email, '') = '' "
                    "AND coalesce(phone, '') = '' AND coalesce(mobile, '') = ''",
    "crm_leads": "coalesce(first_name, '') = '' AND coalesce(last_name, '') = '' "
                 "AND coalesce(organization_name, '') = '' AND coalesce(email, '') = '' "
                 "AND coalesce(phone, '') = '' AND coalesce(mobile, '') = ''",
    "crm_deals": "coalesce(name, '') IN ('', 'Deal ' || ext_id) AND amount IS NULL",
    "crm_activities": "coalesce(subject, '') = '' AND coalesce(body, '') = ''",
    "crm_module_records": "coalesce(name, '') = '' AND fields = '{}'::jsonb",
}
#: The form of a source id. A Zoho CRM record id is a string of digits.
CRM_ID_FORMS: dict[str, str] = {"zoho": "^[0-9]+$"}


def _crm_rows(where: str | None) -> str:
    """The synced rows ``(src, id, ext_id)`` of each CRM table that match
    *where*. None takes the empty predicate of each table."""
    return " UNION ALL ".join(
        f"SELECT ext_source AS src, id, ext_id FROM {table} "
        f"WHERE ext_source = ANY(CAST(:ids AS text[])) AND ({where or empty})"
        for table, empty in _CRM_EMPTY.items())


def _crm_agg(rows: str) -> str:
    return ("SELECT src AS account_id, count(*) AS n, "
            f"(array_agg(id ORDER BY id))[1:{SAMPLES}] AS sample FROM ({rows}) u "
            "GROUP BY src")


_CRM_EMPTY_SQL = _crm_agg(_crm_rows(None))
_CRM_NO_DATE_SQL = _crm_agg(_crm_rows("ext_modified_at IS NULL"))
_CRM_BAD_ID_SQL = _crm_agg(_crm_rows(" OR ".join(
    f"(ext_source = '{src}' AND ext_id !~ '{form}')" for src, form in CRM_ID_FORMS.items())))
#: One source record in two rows. The unique indexes stop a second row in one
#: table, so a match sits in two tables, or in two modules of one table.
_CRM_DUP_SQL = _crm_agg(
    "SELECT src, id FROM (SELECT src, id, count(*) OVER (PARTITION BY src, ext_id) AS k "
    f"FROM ({_crm_rows('true')}) a) d WHERE k > 1")
#: A run that reads ``running`` with an old heartbeat stopped early. Only the
#: Zoho engine writes ``crm_sync_runs``, so the run counts for its source.
_CRM_RUN_SQL = (
    "SELECT (CAST(:ids AS text[]))[1] AS account_id, count(*) AS n, "
    f"(array_agg(id ORDER BY id))[1:{SAMPLES}] AS sample FROM crm_sync_runs "
    "WHERE status = 'running' AND heartbeat_at < now() - make_interval(secs => :secs) "
    "HAVING count(*) > 0"
)

#: The rule of each CRM class, in the words of a task.
CRM_RULES: dict[str, str] = {
    "empty_row": "No synced row is empty in each field that names the record.",
    "duplicate": "One source record has one row in the CRM.",
    "bad_id_form": "The source id has the form of its source.",
    "no_date": "Each synced row has the change time of its source.",
    "run_stalled": "A sync run that reads running has a heartbeat of the last 15 minutes.",
}
#: Each CRM class stays ``log`` until a canary reads it zero (§24.2).
CRM_SEVERITY: dict[str, str] = {k: LOG for k in CRM_RULES}

CRM_CHECKS: tuple[tuple[str, Read], ...] = (
    ("empty_row", lambda db, ctx: _agg(db, ctx, "empty_row", _CRM_EMPTY_SQL)),
    ("duplicate", lambda db, ctx: _agg(db, ctx, "duplicate", _CRM_DUP_SQL)),
    ("bad_id_form", lambda db, ctx: _agg(db, ctx, "bad_id_form", _CRM_BAD_ID_SQL)),
    ("no_date", lambda db, ctx: _agg(db, ctx, "no_date", _CRM_NO_DATE_SQL)),
    ("run_stalled", lambda db, ctx: _agg(db, ctx, "run_stalled", _CRM_RUN_SQL,
                                         {"secs": STALE_AFTER_SECONDS})),
)


async def _crm_context(_db: Any, _org: str) -> _Ctx:
    """The subject of CRM is the source of the sync engine. It needs no read."""
    from gateway.crm_sync.engine import EXT_SOURCE

    return _Ctx(ids=[EXT_SOURCE], providers={EXT_SOURCE: EXT_SOURCE}, folders=None, store=CRM)


# ── The Calendar store (DIG-6b, task 5257, §24.2b) ──────────────────────────

#: The rows that the calendar sync wrote: ``kind = 'external'`` (``writer.py``).
#: A member-made row (``kind = 'event'``) and a mailed invite never count.
#: The subject is the connection, so ``:ids`` holds connection ids.
_CAL_SYNCED = "kind = 'external' AND connection_id = ANY(CAST(:ids AS uuid[]))"
#: The form of a provider event id. Google sends letters, digits and ``_``
#: (an instance adds ``_<start>``). Graph sends URL-safe base64.
CAL_ID_FORMS: dict[str, str] = {"google": "^[A-Za-z0-9_-]+$", "outlook": "^[A-Za-z0-9_=+/-]+$"}
#: A start before this date is a sentinel (Graph sends year 1 for a missing
#: time), and it sorts first.
CAL_MIN_DATE = "1971-01-01"
#: A connection that reads ``connected`` and has not synced for this long
#: stopped early. The loop runs each minute (``scheduler.INTERVAL_SECONDS``).
CAL_STALL_SECONDS = 3600


def _cal_agg(where: str) -> str:
    return ("SELECT connection_id::text AS account_id, count(*) AS n, "
            f"(array_agg(id ORDER BY id))[1:{SAMPLES}] AS sample FROM calendar_entries "
            f"WHERE {_CAL_SYNCED} AND ({where}) GROUP BY connection_id")


#: A row with the fallback title of ``provider.clean_title`` and no other value.
_CAL_EMPTY_SQL = _cal_agg(
    "title = :untitled AND coalesce(notes, '') = '' AND coalesce(location, '') = '' "
    "AND coalesce(conference_url, '') = ''")
#: The date of a row is never NULL (CHECK ``calendar_entries_time``), so the
#: class reads a sentinel date instead.
_CAL_NO_DATE_SQL = _cal_agg(
    f"starts_at < '{CAL_MIN_DATE}' OR start_date < '{CAL_MIN_DATE}'")
_CAL_BAD_ID_SQL = _cal_agg(" OR ".join(
    f"(source = '{src}' AND external_id !~ '{form}')" for src, form in CAL_ID_FORMS.items()))
#: One provider event in two rows of one connection: the unique key of
#: ``calendar_entries_external_uq`` holds the event id, so a match is a second
#: id for one iCalendar UID and one instance.
_CAL_DUP_SQL = (
    "SELECT connection_id::text AS account_id, count(*) AS n, "
    f"(array_agg(id ORDER BY id))[1:{SAMPLES}] AS sample FROM ("
    "SELECT connection_id, id, count(*) OVER (PARTITION BY connection_id, ical_uid, "
    "coalesce(recurrence_id, ''), coalesce(original_start::text, original_start_date::text, '')) "
    f"AS k FROM calendar_entries WHERE {_CAL_SYNCED} AND ical_uid IS NOT NULL) d "
    "WHERE k > 1 GROUP BY connection_id")
#: A connection with no good sync for :data:`CAL_STALL_SECONDS`.
#: ``last_sync_at`` is set by ``store.mark_synced`` after each good write. The
#: rows come from ``connections/store.list_all``, because only the store may
#: name the connections table (``test_crm_connection_scan.py``).


#: The rule of each Calendar class, in the words of a task.
CAL_RULES: dict[str, str] = {
    "empty_row": "No synced event is empty in each field that describes it.",
    "duplicate": "One provider event has one row for each connection.",
    "bad_id_form": "The event id has the form of its provider.",
    "no_date": "Each synced event starts after 1970.",
    "run_stalled": "A connected calendar has a good sync of the last hour.",
}
#: Each Calendar class stays ``log`` until a canary reads it zero (§24.2).
CAL_SEVERITY: dict[str, str] = {k: LOG for k in CAL_RULES}


def _cal_extra() -> dict[str, Any]:
    from gateway.calendar_sync.provider import UNTITLED

    return {"untitled": UNTITLED}


async def _cal_stalled(_db: Any, ctx: _Ctx) -> list[Finding]:
    """A connection that the sync never takes reads stale on purpose and
    counts for nothing: an org whose sync flag is off, or a member outside
    ``CALENDAR_SYNC_MEMBERS`` (``scheduler.is_due`` skips both)."""
    from gateway.calendar_sync import flags

    if not flags.read_allowed(ctx.org):
        return []
    cutoff = datetime.now(UTC).timestamp() - CAL_STALL_SECONDS
    found: list[Finding] = []
    for cid in ctx.ids:
        conn = ctx.subjects.get(cid)
        if conn is None or conn.status != "connected":
            continue
        if not flags.read_allowed(ctx.org, conn.member_email):
            continue
        seen = conn.last_sync_at or conn.created_at
        if seen is not None and seen.timestamp() < cutoff:
            found.append(Finding(cid, ctx.providers.get(cid, ""), "run_stalled", 1,
                                 [cid], CALENDAR))
    return found


CAL_CHECKS: tuple[tuple[str, Read], ...] = (
    ("empty_row", lambda db, ctx: _agg(db, ctx, "empty_row", _CAL_EMPTY_SQL, _cal_extra())),
    ("duplicate", lambda db, ctx: _agg(db, ctx, "duplicate", _CAL_DUP_SQL)),
    ("bad_id_form", lambda db, ctx: _agg(db, ctx, "bad_id_form", _CAL_BAD_ID_SQL)),
    ("no_date", lambda db, ctx: _agg(db, ctx, "no_date", _CAL_NO_DATE_SQL)),
    ("run_stalled", _cal_stalled),
)

async def _calendar_context(db: Any, org: str) -> _Ctx:
    """The subject of Calendar is one member connection of the calendar app.
    Its label is ``google`` or ``outlook``. The rows come from the one store
    of the connections table, in id order, at most :data:`MAX_MAILBOXES`."""
    from gateway.calendar_sync.connections import SOURCES
    from gateway.connections import store

    rows = sorted((c for c in await store.list_all(db, org)
                   if c.owning_app == "calendar" and c.scope_kind == "member"
                   and c.provider in SOURCES), key=lambda c: c.id)[:MAX_MAILBOXES]
    return _Ctx(ids=[c.id for c in rows], providers={c.id: SOURCES[c.provider] for c in rows},
                folders=None, store=CALENDAR, org=org, subjects={c.id: c for c in rows})


# ── The Salesforce store (DIG-6d, task 5257, §24.2c) ────────────────────────

#: The rows that the mirror wrote (``crm_sync/salesforce_mirror.py``). The Zoho
#: store reads ``ext_source = 'zoho'`` only, so no row counts in two stores.
#: The source is a literal, so the mirror fence (``test_salesforce_mirror_fence``)
#: sees a named read of the copy, and its ``SALESFORCE_READS`` entry gives the reason.
_SF_ROWS = "FROM crm_module_records WHERE ext_source = 'salesforce'"
#: A Salesforce record id: 15 or 18 letters and digits (``salesforce/soql.RECORD_ID``).
SF_ID_FORM = "^([A-Za-z0-9]{15}|[A-Za-z0-9]{18})$"


def _sf_agg(where: str) -> str:
    return ("SELECT ext_source AS account_id, count(*) AS n, "
            f"(array_agg(id ORDER BY id))[1:{SAMPLES}] AS sample {_SF_ROWS} "
            f"AND ({where}) GROUP BY ext_source")


_SF_EMPTY_SQL = _sf_agg("coalesce(name, '') = '' AND fields = '{}'::jsonb")
_SF_NO_DATE_SQL = _sf_agg("ext_modified_at IS NULL")
_SF_BAD_ID_SQL = _sf_agg(f"ext_id !~ '{SF_ID_FORM}'")
#: One record in two rows. The unique index holds module and id, so a match is
#: the same record under two modules, or in its 15 and its 18 character form.
_SF_DUP_SQL = (
    "SELECT ext_source AS account_id, count(*) AS n, "
    f"(array_agg(id ORDER BY id))[1:{SAMPLES}] AS sample FROM ("
    "SELECT ext_source, id, count(*) OVER (PARTITION BY ext_source, left(ext_id, 15)) AS k "
    f"{_SF_ROWS}) d WHERE k > 1 GROUP BY ext_source")
#: A lock that names a run (``run_id`` not null) with a stale heartbeat. A
#: finished run writes ``run_id`` null, so it never counts. The heartbeat is
#: ISO text, and a text that does not read as a time counts as stale.
_SF_RUN_SQL = (
    "SELECT (CAST(:ids AS text[]))[1] AS account_id, count(*) AS n, "
    "(array_agg(module ORDER BY module))[1:1] AS sample FROM crm_sync_cursors "
    "WHERE module = :lock AND coalesce(cursor_state->>'run_id', '') <> '' "
    "AND CASE WHEN cursor_state->>'heartbeat' ~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}T' "
    "THEN (cursor_state->>'heartbeat')::timestamptz ELSE '-infinity'::timestamptz END "
    "< now() - make_interval(secs => :secs) "
    "HAVING count(*) > 0"
)

#: The rule of each Salesforce class, in the words of a task.
SF_RULES: dict[str, str] = {
    "empty_row": "No copied record is empty in its name and its fields.",
    "duplicate": "One Salesforce record has one row in the copy.",
    "bad_id_form": "The record id has 15 or 18 letters and digits.",
    "no_date": "Each copied record has the change time of Salesforce.",
    "run_stalled": "A run that holds the lock has a heartbeat of the last 15 minutes.",
}
#: Each Salesforce class stays ``log`` until a canary reads it zero (§24.2).
SF_SEVERITY: dict[str, str] = {k: LOG for k in SF_RULES}


def _sf_run_extra() -> dict[str, Any]:
    from gateway.crm_sync import salesforce_mirror as sm

    return {"lock": sm.LOCK_KEY, "secs": int(sm.STALE_AFTER.total_seconds())}


SF_CHECKS: tuple[tuple[str, Read], ...] = (
    ("empty_row", lambda db, ctx: _agg(db, ctx, "empty_row", _SF_EMPTY_SQL)),
    ("duplicate", lambda db, ctx: _agg(db, ctx, "duplicate", _SF_DUP_SQL)),
    ("bad_id_form", lambda db, ctx: _agg(db, ctx, "bad_id_form", _SF_BAD_ID_SQL)),
    ("no_date", lambda db, ctx: _agg(db, ctx, "no_date", _SF_NO_DATE_SQL)),
    ("run_stalled", lambda db, ctx: _agg(db, ctx, "run_stalled", _SF_RUN_SQL, _sf_run_extra())),
)


async def _salesforce_context(_db: Any, _org: str) -> _Ctx:
    """The subject of Salesforce is the source of the mirror. It needs no read."""
    return _Ctx(ids=[SALESFORCE], providers={SALESFORCE: SALESFORCE}, folders=None,
                store=SALESFORCE)


# ── The Zoho Books store (DIG-6c, task 5480, §24.2d) ────────────────────────

#: The provider of a Zoho Books connection (``routes/api_connections``).
BOOKS_PROVIDER = "api:zoho_books"
#: A Zoho Books record id: digits only (``connections/api/zoho_books.py``).
BOOKS_ID_FORM = "^[0-9]+$"
#: The id key of the two list ops that keep each field and have no projection.
_BOOKS_FULL_ROW_IDS: dict[str, str] = {"list_contacts": "contact_id", "list_items": "item_id"}
#: The date key of a list op, when its projection holds it.
_BOOKS_DATE_KEY = "date"


def books_keys() -> dict[str, tuple[str, str]]:
    """The id key and the date key of each list op of the Books template, by op
    name. The id key is the first field of the projection (each one ends in
    ``_id``). The date key is ``date`` when the projection holds it, else empty.
    The template is the one source, so a new op needs no line here."""
    from gateway.connections.api import zoho_books

    keys: dict[str, tuple[str, str]] = {}
    for op in zoho_books.ZOHO_BOOKS.operations:
        if op.paging is None:
            continue
        fields = op.projection.fields if op.projection is not None else ()
        idk = fields[0] if fields and fields[0].endswith("_id") else _BOOKS_FULL_ROW_IDS.get(
            op.name, "")
        keys[op.name] = (idk, _BOOKS_DATE_KEY if _BOOKS_DATE_KEY in fields else "")
    return keys


#: The rule of each Zoho Books class, in the words of a task.
BOOKS_RULES: dict[str, str] = {
    "empty_row": "No fetched Books row is empty in each field.",
    "duplicate": "One Books record has one row in one fetched set.",
    "bad_id_form": "The record id of a Books row is digits only.",
    "no_date": "A Books row of an op with a date field has its date.",
    "fetch_stalled": "A fetch ends within 15 minutes, and no set stays fetching.",
}
#: Each Zoho Books class stays ``log`` until a canary reads it zero (§24.2).
BOOKS_SEVERITY: dict[str, str] = {k: LOG for k in BOOKS_RULES}


def _books_extra() -> dict[str, Any]:
    from gateway.datasets import store

    keys = books_keys()
    ops = sorted(keys)
    return {"ops": ops, "idks": [keys[o][0] for o in ops], "dks": [keys[o][1] for o in ops],
            "id_form": BOOKS_ID_FORM, "stall": store.HEALTH_STALL_MINUTES}


def _books_read(klass: str) -> Read:
    async def read(db: Any, ctx: _Ctx) -> list[Finding]:
        from gateway.datasets import store

        return await _agg(db, ctx, klass, store.HEALTH_SQL[klass], _books_extra())

    return read


BOOKS_CHECKS: tuple[tuple[str, Read], ...] = tuple(
    (klass, _books_read(klass)) for klass in BOOKS_RULES)


async def _books_context(db: Any, org: str) -> _Ctx:
    """The subject of Zoho Books is one org connection of the template
    ``zoho_books``. Its label is ``zoho_books``. The rows come from the one
    store of the connections table, in id order, at most :data:`MAX_MAILBOXES`."""
    from gateway.connections import store

    rows = sorted((c for c in await store.list_all(db, org) if c.provider == BOOKS_PROVIDER),
                  key=lambda c: c.id)[:MAX_MAILBOXES]
    return _Ctx(ids=[c.id for c in rows], providers={c.id: ZOHO_BOOKS for c in rows},
                folders=None, store=ZOHO_BOOKS, org=org)


# ── The registry of stores ──────────────────────────────────────────────────


@dataclass(frozen=True)
class Store:
    """One synced store. Each callable reads the module at call time, so a
    test can patch a list or a table of this module."""

    key: str
    #: The first word of a task title.
    label: str
    #: What one subject is, in the words of a task.
    noun: str
    enabled: Callable[[object], bool]
    context: Callable[[Any, str], Awaitable[_Ctx | None]]
    checks: Callable[[], tuple[tuple[str, Read], ...]]
    rules: Callable[[], Mapping[str, str]]
    severity: Callable[[str, str], str]


#: Each synced store. ``test_data_health_coverage.py`` fails on a synced store
#: with no entry here.
STORES: dict[str, Store] = {
    MAIL: Store(MAIL, "Mail", "mailbox", lambda org: org_enabled(org), _mail_context,
                lambda: CHECKS, lambda: RULES, lambda k, p: severity(k, p)),
    CRM: Store(CRM, "CRM", "source", lambda org: crm_org_enabled(org), _crm_context,
               lambda: CRM_CHECKS, lambda: CRM_RULES, lambda k, _p: CRM_SEVERITY.get(k, LOG)),
    CALENDAR: Store(CALENDAR, "Calendar", "connection", lambda org: calendar_org_enabled(org),
                    _calendar_context, lambda: CAL_CHECKS, lambda: CAL_RULES,
                    lambda k, _p: CAL_SEVERITY.get(k, LOG)),
    SALESFORCE: Store(SALESFORCE, "Salesforce", "source",
                      lambda org: salesforce_org_enabled(org), _salesforce_context,
                      lambda: SF_CHECKS, lambda: SF_RULES,
                      lambda k, _p: SF_SEVERITY.get(k, LOG)),
    ZOHO_BOOKS: Store(ZOHO_BOOKS, "Zoho Books", "connection",
                      lambda org: zoho_books_org_enabled(org), _books_context,
                      lambda: BOOKS_CHECKS, lambda: BOOKS_RULES,
                      lambda k, _p: BOOKS_SEVERITY.get(k, LOG)),
}


def _kw(store: str) -> dict[str, str]:
    """The store of a log line. A mail line keeps its DIG-2 fields."""
    return {} if store == MAIL else {"store": store}


async def scan(org: str, store: Store | None = None) -> list[Finding]:
    """Read each class of *store* (mail when None) for *org*. A class that
    fails logs ``mail_health.class_failed``, and the other classes still run.
    Reads only."""
    st = store or STORES[MAIL]
    findings: list[Finding] = []
    async with tenant_session(org) as db:
        await db.execute(text(f"SET LOCAL statement_timeout = {int(STATEMENT_TIMEOUT_MS)}"))
        ctx = await st.context(db, org)
        if ctx is None:
            return findings
        for klass, read in st.checks():
            started = time.monotonic()
            try:
                async with db.begin_nested():
                    findings.extend(await read(db, ctx))
            except _NeedsFolders:
                _log.warning("mail_health.class_skipped", org=org, **{"class": klass},
                             reason="folders", **_kw(st.key))
                continue
            except Exception as exc:  # the class only: a DB message can echo a value
                _log.warning("mail_health.class_failed", org=org, **{"class": klass},
                             error=type(exc).__name__, timeout=_timed_out(exc), **_kw(st.key))
                continue
            _log_slow(org, klass, started, st.key)
    # One order, so two runs take the advisory locks in the same order.
    findings.sort(key=lambda f: (f.account_id, f.klass))
    return findings


# ── The task ────────────────────────────────────────────────────────────────


def _log_slow(org: str, klass: str, started: float, store: str) -> None:
    """Log one read that took longer than SLOW_MS: the sign that the
    query needs an index (§24.3)."""
    ms = int((time.monotonic() - started) * 1000)
    if ms > SLOW_MS:
        _log.warning("mail_health.class_slow", org=org, **{"class": klass}, ms=ms,
                     **_kw(store))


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


def finding_ref(org: str, account_id: str, klass: str, store: str = MAIL) -> str:
    """The key of one (org, store, subject, class): 32 hex characters. It
    names no id, so it may enter a task. A mail ref keeps its DIG-2 input. The
    input of each other store holds the store key, so two stores never share
    a ref."""
    key = f"{org}:{account_id}:{klass}" if store == MAIL else f"{org}:{store}:{account_id}:{klass}"
    return hashlib.sha256(key.encode()).hexdigest()[:32]


def task_title(f: Finding) -> str:
    return f"{STORES[f.store].label} health: {f.count} `{f.provider}` rows break `{f.klass}`"


def task_description(f: Finding, ref: str, now: datetime) -> str:
    """Every word comes from this module. No id and no field value."""
    st = STORES[f.store]
    return "\n".join([
        f"**Rule.** {st.rules().get(f.klass, f.klass)}",
        f"**Count.** {f.count} rows of one `{f.provider}` {st.noun}.",
        f"**Date.** {now.astimezone(UTC).date().isoformat()}",
        f"**Ref.** `{ref}`. The log line `mail_health.finding` with this ref names "
        f"the org and the {st.noun}.",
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
        bind_actor(ACTOR, via="")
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
                ref = finding_ref(org, f.account_id, f.klass, f.store)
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


def _log_findings(org: str, store: str, findings: list[Finding]) -> None:
    if not findings:
        _log.info("mail_health.clean", org=org, **_kw(store))
        return
    for f in findings:
        # A mail line names the mailbox as ``account``. Another store names
        # its subject as ``subject``.
        subject = {"account": f.account_id} if store == MAIL else {"subject": f.account_id}
        _log.warning("mail_health.finding", org=org, **subject,
                     provider=f.provider, count=f.count, severity=f.severity,
                     ref=finding_ref(org, f.account_id, f.klass, store), sample=f.samples,
                     **{"class": f.klass}, **_kw(store))


def _enabled(org: str) -> list[Store]:
    """The stores whose flag lists *org*."""
    return [st for st in STORES.values() if st.enabled(org)]


async def check_org(org: str, now: datetime | None = None) -> FileResult | None:
    """One run for *org*: read each store whose flag lists *org*, log, and
    file the ``file`` findings. None when no flag lists *org*, or when
    nothing is filed for want of a target."""
    stores = _enabled(org)
    if not stores:
        return None
    at = now or _now()
    findings: list[Finding] = []
    for st in stores:
        found = await scan(org, st)
        _log_findings(org, st.key, found)
        findings.extend(found)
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
    UTC hour, when the flag of any store lists *org*. The queue dedupes a live
    job only, so a key that a job of this hour already used enqueues nothing."""
    if not _enabled(org):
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
