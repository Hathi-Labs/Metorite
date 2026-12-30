"""Task 6836: speech-to-text asks the Console before it spends.

Spec: ``project-docs/specs/customer_console.md`` §6A.10d.

* ``stt-gate-answers``: only a 200 with ``use_ai`` true opens the gate, and only
  the Console's fixed lifecycle 403 closes it. Each other answer is "unknown".
* ``stt-gate-request``: the question carries the proven member and no body.
* ``stt-gate-unwired``: a box with no Console opens the gate only in dev.
* ``stt-gate-callers``: a function that starts a paid speech call asks the gate,
  or a named row below says who asks for it, or which slice will.
"""
from __future__ import annotations

import ast
from pathlib import Path

import httpx
import pytest
from acb_auth import console_resolve
from acb_common import get_settings, job_member_scope
from acb_stt import SttAccess, stt_access

from tests.unit.test_console_resolve_transcribe import DEPLOYMENT_KEY, MEMBER, ORG_KEY, _wire

_REPO = Path(__file__).resolve().parents[2]

_GW = "apps/services/gateway/gateway/routes"
_VOICE = f"{_GW}/whatsapp/automation/transcription.py"

#: The names that start a paid speech call of the platform.
SPENDERS = {
    "resolve_stt_provider", "LiteLLMSTT", "AssemblyAISTT", "transcribe_message",
    "_transcribe_in_session", "InboxVoiceTranscriber",
    "_issue_live_token", "_mint_assemblyai_token", "_mint_ephemeral_key",
}
#: The names that ask the gate.
ASKERS = {
    "stt_access", "_refuse_a_closed_org", "refuse_a_closed_recording", "refuse_closed_captions",
}

#: Functions that reach a spender through a caller that asked already.
ASKED_BY_THE_CALLER = {
    (_VOICE, "transcribe_message"): "the button and transcribe_pending ask first",
    (_VOICE, "_transcribe_in_session"): "transcribe_voice_note asks first",
}
#: The live captions. The bot route takes no meeting, so it cannot ask by itself. The
#: worker asks read_live_wanted first, and a failed question still streams (§6A.10d).
ASKED_BY_THE_CALLER[(f"{_GW}/notes/live.py", "_issue_live_token")] = (
    "live_token asks first. For the bot, see bot_live_token")
ASKED_BY_THE_CALLER[(f"{_GW}/notes/live.py", "bot_live_token")] = (
    "the worker asks read_live_wanted first. Fence: test_notes_stt_gate_r8.py")
#: Functions that spend and do not ask yet. Remove a row when its slice lands.
NOT_YET = {
    (f"{_GW}/whatsapp_channel/readback.py", "transcribe"):
        "no app code calls it yet. It asks when it gets a caller and a payer",
}
#: The seam itself.
_SEAM = "packages/acb_stt/acb_stt/"


@pytest.fixture(autouse=True)
def _fresh_settings():
    yield
    get_settings.cache_clear()


async def _ask() -> SttAccess:
    with job_member_scope(MEMBER, app="whatsapp", agent="whatsapp.automation"):
        return await stt_access()


@pytest.mark.parametrize("status,body,want", [
    (200, {"use_ai": True}, SttAccess.OPEN),
    (200, {"use_ai": "yes"}, SttAccess.UNKNOWN),
    (200, {}, SttAccess.UNKNOWN),
    (403, {"detail": "organization is suspended"}, SttAccess.CLOSED),
    (403, {"detail": "organization is cancelled"}, SttAccess.CLOSED),
    (403, {"detail": "organization is deleted"}, SttAccess.CLOSED),
    (403, {"detail": "deployment key lacks the serve capability"}, SttAccess.UNKNOWN),
    (403, {"detail": "no organization for this member"}, SttAccess.UNKNOWN),
    (403, "a page of a proxy", SttAccess.UNKNOWN),
    (400, {"detail": "organization is suspended"}, SttAccess.UNKNOWN),
    *[(s, {}, SttAccess.UNKNOWN) for s in (400, 401, 404, 408, 409, 429, 500, 502, 503)],
])
async def test_only_a_clear_answer_opens_or_closes(monkeypatch, status, body, want):
    fake = _wire(monkeypatch)
    fake.answers(status, body)
    assert await _ask() is want
    assert len(fake.requests) == 1


@pytest.mark.parametrize("exc", [httpx.ConnectTimeout("t"), httpx.ConnectError("c")])
async def test_no_answer_is_unknown(monkeypatch, exc):
    _wire(monkeypatch).explodes(exc)
    assert await _ask() is SttAccess.UNKNOWN


@pytest.mark.parametrize("deployment,key", [(False, ORG_KEY), (True, DEPLOYMENT_KEY)])
async def test_the_question_names_the_proven_member_and_holds_no_content(
        monkeypatch, deployment, key):
    fake = _wire(monkeypatch, org_key="" if deployment else ORG_KEY, deployment=deployment)
    fake.answers(200, {"use_ai": True})
    assert await _ask() is SttAccess.OPEN
    (sent,) = fake.requests
    assert (sent.method, sent.url.path, sent.content) == ("POST", "/v1/ai/allowed", b"")
    assert sent.headers["Authorization"] == f"Bearer {key}"
    assert sent.headers["X-CC-Member"] == MEMBER
    assert sent.headers["X-CC-Member-Proven"] == "1"
    assert fake.timeouts == [5.0]


async def test_a_member_that_is_not_proven_is_unknown_on_the_box_key(monkeypatch):
    from acb_common import bind_run_context, run_context_scope

    fake = _wire(monkeypatch, org_key="", deployment=True)
    with run_context_scope():
        bind_run_context(user=MEMBER)
        assert await stt_access() is SttAccess.UNKNOWN
    assert fake.requests == []


@pytest.mark.parametrize("dev,want", [(True, SttAccess.OPEN), (False, SttAccess.UNKNOWN)])
async def test_a_box_with_no_console_opens_only_in_dev(monkeypatch, dev, want):
    from acb_llm import routed

    monkeypatch.setattr(console_resolve, "router_is_wired", lambda: False)
    monkeypatch.setattr(routed, "direct_arm_allowed", lambda: dev)
    assert await _ask() is want


def _names(node: ast.AST) -> set[str]:
    """Each name that *node* reads. A name that is read counts, called or not,
    so ``run = resolve_stt_provider`` does not hide a spender."""
    return {getattr(n, "id", getattr(n, "attr", ""))
            for n in ast.walk(node) if isinstance(n, (ast.Name, ast.Attribute))}


def _bare_functions(source: str) -> list[str]:
    """The functions of *source* that reach a spender and ask nothing."""
    tree = ast.parse(source)
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            for a in node.names:
                assert a.name not in SPENDERS or a.asname is None, (
                    f"{a.name} is imported under another name, which hides it from this fence")
    functions = [n for n in ast.walk(tree)
                 if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
    inside = {id(x) for f in functions for x in ast.walk(f)}
    top = [n for n in ast.walk(tree) if id(n) not in inside
           and isinstance(n, (ast.Name, ast.Attribute))]
    bare = [f.name for f in functions if _names(f) & SPENDERS and not _names(f) & ASKERS]
    # A name of module level, such as ``run = resolve_stt_provider``, has no gate.
    return bare + ["<module>"] * any(_names(n) & SPENDERS for n in top)


def test_each_function_that_spends_asks_the_gate():
    found = set()
    for root in ("apps", "packages"):
        for path in (_REPO / root).rglob("*.py"):
            rel = path.relative_to(_REPO).as_posix()
            if rel.startswith(_SEAM) or "/.venv/" in rel or "/node_modules/" in rel:
                continue
            source = path.read_text(encoding="utf-8-sig")
            if any(name in source for name in SPENDERS):
                found |= {(rel, fn) for fn in _bare_functions(source)}
    assert found == set(ASKED_BY_THE_CALLER) | set(NOT_YET), (
        "a function starts a paid speech call and does not ask acb_stt.stt_access() first")


def test_the_fence_sees_a_second_function_and_a_new_name():
    asks = "async def a():\n    await stt_access()\n    await resolve_stt_provider()\n"
    assert _bare_functions(asks) == []
    assert _bare_functions(asks + "async def b():\n    await resolve_stt_provider()\n") == ["b"]
    assert _bare_functions("run = resolve_stt_provider\n") == ["<module>"]
    # The button passes only because it asks.
    voice = (_REPO / _VOICE).read_text(encoding="utf-8")
    ask = "    await _refuse_a_closed_org(message_id, user)\n"
    assert voice.count(ask) == 1 and "transcribe_voice_note" not in _bare_functions(voice)
    assert "transcribe_voice_note" in _bare_functions(voice.replace(ask, ""))
    # The loop passes only because it asks before each note (slice 1b).
    ask = "            access = await stt_access()\n        if access is not"
    assert voice.count(ask) == 1 and "transcribe_pending" not in _bare_functions(voice)
    assert "transcribe_pending" in _bare_functions(
        voice.replace(ask, "            access = None\n        if access is not"))
    with pytest.raises(AssertionError, match="another name"):
        _bare_functions("from acb_stt import resolve_stt_provider as r\n")
