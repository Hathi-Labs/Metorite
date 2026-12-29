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

``GET /admin/usage/members.csv`` is the same report as a CSV file
(ORG-USAGE-2c). Both routes call ``_report``, so they read the same rows,
with the same gates, parameters and 422s. ``report_csv`` writes the columns
of the tab (``CSV_HEADINGS``), the rest line and the company line, and
nothing more (§12.5 rule 5). It writes through the gateway's one CSV writer,
``gateway.csv_export``, with the BOM and the formula guard. A credit that
the Console did not give is an empty cell, never 0. The file name is
``usage-<start>-to-<end>.csv``.

``GET /admin/usage/status`` is the check that the Organisation page asks on
load. It has the gates of the report, runs no SQL, and answers
``{"on": true}``. The report read runs only when an admin opens the tab.

## The member's own read (ORG-USAGE-3a, task 6261)

``GET /auth/me/usage`` answers the row of the session member, with the same
five counts over the same 7 days. It runs the same four statements, through
``_read_counts``, with the member key fixed in the SQL. So one query serves
both routes, and the four statements read no row of a colleague. The build
count (``builds_by_member``) still counts each member of the org, and the
route keeps only the caller's key. It takes no query parameter and no body.
The member and the org come from the session (R5). The flag gate comes
first, as above. It needs no admin right, because a member reads only their
own row. A caller whose access is not active gets 403, as in
``my_integrations``.

The last-active column also reads the visit stamp, ``app_user.last_active_at``
(ORG-USAGE-3b, task 6313). ``GET /auth/me`` writes it once each India day
(``me._stamp_visit``), and only when the flag holds the org. The routes of
this module write nothing.

The AI number comes from the ``self`` scope of the Console activity door,
with the window of the report (``_own_credits``). That door names only the
acting member, so no request can read a colleague's number. Nothing here
writes.

``GET /auth/me/usage/status`` is the check that the account menu asks on
each load of the shell (fix round 1). It has the gates of the own read, the
flag and active access, and it runs no SQL and makes no Console call. The
menu shows "Your usage" only on its 200. The own read runs only when the
member opens the page.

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
  latest India day. No statement selects a text column of a message, a task or a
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
* **Or the window is a range** (ORG-USAGE-2b, task 6260). ``start`` and
  ``end`` are two ISO dates, India days, both inside. The rules are the rules
  of the Console's ``_usage_window``. An end before the start gets 422, and so
  does a span over ``USAGE_MAX_DAYS`` (365). The gateway never clamps a range.
  An end after today is allowed, as the Console allows it, and those days
  count zero. Only one of the two dates gets 422, because the report always
  names both days. ``requested_window`` holds the rules, and ``range_window``
  makes the one India cut that the default window uses too.
* **The session closes before the Console hop.** A slow Console holds no
  database connection.
* **The Console can be out.** Then each credit is ``null`` and
  ``ai.available`` is false. The counts of this gateway still show (§12.8 i).

## Cost

The window statements carry the org and ``created_at``. ORG-USAGE-2a
(migration 790) adds ``idx_chat_message_org_created_user`` on
``chat_message (organization_id, created_at)``, so the window read can use
the index for the org and the window. ``test_org_usage_index_r8.py`` reads
that plan.
The last-active statement reads the last ``LAST_ACTIVE_DAYS`` (90) days, so
the org and that window bound it too.
``test_org_usage_r8.py`` reads the plan as the app role. ``MEMBER_USAGE_ORGS``
is ``*`` since 2026-12-13 (owner answer 9de972db), so the read runs for each
org.
"""

from __future__ import annotations

import asyncio
import math
import re
import unicodedata
from datetime import date, datetime, timedelta
from datetime import time as day_time
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, NamedTuple
from zoneinfo import ZoneInfo

from acb_auth import UserContext, get_current_user, require_permission
from acb_auth.console_resolve import (
    ConsoleBillingUnavailable,
    billing_read_on_console,
    is_wired,
)
from fastapi import Depends, HTTPException, Query, Response
from gateway.csv_export import attachment_headers, csv_document
from gateway.routes.admin._common import (
    _log,
    _tenant_session,
    get_org_id,
    member_usage_allowed,
    require_admin_user,
    router,
)
from gateway.routes.admin.me import me_router
from gateway.studio.user_tool_runs import builds_by_member
from sqlalchemy import text

#: The capability that opens the report (§12.4). It is in ``CAPABILITIES``.
AUDIT_READ = "admin:audit:read"

#: The days of the report: the last 7 India days, today included.
USAGE_WINDOW_DAYS = 7

#: The longest range of the report, in days. The Console's
#: ``store.USAGE_MAX_DAYS`` is the same number, and ``test_org_usage_sql.py``
#: holds the two equal. A longer range gets 422 and is never clamped.
USAGE_MAX_DAYS = 365

#: The first day that a range may start on. The last day that a range may
#: end on is today plus ``USAGE_MAX_DAYS``. A date outside the two bounds gets
#: 422 (fix round 1). Without them, ``9999-12-31`` overflows the cut at
#: midnight after ``end``, and ``0001-01-01`` makes a bound that Postgres
#: refuses, so each was a 500. No row of the product is older than 2000.
RANGE_FIRST_DAY = date(2000, 1, 1)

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

#: The page of the Console activity read (``store.SPEND_PAGE_SIZE``). A full
#: page can leave rows out, so the own read cannot add an exact total from
#: it. ``test_org_usage_sql.py`` holds the two equal.
_ACTIVITY_PAGE = 100

_FOUR_PLACES = Decimal("0.0001")

#: The columns of the CSV (ORG-USAGE-2c): the headings of the Usage tab, in
#: its order (``usageTable.ts``, ``USAGE_COLUMNS``). The file holds no other
#: column (§12.5 rule 5). ``test_org_usage_sql.py`` holds the two equal.
CSV_HEADINGS: tuple[str, ...] = (
    "Member", "Days active", "Questions", "AI used", "Apps used", "Last active",
)

#: The rupee value of one credit when the Console sends no price (task 7139: on
#: Aroh it sends the saved one, as ``inrPerCredit``). The web app's ``RUPEES_PER_CREDIT``
#: (``settings/billing/lib/billing.ts``) is the same number, and
#: ``test_org_usage_sql.py`` holds the two equal. Only the company line of
#: the CSV shows a rupee value (D273 point 5).
RUPEES_PER_CREDIT = Decimal(10)


def rate_of(company: dict[str, Any]) -> Decimal | None:
    """The price of a credit for one company line. ``None``: show no rupees."""
    if "inr_per_credit" not in company:
        return RUPEES_PER_CREDIT
    raw = company["inr_per_credit"]
    return None if raw is None else Decimal(str(raw))


class ConsoleCredits(dict[str, Decimal]):
    """The credits by email, and the price that the Console sent, if it did."""

    #: Empty, or the one key ``inr_per_credit`` of the company line.
    price: dict[str, str | None]


def _cut(x: float, places: int) -> Decimal:
    """*x* cut to *places* digits after the point as ICU cuts it. ICU rounds
    the SHORTEST decimal text of the double (``repr``, which is the text of
    JavaScript's ``String(x)``), with a tie away from zero. The exact binary
    value gives another paisa on about one value in ten. *x* is finite.
    """
    return Decimal(repr(x)).quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)


def _intl(x: float, places: int, keep_zeros: bool) -> str:
    """*x* as ``Intl.NumberFormat("en-IN")`` writes it with at most *places*
    digits after the point (``_cut``). The whole part takes the one Indian
    grouping, ``number_system.group``. With *keep_zeros*, the fraction keeps
    all *places* digits, as a currency does. A negative value keeps its sign
    when the cut gives zero ("-0"), as Intl does. A value that is not finite
    gives the text of Intl too, and never raises (task 6482).
    """
    from acb_common import number_system

    if math.isnan(x):
        return "NaN"
    if math.isinf(x):
        return "-\u221e" if x < 0 else "\u221e"
    cut = _cut(x, places)
    whole, _, part = format(abs(cut), "f").partition(".")
    if not keep_zeros:
        part = part.rstrip("0")
    body = number_system.group(Decimal(whole), "indian") + (f".{part}" if part else "")
    # ``is_signed``, not ``cut < 0``: a negative zero is not less than zero.
    return f"-{body}" if cut.is_signed() else body


def _double(credits: Any) -> float:
    """``Number(credits)``. A signaling NaN reads as NaN, because ``float``
    refuses it."""
    value = Decimal(str(credits))
    return math.nan if value.is_nan() else float(value)


def usage_credits_text(credits: Any) -> str:
    """The credits as the tab writes them: ``formatCredits(Number(credits))``
    of ``billing.ts``. One digit below 100 for a number with a fraction, and
    none from 100 (ORG-USAGE-4a)."""
    x = _double(credits)
    places = 1 if abs(x) < 100 and not x.is_integer() else 0
    return _intl(x, places, keep_zeros=False)


def _rupees(credits: Any, rate: Decimal = RUPEES_PER_CREDIT) -> float:
    """``creditsToRupees(Number(credits))``: a double, as in the browser. So
    the card, the CSV and the tab agree to the paisa."""
    return _double(credits) * float(rate)


def usage_rupees_text(credits: Any, rate: Decimal = RUPEES_PER_CREDIT) -> str:
    """The rupee value of *credits* as the tab writes it:
    ``formatRupees(creditsToRupees(Number(credits)))``. The sign comes before
    the rupee sign, as Intl writes it."""
    body = _intl(_rupees(credits, rate), 2, keep_zeros=True)
    sign, digits = ("-", body[1:]) if body.startswith("-") else ("", body)
    return f"{sign}\u20b9{digits}"


#: The words of the rest line, as the tab writes them (``restLine``).
CSV_REST_WORDS = "Credits with no member, or of people who are not on the roster"


# ── The SQL. Counts and days only (§12.5 rule 1) ────────────────────────────
#
# Each statement takes ``:member``. NULL reads every member, for the report.
# A lower-cased email reads that member only, for the own read
# (ORG-USAGE-3a). So one statement serves both routes, and no statement of
# the own read reads the row of a colleague.

#: The roster that the Members tab reads, each status but ``removed``.
ROSTER_SQL = """
SELECT u.email AS email,
       lower(u.email) AS email_key,
       u.display_name AS display_name,
       u.status AS status
  FROM app_user u
 WHERE u.organization_id = CAST(:org AS uuid)
   AND u.status <> 'removed'
   AND (CAST(:member AS text) IS NULL OR lower(u.email) = CAST(:member AS text))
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
   AND (CAST(:member AS text) IS NULL OR lower(m.author_email) = CAST(:member AS text))
   AND m.created_at >= :lo
   AND m.created_at < :hi
 GROUP BY lower(m.author_email)
"""

#: The tasks that each member made by hand in the window.
#:
#: A copy of a recurring task is no hand act (fix round 2). Each close of a
#: recurring task makes the next copy (``recurrence.spawn_successor``): it
#: carries ``source``, keeps the series creator as ``created_by``, and takes
#: ``created_at = now()``. So a member who made a weekly task months ago would
#: show as active each week that a colleague closes it. ``spawn_successor``
#: marks each copy with ``recurrence_copy`` (task 6272), and the statement
#: leaves it out. The mark survives "Stop repeating" and a delete of the
#: first row. ``IS NOT TRUE`` counts a NULL as no copy.
#:
#: The statement also leaves out a task that is newer than its live rule. A
#: rule is always made after its first task, so such a task is a copy. This
#: covers a copy that the old gateway made with no mark, between migration 794
#: and the restart. The probe reads the rules of the org only, by primary key
#: or in one hash, as the planner picks.
TASKS_SQL = """
SELECT lower(t.created_by) AS email_key,
       COUNT(*) AS tasks,
       array_agg(DISTINCT to_char(t.created_at AT TIME ZONE CAST(:tz AS text),
                                  'YYYY-MM-DD')) AS days
  FROM pm_tasks t
 WHERE t.organization_id = CAST(:org AS uuid)
   AND t.source = 'manual'
   AND (CAST(:member AS text) IS NULL OR lower(t.created_by) = CAST(:member AS text))
   AND t.recurrence_copy IS NOT TRUE
   AND NOT EXISTS (SELECT 1 FROM pm_recurrences r
                    WHERE r.id = t.recurrence_id
                      AND r.organization_id = t.organization_id
                      AND t.created_at > r.created_at)
   AND t.created_at >= :lo
   AND t.created_at < :hi
 GROUP BY lower(t.created_by)
"""

# The ``build`` steps of a user tool that each member started in the window
# come from ``gateway.studio.user_tool_runs.builds_by_member``. That module is
# the one module with SQL on its table (fix round 2, test_user_tool_build.py).

#: The latest question or task made by hand of each member, in the last
#: ``LAST_ACTIVE_DAYS`` days. The bound keeps the read inside the org and a
#: window, as the window statements are. It answers the India day, as
#: ``YYYY-MM-DD``, and never a time (§12.2). A recurring copy is left out, as
#: in ``TASKS_SQL``.
#:
#: The third half is the visit stamp, ``app_user.last_active_at``
#: (ORG-USAGE-3b, task 6313). ``GET /auth/me`` writes it once each India day
#: (``me._stamp_visit``). ``MAX`` over the three halves takes the later of
#: the last act and the stamp (§12.8, ORG-USAGE-3 item 4). The stamp has the
#: same 90-day bound. It never feeds days active (§12.3).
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
           AND (CAST(:member AS text) IS NULL
                OR lower(m.author_email) = CAST(:member AS text))
           AND m.created_at >= :since
         GROUP BY lower(m.author_email)
        UNION ALL
        SELECT lower(t.created_by) AS email_key, MAX(t.created_at) AS at
          FROM pm_tasks t
         WHERE t.organization_id = CAST(:org AS uuid)
           AND t.source = 'manual'
           AND (CAST(:member AS text) IS NULL
                OR lower(t.created_by) = CAST(:member AS text))
           AND t.recurrence_copy IS NOT TRUE
           AND NOT EXISTS (SELECT 1 FROM pm_recurrences r
                            WHERE r.id = t.recurrence_id
                              AND r.organization_id = t.organization_id
                              AND t.created_at > r.created_at)
           AND t.created_at >= :since
         GROUP BY lower(t.created_by)
        UNION ALL
        SELECT lower(u.email) AS email_key, u.last_active_at AS at
          FROM app_user u
         WHERE u.organization_id = CAST(:org AS uuid)
           AND (CAST(:member AS text) IS NULL
                OR lower(u.email) = CAST(:member AS text))
           AND u.last_active_at >= :since
       ) a
 GROUP BY a.email_key
"""

#: Each statement of the read, for the source fence and the plan test.
READ_STATEMENTS: tuple[str, ...] = (
    ROSTER_SQL, QUESTIONS_SQL, TASKS_SQL, LAST_ACTIVE_SQL,
)


# ── The window ───────────────────────────────────────────────────────────────


def range_window(start: date, end: date) -> tuple[date, date, datetime, datetime]:
    """``(start, end, lo, hi)`` for two inclusive India days.

    ``start`` and ``end`` are the two inclusive days that the Console door
    takes. ``lo`` is midnight in India on ``start``, and ``hi`` is midnight
    after ``end``, the rule of the Console's ``_usage_window``. The default
    window and a chosen range both make their cut here (ORG-USAGE-2b).
    """
    tz = ZoneInfo(REPORT_TZ)
    lo = datetime.combine(start, day_time.min, tzinfo=tz)
    hi = datetime.combine(end + timedelta(days=1), day_time.min, tzinfo=tz)
    return start, end, lo, hi


def report_window(now: datetime | None = None) -> tuple[date, date, datetime, datetime]:
    """``(start, end, lo, hi)``: the last 7 India days, today included."""
    tz = ZoneInfo(REPORT_TZ)
    today = (now or datetime.now(tz)).astimezone(tz).date()
    return range_window(today - timedelta(days=USAGE_WINDOW_DAYS - 1), today)


def requested_window(
    start: date | None, end: date | None, now: datetime | None = None
) -> tuple[date, date, datetime, datetime]:
    """The window of the report: the default 7 days, or the chosen range.

    With neither date, ``report_window``. With both, the range of the two
    India days, both inside (ORG-USAGE-2b). The rules are those of the
    Console's ``_usage_window``, and each refusal is 422 with the reason:

    * only one of the two dates (the Console takes a start with no end as
      "to today", but the report always names both days),
    * an end before the start,
    * a span over ``USAGE_MAX_DAYS``. The gateway never clamps a range.
    * a start before ``RANGE_FIRST_DAY``, or an end after today plus
      ``USAGE_MAX_DAYS``. These bounds keep each cut a time that Python and
      Postgres can hold. The Console door has no bound, so it takes each
      range that passes here.

    An end after today is allowed, as on the Console door. Its days count zero.
    """
    if start is None and end is None:
        return report_window(now)
    if start is None or end is None:
        raise HTTPException(status_code=422, detail="a range needs both 'start' and 'end'")
    if start < RANGE_FIRST_DAY:
        raise HTTPException(
            status_code=422,
            detail=f"'start' is before {RANGE_FIRST_DAY.isoformat()}",
        )
    tz = ZoneInfo(REPORT_TZ)
    today = (now or datetime.now(tz)).astimezone(tz).date()
    if end > today + timedelta(days=USAGE_MAX_DAYS):
        raise HTTPException(
            status_code=422,
            detail=f"'end' is more than {USAGE_MAX_DAYS} days after today",
        )
    if end < start:
        raise HTTPException(status_code=422, detail="'end' is before 'start'")
    if _span(start, end) > USAGE_MAX_DAYS:
        raise HTTPException(
            status_code=422, detail=f"a range is at most {USAGE_MAX_DAYS} days"
        )
    return range_window(start, end)


def _span(start: date, end: date) -> int:
    """The days of the window, both ends inside."""
    return (end - start).days + 1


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


def _row_credits(row: Any) -> Decimal:
    """The credits of one Console row. It raises ``ValueError`` for NaN or an
    infinity, so the whole answer reads as no answer (task 6482). A total
    that leaves the row out would be a wrong number."""
    value = Decimal(str(row.get("credits") or "0"))
    if not value.is_finite():
        raise ValueError("the credits of a Console row are not finite")
    return value


async def _console_credits(
    actor_email: str, start: date, end: date, *, limit_s: float | None = None
) -> ConsoleCredits | None:
    """The credits of each member over the window, keyed by lower-cased email.

    ``None`` when the Console gives no answer that the report can use: an
    unwired box, an outage, a refusal, or an answer of another window. The
    key ``unattributed`` holds the credits of no member.

    ``limit_s`` cuts the hop shorter than the door's own 5.0 s timeout. The
    weekly card of My Day gives it (ORG-USAGE-4a), because the feed gives a
    provider 2.0 s. A hop past the limit reads as no answer: ``None``. With
    no limit, the tab and the CSV wait as before.
    """
    if not is_wired():
        _log.warning("usage_report.console_unwired")
        return None
    try:
        hop = billing_read_on_console(
            "usage_members", actor_email=actor_email, window=(start, end),
        )
        status_code, payload = await (hop if limit_s is None
                                      else asyncio.wait_for(hop, limit_s))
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
    if payload.get("windowDays") != _span(start, end):
        # A Console that ignored the window answers 30 days. Showing that
        # number beside the counts of another span would be a wrong number.
        _log.warning("usage_report.console_window", days=payload.get("windowDays"))
        return None
    out = ConsoleCredits()
    out.price = {}
    try:
        if "inrPerCredit" in payload:
            raw = payload["inrPerCredit"]
            out.price = {"inr_per_credit": None if raw is None else str(Decimal(str(raw)))}
        for row in rows:
            key = str(row.get("member") or _UNATTRIBUTED).strip().lower()
            out[key] = out.get(key, Decimal(0)) + _row_credits(row)
    except (ArithmeticError, AttributeError, ValueError):
        _log.warning("usage_report.console_shape")
        return None
    return out


async def _own_credits(actor_email: str, start: date, end: date) -> Decimal | None:
    """The credits of the session member over the window (ORG-USAGE-3a).

    The ``self`` scope of the Console activity door names only the acting
    member, so no request reads a colleague's number. ``None`` when the
    Console gives no answer that the page can use: an unwired box, an outage,
    a refusal, an answer of another window or of another scope, or a full
    page (a full page can leave rows out, so its sum is not exact).
    """
    if not is_wired():
        _log.warning("usage_self.console_unwired")
        return None
    try:
        status_code, payload = await billing_read_on_console(
            "usage_activity", actor_email=actor_email, scope="self", window=(start, end),
        )
    except ConsoleBillingUnavailable as exc:
        _log.warning("usage_self.console_unavailable", error=str(exc)[:200])
        return None
    except Exception as exc:  # the counts must still show (§12.8 i)
        _log.warning("usage_self.console_failed", error=type(exc).__name__)
        return None
    rows = payload.get("rows") if isinstance(payload, dict) else None
    if status_code != 200 or not isinstance(rows, list):
        _log.warning("usage_self.console_refused", status=status_code)
        return None
    if payload.get("windowDays") != _span(start, end):
        # A Console that ignored the window answers 30 days.
        _log.warning("usage_self.console_window", days=payload.get("windowDays"))
        return None
    # The self scope echoes the acting member. An answer for the whole org
    # echoes null, and it must never show as the member's own number.
    if str(payload.get("member") or "").strip().lower() != actor_email.strip().lower():
        _log.warning("usage_self.console_scope")
        return None
    if len(rows) >= _ACTIVITY_PAGE:
        _log.warning("usage_self.console_page", rows=len(rows))
        return None
    total = Decimal(0)
    try:
        for row in rows:
            total += _row_credits(row)
    except (ArithmeticError, AttributeError, ValueError):
        _log.warning("usage_self.console_shape")
        return None
    return total


# ── The one reader of both routes ────────────────────────────────────────────


def _days(value: Any) -> set[str]:
    return {str(d) for d in (value or []) if d}


class _Counts(NamedTuple):
    """The answers of the four statements and the build count, by email key."""

    roster: list[Any]
    asked: dict[str, Any]
    made: dict[str, Any]
    built: dict[str, int]
    latest: dict[str, Any]


async def _read_counts(
    db: Any, org_id: str, lo: datetime, hi: datetime, *, member: str | None = None
) -> _Counts:
    """Run the statements of the read in the caller's tenant session.

    ``member`` is ``None`` for the report, which reads every member. For the
    own read, it is the lower-cased email of the session member, and each
    statement reads that member only. The caller opened ``db`` with
    ``_tenant_session()``, so FORCE RLS binds each statement too.
    """
    base = {"org": org_id, "member": member}
    window = {**base, "lo": lo, "hi": hi, "tz": REPORT_TZ}
    roster = (await db.execute(text(ROSTER_SQL), base)).mappings().all()
    questions = (await db.execute(text(QUESTIONS_SQL), window)).mappings().all()
    tasks = (await db.execute(text(TASKS_SQL), window)).mappings().all()
    built = await builds_by_member(db, lo, hi)
    last = (
        await db.execute(
            text(LAST_ACTIVE_SQL),
            {**base, "since": last_active_since(), "tz": REPORT_TZ},
        )
    ).mappings().all()
    return _Counts(
        roster=list(roster),
        asked={r["email_key"]: r for r in questions},
        made={r["email_key"]: r for r in tasks},
        built=built,
        latest={r["email_key"]: r["last_on"] for r in last},
    )


def _member_row(member: Any, counts: _Counts, credits: str | None) -> dict[str, Any]:
    """One row of the five counts, for one roster member."""
    key = member["email_key"]
    q = counts.asked.get(key)
    t = counts.made.get(key)
    days = _days(q["days"] if q else None) | _days(t["days"] if t else None)
    apps = []
    if q:
        apps.append(APP_CHAT)
    if t:
        apps.append(APP_PROJECTS)
    if counts.built.get(key):
        apps.append(APP_STUDIO)
    at = counts.latest.get(key)
    return {
        "email": member["email"],
        "name": member["display_name"] or "",
        "status": member["status"],
        "days_active": len(days),
        "questions": int(q["questions"]) if q else 0,
        "credits": credits,
        "apps": apps,
        # The India day, never a time (§12.2: no unit below a day).
        "last_active": str(at) if at is not None else None,
    }


def _window_of(start: date, end: date) -> dict[str, Any]:
    return {
        "start": start.isoformat(),
        "end": end.isoformat(),
        "days": _span(start, end),
        "tz": REPORT_TZ,
    }


# ── The CSV (ORG-USAGE-2c) ───────────────────────────────────────────────────


def _member_cell(row: dict[str, Any]) -> str:
    """The name that the tab shows, else the email. A status that is not
    ``active`` follows the name, as the tab marks the row."""
    name = str(row.get("name") or "").strip() or str(row["email"])
    return name if row["status"] == "active" else f"{name} ({row['status']})"


#: The Latin letters that NFKD does not split, and the key that gives their
#: ICU place (fix round 2, each order read in node 22, ICU 78.3). ICU sorts
#: Ł, Ø, Đ and Ħ as their base letter, and Æ and Œ as "ae" and "oe". It sorts
#: Ð (eth) as d (task 6474, node 20, ICU 78.2). It sorts ŧ and ŋ as letters of
#: their own, so the map has neither.
#: ``casefold`` already makes ß and ẞ "ss". ICU sorts the dotless i
#: (U+0131) as a letter of its own, after each i and before j. So its key is
#: "i" and then the highest code point. Þ is not here, because ICU sorts it
#: after z, and so does its code point.
_LETTER_FOLD = str.maketrans({
    "Ł": "l", "ł": "l", "Ø": "o", "ø": "o", "Đ": "d", "đ": "d",
    "Ð": "d", "ð": "d", "Ħ": "h", "ħ": "h", "Æ": "ae", "æ": "ae", "Œ": "oe", "œ": "oe",
    "\u0131": "i\U0010ffff",
})


def _name_key(name: str) -> str:
    """A sort key that folds case and accents, so "Émile" sorts as "emile".

    The tab sorts with ``localeCompare`` and ``sensitivity: "base"`` (ICU),
    in the locale of the browser. In an English locale, this key gives the
    tab's order for Latin letters with accents, for Ŀ and ŀ, and for the
    letters of ``_LETTER_FOLD``. The test pins that scope. It is not an ICU
    collation.
    A non-Latin script, digits, punctuation, or a browser in another locale
    (for example Danish or Swedish, which sort Ø and Æ after z) can sort in
    another order.
    """
    decomposed = unicodedata.normalize("NFKD", name)
    bare = "".join(c for c in decomposed if not unicodedata.combining(c))
    # NFKD splits Ŀ and ŀ into L and U+00B7 (middle dot). ICU ignores that dot
    # only after an l, so the key drops it only there. A dot in another place
    # keeps its old order.
    bare = re.sub("(?<=[lL])\u00b7", "", bare)
    return bare.translate(_LETTER_FOLD).casefold()


def _csv_order(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The default order of the tab: the members of the set by name, then the
    invited and suspended rows by name (§12.5 rule 4, one set of people).
    The order is the tab's in an English locale, for the Latin letters that
    ``_name_key`` folds. See ``_name_key`` for what can differ."""

    def key(row: dict[str, Any]) -> tuple[bool, str, str]:
        name = str(row.get("name") or "").strip() or str(row["email"])
        return (row["status"] != "active", _name_key(name), str(row["email"]).lower())

    return sorted(rows, key=key)


def report_csv_rows(report: dict[str, Any]) -> list[list[Any]]:
    """The body of the CSV: one line for each row, the rest line, the company line.

    Each member line holds the six cells of ``CSV_HEADINGS``. A credit that
    the Console did not give is ``None``, so the writer leaves its cell empty,
    and never writes 0. The rest line comes only when the tab shows one. The
    company line comes last, so the AI column adds up to it. Only its first
    cell holds a rupee value (D273 point 5).
    """
    out: list[list[Any]] = []
    for row in _csv_order(report["rows"]):
        out.append([
            _member_cell(row),
            row["days_active"],
            row["questions"],
            row["credits"],
            len(row["apps"]),
            row["last_active"] or f"Not in {LAST_ACTIVE_DAYS} days",
        ])
    rest = report["rest"]["credits"]
    if rest is not None:
        out.append([CSV_REST_WORDS, None, None, rest, None, None])
    company = report["company"]
    words = f"Company: {company['used']} of {company['members']} members used the app"
    if company["credits"] is not None:
        # The cut of ``usage_rupees_text``, with no grouping: the cell is plain.
        words += f". {company['credits']} credits for the whole company"
        rate = rate_of(company)
        if rate is not None:
            rupees = format(_cut(_rupees(company["credits"], rate), 2), "f")
            words += f" (₹{rupees})"
    out.append([words, None, company["questions"], company["credits"], None, None])
    return out


def report_csv(report: dict[str, Any]) -> str:
    """The whole file, through the gateway's one CSV writer.

    ``csv_document`` adds the BOM, writes RFC 4180 with Python's ``csv``
    module, and guards each body cell: a cell that starts with ``=``, ``+``,
    ``-``, ``@``, a tab or a CR gets a leading ``'``. A name is member text,
    so the guard matters here.
    """
    return csv_document(CSV_HEADINGS, report_csv_rows(report))


def csv_filename(report: dict[str, Any]) -> str:
    """``usage-<start>-to-<end>.csv``, with the two India days of the window."""
    window = report["window"]
    return f"usage-{window['start']}-to-{window['end']}.csv"


# ── The routes ───────────────────────────────────────────────────────────────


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


async def _report(
    admin: UserContext, start: date | None, end: date | None, *,
    console_limit_s: float | None = None,
) -> dict[str, Any]:
    """The report of both forms: the rows, the company line and the rest line.

    ``usage_members`` answers it as JSON, and ``usage_members_csv`` renders
    it through ``report_csv`` (ORG-USAGE-2c). So the two forms read the same
    rows and cannot drift. The rules of the range are in ``requested_window``,
    and each refusal comes before any session and before the Console hop.
    """
    start, end, lo, hi = requested_window(start, end)
    async with _tenant_session() as db:
        org_id = await get_org_id(db, admin)
        counts = await _read_counts(db, org_id, lo, hi)

    # The Console hop runs after the session closed.
    credits = await _console_credits(admin.email or "", start, end,
                                     limit_s=console_limit_s)

    rows: list[dict[str, Any]] = []
    shown_credits = Decimal(0)
    for member in counts.roster:
        mine = None
        if credits is not None:
            spent = credits.get(member["email_key"], Decimal(0))
            shown_credits += spent
            mine = _money(spent)
        rows.append(_member_row(member, counts, mine))

    total = sum(credits.values(), Decimal(0)) if credits is not None else None
    # One set of people (fix round 1): the company line counts the members
    # with status `active`. Each other row stays, not counted.
    members = [r for r in rows if r["status"] == "active"]
    return {
        "window": _window_of(start, end),
        "rows": rows,
        "company": {
            "members": len(members),
            "used": sum(1 for r in members if r["days_active"] > 0),
            "questions": sum(r["questions"] for r in members),
            "credits": _money(total) if total is not None else None,
            **getattr(credits, "price", {}),
        },
        "rest": {
            "credits": _money(total - shown_credits) if total is not None else None,
        },
        "ai": {"available": credits is not None},
    }


async def company_report(
    admin: UserContext, start: date, end: date, *, console_limit_s: float | None = None
) -> dict[str, Any]:
    """The report of a range, for the weekly card of My Day (ORG-USAGE-4a).

    It calls ``_report`` and does nothing more. So the card reads the same
    rows, with the same SQL and the same Console hop, as the tab. The caller
    gates the flag and ``admin:audit:read`` before it calls this, and it
    reads only ``company``, never a row of a member. ``console_limit_s`` cuts
    the Console hop short (``_console_credits``).
    """
    return await _report(admin, start, end, console_limit_s=console_limit_s)


@router.get(
    "/usage/members",
    summary="The usage report: counts of each member over 7 days or a chosen range",
    dependencies=[
        Depends(require_member_usage_flag),
        require_permission(AUDIT_READ),
    ],
)
async def usage_members(
    admin: UserContext = Depends(require_admin_user),
    start: date | None = Query(None, description="The first India day of the range"),
    end: date | None = Query(None, description="The last India day of the range"),
) -> dict[str, Any]:
    """One row for each roster member, the company line and the rest line.

    ``start`` and ``end`` are dates only. No parameter names a person or an
    org (R5). The rules of the range are in ``requested_window``, and each
    refusal comes before any session and before the Console hop.
    """
    return await _report(admin, start, end)


@router.get(
    "/usage/members.csv",
    summary="The usage report as a CSV file, with the columns of the Usage tab",
    dependencies=[
        Depends(require_member_usage_flag),
        require_permission(AUDIT_READ),
    ],
)
async def usage_members_csv(
    admin: UserContext = Depends(require_admin_user),
    start: date | None = Query(None, description="The first India day of the range"),
    end: date | None = Query(None, description="The last India day of the range"),
) -> Response:
    """The report of ``usage_members`` as a CSV file (ORG-USAGE-2c).

    The same gates, the same parameters and the same 422s, because both
    routes call ``_report``. The file holds the columns of the table and the
    company line, and nothing more (§12.5 rule 5). The gateway's one CSV
    writer adds the BOM and the formula guard (``gateway.csv_export``).
    """
    report = await _report(admin, start, end)
    return Response(
        content=report_csv(report),
        media_type="text/csv; charset=utf-8",
        headers={
            # Two ISO dates that the route parsed, so the name holds no
            # member text. The writer refuses any other character.
            **attachment_headers(csv_filename(report)),
            "X-Export-Rows": str(len(report["rows"])),
            "Cache-Control": "no-store",
        },
    )


def _own_email(user: UserContext) -> str:
    """The lower-cased email of the session member, or 403.

    As ``my_integrations``: a caller with no address, or with access that is
    not active, reads nothing.
    """
    email = str(user.email or "").strip().lower()
    if "@" not in email or not user.access.is_active:
        raise HTTPException(status_code=403, detail="Sign in to read your usage")
    return email


@me_router.get(
    "/me/usage/status",
    summary="The check of the own usage page: on for this org and this member",
    dependencies=[Depends(require_member_usage_flag)],
)
async def my_usage_status(
    user: UserContext = Depends(get_current_user),
) -> dict[str, bool]:
    """200 when the own usage page is on for the org and the caller.

    The account menu asks this on each load of the shell, and draws "Your
    usage" only on the 200. It has the gates of the own read and runs no SQL
    and no Console call, so a load of the shell costs no read of the counts
    (fix round 1). 404 off the flag, 403 for access that is not active.
    """
    _own_email(user)
    return {"on": True}


@me_router.get(
    "/me/usage",
    summary="My own usage counts over the last 7 days (ORG-USAGE-3a)",
    dependencies=[Depends(require_member_usage_flag)],
)
async def my_usage(
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """The row of the session member, with the five counts of the report.

    It takes no query parameter and no body, so no request input names a
    person or an org (R5). 404 off the flag, before any session opens. 404
    also when the roster holds no row for the caller. It writes nothing. Only
    the page reads it. The menu asks ``my_usage_status``.
    """
    email = _own_email(user)
    start, end, lo, hi = report_window()
    async with _tenant_session() as db:
        org_id = await get_org_id(db, user)
        counts = await _read_counts(db, org_id, lo, hi, member=email)
    mine = next((m for m in counts.roster if m["email_key"] == email), None)
    if mine is None:
        raise HTTPException(status_code=404, detail="Not Found")

    # The Console hop runs after the session closed.
    credits = await _own_credits(user.email or "", start, end)
    return {
        "window": _window_of(start, end),
        "row": _member_row(mine, counts, _money(credits) if credits is not None else None),
        "ai": {"available": credits is not None},
    }
