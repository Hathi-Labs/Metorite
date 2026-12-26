"""Task 6836: the voice-note button against a real Postgres (R8).

Spec: ``project-docs/specs/customer_console.md`` §6A.10d. For a closed
organization, and for no answer, nothing is downloaded, nothing is paid, and the
note stays ``pending``, so a later click can work.
"""
from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.whatsapp", reason="gateway not installed")

import acb_stt
from acb_common import get_run_context
from acb_stt import SttAccess

# The fixtures are used by name, so the import is load-bearing.
from tests.unit.test_h3_rls_promotion_rehearsal import _DB_GATE, app_engine, promoted  # noqa: F401
from tests.unit.test_wa_reauth_r8 import (  # noqa: F401
    _MEMBER,
    _NEW,
    _OTHER,
    _bound,
    _refused,
    _user,
    _voice,
    broker_on_promoted,
    granted,
    keys,
    meta,
    world,
)

pytestmark = _DB_GATE


@pytest.fixture()
def desk(world, monkeypatch):  # noqa: F811
    """One number with one waiting voice note, a fake vendor and a fake answer."""
    n = world.number(token=_NEW)
    message, media = n.message(kind="voice", media="audio/ogg")
    d = SimpleNamespace(n=n, message=message, media=media, meta=world.meta, p=world.p,
                        access=SttAccess.OPEN, asked=[], paid=0)

    async def _access() -> SttAccess:
        ctx = get_run_context()
        d.asked.append((ctx.get("user"), ctx.get("member_verified"), ctx.get("app"),
                        len(d.meta.requests)))
        return d.access

    class _Vendor:
        async def transcribe(self, *_: Any) -> Any:
            d.paid += 1
            return SimpleNamespace(text="ship the two boxes")

    async def _resolve() -> _Vendor:
        return _Vendor()

    async def _no_triage(*_: Any) -> None:
        return None

    from gateway.routes.whatsapp.automation import transcription

    monkeypatch.setattr(acb_stt, "stt_access", _access)
    monkeypatch.setattr(acb_stt, "resolve_stt_provider", _resolve)
    monkeypatch.setattr(transcription, "_reclassify", _no_triage)
    return d


async def _click(d: Any, email: str = _MEMBER) -> Any:
    from gateway.routes.whatsapp.automation.transcription import transcribe_voice_note

    return await _bound(d.p, d.n.org, lambda: transcribe_voice_note(
        d.message, user=_user(email, d.n.org)))


async def test_an_open_organization_gets_its_transcript(desk):
    assert (await _click(desk)).transcript_text == "ship the two boxes"
    assert desk.paid == 1 and _voice(desk.p, desk.media) == "done"
    # The owner of the number is bound as proven, before any download.
    assert desk.asked == [(_MEMBER, "1", "whatsapp", 0)]


@pytest.mark.parametrize("access,status,words", [
    (SttAccess.CLOSED, 403, "WORDS_ORG_CLOSED"), (SttAccess.UNKNOWN, 503, "WORDS_NOT_CHECKED")])
async def test_a_refusal_downloads_and_pays_nothing_and_keeps_the_note(
        desk, access, status, words):
    from gateway.routes.whatsapp.automation import transcription

    desk.access = access
    err = await _refused(_click(desk))
    assert (err.status_code, err.detail) == (status, getattr(transcription, words))
    assert desk.paid == 0 and desk.meta.requests == []
    assert _voice(desk.p, desk.media) == "pending"
    desk.access = SttAccess.OPEN
    assert (await _click(desk)).transcript_text and _voice(desk.p, desk.media) == "done"


async def test_the_note_of_another_member_stays_404_and_asks_nothing(desk):
    assert (await _refused(_click(desk, _OTHER))).status_code == 404
    assert desk.asked == [] and desk.meta.requests == []
