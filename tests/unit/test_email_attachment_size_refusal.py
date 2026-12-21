"""Task 6227 PR A — a file over the size cap never invites the same call again.

The chat asked for one 15 MB file five times, because the refusal said "call
the tool once more". ``read_email_attachment`` now answers a 413 in its own
words, and ``tool_refusals`` gives a 413 of any tool a "do not call again".

Mutations: drop the 413 branch of ``read_email_attachment`` (the first test
fails), or drop the 413 row of ``tool_refusals._by_status`` (the last fails).
"""
from __future__ import annotations

import asyncio
import importlib.util
from pathlib import Path
from typing import Any

import pytest
from acb_common.tool_refusals import GatewayRefusal, RefusalVoice, refusal_text

REPO = Path(__file__).resolve().parents[2]
MAIL_ID = "44444444-4444-4444-8444-444444444444"
PDF_ID = "55555555-5555-4555-8555-555555555555"
SIZE = 41 * 1024 * 1024


@pytest.fixture(scope="module")
def ea():
    path = REPO / "apps" / "agents" / "agent-email-assistant" / "agents.py"
    spec = importlib.util.spec_from_file_location("ea_size_refusal", path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _wire(monkeypatch, ea, status: int, size: Any = SIZE) -> list[str]:
    calls: list[str] = []

    async def fake_get(path: str, params: Any = None) -> Any:
        return {"attachments": [{"id": PDF_ID, "filename": "HR Policy.pdf",
                                 "size_bytes": size}]}

    async def fake_request(method: str, path: str, **kw: Any) -> Any:
        calls.append(path)
        raise ea.GatewayError("refused", status, detail="This file is larger than 15 MB")

    monkeypatch.setattr(ea, "_get", fake_get)
    monkeypatch.setattr(ea, "_request", fake_request)
    return calls


def test_a_413_answers_in_our_words_and_asks_for_no_retry(monkeypatch, ea) -> None:
    calls = _wire(monkeypatch, ea, 413)
    out = asyncio.run(ea.read_email_attachment(MAIL_ID, PDF_ID))
    assert calls == [f"/email/attachments/{PDF_ID}/text"]
    assert "is too large for me to read (41.0 MB)" in out
    assert "Ask the member for the pages that matter, or a smaller copy." in out
    assert "Do not call read_email_attachment again for this file." in out
    assert "once more" not in out
    assert "Attach a smaller file" not in out


def test_a_413_with_no_stored_size_names_no_size(monkeypatch, ea) -> None:
    _wire(monkeypatch, ea, 413, size=None)
    out = asyncio.run(ea.read_email_attachment(MAIL_ID, PDF_ID))
    assert "is too large for me to read. Ask the member" in out


def test_another_refusal_still_raises(monkeypatch, ea) -> None:
    _wire(monkeypatch, ea, 502)
    with pytest.raises(GatewayRefusal):
        asyncio.run(ea.read_email_attachment(MAIL_ID, PDF_ID))


def test_the_shared_413_text_never_invites_the_same_call() -> None:
    exc = GatewayRefusal("too large", status=413, detail="too large")
    voice = RefusalVoice(app="email app", log_event="x", not_found_next="y")
    out = refusal_text(exc, voice)
    assert "(413)" in out
    assert "Do not call the tool again with the same input." in out
    assert "once more" not in out


def test_a_wrong_small_stored_size_names_no_size(monkeypatch, ea) -> None:
    """The stored size can be wrong. A size under the cap never shows."""
    _wire(monkeypatch, ea, 413, size=2 * 1024 * 1024)
    out = asyncio.run(ea.read_email_attachment(MAIL_ID, PDF_ID))
    assert "is too large for me to read. Ask the member" in out
    assert "MB" not in out


def test_the_agent_cap_is_the_gateway_cap(ea) -> None:
    from gateway.routes.email.transport.attachments import MAX_TEXT_INPUT_BYTES

    assert ea._TEXT_ROUTE_MAX_BYTES == MAX_TEXT_INPUT_BYTES
