"""WN-10 part 2, R8: the linked number of a company and its own team, with two orgs.

Spec: ``project-docs/specs/team_chats.md`` §7.12.8 (D286, task 7171). Code:
``whatsapp_channel/company.py``, ``reach/team_number.py``,
``routes/team_chats/wa_door.py``, ``reach/whatsapp.py`` and ``bot_run.py``.

A REAL Postgres with FORCE RLS, as the app role, and the real door of the gateway.
The link service is the local fake of ``test_wa_connect_routes_r8.py``. It speaks
the wire of ``contract/v2`` with the crypto of ``_wa_door_kit``. No device exists,
and nothing reaches WhatsApp or Meta.

* **The person** (points 3 and 5): only an active member of the same org, with a
  link through the device of now. A code of org B links nobody at the number of A.
* **The words** (point 6): STOP, START and a question.
* **Once** (point 7): a repeat of one id does nothing.
* **No healthy number** (point 8): the nudge goes nowhere, and never to the bot.
* **The switch** (point 9): a number starts with the messages off.
* **The migration**: each old row stays, and the bot sees no link of a company.

⚠️ It SKIPS without ``TENANT_LADDER_DATABASE_URL``, and a skip is not a pass.
"""

from __future__ import annotations

import asyncio
import json
import uuid
from collections.abc import Iterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any
from zoneinfo import ZoneInfo

import httpx
import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.team_chats", reason="gateway not installed")

from acb_auth import UserContext, UserRole
from acb_common import get_settings
from acb_common.db import bind_tenant, release_tenant
from fastapi import FastAPI
from gateway.reach import consent, loop, outbox, requests, team_number
from gateway.reach import routes as reach_routes
from gateway.reach import whatsapp as reach_channel
from gateway.routes.shell.state import Day
from gateway.routes.whatsapp_channel import company, inbound, link
from gateway.team_channels import wa_link
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from tests.unit import _r8_lists as r8_lists
from tests.unit import _wa_door_kit as kit
from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_reach_loop import card
from tests.unit.test_wa_connect_routes_r8 import _Service
from tests.unit.test_wac_bot_run_r8 import (  # noqa: F401  (fixtures used by name)
    _ANSWER,
    _APP_ROLE,
    _DB_GATE,
    _change,
    _email,
    _post,
    _seed_link,
    _seed_member,
    app_engine,
    bot,
    granted,
    promoted,
)

DIRECT = "/internal/team-chats/direct"
DEV_A, DEV_B = kit.DEVICE_A, kit.DEVICE_B


def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    assert "tests/unit/test_wa_direct_r8.py" in r8_lists.must_run()


def _run_admin(p: Any, sql: str, **params: Any) -> list[Any]:
    with p.admin_engine.begin() as c:
        got = c.execute(text(sql), params)
        return list(got.all()) if got.returns_rows else []


def _device(w: Any, org: str, device: str, *, on: bool = True, state: str = "connected") -> None:
    _run_admin(w.p, "DELETE FROM team_chat_wa_devices WHERE organization_id = CAST(:o AS uuid)",
               o=org)
    _run_admin(w.p, "INSERT INTO team_chat_wa_devices (organization_id, device_jid, state, "
                    "team_send_jid) VALUES (CAST(:o AS uuid), :d, :s, :t)",
               o=org, d=device, s=state, t=device if on else None)


@pytest.fixture()
def wa(bot: Any, monkeypatch: pytest.MonkeyPatch) -> Iterator[Any]:  # noqa: F811
    """Both orgs with a number, both switches on, and one active member each."""
    p = bot.p
    svc = _Service()
    with p.admin_engine.begin() as c:
        c.execute(text("GRANT EXECUTE ON FUNCTION public.whatsapp_member_link_for_code(text, text) "
                       f"TO {_APP_ROLE}"))
    kit.open_door(monkeypatch, p.org_a, p.org_b)
    s = get_settings()
    monkeypatch.setattr(s, "whatsapp_team_number_orgs", f"{p.org_a},{p.org_b}", raising=False)
    monkeypatch.setattr(s, "wa_group_trial_control", svc.url, raising=False)
    monkeypatch.setattr(kit, "tenant_engine_scope", lambda _dsn: _nothing())
    monkeypatch.setattr(team_number, "_WAITS", {"answer": (0.0,), "nudge": (0.0,)})
    monkeypatch.setattr(team_number, "_MODE_WAITS", (0.0,))
    w = SimpleNamespace(p=p, svc=svc, bot=bot, a=p.org_a, b=p.org_b, n=0,
                        asha=_email("asha"), ben=_email("ben"))
    _seed_member(p.admin_engine, org=w.a, email=w.asha)
    _seed_member(p.admin_engine, org=w.b, email=w.ben)
    _device(w, w.a, DEV_A)
    _device(w, w.b, DEV_B)
    try:
        yield w
    finally:
        svc.close()
        for table in ("whatsapp_bot_messages", "whatsapp_member_links", "team_chat_wa_devices"):
            _run_admin(p, f"DELETE FROM {table} WHERE organization_id::text IN (:a, :b)",
                       a=w.a, b=w.b)


@asynccontextmanager
async def _nothing() -> Any:
    yield


@asynccontextmanager
async def _live(w: Any) -> Any:
    """The engine of the app role, and at the end each work beside a request."""
    async with tenant_engine_scope(w.p.app_url.render_as_string(hide_password=False)):
        yield
        await _settle(w)


async def _settle(w: Any) -> None:
    for _ in range(3):
        waiting = [*company._LATER, *team_number._MODES]
        if waiting:
            await asyncio.wait_for(asyncio.gather(*waiting), timeout=20)
        await asyncio.wait_for(w.bot.bot_run.wait_for_runs(), timeout=20)


def _phone() -> str:
    return "91" + str(uuid.uuid4().int)[:10]


def _lid() -> str:
    return str(uuid.uuid4().int)[:14] + "@lid"


def _body(w: Any, words: str, *, phone: str, lid: str, kind: str = "text", device: str = DEV_A,
          mid: str | None = None, at: datetime | None = None,
          forwarded: bool = False, reply_to: str | None = None) -> dict[str, Any]:
    w.n += 1
    when = at or datetime.now(UTC)
    return {"device": device, "id": mid or f"3AAA{w.n:016d}", "kind": kind,
            "sent_at": when.strftime("%Y-%m-%dT%H:%M:%SZ"), "sender_id": lid, "phone": phone,
            "text": words, "forwarded": forwarded,
            **({"reply_to_id": reply_to} if reply_to else {})}


async def _say(w: Any, words: str, *, org: str | None = None, **kw: Any) -> kit.Answer:
    got = await kit.send("", DIRECT, org or w.a, _body(w, words, **kw))
    await _settle(w)
    return got


def _pending(w: Any, org: str, email: str, *, minutes: int = 15) -> str:
    """One code that the page of the member showed. Gives the link message."""
    code = link.new_code()
    # A new code replaces the one before, as the page does it.
    _run_admin(w.p, "DELETE FROM whatsapp_member_links WHERE organization_id = CAST(:o AS uuid) "
                    "AND member_email = :e AND status = 'pending'", o=org, e=email)
    _run_admin(w.p, "INSERT INTO whatsapp_member_links (organization_id, member_email, code_hash, "
                    "code_expires_at, status) VALUES (CAST(:o AS uuid), :e, :h, :x, 'pending')",
               o=org, e=email, h=link.code_hash(code),
               x=datetime.now(UTC) + timedelta(minutes=minutes))
    return f"Link me: {code}"


async def _link(w: Any, *, org: str | None = None, email: str | None = None,
                device: str = DEV_A, phone: str | None = None) -> tuple[str, str]:
    """A member who linked the phone. Gives the phone and the address."""
    org, phone, lid = org or w.a, phone or _phone(), _lid()
    got = await _say(w, _pending(w, org, email or w.asha), org=org, phone=phone, lid=lid,
                     kind="link", device=device)
    assert (got.status, got.signed, got.body) == (200, True, {"person": "linked"})
    w.svc.directs.clear()
    return phone, lid


def _links(w: Any, phone: str) -> list[tuple[Any, ...]]:
    return [tuple(r) for r in _run_admin(
        w.p, "SELECT organization_id::text, member_email, status, is_current, device_jid, "
             "sender_id FROM whatsapp_member_links WHERE wa_id = :w ORDER BY created_at", w=phone)]


def _rows(w: Any, phone: str) -> list[tuple[str, str, str | None]]:
    return [tuple(r) for r in _run_admin(
        w.p, "SELECT direction, state, device_jid FROM whatsapp_bot_messages WHERE wa_id = :w "
             "ORDER BY received_at, direction", w=phone)]


def _texts(w: Any) -> list[tuple[str, str, str]]:
    return [(org, a["to"], a["text"]) for org, a in w.svc.directs]


async def _nudge(w: Any, phone: str, *, org: str | None = None, member: str | None = None,
                 outbox: str = "o-1", own: bool = False) -> Any:
    return await reach_channel.deliver(
        org or w.a, member or w.asha, kind="interrupt", body="Work needs you.",
        outbox_id=outbox, reach=(phone, True), own_act=own)


pytestmark = _DB_GATE


# ── The link (point 4) ──────────────────────────────────────────────────────

async def test_a_member_links_with_a_message_to_the_number(wa: Any) -> None:
    async with _live(wa):
        phone, lid = _phone(), _lid()
        got = await _say(wa, _pending(wa, wa.a, wa.asha), phone=phone, lid=lid, kind="link")
        assert (got.status, got.body) == (200, {"person": "linked"})
        assert _links(wa, phone) == [(wa.a, wa.asha, "active", True, DEV_A, lid)]
        [(org, to, words)] = _texts(wa)
        assert (org, to) == (wa.a, phone) and "START" in words and "STOP" in words
        # The bot of Metorite does not see this link, and it sent nothing.
        assert await inbound._active_links_for_phone(phone) == []
        assert wa.bot.sent == []


async def test_a_link_needs_a_good_code_of_the_same_org(wa: Any) -> None:
    """Point 3. The door of A never takes a code of B, an old code or no code."""
    async with _live(wa):
        for words in (_pending(wa, wa.b, wa.ben), _pending(wa, wa.a, wa.asha, minutes=-1),
                      "Link me: AAAAAAAAAAAAAAAAAAAAAAAAAA", "Link me: x"):
            phone = _phone()
            got = await _say(wa, words, phone=phone, lid=_lid(), kind="link")
            assert (got.status, got.body) == (200, {"person": "none"}), words
            assert _links(wa, phone) == [] and _rows(wa, phone) == []
        forwarded = await _say(wa, _pending(wa, wa.a, wa.asha), phone=_phone(), lid=_lid(),
                               kind="link", forwarded=True)
        assert forwarded.body == {"person": "none"}
        assert wa.svc.directs == []


async def test_the_code_of_a_person_who_left_links_nobody(wa: Any) -> None:
    async with _live(wa):
        words = _pending(wa, wa.a, wa.asha)
        _run_admin(wa.p, "UPDATE app_user SET status = 'suspended' WHERE email = :e", e=wa.asha)
        got = await _say(wa, words, phone=_phone(), lid=_lid(), kind="link")
        assert got.body == {"person": "none"} and wa.svc.directs == []


async def test_a_phone_of_another_member_stays_theirs(wa: Any) -> None:
    async with _live(wa):
        phone, _ = await _link(wa)
        other = _email("omar")
        _seed_member(wa.p.admin_engine, org=wa.a, email=other)
        got = await _say(wa, _pending(wa, wa.a, other), phone=phone, lid=_lid(), kind="link")
        assert got.body == {"person": "none"}
        assert [r[1:3] for r in _links(wa, phone)] == [(wa.asha, "active")]


async def test_a_bad_code_of_a_linked_member_keeps_the_link(wa: Any) -> None:
    async with _live(wa):
        phone, lid = await _link(wa)
        got = await _say(wa, "Link me: AAAAAAAAAAAAAAAAAAAAAAAAAA", phone=phone, lid=lid,
                         kind="link")
        assert got.body == {"person": "linked"}


async def test_the_same_link_message_twice_links_once(wa: Any) -> None:
    async with _live(wa):
        body = _body(wa, _pending(wa, wa.a, wa.asha), phone=_phone(), lid=_lid(), kind="link")
        for _ in range(2):
            got = await kit.send("", DIRECT, wa.a, body)
            await _settle(wa)
            assert got.body == {"person": "linked"}
        assert len(_links(wa, body["phone"])) == 1 and len(wa.svc.directs) == 1


async def test_a_member_moves_between_the_bot_and_the_number(wa: Any) -> None:
    """One phone has one active link in one org, whichever number it wrote to."""
    async with _live(wa):
        phone = _phone()
        _seed_link(wa.p.admin_engine, org=wa.a, email=wa.asha, phone=phone)
        got = await _say(wa, _pending(wa, wa.a, wa.asha), phone=phone, lid=_lid(), kind="link")
        assert got.body == {"person": "linked"}
        assert [(r[2], r[4]) for r in _links(wa, phone)] == [("revoked", None), ("active", DEV_A)]
        # Back to the bot.
        await _bot_link(wa, phone, _pending(wa, wa.a, wa.asha))
        assert [(r[2], r[4]) for r in _links(wa, phone)] == [
            ("revoked", None), ("revoked", DEV_A), ("active", None)]


async def _bot_link(w: Any, phone: str, words: str) -> None:
    from gateway.routes.whatsapp.transport.webhook import receive_webhook

    app = FastAPI()
    app.post("/whatsapp/webhook")(receive_webhook)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                 base_url="http://gateway.test") as client:
        assert (await _post(client, _change(phone, words))).status_code == 200


async def test_the_bot_does_not_take_a_phone_that_another_member_holds_at_the_number(
        wa: Any) -> None:
    async with _live(wa):
        phone, _ = await _link(wa)
        other = _email("omar")
        _seed_member(wa.p.admin_engine, org=wa.a, email=other)
        await _bot_link(wa, phone, _pending(wa, wa.a, other))
        assert [r[1:3] for r in _links(wa, phone)] == [(wa.asha, "active")]


# ── The door (point 5) ──────────────────────────────────────────────────────

async def test_only_the_linked_person_at_that_device_is_heard(wa: Any) -> None:
    async with _live(wa):
        phone, lid = await _link(wa)
        for who in ({"phone": phone, "lid": _lid()}, {"phone": _phone(), "lid": lid},
                    {"phone": _phone(), "lid": _lid()}):
            got = await _say(wa, "What is due today?", **who)
            assert (got.status, got.body) == (200, {"person": "none"})
        # The number of B does not know the member of A.
        got = await _say(wa, "What is due today?", org=wa.b, device=DEV_B, phone=phone, lid=lid)
        assert got.body == {"person": "none"}
        assert wa.bot.agent.calls == [] and wa.svc.directs == []
        assert len(_rows(wa, phone)) == 2  # the link and its answer


async def test_a_closed_door_is_a_signed_404(wa: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    """Points 9 and 10: the flag, the switch, and the device of another org."""
    async with _live(wa):
        phone, lid = await _link(wa)
        before = _rows(wa, phone)

        async def shut() -> None:
            got = await _say(wa, "hello", phone=phone, lid=lid)
            assert (got.status, got.signed) == (404, True)

        got = await _say(wa, "hello", phone=phone, lid=lid, device=DEV_B)
        assert (got.status, got.signed) == (404, True)
        _device(wa, wa.a, DEV_A, on=False)
        await shut()
        _device(wa, wa.a, DEV_A)
        monkeypatch.setattr(get_settings(), "whatsapp_team_number_orgs", wa.b, raising=False)
        await shut()
        assert _rows(wa, phone) == before and wa.bot.agent.calls == []


async def test_no_log_line_holds_the_words(wa: Any, monkeypatch: Any, caplog: Any) -> None:
    async with _live(wa):
        phone, lid = await _link(wa)
        with kit.captured(monkeypatch, caplog) as shown:
            await _say(wa, kit.SECRET_TEXT, phone=_phone(), lid=lid)
            await _say(wa, kit.SECRET_TEXT, phone=phone, lid=lid)
            assert kit.SECRET_TEXT not in shown() and phone not in shown() and lid not in shown()
        kept = _run_admin(wa.p, "SELECT to_jsonb(m)::text FROM whatsapp_bot_messages m "
                                "WHERE wa_id = :w", w=phone)
        assert kit.SECRET_TEXT not in json.dumps([r[0] for r in kept])


# ── The answers (point 6) ───────────────────────────────────────────────────

async def test_a_question_gets_one_answer_through_the_number(wa: Any) -> None:
    async with _live(wa):
        phone, lid = await _link(wa)
        body = _body(wa, "What is due today?", phone=phone, lid=lid)
        for _ in range(2):
            got = await kit.send("", DIRECT, wa.a, body)
            await _settle(wa)
            assert got.body == {"person": "linked"}
        assert _texts(wa) == [(wa.a, phone, _ANSWER)]
        assert wa.svc.directs[0][1]["kind"] == "answer"
        assert len(wa.bot.agent.calls) == 1 and wa.bot.sent == []
        assert {r[2] for r in _rows(wa, phone)} == {DEV_A}


async def test_an_answer_that_may_have_gone_is_not_sent_again(wa: Any) -> None:
    async with _live(wa):
        phone, lid = await _link(wa)
        wa.svc.direct_says = [(502, {"error": "unsure"})]
        await _say(wa, "What is due today?", phone=phone, lid=lid)
        assert len(wa.svc.directs) == 1
        await wa.bot.bot_run.sweep_once()
        await _settle(wa)
        assert len(wa.svc.directs) == 1


async def test_a_run_there_has_no_buttons_and_no_writes(
        wa: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    """Done-when 8. Both flags of the bot are on, and a typed YES settles nothing."""
    from gateway.routes.whatsapp_channel import acts

    b, seen = wa.bot.bot_run, []
    s = get_settings()
    for name, value in (("whatsapp_assistant_native_ui", True), ("whatsapp_assistant_writes", True),
                        ("whatsapp_assistant_writes_orgs", wa.a)):
        assert name in type(s).model_fields, name
        monkeypatch.setattr(s, name, value, raising=False)
    assert b.flags.native_ui_enabled() and b.flags.writes_enabled(wa.a)

    async def model(_req: Any, _msg: str, _hist: Any, _attempt: Any, _run: str, **kw: Any) -> Any:
        seen.append((kw["native"], kw["writes"]))
        return "Fine.", []

    async def boom(*_a: Any, **_kw: Any) -> Any:
        raise AssertionError("a word settled an act or saved a rule")

    monkeypatch.setattr(b, "_model_answer", model)
    monkeypatch.setattr(acts, "settle", boom)
    monkeypatch.setattr(b, "_crm_text_answer", boom)
    async with _live(wa):
        phone, lid = await _link(wa)
        await _say(wa, "YES 4711", phone=phone, lid=lid)
        assert seen == [(False, False)] and _texts(wa) == [(wa.a, phone, "Fine.")]


async def test_a_stop_binds_the_org_of_its_number_only(wa: Any) -> None:
    """One phone in two companies. An address belongs to one company only."""
    async with _live(wa):
        phone, lid = await _link(wa)
        got = await _say(wa, _pending(wa, wa.b, wa.ben), org=wa.b, device=DEV_B, phone=phone,
                         lid=lid, kind="link")
        assert got.body == {"person": "linked"}
        await _yes(wa)
        await _yes(wa, wa.b, wa.ben)
        await _say(wa, "STOP", phone=phone, lid=lid)
        assert await consent.consented(wa.a, wa.asha, phone) is False
        assert await consent.consented(wa.b, wa.ben, phone) is True


async def test_the_page_of_the_member_gives_the_number_of_the_company(wa: Any) -> None:
    async with _live(wa):
        assert await link.number_of(wa.a) == "15550000001"
        _device(wa, wa.a, DEV_A, on=False)
        assert await link.number_of(wa.a) == link.flags.display_number()


async def test_start_and_stop(wa: Any) -> None:
    async with _live(wa):
        phone, lid = await _link(wa)
        assert (await _nudge(wa, phone)).reason == "no_consent"
        await _say(wa, "START", phone=phone, lid=lid)
        assert _texts(wa) == [(wa.a, phone, inbound.REPLY_START)] or \
            _texts(wa) == [(wa.a, phone, inbound.REPLY_START_OFF)]
        assert await consent.consented(wa.a, wa.asha, phone) is True
        await _say(wa, " stop ", phone=phone, lid=lid)
        assert _texts(wa)[-1] == (wa.a, phone, inbound.REPLY_STOP)
        assert await consent.consented(wa.a, wa.asha, phone) is False
        # A START from before the STOP, which comes late, changes nothing.
        await _say(wa, "START", phone=phone, lid=lid, at=datetime.now(UTC) - timedelta(seconds=5))
        assert await consent.consented(wa.a, wa.asha, phone) is False
        # A forward is not a word of the member.
        await _say(wa, "START", phone=phone, lid=lid, forwarded=True,
                   at=datetime.now(UTC) + timedelta(seconds=5))
        assert await consent.consented(wa.a, wa.asha, phone) is False


# ── The nudge (points 2, 3, 7 and 8) ────────────────────────────────────────

async def _yes(w: Any, org: str | None = None, member: str | None = None) -> None:
    assert (await consent.member_says(org or w.a, member or w.asha, True)).yes


async def test_a_nudge_goes_through_the_number_of_the_org(wa: Any) -> None:
    async with _live(wa):
        phone, _ = await _link(wa)
        other, _ = await _link(wa, org=wa.b, email=wa.ben, device=DEV_B)
        await _yes(wa)
        await _yes(wa, wa.b, wa.ben)
        assert await reach_channel.reach_state(wa.a, wa.asha) == (phone, True)
        got = await _nudge(wa, phone)
        assert (got.state, got.regime) == ("sent", "free_text")
        assert (await _nudge(wa, other, org=wa.b, member=wa.ben)).state == "sent"
        assert _texts(wa) == [(wa.a, phone, "Work needs you."), (wa.b, other, "Work needs you.")]
        assert {a["kind"] for _o, a in wa.svc.directs} == {"nudge"} and wa.bot.sent == []
        # A repeat of the same request: the same id, and the service refuses it.
        assert (await _nudge(wa, phone)).reason == "send_unsure"
        assert len({a["id"] for _o, a in wa.svc.directs}) == 2


async def test_a_number_cannot_write_to_a_person_of_another_org(wa: Any) -> None:
    """Point 3, at the last check before the service, with no caller to trust."""
    async with _live(wa):
        phone, _ = await _link(wa)
        other, _ = await _link(wa, org=wa.b, email=wa.ben, device=DEV_B)
        await _yes(wa)
        await _yes(wa, wa.b, wa.ben)
        for org, member, to in ((wa.a, wa.ben, other), (wa.a, wa.asha, other),
                                (wa.b, wa.asha, phone), (wa.a, wa.asha, _phone()),
                                (wa.a, "customer@example.test", phone)):
            for kind in ("nudge", "answer"):
                assert await team_number.send(
                    org, member, to, kind=kind, message_id=team_number.send_id("t", to),
                    body="x", needs_yes=False) == team_number.NOT_READY
        assert wa.svc.directs == []


@pytest.mark.parametrize("what", ["disconnected", "logged_out", "banned", "switch", "other_device", "left", "revoked"])
async def test_with_no_healthy_number_a_nudge_goes_nowhere(wa: Any, what: str) -> None:
    """Point 8. The bot is open for this org, and it still gets nothing."""
    async with _live(wa):
        phone, _ = await _link(wa)
        await _yes(wa)
        if what in ("disconnected", "logged_out", "banned"):
            _device(wa, wa.a, DEV_A, state=what)
        elif what == "switch":
            _device(wa, wa.a, DEV_A, on=False)
        elif what == "other_device":
            _device(wa, wa.a, "15550000009:3@s.whatsapp.net")
        elif what == "left":
            _run_admin(wa.p, "UPDATE app_user SET status = 'suspended' WHERE email = :e",
                       e=wa.asha)
        else:
            _run_admin(wa.p, "UPDATE whatsapp_member_links SET status = 'revoked', "
                             "is_current = false WHERE wa_id = :w", w=phone)
        got = await _nudge(wa, phone, own=True)
        assert (got.state, got.reason) == (
            "skipped", "no_link" if what == "revoked" else team_number.NOT_READY)
        assert wa.svc.directs == [] and wa.bot.sent == []


async def test_a_nudge_with_the_flag_off_does_not_move_to_the_bot(
        wa: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    async with _live(wa):
        phone, _ = await _link(wa)
        await _yes(wa)
        monkeypatch.setattr(get_settings(), "whatsapp_team_number_orgs", "", raising=False)
        assert await reach_channel.reach_state(wa.a, wa.asha) == (None, False)
        # The loop read the phone while the flag was on, and it goes off before the send.
        for own in (False, True):
            got = await _nudge(wa, phone, own=own)
            assert (got.state, got.reason) == ("skipped", "no_link")
        assert wa.svc.directs == [] and wa.bot.sent == []


@pytest.mark.parametrize(("says", "state", "reason"), [
    ([(409, {"error": "not_connected"})], "skipped", "number_not_ready"),
    ([(409, {"error": "day_limit"})], "skipped", "day_limit"),
    ([(409, {"error": "too_soon"})] * 2, "failed", "send_retry"),
    ([(409, {"error": "too_soon"})], "sent", None),
    ([(502, {"error": "unsure"})], "failed", "send_unsure"),
])
async def test_the_answers_of_the_service(wa: Any, says: Any, state: str,
                                          reason: str | None) -> None:
    async with _live(wa):
        phone, _ = await _link(wa)
        await _yes(wa)
        wa.svc.direct_says = list(says)
        if state == "sent":  # the second try has the same id, and the first sent nothing
            wa.svc.direct_says.append((200, {"sent_at": "2026-12-24T10:00:00Z"}))
        got = await _nudge(wa, phone)
        assert (got.state, got.reason) == (state, reason) and wa.bot.sent == []


async def test_a_brief_with_no_clear_answer_never_goes_twice(
        wa: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    """WN-10b, with the real loop and the real outbox, and the ledger off.
    Mutation: let a ``send_unsure`` brief call for its full brief -> red."""
    now = datetime(2026, 12, 30, 9, 30, tzinfo=UTC)  # a Wednesday
    day, cards = Day(ZoneInfo("UTC"), 9, 18), [card("tasks:1", "overdue")]

    async def resolve(org: str, member: str) -> Any:
        return SimpleNamespace(email=member, organization_id=org)

    async def snapshot(org: str, user: Any, at: Any = None) -> Any:
        return loop.Snapshot(list(cards), at or now, day, True, True)

    async def quiet(*_a: Any) -> bool:
        return True

    monkeypatch.setattr(loop, "resolve", resolve)
    monkeypatch.setattr(loop, "snapshot", snapshot)
    monkeypatch.setattr(loop, "_quiet_day", quiet)
    monkeypatch.setattr(loop.unattended, "ledger_enabled", lambda: False)
    async with _live(wa):
        await _link(wa)
        await _yes(wa)
        await outbox.log(wa.a, wa.asha, [loop.BASELINE_MARK], "baseline")
        wa.svc.direct_says = [(502, {"error": "unsure"})]
        assert await loop.member_pass(wa.a, wa.asha, now) == "brief:failed:send_unsure"
        for minutes in (1, 2, 30):
            await loop.member_pass(wa.a, wa.asha, now + timedelta(minutes=minutes))
        assert len(wa.svc.directs) == 1


# ── The switch (point 9) ────────────────────────────────────────────────────

async def test_a_new_number_starts_with_the_messages_off(wa: Any) -> None:
    from acb_common.db import tenant_session

    async with _live(wa):
        _device(wa, wa.a, DEV_A, on=False)
        assert (await team_number.read(wa.a)).ready is False
        async with tenant_session(wa.a) as db:
            assert await wa_link.set_team(db, wa.a, on=True) is True
        assert (await team_number.read(wa.a)).ready is True
        assert await team_number.push_mode(wa.a, (0.0,)) is True
        assert wa.svc.modes == [(wa.a, True)]
        # Another number of the same org: the old switch does not count.
        _run_admin(wa.p, "UPDATE team_chat_wa_devices SET device_jid = :d "
                         "WHERE organization_id = CAST(:o AS uuid)",
                   d="15550000009:3@s.whatsapp.net", o=wa.a)
        assert (await team_number.read(wa.a)).ready is False
        # The switch of B did not move, and A cannot move it.
        assert (await team_number.read(wa.b)).ready is True
        async with tenant_session(wa.a) as db:
            assert await wa_link.set_team(db, wa.b, on=False) is False
        assert (await team_number.read(wa.b)).ready is True


# ── The migration ───────────────────────────────────────────────────────────

def test_the_unique_rules_of_the_links(wa: Any) -> None:
    def add(org: str, phone: str, *, device: str | None = None, lid: str | None = None,
            email: str | None = None) -> None:
        _run_admin(wa.p, "INSERT INTO whatsapp_member_links (organization_id, member_email, wa_id, "
                         "status, is_current, linked_at, device_jid, sender_id) VALUES "
                         "(CAST(:o AS uuid), :e, :w, 'active', true, now(), :d, :s)",
                   o=org, e=email or wa.asha, w=phone, d=device, s=lid)

    one, two, lid = _phone(), _phone(), _lid()
    add(wa.a, one)
    with pytest.raises(IntegrityError):
        add(wa.b, one)  # two current links of the bot, as before
    add(wa.b, one, device=DEV_B, lid=lid)  # the number of B does not compete
    with pytest.raises(IntegrityError):
        add(wa.b, two, device=DEV_B, lid=lid)  # one person, one link
    add(wa.a, two, device=DEV_A, lid=lid)


async def test_the_yes_of_the_app_goes_to_the_link_that_reach_sends_to(
    wa: Any, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A member holds an old phone with the bot and a newer one with the company."""
    from gateway.reach import consent, whatsapp

    old, new = _phone(), _phone()
    for phone, device, age in ((old, None, 2), (new, DEV_A, 1)):
        _run_admin(wa.p, "INSERT INTO whatsapp_member_links (organization_id, member_email, wa_id, "
                         "status, is_current, linked_at, device_jid) VALUES (CAST(:o AS uuid), :e, "
                         ":w, 'active', true, now() - make_interval(days => :n), :d)",
                   o=wa.a, e=wa.asha, w=phone, d=device, n=age)
    async with _live(wa):
        for org_list, phone in (("", old), (f"{wa.a},{wa.b}", new)):
            monkeypatch.setattr(get_settings(), "whatsapp_team_number_orgs", org_list)
            assert await whatsapp.linked_phone(wa.a, wa.asha) == phone
            assert await consent.consented(wa.a, wa.asha, phone) is False
            assert (await consent.member_says(wa.a, wa.asha, True)).yes is True
            assert await consent.consented(wa.a, wa.asha, phone) is True


@pytest.mark.parametrize("what", ["new pairing", "no device", "logged_out", "banned"])
async def test_a_link_whose_device_is_gone_does_not_hide_an_older_link(
        wa: Any, what: str) -> None:
    """WN-12. Each member holds a phone with the bot, and a newer phone with the number
    of their company. The number of A ends, and the number of B stays."""
    from gateway.reach import consent, whatsapp

    phones: dict[str, tuple[str, str]] = {}
    for org, email, device in ((wa.a, wa.asha, DEV_A), (wa.b, wa.ben, DEV_B)):
        phones[org] = (_phone(), _phone())
        for phone, dev, age in zip(phones[org], (None, device), (2, 1), strict=True):
            _run_admin(wa.p, "INSERT INTO whatsapp_member_links (organization_id, member_email, "
                             "wa_id, status, is_current, linked_at, device_jid) VALUES (CAST(:o AS "
                             "uuid), :e, :w, 'active', true, now() - make_interval(days => :n), :d)",
                       o=org, e=email, w=phone, d=dev, n=age)
    old, new = phones[wa.a]
    async with _live(wa):
        # A short loss of the line ends no link.
        _device(wa, wa.a, DEV_A, state="disconnected")
        assert await whatsapp.linked_phone(wa.a, wa.asha) == new
        assert (await consent.member_says(wa.a, wa.asha, True)).yes is True
        assert await consent.consented(wa.a, wa.asha, new) is True
        if what == "new pairing":
            _device(wa, wa.a, "15550000009:3@s.whatsapp.net")
        elif what == "no device":
            _run_admin(wa.p, "DELETE FROM team_chat_wa_devices WHERE "
                             "organization_id = CAST(:o AS uuid)", o=wa.a)
        else:
            _device(wa, wa.a, DEV_A, state=what)
        assert await whatsapp.linked_phone(wa.a, wa.asha) == old
        # The yes of the new phone never counts for the old one.
        assert await requests.may_nudge(wa.a, wa.asha) is False
        assert (await consent.member_says(wa.a, wa.asha, True)).yes is True
        assert await requests.may_nudge(wa.a, wa.asha) is True
        # The number of B did not move, and A cannot use the device of B.
        assert await whatsapp.linked_phone(wa.b, wa.ben) == phones[wa.b][1]
        _run_admin(wa.p, "UPDATE whatsapp_member_links SET device_jid = :d WHERE wa_id = :w",
                   d=DEV_B, w=new)
        assert await whatsapp.linked_phone(wa.a, wa.asha) == old


async def test_a_yes_never_goes_to_a_link_whose_device_is_gone(wa: Any) -> None:
    """WN-12. The member holds only that link, so the page asks for a new one."""
    from gateway.reach import consent

    async with _live(wa):
        phone, _ = await _link(wa)
        _device(wa, wa.a, DEV_A, state="banned")
        assert await consent.member_says(wa.a, wa.asha, True) == consent.Changed(0, False)
        # A no still reaches it.
        assert (await consent.member_says(wa.a, wa.asha, False)).links == 1
        _device(wa, wa.a, DEV_A)
        assert await reach_channel.linked_phone(wa.a, wa.asha) == phone
        assert await consent.consented(wa.a, wa.asha, phone) is False


def _two_phones(w: Any) -> tuple[str, str]:
    """Asha: an old phone with the bot, and a newer one with the number of A."""
    old, new = _phone(), _phone()
    for phone, device, age in ((old, None, 2), (new, DEV_A, 1)):
        _run_admin(w.p, "INSERT INTO whatsapp_member_links (organization_id, member_email, wa_id, "
                        "status, is_current, linked_at, device_jid) VALUES (CAST(:o AS uuid), :e, "
                        ":w, 'active', true, now() - make_interval(days => :n), :d)",
                   o=w.a, e=w.asha, w=phone, d=device, n=age)
    return old, new


@pytest.mark.parametrize("what", ["new pairing", "banned", "flag off"])
async def test_the_end_of_a_number_never_undoes_a_stop(
        wa: Any, monkeypatch: pytest.MonkeyPatch, what: str) -> None:
    """WN-12. Yes on the old phone, then yes and STOP on the new one. The number ends,
    and nothing goes to the old phone. A new yes of the member counts again."""
    from gateway.reach import consent

    user = _ask_reach_on(wa, monkeypatch)
    async with _live(wa):
        old, new = _two_phones(wa)
        at = datetime.now(UTC)
        await consent.start_phone(wa.a, old, at - timedelta(hours=3))
        await consent.start_phone(wa.a, new, at - timedelta(hours=2))
        assert await consent.consented(wa.a, wa.asha, new) is True
        await consent.stop_phone(wa.a, new, at - timedelta(hours=1))
        # While the number works, each STOP binds its own link only.
        assert await consent.consented(wa.a, wa.asha, old) is True
        if what == "new pairing":
            _device(wa, wa.a, "15550000009:3@s.whatsapp.net")
        elif what == "banned":
            _device(wa, wa.a, DEV_A, state="banned")
        else:
            monkeypatch.setattr(get_settings(), "whatsapp_team_number_orgs", "", raising=False)
        assert await reach_channel.linked_phone(wa.a, wa.asha) == old
        assert await requests.may_nudge(wa.a, wa.asha) is False
        stopped = await consent.stopped_at(wa.a, wa.asha, old)
        assert stopped is not None and stopped > at - timedelta(hours=1)
        got = await _nudge(wa, old)
        # The window of the bot is open in this call, and the STOP still holds.
        assert (got.state, got.reason) == ("skipped", "no_consent")
        assert wa.svc.directs == [] and wa.bot.sent == []
        assert (await consent.member_says(wa.a, user.email, True)).yes is True
        assert await requests.may_nudge(wa.a, wa.asha) is True


@pytest.mark.parametrize("how", ["removed", "linked again"])
async def test_a_stop_holds_after_its_link_was_revoked(wa: Any, how: str) -> None:
    """WN-12. The dead link leaves the list of the member, and its STOP stays."""
    from gateway.reach import consent

    async with _live(wa):
        old, new = _two_phones(wa)
        at = datetime.now(UTC)
        await consent.start_phone(wa.a, old, at - timedelta(hours=3))
        await consent.stop_phone(wa.a, new, at - timedelta(hours=1))
        _device(wa, wa.a, DEV_A, state="banned")
        if how == "removed":
            _run_admin(wa.p, "UPDATE whatsapp_member_links SET status = 'revoked', "
                             "is_current = false WHERE wa_id = :w", w=new)
        else:
            second = "15550000009:3@s.whatsapp.net"
            _device(wa, wa.a, second)
            await _link(wa, phone=new, device=second)
            assert await reach_channel.linked_phone(wa.a, wa.asha) == new
            _device(wa, wa.a, second, state="banned")
        assert await reach_channel.linked_phone(wa.a, wa.asha) == old
        assert await requests.may_nudge(wa.a, wa.asha) is False
        await consent.start_phone(wa.a, old, datetime.now(UTC))
        assert await requests.may_nudge(wa.a, wa.asha) is True


async def test_a_stop_to_the_bot_holds_after_the_number_of_that_phone_ended(wa: Any) -> None:
    """WN-12. STOP to the bot, then the same phone links with the number of the company,
    then the ban. The no belongs to the phone, so the older phone gets nothing."""
    from gateway.reach import consent

    async with _live(wa):
        old, new = _two_phones(wa)
        at = datetime.now(UTC)
        _run_admin(wa.p, "UPDATE whatsapp_member_links SET device_jid = NULL WHERE wa_id = :w",
                   w=new)
        await consent.start_phone(wa.a, old, at - timedelta(hours=3))
        await consent.stop_phone(wa.a, new, at - timedelta(hours=1))
        await _link(wa, phone=new)
        assert await reach_channel.linked_phone(wa.a, wa.asha) == new
        _device(wa, wa.a, DEV_A, state="banned")
        assert await reach_channel.linked_phone(wa.a, wa.asha) == old
        assert await requests.may_nudge(wa.a, wa.asha) is False
        await consent.start_phone(wa.a, old, datetime.now(UTC))
        assert await requests.may_nudge(wa.a, wa.asha) is True


@pytest.mark.parametrize("device", [None, DEV_A])
async def test_a_removed_phone_stops_no_phone_that_still_works(
        wa: Any, device: str | None) -> None:
    """WN-12. Both phones work, and the member removes the one with the STOP. The number
    did not end, so the other phone keeps its yes, as before."""
    from gateway.reach import consent

    async with _live(wa):
        stopped, other = _two_phones(wa)
        at = datetime.now(UTC)
        _run_admin(wa.p, "UPDATE whatsapp_member_links SET device_jid = :d "
                         "WHERE wa_id IN (:x, :y)", d=device, x=stopped, y=other)
        await consent.start_phone(wa.a, other, at - timedelta(hours=3))
        await consent.stop_phone(wa.a, stopped, at - timedelta(hours=1))
        assert await requests.may_nudge(wa.a, wa.asha) is True
        _run_admin(wa.p, "UPDATE whatsapp_member_links SET status = 'revoked', "
                         "is_current = false WHERE wa_id = :w", w=stopped)
        assert await requests.may_nudge(wa.a, wa.asha) is True


async def test_the_end_of_one_phone_does_not_bring_up_the_stop_of_a_third(wa: Any) -> None:
    """WN-12. A removed phone that only had the bot keeps its STOP to itself, also when
    the number of another phone of the member ends."""
    from gateway.reach import consent

    async with _live(wa):
        old, _ = _two_phones(wa)
        third, _ = _two_phones(wa)
        at = datetime.now(UTC)
        await consent.start_phone(wa.a, old, at - timedelta(hours=3))
        await consent.stop_phone(wa.a, third, at - timedelta(hours=1))
        _run_admin(wa.p, "UPDATE whatsapp_member_links SET status = 'revoked', "
                         "is_current = false WHERE wa_id = :w", w=third)
        _device(wa, wa.a, DEV_A, state="banned")
        assert await reach_channel.linked_phone(wa.a, wa.asha) == old
        assert await requests.may_nudge(wa.a, wa.asha) is True


async def test_whose_no_holds_and_from_when(wa: Any) -> None:
    """WN-12. The no of a colleague or of another company never counts, also when a
    superuser runs the statement past RLS. A no of the same instant wins."""
    from gateway.reach import consent

    colleague = _email("cleo")
    _seed_member(wa.p.admin_engine, org=wa.a, email=colleague)

    def gone(org: str, email: str) -> None:
        # Asha once had the bot on that phone, said STOP there and removed it.
        phone = _phone()
        _run_admin(wa.p, "INSERT INTO whatsapp_member_links (organization_id, member_email, wa_id, "
                         "status, is_current, linked_at, stopped_at) VALUES "
                         "(CAST(:o AS uuid), :e, :w, 'revoked', false, now(), now())",
                   o=wa.a, e=wa.asha, w=phone)
        _run_admin(wa.p, "INSERT INTO whatsapp_member_links (organization_id, member_email, wa_id, "
                         "status, is_current, linked_at, device_jid, stopped_at) VALUES "
                         "(CAST(:o AS uuid), :e, :w, 'active', true, now(), 'gone:1@s', now())",
                   o=org, e=email, w=phone)

    def says(phone: str) -> tuple[Any, Any]:
        at = {"org": wa.a, "m": wa.asha, "wa": phone, "team": True}
        [(yes,)] = _run_admin(wa.p, consent._CONSENTED_SQL, **at)
        [(no,)] = _run_admin(wa.p, consent._STOPPED_SQL, **at)
        return yes, no

    async with _live(wa):
        old, new = _two_phones(wa)
        await consent.start_phone(wa.a, old, datetime.now(UTC) - timedelta(hours=1))
        gone(wa.a, colleague)
        gone(wa.b, wa.asha)
        assert says(old) == (True, None)
        assert await consent.consented(wa.a, wa.asha, old) is True
        _device(wa, wa.a, DEV_A, state="banned")
        _run_admin(wa.p, "UPDATE whatsapp_member_links SET stopped_at = (SELECT opted_in_at FROM "
                         "whatsapp_member_links WHERE wa_id = :o) WHERE wa_id = :n", o=old, n=new)
        assert says(old)[0] is False
        # My Profile shows the same answer as Reach.
        token = bind_tenant(wa.a)
        try:
            shown = await link.get_whatsapp_link(
                UserContext(email=wa.asha, role=UserRole.EMPLOYEE, organization_id=wa.a))
        finally:
            release_tenant(token)
        assert [v.nudges for v in shown.links if v.phone_hint == old[-4:]] == [False]


async def test_a_request_from_before_a_no_does_not_go_after_a_new_link(
        wa: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    """WN-12. Ask, then the ban, then a no in the app, then a new link. The close of the
    request reads that no, which stands on the old link only."""
    from gateway.reach import consent

    async with _live(wa):
        phone, _ = await _link(wa)
        _device(wa, wa.a, DEV_A, state="banned")
        before = datetime.now(UTC) - timedelta(seconds=5)
        await consent.member_says(wa.a, wa.asha, False)
        second = "15550000009:3@s.whatsapp.net"
        _device(wa, wa.a, second)
        await _link(wa, phone=phone, device=second)
        assert await consent.consented(wa.a, wa.asha, phone) is False
        no = await consent.stopped_at(wa.a, wa.asha, phone)
        assert no is not None and no > before


async def test_a_stop_before_the_yes_of_the_old_phone_holds_nothing(wa: Any) -> None:
    from gateway.reach import consent

    async with _live(wa):
        old, new = _two_phones(wa)
        at = datetime.now(UTC)
        await consent.stop_phone(wa.a, new, at - timedelta(hours=3))
        await consent.start_phone(wa.a, old, at - timedelta(hours=1))
        _device(wa, wa.a, DEV_A, state="banned")
        assert await consent.consented(wa.a, wa.asha, old) is True


# ── A request waits for the number (review, finding 3) ──────────────────────

def _ask_reach_on(w: Any, monkeypatch: pytest.MonkeyPatch) -> Any:
    s = get_settings()
    for name, value in (("reach_enabled", True), ("reach_orgs", w.a), ("reach_members", w.asha)):
        monkeypatch.setattr(s, name, value)
    return SimpleNamespace(organization_id=w.a, email=w.asha)


async def _open_asks(w: Any) -> list[dict[str, Any]]:
    return [requests.card(r, w.asha)
            for r in await requests.open_requests(w.a, w.asha, datetime.now(UTC))]


async def _ask_pass(w: Any) -> list[str]:
    """The message step of one pass of Reach, with the requests that are open."""
    did: list[str] = []
    now = datetime.now(UTC)
    snap = SimpleNamespace(now=now, day=None, working_day=True, quiet_day=None,
                           local_date=now.date())
    await loop._message_step(w.a, w.asha, snap, await reach_channel.reach_state(w.a, w.asha),
                             [], await _open_asks(w), did)
    return did


async def test_a_request_waits_for_the_number_and_then_goes(
        wa: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    user = _ask_reach_on(wa, monkeypatch)
    monkeypatch.setattr(loop.plan, "in_quiet_hours", lambda *_: False)
    async with _live(wa):
        phone, _ = await _link(wa)
        _device(wa, wa.a, DEV_A, state="disconnected")
        got = await reach_routes.reach_tell_me(reach_routes.TellMeBody(title="Call Ravi"), user)
        assert got["state"] == "number_waits" and "waits" in got["answer"]
        assert await _ask_pass(wa) == ["requests_held"]
        assert wa.svc.directs == [] and wa.bot.sent == [] and len(await _open_asks(wa)) == 1
        _device(wa, wa.a, DEV_A)
        assert (await reach_routes.reach_tell_me(
            reach_routes.TellMeBody(title="Call Asha"), user))["state"] == "number_sends"
        assert await _ask_pass(wa) == ["request:sent"]
        [(org, to, words)] = _texts(wa)
        assert (org, to) == (wa.a, phone) and "Call Ravi" in words and "Call Asha" in words
        assert await _open_asks(wa) == []
        # The quoted nudge can be found by the id of its send (task 7155).
        [(kept,)] = _run_admin(wa.p, "SELECT provider_message_id FROM reach_outbox WHERE "
                                     "organization_id = CAST(:o AS uuid) AND state = 'sent'", o=wa.a)
        assert kept == wa.svc.directs[0][1]["id"]


async def test_a_request_outlives_the_number_and_goes_after_a_new_link(
        wa: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    """WN-12. The member heard "it waits". Then the number is banned, and the company
    pairs a new one. The request goes after the new link, one time."""
    user = _ask_reach_on(wa, monkeypatch)
    monkeypatch.setattr(loop.plan, "in_quiet_hours", lambda *_: False)
    new_device = "15550000009:3@s.whatsapp.net"
    async with _live(wa):
        await _link(wa)
        _device(wa, wa.a, DEV_A, state="disconnected")
        got = await reach_routes.reach_tell_me(reach_routes.TellMeBody(title="Call Ravi"), user)
        assert got["state"] == "number_waits"
        for device, state in ((DEV_A, "banned"), (new_device, "connected")):
            _device(wa, wa.a, device, state=state)
            assert await _ask_pass(wa) == ["requests_held"]
            assert len(await _open_asks(wa)) == 1
        phone, _ = await _link(wa, device=new_device)
        assert await _ask_pass(wa) == ["request:sent"]
        [(org, to, words)] = _texts(wa)
        assert (org, to) == (wa.a, phone) and "Call Ravi" in words
        assert await _open_asks(wa) == [] and await _ask_pass(wa) == []


async def test_a_request_stays_open_when_the_link_changes_in_the_pass(
        wa: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    """WN-12. The loop read the phone of the company, and the ban comes before the
    send. The bot does not take over this send. The next pass decides."""
    user = _ask_reach_on(wa, monkeypatch)
    monkeypatch.setattr(loop.plan, "in_quiet_hours", lambda *_: False)
    async with _live(wa):
        _, new = _two_phones(wa)
        await reach_routes.reach_tell_me(reach_routes.TellMeBody(title="Call Ravi"), user)
        _device(wa, wa.a, DEV_A, state="banned")
        got = await _nudge(wa, new, own=True)
        assert (got.state, got.reason) == ("skipped", "link_changed")
        real = reach_channel.number_waits

        async def not_yet(*_: Any) -> bool:
            return False

        now = datetime.now(UTC)
        snap = SimpleNamespace(now=now, day=None, working_day=True, quiet_day=None,
                               local_date=now.date())
        monkeypatch.setattr(reach_channel, "number_waits", not_yet)
        did: list[str] = []
        await loop._message_step(wa.a, wa.asha, snap, (new, True), [], await _open_asks(wa), did)
        monkeypatch.setattr(reach_channel, "number_waits", real)
        assert did == ["request:skipped:link_changed"]
        assert len(await _open_asks(wa)) == 1
        assert wa.svc.directs == [] and wa.bot.sent == []


@pytest.mark.parametrize("says", ["day_limit", "not_connected", "busy"])
async def test_a_request_that_did_not_go_stays_open(
        wa: Any, monkeypatch: pytest.MonkeyPatch, says: str) -> None:
    """The number went down, or was at its limit, after the pass read it."""
    user = _ask_reach_on(wa, monkeypatch)
    monkeypatch.setattr(loop.plan, "in_quiet_hours", lambda *_: False)
    async with _live(wa):
        await _link(wa)
        await reach_routes.reach_tell_me(reach_routes.TellMeBody(title="Call Ravi"), user)
        wa.svc.direct_says = [(409, {"error": says})] * 3
        await _ask_pass(wa)
        assert len(await _open_asks(wa)) == 1 and wa.bot.sent == []


async def test_number_waits_reads_the_number_of_the_link(
        wa: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    async with _live(wa):
        assert await reach_channel.number_waits(wa.a, wa.asha) is None  # no link
        await _link(wa)
        assert await reach_channel.number_waits(wa.a, wa.asha) is False
        _device(wa, wa.a, DEV_A, on=False)
        assert await reach_channel.number_waits(wa.a, wa.asha) is True
        _device(wa, wa.a, DEV_A, state="disconnected")
        assert await reach_channel.number_waits(wa.a, wa.asha) is True
        # The device is gone: a request waits for a new link (WN-12).
        _device(wa, wa.a, "15550000009:9@s.whatsapp.net")
        assert await reach_channel.linked_phone(wa.a, wa.asha) is None
        assert await reach_channel.number_waits(wa.a, wa.asha) is True
        monkeypatch.setattr(get_settings(), "whatsapp_team_number_orgs", "", raising=False)
        assert await reach_channel.number_waits(wa.a, wa.asha) is None


# ── The rules that no test held (review, the mutations) ─────────────────────

async def test_the_last_read_before_the_send_holds_each_rule(wa: Any) -> None:
    """``team_number.send`` alone, past the checks of ``reach.whatsapp``."""
    async def send(outbox: str, *, needs_yes: bool = True) -> str:
        return await team_number.send(wa.a, wa.asha, phone, kind="nudge", body="Hi.",
                                      message_id=team_number.send_id(outbox),
                                      needs_yes=needs_yes)

    async with _live(wa):
        phone, lid = await _link(wa)
        assert await send("1") == team_number.NOT_READY  # no yes
        assert await send("2", needs_yes=False) == team_number.SENT
        await _say(wa, "START", phone=phone, lid=lid)
        assert await send("3") == team_number.SENT
        wa.svc.directs.clear()
        _run_admin(wa.p, "UPDATE whatsapp_member_links SET status = 'revoked', "
                         "is_current = false WHERE wa_id = :w", w=phone)
        assert await send("4", needs_yes=False) == team_number.NOT_READY
        assert wa.svc.directs == []


async def test_a_member_who_left_is_not_heard(wa: Any) -> None:
    async with _live(wa):
        phone, lid = await _link(wa)
        _run_admin(wa.p, "UPDATE app_user SET status = 'suspended' WHERE email = :e", e=wa.asha)
        for words in ("START", "STOP", "What is due today?"):
            got = await _say(wa, words, phone=phone, lid=lid)
            assert got.body == {"person": "none"}, words
        assert wa.svc.directs == [] and len(_rows(wa, phone)) == 2


async def test_the_window_of_meta_does_not_bind_the_number(
        wa: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    async with _live(wa):
        phone, _ = await _link(wa)
        _run_admin(wa.p, "UPDATE whatsapp_bot_messages SET received_at = now() - "
                         "interval '3 days' WHERE wa_id = :w", w=phone)
        assert await reach_channel.reach_state(wa.a, wa.asha) == (phone, True)
        # The channel is ready with the number alone, and no bot.
        monkeypatch.setattr(get_settings(), "whatsapp_assistant_enabled", False)
        assert reach_channel.channel_ready(wa.a) is True
        monkeypatch.setattr(get_settings(), "whatsapp_team_number_orgs", "", raising=False)
        assert reach_channel.channel_ready(wa.a) is False


async def test_the_door_takes_so_many_messages_a_minute(
        wa: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    from gateway.routes.team_chats import wa_door

    async with _live(wa):
        phone, lid = await _link(wa)
        monkeypatch.setattr(wa_door, "DIRECT_CAP", 0)
        got = await _say(wa, "START", phone=phone, lid=lid)
        assert got.status == 503 and len(_rows(wa, phone)) == 2


async def test_a_reply_keeps_the_id_that_it_answers(wa: Any) -> None:
    async with _live(wa):
        phone, lid = await _link(wa)
        await _say(wa, "What is that?", phone=phone, lid=lid, reply_to="3EB0ABC")
        await _say(wa, "And now?", phone=phone, lid=lid)
        got = _run_admin(wa.p, "SELECT context_wamid FROM whatsapp_bot_messages WHERE wa_id = :w "
                               "AND direction = 'in' AND state = 'replied' "
                               "ORDER BY received_at OFFSET 1", w=phone)
        assert [r[0] for r in got] == ["3EB0ABC", None]


async def test_a_message_waits_while_its_own_channel_is_off(
        wa: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    """The kill switch of the bot is off, and the sweep visits the org for the
    company number. It must not close what waits for the bot, and the other way."""
    b = wa.bot.bot_run
    async with _live(wa):
        for device, tries in ((None, 0), (DEV_A, 0), (None, b.MAX_TRIES)):
            sid = f"s-{uuid.uuid4()}"
            _run_admin(wa.p, "INSERT INTO chat_session (id, organization_id, user_id) "
                             "VALUES (:s, CAST(:o AS uuid), :e)", s=sid, o=wa.a, e=wa.asha)
            _run_admin(wa.p, "INSERT INTO whatsapp_bot_messages (organization_id, member_email, "
                             "wa_id, wamid, direction, state, chat_session_id, device_jid, "
                             "tries, updated_at) VALUES (CAST(:o AS uuid), :e, :w, :k, 'in', "
                             "'received', :s, :d, :t, now() - interval '20 minutes')",
                       o=wa.a, e=wa.asha, w=_phone(), k=f"wait-{uuid.uuid4()}",
                       s=sid, d=device, t=tries)
        monkeypatch.setattr(get_settings(), "whatsapp_assistant_enabled", False)
        assert {r.device_jid for r in await b._sweep_org(wa.a)} == {DEV_A}
        assert wa.bot.sent == []  # also no last word for the row with no try left
        monkeypatch.setattr(get_settings(), "whatsapp_assistant_enabled", True)
        monkeypatch.setattr(get_settings(), "whatsapp_team_number_orgs", "", raising=False)
        assert {r.device_jid for r in await b._sweep_org(wa.a)} == {None}
        assert len(wa.bot.sent) == 1  # the bot is on again, and says it once


async def test_a_run_at_the_number_offers_no_numbered_question(
        wa: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    from gateway.routes.crm import text_asks

    async def offer(*_: Any) -> str:
        return "Which one? Reply 1 or 2."

    monkeypatch.setattr(text_asks, "offer", offer)
    b, holder = wa.bot.bot_run, SimpleNamespace(ask={"q": 1})
    for device, asked in ((None, "Which one? Reply 1 or 2."), (DEV_A, None)):
        req = b.RunRequest("", wa.a, wa.asha, _phone(), "k", "s", device)
        assert await b._crm_follow_up(req, holder, "An answer.") == asked


async def test_a_send_reads_the_link_once(wa: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    """"Send my brief now". A phone that moves to the company between two reads
    would get the text of the bot."""
    old, new, reads = _phone(), _phone(), []

    async def linked(_org: str, _member: str) -> tuple[str, str | None]:
        reads.append(1)
        return (old, None) if len(reads) == 1 else (new, DEV_A)

    async def is_open(_org: str, wa_id: str) -> bool:
        return True

    async with _live(wa):
        monkeypatch.setattr(reach_channel, "_linked", linked)
        monkeypatch.setattr(reach_channel, "window_open", is_open)
        got = await reach_channel.deliver(wa.a, wa.asha, kind="brief", body="Your day.",
                                          outbox_id="o-9", own_act=True)
        assert got.state == "sent" and len(reads) == 1
        assert len(wa.bot.sent) == 1 and new not in str(wa.bot.sent)


async def test_a_connected_device_gets_its_switch_again(wa: Any) -> None:
    """A device that did not run could not take the mark (§7.12.8)."""
    async with _live(wa):
        for on in (True, False):
            _device(wa, wa.a, DEV_A, on=on, state="disconnected")
            wa.svc.modes.clear()
            got = await kit.send("", "/internal/team-chats/wa-event", wa.a,
                                 kit.event(DEV_A, "connected", "Acme"))
            assert got.status == 200
            await _settle(wa)
            assert wa.svc.modes == [(wa.a, on)]


async def test_a_service_that_missed_the_switch_gets_it_again(wa: Any) -> None:
    async with _live(wa):
        phone, lid = await _link(wa)
        await _say(wa, "START", phone=phone, lid=lid)
        wa.svc.modes.clear()
        for says, modes in (("not_linked", []), ("off", [(wa.a, True)])):
            wa.svc.direct_says = [(409, {"error": says})]
            got = await _nudge(wa, phone, outbox=says)
            assert (got.state, got.reason) == ("skipped", team_number.NOT_READY)
            await _settle(wa)
            assert wa.svc.modes == modes, says


async def test_the_last_push_of_the_switch_holds_the_newest_one(
        wa: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    """Off and then on at once. A slow "off" must not land after the "on"."""
    real, slow = team_number.wa_control.call, [0.5, 0.0]

    async def call(path: str, body: dict[str, Any]) -> Any:
        await asyncio.sleep(slow.pop(0))
        return await real(path, body)

    async with _live(wa):
        monkeypatch.setattr(team_number.wa_control, "call", call)
        _device(wa, wa.a, DEV_A, on=False)
        first = asyncio.create_task(team_number.push_mode(wa.a))
        await asyncio.sleep(0.2)
        _device(wa, wa.a, DEV_A, on=True)
        assert await team_number.push_mode(wa.a) and await first
        assert wa.svc.modes[-1] == (wa.a, True)


@pytest.mark.parametrize("again", [False, True])
async def test_a_stop_that_came_before_its_link_message_holds(wa: Any, again: bool) -> None:
    """The member wrote the link message, START and STOP, and STOP came first. The
    old START must give no yes, for a first link and for a new one."""
    async with _live(wa):
        phone, lid = await _link(wa) if again else (_phone(), _lid())
        at = datetime.now(UTC) - timedelta(minutes=5)
        words = _pending(wa, wa.a, wa.asha)
        await _say(wa, "STOP", phone=phone, lid=lid, at=at + timedelta(seconds=40))
        got = await _say(wa, words, phone=phone, lid=lid, kind="link", at=at)
        assert got.body == {"person": "linked"}
        await _say(wa, "START", phone=phone, lid=lid, at=at + timedelta(seconds=20))
        assert await consent.consented(wa.a, wa.asha, phone) is False
        assert (await _nudge(wa, phone)).reason == "no_consent"
        # A START of now counts.
        await _say(wa, "START", phone=phone, lid=lid, at=datetime.now(UTC) + timedelta(seconds=1))
        assert await consent.consented(wa.a, wa.asha, phone) is True


async def test_the_flag_that_goes_off_in_a_wait_stops_the_send(
        wa: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    async with _live(wa):
        phone, lid = await _link(wa)
        await _say(wa, "START", phone=phone, lid=lid)
        wa.svc.directs.clear()
        wa.svc.direct_says = [(409, {"error": "busy"})]
        real = team_number._ask

        async def ask(*a: Any) -> str:
            got = await real(*a)
            monkeypatch.setattr(get_settings(), "whatsapp_team_number_orgs", "", raising=False)
            return got

        monkeypatch.setattr(team_number, "_ask", ask)
        assert (await _nudge(wa, phone)).state == "skipped"
        assert len(wa.svc.directs) == 1
