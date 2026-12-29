"""WN-9, R8: the nudge report of one company, on a REAL Postgres
(``proactive_reach.md`` §13.5). Two organizations, as the NON-privileged role
with RLS forced.

Mutations, each red here:

* in ``report._REPORT_SQL`` drop ``state = 'sent'``: ``test_the_counts_of_a_day``;
* in ``report._REPORT_SQL`` drop ``used.last > n.sent_at``: ``test_the_counts_of_a_day``;
* in ``outbox._MARK_OPENED_SQL`` drop the member predicate:
  ``test_a_tap_marks_the_message_of_its_member_once``.

⚠️ It SKIPS without ``TENANT_LADDER_DATABASE_URL``, and a skip is not a pass.
"""
from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest

pytest.importorskip("sqlalchemy")

from fastapi import HTTPException
from gateway.reach import outbox, report
from gateway.reach.item_link import item_key
from gateway.routes import operator
from sqlalchemy import text

from tests.unit.test_shell_needs_r8 import (  # noqa: F401
    _DB_GATE,
    ME,
    OTHER,
    _as_member,
    app_engine,
    promoted,
    seeded,
)

pytestmark = _DB_GATE

#: Noon in India, so that no step of the test crosses its midnight.
NOON = datetime(2026, 12, 20, 6, 30, tzinfo=UTC)
#: A second day, because the tests of this file share one database.
QUIET = NOON - timedelta(days=60)


def _nudge(p, member: str, at: datetime, *, org=None, state="sent", channel="whatsapp",
           opened: bool = False, sid: str = "tasks:x") -> None:
    with p.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO reach_outbox (organization_id, member_email, channel, kind, signal_ids, "
            "dedupe_key, body, state, created_at, sent_at, opened_at) VALUES "
            "(CAST(:o AS uuid), :m, :ch, 'interrupt', ARRAY[:s], :k, 'secret words', :st, :t, :t, "
            "CASE WHEN :op THEN CAST(:t AS timestamptz) END)"),
            {"o": org or p.org_b, "m": member, "ch": channel, "s": sid, "k": uuid.uuid4().hex,
             "st": state, "t": at, "op": opened})


def _used(p, member: str, at: datetime) -> None:
    with p.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO usage_minute (organization_id, user_id, minute, module) "
            "SELECT organization_id, id, :t, 'tasks' FROM app_user "
            "WHERE lower(email) = :m AND organization_id = CAST(:o AS uuid)"),
            {"o": p.org_b, "m": member, "t": at})


async def test_the_counts_of_a_day(promoted, seeded):  # noqa: F811
    p = promoted
    _nudge(p, ME, NOON, opened=True)
    _nudge(p, ME, NOON + timedelta(minutes=5))
    _nudge(p, OTHER, NOON + timedelta(hours=2))
    _nudge(p, ME, NOON, state="failed")
    _nudge(p, ME, NOON, channel="web_push")
    _nudge(p, ME, NOON, org=p.org_a)  # the other company
    _used(p, ME, NOON + timedelta(minutes=20))
    _used(p, OTHER, NOON + timedelta(hours=1))  # before its message
    async with _as_member(p, p.org_b):
        got = await report.nudge_days(p.org_b, 7, now=NOON + timedelta(hours=5))
    assert got == [{"day": NOON.date(), "sent": 3, "members": 2, "opened": 1, "returned": 1}]


async def test_a_day_that_nobody_measured_is_null_and_not_zero(promoted, seeded):  # noqa: F811
    _nudge(promoted, ME, QUIET - timedelta(days=2))
    async with _as_member(promoted, promoted.org_b):
        got = await report.nudge_days(promoted.org_b, 7, now=QUIET)
        assert [r["returned"] for r in got] == [None]
        assert await report.nudge_days(promoted.org_b, 2, now=QUIET) == []


async def test_a_tap_marks_the_message_of_its_member_once(promoted, seeded):  # noqa: F811
    p, now = promoted, datetime.now(UTC)
    _nudge(p, ME, now - timedelta(hours=1), sid="tasks:shared")
    _nudge(p, OTHER, now - timedelta(minutes=1), sid="tasks:shared")  # the newer one

    def opened() -> dict:
        with p.admin_engine.begin() as c:
            return dict(c.execute(text(
                "SELECT member_email, opened_at FROM reach_outbox "
                "WHERE 'tasks:shared' = ANY(signal_ids)")).all())

    async with _as_member(p, p.org_b):
        await outbox.mark_opened(p.org_b, ME, item_key("tasks:shared"))
        first = opened()
        await outbox.mark_opened(p.org_b, ME, item_key("tasks:shared"))
    assert first[ME] is not None and first[OTHER] is None
    assert opened() == first


async def test_the_door_is_off_until_a_deployment_names_it(promoted, seeded, monkeypatch):  # noqa: F811
    monkeypatch.setenv("GATEWAY_OPERATOR_TOKEN", "t" * 40)
    monkeypatch.delenv("GATEWAY_OPERATOR_ACTS", raising=False)
    for token, code in ((None, 401), ("t" * 40, 403)):
        with pytest.raises(HTTPException) as err:
            await operator.read_nudge_report("acme", 7, token)
        assert err.value.status_code == code
    monkeypatch.setenv("GATEWAY_OPERATOR_ACTS", "nudge_report")

    async def org_of(slug: str) -> str:
        return promoted.org_b

    monkeypatch.setattr(operator, "_form_org", org_of)
    async with _as_member(promoted, promoted.org_b):
        before = await operator.read_nudge_report("acme", 1, "t" * 40)
    _nudge(promoted, ME, datetime.now(UTC))
    async with _as_member(promoted, promoted.org_b):
        got = await operator.read_nudge_report("acme", 1, "t" * 40)
    assert got["days"][0]["sent"] == sum(d["sent"] for d in before["days"]) + 1
    assert ME not in repr(got) and "secret" not in repr(got)
