"""An IMAP reply names the RFC Message-ID, never the UID (task 4965).

``POST /email/send`` resolves the mail that a reply answers to its provider id
and its thread id. For IMAP the provider id is the UID, and the thread id is
the Message-ID. The send put the UID into ``In-Reply-To`` and ``References``,
so the reply did not thread. The draft send passes the thread id for both.
All names are synthetic.
"""
from __future__ import annotations

from email import message_from_bytes
from typing import Any

import pytest
from email_ingestion.providers import imap as imap_mod
from email_ingestion.providers.imap import IMAPProvider

MID = "<parent-1@mail.example.test>"


async def _sent(monkeypatch: pytest.MonkeyPatch, **reply: Any) -> Any:
    """The MIME of one send, with the network part replaced."""
    sent: list[bytes] = []

    class _Smtp:
        def __init__(self, *_a: Any, **_kw: Any) -> None: ...
        def starttls(self) -> None: ...
        def login(self, *_a: Any) -> None: ...
        def quit(self) -> None: ...
        def send_message(self, msg: Any, **_kw: Any) -> dict:
            sent.append(msg.as_bytes())
            return {}

    monkeypatch.setattr(imap_mod, "pinned_public_address", lambda *_a: "203.0.113.5")
    monkeypatch.setattr(imap_mod, "_PinnedSMTP", _Smtp)
    provider = IMAPProvider({"smtp_host": "smtp.example.test", "smtp_port": 587,
                             "smtp_username": "m@example.test", "smtp_password": "x"})
    await provider.send_message(to=["a@example.test"], subject="Re: s",
                                body_text="b", **reply)
    return message_from_bytes(sent[0])


@pytest.mark.parametrize("uid", ["42", "Sent:42", "INBOX.Sent@old:42"])
async def test_the_send_route_args_give_the_message_id(monkeypatch, uid: str) -> None:
    mime = await _sent(monkeypatch, reply_to_message_id=uid, thread_id=MID)
    assert (mime["In-Reply-To"], mime["References"]) == (MID, MID)


async def test_the_draft_send_args_give_the_message_id(monkeypatch) -> None:
    mime = await _sent(monkeypatch, reply_to_message_id=MID, thread_id=MID)
    assert (mime["In-Reply-To"], mime["References"]) == (MID, MID)


async def test_a_bare_message_id_gets_its_brackets(monkeypatch) -> None:
    mime = await _sent(monkeypatch, reply_to_message_id="42",
                       thread_id="parent-1@mail.example.test")
    assert mime["In-Reply-To"] == MID


async def test_a_uid_alone_writes_no_header(monkeypatch) -> None:
    mime = await _sent(monkeypatch, reply_to_message_id="42", thread_id=None)
    assert mime["In-Reply-To"] is None and mime["References"] is None


@pytest.mark.parametrize(("thread_id", "want"), [(MID, MID), (None, None)])
async def test_a_draft_never_holds_the_uid(thread_id: str | None, want: str | None) -> None:
    appended: list[bytes] = []

    class _Imap:
        def append(self, _folder: str, _flags: str, _stamp: str, raw: bytes) -> tuple:
            appended.append(raw)
            return "OK", []

    provider = IMAPProvider({"imap_username": "m@example.test"})

    async def _get_imap() -> Any:
        return _Imap()

    provider._get_imap = _get_imap  # type: ignore[method-assign]
    await provider.create_draft(to=["a@example.test"], subject="Re: s", body_text="b",
                                reply_to_message_id="42", thread_id=thread_id)
    mime = message_from_bytes(appended[0])
    assert (mime["In-Reply-To"], mime["References"]) == (want, want)
