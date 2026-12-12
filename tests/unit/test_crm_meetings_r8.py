"""R8 — meetings on the record (CRX rung 8c, task 6175).

Spec: ``project-docs/specs/crm_complete.md`` §14, "8c. Meetings on the record".
Code: ``routes/crm/activities.py::_meeting_entries``, which calls
``routes/tasks/entries.py::read_record_entries``. That function holds the read
rule of the Calendar (``_visible_ids``) and no rule of its own.

Against a REAL Postgres, through the real ``/crm`` router, as the role with no
BYPASSRLS, with two organizations. Without the database every test here SKIPS,
and the run reads green. A skip is not a pass.

**The mutation (R7).** In ``entries.py::read_record_entries``, replace
``_visible_ids(tuple(conditions))`` with a plain
``SELECT e.id FROM calendar_entries e WHERE <the conditions>``. Then Bob reads
the private entry of Ana, and ``test_a_private_entry_of_another_member_shows_to_nobody_else``
fails.
"""

# ruff: noqa: F811 - pytest takes the imported fixtures by name.
from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings
from sqlalchemy import text

from tests.unit import _r8_lists as r8_lists
from tests.unit.test_crm_forms_r8 import _call, _principal
from tests.unit.test_crm_funnel_v2_r8 import (  # noqa: F401 — fixtures
    statements,
    w,
)
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401 — fixtures
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

ANA = "ana@meetings-r8.test"
BOB = "bob@meetings-r8.test"
ZED = "zed@meetings-r8.test"
GUEST = "buyer@customer-r8.test"
NOW = datetime(2026, 11, 18, 10, tzinfo=UTC)


def _me(org: str, email: str) -> Any:
    return _principal(email, org, "feature:crm", "admin:access:manage")


@pytest.fixture
async def m(w, monkeypatch):
    """The funnel world, with the meetings on. Each calendar row is deleted after."""
    monkeypatch.setattr(get_settings(), "crm_meetings_orgs", "*", raising=False)
    w.deal_id = w.deal("Big deal", "Meet 1", w.machines)
    w.contact_id = w.one(
        "INSERT INTO crm_contacts (organization_id, first_name, email) "
        "VALUES (CAST(:o AS uuid), 'Buyer', :e) RETURNING id", o=w.a, e=GUEST)
    w.one(
        "INSERT INTO crm_deal_contacts (organization_id, deal_id, contact_id, is_primary) "
        "VALUES (CAST(:o AS uuid), CAST(:d AS uuid), CAST(:c AS uuid), true)",
        o=w.a, d=w.deal_id, c=w.contact_id)
    yield w
    with w.p.admin_engine.begin() as c:
        for table in ("calendar_entry_attendees", "crm_deal_contacts", "crm_contacts",
                      "calendar_entries", "email_messages", "email_accounts"):
            for org in (w.a, w.b):
                c.execute(text(f"DELETE FROM {table} WHERE organization_id = CAST(:o AS uuid)"),
                          {"o": org})


def entry(w: Any, owner: str, title: str, at: datetime, *, deal: str | None = None,
          contact: str | None = None, seats: tuple[str, ...] = (), guests: tuple[str, ...] = (),
          org: str | None = None, status: str = "confirmed") -> str:
    """One calendar entry, its organizer seat, its member seats and its guest rows."""
    org = org or w.a
    with w.p.admin_engine.begin() as c:
        found = str(c.execute(text(
            "INSERT INTO calendar_entries (organization_id, owner_email, kind, source, title, "
            "starts_at, ends_at, crm_deal_id, crm_contact_id, status) VALUES "
            "(CAST(:o AS uuid), :me, 'event', 'metorite', :t, :s, :e, CAST(:d AS uuid), "
            "CAST(:c AS uuid), :st) RETURNING id"),
            {"o": org, "me": owner, "t": title, "s": at, "e": at + timedelta(hours=1),
             "d": deal, "c": contact, "st": status}).scalar())
        c.execute(text(
            "INSERT INTO calendar_entry_attendees (organization_id, entry_id, member_email, "
            "email, role) VALUES (CAST(:o AS uuid), CAST(:i AS uuid), :m, :m, 'organizer')"),
            {"o": org, "i": found, "m": owner})
        for seat in seats:
            c.execute(text(
                "INSERT INTO calendar_entry_attendees (organization_id, entry_id, member_email, "
                "email, role) VALUES (CAST(:o AS uuid), CAST(:i AS uuid), :m, :m, 'attendee')"),
                {"o": org, "i": found, "m": seat})
        for guest in guests:
            c.execute(text(
                "INSERT INTO calendar_entry_attendees (organization_id, entry_id, member_email, "
                "email, role) VALUES (CAST(:o AS uuid), CAST(:i AS uuid), NULL, :g, 'attendee')"),
                {"o": org, "i": found, "g": guest})
    return found


async def read(w: Any, kind: str, record: str, who: str, org: str | None = None,
               **ask: Any) -> Any:
    query = "&".join(f"{k}={v}" for k, v in ask.items())
    return await _call(w.p, _me(org or w.a, who), "GET",
                       f"/{kind}/{record}/timeline" + (f"?{query}" if query else ""))


def titles(res: Any) -> list[str]:
    assert res.status_code == 200, res.text
    return [e["meeting"]["title"] for e in res.json()["entries"] if e["kind"] == "meeting"]


def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    assert "tests/unit/test_crm_meetings_r8.py" in r8_lists.must_run()


# ── The rule: the Calendar's read rule, of the viewer ───────────────────────


async def test_a_deal_shows_its_past_and_next_meetings_newest_first(m) -> None:
    entry(m, ANA, "Last month", NOW - timedelta(days=30), deal=m.deal_id)
    entry(m, ANA, "Next week", NOW + timedelta(days=7), deal=m.deal_id)
    entry(m, ANA, "Other deal", NOW, deal=None)
    res = await read(m, "deals", m.deal_id, ANA)
    assert titles(res) == ["Next week", "Last month"]
    one = next(e for e in res.json()["entries"] if e["kind"] == "meeting")
    assert one["at"] == one["meeting"]["starts_at"] and one["meeting"]["is_mine"] is True


async def test_a_contact_shows_the_meeting_that_names_it(m) -> None:
    entry(m, ANA, "With the buyer", NOW, contact=m.contact_id)
    assert titles(await read(m, "contacts", m.contact_id, ANA)) == ["With the buyer"]


async def test_a_private_entry_of_another_member_shows_to_nobody_else(m) -> None:
    entry(m, ANA, "Ana alone", NOW, deal=m.deal_id)
    entry(m, ANA, "Ana and Bob", NOW + timedelta(days=1), deal=m.deal_id, seats=(BOB,))
    assert titles(await read(m, "deals", m.deal_id, BOB)) == ["Ana and Bob"]
    assert titles(await read(m, "deals", m.deal_id, ZED)) == []
    assert sorted(titles(await read(m, "deals", m.deal_id, ANA))) == ["Ana alone", "Ana and Bob"]


async def test_no_count_holds_a_private_entry(m) -> None:
    """``has_more`` is a count in disguise: a page of two with ONE row hidden."""
    entry(m, ANA, "Ana 1", NOW, deal=m.deal_id)
    entry(m, ANA, "Ana 2", NOW + timedelta(days=1), deal=m.deal_id)
    entry(m, BOB, "Bob 1", NOW + timedelta(days=2), deal=m.deal_id)
    body = (await read(m, "deals", m.deal_id, BOB, limit=2, offset=0)).json()
    assert [e["meeting"]["title"] for e in body["entries"]] == ["Bob 1"]
    assert body["has_more"] is False


async def test_a_guest_who_is_a_contact_of_the_record_counts(m) -> None:
    entry(m, ANA, "Linked by guest", NOW, guests=(GUEST.upper(),))
    entry(m, ANA, "A stranger", NOW + timedelta(days=1), guests=("nobody@elsewhere.test",))
    entry(m, ANA, "Private to Ana, guest too", NOW + timedelta(days=2), guests=(GUEST,))
    assert titles(await read(m, "deals", m.deal_id, ANA)) == [
        "Private to Ana, guest too", "Linked by guest"]
    assert titles(await read(m, "contacts", m.contact_id, ANA)) == [
        "Private to Ana, guest too", "Linked by guest"]
    # Bob holds no seat, so the guest address opens nothing for him.
    assert titles(await read(m, "deals", m.deal_id, BOB)) == []


async def test_a_cancelled_entry_and_another_org_show_nothing(m) -> None:
    entry(m, ANA, "Cancelled", NOW, deal=m.deal_id, status="cancelled")
    entry(m, ANA, "Other org", NOW, deal=m.deal_id, org=m.b)
    assert titles(await read(m, "deals", m.deal_id, ANA)) == []


async def test_the_org_that_is_not_on_the_flag_sees_none(m, monkeypatch) -> None:
    entry(m, ANA, "Shown", NOW, deal=m.deal_id)
    monkeypatch.setattr(get_settings(), "crm_meetings_orgs", m.b, raising=False)
    assert titles(await read(m, "deals", m.deal_id, ANA)) == []


# ── Paging and cost ─────────────────────────────────────────────────────────


async def test_the_pages_of_a_timeline_cut_one_order(m) -> None:
    for day in range(5):
        entry(m, ANA, f"M{day}", NOW + timedelta(days=day), deal=m.deal_id)
    seen: list[str] = []
    for offset in (0, 2, 4):
        body = (await read(m, "deals", m.deal_id, ANA, limit=2, offset=offset)).json()
        seen += [e["meeting"]["title"] for e in body["entries"] if e["kind"] == "meeting"]
        assert body["has_more"] is (offset < 4)
    assert seen == ["M4", "M3", "M2", "M1", "M0"]


async def test_one_read_of_the_calendar_whatever_the_number_of_entries(m) -> None:
    async def calendar_reads() -> int:
        with statements() as seen:
            res = await read(m, "deals", m.deal_id, ANA, limit=50, offset=0)
        assert res.status_code == 200, res.text
        return sum("calendar_entries" in s for s in seen)

    entry(m, ANA, "One", NOW, deal=m.deal_id, guests=(GUEST,))
    few = await calendar_reads()
    for day in range(1, 12):
        entry(m, ANA, f"More {day}", NOW + timedelta(days=day), deal=m.deal_id,
              seats=(BOB,), guests=(GUEST,))
    assert few == 1
    assert await calendar_reads() == few


# ── The flag off: the answer of before, byte for byte ───────────────────────


async def test_with_the_flag_off_the_answer_is_the_one_of_before(m, monkeypatch) -> None:
    entry(m, ANA, "On the deal", NOW, deal=m.deal_id, guests=(GUEST,))
    monkeypatch.setattr(get_settings(), "crm_meetings_orgs", "", raising=False)
    for kind, record in (("deals", m.deal_id), ("contacts", m.contact_id)):
        for ask in ({}, {"limit": 20, "offset": 0}):
            with statements() as seen:
                with_entries = await read(m, kind, record, ANA, **ask)
            assert not any("calendar_entries" in s for s in seen)
            with m.p.admin_engine.begin() as c:
                c.execute(text(
                    "DELETE FROM calendar_entries WHERE organization_id = CAST(:o AS uuid) "
                    "AND owner_email = :me"), {"o": m.a, "me": ANA})
            without = await read(m, kind, record, ANA, **ask)
            assert with_entries.status_code == 200, with_entries.text
            assert with_entries.content == without.content
            assert b"meeting" not in with_entries.content
            entry(m, ANA, "On the deal", NOW, deal=m.deal_id, guests=(GUEST,))


# ── One budget for mail and meetings ────────────────────────────────────────


async def test_meetings_and_mail_share_one_half_so_the_own_history_stays(m) -> None:
    """60 meetings and 60 threads cannot fill a read of 100 rows and push out the
    notes and the open task of the record."""
    with m.p.admin_engine.begin() as c:
        box = str(c.execute(text(
            "INSERT INTO email_accounts (user_id, provider, email_address, "
            "credentials_encrypted, organization_id) VALUES (:u, 'gmail', :u, 'x', "
            "CAST(:o AS uuid)) RETURNING id"), {"u": ANA, "o": m.a}).scalar_one())
        c.execute(text(
            "INSERT INTO email_messages (account_id, provider_message_id, folder, "
            "from_address, to_addresses, organization_id, received_at, thread_id, subject) "
            "SELECT CAST(:b AS uuid), 'p' || g, 'INBOX', "
            "jsonb_build_object('email', CAST(:g AS text)), '[]', CAST(:o AS uuid), "
            "CAST(:t AS timestamptz) - g * INTERVAL '1 hour', 't' || g, 'Mail ' || g "
            "FROM generate_series(1, 60) g"),
            {"b": box, "g": GUEST, "o": m.a, "t": NOW})
        for what, due in (("note", None), ("note", None), ("note", None), ("task", NOW)):
            c.execute(text(
                "INSERT INTO crm_activities (organization_id, deal_id, type, subject, due_at, created_by, "
                "created_at) VALUES (CAST(:o AS uuid), CAST(:d AS uuid), :t, :s, :due, 'seed', :at)"),
                {"o": m.a, "d": m.deal_id, "t": what, "s": f"Own {what}", "due": due,
                 "at": NOW - timedelta(days=400)})
        c.execute(text(
            "INSERT INTO calendar_entries (organization_id, owner_email, kind, source, title, "
            "starts_at, ends_at, crm_deal_id) SELECT CAST(:o AS uuid), :me, 'event', "
            "'metorite', 'Meeting ' || g, CAST(:t AS timestamptz) - g * INTERVAL '1 hour', "
            "CAST(:t AS timestamptz) - g * INTERVAL '1 hour' + INTERVAL '30 minutes', "
            "CAST(:d AS uuid) FROM generate_series(1, 60) g"),
            {"o": m.a, "me": ANA, "t": NOW, "d": m.deal_id})
    body = (await read(m, "deals", m.deal_id, ANA, limit=100)).json()
    kinds = [e["kind"] for e in body["entries"]]
    assert kinds.count("activity") == 4, "the notes and the open task stay"
    assert kinds.count("meeting") <= 25 and kinds.count("email_thread") <= 25
    assert kinds.count("meeting") > 0 and kinds.count("email_thread") > 0
