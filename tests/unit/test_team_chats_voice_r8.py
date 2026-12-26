"""TC-8b (task 6464): a voice note of a linked WhatsApp group becomes text.

Spec: ``project-docs/specs/team_chats.md`` §7.11. Code:
``gateway/routes/team_chats/voice.py``, ``payer.py``, ``ingest.py`` and
``gateway/routes/team_chats/wa_door.py``. Migration 802.

Each request goes through the REAL gateway app and a REAL Postgres, sealed and
signed by ``_wa_door_kit.py``. The speech service and the decoder are fakes, so
no test spends money. ``test_voice_note.py`` tests the real decoder.

Mutation table (R7).

| # | Mutation | Test that fails |
|---|---|---|
| M1 | ``asked`` skips the flag | ``test_off_the_flag_no_audio_is_asked_for_and_the_door_is_shut`` |
| M2 | the claim takes a note in any state | ``test_two_at_once_pay_once`` |
| M3 | ``_DELETE_SQL`` keeps ``voice_state`` and ``_VOICE_SQL`` drops the kind | ``test_a_delete_during_the_call_keeps_the_words_out`` |
| M4 | ``_EDIT_SQL`` keeps ``voice_state`` | ``test_an_edit_during_the_call_wins`` |
| M5 | ``take`` asks the flag and the link only at the start | ``test_a_change_during_the_call_drops_the_words`` |
| M6 | ``take`` calls with no payer | ``test_a_group_with_no_payer_is_never_paid_for`` |
| M7 | the cap is not asked | ``test_the_cap_of_the_day_stops_the_call`` |
| M8 | a 402 is ``failed`` | ``test_each_answer_of_the_speech_service_has_one_state`` |
| M9 | the door has no slots | ``test_a_third_request_at_one_time_gets_a_plain_503`` |
| M10 | ``take`` skips the device | ``test_a_wrong_device_or_group_changes_nothing`` |

Run (real Postgres)::

    bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_team_chats_voice_r8.py -v -rs

Without the database each R8 test SKIPS, and a skip is not a pass.
"""

from __future__ import annotations

import base64
import uuid
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.team_chats", reason="gateway not installed")

import structlog
from acb_auth import console_resolve
from acb_common import get_settings
from acb_skills import voice_note
from gateway.jobs import daily_cap
from gateway.routes.team_chats import reads, voice, wa_door
from gateway.team_channels import chat_messages, chat_read, ingest, wa_link

from tests.unit import _r8_lists as r8_lists
from tests.unit import _wa_door_kit as kit
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

VOICE = "/internal/team-chats/voice"
TAG = uuid.uuid4().hex[:8]
WORDS = kit.SECRET_TEXT
AUDIO = b"OggS a note"


def _email(key: str) -> str:
    return f"{key}.{TAG}@wa-voice.test"


def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    assert "tests/unit/test_team_chats_voice_r8.py" in r8_lists.must_run()


def test_the_times_fit_the_wait_of_the_service() -> None:
    """§7.11 item 3: the service waits 240 seconds. The decode and the call must
    end before that, so an answer that the org paid for is not lost."""
    assert voice_note.DEADLINE_S + console_resolve._TRANSCRIBE_TIMEOUT_SECONDS <= 230


# ── The world ───────────────────────────────────────────────────────────────

@pytest.fixture(scope="module")
def world(promoted):  # noqa: F811 - a fixture
    p = promoted
    w = SimpleNamespace(p=p, a=p.org_a, b=p.org_b,
                        dsn=p.app_url.render_as_string(hide_password=False))
    for key, org in (("admin", w.a), ("asha", w.a), ("bea", w.b)):
        kit.person(p, org, _email(key))
    yield w
    for org in (w.a, w.b):
        kit.admin(p, org, "DELETE FROM app_user WHERE email LIKE :t", t=f"%.{TAG}@%")


class Speech:
    """The speech service. ``during`` runs while the call is open."""

    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []
        self.answer: tuple[int, dict[str, Any]] | Exception = (200, {"text": WORDS})
        self.during: Any = None

    async def __call__(self, audio: bytes, **kw: Any) -> tuple[int, dict[str, Any]]:
        self.calls.append({"audio": audio, **kw})
        if self.during is not None:
            await self.during()
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer


@pytest.fixture
def ns(world, monkeypatch):
    """Both orgs on each flag with a device, a fake decoder, a fake speech
    service, a wired Router and a cap that lets each note in."""
    kit.open_door(monkeypatch, world.a, world.b)
    s = get_settings()
    monkeypatch.setattr(s, "team_chats_voice_orgs", f"{world.a},{world.b}", raising=False)
    world.speech, world.used = Speech(), []
    monkeypatch.setattr(console_resolve, "transcribe_on_console", world.speech)
    monkeypatch.setattr(console_resolve, "router_is_wired", lambda: True)
    monkeypatch.setattr(voice_note, "to_wav",
                        lambda note: voice_note.Wav(b"RIFF" + note, 2.0))

    async def reserve(namespace: str, org: str, day: str, cap: int, **_kw: Any) -> bool:
        world.used.append((namespace, org, cap))
        return True

    async def used(_namespace: str, org: str, _day: str) -> int:
        return sum(1 for u in world.used if u[1] == org)

    monkeypatch.setattr(daily_cap, "reserve", reserve)
    monkeypatch.setattr(daily_cap, "used", used)
    for org, device in ((world.a, kit.DEVICE_A), (world.b, kit.DEVICE_B)):
        kit.admin(world.p, org, "INSERT INTO team_chat_wa_devices (organization_id, state, "
                                "device_jid) VALUES (CAST(:o AS uuid), 'connected', :d)", d=device)
    yield world
    for org in (world.a, world.b):
        kit.admin(world.p, org, "DELETE FROM team_chat_wa_devices "
                                "WHERE organization_id = CAST(:o AS uuid)")
        kit.admin(world.p, org, "DELETE FROM team_channels WHERE organization_id = CAST(:o AS uuid)")
        kit.admin(world.p, org, "UPDATE app_user SET status = 'active' WHERE email LIKE :t",
                  t=f"%.{TAG}@%")


async def _link(w: Any, org: str | None = None, who: str = "admin",
                readers: tuple[str, ...] = ("asha",)) -> str:
    async with kit.bound(w.dsn, org or w.a) as db:
        linked = await wa_link.link_group(
            db, _email(who), kit.GROUP, "Pune sales", [_email(r) for r in readers],
            notice_confirmed=True)
    return linked.channel_id


async def _say(w: Any, mid: str = "V1", **kw: Any) -> kit.Answer:
    """The ingest of one message, a voice note by default."""
    kw = {"kind": "voice", "body": "", **kw}
    return await kit.send(w.dsn, kit.INGEST, w.a,
                          kit.batch(kit.DEVICE_A, kit.GROUP, kit.message(mid, **kw)))


def _body(mid: str = "V1", **kw: Any) -> dict[str, Any]:
    body = {"device": kit.DEVICE_A, "group_id": kit.GROUP, "id": mid, **kw}
    if "too_long" not in body:
        body.setdefault("audio", base64.b64encode(AUDIO).decode())
    return body


async def _audio(w: Any, mid: str = "V1", *, org: str | None = None, **kw: Any) -> kit.Answer:
    return await kit.send(w.dsn, VOICE, org or w.a, _body(mid, **kw))


def _row(w: Any, mid: str = "V1") -> tuple[Any, ...]:
    return tuple(kit.admin(w.p, w.a, "SELECT kind, body, voice_state FROM team_channel_messages "
                                     "WHERE source_key = :k", k=mid)[0])


async def _shown(w: Any) -> tuple[Any, Any]:
    """The words and the state of the one message, as the page gets them."""
    async with kit.bound(w.dsn, w.a) as db:
        channel = (await chat_read.readable_channels(db, _email("asha")))[0]
        page = await chat_messages.read_page(db, channel)
    row = reads._row(page.messages[-1], {})
    return row["body"], row["voice"]


UNTRIED = ("voice", "", None)


# ── The way to the text ─────────────────────────────────────────────────────

@_DB_GATE
async def test_a_note_becomes_text_and_the_payer_is_the_linker(ns) -> None:
    await _link(ns)
    asked = await _say(ns)
    assert (asked.status, asked.body) == (200, {"stored": ["V1"], "voice": ["V1"]})
    assert _row(ns) == UNTRIED
    got = await _audio(ns)
    assert (got.status, got.signed, got.body) == (200, True, {})
    assert _row(ns) == ("voice", WORDS, "done")
    assert await _shown(ns) == (WORDS, "done")
    call = ns.speech.calls[0]
    assert call["audio"] == b"RIFF" + AUDIO
    assert (call["member"], call["member_proven"], call["agent"], call["module_slug"]) == (
        _email("admin"), True, "team_chats.voice", "chat")
    assert ns.used == [("team_chats.voice", ns.a, 100)]


@_DB_GATE
async def test_only_a_voice_note_that_nobody_tried_is_asked_for(ns) -> None:
    await _link(ns)
    assert (await _say(ns, "T1", kind="text", body="hello")).body == {"stored": ["T1"]}
    assert (await _say(ns, "M1", kind="media", media_name="a.jpg")).body == {"stored": ["M1"]}
    await _say(ns)
    # The service sends a message again when an answer was lost.
    assert (await _say(ns)).body == {"stored": ["V1"], "voice": ["V1"]}
    await _audio(ns)
    assert (await _say(ns)).body == {"stored": ["V1"]}
    # The audio of a message that is no voice note changes nothing.
    for mid in ("T1", "M1", "NONE"):
        assert (await _audio(ns, mid)).body == {}
    assert len(ns.speech.calls) == 1 and _row(ns, "T1") == ("text", "hello", None)


@_DB_GATE
async def test_a_note_with_the_id_of_another_person_is_not_asked_for(ns) -> None:
    """The client of a sender chooses the id of a message. A note of a second
    person with the id of an older one must not put words under the old name."""
    await _link(ns)
    lid, phone = "777000111222333@lid", "15551110000"
    await _say(ns, sender_id=lid, phone=phone)
    other = {"sender_id": "888000111222333@lid", "phone": "15552220000"}
    assert (await _say(ns, **other)).body == {"stored": ["V1"]}
    assert (await _say(ns, **{**other, "phone": ""})).body == {"stored": ["V1"]}
    # One person shows as a LID in one message and as a phone in the next.
    for same in ({"sender_id": lid, "phone": ""},
                 {"sender_id": f"{phone}@s.whatsapp.net", "phone": phone}):
        assert (await _say(ns, **same)).body == {"stored": ["V1"], "voice": ["V1"]}
    # One batch with both: the answer cannot say which audio it wants.
    two = await kit.send(ns.dsn, kit.INGEST, ns.a, kit.batch(
        kit.DEVICE_A, kit.GROUP,
        kit.message("V1", kind="voice", body="", sender_id=lid, phone=phone),
        kit.message("V1", kind="voice", body="", **other)))
    assert two.body == {"stored": ["V1"]}
    assert _row(ns) == UNTRIED


@_DB_GATE
async def test_a_second_try_changes_nothing_and_costs_nothing(ns) -> None:
    await _link(ns)
    await _say(ns)
    await _audio(ns)
    ns.speech.answer = (200, {"text": "other words"})
    again = await _audio(ns)
    assert (again.status, again.body) == (200, {})
    assert len(ns.speech.calls) == 1 and _row(ns) == ("voice", WORDS, "done")


@_DB_GATE
async def test_two_at_once_pay_once(ns) -> None:
    """The second request passes the first read before the claim of the first.
    Only the row lock of the claim stops it."""
    await _link(ns)
    await _say(ns)
    lost: list[bool] = []

    async def race() -> None:
        async with kit.bound(ns.dsn, ns.a) as db:
            cid = await wa_link.linked_channel(db, kit.GROUP)
            lost.append(await ingest.move_voice(
                db, cid, "trial", "V1", was=None, to="working"))

    ns.speech.during = race
    await _audio(ns)
    assert lost == [False]
    assert len(ns.speech.calls) == 1 and _row(ns) == ("voice", WORDS, "done")


@_DB_GATE
@pytest.mark.parametrize(("answer", "state"), [
    ((200, {"text": "  \n "}), "empty"), ((200, {}), "failed"), ((402, {}), "no_credits"),
    ((400, {"detail": "no binding for tier"}), "failed"), ((503, {}), "failed"),
    (console_resolve.ConsoleRouterUnavailable(kit.SECRET_TEXT), "failed"),
])
async def test_each_answer_of_the_speech_service_has_one_state(ns, answer, state) -> None:
    await _link(ns)
    await _say(ns)
    ns.speech.answer = answer
    assert (await _audio(ns)).body == {}
    assert _row(ns) == ("voice", "", state)
    assert await _shown(ns) == ("", state), "the page gets the state (TC-8d)"
    # The state is final: no later ask and no second call.
    assert (await _say(ns)).body == {"stored": ["V1"]}
    await _audio(ns)
    assert len(ns.speech.calls) == 1


@_DB_GATE
async def test_a_note_over_a_limit_and_a_bad_note_cost_nothing(ns, monkeypatch) -> None:
    await _link(ns)
    for mid in ("V1", "V2", "V3", "V4", "V5"):
        await _say(ns, mid)
    await _audio(ns, "V1", too_long=True)

    def refuse(code: str) -> Any:
        def to_wav(_note: bytes) -> Any:
            raise (voice_note.NoteRefused(code) if code else voice_note.NoteUnavailable("no_start"))
        return to_wav

    for mid, code in (("V2", "too_long"), ("V3", "bad"), ("V4", "")):
        monkeypatch.setattr(voice_note, "to_wav", refuse(code))
        assert (await _audio(ns, mid)).body == {}
    await _audio(ns, "V5", audio="not base64!")
    assert [_row(ns, m)[2] for m in ("V1", "V2", "V3", "V4", "V5")] == [
        "too_long", "too_long", "failed", None, "failed"]
    assert ns.speech.calls == []
    # A decode uses the day too: V2 to V5. The service sent no audio for V1.
    assert len(ns.used) == 4


# ── A change during the call ────────────────────────────────────────────────

@_DB_GATE
async def test_a_delete_during_the_call_keeps_the_words_out(ns) -> None:
    """§7.11 item 4. The sender deletes the note while the service reads it."""
    await _link(ns)
    await _say(ns)

    async def delete() -> None:
        got = await _say(ns, "D1", op="delete", target="V1")
        assert got.body == {"stored": ["D1"]}

    ns.speech.during = delete
    assert (await _audio(ns)).body == {}
    assert len(ns.speech.calls) == 1 and _row(ns) == ("deleted", "", None)


@_DB_GATE
async def test_an_edit_during_the_call_wins(ns) -> None:
    await _link(ns)
    await _say(ns)

    async def edit() -> None:
        await _say(ns, "E1", op="edit", target="V1", body="")

    ns.speech.during = edit
    await _audio(ns)
    assert _row(ns) == ("voice", "", None)
    # The edited note never starts again, or the org pays for it twice.
    assert (await _say(ns)).body == {"stored": ["V1"]}
    await _audio(ns)
    assert len(ns.speech.calls) == 1 and _row(ns) == ("voice", "", None)


@_DB_GATE
async def test_a_payer_who_leaves_during_the_decode_pays_nothing(ns, monkeypatch) -> None:
    await _link(ns)
    await _say(ns)

    def to_wav(note: bytes) -> Any:
        kit.admin(ns.p, ns.a, "UPDATE app_user SET status = 'suspended' WHERE email = :e",
                  e=_email("admin"))
        return voice_note.Wav(b"RIFF" + note, 2.0)

    monkeypatch.setattr(voice_note, "to_wav", to_wav)
    assert (await _audio(ns)).body == {}
    assert ns.speech.calls == [] and _row(ns) == UNTRIED


@_DB_GATE
@pytest.mark.parametrize("change", ["flag", "unlink", "device"])
async def test_a_change_during_the_call_drops_the_words(ns, monkeypatch, change) -> None:
    cid = await _link(ns)
    await _say(ns)

    async def act() -> None:
        if change == "flag":
            monkeypatch.setattr(get_settings(), "team_chats_voice_orgs", ns.b, raising=False)
        elif change == "unlink":
            kit.admin(ns.p, ns.a, "UPDATE team_chat_wa_links SET unlinked_at = now() "
                                  "WHERE channel_id = CAST(:c AS uuid)", c=cid)
        else:
            kit.admin(ns.p, ns.a, "UPDATE team_chat_wa_devices SET device_jid = :d "
                                  "WHERE organization_id = CAST(:o AS uuid)",
                      d="15550000009:1@s.whatsapp.net")

    ns.speech.during = act
    assert (await _audio(ns)).body == {}
    assert len(ns.speech.calls) == 1 and _row(ns) == ("voice", "", "failed")


# ── The doors ───────────────────────────────────────────────────────────────

@_DB_GATE
@pytest.mark.parametrize("setting", [
    "team_chats_voice_orgs", "team_chats_connect_orgs", "team_chats_orgs"])
async def test_off_the_flag_no_audio_is_asked_for_and_the_door_is_shut(
        ns, monkeypatch, setting) -> None:
    await _link(ns)
    await _say(ns)
    monkeypatch.setattr(get_settings(), setting, ns.b, raising=False)
    got = await _audio(ns)
    assert (got.status, got.signed, got.body) == (404, True, {})
    if setting == "team_chats_voice_orgs":
        assert (await _say(ns, "V2")).body == {"stored": ["V2"]}
    assert ns.speech.calls == [] and _row(ns) == UNTRIED


@_DB_GATE
async def test_with_no_speech_service_no_audio_is_asked_for(ns, monkeypatch) -> None:
    await _link(ns)
    monkeypatch.setattr(console_resolve, "router_is_wired", lambda: False)
    assert (await _say(ns)).body == {"stored": ["V1"]}
    await _audio(ns)
    assert ns.speech.calls == [] and _row(ns) == UNTRIED


@_DB_GATE
@pytest.mark.parametrize("gone", ["admin", "asha"])
async def test_a_group_with_no_payer_is_never_paid_for(ns, gone) -> None:
    """The linker left, or the last reader left: nobody pays (D-TCH-14)."""
    await _link(ns)
    await _say(ns)
    kit.admin(ns.p, ns.a, "UPDATE app_user SET status = 'suspended' WHERE email = :e",
              e=_email(gone))
    assert (await _audio(ns)).body == {}
    await _audio(ns, too_long=True)
    assert _row(ns) == UNTRIED, "a group with no payer gets no state"
    assert (await _say(ns, "V2")).body == {"stored": ["V2"]}
    assert ns.speech.calls == [] and _row(ns) == UNTRIED


@_DB_GATE
@pytest.mark.parametrize("fault", [False, True])
async def test_the_cap_of_the_day_stops_the_call(ns, monkeypatch, fault) -> None:
    async def reserve(*_a: Any, **_kw: Any) -> bool:
        if fault:
            raise ConnectionError("redis down")
        return False

    await _link(ns)
    await _say(ns)
    decoded: list[bytes] = []
    monkeypatch.setattr(voice_note, "to_wav", decoded.append)
    monkeypatch.setattr(daily_cap, "reserve", reserve)
    assert (await _audio(ns)).body == {}
    assert decoded == [], "a note over the cap takes no place of the decoder"
    assert ns.speech.calls == [] and _row(ns) == UNTRIED


@_DB_GATE
@pytest.mark.parametrize("fault", [False, True])
async def test_at_the_cap_no_audio_is_asked_for(ns, monkeypatch, fault) -> None:
    async def used(*_a: Any) -> int:
        if fault:
            raise ConnectionError("redis down")
        return voice.NOTES_A_DAY

    await _link(ns)
    monkeypatch.setattr(daily_cap, "used", used)
    assert (await _say(ns)).body == {"stored": ["V1"]}


@_DB_GATE
async def test_a_wrong_device_or_group_changes_nothing(ns) -> None:
    await _link(ns)
    await _say(ns)
    await _audio(ns, device="15550000009:1@s.whatsapp.net")
    await _audio(ns, group_id=kit.GROUP_2)
    # Org B is on each flag, and it names the note of org A.
    await _audio(ns, org=ns.b)
    await _audio(ns, org=ns.b, device=kit.DEVICE_B)
    assert ns.speech.calls == [] and _row(ns) == UNTRIED


@_DB_GATE
async def test_the_wire_of_the_voice_path(ns, monkeypatch) -> None:
    await _link(ns)
    await _say(ns)
    out = await kit.send(ns.dsn, VOICE, ns.a, _body(), peer="203.0.113.9")
    assert (out.status, out.has_header) == (404, False)
    bad = await kit.send(ns.dsn, VOICE, ns.a, _body(), signature="sha256=" + "0" * 64)
    assert (bad.status, bad.has_header) == (401, False)
    both = await kit.send(ns.dsn, VOICE, ns.a, {**_body(), "too_long": True})
    assert (both.status, both.has_header) == (422, False)
    # A real note of 2 MB passes the cap of the messages, which is 1 MiB.
    big = base64.b64encode(b"O" * 2_000_000).decode()
    assert (await _audio(ns, audio=big)).status == 200
    assert _row(ns)[2] == "done"
    monkeypatch.setattr(wa_door, "MAX_VOICE", 1000)
    assert (await kit.send(ns.dsn, VOICE, ns.a, _body(audio=big))).status == 413
    assert len(ns.speech.calls) == 1


@_DB_GATE
async def test_a_third_request_at_one_time_gets_a_plain_503(ns, monkeypatch) -> None:
    await _link(ns)
    await _say(ns)
    monkeypatch.setattr(wa_door, "_voice_busy", wa_door.VOICE_SLOTS)
    got = await _audio(ns)
    assert (got.status, got.has_header) == (503, False)
    monkeypatch.setattr(wa_door, "_voice_busy", 0)
    assert (await _audio(ns)).status == 200
    assert wa_door._voice_busy == 0 and _row(ns)[2] == "done"


@_DB_GATE
async def test_a_database_fault_is_a_signed_503(ns, monkeypatch) -> None:
    async def fault(*_a: Any, **_kw: Any) -> Any:
        raise RuntimeError(kit.SECRET_TEXT)

    await _link(ns)
    await _say(ns)
    monkeypatch.setattr(voice.ingest, "voice_wanted", fault)
    got = await _audio(ns)
    assert (got.status, got.signed, got.body) == (503, True, {})
    assert ns.speech.calls == []


@_DB_GATE
async def test_no_log_line_holds_a_word_or_a_group(ns, monkeypatch, caplog) -> None:
    await _link(ns)
    monkeypatch.setattr(voice, "_log", structlog.get_logger(f"voice-{TAG}"))
    with kit.captured(monkeypatch, caplog) as shown:
        for mid, answer in (("V1", (200, {"text": WORDS})), ("V2", (503, {"detail": WORDS})),
                            ("V3", RuntimeError(WORDS))):
            ns.speech.answer = answer
            await _say(ns, mid, name=kit.SECRET_NAME)
            await _audio(ns, mid)
        said = shown()
    assert "voice_done" in said and "voice_failed" in said, "non-vacuity"
    assert kit.leaks(said, "V1", base64.b64encode(AUDIO).decode()) == []
