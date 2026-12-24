"""VLANG-1, VLANG-2 and VLANG-3 (tasks 4553, 4554, 4555): the voice input language.

Spec: ``project-docs/specs/projects_ai_chat.md`` §31 (the chat's voice input).

What this suite proves, with no database and no vendor call:

* VLANG-1. ``apps.chat.voice_language`` is a closed list. It defaults to
  ``auto``. A write of another value raises (the PUT answers 422), and a
  stored wrong value reads as ``auto``. A chat write may set this one key of
  ``apps`` and no other. The Console copy of the list equals the profile list.
* VLANG-2. Each vendor maps the hint: Sarvam, AssemblyAI and litellm.
* VLANG-3. Sarvam's ``language_code`` comes back on the result.

The vendor is ``httpx.MockTransport``. No test reaches the network.
"""
from __future__ import annotations

import asyncio
import io
import wave
from email.parser import BytesParser
from email.policy import HTTP

import pytest

pytest.importorskip("fastapi")
httpx = pytest.importorskip("httpx")

from acb_common import assistant_profile as ap  # noqa: E402
from customer_console import stt_assemblyai, stt_sarvam, voice_language  # noqa: E402
from customer_console.handlers import TranscribePayload  # noqa: E402

KEY = "test-key"


def _wav(seconds: float = 2.0) -> bytes:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as writer:
        writer.setnchannels(1)
        writer.setsampwidth(2)
        writer.setframerate(16_000)
        writer.writeframes(b"\x00\x00" * int(seconds * 16_000))
    return buffer.getvalue()


def _form(request: httpx.Request) -> dict[str, bytes]:
    head = f"Content-Type: {request.headers['content-type']}\r\n\r\n".encode()
    message = BytesParser(policy=HTTP).parsebytes(head + request.read())
    out: dict[str, bytes] = {}
    for part in message.iter_parts():
        name = part.get_param("name", header="content-disposition")
        out[str(name)] = part.get_payload(decode=True) or b""
    return out


# ── VLANG-1: the closed list ─────────────────────────────────────────────────

LIST = ("auto", "en-IN", "hi-IN", "hinglish", "ta-IN", "te-IN", "bn-IN", "mr-IN",
        "kn-IN", "ml-IN", "gu-IN", "pa-IN")


def test_the_closed_list_and_the_default() -> None:
    assert ap.VOICE_LANGUAGES == LIST
    assert ap.APP_PREFERENCES["chat"]["voice_language"] == "auto"
    assert ap.app_prefs(None, "chat")["voice_language"] == "auto"


@pytest.mark.parametrize("code", LIST)
def test_each_listed_value_is_stored_and_read(code: str) -> None:
    assert ap.clean_app_prefs({"chat": {"voice_language": code}}) == {
        "chat": {"voice_language": code}}
    raw = {"apps": {"chat": {"voice_language": code}}}
    assert ap.app_prefs(raw, "chat")["voice_language"] == code


@pytest.mark.parametrize("bad", ["fr-FR", "HI-IN", "hi", "", "auto ", None, 3, True, ["hi-IN"]])
def test_a_value_off_the_list_is_refused(bad) -> None:
    """The PUT turns this ``ValueError`` into a 422.

    Mutation: skip the closed-list check -> ``fr-FR`` passes -> red."""
    with pytest.raises(ValueError):
        ap.clean_app_prefs({"chat": {"voice_language": bad}})


def test_a_stored_wrong_value_reads_as_auto() -> None:
    for stored in ("fr-FR", 3, None, ["hi-IN"]):
        raw = {"apps": {"chat": {"voice_language": stored}}}
        assert ap.app_prefs(raw, "chat")["voice_language"] == "auto"


def test_an_old_client_that_never_sends_the_key_still_works() -> None:
    """R6. The key is additive. A write of the old keys is as before."""
    assert ap.clean_app_prefs({"chat": {"summaries": False}}) == {"chat": {"summaries": False}}
    raw = {"apps": {"chat": {"summaries": False}}}
    assert ap.app_prefs(raw, "chat") == {
        "summaries": False, "follow_up_suggestions": False, "voice_language": "auto"}
    assert ap.clean_app_prefs({"brief": {"brief_time": "08:00"}}) == {
        "brief": {"brief_time": "08:00"}}


def test_a_chat_write_may_set_only_the_voice_language() -> None:
    """The chat gate of the PUT. ``summaries`` and ``brief`` stay a Settings act.

    Mutation: add ``("chat", "summaries")`` to ``CHAT_APP_KEYS`` -> red."""
    pytest.importorskip("sqlalchemy")
    from gateway.routes.admin import assistant_profile as route

    ok = route._chat_may_set_apps
    assert ok({"chat": {"voice_language": "hi-IN"}}) is True
    assert ok({"chat": {"summaries": False}}) is False
    assert ok({"chat": {"voice_language": "hi-IN", "summaries": False}}) is False
    assert ok({"brief": {"enabled": False}}) is False
    assert ok({"chat": {}}) is False
    assert ok("chat") is False


def test_the_console_list_equals_the_profile_list() -> None:
    """The Console imports no tenant package, so it holds its own copy."""
    assert voice_language.VOICE_LANGUAGES == ap.VOICE_LANGUAGES


# ── VLANG-2: each vendor maps the hint ───────────────────────────────────────


def test_an_unknown_hint_is_ignored() -> None:
    assert voice_language.clean_hint("fr-FR") is None
    assert voice_language.clean_hint(None) is None
    assert voice_language.clean_hint(" hi-IN ") == "hi-IN"


class _Vendor:
    """One recorded vendor answer behind ``httpx.MockTransport``."""

    def __init__(self, body: dict) -> None:
        self.body = body
        self.requests: list[httpx.Request] = []

    def transport(self) -> httpx.MockTransport:
        def _answer(request: httpx.Request) -> httpx.Response:
            self.requests.append(request)
            return httpx.Response(200, json=self.body)

        return httpx.MockTransport(_answer)


def _sarvam(hint: str | None, *, model: str = "sarvam/saaras:v4/codemix",
            body: dict | None = None):
    vendor = _Vendor(body or {"request_id": "r", "transcript": "mera phone",
                              "language_code": "hi-IN"})
    payload = TranscribePayload(model=model, audio=_wav(), filename="clip.wav",
                                api_key=KEY, language=hint)
    handler = stt_sarvam.SarvamHandler(transport=vendor.transport())
    result = asyncio.run(handler.call("transcribe", payload))
    [request] = vendor.requests
    return _form(request), result


def test_sarvam_auto_keeps_codemix_with_no_language_code() -> None:
    """Mutation: send ``language_code`` for ``auto`` -> red."""
    for hint in (None, "auto"):
        form, _ = _sarvam(hint)
        assert form["mode"] == b"codemix"
        assert form["model"] == b"saaras:v4"
        assert "language_code" not in form


def test_sarvam_hindi_is_transcribe_with_a_language_code() -> None:
    """Devanagari. Mutation: keep ``codemix`` for ``hi-IN`` -> red."""
    form, _ = _sarvam("hi-IN")
    assert form["mode"] == b"transcribe"
    assert form["language_code"] == b"hi-IN"


def test_sarvam_hinglish_is_translit() -> None:
    """Roman script. Mutation: send ``transcribe`` for ``hinglish`` -> red."""
    form, _ = _sarvam("hinglish")
    assert form["mode"] == b"translit"
    assert form["language_code"] == b"hi-IN"


INDIC = ["hi-IN", "ta-IN", "te-IN", "bn-IN", "mr-IN", "kn-IN", "ml-IN", "gu-IN", "pa-IN"]


@pytest.mark.parametrize("model", ["sarvam/saaras:v4/codemix", "sarvam/saaras:v3/translit",
                                   "sarvam/saaras:v4/translit", "sarvam/saaras:v4"])
@pytest.mark.parametrize("code", INDIC)
def test_every_indic_code_sends_transcribe_whatever_the_id_mode(code: str, model: str) -> None:
    """A ``translit`` or ``codemix`` id would give Roman letters. The hint wins.

    Mutation: keep the id mode for a Tamil hint -> ``translit`` -> red."""
    form, _ = _sarvam(code, model=model)
    assert form["language_code"] == code.encode()
    assert form["mode"] == b"transcribe"


@pytest.mark.parametrize(("model", "mode"), [
    ("sarvam/saaras:v4/codemix", b"codemix"), ("sarvam/saaras:v3/translit", b"translit")])
def test_english_keeps_the_id_mode(model: str, mode: bytes) -> None:
    form, _ = _sarvam("en-IN", model=model)
    assert form["language_code"] == b"en-IN"
    assert form["mode"] == mode


@pytest.mark.parametrize("model", ["sarvam/saaras:v4/codemix", "sarvam/saaras:v3/translit"])
def test_hinglish_forces_translit_on_any_id(model: str) -> None:
    form, _ = _sarvam("hinglish", model=model)
    assert form["mode"] == b"translit"
    assert form["language_code"] == b"hi-IN"


def test_sarvam_returns_the_detected_code() -> None:
    """VLANG-3. The first code that a part reports stands for the clip."""
    _, result = _sarvam("auto")
    assert result.language == "hi-IN"
    assert result.text == "mera phone"


def test_sarvam_drops_a_detected_value_that_is_not_a_code() -> None:
    _, result = _sarvam("auto", body={"transcript": "x", "language_code": "my secret words"})
    assert result.language is None
    _, none = _sarvam("auto", body={"transcript": "x"})
    assert none.language is None


def test_sarvam_takes_the_first_code_of_a_long_clip() -> None:
    vendor = _Vendor({})
    answers = iter([
        {"transcript": "a", "language_code": "ta-IN"},
        {"transcript": "b", "language_code": "hi-IN"},
    ])

    def _answer(request: httpx.Request) -> httpx.Response:
        vendor.requests.append(request)
        return httpx.Response(200, json=next(answers))

    handler = stt_sarvam.SarvamHandler(transport=httpx.MockTransport(_answer))
    payload = TranscribePayload(model="sarvam/saaras:v4/codemix", audio=_wav(35),
                                filename="clip.wav", api_key=KEY)
    result = asyncio.run(handler.call("transcribe", payload))
    assert len(vendor.requests) == 2
    assert result.language == "ta-IN"
    assert result.text == "a b"


def _assembly(hint: str | None, model: str = "assemblyai/universal-3-5-pro/en"):
    vendor = _Vendor({"text": "mera phone", "audio_duration_ms": 2000})
    payload = TranscribePayload(model=model, audio=_wav(), filename="clip.wav",
                                api_key=KEY, language=hint)
    handler = stt_assemblyai.AssemblyAIHandler(transport=vendor.transport())
    asyncio.run(handler.call("transcribe", payload))
    [request] = vendor.requests
    return _form(request)


def test_assemblyai_takes_a_code_where_the_model_has_it() -> None:
    assert b'"language_codes": ["hi"]' in _assembly("hi-IN")["config"]
    # hinglish is NOT sent: hi,en writes English speech in Devanagari.
    assert b'"language_codes": ["en"]' in _assembly("hinglish")["config"]
    assert b'"language_codes": ["mr"]' in _assembly("mr-IN")["config"]


def test_assemblyai_is_unchanged_for_auto_and_for_a_code_it_lacks() -> None:
    """A code the vendor list lacks would be a 400, and a 400 stops the chain.

    Mutation: send ``ta`` -> the config holds it -> red."""
    for hint in (None, "auto", "ta-IN", "te-IN", "pa-IN"):
        assert b'"language_codes": ["en"]' in _assembly(hint)["config"]
    assert "config" not in _assembly("ta-IN", model="assemblyai/universal-3-5-pro")


def test_litellm_and_whisper_take_a_two_letter_language() -> None:
    assert voice_language.whisper_language("hi-IN") == "hi"
    # hinglish gets no Whisper language: it would write Devanagari.
    assert voice_language.whisper_language("hinglish") is None
    assert voice_language.whisper_language("ta-IN") == "ta"
    assert voice_language.whisper_language("auto") is None
    assert voice_language.whisper_language(None) is None


def test_whisper_names_map_to_codes_and_unknown_names_drop() -> None:
    f = voice_language.whisper_name_code
    assert f("hindi") == "hi"
    assert f(" English ") == "en"
    assert f("klingon") is None
    assert f(None) is None
    assert f({"x": 1}) is None


def test_the_door_builds_each_outgoing_call_with_the_hint() -> None:
    """``_transcribe_kwargs``: a native step gets the hint in its payload, and a
    litellm step gets ``language``. ``auto`` adds nothing to a litellm step."""
    from customer_console import main
    from customer_console import router as router_mod
    from customer_console.router import ResolvedTier

    cred = router_mod.Credential(secret=KEY, api_base=None, byok=False) \
        if hasattr(router_mod, "Credential") else None
    assert cred is not None

    def build(model: str, invocation: str, hint: str | None) -> dict:
        step = ResolvedTier(tier="tier-stt", model=model, task="transcribe", rank=1)
        return main._transcribe_kwargs(
            step, cred=cred, invocation=invocation, audio=_wav(), filename="clip.wav",
            org_id="org", request_id="req", language=hint)

    native = build("sarvam/saaras:v4/codemix", "native_sarvam", "hi-IN")
    assert native["payload"].language == "hi-IN"
    lite = build("groq/whisper-large-v3-turbo", "atranscription", "hi-IN")
    assert lite["language"] == "hi"
    assert "language" not in build("groq/whisper-large-v3-turbo", "atranscription", "hinglish")
    assert "language" not in build("groq/whisper-large-v3-turbo", "atranscription", "auto")
    assert "language" not in build("groq/whisper-large-v3-turbo", "atranscription", None)
