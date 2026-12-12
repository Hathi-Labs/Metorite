"""The one writer of ``user_tool_runs`` (SBX-4b1, task 3986).

Spec: ``project-docs/specs/agent_sandbox.md`` §7.3 and §12.4 decision 10.
Migration: the file that creates ``user_tool_runs`` (506 at build).
``tests/unit/test_user_tool_registry.py`` runs this SQL on a real Postgres as
the NOBYPASSRLS role.

**One row for each step that ran code.** The step engine of SBX-4b1
(``acb_skills/user_tool_build.py``) calls :func:`record_run` once for each
build and once for each smoke round, a failed or a cancelled round too. A
refusal of ``check_package`` writes a ``smoke`` row with the outcome
``refused`` and the fixed code in ``error_class``. SBX-4b writes no ``run``
row. No production module calls the step engine until SBX-4b2.

**The columns that SBX-4b fills.** ``api_reads``, ``wall_ms``, ``outcome``,
``exit_code`` and ``error_class``. The three write counts are 0, because
SBX-4b holds no write. ``cpu_ms``, ``peak_mem_mb``, ``egress_bytes`` and
``credits`` stay NULL. SBX-7b writes ``credits``: the figure that the
Console sandbox meter billed for the step (``agent_sandbox.md`` §12.9
decision 6). It goes on the ``build`` row of a build and on the ``run`` row
of a stored run. NULL means the meter is off, or its record failed. This
module writes no ``usage_event``: the Console owns the ledger.

**Tenancy (R5).** :func:`record_run` takes a session that the caller opened
with ``tenant_session()``, so RLS binds the statement. It takes no org. The
org of a new row comes from the column DEFAULT, the bound tenant. The member,
the run and the thread come from the run binding, never from tool input.

**The chat.** A foreign key check skips RLS. So the INSERT selects the chat
from ``chat_session`` under the bound tenant, as ``tool_gaps.py`` does. A
chat of another org, or no chat, gives no row, and :func:`record_run`
answers None. A Delete of the chat later sets ``thread_id`` to NULL and
keeps the row (ON DELETE SET NULL).

**The read of an approver (SBX-6c, §12.7 decision 11).** :func:`last_runs`
gives the 5 newest rows of one package of the bound org. It names no member.
``packages_store.tool_version_for_review`` is its one caller, after the
check of ``studio:publish``.

**The read of the usage report (ORG-USAGE-1, ``launch_surface.md`` §12.3).**
:func:`builds_by_member` counts the ``build`` rows of each member of the bound
org in one window, by lower-cased email. It selects a count only, never a
text. ``routes/admin/usage.py`` is its one caller, for the column "Apps
used" (AI Studio). It is a read, and this module stays the one module with
SQL on the table (``test_user_tool_build.py``).

**The claim of a repair (SBX-12a, §12.12 decision 2).** :func:`claim_repair`
is the ONE writer of ``signal``. One UPDATE in the bound org sets the signal
on the ``run`` row of a failed run of the member. It sets it only when the
row has no signal yet, and when no row of the same tool in the same agent
run has one. Postgres locks the row and checks the WHERE again after the
lock, so two processes never both get the row. That one-row UPDATE is the
cap of one repair for each failed run, and of one repair for each tool in
one agent run. :func:`record_run` takes ``repair_of``: each row of a repair
build names the failed run. Fence:
``tests/unit/test_user_tool_repair.py::test_only_the_claim_writes_signal``.
"""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import text

#: The values of ``user_tool_runs.phase`` (§7.3).
PHASES: tuple[str, ...] = ("build", "smoke", "run")
#: The values of ``user_tool_runs.backend`` (§7.3).
BACKENDS: tuple[str, ...] = ("docker-runc", "docker-runsc", "remote-runsc", "e2b")
#: The values of ``user_tool_runs.outcome`` (§7.3).
OUTCOMES: tuple[str, ...] = ("succeeded", "failed", "timeout", "refused", "cancelled")
#: The values of ``user_tool_runs.signal`` (§6.7, the CHECK ``user_tool_runs_signal``).
SIGNALS: tuple[str, ...] = ("exit_code", "schema", "door_5xx")
#: The longest member address, thread id and run id.
EMAIL_MAX = 320
ID_MAX = 200
#: The largest count that fits the INTEGER columns.
INT_MAX = 2_147_483_647

#: A fixed code, never free text (the CHECK ``user_tool_runs_error_class``).
_ERROR_CLASS = re.compile(r"[a-z0-9_]{1,64}")

#: The insert. It selects the chat under the bound tenant, so a chat of
#: another org, or no chat, gives no row. The org comes from the column
#: DEFAULT, and the policy checks it. The write counts take their DEFAULT 0.
#: ``credits`` is the bill of SBX-7b, or NULL. ``started_at`` is clamped to the
#: clock of the database (``LEAST(..., now())``): a host clock that runs
#: ahead would else break the CHECK ``ended_at >= started_at``.
_INSERT_SQL = (
    "INSERT INTO user_tool_runs (member_email, run_id, thread_id, phase, backend, "
    "outcome, exit_code, wall_ms, api_reads, error_class, gap_id, app_id, version, "
    "repair_of, credits, started_at, ended_at) "
    "SELECT :member, :run, s.id, :phase, :backend, :outcome, :exit_code, :wall_ms, "
    ":api_reads, :error_class, CAST(:gap AS uuid), CAST(:app AS uuid), :version, "
    "CAST(:repair_of AS uuid), "
    "CAST(:credits AS numeric), LEAST(COALESCE(CAST(:started AS timestamptz), now()), now()), now() "
    "FROM chat_session s WHERE s.id = :thread "
    "RETURNING CAST(id AS text)"
)

_BOUND_ORG = "CAST(NULLIF(current_setting('app.tenant_id', true), '') AS uuid)"

#: Is there a ``build`` row for the gap in the bound org?
_HAS_BUILD_SQL = (
    "SELECT EXISTS (SELECT 1 FROM user_tool_runs "
    f"WHERE organization_id = {_BOUND_ORG} AND gap_id = CAST(:gap AS uuid) "
    "AND phase = 'build')"
)


#: The claim of one repair (SBX-12a, §12.12 decision 2). It sets the signal
#: on the ``run`` row of a failed run of the member, of one package and one
#: version, in the bound org. The row must have no signal, and no row of the
#: same package in the same agent run may have one. Postgres checks the WHERE
#: again after the row lock, so one claim gets the row. RLS binds both reads.
_CLAIM_SQL = (
    "UPDATE user_tool_runs r SET signal = :signal "
    f"WHERE r.organization_id = {_BOUND_ORG} AND r.id = CAST(:failed AS uuid) "
    "AND r.phase = 'run' AND r.outcome = 'failed' AND r.signal IS NULL "
    "AND r.member_email = :member AND r.app_id = CAST(:app AS uuid) "
    "AND r.version = :version "
    "AND NOT EXISTS (SELECT 1 FROM user_tool_runs o "
    "WHERE o.organization_id = r.organization_id AND o.run_id = :run "
    "AND o.app_id = r.app_id AND o.signal IS NOT NULL) "
    "RETURNING CAST(r.id AS text)"
)

#: Has a row of the tool *app* in the agent run *run* a signal (SBX-12a)?
#: A read only. The repair reads it before its card, so a second failure in
#: the run shows no card. ``_CLAIM_SQL`` stays the cap.
_CLAIMED_SQL = (
    "SELECT 1 FROM user_tool_runs "
    f"WHERE organization_id = {_BOUND_ORG} AND run_id = :run "
    "AND app_id = CAST(:app AS uuid) AND signal IS NOT NULL LIMIT 1"
)


#: The newest rows of ONE package in the bound org, for the approver of a
#: version (SBX-6c, ``agent_sandbox.md`` §12.7 decision 11). It names no
#: member. The org index and a filter on ``app_id`` serve it. Decision 11
#: adds no index until a measurement asks for one.
_LAST_RUNS_SQL = (
    "SELECT phase, outcome, version, exit_code, wall_ms, api_reads, writes_held, "
    "writes_approved, writes_refused, error_class, started_at, ended_at "
    f"FROM user_tool_runs WHERE organization_id = {_BOUND_ORG} "
    "AND app_id = CAST(:app AS uuid) ORDER BY started_at DESC, id DESC LIMIT :limit"
)
#: The most rows that :func:`last_runs` gives (§12.7 decision 11).
LAST_RUNS = 5

#: The ``build`` rows of each member of the bound org in a window
#: (ORG-USAGE-1). A count only, keyed by the lower-cased email.
_BUILDS_BY_MEMBER_SQL = (
    "SELECT lower(member_email) AS member, COUNT(*) AS builds "
    f"FROM user_tool_runs WHERE organization_id = {_BOUND_ORG} "
    "AND phase = 'build' AND started_at >= :lo AND started_at < :hi "
    "GROUP BY lower(member_email)"
)


class ToolRunError(ValueError):
    """A row that the CHECKs of ``user_tool_runs`` would refuse. ``code``
    names the column, and the message never holds the value."""

    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__(f"user_tool_runs refused the value of {code}")


def _short(value: object, limit: int, code: str) -> str:
    if not isinstance(value, str) or not value or len(value) > limit or "\x00" in value:
        raise ToolRunError(code)
    return value


def _count(value: object, code: str, *, nullable: bool) -> int | None:
    if value is None and nullable:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= INT_MAX:
        raise ToolRunError(code)
    return value


def _uuid(value: object, code: str) -> str | None:
    if value is None:
        return None
    try:
        return str(uuid.UUID(str(value)))
    except ValueError:
        raise ToolRunError(code) from None


def _credits(value: object) -> str | None:
    """A bill of 0 or more as text for the NUMERIC column, or None (SBX-7b).

    Only a finite :class:`~decimal.Decimal` passes. A float would carry a
    binary error into a money column, so it is refused."""
    if value is None:
        return None
    if not isinstance(value, Decimal) or not value.is_finite() or value < 0:
        raise ToolRunError("credits")
    return str(value)


def check_row(
    *, member: str, run_id: str, thread_id: str, phase: str, backend: str, outcome: str,
    exit_code: int | None = None, wall_ms: int | None = None, api_reads: int = 0,
    error_class: str | None = None, gap_id: str | None = None, app_id: str | None = None,
    version: int | None = None, started_at: datetime | None = None,
    credits: Decimal | None = None, repair_of: str | None = None,
) -> dict[str, Any]:
    """The parameters of the INSERT, or :class:`ToolRunError`. Pure. Each
    check is a CHECK of the migration, so the database refuses nothing that
    passes here. *repair_of* is the id of the failed run that a repair build
    answers (SBX-12a), or None."""
    email = _short(member, EMAIL_MAX, "member_email")
    if email != email.strip().lower() or "@" not in email:
        raise ToolRunError("member_email")
    run = _short(run_id, ID_MAX, "run_id")
    thread = _short(thread_id, ID_MAX, "thread_id")
    if phase not in PHASES:
        raise ToolRunError("phase")
    if backend not in BACKENDS:
        raise ToolRunError("backend")
    if outcome not in OUTCOMES:
        raise ToolRunError("outcome")
    if exit_code is not None and (isinstance(exit_code, bool) or not isinstance(exit_code, int)
                                  or not -INT_MAX <= exit_code <= INT_MAX):
        raise ToolRunError("exit_code")
    wall = _count(wall_ms, "wall_ms", nullable=True)
    reads = _count(api_reads, "api_reads", nullable=False)
    if error_class is not None and (not isinstance(error_class, str)
                                    or not _ERROR_CLASS.fullmatch(error_class)):
        raise ToolRunError("error_class")
    if version is not None and (isinstance(version, bool) or not isinstance(version, int)
                                or not 1 <= version <= INT_MAX):
        raise ToolRunError("version")
    if started_at is not None and (not isinstance(started_at, datetime)
                                   or started_at.tzinfo is None):
        raise ToolRunError("started_at")
    return {"member": email, "run": run, "thread": thread, "phase": phase,
            "backend": backend, "outcome": outcome, "exit_code": exit_code,
            "wall_ms": wall, "api_reads": reads, "error_class": error_class,
            "gap": _uuid(gap_id, "gap_id"), "app": _uuid(app_id, "app_id"),
            "version": version, "started": started_at, "credits": _credits(credits),
            "repair_of": _uuid(repair_of, "repair_of")}


async def record_run(
    db: Any, *, member: str, run_id: str, thread_id: str, phase: str, backend: str,
    outcome: str, exit_code: int | None = None, wall_ms: int | None = None,
    api_reads: int = 0, error_class: str | None = None, gap_id: str | None = None,
    app_id: str | None = None, version: int | None = None,
    started_at: datetime | None = None, credits: Decimal | None = None,
    repair_of: str | None = None,
) -> str | None:
    """Write one ``user_tool_runs`` row in the bound org, and give its id.

    *db* is a session that the caller opened with ``tenant_session()``. The
    member, the thread and the run are the run's own, never a tool argument.
    A bad value raises :class:`ToolRunError` before any statement. A chat
    that the bound tenant cannot see gives no row and None. ``ended_at`` is
    the clock of the database at the write, and ``started_at`` defaults to
    it. *credits* is the bill of the sandbox meter (SBX-7b), or None.
    *repair_of* is the id of the failed run that a repair build answers
    (SBX-12a), or None."""
    params = check_row(member=member, run_id=run_id, thread_id=thread_id, phase=phase,
                       backend=backend, outcome=outcome, exit_code=exit_code,
                       wall_ms=wall_ms, api_reads=api_reads, error_class=error_class,
                       gap_id=gap_id, app_id=app_id, version=version,
                       started_at=started_at, credits=credits, repair_of=repair_of)
    row = (await db.execute(text(_INSERT_SQL), params)).first()
    return None if row is None else str(row[0])


async def has_build_row(db: Any, gap_id: str) -> bool:
    """True when the bound org has a ``build`` row for *gap_id*.

    *db* is a session that the caller opened with ``tenant_session()``. A
    *gap_id* that is not a UUID raises :class:`ToolRunError` before any
    statement, so a bad id never reads as "no build"."""
    gap = _uuid(gap_id, "gap_id") if isinstance(gap_id, str) and gap_id else None
    if gap is None:
        raise ToolRunError("gap_id")
    return bool((await db.execute(text(_HAS_BUILD_SQL), {"gap": gap})).scalar())


async def claim_repair(db: Any, *, member: str, run_id: str, failed_id: str, app_id: str,
                       version: int, signal: str) -> bool:
    """Claim the one repair of the failed run *failed_id* (SBX-12a, §12.12
    decision 2). True when this call set *signal* on the row, so this
    process owns the repair. False when the row is not a failed ``run`` row
    of *member*, of *app_id* and *version*, when it has a signal already, or
    when another row of the same tool in the agent run *run_id* has one.

    *db* is a session that the caller opened with ``tenant_session(org)``.
    The member and the run come from the run binding, never from a tool
    argument (R5). A bad value raises :class:`ToolRunError` before any
    statement."""
    email = _short(member, EMAIL_MAX, "member_email")
    if email != email.strip().lower() or "@" not in email:
        raise ToolRunError("member_email")
    run = _short(run_id, ID_MAX, "run_id")
    failed = _uuid(failed_id, "failed_id") if isinstance(failed_id, str) and failed_id else None
    if failed is None:
        raise ToolRunError("failed_id")
    app = _uuid(app_id, "app_id") if isinstance(app_id, str) and app_id else None
    if app is None:
        raise ToolRunError("app_id")
    if isinstance(version, bool) or not isinstance(version, int) or not 1 <= version <= INT_MAX:
        raise ToolRunError("version")
    if signal not in SIGNALS:
        raise ToolRunError("signal")
    row = (await db.execute(text(_CLAIM_SQL), {
        "signal": signal, "failed": failed, "member": email, "app": app,
        "version": version, "run": run})).first()
    return row is not None


async def repair_claimed(db: Any, *, run_id: str, app_id: str) -> bool:
    """True when a row of the tool *app_id* in the agent run *run_id* holds
    a signal in the bound org, so that run used its one repair (SBX-12a,
    §12.12 decision 2). It only reads. :func:`claim_repair` stays the cap.

    *db* is a session that the caller opened with ``tenant_session(org)``.
    The run comes from the run binding, never from a tool argument (R5). A
    bad value raises :class:`ToolRunError` before any statement."""
    run = _short(run_id, ID_MAX, "run_id")
    app = _uuid(app_id, "app_id") if isinstance(app_id, str) and app_id else None
    if app is None:
        raise ToolRunError("app_id")
    row = (await db.execute(text(_CLAIMED_SQL), {"run": run, "app": app})).first()
    return row is not None


@dataclass(frozen=True)
class ToolRun:
    """One row of :func:`last_runs`. It holds no member, no run id and no
    chat: the approver reads how the code ran, not who ran it."""

    phase: str
    outcome: str
    version: int | None
    exit_code: int | None
    wall_ms: int | None
    api_reads: int
    writes_held: int
    writes_approved: int
    writes_refused: int
    error_class: str | None
    started_at: datetime
    ended_at: datetime | None


async def last_runs(db: Any, app_id: str, limit: int = LAST_RUNS) -> list[ToolRun]:
    """The newest *limit* rows of the package *app_id* in the bound org,
    newest first (SBX-6c, §12.7 decision 11).

    *db* is a session that the caller opened with ``tenant_session()``, so
    RLS binds the statement. A bad *app_id* or *limit* raises
    :class:`ToolRunError` before any statement. *limit* is 1 to
    :data:`LAST_RUNS`. The read takes no lock and writes nothing."""
    app = _uuid(app_id, "app_id") if isinstance(app_id, str) and app_id else None
    if app is None:
        raise ToolRunError("app_id")
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= LAST_RUNS:
        raise ToolRunError("limit")
    rows = (await db.execute(text(_LAST_RUNS_SQL), {"app": app, "limit": limit})).all()
    return [ToolRun(phase=str(r[0]), outcome=str(r[1]),
                    version=None if r[2] is None else int(r[2]),
                    exit_code=None if r[3] is None else int(r[3]),
                    wall_ms=None if r[4] is None else int(r[4]), api_reads=int(r[5]),
                    writes_held=int(r[6]), writes_approved=int(r[7]),
                    writes_refused=int(r[8]),
                    error_class=None if r[9] is None else str(r[9]),
                    started_at=r[10], ended_at=r[11]) for r in rows]


async def builds_by_member(db: Any, lo: datetime, hi: datetime) -> dict[str, int]:
    """The count of ``build`` rows of each member of the bound org, started in
    ``[lo, hi)``, keyed by the lower-cased email (ORG-USAGE-1).

    *db* is a session that the caller opened with ``tenant_session()``, so
    RLS binds the statement. The read takes no lock and writes nothing."""
    rows = (await db.execute(text(_BUILDS_BY_MEMBER_SQL), {"lo": lo, "hi": hi})).all()
    return {str(r[0]): int(r[1]) for r in rows}


__all__ = [
    "BACKENDS",
    "LAST_RUNS",
    "OUTCOMES",
    "PHASES",
    "SIGNALS",
    "ToolRun",
    "ToolRunError",
    "builds_by_member",
    "check_row",
    "claim_repair",
    "has_build_row",
    "last_runs",
    "record_run",
    "repair_claimed",
]
