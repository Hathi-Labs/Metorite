"""A fake mail provider behind the owned fetch of an attachment (EM-T4a-4).

The fetch loads the provider inside its session, and it signs in with no
session open. So a test replaces the two loaders and not ``provider_session``.
"""
from __future__ import annotations

from typing import Any

from gateway.routes.email.transport import attachments


async def _signs_in() -> bool:
    return True


def put_provider(monkeypatch: Any, provider: Any, store: Any = None) -> None:
    """Give *provider* to each owned fetch. It signs in and rotates no token,
    unless it says so itself."""
    for name, value in (("authenticate", _signs_in), ("credentials_dirty", lambda: False)):
        if not hasattr(provider, name):
            setattr(provider, name, value)

    async def _load(*_a: Any, **_k: Any) -> tuple[Any, Any, str]:
        return provider, store, "owner@example.com"

    monkeypatch.setattr(attachments, "_provider_for_account", _load)
    monkeypatch.setattr(attachments, "_provider_for_account_any", _load)
