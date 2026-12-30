"""FILES-5b (WAC-5, task 6804): a voice note to Mira, database-free.

Spec: ``project-docs/specs/whatsapp_assistant_channel.md`` §20.3. The number in a
test name is the number of the "Done when" point. The rows and the turns are in
``test_wac_voice_r8.py``.
"""
from __future__ import annotations

import ast
import asyncio
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from acb_auth import console_resolve
from acb_skills import voice_note
from gateway import voice_words
from gateway.routes.whatsapp_channel import bot_run, files, inbound, voice

_WA = Path(bot_run.__file__).resolve().parent
_DOOR_S = 180.0


def test_1_the_line_heard_is_one_line_with_a_limit() -> None:
    assert voice.heard_line(" Call\n\n Asha  now ") == 'Heard: "Call Asha now"'
    full = "a" * voice.HEARD_MAX
    assert voice.heard_line(full) == f'Heard: "{full}"'
    assert voice.heard_line(full + "b") == f'Heard: "{full}\u2026"'


@pytest.mark.parametrize(("reply", "ui", "want"), [
    ("Done.", [], ['Heard: "Hi"\n\nDone.']),
    ("", ["card"], ['Heard: "Hi"', "card"]),
    ("", [], []),
])
async def test_1_the_line_heard_goes_before_an_answer_and_never_alone(
    monkeypatch: pytest.MonkeyPatch, reply: str, ui: list[Any], want: list[Any],
) -> None:
    sent: list[Any] = []

    async def _move(*_a: Any) -> bool:
        return True

    async def _send(_req: Any, parts: list[Any], **_kw: Any) -> int:
        sent.extend(parts)
        return len(parts)

    monkeypatch.setattr(bot_run, "_move", _move)
    monkeypatch.setattr(bot_run, "_send", _send)
    await bot_run._deliver(SimpleNamespace(message_id="m"), reply, bot_run._Attempt(),  # type: ignore[arg-type]
                           frm="running", last_try=False, ui=ui, heard='Heard: "Hi"')
    assert sent == want


def test_6_the_limits_of_the_line_are_those_of_the_decoder() -> None:
    assert f"{voice_note.MAX_SECONDS // 60} minutes" in voice.REPLY_TOO_LONG
    assert str(voice.NOTES_PER_HOUR) in voice.REPLY_CAP and voice.NOTES_PER_HOUR == 30


@pytest.mark.parametrize(("status", "body", "want"), [
    (200, {"text": " Hi\x00 "}, ("done", "Hi")),
    (200, {"text": " "}, ("empty", "")),
    (200, {}, ("failed", "")),
    (402, {}, ("no_credits", "")),
    (400, {"detail": "no binding for tier tier-stt"}, ("no_model", "")),
    (503, {"detail": "no capability"}, ("no_model", "")),
    (503, {"detail": "busy"}, ("failed", "")),
])
async def test_7_the_shared_call_gives_one_state(
    monkeypatch: pytest.MonkeyPatch, status: int, body: dict[str, Any], want: tuple[str, str],
) -> None:
    calls: list[dict[str, Any]] = []

    async def _door(_wav: bytes, **kw: Any) -> tuple[int, dict[str, Any]]:
        calls.append(kw)
        return status, body

    monkeypatch.setattr(console_resolve, "transcribe_on_console", _door)
    assert await voice_words.words_of(b"RIFF", member="a@example.com", agent="whatsapp.voice",
                                      module="chat") == want
    assert len(calls) == 1 and calls[0]["language"] is None


def test_10_the_row_of_a_note_holds_no_name_and_no_caption() -> None:
    msg = SimpleNamespace(media=SimpleNamespace(
        wa_media_id="12\x003", mime_type="audio/ogg; codecs=opus", sha256="ab\x00c",
        filename="secret.ogg"))
    got = voice.media_of(msg)
    # Postgres refuses a NUL in JSONB.
    assert got == {"id": "12\ufffd3", "kind": "voice", "mime": "audio/ogg",
                   "sha256": "ab\ufffdc"}
    msg.media.sha256 = None
    assert set(voice.media_of(msg)) == {"id", "kind", "mime"}


def test_16_the_note_module_opens_no_file() -> None:
    """No call of the module writes to a disk or a store of files."""
    calls = {n.func.attr if isinstance(n.func, ast.Attribute) else getattr(n.func, "id", "")
             for path in (_WA / "voice.py", Path(voice_words.__file__))
             for n in ast.walk(ast.parse(path.read_text(encoding="utf-8")))
             if isinstance(n, ast.Call)}
    assert {"fetch", "words_of", "transcribe_on_console"} <= calls
    assert not calls & {"open", "write_bytes", "write_text", "NamedTemporaryFile", "mkstemp",
                        "TemporaryFile", "store_chat_upload"}


def test_18_each_part_of_the_time_is_under_the_stale_time() -> None:
    before = (files.LOCK_WAIT_S + voice.COUNT_LIMIT_S + files.FETCH_LIMIT_S
              + voice_note.DEADLINE_S + voice.CLAIM_LIMIT_S)
    assert before < bot_run.STALE_S
    assert _DOOR_S < voice.CALL_LIMIT_S < bot_run.STALE_S
    assert bot_run.RUN_TIMEOUT_S < bot_run.STALE_S
    assert bot_run.LONG_RUN_TIMEOUT_S < bot_run.LONG_STALE_S


def test_18_the_claim_and_the_words_start_the_stale_time_again() -> None:
    for sql in (voice._CLAIM_SQL, voice._DONE_SQL):
        assert "updated_at = now()" in sql and "state = 'running'" in sql


async def test_19_a_full_list_of_late_stores_leaves_the_lock_free(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(files, "_ONE_FILE", asyncio.Lock())
    monkeypatch.setattr(files, "_KEEPS", dict.fromkeys("ab"))
    until = asyncio.get_running_loop().time() + 5
    async with files.one_file(until):
        assert files._ONE_FILE.locked()
    files._KEEPS["c"] = None  # type: ignore[assignment]
    with pytest.raises(files.FileBusy):
        async with files.one_file(until):
            raise AssertionError("a fourth file came in")
    assert not files._ONE_FILE.locked()


def test_the_lines_hold_no_words_of_another_product_part() -> None:
    """A line for the member says what to do next, and names no internal part."""
    for line in (voice.REPLY_TOO_LONG, voice.REPLY_NOT_FETCHED, voice.REPLY_NOT_READ,
                 voice.REPLY_NO_WORDS, voice.REPLY_NO_SPEECH, voice.REPLY_CAP,
                 inbound.REPLY_NO_PLAYER):
        assert ";" not in line and "tier" not in line and "Console" not in line
