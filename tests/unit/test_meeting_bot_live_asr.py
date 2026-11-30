"""Tests for the meeting bot's live-caption path.

A bot that joins a call and produces silence is the worst failure mode here,
because it looks like success right up until the meeting ends. These lock the
two things that decide whether captions appear at all: whether live is
considered possible, and whether the provider's messages are understood.

The worker lives outside the uv workspace (standalone Docker service), so its
module is loaded by path.
"""
from __future__ import annotations

import importlib.util
import pathlib
import sys

import pytest

_MOD_PATH = (
    pathlib.Path(__file__).resolve().parents[2]
    / "apps/services/meeting_bot/app/live.py"
)


def _load(monkeypatch=None):
    name = "meeting_bot_live_asr"
    spec = importlib.util.spec_from_file_location(name, _MOD_PATH)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


live = _load()


# ── AssemblyAI streaming v3 ──────────────────────────────────────────────────

def _turn(transcript: str, *, end_of_turn: bool, words=None) -> dict:
    return {
        "type": "Turn",
        "turn_order": 0,
        "transcript": transcript,
        "end_of_turn": end_of_turn,
        "words": words or [],
    }


def test_completed_turn_becomes_a_segment() -> None:
    out = live._parse_assemblyai_message(
        _turn(
            "so the qualification time is the blocker",
            end_of_turn=True,
            words=[
                {"start": 1500, "end": 1800, "text": "so"},
                {"start": 4200, "end": 4600, "text": "blocker"},
            ],
        )
    )
    assert len(out) == 1
    seg = out[0]
    assert seg["text"] == "so the qualification time is the blocker"
    assert seg["is_final"] is True
    # Word timings are milliseconds; the bus works in seconds, and the spans
    # drive speaker reconciliation, so the conversion has to be right.
    assert seg["start_s"] == 1.5
    assert seg["end_s"] == 4.6


def test_partial_turns_are_dropped() -> None:
    """AssemblyAI streams a growing partial for every turn. The live bus appends
    rather than replaces, so forwarding partials would stutter the same sentence
    down the console one word at a time."""
    assert live._parse_assemblyai_message(_turn("so the", end_of_turn=False)) == []
    assert live._parse_assemblyai_message(
        _turn("so the qualification", end_of_turn=False)
    ) == []


def test_non_turn_messages_are_ignored() -> None:
    """Begin/Termination frames carry no transcript."""
    assert live._parse_assemblyai_message({"type": "Begin", "id": "x"}) == []
    assert live._parse_assemblyai_message({"type": "Termination"}) == []


def test_empty_transcript_is_not_a_segment() -> None:
    assert live._parse_assemblyai_message(_turn("   ", end_of_turn=True)) == []


def test_turn_without_words_still_yields_text() -> None:
    """Timings are a bonus; losing them must not lose the sentence."""
    out = live._parse_assemblyai_message(_turn("hello there", end_of_turn=True))
    assert len(out) == 1
    assert out[0]["start_s"] == 0.0


# ── protocol routing ─────────────────────────────────────────────────────────

def test_parser_routes_by_protocol() -> None:
    import json

    turn = json.dumps(_turn("hi", end_of_turn=True))
    assert live._parse_asr_message(turn, "assemblyai")[0]["text"] == "hi"
    # The same payload under the WhisperLive protocol has no 'text'/'segments'
    # key, so it must not be silently mis-parsed.
    assert live._parse_asr_message(turn, "whisperlive") == []


def test_whisperlive_shape_still_parses() -> None:
    import json

    raw = json.dumps({"segments": [{"text": "hello", "start": 1.0, "end": 2.0}]})
    out = live._parse_asr_message(raw, "whisperlive")
    assert out == [{"text": "hello", "start_s": 1.0, "end_s": 2.0, "is_final": True}]


def test_garbage_never_raises() -> None:
    assert live._parse_asr_message("not json", "assemblyai") == []
    assert live._parse_asr_message("[]", "assemblyai") == []


# ── enablement ───────────────────────────────────────────────────────────────

def test_live_needs_some_asr_source(monkeypatch) -> None:
    """Either a self-hosted socket or the gateway token endpoint. Neither means
    the bot records but never emits a caption — which is exactly the silent
    failure this guards."""
    monkeypatch.setattr(live, "LIVE_ASR_URL", "")
    monkeypatch.setattr(live, "LIVE_TOKEN_URL", "")
    assert live.live_enabled() is False

    monkeypatch.setattr(live, "LIVE_TOKEN_URL", "http://gw/notes/stt/bot-live-token")
    assert live.live_enabled() is True

    monkeypatch.setattr(live, "LIVE_TOKEN_URL", "")
    monkeypatch.setattr(live, "LIVE_ASR_URL", "ws://asr:9090")
    assert live.live_enabled() is True


async def _resolve(mod):
    return await mod._resolve_asr()


def test_selfhosted_asr_wins_over_the_paid_path(monkeypatch) -> None:
    """A self-hosted socket costs nothing per minute, so it must not be
    bypassed just because a provider key also exists."""
    import asyncio

    monkeypatch.setattr(live, "LIVE_ASR_URL", "ws://asr:9090")
    monkeypatch.setattr(live, "LIVE_TOKEN_URL", "http://gw/token")
    assert asyncio.run(_resolve(live)) == ("ws://asr:9090", "whisperlive")


def test_no_source_resolves_to_none(monkeypatch) -> None:
    import asyncio

    monkeypatch.setattr(live, "LIVE_ASR_URL", "")
    monkeypatch.setattr(live, "LIVE_TOKEN_URL", "")
    assert asyncio.run(_resolve(live)) is None


# ── streaming diarization ────────────────────────────────────────────────────

def test_speaker_labels_are_requested_on_the_socket() -> None:
    """Streaming does not diarize by default. Omitting this is exactly why live
    captions arrived with no speaker separation — Deepgram's path asked for
    `diarize`, AssemblyAI's asked for nothing."""
    import asyncio

    import pytest

    monkey = pytest.MonkeyPatch()
    monkey.setattr(live, "LIVE_ASR_URL", "")
    monkey.setattr(live, "LIVE_TOKEN_URL", "http://gw/token")

    captured = {}

    class _Resp:
        def raise_for_status(self): pass
        def json(self): return {"provider": "assemblyai", "token": "tok", "model": ""}

    class _Client:
        async def __aenter__(self): return self
        async def __aexit__(self, *a): return False
        async def post(self, url, headers=None):
            captured["url"] = url
            return _Resp()

    import httpx
    monkey.setattr(httpx, "AsyncClient", lambda **kw: _Client())
    try:
        url, protocol = asyncio.run(live._resolve_asr())
    finally:
        monkey.undo()
    assert protocol == "assemblyai"
    assert "speaker_labels=true" in url


def test_turn_level_speaker_is_mapped_to_our_label_space() -> None:
    """AssemblyAI says "A"/"B"; the rest of the app speaks S1/S2. A mismatch
    here would silently break the rename UI and batch reconciliation."""
    out = live._parse_assemblyai_message({
        "type": "Turn", "transcript": "hello", "end_of_turn": True, "speaker": "B",
    })
    assert out[0]["speaker_label"] == "S2"


def test_word_level_speaker_is_read_when_the_turn_has_none() -> None:
    """The label's position varies by streaming model — reading only one field
    would present as "diarization is broken"."""
    out = live._parse_assemblyai_message({
        "type": "Turn", "transcript": "hello", "end_of_turn": True,
        "words": [{"start": 0, "end": 10, "speaker": "A"}],
    })
    assert out[0]["speaker_label"] == "S1"


def test_undiarized_turn_carries_no_speaker_rather_than_a_wrong_one() -> None:
    out = live._parse_assemblyai_message({
        "type": "Turn", "transcript": "hello", "end_of_turn": True, "words": [],
    })
    assert "speaker_label" not in out[0]


def test_worker_sends_the_model_the_gateway_chose() -> None:
    """The gateway picks the streaming model (diarization only works on some of
    them). The worker used to drop it and let AssemblyAI default, so a
    deployment could configure u3-rt-pro and still get no speakers."""
    import asyncio

    import pytest

    monkey = pytest.MonkeyPatch()
    monkey.setattr(live, "LIVE_ASR_URL", "")
    monkey.setattr(live, "LIVE_TOKEN_URL", "http://gw/token")

    class _Resp:
        def raise_for_status(self): pass
        def json(self):
            return {"provider": "assemblyai", "token": "tok", "model": "u3-rt-pro"}

    class _Client:
        async def __aenter__(self): return self
        async def __aexit__(self, *a): return False
        async def post(self, url, headers=None): return _Resp()

    import httpx
    monkey.setattr(httpx, "AsyncClient", lambda **kw: _Client())
    try:
        url, _ = asyncio.run(live._resolve_asr())
    finally:
        monkey.undo()
    assert "speech_model=u3-rt-pro" in url
    assert "speaker_labels=true" in url


# ── the supervisor asks the gateway first (task 4126) ──────────────────────
#
# Task 4120 removed the poll, because the gateway route answered 401. Task
# 4126 opened the route with a tenant resolver for the meeting, so the poll is
# back. These cases drive the supervisor against a fake gateway.

CB = "http://gw/notes/meetings/m1/live/segment"
WANTED_URL = "http://gw/notes/meetings/m1/live/wanted"


class _Resp:
    def __init__(self, status: int, body: dict | None = None) -> None:
        self.status_code = status
        self._body = body or {}

    def raise_for_status(self) -> None:
        if not 200 <= self.status_code < 300:
            import httpx

            raise httpx.HTTPStatusError(
                f"status {self.status_code}", request=None, response=None,
            )

    def json(self) -> dict:
        return self._body


class _Gateway:
    """A fake gateway. ``answers`` is the script of ``GET /live/wanted``: a
    bool is a 200 with that answer, an int is that status, and an exception
    is raised. After the script, the last item repeats. ``token`` is what
    ``POST`` of the token endpoint gives. Each call goes into ``log``."""

    def __init__(self, answers: list, token: object = None) -> None:
        self.answers = list(answers)
        self.token = token if token is not None else _Resp(503)
        self.log: list[str] = []
        self.gets = 0
        self.posts = 0
        self.stop_after_gets: int | None = None
        self.stop: object = None

    def _next(self):
        item = self.answers[0] if len(self.answers) == 1 else self.answers.pop(0)
        return item

    def client(self, **_kw):
        gw = self

        class _Client:
            async def __aenter__(self):
                return self

            async def __aexit__(self, *a):
                return False

            async def get(self, url, headers=None):
                assert url == WANTED_URL, url
                gw.gets += 1
                if gw.stop_after_gets and gw.gets >= gw.stop_after_gets:
                    gw.stop.set()
                item = gw._next()
                if isinstance(item, BaseException):
                    gw.log.append(f"get:{type(item).__name__}")
                    raise item
                if isinstance(item, bool):
                    gw.log.append(f"get:{str(item).lower()}")
                    return _Resp(200, {"wanted": item, "reason": "test"})
                gw.log.append(f"get:{item}")
                return _Resp(item, {"detail": "no"})

            async def post(self, url, headers=None):
                gw.posts += 1
                gw.log.append("post:token")
                if isinstance(gw.token, BaseException):
                    raise gw.token
                return gw.token

        return _Client()


def _supervise(monkeypatch, mod, gw: _Gateway, *, once=None, max_pauses: int = 50,
               stop_after_gets: int | None = None, tick: float = 0.0) -> list[float]:
    """Run ``stream_transcription`` against ``gw``. ``_pause`` records each
    wait and yields once, so the run is exact and fast. The run stops after
    ``max_pauses`` waits, or after ``stop_after_gets`` polls."""
    import asyncio

    import httpx

    monkeypatch.setattr(httpx, "AsyncClient", gw.client)
    monkeypatch.setattr(mod, "live_enabled", lambda: True)
    pauses: list[float] = []

    async def run() -> None:
        stop = asyncio.Event()
        gw.stop = stop
        gw.stop_after_gets = stop_after_gets

        async def pause(ev, seconds: float) -> None:
            pauses.append(seconds)
            if len(pauses) >= max_pauses:
                stop.set()
            await asyncio.sleep(tick)

        monkeypatch.setattr(mod, "_pause", pause)
        if once is not None:
            monkeypatch.setattr(mod, "_stream_once", once)
        await asyncio.wait_for(mod.stream_transcription(CB, stop), timeout=10)

    asyncio.run(run())
    return pauses


def _fake_stream(gw: _Gateway):
    """A stream that stays open until the supervisor closes it."""

    async def once(cb: str, ev, call=None) -> float:
        assert cb == CB
        gw.log.append("open")
        await ev.wait()
        gw.log.append("close")
        return 0.0

    return once


def test_the_wanted_url_comes_from_the_callback() -> None:
    assert live._wanted_url(CB) == WANTED_URL


def test_the_recheck_defaults_to_30_seconds(monkeypatch) -> None:
    monkeypatch.delenv("LIVE_RECHECK_SECONDS", raising=False)
    assert _load()._LIVE_RECHECK_S == 30.0
    monkeypatch.setenv("LIVE_RECHECK_SECONDS", "nonsense")
    assert _load()._LIVE_RECHECK_S == 30.0
    monkeypatch.setenv("LIVE_RECHECK_SECONDS", "12")
    assert _load()._LIVE_RECHECK_S == 12.0


def test_wanted_false_opens_no_socket(monkeypatch) -> None:
    """``never``, or ``auto`` with the copilot off: the gateway answers false,
    and the worker opens no socket and asks no token for the whole call."""
    gw = _Gateway([False])
    pauses = _supervise(monkeypatch, live, gw, once=_fake_stream(gw), max_pauses=6)
    assert "open" not in gw.log and gw.posts == 0
    assert gw.log == ["get:false"] * 6
    assert pauses == [live._LIVE_RECHECK_S] * 6


def test_a_change_to_false_closes_the_socket_within_one_recheck(monkeypatch) -> None:
    """The copilot goes off mid-call. The watcher asks each recheck interval,
    and the socket closes on the first false answer."""
    gw = _Gateway([True, True, True, False])
    pauses = _supervise(monkeypatch, live, gw, once=_fake_stream(gw),
                        stop_after_gets=6)
    assert gw.log[:6] == [
        "get:true", "open", "get:true", "get:true", "get:false", "close",
    ], gw.log
    # Between two polls of the watcher there is exactly one recheck interval.
    assert pauses[:3] == [live._LIVE_RECHECK_S] * 3


def test_a_change_to_true_opens_the_socket(monkeypatch) -> None:
    """The copilot goes on mid-call. The next poll opens the stream."""
    gw = _Gateway([False, False, True])
    _supervise(monkeypatch, live, gw, once=_fake_stream(gw), stop_after_gets=4)
    assert gw.log[:4] == ["get:false", "get:false", "get:true", "open"], gw.log


@pytest.mark.parametrize(
    ("answer", "shown"),
    [(401, "401"), (500, "500"), (503, "503"), (OSError("refused"), "OSError")],
    ids=["401", "500", "503", "network"],
)
def test_a_failed_check_keeps_streaming_with_one_warning(
    monkeypatch, caplog, answer, shown,
) -> None:
    """D-2: a non-2xx answer or a network error keeps the stream open, and the
    worker logs one warning per call, with the status code."""
    import logging

    gw = _Gateway([answer])
    with caplog.at_level(logging.WARNING, logger="meeting_bot.live"):
        _supervise(monkeypatch, live, gw, once=_fake_stream(gw), stop_after_gets=8)
    assert gw.log[:2] == [f"get:{shown}", "open"], gw.log
    assert "close" not in gw.log[:-1], "a failed check closed the stream"
    lines = [r.getMessage() for r in caplog.records if "live-wanted" in r.getMessage()]
    assert len(lines) == 1, lines
    assert shown in lines[0]


def test_the_check_sends_the_bot_token(monkeypatch) -> None:
    import asyncio

    import httpx

    seen: list[dict] = []

    class _Client:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def get(self, url, headers=None):
            seen.append(headers or {})
            return _Resp(200, {"wanted": False, "reason": "off"})

    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: _Client())
    monkeypatch.setattr(live, "LIVE_CALLBACK_TOKEN", "tok-4126")
    assert asyncio.run(live._live_wanted(CB)) is False
    assert seen == [{"Authorization": "Bearer tok-4126"}]


def test_the_supervisor_does_nothing_when_live_is_off(monkeypatch) -> None:
    import asyncio

    import httpx

    def _no_http(**_kw):
        raise AssertionError("the supervisor made an HTTP call with live off")

    monkeypatch.setattr(httpx, "AsyncClient", _no_http)
    monkeypatch.setattr(live, "live_enabled", lambda: False)

    async def once(*_a) -> None:
        raise AssertionError("streamed with live off")

    monkeypatch.setattr(live, "_stream_once", once)
    asyncio.run(live.stream_transcription("http://gw/x/live/segment", asyncio.Event()))


# ── a refusing token endpoint backs off (task 4126) ─────────────────────────


def _load_as_package():
    """The worker module inside a package, so ``from . import endpointing``
    works and the REAL ``_stream_once`` runs up to its token fetch."""
    import types

    pkg_name = "mbapp_live_4126"
    pkg = types.ModuleType(pkg_name)
    pkg.__path__ = [str(_MOD_PATH.parent)]
    sys.modules[pkg_name] = pkg
    spec = importlib.util.spec_from_file_location(f"{pkg_name}.live", _MOD_PATH)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[f"{pkg_name}.live"] = mod
    spec.loader.exec_module(mod)
    return mod


def _token(body: dict) -> _Resp:
    return _Resp(200, body)


@pytest.mark.parametrize(
    ("token", "cause"),
    [
        (_Resp(503), "live token fetch failed"),
        (_token({"provider": "assemblyai", "token": ""}), "carried no token"),
        (_token({"provider": "deepgram", "token": "dg-key"}), "need an AssemblyAI key"),
    ],
    ids=["503", "no-token", "deepgram"],
)
def test_a_refusing_token_endpoint_backs_off_and_warns_once(
    monkeypatch, caplog, token, cause,
) -> None:
    """W2. The gateway wants the stream, and the token endpoint refuses it.
    Over N retry intervals the worker calls the endpoint N + 1 times, logs one
    warning for the cause, and doubles each wait from ``_LIVE_RETRY_S`` up to
    ``_LIVE_RETRY_MAX_S``. A Deepgram key made each time costs a key a call,
    so the wait matters there too."""
    import logging

    mod = _load_as_package()
    monkeypatch.setattr(mod, "LIVE_ASR_URL", "")
    monkeypatch.setattr(mod, "LIVE_TOKEN_URL", "http://gw/notes/stt/bot-live-token")
    monkeypatch.setattr(mod, "_LIVE_RETRY_S", 0.001)
    monkeypatch.setattr(mod, "_LIVE_RETRY_MAX_S", 0.016)
    # The recheck has its own value, so its waits are easy to tell apart.
    monkeypatch.setattr(mod, "_LIVE_RECHECK_S", 99.0)

    def _no_ffmpeg():
        raise AssertionError("the worker started ffmpeg with no credential")

    monkeypatch.setattr(mod, "_pcm_ffmpeg", _no_ffmpeg)
    gw = _Gateway([True], token=token)
    n = 9
    with caplog.at_level(logging.WARNING, logger="meeting_bot.live"):
        pauses = _supervise(monkeypatch, mod, gw, max_pauses=n)
    retries = [p for p in pauses if p != 99.0]
    assert retries == [0.001, 0.002, 0.004, 0.008, 0.016, 0.016, 0.016, 0.016, 0.016]
    # One token call before each wait. The last wait ended the call.
    assert gw.posts == n
    lines = [r.getMessage() for r in caplog.records]
    assert sum(cause in line for line in lines) == 1, lines
    assert len(lines) == 1, lines


def test_the_real_retry_is_5_seconds_doubling_to_300() -> None:
    mod = _load()
    assert mod._LIVE_RETRY_S == 5.0 and mod._LIVE_RETRY_MAX_S == 300.0
    waits, d = [], mod._LIVE_RETRY_S
    for _ in range(9):
        waits.append(d)
        d = mod._next_retry(d)
    assert waits == [5.0, 10.0, 20.0, 40.0, 80.0, 160.0, 300.0, 300.0, 300.0]


def test_a_stream_that_held_resets_the_wait(monkeypatch) -> None:
    """A socket that held for ``_LIVE_STABLE_S`` and then dropped reopens
    after ``_LIVE_RETRY_S``, not after the doubled wait of an earlier refusal."""
    results = iter([0.0, 0.0, live._LIVE_STABLE_S + 1.0, 0.0])
    gw = _Gateway([True])

    async def once(cb, ev, call=None) -> float:
        gw.log.append("open")
        return next(results)

    monkeypatch.setattr(live, "_LIVE_RECHECK_S", 99.0)
    pauses = _supervise(monkeypatch, live, gw, once=once, max_pauses=4)
    retries = [p for p in pauses if p != 99.0]
    assert retries == [5.0, 10.0, 5.0, 5.0]


def test_a_stream_that_drops_at_once_keeps_backing_off(monkeypatch) -> None:
    """Repair round 1. A socket that opens and closes at once (ffmpeg EOF)
    must not reset the wait, or the worker mints a token every 5 s."""
    gw = _Gateway([True])
    held = iter([0.2, 1.0, live._LIVE_STABLE_S - 0.1, 0.0, 3.0])

    async def once(cb, ev, call=None) -> float:
        gw.log.append("open")
        return next(held)

    monkeypatch.setattr(live, "_LIVE_RECHECK_S", 99.0)
    pauses = _supervise(monkeypatch, live, gw, once=once, max_pauses=5)
    assert [p for p in pauses if p != 99.0] == [5.0, 10.0, 20.0, 40.0, 80.0]


def test_the_real_stream_measures_an_ffmpeg_eof_as_no_hold(monkeypatch, caplog) -> None:
    """The REAL ``_stream_once`` with a socket that opens and an ffmpeg that
    ends at once. It reports a short hold, so the supervisor doubles the
    wait, and the token endpoint is not called every 5 s."""
    import logging

    import websockets

    mod = _load_as_package()
    monkeypatch.setattr(mod, "LIVE_ASR_URL", "")
    monkeypatch.setattr(mod, "LIVE_TOKEN_URL", "http://gw/notes/stt/bot-live-token")
    monkeypatch.setattr(mod, "_LIVE_RECHECK_S", 99.0)

    class _Out:
        def read(self, n: int) -> bytes:
            return b""

    class _Proc:
        stdout = _Out()

        def kill(self) -> None:
            pass

    class _Ws:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        def __aiter__(self):
            return self

        async def __anext__(self):
            raise StopAsyncIteration

        async def send(self, chunk) -> None:
            pass

    monkeypatch.setattr(mod, "_pcm_ffmpeg", lambda: _Proc())
    monkeypatch.setattr(websockets, "connect", lambda *a, **k: _Ws())
    gw = _Gateway([True], token=_token({"provider": "assemblyai", "token": "t"}))
    with caplog.at_level(logging.WARNING, logger="meeting_bot.live"):
        # A short real tick, so the read of ffmpeg in its thread can end
        # while the watcher waits.
        pauses = _supervise(monkeypatch, mod, gw, max_pauses=200, tick=0.01)
    # The watcher waits too (99.0) while the socket is open, so read the
    # retry waits alone.
    retries = [p for p in pauses if p != 99.0]
    assert retries[:5] == [5.0, 10.0, 20.0, 40.0, 80.0], retries
    # One token for each open, and one wait after each open.
    assert gw.posts in (len(retries), len(retries) + 1), (gw.posts, retries)


# ── Python 3.10: asyncio.TimeoutError is not the builtin (repair round 1) ──
#
# The worker image is mcr.microsoft.com/playwright/python:v1.48.0-jammy, so
# the worker runs Python 3.10. There ``asyncio.wait_for`` raises
# ``asyncio.TimeoutError``, a class apart from the builtin ``TimeoutError``.
# On 3.11 and later the two are one class, so a test on 3.12 cannot see the
# fault. These cases stand in a distinct class for the 3.10 one.

import asyncio as _asyncio  # noqa: E402

_REAL_WAIT_FOR = _asyncio.wait_for


class _Py310Timeout(Exception):
    """Stands in for ``asyncio.TimeoutError`` of Python 3.10."""


@pytest.fixture
def py310_timeouts(monkeypatch):
    """``asyncio.wait_for`` raises a class that is not the builtin
    ``TimeoutError``, and ``asyncio.TimeoutError`` names that class, as on
    Python 3.10. A wait that is not done after one turn of the loop times out."""
    import contextlib

    async def wait_for(aw, timeout):
        fut = _asyncio.ensure_future(aw)
        await _asyncio.sleep(0)
        if fut.done():
            return fut.result()
        fut.cancel()
        with contextlib.suppress(_asyncio.CancelledError):
            await fut
        raise _Py310Timeout()

    monkeypatch.setattr(_asyncio, "wait_for", wait_for)
    monkeypatch.setattr(_asyncio, "TimeoutError", _Py310Timeout)


def _run_310(monkeypatch, mod, gw: _Gateway, once, *, stop_after_gets: int) -> None:
    """The supervisor with the REAL ``_pause`` and the 3.10 timeouts."""
    import httpx

    monkeypatch.setattr(httpx, "AsyncClient", gw.client)
    monkeypatch.setattr(mod, "live_enabled", lambda: True)
    monkeypatch.setattr(mod, "_stream_once", once)

    async def run() -> None:
        stop = _asyncio.Event()
        gw.stop = stop
        gw.stop_after_gets = stop_after_gets
        await _REAL_WAIT_FOR(mod.stream_transcription(CB, stop), timeout=5)

    _asyncio.run(run())


def test_the_pause_returns_after_a_310_timeout(py310_timeouts) -> None:
    _asyncio.run(live._pause(_asyncio.Event(), 0.01))


def test_the_real_pause_returns_after_its_timeout() -> None:
    """No patch. On a real Python 3.10 this is the fault itself."""
    _asyncio.run(live._pause(_asyncio.Event(), 0.01))


def test_a_first_false_answer_does_not_end_the_supervisor_on_310(
    monkeypatch, py310_timeouts,
) -> None:
    """(a) The first answer is false. The supervisor waits, asks again, and
    opens the stream when the answer turns true."""
    gw = _Gateway([False, True])
    _run_310(monkeypatch, live, gw, _fake_stream(gw), stop_after_gets=3)
    assert gw.log[:3] == ["get:false", "get:true", "open"], gw.log


def test_the_watcher_closes_the_stream_on_310(monkeypatch, py310_timeouts) -> None:
    """(b) A later "never" closes the stream, because the watcher lives
    past its first wait."""
    gw = _Gateway([True, True, False])
    _run_310(monkeypatch, live, gw, _fake_stream(gw), stop_after_gets=4)
    assert gw.log[:5] == ["get:true", "open", "get:true", "get:false", "close"], gw.log


def test_a_failed_watcher_does_not_end_the_supervisor(monkeypatch, caplog) -> None:
    """(c) A watcher task that raised must not end the supervisor when the
    stream drops. It reopens the stream, and logs one warning for the call."""
    import logging

    gw = _Gateway([True])
    opens: list[int] = []

    async def broken_watch(*_a, **_k) -> None:
        raise RuntimeError("watch broke")

    async def once(cb, ev, call=None) -> float:
        opens.append(1)
        await _asyncio.sleep(0)
        return 0.0

    monkeypatch.setattr(live, "_watch_wanted", broken_watch)
    monkeypatch.setattr(live, "_LIVE_RECHECK_S", 99.0)
    with caplog.at_level(logging.WARNING, logger="meeting_bot.live"):
        _supervise(monkeypatch, live, gw, once=once, max_pauses=4)
    assert len(opens) == 4
    lines = [r.getMessage() for r in caplog.records if "watcher failed" in r.getMessage()]
    assert lines == ["live-wanted watcher failed: RuntimeError"], lines


def test_a_failing_watcher_round_goes_on_and_still_closes(monkeypatch) -> None:
    """One round of the watcher raises. The next round still closes the
    stream on "never"."""
    real = live._live_wanted
    calls: list[int] = []

    async def flaky(cb, call=None):
        calls.append(1)
        if len(calls) == 2:
            raise RuntimeError("a bug in one round")
        return await real(cb, call)

    async def no_sleep(_s):
        await _REAL_SLEEP(0)

    monkeypatch.setattr(live, "_live_wanted", flaky)
    monkeypatch.setattr(live.asyncio, "sleep", no_sleep)
    gw2 = _Gateway([True, False])
    _supervise(monkeypatch, live, gw2, once=_fake_stream(gw2), stop_after_gets=3)
    assert gw2.log[:4] == ["get:true", "open", "get:false", "close"], gw2.log


_REAL_SLEEP = _asyncio.sleep


def test_say_consumer_survives_a_310_timeout(monkeypatch, py310_timeouts) -> None:
    """``meet._say_consumer`` waits on its queue with a timeout too. On 3.10
    it must go on after a timeout and speak the next line."""
    import types

    pkg_name = "mbapp_meet_4126"
    pkg = types.ModuleType(pkg_name)
    pkg.__path__ = [str(_MOD_PATH.parent)]
    sys.modules[pkg_name] = pkg
    meet_path = _MOD_PATH.parent / "meet.py"
    spec = importlib.util.spec_from_file_location(f"{pkg_name}.meet", meet_path)
    assert spec and spec.loader
    meet = importlib.util.module_from_spec(spec)
    sys.modules[f"{pkg_name}.meet"] = meet
    spec.loader.exec_module(meet)
    livemod = importlib.import_module(f"{pkg_name}.live")
    spoken: list[str] = []

    async def run() -> None:
        stop = _asyncio.Event()
        q: _asyncio.Queue = _asyncio.Queue()

        async def speak(text: str) -> None:
            spoken.append(text)
            stop.set()

        monkeypatch.setattr(livemod, "speak", speak)
        task = _asyncio.ensure_future(meet._say_consumer(q, stop))
        for _ in range(5):  # several timeouts with an empty queue
            await _REAL_SLEEP(0)
        q.put_nowait("hello")
        await _REAL_WAIT_FOR(task, timeout=5)

    _asyncio.run(run())
    assert spoken == ["hello"]


def test_no_builtin_timeout_catch_in_the_worker() -> None:
    """Static fence. On Python 3.10 ``except TimeoutError`` and
    ``suppress(TimeoutError)`` miss ``asyncio.TimeoutError``. Name the asyncio
    class in the worker."""
    import re

    bad = re.compile(
        r"except\s*\(?[^:\n]*(?<![\w.])TimeoutError"
        r"|suppress\([^)\n]*(?<![\w.])TimeoutError"
    )
    hits = []
    for path in sorted(_MOD_PATH.parent.rglob("*.py")):
        for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if bad.search(line):
                hits.append(f"{path.name}:{n}: {line.strip()}")
    assert hits == [], hits
