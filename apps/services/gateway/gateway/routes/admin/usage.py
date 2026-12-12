"""The usage report of Organisation: ``GET /admin/usage/members`` (ORG-USAGE-1).

Spec: ``project-docs/specs/launch_surface.md`` §12 (D273). Metorite task 6259.

One row for each member of the roster, with five counts over the last 7 days
in India: days active, questions asked, AI used, apps used and last active.
A member with no activity gets a row of zeros, and that row is the reason for
the report. Above the rows, the company line. Under them, the rest line: the
credits of no member, or of a person who is not on the roster. So the AI
column adds up to the company total.

**One set of people** (fix round 1). The company line counts the members with
status ``active`` only: ``members`` is M, ``used`` is N (M members with one or
more days active), and ``questions`` sums their rows. An ``invited`` or a
``suspended`` member keeps a row, and the web app draws it under the set,
not counted. ``credits`` is the total of the whole company, so the rows and
the rest line add up to it.

``GET /admin/usage/status`` is the check that the Organisation page asks on
load. It has the gates of the report, runs no SQL, and answers
``{"on": true}``. The report read runs only when an admin opens the tab.

## Who may read it

* ``MEMBER_USAGE_ORGS`` must hold the org of the session, or the route
  answers 404 first (``_common.member_usage_allowed``).
* Then the package floor ``require_admin_user``, and ``admin:audit:read``
  through the one permission check, ``require_permission``. A manager holds
  ``admin:members:read`` and not ``admin:audit:read``, so a manager gets 403.
  The owner holds ``*``, and ``has()`` reads the wildcard. No new grant word.
* Each refusal comes before any read and before the Console hop.

## The rules of the read (§12.3, §12.5)

* **Counts only.** Each statement below selects a count, a set of days or the
  latest time. No statement selects a text column of a message, a task or a
  tool run. ``test_org_usage_sql.py`` reads the SQL of this module and fails
  on each column that §12.5 rule 1 names.
* **The tenant comes from the session.** The reads run in one
  ``_tenant_session()`` under FORCE RLS, and each statement also names the org
  that ``get_org_id`` resolved from the session (defence in depth). No query
  parameter and no body names an org or a person.
* **The email join is lower-cased.** Each statement groups by
  ``lower(<email>)``, and the roster key is ``lower(app_user.email)``.
* **The window is 7 India days, today included** (``REPORT_TZ``, the
  Console's ``store.RANGE_TZ``). The Console door reads the same days.
* **The session closes before the Console hop.** A slow Console holds no
  database connection.
* **The Console can be out.** Then each credit is ``null`` and
  ``ai.available`` is false. The counts of this gateway still show (§12.8 i).

## Cost

The window statements carry the org and ``created_at``. No index on
``chat_message.created_at`` exists until ORG-USAGE-2, so the window read
scans the rows of the org (``chat_message_org_idx``) and filters the window.
The last-active statement reads the last ``LAST_ACTIVE_DAYS`` (90) days, so
the org and that window bound it too.
``test_org_usage_r8.py`` reads the plan as the app role. The flag stays empty
for each customer org until a person measures the read on production.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from datetime import time as day_time
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

from acb_auth import UserContext, get_current_user, require_permission
from acb_auth.console_resolve import (
    ConsoleBillingUnavailable,
    billing_read_on_console,
    is_wired,
)
from fastapi import Depends, HTTPException
from gateway.routes.admin._common import (
    _log,
    _tenant_session,
    get_org_id,
    member_usage_allowed,
    require_admin_user,
    router,
)
from sqlalchemy import text

#: The capability that opens the report (§12.4). It is in ``CAPABILITIES``.
AUDIT_READ = "admin:audit:read"

#: The days of the report: the last 7 India days, today included.
USAGE_WINDOW_DAYS = 7

#: The days that the last-active read looks back, today included. A member
#: with no act in them reads "Not in 90 days" (§12.3).
LAST_ACTIVE_DAYS = 90

#: A day is a calendar day in India. The Console's ``store.RANGE_TZ`` is the
#: same name, and ``test_org_usage_sql.py`` holds the two equal.
REPORT_TZ = "Asia/Kolkata"

#: The apps that the report counts, by the act of the member (§12.3).
APP_CHAT = "chat"
APP_PROJECTS = "projects"
APP_STUDIO = "studio"

#: The Console's word for credits with no member (``store.UNATTRIBUTED_ACTIVITY``).
_UNATTRIBUTED = "unattributed"

_FOUR_PLACES = Decimal("0.0001")


# ── The SQL. Counts, days and times only (§12.5 rule 1) ─────────────────────

#: The roster that the Members tab reads, each status but ``removed``.
ROSTER_SQL = """
SELECT u.email AS email,
       lower(u.email) AS email_key,
       u.display_name AS display_name,
       u.status AS status
  FROM app_user u
 WHERE u.organization_id = CAST(:org AS uuid)
   AND u.status <> 'removed'
 ORDER BY lower(u.email)
"""

#: The questions of each member in the window: member turns, any case of the
#: email. NULL and TRUE of ``member_typed`` count, FALSE (a tap) does not.
QUESTIONS_SQL = """
SELECT lower(m.author_email) AS email_key,
       COUNT(*) AS questions,
       array_agg(DISTINCT to_char(m.created_at AT TIME ZONE CAST(:tz AS text),
                                  'YYYY-MM-DD')) AS days
  FROM chat_message m
 WHERE m.organization_id = CAST(:org AS uuid)
   AND m.role = 'user'
   AND m.member_typed IS NOT FALSE
   AND m.author_email IS NOT NULL
   AND m.created_at >= :lo
   AND m.created_at < :hi
 GROUP BY lower(m.author_email)
"""

#: The tasks that each member made by hand in the window.
#:
#: A copy of a recurring task is no hand act (fix round 2). Each close of a
#: recurring task makes the next copy (``recurrence.spawn_successor``): it
#: carries ``source`` and ``recurrence_id``, keeps the series creator as
#: ``created_by``, and takes ``created_at = now()``. So a member who made a
#: weekly task months ago would show as active each week that a colleague
#: closes it. The first row of a series is the hand act. Each later row of
#: the same ``recurrence_id`` is a copy, and the statement leaves it out. The
#: partial index ``idx_pm_tasks_recurrence`` serves the probe. A series that
#: "Stop repeating" detached keeps no ``recurrence_id``, so its copies made
#: before the stop count again: that is a known limit.
TASKS_SQL = """
SELECT lower(t.created_by) AS email_key,
       COUNT(*) AS tasks,
       array_agg(DISTINCT to_char(t.created_at AT TIME ZONE CAST(:tz AS text),
                                  'YYYY-MM-DD')) AS days
  FROM pm_tasks t
 WHERE t.organization_id = CAST(:org AS uuid)
   AND t.source = 'manual'
   AND (t.recurrence_id IS NULL
        OR NOT EXISTS (SELECT 1 FROM pm_tasks f
                        WHERE f.recurrence_id = t.recurrence_id
                          AND f.organization_id = t.organization_id
                          AND (f.created_at, f.id) < (t.created_at, t.id)))
   AND t.created_at >= :lo
   AND t.created_at < :hi
 GROUP BY lower(t.created_by)
"""

#: The ``build`` steps of a user tool that each member started in the window.
BUILDS_SQL = """
SELECT lower(r.member_email) AS email_key,
       COUNT(*) AS builds
  FROM user_tool_runs r
 WHERE r.organization_id = CAST(:org AS uuid)
   AND r.phase = 'build'
   AND r.started_at >= :lo
   AND r.started_at < :hi
 GROUP BY lower(r.member_email)
"""

#: The latest question or task made by hand of each member, in the last
#: ``LAST_ACTIVE_DAYS`` days. The bound keeps the read inside the org and a
#: window, as the window statements are. It answers the India day, as
#: ``YYYY-MM-DD``, and never a time (§12.2). A recurring copy is left out, as
#: in ``TASKS_SQL``.
LAST_ACTIVE_SQL = """
SELECT a.email_key AS email_key,
       to_char(MAX(a.at) AT TIME ZONE CAST(:tz AS text), 'YYYY-MM-DD') AS last_on
  FROM (
        SELECT lower(m.author_email) AS email_key, MAX(m.created_at) AS at
          FROM chat_message m
         WHERE m.organization_id = CAST(:org AS uuid)
           AND m.role = 'user'
           AND m.member_typed IS NOT FALSE
           AND m.author_email IS NOT NULL
           AND m.created_at >= :since
         GROUP BY lower(m.author_email)
        UNION ALL
        SELECT lower(t.created_by) AS email_key, MAX(t.created_at) AS at
          FROM pm_tasks t
         WHERE t.organization_id = CAST(:org AS uuid)
           AND t.source = 'manual'
           AND (t.recurrence_id IS NULL
                OR NOT EXISTS (SELECT 1 FROM pm_tasks f
                                WHERE f.recurrence_id = t.recurrence_id
                                  AND f.organization_id = t.organization_id
                                  AND (f.created_at, f.id) < (t.created_at, t.id)))
           AND t.created_at >= :since
         GROUP BY lower(t.created_by)
       ) a
 GROUP BY a.email_key
"""

#: Each statement of the read, for the source fence and the plan test.
READ_STATEMENTS: tuple[str, ...] = (
    ROSTER_SQL, QUESTIONS_SQL, TASKS_SQL, BUILDS_SQL, LAST_ACTIVE_SQL,
)


# ── The window ───────────────────────────────────────────────────────────────


def report_window(now: datetime | None = None) -> tuple[date, date, datetime, datetime]:
    """``(start, end, lo, hi)``: the last 7 India days, today included.

    ``start`` and ``end`` are the two inclusive days that the Console door
    takes. ``lo`` is midnight in India on ``start``, and ``hi`` is midnight
    after ``end``, the rule of the Console's ``_usage_window``.
    """
    tz = ZoneInfo(REPORT_TZ)
    today = (now or datetime.now(tz)).astimezone(tz).date()
    start = today - timedelta(days=USAGE_WINDOW_DAYS - 1)
    lo = datetime.combine(start, day_time.min, tzinfo=tz)
    hi = datetime.combine(today + timedelta(days=1), day_time.min, tzinfo=tz)
    return start, today, lo, hi


def last_active_since(now: datetime | None = None) -> datetime:
    """Midnight in India at the start of the last ``LAST_ACTIVE_DAYS`` days."""
    tz = ZoneInfo(REPORT_TZ)
    today = (now or datetime.now(tz)).astimezone(tz).date()
    return datetime.combine(
        today - timedelta(days=LAST_ACTIVE_DAYS - 1), day_time.min, tzinfo=tz
    )


# ── The gates ────────────────────────────────────────────────────────────────


async def require_member_usage_flag(
    user: UserContext = Depends(get_current_user),
) -> None:
    """404 unless ``MEMBER_USAGE_ORGS`` holds the org of the session.

    It reads ``user.organization_id`` and nothing else from the request.
    """
    if not member_usage_allowed(user.organization_id):
        raise HTTPException(status_code=404, detail="Not Found")


# ── The Console half ─────────────────────────────────────────────────────────


def _money(value: Decimal) -> str:
    return str(value.quantize(_FOUR_PLACES))


async def _console_credits(
    actor_email: str, start: date, end: date
) -> dict[str, Decimal] | None:
    """The credits of each member over the window, keyed by lower-cased email.

    ``None`` when the Console gives no answer that the report can use: an
    unwired box, an outage, a refusal, or an answer of another window. The
    key ``unattributed`` holds the credits of no member.
    """
    if not is_wired():
        _log.warning("usage_report.console_unwired")
        return None
    try:
        status_code, payload = await billing_read_on_console(
            "usage_members", actor_email=actor_email, window=(start, end),
        )
    except ConsoleBillingUnavailable as exc:
        _log.warning("usage_report.console_unavailable", error=str(exc)[:200])
        return None
    except Exception as exc:  # the counts must still show (§12.8 i)
        _log.warning("usage_report.console_failed", error=type(exc).__name__)
        return None
    rows = payload.get("rows") if isinstance(payload, dict) else None
    if status_code != 200 or not isinstance(rows, list):
        _log.warning("usage_report.console_refused", status=status_code)
        return None
    if payload.get("windowDays") != USAGE_WINDOW_DAYS:
        # A Console that ignored the window answers 30 days. Showing that
        # number beside 7 days of counts would be a wrong number.
        _log.warning("usage_report.console_window", days=payload.get("windowDays"))
        return None
    out: dict[str, Decimal] = {}
    try:
        for row in rows:
            key = str(row.get("member") or _UNATTRIBUTED).strip().lower()
            out[key] = out.get(key, Decimal(0)) + Decimal(str(row.get("credits") or "0"))
    except (ArithmeticError, AttributeError, ValueError):
        _log.warning("usage_report.console_shape")
        return None
    return out


# ── The route ────────────────────────────────────────────────────────────────


def _days(value: Any) -> set[str]:
    return {str(d) for d in (value or []) if d}


@router.get(
    "/usage/status",
    summary="The check of the usage report: on for this org and this admin",
    dependencies=[
        Depends(require_member_usage_flag),
        require_permission(AUDIT_READ),
    ],
)
async def usage_status(
    admin: UserContext = Depends(require_admin_user),
) -> dict[str, bool]:
    """200 when the report is on for the org and the caller may read it.

    The Organisation page asks this on load, and draws the Usage tab only on
    the 200. It has the gates of the report and runs no SQL, so a page open
    costs no read of the counts. 404 off the flag, 403 without the right.
    """
    return {"on": True}


@router.get(
    "/usage/members",
    summary="The usage report: counts of each member over the last 7 days",
    dependencies=[
        Depends(require_member_usage_flag),
        require_permission(AUDIT_READ),
    ],
)
async def usage_members(
    admin: UserContext = Depends(require_admin_user),
) -> dict[str, Any]:
    """One row for each roster member, the company line and the rest line."""
    start, end, lo, hi = report_window()
    window = {"lo": lo, "hi": hi, "tz": REPORT_TZ}
    async with _tenant_session() as db:
        org_id = await get_org_id(db, admin)
        org = {"org": org_id}
        roster = (await db.execute(text(ROSTER_SQL), org)).mappings().all()
        questions = (
            await db.execute(text(QUESTIONS_SQL), {**org, **window})
        ).mappings().all()
        tasks = (await db.execute(text(TASKS_SQL), {**org, **window})).mappings().all()
        builds = (
            await db.execute(text(BUILDS_SQL), {**org, "lo": lo, "hi": hi})
        ).mappings().all()
        last = (
            await db.execute(
                text(LAST_ACTIVE_SQL),
                {**org, "since": last_active_since(), "tz": REPORT_TZ},
            )
        ).mappings().all()

    # The Console hop runs after the session closed.
    credits = await _console_credits(admin.email or "", start, end)

    asked = {r["email_key"]: r for r in questions}
    made = {r["email_key"]: r for r in tasks}
    built = {r["email_key"]: int(r["builds"] or 0) for r in builds}
    latest = {r["email_key"]: r["last_on"] for r in last}

    rows: list[dict[str, Any]] = []
    shown_credits = Decimal(0)
    for member in roster:
        key = member["email_key"]
        q = asked.get(key)
        t = made.get(key)
        days = _days(q["days"] if q else None) | _days(t["days"] if t else None)
        apps = []
        if q:
            apps.append(APP_CHAT)
        if t:
            apps.append(APP_PROJECTS)
        if built.get(key):
            apps.append(APP_STUDIO)
        mine = None
        if credits is not None:
            spent = credits.get(key, Decimal(0))
            shown_credits += spent
            mine = _money(spent)
        at = latest.get(key)
        rows.append({
            "email": member["email"],
            "name": member["display_name"] or "",
            "status": member["status"],
            "days_active": len(days),
            "questions": int(q["questions"]) if q else 0,
            "credits": mine,
            "apps": apps,
            # The India day, never a time (§12.2: no unit below a day).
            "last_active": str(at) if at is not None else None,
        })

    total = sum(credits.values(), Decimal(0)) if credits is not None else None
    # One set of people (fix round 1): the company line counts the members
    # with status `active`. Each other row stays, not counted.
    members = [r for r in rows if r["status"] == "active"]
    return {
        "window": {
            "start": start.isoformat(),
            "end": end.isoformat(),
            "days": USAGE_WINDOW_DAYS,
            "tz": REPORT_TZ,
        },
        "rows": rows,
        "company": {
            "members": len(members),
            "used": sum(1 for r in members if r["days_active"] > 0),
            "questions": sum(r["questions"] for r in members),
            "credits": _money(total) if total is not None else None,
        },
        "rest": {
            "credits": _money(total - shown_credits) if total is not None else None,
        },
        "ai": {"available": credits is not None},
    }
