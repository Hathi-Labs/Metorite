"""The one writer and reader of ``tool_gaps`` (SBX-1a, task 3800).

Spec: ``project-docs/specs/agent_sandbox.md`` §6.1, §7.4 and §9.2.
Migration: the file that creates ``tool_gaps`` (504 at merge, 502 at build).
``tests/unit/test_user_tool_registry.py`` runs this SQL on a real Postgres as
the NOBYPASSRLS role, and ``tests/unit/test_tool_gap_detection.py`` holds the
refusals.

**One row for each no-match call of ``find_tools``.** The hook of the
orchestrator (``orchestrator/tool_gap_path.py``) calls :func:`record_gap`
once for each such call. The route ``GET /studio/tool-gaps``
(``routes/studio/tool_gaps.py``) calls :func:`gap_summary`. This module reads
no flag, and the callers read theirs first.

**The build half (SBX-4b2, task 4049, §12.4 decision 14).** ``build_tool``
reads one row with :func:`read_gap`. :func:`set_gap_outcome` moves a row from
``no_match`` to ``declined`` or ``build_failed`` only, in one UPDATE, and it
refuses each other move. ``tests/unit/test_user_tool_registry.py`` holds its
R8 case.

**The tries of one need (task 6028).** A failed build leaves its row
``no_match``. :func:`same_need_ids` gives the gaps of one need of one
member, and ``user_tool_runs.build_tries`` counts their builds. The caller
moves the row to ``build_failed`` at the third one.

**The move to built (SBX-5b3, task 4294, §12.6 decisions 3 and 18).**
:func:`set_gap_outcome` also moves a row from ``no_match`` to ``built``, and
only with the id of the new package. That move sets ``app_id`` in the same
UPDATE. Only ``packages_store.persist_tool`` calls it, in the transaction
that creates the package and its version 1. A call for ``built`` with no
package id raises :class:`ToolGapError` (``outcome``).

**The core-tool candidate mark (SBX-22, task 4173, §12 cohesion rule 3).**
:func:`gap_summary` counts, for the need of each row, the distinct
``app_id`` of the ``built`` rows of the bound org in the same window. Two
needs are the same need when :func:`normalise_need` gives the same text for
both: a Unicode casefold, one space for each run of white space, and a strip.
No model, no embedding and no other column take part. The count is done in
Python over the ``built`` rows of the bound org, and not in SQL, because
``lower()`` of Postgres is not a Unicode casefold, and one function must
decide both sides. A need with :data:`CORE_CANDIDATE_MIN` builds or more is a
core-tool candidate. The mark is read-only. It builds no core tool.

**The text of a row.** ``need`` is the query of the model, 1 to
:data:`NEED_MAX` characters, and it stays in the tenant. Each other column
holds an id, a category key or a fixed word. :func:`record_gap` checks each
CHECK of the migration before the database, so a bad row raises
:class:`ToolGapError` and never drops in silence.

**Tenancy (R5).** Each function takes a session that the caller opened with
``tenant_session()``, so RLS binds each statement, and each statement on
``tool_gaps`` names the bound org too. No function takes an org. The org of a
new row comes from the column DEFAULT, the bound tenant.

**The chat.** A foreign key check skips RLS. So the INSERT selects the chat
from ``chat_session`` under the bound tenant, as ``orchestrator/card_record.py``
does. A chat of another org, or no chat, gives no row, and
:func:`record_gap` answers None.
"""

from __future__ import annotations

import re
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import text

#: The values of ``tool_gaps.answer`` (``agent_sandbox.md`` §7.4).
ANSWERS: tuple[str, ...] = ("tool", "compose", "none", "unsure")
#: The values of ``tool_gaps.outcome`` (§7.4, §12.1 decision 3). SBX-1a
#: writes the first five, and SBX-4 the last three.
OUTCOMES: tuple[str, ...] = (
    "existing", "reuse", "compose", "no_match", "unsure", "declined", "built", "build_failed",
)
#: The outcomes that :func:`set_gap_outcome` may write with no package id
#: (§12.4 decision 14). ``built`` needs the id of the package, so it is not
#: here (:data:`BUILT`).
BUILD_OUTCOMES: tuple[str, ...] = ("declined", "build_failed")
#: The outcome of a persisted build (§12.6 decision 3). Only
#: ``packages_store.persist_tool`` writes it, with the package id.
BUILT = "built"
#: The one outcome that :func:`set_gap_outcome` moves a row from.
MOVE_FROM = "no_match"
#: The longest need, in characters.
NEED_MAX = 280
#: The most ids in ``candidates``.
CANDIDATES_MAX = 10
#: The most characters of the ids, joined with a comma.
CANDIDATES_CHARS = 2000
#: The longest member address, thread id and run id.
EMAIL_MAX = 320
ID_MAX = 200
#: The days of the counts and the rows of :func:`gap_summary`.
SUMMARY_DAYS = 30
#: The most rows of :func:`gap_summary`.
SUMMARY_ROWS = 50
#: The builds of one need that make it a core-tool candidate (SBX-22).
CORE_CANDIDATE_MIN = 2
#: Task 6028: the hours and the most rows of :func:`same_need_ids`.
SAME_NEED_HOURS = 24
SAME_NEED_ROWS = 200

_CATEGORY = re.compile(r"[a-z0-9-]{1,40}")
_SPACES = re.compile(r"\s+")
_CANDIDATE = re.compile(r"\S{1,200}")

_BOUND_ORG = "CAST(NULLIF(current_setting('app.tenant_id', true), '') AS uuid)"

#: The insert. It selects the chat under the bound tenant, so a chat of
#: another org, or no chat, gives no row. The org comes from the column
#: DEFAULT, and the policy checks it.
_INSERT_SQL = (
    "INSERT INTO tool_gaps (member_email, thread_id, run_id, need, category, "
    "candidates, answer, outcome, app_id) "
    "SELECT :member, s.id, :run, :need, :category, CAST(:candidates AS text[]), "
    ":answer, :outcome, CAST(:app AS uuid) "
    "FROM chat_session s WHERE s.id = :thread "
    "RETURNING CAST(id AS text)"
)

#: The counts of the last *days* days, by outcome and by category.
_COUNTS_SQL = (
    "SELECT 'outcome', outcome, count(*) FROM tool_gaps "
    f"WHERE organization_id = {_BOUND_ORG} "
    "AND created_at > now() - make_interval(days => :days) GROUP BY outcome "
    "UNION ALL "
    "SELECT 'category', category, count(*) FROM tool_gaps "
    f"WHERE organization_id = {_BOUND_ORG} "
    "AND created_at > now() - make_interval(days => :days) GROUP BY category"
)

#: The newest rows of the last *days* days: the need, the category, the
#: outcome and the time only.
_ROWS_SQL = (
    "SELECT need, category, outcome, created_at FROM tool_gaps "
    f"WHERE organization_id = {_BOUND_ORG} "
    "AND created_at > now() - make_interval(days => :days) "
    "ORDER BY created_at DESC, id DESC LIMIT :limit"
)

#: The need and the package of each ``built`` row of the last *days* days. A
#: package that two rows name, or that one row names twice, is one build.
_BUILT_SQL = (
    "SELECT DISTINCT need, app_id FROM tool_gaps "
    f"WHERE organization_id = {_BOUND_ORG} AND outcome = '{BUILT}' "
    "AND app_id IS NOT NULL "
    "AND created_at > now() - make_interval(days => :days)"
)


#: One row of the bound org, by id.
_READ_SQL = (
    "SELECT CAST(id AS text), member_email, thread_id, run_id, need, outcome, created_at "
    f"FROM tool_gaps WHERE id = CAST(:id AS uuid) AND organization_id = {_BOUND_ORG}"
)

#: Task 6028: the open and the failed gaps of the member of one row, newest
#: first, with the need of each one and the need of the row itself. The
#: member comes from the row, never from a caller. RLS binds both reads, and
#: each side names the bound org too.
_MEMBER_NEEDS_SQL = (
    "SELECT CAST(o.id AS text), o.need, t.need FROM tool_gaps t "
    "JOIN tool_gaps o ON o.organization_id = t.organization_id "
    "AND o.member_email = t.member_email "
    f"WHERE t.id = CAST(:id AS uuid) AND t.organization_id = {_BOUND_ORG} "
    f"AND o.organization_id = {_BOUND_ORG} "
    f"AND o.outcome IN ('{MOVE_FROM}', 'build_failed') "
    "AND o.created_at > now() - make_interval(hours => :hours) "
    "ORDER BY o.created_at DESC, o.id DESC LIMIT :limit"
)

#: The one move of the build half. The WHERE holds the old outcome, so a
#: second move, or a move from another outcome, changes no row. It is one
#: statement, so no read comes between the check and the write.
_MOVE_SQL = (
    "UPDATE tool_gaps SET outcome = :outcome "
    f"WHERE id = CAST(:id AS uuid) AND organization_id = {_BOUND_ORG} "
    f"AND outcome = '{MOVE_FROM}' "
    "RETURNING CAST(id AS text)"
)

#: The move to ``built`` (SBX-5b3). It sets the package id in the same
#: statement, and the WHERE holds the old outcome, as :data:`_MOVE_SQL` does.
_MOVE_BUILT_SQL = (
    f"UPDATE tool_gaps SET outcome = '{BUILT}', app_id = CAST(:app AS uuid) "
    f"WHERE id = CAST(:id AS uuid) AND organization_id = {_BOUND_ORG} "
    f"AND outcome = '{MOVE_FROM}' "
    "RETURNING CAST(id AS text)"
)


class ToolGapError(ValueError):
    """A row that the CHECKs of ``tool_gaps`` would refuse. ``code`` names the
    column, and the message never holds the value."""

    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__(f"tool_gaps refused the value of {code}")


@dataclass(frozen=True)
class GapRow:
    """One row of the gap view: no member, no chat and no id."""

    need: str
    category: str
    outcome: str
    created_at: datetime
    #: The distinct built tools that answer the same need (SBX-22).
    built_count: int = 0
    #: True when ``built_count`` is :data:`CORE_CANDIDATE_MIN` or more.
    core_candidate: bool = False


@dataclass(frozen=True)
class GapRecord:
    """One row of the bound org, for ``build_tool`` (§12.4 decision 12)."""

    id: str
    member_email: str
    thread_id: str
    run_id: str
    need: str
    outcome: str
    created_at: datetime


@dataclass(frozen=True)
class GapSummary:
    """The gap view of the bound org (``agent_sandbox.md`` §9.2)."""

    days: int
    by_outcome: dict[str, int]
    by_category: dict[str, int]
    rows: tuple[GapRow, ...]


def normalise_need(need: str) -> str:
    """The key of a need: a Unicode casefold, one space for each run of white
    space, and a strip. Pure. Two gap rows ask for the same need when their
    keys are equal (SBX-22)."""
    return _SPACES.sub(" ", str(need).casefold()).strip()


def _short(value: object, limit: int, code: str) -> str:
    if not isinstance(value, str) or not value or len(value) > limit or "\x00" in value:
        raise ToolGapError(code)
    return value


def check_row(
    *, member: str, thread_id: str, run_id: str, need: str, category: str,
    candidates: Sequence[str], answer: str, outcome: str, app_id: str | None,
) -> dict[str, Any]:
    """The parameters of the INSERT, or :class:`ToolGapError`. Pure. Each
    check is a CHECK of the migration, so the database refuses nothing that
    passes here."""
    email = _short(member, EMAIL_MAX, "member_email")
    if email != email.strip().lower() or "@" not in email:
        raise ToolGapError("member_email")
    thread = _short(thread_id, ID_MAX, "thread_id")
    run = _short(run_id, ID_MAX, "run_id")
    if not isinstance(need, str) or not 1 <= len(need) <= NEED_MAX or "\x00" in need:
        raise ToolGapError("need")
    if not isinstance(category, str) or not _CATEGORY.fullmatch(category):
        raise ToolGapError("category")
    ids = list(candidates) if isinstance(candidates, list | tuple) else None
    if ids is None or len(ids) > CANDIDATES_MAX:
        raise ToolGapError("candidates")
    if any(not isinstance(i, str) or not _CANDIDATE.fullmatch(i) for i in ids):
        raise ToolGapError("candidates")
    if len(",".join(ids)) > CANDIDATES_CHARS:
        raise ToolGapError("candidates")
    if answer not in ANSWERS:
        raise ToolGapError("answer")
    if outcome not in OUTCOMES:
        raise ToolGapError("outcome")
    app: str | None = None
    if app_id is not None:
        try:
            app = str(uuid.UUID(str(app_id)))
        except ValueError:
            raise ToolGapError("app_id") from None
    return {"member": email, "thread": thread, "run": run, "need": need,
            "category": category, "candidates": ids, "answer": answer,
            "outcome": outcome, "app": app}


async def record_gap(
    db: Any, *, member: str, thread_id: str, run_id: str, need: str, category: str,
    candidates: Sequence[str], answer: str, outcome: str, app_id: str | None = None,
) -> str | None:
    """Write one ``tool_gaps`` row in the bound org, and give its id.

    *db* is a session that the caller opened with ``tenant_session()``. The
    member, the thread and the run are the run's own, never a tool argument.
    A bad value raises :class:`ToolGapError` before any statement. A chat
    that the bound tenant cannot see gives no row and None."""
    params = check_row(member=member, thread_id=thread_id, run_id=run_id, need=need,
                       category=category, candidates=candidates, answer=answer,
                       outcome=outcome, app_id=app_id)
    row = (await db.execute(text(_INSERT_SQL), params)).first()
    return None if row is None else str(row[0])


async def gap_summary(
    db: Any, *, days: int = SUMMARY_DAYS, limit: int = SUMMARY_ROWS,
) -> GapSummary:
    """The gap view of the bound org: the counts by outcome and by category
    of the last *days* days, and the *limit* newest rows of those days.

    *db* is a session that the caller opened with ``tenant_session()``. A
    row holds the need, the category, the outcome, the time, and the build
    count and the core-tool mark of its need (SBX-22)."""
    days = max(1, min(int(days), 366))
    limit = max(1, min(int(limit), SUMMARY_ROWS))
    by_outcome: dict[str, int] = {}
    by_category: dict[str, int] = {}
    for kind, key, count in (await db.execute(text(_COUNTS_SQL), {"days": days})).all():
        (by_outcome if kind == "outcome" else by_category)[str(key)] = int(count)
    rows = (await db.execute(text(_ROWS_SQL), {"days": days, "limit": limit})).all()
    builds: dict[str, set[str]] = {}
    for need, app in (await db.execute(text(_BUILT_SQL), {"days": days})).all():
        builds.setdefault(normalise_need(need), set()).add(str(app))
    counts = [len(builds.get(normalise_need(r[0]), ())) for r in rows]
    return GapSummary(
        days=days, by_outcome=by_outcome, by_category=by_category,
        rows=tuple(GapRow(need=str(r[0]), category=str(r[1]), outcome=str(r[2]),
                          created_at=r[3], built_count=n,
                          core_candidate=n >= CORE_CANDIDATE_MIN)
                   for r, n in zip(rows, counts, strict=True)))


def _gap_uuid(gap_id: object) -> str | None:
    """The canonical text of a UUID, or None for each other value."""
    if not isinstance(gap_id, str) or not gap_id or len(gap_id) > 64:
        return None
    try:
        return str(uuid.UUID(gap_id))
    except ValueError:
        return None


async def read_gap(db: Any, gap_id: str) -> GapRecord | None:
    """The row *gap_id* of the bound org, or None.

    *db* is a session that the caller opened with ``tenant_session()``.
    *gap_id* can come from the model, so a value that is not a UUID gives
    None with no statement. A row of another org gives None too."""
    gid = _gap_uuid(gap_id)
    if gid is None:
        return None
    row = (await db.execute(text(_READ_SQL), {"id": gid})).first()
    if row is None:
        return None
    return GapRecord(id=str(row[0]), member_email=str(row[1]), thread_id=str(row[2]),
                     run_id=str(row[3]), need=str(row[4]), outcome=str(row[5]),
                     created_at=row[6])


async def same_need_ids(db: Any, gap_id: str) -> list[str]:
    """The ids of the gaps that ask for the need of *gap_id* (task 6028): the
    gaps of the same member, in the bound org, of the last
    :data:`SAME_NEED_HOURS` hours, that are open or failed. *gap_id* is
    always one of them. Two needs are the same need when
    :func:`normalise_need` gives one key for both.

    *db* is a session that the caller opened with ``tenant_session()``. A
    *gap_id* that is not a UUID raises :class:`ToolGapError` before any
    statement, so a bad id never reads as "no gap"."""
    gid = _gap_uuid(gap_id)
    if gid is None:
        raise ToolGapError("id")
    rows = (await db.execute(text(_MEMBER_NEEDS_SQL), {
        "id": gid, "hours": SAME_NEED_HOURS, "limit": SAME_NEED_ROWS})).all()
    found = [str(r[0]) for r in rows if normalise_need(r[1]) == normalise_need(r[2])]
    return list(dict.fromkeys([gid, *found]))


async def set_gap_outcome(db: Any, gap_id: str, outcome: str, *,
                          app_id: str | None = None) -> bool:
    """Move the row *gap_id* of the bound org from ``no_match`` to *outcome*.
    True when a row moved.

    *db* is a session that the caller opened with ``tenant_session()``. An
    *outcome* that is not in :data:`BUILD_OUTCOMES`, or a *gap_id* that is
    not a UUID, raises :class:`ToolGapError` before any statement. A row in
    another outcome, a row of another org, or no row gives False.

    *outcome* :data:`BUILT` needs *app_id*, the UUID of the new package, and
    the UPDATE writes it to ``app_id`` (SBX-5b3). ``built`` with no
    *app_id* raises ``outcome``. An *app_id* with another outcome, or one
    that is not a UUID, raises ``app_id``."""
    gid = _gap_uuid(gap_id)
    if outcome == BUILT and app_id is not None:
        app = _gap_uuid(app_id)
        if app is None:
            raise ToolGapError("app_id")
        if gid is None:
            raise ToolGapError("id")
        row = (await db.execute(text(_MOVE_BUILT_SQL), {"id": gid, "app": app})).first()
        return row is not None
    if outcome not in BUILD_OUTCOMES:
        raise ToolGapError("outcome")
    if app_id is not None:
        raise ToolGapError("app_id")
    if gid is None:
        raise ToolGapError("id")
    row = (await db.execute(text(_MOVE_SQL), {"id": gid, "outcome": outcome})).first()
    return row is not None
