"""A fake mail provider behind the owned fetch of an attachment, and behind a
send, a forward and a draft save (EM-T4a-4).

Each one loads the provider inside a session, and it signs in with no session
open. So a test replaces the loader and not ``provider_session``.
"""
from __future__ import annotations

from typing import Any

from gateway.routes.email.automation import drafting
from gateway.routes.email.transport import attachments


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


def put_saver(monkeypatch: Any) -> None:
    """Give ``PUT /email/drafts`` the provider of the fake that stands for
    ``drafting.provider_session`` at the time of the save (slice 4b). The save
    loads its provider in a session and signs in with none open. The fake
    signs in and rotates no token: ``test_email_draft_save_no_session_r8``
    holds the real sign-in."""
    async def _load(db: Any, account_id: str, owner: str) -> tuple[Any, Any, str]:
        async with drafting.provider_session(db, owner, account_id=account_id) as sess:
            provider = sess.provider
            provider.authenticate = _signs_in
            provider.credentials_dirty = lambda: False
            return provider, None, getattr(sess, "owner_email", None) or ""

    monkeypatch.setattr(drafting, "_provider_for_account", _load)
