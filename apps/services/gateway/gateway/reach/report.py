"""The nudge counts of one company, by day (WS-59 WN-9, task 7160).

Spec: ``project-docs/specs/proactive_reach.md`` §13.5. It answers one question:
do the WhatsApp nudges bring members back?

🔴 **Counts only (D273).** No address, no title and no message text leaves this
module. A day is a calendar day in India, as in the usage totals.

* ``sent``: the messages that went. ``members``: the members who got one.
* ``opened``: the messages of that day with a link that the member opened.
* ``returned``: the members who used Metorite after a message, on the same day.
  It reads ``usage_minute`` (``USAGE_PRESENCE_ORGS``). It is null when no message
  went on that day. It is also null when nobody measured the day: the company has
  no row on it and in the 7 days before it. ⚠️ That rule is an estimate. For 7
  days after somebody turns the presence off, the count can show 0. The table
  keeps about 30 days, so the oldest days of a long report can show null in place
  of 0.
* ``stopped``: the members whose last no to WhatsApp nudges falls on the day, in
  WhatsApp or in the app. ``reach/consent.py`` reads it.

Fence: ``tests/unit/test_reach_report_r8.py`` (R8, two organizations).
"""
from __future__ import annotations

from datetime import UTC, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from acb_common.db import tenant_session
from sqlalchemy import text

from gateway.reach import consent
from gateway.usage_totals import USAGE_TZ

#: The most days of one report. ``usage_minute`` keeps 30.
DAYS_MAX = 30
#: A day counts as measured when somebody of the company used Metorite on it or
#: in this many days before it. So a day with nudges and no use at all shows 0.
MEASURED_DAYS = 7

_ORG = "CAST(NULLIF(current_setting('app.tenant_id', true), '') AS uuid)"

_REPORT_SQL = f"""
WITH nudge AS (
    SELECT lower(member_email) AS who, sent_at, opened_at,
           CAST(sent_at AT TIME ZONE '{USAGE_TZ}' AS date) AS day
      FROM reach_outbox
     WHERE organization_id = {_ORG} AND channel = 'whatsapp' AND state = 'sent'
       AND sent_at >= CAST(:lo AS timestamptz) AND sent_at < CAST(:hi AS timestamptz)
), used AS (
    SELECT lower(u.email) AS who, max(m.at) AS last,
           CAST(m.minute AT TIME ZONE '{USAGE_TZ}' AS date) AS day
      FROM usage_minute m
      JOIN app_user u ON u.id = m.user_id AND u.organization_id = {_ORG}
     WHERE m.organization_id = {_ORG} AND m.minute >= CAST(:lo AS timestamptz)
       AND m.minute < CAST(:hi AS timestamptz)
     GROUP BY 1, 3
)
SELECT n.day, count(*) AS sent, count(DISTINCT n.who) AS members,
       count(n.opened_at) AS opened,
       CASE WHEN EXISTS (
                SELECT 1 FROM usage_minute x
                 WHERE x.organization_id = {_ORG}
                   AND x.minute < CAST(n.day + 1 AS timestamp) AT TIME ZONE '{USAGE_TZ}'
                   AND x.minute >= CAST(n.day - {MEASURED_DAYS} AS timestamp)
                                   AT TIME ZONE '{USAGE_TZ}')
            THEN count(DISTINCT n.who) FILTER (WHERE used.last > n.sent_at) END AS returned
  FROM nudge n
  LEFT JOIN used ON used.who = n.who AND used.day = n.day
 GROUP BY n.day ORDER BY n.day
"""


async def nudge_days(org: str, days: int, *, now: datetime | None = None) -> list[dict[str, Any]]:
    """The counts of the last *days* India days of *org*, today included. A day
    with no message and no stop has no row."""
    tz = ZoneInfo(USAGE_TZ)
    today = (now or datetime.now(UTC)).astimezone(tz).date()
    lo = datetime.combine(today - timedelta(days=min(days, DAYS_MAX) - 1), time(), tz)
    hi = datetime.combine(today + timedelta(days=1), time(), tz)
    async with tenant_session(org) as db:
        rows = (await db.execute(text(_REPORT_SQL), {"lo": lo, "hi": hi})).mappings().all()
    stops = await consent.no_days(org, lo, hi, USAGE_TZ)
    by_day = {r["day"]: dict(r) for r in rows}
    for day in stops.keys() - by_day.keys():
        by_day[day] = {"day": day, "sent": 0, "members": 0, "opened": 0, "returned": None}
    return [{**by_day[day], "stopped": stops.get(day, 0)} for day in sorted(by_day)]
