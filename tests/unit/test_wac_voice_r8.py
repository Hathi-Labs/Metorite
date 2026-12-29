"""FILES-5b (WAC-5, task 6804): a voice note to Mira, on a real Postgres (R8).

Spec: ``project-docs/specs/whatsapp_assistant_channel.md`` §20.3. The number in a
test name is the number of the "Done when" point. The rows, the RLS and the route
are real. The Cloud API, the speech door of the Console, Redis and the model are
fakes. Point 1 and point 6 run the real decoder.

``test_wac_voice.py`` has the parts that need no database.
"""
from __future__ import annotations

import asyncio
import json
import os
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("soundfile")

import httpx
import structlog
from acb_auth import console_resolve
from acb_common import tenant_redis
from acb_common.db import current_tenant
from acb_llm.routed import OUT_OF_CREDITS
from acb_skills import voice_note
from acb_skills.paste_frame import upload_note
from gateway import voice_words
from gateway.routes import chat, chat_transcribe
from gateway.routes.whatsapp_channel import acts, files, inbound, voice
from sqlalchemy import text

from tests.unit import _r8_lists as r8_lists
from tests.unit._wac_store import stored_uploads
from tests.unit.test_chat_transcribe import FakeRedis
from tests.unit.test_chat_write_under_rls import _user

# Fixtures by name: the imports are load-bearing.
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_orchestrator_upload import clone  # noqa: F401
from tests.unit.test_voice_note import _note
from tests.unit.test_wac_bot_run_r8 import (  # noqa: F401
    _admin_rows,
    _age,
    _change,
    _email,
    _http_status,
    _in_scope,
    _phone,
    _seed_link,
    _seed_member,
    bot,
    granted,
)
from tests.unit.test_wac_files_r8 import (  # noqa: F401
    _ANSWER,
    _FAILED,
    _JPEG,
    _TABLE,
    _acts,
    _delete,
    _file,
    _pending_act,
    _rows,
    _send,
    _sha,
    _sid,
    _turn,
    fb,
)

pytestmark = [_DB_GATE, pytest.mark.skipif(
    not os.environ.get("TENANT_LADDER_DATABASE_URL", "").strip(),
    reason="TENANT_LADDER_DATABASE_URL unset. R8 needs a real Postgres. A skip is not a pass.")]

_WORDS = "Move the review to Friday"
_HEARD = f'Heard: "{_WORDS}"\n\n{_ANSWER}'
_VOICE = {"name": "voice", "value": {}}


def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    assert "tests/unit/test_wac_voice_r8.py" in r8_lists.must_run()


class _Bytes(bytes):
    """Audio that says when nothing holds it any more."""

    gone: list[str]
    name: str

    def __del__(self) -> None:
        self.gone.append(self.name)


class _Speech:
    """The speech door of the Console: each call, and the answers in turn."""

    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []
        self.answers: list[Any] = []
        self.during: Any = None

    async def __call__(self, wav: bytes, **kw: Any) -> tuple[int, dict[str, Any]]:
        self.calls.append({**kw, "size": len(wav), "head": bytes(wav[:4]), "org": current_tenant()})
        if self.during is not None:
            await self.during()
        answer = self.answers.pop(0) if self.answers else _WORDS
        if isinstance(answer, BaseException):
            raise answer
        return answer if isinstance(answer, tuple) else (200, {"text": answer})


@pytest.fixture()
def vb(fb):  # noqa: F811
    """``fb`` with a speech door and a counter. The decoder is a stand-in, so a
    test that needs the real one puts it back (``vb.decode``)."""
    speech, counter, asked, sent, turns = _Speech(), FakeRedis(), [], [], []
    real = voice_note.to_wav

    async def _prefs(_db: Any, org: str, member: str, app: str) -> dict[str, str]:
        asked.append((org, member, app))
        return {"voice_language": "hi-IN"}

    def _run_agent() -> Any:
        async def _go(*a: Any, **kw: Any) -> Any:
            from acb_common.assistant_profile import member_sent
            from orchestrator import executor

            sent.append(member_sent())
            # The REAL reader of the executor, with the payload of this run.
            turns.append(executor._member_turns_for_run({}, a[1]))
            return await fb.model(*a, **kw)
        return _go

    fb.patch.setattr(console_resolve, "transcribe_on_console", speech)
    fb.patch.setattr(console_resolve, "router_is_wired", lambda: True)
    fb.patch.setattr(tenant_redis, "get_tenant_redis", lambda **_: counter)
    fb.patch.setattr("acb_common.assistant_profile.member_app_prefs", _prefs)
    fb.patch.setattr(voice_note, "to_wav", lambda note: voice_note.Wav(b"RIFF" + bytes(note), 3.0))
    fb.patch.setattr(voice, "_TWO_NOTES", asyncio.Semaphore(2))
    fb.patch.setattr(fb.bot.bot_run, "_executor", _run_agent)
    fb.speech, fb.counter, fb.asked, fb.said = speech, counter, asked, sent
    fb.turns = turns
    fb.decode = lambda: fb.patch.setattr(voice_note, "to_wav", real)
    return fb


def _voice(vb, data: bytes = b"OggS note", *, phone: str | None = None, sha: str | None = None,
           wamid: str | None = None, forwarded: bool = False, **meta: Any) -> dict[str, Any]:
    change = _file(phone or vb.phone, vb.meta.add(data, **meta), kind="audio",
                   mime="audio/ogg; codecs=opus", sha=sha, wamid=wamid, forwarded=forwarded)
    change["value"]["messages"][0]["audio"]["voice"] = True
    return change


def _peer(vb, org: str) -> tuple[str, str]:
    email, phone = _email("peer"), _phone()
    _seed_member(vb.p.admin_engine, org=org, email=email)
    _seed_link(vb.p.admin_engine, org=org, email=email, phone=phone)
    return email, phone


def _events(vb, sid: str | None = None) -> list[Any]:
    return [r[0] for r in _admin_rows(
        vb.bot, "SELECT custom_events FROM chat_message WHERE session_id = :s "
        "AND role = 'user' ORDER BY timestamp_ms, id", s=sid or _sid(vb))]


async def _sweep(vb) -> None:
    """The next try of the newest row, as the sweep makes it."""
    _age(vb.bot, str(_rows(vb)[-1].id), updated="10 minutes")
    await _in_scope(vb.bot, vb.bot.bot_run.sweep_once)


# ── 1 and 2: the words are the message ──────────────────────────────────────


async def test_1_a_note_runs_with_its_words_and_the_answer_starts_with_heard(vb) -> None:
    vb.decode()
    note = _note(2.0)
    await _send(vb, _voice(vb, note, sha=_sha(note)))
    (call,) = vb.model.calls
    assert call["payload"]["message"] == _WORDS and call["organization_id"] == vb.p.org_a
    assert voice.VOICE_RULE in call["payload"]["system_context"]
    # The real decoder made the WAV: 2 s of 16 kHz mono in 16 bits.
    (paid,) = vb.speech.calls
    assert paid["head"] == b"RIFF" and 60_000 < paid["size"] < 70_000
    assert vb.meta.sent == [_HEARD]
    (row,) = _rows(vb)
    assert (row.state, row.error_code) == ("replied", None)
    assert row.media == {"kind": "voice", "mime": "audio/ogg", "heard": "done"}
    # The member's own note marks no chat.
    assert call["marked"] is False


async def test_2_the_turn_holds_the_words_and_the_next_text_sees_them(vb) -> None:
    await _send(vb, _voice(vb))
    assert _turn(vb) == [_WORDS] and _events(vb) == [[_VOICE]]
    # The answer in the thread has no "Heard:", because the turn above it has the words.
    assert _turn(vb, "assistant") == [_ANSWER]
    await _send(vb, _change(vb.phone, "And the room?"))
    call = vb.model.calls[-1]
    assert [m["content"] for m in call["payload"]["messages"]] == [_WORDS, _ANSWER]
    assert voice.VOICE_RULE not in call["payload"]["system_context"]
    assert vb.meta.sent[-1] == _ANSWER


# ── 3: speech confirms nothing ──────────────────────────────────────────────


@pytest.mark.parametrize("words", ["Confirm", "Cancel", "YES {code}", "2", "today"])
@pytest.mark.parametrize("by_code", [False, True])
async def test_3_spoken_words_settle_nothing_and_open_no_view(
    vb, words: str, by_code: bool,
) -> None:
    ran: list[Any] = []

    async def _no_tool(*a: Any, **_kw: Any) -> str:
        ran.append(a)
        return "done"

    code = await _pending_act(vb, by_code=by_code)
    vb.patch.setattr(acts, "act_function", lambda _name: _no_tool)
    said = words.format(code=code or "7K3Q")
    vb.speech.answers = [said]
    await _send(vb, _voice(vb))
    assert ran == [] and _acts(vb) == [("void", "other")]
    assert vb.model.message == said and vb.meta.sent == [f'Heard: "{said}"\n\n{_ANSWER}']
    # A later typed word finds no act.
    await _send(vb, _change(vb.phone, "Confirm"))
    assert ran == [] and _acts(vb) == [("void", "other")]


async def test_3_a_retry_that_holds_the_words_settles_nothing_either(vb) -> None:
    """The turn holds "Confirm" after the first try, so only ``typed=False`` stops
    the settle of the second one."""
    from gateway.routes.crm import text_asks

    seen: list[Any] = []
    real = acts.settle

    async def _settle(req: Any, message: str, **kw: Any) -> Any:
        seen.append((message, kw.get("typed")))
        return await real(req, message, **kw)

    async def _pick(*_a: Any) -> str:
        seen.append("crm")
        return "picked"

    vb.patch.setattr(acts, "settle", _settle)
    vb.patch.setattr(text_asks, "settle", _pick)
    vb.speech.answers = ["Confirm"]
    run, model = vb.bot.bot_run, vb.bot.bot_run._model_answer

    async def _crash(*_a: Any, **_kw: Any) -> Any:
        raise RuntimeError("crash")

    vb.patch.setattr(run, "_model_answer", _crash)
    await _send(vb, _voice(vb))
    vb.patch.setattr(run, "_model_answer", model)
    await _sweep(vb)
    assert seen == [("Voice note", False), ("Confirm", False)]
    assert vb.meta.sent == [f'Heard: "Confirm"\n\n{_ANSWER}'] and len(vb.speech.calls) == 1


async def test_3_words_with_a_link_code_count_as_no_words(vb) -> None:
    vb.speech.answers = ["Link me: ABCD-EFGH-JK"]
    await _send(vb, _voice(vb))
    assert vb.meta.sent == [voice.REPLY_NO_WORDS] and vb.model.calls == []
    assert "ABCD" not in "".join(_turn(vb) + _turn(vb, "assistant"))


# ── 4: one paid call and one answer ─────────────────────────────────────────


async def test_4_a_redelivery_pays_once_and_answers_once(vb) -> None:
    change = _voice(vb, wamid="wamid.again")
    await _send(vb, change, change)
    await _send(vb, change)
    assert len(vb.speech.calls) == 1 and vb.meta.sent == [_HEARD] and len(_rows(vb)) == 1


async def test_4_a_send_that_failed_goes_again_with_heard(vb) -> None:
    send, faults = vb.meta.send_text, [httpx.ConnectError("down")]

    async def _flaky(to: str, body: str, **kw: Any) -> str:
        if faults:
            raise faults.pop()
        return await send(to, body, **kw)

    vb.meta.send_text = _flaky
    await _send(vb, _voice(vb))
    assert vb.meta.sent == [] and _rows(vb)[0].state == "received"
    await _sweep(vb)
    assert vb.meta.sent == [_HEARD]
    assert len(vb.speech.calls) == 1 and len(vb.model.calls) == 1


async def test_4_an_outage_of_the_model_holds_the_note_and_pays_once(vb) -> None:
    run = vb.bot.bot_run
    vb.patch.setattr(run, "_OUTAGE", {"failed": 0.0, "answered": 0.0})

    async def _healthy() -> bool:
        return True

    class _Down:
        async def __call__(self, *_a: Any, **_kw: Any) -> Any:
            raise _http_status(503)

    vb.patch.setattr(run, "_router_healthy", _healthy)
    up = run._executor
    vb.patch.setattr(run, "_executor", lambda: _Down())
    await _send(vb, _voice(vb))
    assert vb.meta.sent == [run.REPLY_UPDATING] and _rows(vb)[0].media["heard"] == "done"
    run._OUTAGE["failed"] = 1.0
    vb.patch.setattr(run, "_executor", up)
    await _sweep(vb)
    assert vb.meta.sent[1:] == [_HEARD] and len(vb.speech.calls) == 1
    assert len(vb.meta.resolved) == 1 and vb.model.message == _WORDS


async def test_4_a_crash_after_the_words_pays_once(vb) -> None:
    run, real = vb.bot.bot_run, vb.bot.bot_run._model_answer

    async def _crash(*_a: Any, **_kw: Any) -> Any:
        raise asyncio.CancelledError

    vb.patch.setattr(run, "_model_answer", _crash)
    await _send(vb, _voice(vb))
    assert _rows(vb)[0].state == "running" and _turn(vb) == [_WORDS]
    vb.patch.setattr(run, "_model_answer", real)
    await _sweep(vb)
    assert vb.meta.sent == [_HEARD] and len(vb.speech.calls) == 1 and len(vb.meta.resolved) == 1


async def test_4_a_crash_after_the_answer_on_the_last_try_sends_it_with_heard(vb) -> None:
    """The sweep closes the row, and the stored answer goes out one time."""
    run, real = vb.bot.bot_run, vb.bot.bot_run._deliver

    async def _crash(*_a: Any, **_kw: Any) -> None:
        raise asyncio.CancelledError

    vb.patch.setattr(run, "_deliver", _crash)
    await _send(vb, _voice(vb))
    vb.patch.setattr(run, "_deliver", real)
    _age(vb.bot, str(_rows(vb)[0].id), updated="10 minutes", tries=run.MAX_TRIES)
    await _in_scope(vb.bot, run.sweep_once)
    assert vb.meta.sent == [_HEARD] and len(vb.speech.calls) == 1


# ── 5: after the claim, nothing pays again ──────────────────────────────────


async def test_5_a_crash_during_the_call_gives_not_read_and_no_second_call(vb) -> None:
    async def _restart() -> None:
        raise asyncio.CancelledError

    vb.speech.during = _restart
    await _send(vb, _voice(vb))
    (row,) = _rows(vb)
    assert row.state == "running"
    assert row.media == {"kind": "voice", "mime": "audio/ogg", "heard": "working"}
    vb.speech.during = None
    await _sweep(vb)
    assert vb.meta.sent == [voice.REPLY_NOT_READ] and len(vb.speech.calls) == 1
    assert (_rows(vb)[0].state, _rows(vb)[0].error_code) == ("failed", "voice_failed")
    assert vb.model.calls == [] and _turn(vb) == ["Voice note"]


async def test_5_a_crash_on_the_last_try_gives_not_read_from_the_sweep(vb) -> None:
    async def _restart() -> None:
        raise asyncio.CancelledError

    vb.speech.during = _restart
    await _send(vb, _voice(vb))
    _age(vb.bot, str(_rows(vb)[0].id), updated="10 minutes", tries=vb.bot.bot_run.MAX_TRIES)
    await _in_scope(vb.bot, vb.bot.bot_run.sweep_once)
    assert vb.meta.sent == [voice.REPLY_NOT_READ] and len(vb.speech.calls) == 1


@pytest.mark.parametrize("faults", [1, 2])
async def test_5_a_fault_of_the_write_gets_one_more_try(vb, faults: int) -> None:
    real, left = chat.write_spoken_words, [None] * faults

    async def _flaky(*a: Any, **kw: Any) -> Any:
        if left:
            left.pop()
            raise RuntimeError("the database went away")
        return await real(*a, **kw)

    vb.patch.setattr(chat, "write_spoken_words", _flaky)
    await _send(vb, _voice(vb))
    assert vb.meta.sent == [_HEARD if faults == 1 else voice.REPLY_NOT_READ]
    assert len(vb.speech.calls) == 1
    # The words and "done" are one transaction, so a fault leaves neither.
    assert _turn(vb) == [_WORDS if faults == 1 else "Voice note"]
    assert _rows(vb)[0].media["heard"] == ("done" if faults == 1 else "working")


async def test_5_a_second_claim_of_one_note_finds_nothing(vb) -> None:
    async def _twice() -> None:
        (row,) = _rows(vb)
        req = vb.bot.bot_run.RunRequest(str(row.id), vb.p.org_a, vb.email, vb.phone, row.wamid,
                                        str(row.chat_session_id), has_media=True)
        assert await voice._claim(req) is False

    vb.speech.during = _twice
    await _send(vb, _voice(vb))
    assert vb.meta.sent == [_HEARD]


# ── 6: a note that gives no audio ───────────────────────────────────────────


@pytest.mark.parametrize(("case", "line", "end"), [
    ("meta_says_large", voice.REPLY_TOO_LONG, "replied"),
    ("stream_is_large", voice.REPLY_TOO_LONG, "replied"),
    ("eleven_minutes", voice.REPLY_TOO_LONG, "replied"),
    ("wrong_hash", voice.REPLY_NOT_FETCHED, "failed"),
    ("no_answer", voice.REPLY_NOT_FETCHED, "failed"),
    ("bad_file", voice.REPLY_NOT_READ, "failed"),
])
async def test_6_each_bad_note_gives_its_line_and_no_paid_call(
    vb, case: str, line: str, end: str,
) -> None:
    vb.decode()
    if case == "meta_says_large":
        change = _voice(vb, size=voice_note.MAX_BYTES + 1)
    elif case == "stream_is_large":
        vb.patch.setattr(voice_note, "MAX_BYTES", 1000)
        change = _voice(vb, b"x" * 1001, size=10)
    elif case == "eleven_minutes":
        change = _voice(vb, _note(601.0, rate=16_000))
    elif case == "wrong_hash":
        change = _voice(vb, sha=_sha(b"another note"))
    elif case == "no_answer":
        change = _voice(vb)
        vb.meta.files.clear()
    else:
        change = _voice(vb, b"no Ogg file at all")
    await _send(vb, change)
    assert vb.meta.sent == [line] and vb.speech.calls == [] and vb.model.calls == []
    (row,) = _rows(vb)
    assert row.state == end and row.media == {"kind": "voice", "mime": "audio/ogg"}
    if case == "meta_says_large":
        assert vb.meta.fetched == []
    if case == "stream_is_large":
        assert vb.meta.caps == [1000]


async def test_6_a_decoder_that_does_not_start_keeps_the_note_for_the_next_try(vb) -> None:
    good = voice_note.to_wav

    def _none(_note: bytes) -> Any:
        raise voice_note.NoteUnavailable("no child")

    vb.patch.setattr(voice_note, "to_wav", _none)
    await _send(vb, _voice(vb))
    (row,) = _rows(vb)
    assert row.state == "received" and row.media["id"] and vb.meta.sent == []
    vb.patch.setattr(voice_note, "to_wav", good)
    await _sweep(vb)
    assert vb.meta.sent == [_HEARD] and len(vb.speech.calls) == 1


# ── 7: the answers of the speech door ───────────────────────────────────────


@pytest.mark.parametrize(("answer", "line", "code"), [
    ((402, {"detail": "no credits"}), OUT_OF_CREDITS, "credits"),
    ((503, {"detail": "no provider credential for tier-stt"}), voice.REPLY_NO_SPEECH, "no_speech"),
    ((500, {"detail": "boom"}), voice.REPLY_NOT_READ, "voice_failed"),
    ((200, {"text": None}), voice.REPLY_NOT_READ, "voice_failed"),
    (httpx.ReadTimeout("late"), voice.REPLY_NOT_READ, "voice_failed"),
    ("  \n ", voice.REPLY_NO_WORDS, None),
], ids=["402", "no-model", "500", "no-text", "time-out", "no-words"])
async def test_7_each_answer_with_no_words_gives_its_line(vb, answer, line, code) -> None:
    vb.speech.answers = [answer]
    await _send(vb, _voice(vb))
    assert vb.meta.sent == [line] and vb.model.calls == [] and len(vb.speech.calls) == 1
    assert _rows(vb)[0].error_code == code and _turn(vb) == ["Voice note"]


async def test_7_a_call_with_no_end_stops_at_its_limit(vb) -> None:
    vb.patch.setattr(voice, "CALL_LIMIT_S", 0.05)
    vb.speech.during = lambda: asyncio.sleep(5)
    await _send(vb, _voice(vb))
    assert vb.meta.sent == [voice.REPLY_NOT_READ] and len(vb.speech.calls) == 1


async def test_7_a_box_with_no_speech_service_fetches_nothing(vb) -> None:
    vb.patch.setattr(console_resolve, "router_is_wired", lambda: False)
    await _send(vb, _voice(vb))
    assert vb.meta.sent == [voice.REPLY_NO_SPEECH] and vb.meta.resolved == []


# ── 8: the cap ──────────────────────────────────────────────────────────────


async def test_8_note_31_gives_the_cap_line_once_a_minute_with_no_fetch(vb) -> None:
    await _send(vb, _voice(vb))
    (key,) = vb.counter.counts
    assert key.count("whatsapp_notes") == 1 and ":clips:" not in key
    vb.counter.counts[key] = 29
    await _send(vb, _voice(vb))
    assert vb.meta.sent == [_HEARD] * 2 and len(vb.meta.resolved) == 2
    await _send(vb, _voice(vb), _voice(vb))
    assert vb.meta.sent[2:] == [voice.REPLY_CAP]
    assert len(vb.meta.resolved) == 2 and len(vb.speech.calls) == 2
    assert {(r.state, r.error_code) for r in _rows(vb)[2:]} == {
        ("replied", None), ("replied", "media_quiet")}

    # Another member and another org count apart, and each count has its org.
    _mail, other = _peer(vb, vb.p.org_a)
    _mail, abroad = _peer(vb, vb.p.org_b)
    await _send(vb, _voice(vb, phone=other), _voice(vb, phone=abroad))
    assert vb.meta.sent[3:] == [_HEARD] * 2 and len(vb.counter.counts) == 3
    assert sum(vb.p.org_a in k for k in vb.counter.counts) == 2


async def test_8_with_redis_away_no_call_goes_out_and_the_row_waits(vb) -> None:
    vb.counter.down = True
    await _send(vb, _voice(vb))
    (row,) = _rows(vb)
    assert (row.state, row.tries) == ("received", 1) and row.media["id"]
    assert vb.meta.resolved == [] and vb.speech.calls == [] and vb.meta.sent == []
    vb.counter.down = False
    await _sweep(vb)
    assert vb.meta.sent == [_HEARD]


# ── 9: who pays ─────────────────────────────────────────────────────────────


async def test_9_the_call_names_the_member_and_the_org_of_the_link(vb) -> None:
    from acb_llm.routed import run_attribution

    who: list[Any] = []

    async def _look() -> None:
        who.append(run_attribution(module_slug="chat"))

    vb.speech.during = _look
    mail, phone = _peer(vb, vb.p.org_b)
    await _send(vb, _voice(vb), _voice(vb, phone=phone))
    paid = [(c["member"], c["org"], c["member_proven"], c["agent"], c["module_slug"], c["language"])
            for c in vb.speech.calls]
    assert paid == [(vb.email, vb.p.org_a, True, "whatsapp.voice", "chat", "hi-IN"),
                    (mail, vb.p.org_b, True, "whatsapp.voice", "chat", "hi-IN")]
    assert vb.asked == [(vb.p.org_a, vb.email, "chat"), (vb.p.org_b, mail, "chat")]
    assert [w["member"] for w in who] == [vb.email, mail]


# ── 10: the flag, and the other sounds ──────────────────────────────────────


async def test_10_with_the_flag_off_the_old_line_stays(vb) -> None:
    vb.patch.setattr(vb.s, "whatsapp_bot_files_orgs", vb.p.org_b, raising=False)
    await _send(vb, _voice(vb))
    assert vb.meta.sent == [inbound.REPLY_UNREAD] and _rows(vb) == []
    assert vb.meta.resolved == [] and vb.speech.calls == []


async def test_10_a_flag_that_goes_off_after_the_200_fetches_nothing(vb) -> None:
    async def _recorded() -> Any:
        links = await inbound._active_links_for_phone(vb.phone)
        return await vb.bot.bot_run.record_inbound(
            links, vb.phone, "wamid.off", voice.TURN_TEXT,
            media={"id": "1", "kind": "voice", "mime": "audio/ogg"})

    req = await _in_scope(vb.bot, _recorded)
    vb.patch.setattr(vb.s, "whatsapp_bot_files_orgs", "", raising=False)
    await _in_scope(vb.bot, lambda: vb.bot.bot_run.run_message(req))
    assert vb.meta.sent == [inbound.REPLY_UNREAD]
    assert vb.meta.resolved == [] and vb.speech.calls == [] and vb.model.calls == []


@pytest.mark.parametrize("kind", ["audio", "video"])
async def test_10_an_audio_file_and_a_video_get_their_line_once_a_minute(vb, kind) -> None:
    await _send(vb, *(_file(vb.phone, "123456", kind=kind, mime=f"{kind}/mp4") for _ in "ab"))
    assert vb.meta.sent == [inbound.REPLY_NO_PLAYER] and _rows(vb) == []
    assert vb.meta.resolved == [] and vb.speech.calls == []


# ── 11: the wall between tenants ────────────────────────────────────────────


async def test_11_another_org_reads_neither_the_row_nor_the_words(vb, app_engine) -> None:  # noqa: F811
    await _send(vb, _voice(vb))
    for org, count in ((vb.p.org_b, 0), (vb.p.org_a, 1)):
        with app_engine.connect() as c, c.begin():
            c.execute(text("SELECT set_config('app.tenant_id', :t, true)"), {"t": org})
            assert c.execute(text(f"SELECT count(*) FROM {_TABLE} WHERE wa_id = :w "
                                  "AND media ->> 'kind' = 'voice'"),
                             {"w": vb.phone}).scalar() == count
            assert c.execute(text("SELECT count(*) FROM chat_message WHERE content = :c "
                                  "AND session_id = :s"),
                             {"c": _WORDS, "s": _sid(vb)}).scalar() == count


async def test_11_the_writes_of_a_note_reach_no_row_of_another_org(vb) -> None:
    """The claim and the words, with the tenant of org B on the ids of org A."""
    from acb_common.db import bind_tenant, release_tenant
    from gateway.db import tenant_session

    seen: list[Any] = []
    run = vb.bot.bot_run

    async def _abroad() -> None:
        (row,) = _rows(vb)
        req = run.RunRequest(str(row.id), vb.p.org_b, vb.email, vb.phone, row.wamid,
                             str(row.chat_session_id), has_media=True)
        token = bind_tenant(vb.p.org_b)
        try:
            seen.append(await voice._claim(req))
            async with tenant_session() as db:
                seen.append(await chat.write_spoken_words(
                    db, req.chat_session_id, run.turn_id(row.wamid), "stolen", member=vb.email))
            seen.append(await voice.standing(req))
        finally:
            release_tenant(token)

    vb.meta.during = _abroad
    await _send(vb, _voice(vb))
    assert seen == [False, None, (None, "")] and _turn(vb) == [_WORDS]


# ── 12: an open tab ─────────────────────────────────────────────────────────


@pytest.mark.parametrize("sent", [[], [{"name": "edited", "value": {}}], [_VOICE]])
async def test_12_an_open_tab_that_saves_voice_note_changes_nothing(vb, sent) -> None:
    await _send(vb, _voice(vb, forwarded=True))
    turn = vb.bot.bot_run.turn_id(_rows(vb)[0].wamid)
    old = chat.MessageRecord(id=turn, role="user", content="Voice note", timestamp=1790000000000,
                             custom_events=sent)
    for _ in range(2):
        await _in_scope(vb.bot, lambda: chat.save_messages(
            _sid(vb), [old], _user(vb.email, vb.p.org_a)))
        assert _turn(vb) == [_WORDS]
        (events,) = _events(vb)
        assert _VOICE in events and {"name": "forwarded", "value": {}} in events
        assert [e["name"] for e in events].count("voice") == 1


async def test_12_a_typed_turn_still_takes_the_text_of_its_save(vb) -> None:
    await _send(vb, _change(vb.phone, "Hello"))
    turn = vb.bot.bot_run.turn_id(_rows(vb)[0].wamid)
    new = chat.MessageRecord(id=turn, role="user", content="Hi", timestamp=1790000000000)
    await _in_scope(vb.bot, lambda: chat.save_messages(
        _sid(vb), [new], _user(vb.email, vb.p.org_a)))
    assert _turn(vb) == ["Hi"] and _VOICE not in (_events(vb)[0] or [])


# ── 13: a forward ───────────────────────────────────────────────────────────


@pytest.mark.parametrize("guard", [True, False])
async def test_13_a_forwarded_note_marks_the_chat_before_it_pays(vb, guard: bool) -> None:
    vb.patch.setattr(vb.s, "whatsapp_forward_guard_orgs", vb.p.org_a if guard else "",
                     raising=False)
    marked: list[bool] = []

    async def _look() -> None:
        marked.append(bool(vb.redis.keys))

    vb.speech.during = _look
    await _send(vb, _voice(vb, forwarded=True))
    (call,) = vb.model.calls
    assert marked == [True] and _sid(vb) in next(iter(vb.redis.keys))
    message = call["payload"]["message"]
    assert _WORDS in message and message.startswith("<<<") is guard
    assert ("FORWARDED MESSAGE" in message) is guard
    # Another person spoke, so the member sent no word.
    assert call["typed"] == "" and vb.said == [False]
    rule = call["payload"]["system_context"]
    assert (vb.bot.bot_run.SCOPE_RULE_WRITES in rule) is not guard
    assert _events(vb) == [[{"name": "forwarded", "value": {}}, _VOICE]]


async def test_13_a_mark_that_fails_pays_nothing_and_the_row_waits(vb) -> None:
    vb.redis.down = True
    await _send(vb, _voice(vb, forwarded=True))
    (row,) = _rows(vb)
    assert row.state == "received" and "heard" not in row.media and vb.speech.calls == []


# ── 14: the member's words ──────────────────────────────────────────────────


async def test_14_a_spoken_word_grounds_no_profile_write_and_a_typed_one_does(vb) -> None:
    await _send(vb, _voice(vb))
    await _send(vb, _change(vb.phone, "Call me Asha"))
    assert [c["typed"] for c in vb.model.calls] == ["", "Call me Asha"]
    # The member did send words, so a profile write asks first (D-PZ-37).
    assert vb.said == [True, True]


# ── 21: the words reach a delegated task ────────────────────────────────────


def _delegated(turns: list[str]) -> str:
    """The head and the task of a specialist, for a run that holds *turns*."""
    from acb_skills.handoff import MEMBER_TURNS, head_task
    from acb_skills.write_artifact import artifact_context_scope, derive_artifact_context

    with artifact_context_scope():
        derive_artifact_context(**{MEMBER_TURNS: turns, "run_id": "run-top"})
        return head_task("Draft the invitation.")


async def test_21_a_spoken_correction_is_the_newest_word_of_a_delegated_task(vb) -> None:
    typed, said = "We meet on Friday", "Change the meeting to Monday"
    vb.speech.answers = [said]
    await _send(vb, _change(vb.phone, typed))
    await _send(vb, _voice(vb))
    await _send(vb, _change(vb.phone, "Send it"))
    assert vb.turns == [[typed], [typed, said], [typed, said, "Send it"]]
    task = _delegated(vb.turns[1])
    assert 0 < task.index(f"- {typed}\n") < task.index(f"- {said}\n")
    # Point 14 stays: the words are not typed.
    assert vb.model.calls[1]["typed"] == ""


@pytest.mark.parametrize("guard", [True, False])
async def test_21_a_forwarded_note_adds_no_word_to_a_delegated_task(vb, guard: bool) -> None:
    vb.patch.setattr(vb.s, "whatsapp_forward_guard_orgs", vb.p.org_a if guard else "",
                     raising=False)
    await _send(vb, _change(vb.phone, "We meet on Friday"))
    await _send(vb, _voice(vb, forwarded=True))
    assert vb.turns == [["We meet on Friday"]] * 2
    assert _WORDS not in _delegated(vb.turns[1])


# ── 15: the chat goes during the call ───────────────────────────────────────


async def test_15_a_chat_deleted_during_the_call_gets_no_words_and_no_answer(vb) -> None:
    await _send(vb, _change(vb.phone, "Say something new"))
    vb.meta.sent.clear()
    vb.speech.during = lambda: _delete(vb)
    await _send(vb, _voice(vb))
    row = _rows(vb)[-1]
    assert (row.state, row.error_code, row.media) == ("refused", "deleted", None)
    assert vb.meta.sent == [] and len(vb.model.calls) == 1 and len(vb.speech.calls) == 1
    assert _admin_rows(vb.bot, "SELECT 1 FROM chat_message WHERE content = :c "
                       "AND lower(author_email) = :e", c=_WORDS, e=vb.email.lower()) == []


@pytest.mark.parametrize("when", ["fetch", "call"])
async def test_15_a_chat_shared_during_the_work_gets_no_words(vb, when: str) -> None:
    await _send(vb, _change(vb.phone, "Say something new"))
    vb.meta.sent.clear()

    async def _share() -> None:
        with vb.p.admin_engine.begin() as c:
            c.execute(text("UPDATE chat_session SET visibility = 'org' WHERE id = :s"),
                      {"s": _sid(vb)})

    (vb.meta if when == "fetch" else vb.speech).during = _share
    await _send(vb, _voice(vb))
    row = _rows(vb)[-1]
    assert (row.state, row.error_code) == ("refused", "shared")
    assert vb.meta.sent == [_FAILED] and len(vb.model.calls) == 1
    assert _turn(vb)[-1] == "Voice note" and len(vb.speech.calls) == (when == "call")


# ── 16: where the audio and the words are ───────────────────────────────────


async def test_16_only_the_turn_holds_the_words_and_nothing_holds_the_audio(vb, caplog) -> None:
    words, audio = "zebrasecret meeting", b"OggS quaggaaudio"
    real, left = chat.write_spoken_words, [1]

    async def _flaky(*a: Any, **kw: Any) -> Any:
        if left:
            left.pop()
            raise RuntimeError(f"update failed for {words}")
        return await real(*a, **kw)

    caplog.set_level("DEBUG")
    with structlog.testing.capture_logs() as logs:
        for mod in (vb.bot.bot_run, files, voice, voice_words, inbound, acts, chat,
                    chat_transcribe, voice_note):
            vb.patch.setattr(mod, "_log", structlog.get_logger("t"))
        vb.patch.setattr(chat, "write_spoken_words", _flaky)
        vb.speech.answers = [words, RuntimeError(f"no answer for {words}"),
                             (500, {"detail": words})]
        ids = []
        for _ in range(3):
            change = _voice(vb, audio, sha=_sha(audio))
            ids.append(change["value"]["messages"][0]["audio"]["id"])
            await _send(vb, change)
    assert vb.meta.sent[0].startswith('Heard: "zebrasecret meeting"')
    said = json.dumps(logs, default=str) + caplog.text
    assert {"whatsapp_channel.voice.not_kept", "whatsapp.voice_call_failed",
            "whatsapp.voice_call_refused", "whatsapp_channel.voice.heard",
            "whatsapp_channel.voice.decoded"} <= {x["event"] for x in logs}
    for word in ("zebrasecret", "quaggaaudio", vb.phone, _sha(audio), *ids):
        assert word not in said, word

    assert stored_uploads(vb.state) == []
    names = [r[0] for r in _admin_rows(
        vb.bot, "SELECT format('%I.%I', schemaname, tablename) FROM pg_tables "
        "WHERE schemaname NOT IN ('pg_catalog', 'information_schema')")]
    assert "public.agent_blob" in names and "public.chat_message" in names
    held: dict[str, set[str]] = {"words": set(), "audio": set()}
    for name in names:
        for what, find in (("words", "zebrasecret"), ("audio", "quaggaaudio"),
                           ("audio", b"quaggaaudio".hex())):
            if _admin_rows(vb.bot, f"SELECT 1 FROM {name} t WHERE t::text LIKE :f LIMIT 1",
                           f=f"%{find}%"):
                held[what].add(name)
    assert held == {"words": {"public.chat_message"}, "audio": set()}


# ── 17: two notes at a time ─────────────────────────────────────────────────


async def test_17_two_notes_run_and_the_third_waits_and_no_audio_stays(vb) -> None:
    phones = [vb.phone, _peer(vb, vb.p.org_a)[1], _peer(vb, vb.p.org_b)[1]]
    gone: list[str] = []
    live = {"now": 0, "most": 0}
    at_call: list[tuple[int, int]] = []

    def _tracked(name: str, data: bytes) -> _Bytes:
        out = _Bytes(data)
        out.name, out.gone = name, gone
        return out

    fetch = vb.meta.fetch_media_url

    async def _fetch(url: str, **kw: Any) -> bytes:
        return _tracked("ogg", await fetch(url, **kw))

    async def _busy() -> None:
        live["now"] += 1
        live["most"] = max(live["most"], live["now"])
        at_call.append((gone.count("ogg"), gone.count("wav")))
        await asyncio.sleep(0.5)
        live["now"] -= 1

    vb.meta.fetch_media_url = _fetch
    vb.patch.setattr(voice_note, "to_wav",
                     lambda note: voice_note.Wav(_tracked("wav", b"RIFF" + bytes(note)), 3.0))
    vb.speech.during = _busy
    before: list[int] = []
    model = vb.model.__class__.__call__

    async def _model(self: Any, *a: Any, **kw: Any) -> Any:
        before.append(gone.count("wav"))
        return await model(self, *a, **kw)

    vb.patch.setattr(vb.model.__class__, "__call__", _model)
    await _send(vb, *(_voice(vb, phone=p) for p in phones), together=True)
    assert vb.meta.sent == [_HEARD] * 3 and live["most"] == 2
    # Each call starts with its Ogg bytes gone. The third one waited for a WAV to go.
    assert [ogg >= n for n, (ogg, _wav) in enumerate(at_call, 1)] == [True] * 3
    assert at_call[2][1] >= 1
    assert before[0] >= 1 and gone.count("ogg") == 3 and gone.count("wav") == 3


async def test_17_a_note_that_waits_too_long_goes_back_with_no_fetch(vb) -> None:
    vb.patch.setattr(files, "LOCK_WAIT_S", 0.05)
    for _ in "ab":
        await voice._TWO_NOTES.acquire()
    await _send(vb, _voice(vb))
    assert _rows(vb)[0].state == "received" and vb.meta.resolved == []
    voice._TWO_NOTES.release()
    # One free place, and then the lock of the files is held.
    await files._ONE_FILE.acquire()
    await _sweep(vb)
    assert _rows(vb)[0].state == "received" and vb.meta.resolved == []
    files._ONE_FILE.release()
    await _sweep(vb)
    assert vb.meta.sent == [_HEARD]
    # The place came back after each try.
    assert voice._TWO_NOTES._value == 1


async def test_17_the_lock_of_the_files_is_free_during_the_paid_call(vb) -> None:
    seen: list[bool] = []

    async def _look() -> None:
        seen.append(files._ONE_FILE.locked())

    vb.speech.during = _look
    await _send(vb, _voice(vb))
    assert seen == [False] and vb.meta.sent == [_HEARD]


# ── 19: three late stores ───────────────────────────────────────────────────


async def test_19_with_three_late_stores_a_file_and_a_note_wait_with_no_fetch(vb) -> None:
    end = asyncio.Event()
    late = {f"late-{n}": asyncio.create_task(end.wait()) for n in range(3)}
    files._KEEPS.update(late)
    _mail, other = _peer(vb, vb.p.org_a)
    try:
        await _send(vb, _voice(vb))
        await _send(vb, _file(other, vb.meta.add(_JPEG), caption="What is this?"))
        rows = _rows(vb) + _rows(vb, other)
        assert [(r.state, r.tries) for r in rows] == [("received", 1)] * 2
        assert vb.meta.resolved == [] and vb.speech.calls == [] and vb.meta.sent == []
        assert not files._ONE_FILE.locked() and voice._TWO_NOTES._value == 2
        files._KEEPS.pop("late-0")
        for row in rows:
            _age(vb.bot, str(row.id), updated="10 minutes")
        await _in_scope(vb.bot, vb.bot.bot_run.sweep_once)
        assert sorted(vb.meta.sent) == sorted([_HEARD, _ANSWER])
    finally:
        for task in late.values():
            task.cancel()


# ── A photo beside a note ───────────────────────────────────────────────────


async def test_a_note_after_a_photo_is_about_the_photo(vb) -> None:
    """The history of a note holds the note of the file, as it does for a text."""
    await _send(vb, _file(vb.phone, vb.meta.add(_JPEG)))
    vb.speech.answers = ["What does it say?"]
    await _send(vb, _voice(vb))
    (call,) = vb.model.calls
    path = _rows(vb)[0].media["path"]
    assert call["payload"]["message"] == "What does it say?"
    assert call["payload"]["messages"][0]["content"].endswith(upload_note((path,)))


