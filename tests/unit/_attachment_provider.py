"""A fake mail provider behind the owned fetch of an attachment, and behind a
send, a forward and a draft save (EM-T4a-4).

Each one loads the provider inside a session, and it signs in with no session
open. So a test replaces the loader and not ``provider_session``.
"""
from __future__ import annotations

from typing import Any

import pytest
from gateway.routes.email import core
from gateway.routes.email.automation import draft_claim, drafting
from gateway.routes.email.transport import attachments

from tests.unit._email_fakes import bind_db

#: The real ones, before a test replaces them.
_REAL_SESSION, _REAL_LOAD = core.provider_session, core._provider_for_account

#: The fake session that stands for the provider of a draft route. ``drafting``
#: opens no ``provider_session`` since slice 5, so :func:`put_session` keeps it here.
draft_session: Any = core.provider_session


async def _signs_in() -> bool:
    return True


def _complete(provider: Any) -> Any:
    """*provider*, which signs in and rotates no token unless it says so."""
    for name, value in (("authenticate", _signs_in), ("credentials_dirty", lambda: False)):
        if not hasattr(provider, name):
            setattr(provider, name, value)
    return provider


def put_sender(monkeypatch: Any, module: Any, provider: Any, store: Any = None) -> None:
    """Give *provider* to ``POST /email/send`` or to ``POST /email/forward``.
    *module* is ``transport.send`` or ``transport.forward``. The sign-in and the
    token store are the real ``core.signed_in_provider``."""
    async def _load(_db: Any, _account_id: str, _owner: str) -> tuple[Any, Any, str]:
        return _complete(provider), store, "owner@example.com"

    monkeypatch.setattr(module, "_provider_for_account", _load)


def put_provider(monkeypatch: Any, provider: Any, store: Any = None) -> None:
    """Give *provider* to each owned fetch. It signs in and rotates no token,
    unless it says so itself."""
    _complete(provider)

    async def _load(*_a: Any, **_k: Any) -> tuple[Any, Any, str]:
        return provider, store, "owner@example.com"

    monkeypatch.setattr(attachments, "_provider_for_account", _load)
    monkeypatch.setattr(attachments, "_provider_for_account_any", _load)


def put_session(monkeypatch: Any, session: Any) -> None:
    """Give the draft routes the provider of the fake *session*, which has the
    shape of ``core.provider_session``. The send (slice 5) writes its claim
    through the session of ``drafting``, so a fake database answers it too."""
    import sys

    monkeypatch.setattr(sys.modules[__name__], "draft_session", session)
    monkeypatch.setattr(draft_claim, "_tenant_session",
                        lambda *a, **k: drafting._tenant_session(*a, **k))
    put_saver(monkeypatch)


def put_saver(monkeypatch: Any) -> None:
    """Give ``PUT /email/drafts`` the provider of the fake of
    :func:`put_session` at the time of the save (slice 4b). The save
    loads its provider in a session and signs in with none open. The fake
    signs in and rotates no token: ``test_email_draft_save_no_session_r8``
    holds the real sign-in.

    The seals and the Discard of a card (slice 4c-1) load the same way. The
    seal of the held card loads through ``core``, so a fake of
    ``core.provider_session`` stands for it, else the one of
    :func:`put_session`.

    The writer of the chat's reply draft (slice 4c-2) loads through ``drafting``
    too, by the mailbox or by the mail that it answers."""
    async def _from(session: Any, db: Any, account_id: str, owner: str) -> tuple[Any, Any, str]:
        async with session(db, owner, account_id=account_id) as sess:
            provider = sess.provider
            provider.authenticate = _signs_in
            provider.credentials_dirty = lambda: False
            return provider, None, getattr(sess, "owner_email", None) or ""

    async def _load(db: Any, account_id: str, owner: str) -> tuple[Any, Any, str]:
        return await _from(draft_session, db, account_id, owner)

    async def _load_mail(db: Any, message_id: str, owner: str) -> tuple[Any, Any, str, Any]:
        async with draft_session(db, owner, message_id=message_id) as sess:
            sess.provider.authenticate = _signs_in
            sess.provider.credentials_dirty = lambda: False
            return (sess.provider, sess.provider_message_id,
                    getattr(sess, "account_id", ""), None)

    async def _core_load(db: Any, account_id: str, owner: str) -> tuple[Any, Any, str]:
        for session in (core.provider_session, draft_session):
            if session is not _REAL_SESSION:
                return await _from(session, db, account_id, owner)
        return await _REAL_LOAD(db, account_id, owner)

    monkeypatch.setattr(drafting, "_provider_for_account", _load)
    monkeypatch.setattr(drafting, "_provider_for_message", _load_mail)
    monkeypatch.setattr(core, "_provider_for_account", _core_load)


def put_mailbox(monkeypatch: Any, session: Any) -> None:
    """Give a caller outside the mail package the provider of the fake *session*,
    which has the shape of ``core.provider_session`` (slice 6). The note dispatch
    and the reply to an invite read both loaders from ``core`` at the call. The
    fake signs in and rotates no token."""
    async def _load(db: Any, account_id: str, owner: str) -> tuple[Any, Any, str]:
        async with session(db, owner, account_id=account_id) as sess:
            return _complete(sess.provider), None, owner

    monkeypatch.setattr(core, "_provider_for_account", _load)


async def write_reply_draft(db: Any, provider: Any, account_id: str, **kw: Any) -> Any:
    """``drafting._upsert_reply_draft`` over a fake *db* and a fake *provider*.
    The writer opens its own sessions and loads its own provider (slice 4c-2)."""
    provider.authenticate = _signs_in
    provider.credentials_dirty = lambda: False

    async def _load(_db: Any, _aid: str, _owner: str) -> tuple[Any, Any, str]:
        return provider, None, ""

    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(drafting, "_tenant_session", bind_db(db))
        mp.setattr(drafting, "_provider_for_account", _load)
        return await drafting._upsert_reply_draft("owner@example.com", account_id, **kw)
