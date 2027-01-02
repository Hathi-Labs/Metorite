"""WN-1, R8: the yes and the no to WhatsApp nudges, on a REAL Postgres with two
orgs (``proactive_reach.md`` §20.3, task 7152).

The SQL of ``gateway.reach.consent``, the pass of the Reach loop, the adapter
and the REAL webhook route run here as the non-privileged app role, with RLS
forced. Only the provider, the member lookup and the My Day read are fakes. No
test reaches a network.

* **The rule**: no yes, a later stop, a tie, a yes in the other org and a
  revoked link each give 0 provider calls and 0 outbox rows.
* **STOP and START**: late and repeated messages, a START older than the link,
  one phone in two orgs.
* **A STOP between the plan and the send** holds.
* **The merge sends nothing**: five links, no yes, the production lists.

⚠️ It SKIPS without ``TENANT_LADDER_DATABASE_URL``, and a skip is not a pass.
"""

from __future__ import annotations

import asyncio
import uuid
from collections import OrderedDict
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from zoneinfo import ZoneInfo

import httpx
import pytest

pytest.importorskip("sqlalchemy")

from acb_auth import UserContext, UserRole, build_access, get_current_user
from acb_common import get_settings
from fastapi import FastAPI
from gateway.reach import consent, loop, outbox, requests
from gateway.reach import whatsapp as channel
from gateway.routes.shell import state
from sqlalchemy import text

from tests.unit._reach_members import add_members, drop_members
from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_wac_bot_link_r8 import (  # noqa: F401  (fixtures used by name)
    _BOT,
    _DB_GATE,
    _webhook,
    app_engine,
    granted,
    promoted,
    sent,
)

pytestmark = _DB_GATE

TAG = uuid.uuid4().hex[:8]
A = f"wn1-a-{TAG}@wn1.test"
B = f"wn1-b-{TAG}@wn1.test"
C = f"wn1-c-{TAG}@wn1.test"
#: Two members of org B.
D = f"wn1-d-{TAG}@wn1.test"
E = f"wn1-e-{TAG}@wn1.test"
_MIGRATIONS = Path(__file__).resolve().parents[2] / "infra" / "postgres"
DAY = state.Day(ZoneInfo("Asia/Kolkata"), 9, 18)
#: 09:30 in Kolkata: the brief window, in the working hours.
MORNING = datetime(2026, 10, 15, 4, 0, tzinfo=UTC)
#: 13:30 in Kolkata, after the brief window.
NOON = datetime(2026, 10, 15, 8, 0, tzinfo=UTC)


def _phone() -> str:
    return "93" + str(uuid.uuid4().int)[:10]


def _wipe(p: Any) -> None:
    with p.admin_engine.begin() as c:
        for table in ("reach_requests", "reach_outbox", "reach_signal_log",
                      "whatsapp_bot_messages", "whatsapp_member_links"):
            c.execute(text(f"DELETE FROM {table} WHERE member_email LIKE :m"),
                      {"m": f"%{TAG}@wn1.test"})


def _link(p: Any, org: str, member: str, phone: str, *, yes: str | None = None,
          stop: str | None = None, current: bool = True, status: str = "active",
          linked: str = "1 hour") -> str:
    """One link. *yes* and *stop* are ages, such as ``10 minutes``."""
    with p.admin_engine.begin() as c:
        return str(c.execute(text(
            "INSERT INTO whatsapp_member_links (organization_id, member_email, wa_id, status, "
            "is_current, linked_at, opted_in_at, stopped_at) VALUES (CAST(:o AS uuid), :m, :wa, "
            ":s, :cur, now() - CAST(:l AS interval), now() - CAST(:y AS interval), "
            "now() - CAST(:x AS interval)) RETURNING id::text"),
            {"o": org, "m": member, "wa": phone, "s": status, "cur": current, "l": linked,
             "y": yes, "x": stop}).scalar_one())


def _times(p: Any, link_id: str) -> tuple[Any, Any]:
    with p.admin_engine.connect() as c:
        row = c.execute(text("SELECT opted_in_at, stopped_at FROM whatsapp_member_links "
                             "WHERE id = CAST(:i AS uuid)"), {"i": link_id}).one()
    return row[0], row[1]


def _count(p: Any, table: str, where: str = "true") -> int:
    with p.admin_engine.connect() as c:
        return int(c.execute(text(
            f"SELECT count(*) FROM {table} WHERE member_email LIKE :m AND {where}"),
            {"m": f"%{TAG}@wn1.test"}).scalar_one())


def _open_window(p: Any, org: str, member: str, phone: str) -> None:
    with p.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO whatsapp_bot_messages (organization_id, member_email, wa_id, wamid, "
            "direction, state) VALUES (CAST(:o AS uuid), :m, :wa, :w, 'in', 'replied')"),
            {"o": org, "m": member, "wa": phone, "w": f"wamid.{uuid.uuid4().hex}"})


def _card(n: int) -> dict[str, Any]:
    return {"signal_id": f"approvals:{n}", "app": "approvals", "kind": "approval",
            "group": "needs_you", "score": 50, "title": f"Card {n}", "facts": {},
            "fingerprint": "fp000001", "state": "new", "at": None, "why": "W"}


def _db(p: Any) -> Any:
    """The app role's engine with NO bound tenant, as the loop runs."""
    return tenant_engine_scope(p.app_url.render_as_string(hide_password=False))


@pytest.fixture()
def world(sent: list[tuple[str, str]], granted: Any,  # noqa: F811
          monkeypatch: pytest.MonkeyPatch) -> Iterator[Any]:
    """Reach on for both orgs, a provider that records, and fake My Day cards."""
    from gateway.routes.whatsapp_channel import bot_run, inbound

    s = get_settings()
    for name, value in (("reach_enabled", True), ("reach_members", f"{A},{B},{C},{D},{E}"),
                        ("reach_orgs", f"{granted.org_a},{granted.org_b}"),
                        ("reach_brief_template", ""), ("reach_needs_you_template", ""),
                        ("reach_daily_cap", 3)):
        monkeypatch.setattr(s, name, value)
    w = SimpleNamespace(p=granted, sent=sent, cards=[], now=NOON, turns=[],
                        active=True)

    async def resolve(org: str, member: str) -> Any:
        return SimpleNamespace(email=member, organization_id=org)

    async def snapshot(org: str, user: Any, now: Any = None) -> Any:
        return loop.Snapshot(list(w.cards), now or w.now, DAY, True, True)

    async def record(*_a: Any) -> None:
        return None

    async def turn(_links: Any, _wa: str, _wamid: str, body: str, **_kw: Any) -> None:
        w.turns.append(body)

    async def member_active(_org: str, _email: str) -> bool:
        return w.active

    monkeypatch.setattr(bot_run, "_member_active", member_active)
    monkeypatch.setattr(loop, "resolve", resolve)
    monkeypatch.setattr(loop, "snapshot", snapshot)
    monkeypatch.setattr(loop, "_stopping", asyncio.Event())
    monkeypatch.setattr(channel, "_record", record)
    monkeypatch.setattr(bot_run, "record_inbound", turn)
    monkeypatch.setattr(inbound, "_CONSENT_SENT", OrderedDict())
    _wipe(granted)
    add_members(granted, {A: granted.org_a, B: granted.org_a, C: granted.org_a,
                          D: granted.org_b, E: granted.org_b})
    yield w
    _wipe(granted)
    drop_members(granted, A, B, C, D, E)


async def _begin(w: Any, org: str, member: str) -> None:
    """The first pass logs the baseline, so the next pass is a real one."""
    cards, w.cards = w.cards, []
    assert await loop.member_pass(org, member) == "baseline"
    w.cards = cards


async def _say(w: Any, phone: str, body: str, at: datetime | None = None,
               wamid: str | None = None) -> None:
    """The member types *body* in WhatsApp. Meta sends whole seconds."""
    when = at or datetime.now(UTC)
    res = await _webhook(w.p, {"field": "messages", "value": {
        "metadata": {"display_phone_number": "919800000000", "phone_number_id": _BOT},
        "contacts": [{"profile": {"name": "A"}, "wa_id": phone}],
        "messages": [{"from": phone, "id": wamid or f"wamid.{uuid.uuid4().hex}",
                      "timestamp": str(int(when.timestamp())), "type": "text",
                      "text": {"body": body}}]}})
    assert res.status_code == 200, res.text


class TestTheMigration:
    def _file(self) -> Path:
        found = [f for f in _MIGRATIONS.glob("[0-9]*_*.sql")
                 if "whatsapp_member_links ADD COLUMN IF NOT EXISTS stopped_at"
                 in f.read_text(encoding="utf-8")]
        assert len(found) == 1, found
        return found[0]

    def test_it_only_adds_one_nullable_column_and_runs_twice(self, promoted: Any) -> None:  # noqa: F811
        sql = "\n".join(line for line in self._file().read_text(encoding="utf-8").splitlines()
                        if not line.startswith("--"))
        words = [s.strip() for s in sql.split(";") if s.strip()]
        assert words == ["BEGIN", "ALTER TABLE whatsapp_member_links ADD COLUMN IF NOT EXISTS "
                         "stopped_at TIMESTAMPTZ", "COMMIT"]
        with promoted.admin_engine.begin() as c:
            for _ in range(2):
                c.execute(text(words[1]))
            col = c.execute(text(
                "SELECT is_nullable, column_default FROM information_schema.columns "
                "WHERE table_name = 'whatsapp_member_links' AND column_name = 'stopped_at'"
            )).one()
        assert tuple(col) == ("YES", None)

    async def test_a_row_of_old_code_has_no_yes(self, world: Any) -> None:
        p, phone = world.p, _phone()
        with p.admin_engine.begin() as c:
            c.execute(text(
                "INSERT INTO whatsapp_member_links (organization_id, member_email, wa_id, "
                "status, is_current, linked_at) VALUES (CAST(:o AS uuid), :m, :wa, 'active', "
                "true, now())"), {"o": p.org_a, "m": A, "wa": phone})
        async with _db(p):
            assert await consent.consented(p.org_a, A, phone) is False


class TestTheRule:
    @pytest.mark.parametrize(("yes", "stop"), [
        (None, None), (None, "1 minute"), ("10 minutes", "5 minutes"),
        ("10 minutes", "10 minutes")],
        ids=["never", "stop-only", "later-stop", "tie"])
    @pytest.mark.parametrize("when", [MORNING, NOON], ids=["brief", "interrupt"])
    async def test_no_yes_sends_nothing_and_writes_no_outbox_row(
            self, world: Any, yes: str | None, stop: str | None, when: datetime) -> None:
        p, phone = world.p, _phone()
        _link(p, p.org_a, A, phone, yes=yes, stop=stop)
        _open_window(p, p.org_a, A, phone)
        world.now, world.cards = when, [_card(1), _card(2)]
        async with _db(p):
            await _begin(world, p.org_a, A)
            assert await loop.member_pass(p.org_a, A) == "no_consent"
            assert await loop.member_pass(p.org_a, A) == "no_consent"
            # The adapter refuses on its own too, whatever the loop decided.
            got = await channel.deliver(p.org_a, A, kind="brief", body="b", outbox_id="x",
                                        reach=(phone, True))
        assert got.reason == "no_consent"
        assert world.sent == [] and _count(p, "reach_outbox") == 0
        assert _count(p, "reach_signal_log", "outcome = 'skipped'") == 2

    async def test_a_yes_counts_for_its_org_its_phone_and_an_active_link_only(
            self, world: Any) -> None:
        p, one, two = world.p, _phone(), _phone()
        _link(p, p.org_b, A, one, yes="1 minute")
        _link(p, p.org_a, A, one, current=False)
        _link(p, p.org_a, B, two, yes="1 minute", status="revoked", current=False)
        async with _db(p):
            assert await consent.consented(p.org_b, A.upper(), one) is True
            assert await consent.consented(p.org_a, A, one) is False
            assert await consent.consented(p.org_b, B, one) is False
            assert await consent.consented(p.org_b, A, two) is False
            assert await consent.consented(p.org_a, B, two) is False

    async def test_a_yes_sends_one_brief_and_no_backlog(self, world: Any) -> None:
        p, phone = world.p, _phone()
        _link(p, p.org_a, A, phone)
        _open_window(p, p.org_a, A, phone)
        world.now, world.cards = MORNING, [_card(n) for n in range(10)]
        async with _db(p):
            await _begin(world, p.org_a, A)
            assert await loop.member_pass(p.org_a, A) == "no_consent"
            assert (await consent.member_says(p.org_a, A, True)) == consent.Changed(1, True)
            assert await loop.member_pass(p.org_a, A) == "brief:sent"
            world.now = NOON
            assert await loop.member_pass(p.org_a, A) == "nothing"
            world.cards.append(_card(99))
            assert await loop.member_pass(p.org_a, A) == "interrupt:sent"
        assert len(world.sent) == 2 and "Card 99" in world.sent[1][1]
        assert "Card 1" not in world.sent[1][1].replace("Card 99", "")

    async def test_a_stop_between_the_plan_and_the_send_holds(
            self, world: Any, monkeypatch: pytest.MonkeyPatch) -> None:
        p, phone = world.p, _phone()
        _link(p, p.org_a, A, phone, yes="10 minutes")
        _open_window(p, p.org_a, A, phone)
        world.cards = [_card(1)]
        real = outbox.plan

        async def plan_then_stop(*a: Any, **kw: Any) -> Any:
            got = await real(*a, **kw)
            await consent.stop_phone(p.org_a, phone, datetime.now(UTC))
            return got

        async with _db(p):
            await _begin(world, p.org_a, A)
            monkeypatch.setattr(outbox, "plan", plan_then_stop)
            got = await loop.member_pass(p.org_a, A)
        # The brief of the day is due too, so both sends met the STOP.
        assert got == "brief:skipped:no_consent,interrupt:skipped:no_consent"
        assert world.sent == []
        assert _count(p, "reach_outbox", "state = 'skipped' AND reason = 'no_consent'") == 2

    async def test_the_own_request_goes_and_the_rule_request_does_not(
            self, world: Any) -> None:
        p, phone = world.p, _phone()
        _link(p, p.org_a, A, phone)
        _open_window(p, p.org_a, A, phone)
        async with _db(p):
            await _begin(world, p.org_a, A)
            world.now = datetime.now(UTC)
            await requests.tell_me(p.org_a, A, source="chat", title="Mine",
                                   requested_by=A, urgency="urgent")
            await requests.tell_me(p.org_a, A, source="email.rule", title="Rule",
                                   requested_by=B, urgency="urgent")
            got = await loop.member_pass(p.org_a, A)
            assert "request:sent" in got, got
            assert await requests.undelivered(p.org_a, A) == []
            assert await requests.may_nudge(p.org_a, A) is False
        assert len(world.sent) == 1
        assert "Mine" in world.sent[0][1] and "Rule" not in world.sent[0][1]

    async def test_a_stop_closes_the_requests_from_before_it(self, world: Any) -> None:
        """The STOP itself opens the 24-hour window. A request that waited for
        the window must not go out on it."""
        p, phone = world.p, _phone()
        _link(p, p.org_a, A, phone, yes="10 minutes")
        async with _db(p):
            await _begin(world, p.org_a, A)
            await requests.tell_me(p.org_a, A, source="chat", title="Before",
                                   requested_by=A, urgency="urgent")
        with p.admin_engine.begin() as c:
            c.execute(text("UPDATE reach_requests SET created_at = now() - interval '1 minute' "
                           "WHERE member_email = :m"), {"m": A})
        await _say(world, phone, "STOP")
        world.sent.clear()
        async with _db(p):
            assert await channel.window_open(p.org_a, phone)
            world.now = datetime.now(UTC)
            assert await loop.member_pass(p.org_a, A) == "no_consent"
            assert await requests.undelivered(p.org_a, A) == [] and world.sent == []
        with p.admin_engine.begin() as c:
            c.execute(text("UPDATE whatsapp_member_links SET stopped_at = now() - "
                           "interval '1 minute' WHERE member_email = :m"), {"m": A})
        async with _db(p):
            await requests.tell_me(p.org_a, A, source="chat", title="After",
                                   requested_by=A, urgency="urgent")
            world.now = datetime.now(UTC)
            assert "request:sent" in await loop.member_pass(p.org_a, A)
        assert len(world.sent) == 1 and "After" in world.sent[0][1]

    async def test_send_my_brief_now_needs_no_yes(self, world: Any) -> None:
        p, phone = world.p, _phone()
        _link(p, p.org_a, A, phone)
        _open_window(p, p.org_a, A, phone)
        world.cards = [_card(1)]
        async with _db(p):
            snap = await loop.snapshot(p.org_a, None)
            got = await loop.send_brief(p.org_a, A, snap, key="now:1", own_act=True)
            assert got == "sent"
            got = await loop.send_brief(p.org_a, A, snap, key="now:2")
            assert got == "skipped:no_consent"
        assert len(world.sent) == 1


class TestStopAndStart:
    async def test_start_then_stop_then_a_late_copy_of_the_start(self, world: Any) -> None:
        p, phone = world.p, _phone()
        lid = _link(p, p.org_a, A, phone)
        t = datetime.now(UTC) - timedelta(minutes=10)
        await _say(world, phone, "START", t, "wamid.start")
        async with _db(p):
            assert await consent.consented(p.org_a, A, phone) is True
        await _say(world, phone, " stop ", t + timedelta(minutes=1))
        await _say(world, phone, "START", t, f"wamid.late{TAG}")
        async with _db(p):
            assert await consent.consented(p.org_a, A, phone) is False
        yes, stop = _times(p, lid)
        assert yes is not None and stop > yes
        await _say(world, phone, "Start", t + timedelta(minutes=2))
        async with _db(p):
            assert await consent.consented(p.org_a, A, phone) is True
        # A late copy of the old STOP does not undo the newer yes.
        await _say(world, phone, "STOP", t + timedelta(minutes=1), f"wamid.olds{TAG}")
        async with _db(p):
            assert await consent.consented(p.org_a, A, phone) is True
        texts = [body.split(".")[0].split(",")[0] for _to, body in world.sent]
        off = "The messages are not on for this phone"
        assert texts == ["Yes", "Stopped", off, "Yes"] and world.turns == []

    async def test_a_stop_of_the_same_second_wins(self, world: Any) -> None:
        p, phone = world.p, _phone()
        _link(p, p.org_a, A, phone)
        t = datetime.now(UTC) - timedelta(minutes=5)
        for body in ("STOP", "START"):
            await _say(world, phone, body, t)
        async with _db(p):
            assert await consent.consented(p.org_a, A, phone) is False

    async def test_a_yes_in_the_app_then_a_stop_at_once(self, world: Any) -> None:
        p, phone = world.p, _phone()
        _link(p, p.org_a, A, phone)
        async with _db(p):
            await consent.member_says(p.org_a, A, True)
        await _say(world, phone, "STOP")
        async with _db(p):
            assert await consent.consented(p.org_a, A, phone) is False
            await consent.member_says(p.org_a, A, True)
            assert await consent.consented(p.org_a, A, phone) is True

    async def test_a_start_older_than_the_link_is_no_yes(self, world: Any) -> None:
        p, phone = world.p, _phone()
        lid = _link(p, p.org_a, A, phone, linked="1 minute")
        await _say(world, phone, "START", datetime.now(UTC) - timedelta(minutes=5))
        assert _times(p, lid) == (None, None)
        assert [b[:23] for _to, b in world.sent] == ["The messages are not on"]
        async with _db(p):
            assert await consent.start_phone(p.org_a, phone, None) == consent.Changed(0, False)
        assert _times(p, lid) == (None, None)

    async def test_one_phone_in_two_orgs(self, world: Any) -> None:
        p, phone, other = world.p, _phone(), _phone()
        in_a = _link(p, p.org_a, A, phone, current=False, yes="10 minutes")
        in_b = _link(p, p.org_b, A, phone)
        stranger = _link(p, p.org_b, B, other, yes="10 minutes")
        before = _times(p, in_a)
        await _say(world, phone, "START", datetime.now(UTC) - timedelta(minutes=1))
        assert _times(p, in_a) == before, "a START is for the current link only"
        assert _times(p, in_b)[0] is not None
        await _say(world, phone, "STOP")
        assert _times(p, in_a)[1] is not None and _times(p, in_b)[1] is not None
        assert _times(p, stranger)[1] is None, "another phone does not change"

    async def test_a_start_of_a_person_who_left_is_no_yes(self, world: Any) -> None:
        p, phone = world.p, _phone()
        lid = _link(p, p.org_a, A, phone)
        world.active = False
        await _say(world, phone, "START")
        assert _times(p, lid) == (None, None) and world.sent == []
        await _say(world, phone, "STOP")
        assert _times(p, lid)[1] is not None, "a STOP is open to everybody"

    async def test_the_reply_says_yes_only_for_the_phone_that_reach_uses(
            self, world: Any) -> None:
        p, old, new = world.p, _phone(), _phone()
        _link(p, p.org_a, A, old, linked="2 hours")
        _link(p, p.org_a, A, new, linked="1 hour")
        for phone in (old, new):
            await _say(world, phone, "START")
        assert [(to, b[:3]) for to, b in world.sent] == [(old, "The"), (new, "Yes")]

    async def test_a_start_opens_the_window_and_calls_no_model(self, world: Any) -> None:
        p, phone = world.p, _phone()
        _link(p, p.org_a, A, phone)
        async with _db(p):
            assert not await channel.window_open(p.org_a, phone)
        await _say(world, phone, "START")
        async with _db(p):
            assert await channel.window_open(p.org_a, phone)
        assert world.turns == []
        assert _count(p, "whatsapp_bot_messages", "state = 'replied'") == 1

    async def test_a_longer_text_changes_nothing(self, world: Any) -> None:
        p, phone = world.p, _phone()
        lid = _link(p, p.org_a, A, phone)
        for body in ("please stop", "start my day", "STOP."):
            await _say(world, phone, body)
        assert _times(p, lid) == (None, None) and len(world.turns) == 3


class TestTheRoute:
    async def _put(self, org: str, member: str, body: dict[str, Any]) -> Any:
        from gateway.db import bind_tenant, release_tenant
        from gateway.routes.whatsapp_channel import link

        app = FastAPI()
        app.include_router(link.router)
        app.dependency_overrides[get_current_user] = lambda: UserContext(
            email=member, role=UserRole.EMPLOYEE, access=build_access(["feature:chat"]))
        token = bind_tenant(org)
        try:
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                         base_url="http://gateway.test") as client:
                return await client.put("/me/whatsapp-link/nudges", json=body)
        finally:
            release_tenant(token)

    async def test_it_changes_the_link_of_the_caller_in_this_org_only(
            self, world: Any) -> None:
        p = world.p
        mine = _link(p, p.org_a, A, _phone())
        others = [_link(p, p.org_b, A, _phone()), _link(p, p.org_a, B, _phone())]
        async with _db(p):
            res = await self._put(p.org_a, A, {"nudges": True})
            assert (res.status_code, res.json()) == (200, {"nudges": True})
            assert _times(p, mine)[0] is not None
            res = await self._put(p.org_a, A, {"nudges": False})
            assert (res.status_code, res.json()) == (200, {"nudges": False})
            res = await self._put(p.org_a, C, {"nudges": True})
            assert res.status_code == 409
        assert [_times(p, i) for i in others] == [(None, None)] * 2


class TestTheMergeSendsNothing:
    """Acceptance 6: production on 2026-12-29 holds ``REACH_ORGS=*``, three
    members, five active links and no yes."""

    @pytest.mark.parametrize("orgs", ["*", "listed"])
    @pytest.mark.parametrize("when", [MORNING, NOON], ids=["brief", "interrupt"])
    async def test_five_links_and_no_yes(self, world: Any, orgs: str, when: datetime,
                                         monkeypatch: pytest.MonkeyPatch) -> None:
        p = world.p
        for org, member in ((p.org_a, A), (p.org_a, B), (p.org_a, C), (p.org_b, D),
                            (p.org_b, E)):
            phone = _phone()
            _link(p, org, member, phone)
            _open_window(p, org, member, phone)
        monkeypatch.setattr(get_settings(), "reach_orgs",
                            "*" if orgs == "*" else f"{p.org_a},{p.org_b}")
        async with _db(p):
            await loop.run_tick()  # the baseline
            world.now, world.cards = when, [_card(1), _card(2)]
            got = await loop.run_tick()
        # Each linked member really had a pass, so the zero is the consent's.
        assert list(got.values()).count("no_consent") == (0 if orgs == "*" else 5), got
        assert world.sent == [] and _count(p, "reach_outbox", "state = 'sent'") == 0
