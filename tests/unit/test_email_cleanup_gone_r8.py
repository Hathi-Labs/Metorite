"""A provider 404 on a cleanup apply is tried once, never again (task 5596).

Production, 2026-12-05 and 2026-12-06: ``email.cleanup_apply_failed`` with
``Client error '404 Not Found'`` logged 12,206 times on one mailbox. The
provider answered 404 because the mail was gone there. The sweep counted a
failure, left the row in the inbox, and tried it again on each pass.

Task 5395 (PR 3923) made the sweep read a 404 as "gone": it moves the local
row to TRASH, so the row leaves the sweep scope. ``test_email_nul_byte_r8.py``
fences only the predicate ``_provider_says_gone``. This file fences the
behaviour that the predicate exists for: two sweep passes make ONE provider
call. Remove the gone branch of ``sweep_uncategorized`` and this test fails
with two calls.

It also fences the other side: a provider 500 stays a failure, the row stays
in the inbox, and the next pass tries it again.
"""
from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
httpx = pytest.importorskip("httpx")

from gateway.routes.email.automation import cleanup  # noqa: E402
from sqlalchemy import text  # noqa: E402

from tests.unit.test_email_history_extend_r8 import _ago, _box, _drop  # noqa: E402
from tests.unit.test_gmail_send_and_drafts import _as_member  # noqa: E402
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: E402,F401
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE


class _Provider:
    """A provider whose ``set_labels`` answers one HTTP status each call."""

    def __init__(self, status: int) -> None:
        self.status = status
        self.calls: list[str] = []

    async def authenticate(self) -> bool:
        return True

    async def set_labels(self, pmid: str, *, add: list[str],
                         remove: list[str]) -> None:
        self.calls.append(pmid)
        req = httpx.Request("POST", f"https://provider.test/messages/{pmid}")
        resp = httpx.Response(self.status, request=req)
        raise httpx.HTTPStatusError(
            f"Client error '{self.status}'", request=req, response=resp)


def _mail(m: SimpleNamespace, pid: str) -> None:
    with m.admin.begin() as c:
        c.execute(text(
            "INSERT INTO email_messages (account_id, provider_message_id, "
            "thread_id, folder, subject, from_address, to_addresses, "
            "received_at, organization_id) VALUES (CAST(:a AS uuid), :p, :t, "
            "'inbox', 'S', CAST(:f AS jsonb), '[]'::jsonb, :at, "
            "CAST(:o AS uuid))"),
            {"a": m.aid, "p": pid, "t": f"t-{pid}", "at": _ago(1),
             "o": m.org,
             "f": json.dumps({"name": "S", "email": "offers@gone-404.test"})})


def _folder(m: SimpleNamespace, pid: str) -> str:
    with m.admin.connect() as c:
        return c.execute(text(
            "SELECT folder FROM email_messages WHERE account_id = "
            "CAST(:a AS uuid) AND provider_message_id = :p"),
            {"a": m.aid, "p": pid}).scalar_one()


async def _two_passes(m: SimpleNamespace, provider: _Provider,
                      monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    async def _loaded(*_a: Any, **_kw: Any) -> tuple[Any, Any]:
        return provider, None

    monkeypatch.setattr(cleanup, "_sweep_provider", _loaded)
    # Every mail gets a verdict, so the test needs no label history.
    monkeypatch.setattr(cleanup, "_decide",
                        lambda *_a, **_kw: ("Marketing", "test"))
    out = []
    for _ in range(2):
        async with _as_member(m):
            out.append(await cleanup.sweep_uncategorized(
                m.aid, 100, dry_run=False, owner="t"))
    return out


async def test_a_provider_404_is_tried_once_and_never_again(
        promoted, app_engine, monkeypatch):  # noqa: F811
    m = _box(promoted, promoted.org_b)
    provider = _Provider(404)
    try:
        _mail(m, "gone-1")
        first, second = await _two_passes(m, provider, monkeypatch)
        assert "error" not in first, first
        assert provider.calls == ["gone-1"], (
            "a mail that the provider answered 404 for was tried again on "
            "the next pass: the sweep must record it as gone (task 5596)")
        assert first["gone"] == 1 and first["failed"] == 0, first
        assert second["scanned"] == 0 and second["failed"] == 0, second
        assert _folder(m, "gone-1").lower() == "trash"
    finally:
        _drop(m)


async def test_a_provider_500_stays_a_failure_and_is_tried_again(
        promoted, app_engine, monkeypatch):  # noqa: F811
    m = _box(promoted, promoted.org_b)
    provider = _Provider(500)
    try:
        _mail(m, "busy-1")
        first, second = await _two_passes(m, provider, monkeypatch)
        assert provider.calls == ["busy-1", "busy-1"]
        assert first["failed"] == 1 and first["gone"] == 0, first
        assert second["failed"] == 1, second
        assert _folder(m, "busy-1").lower() == "inbox"
    finally:
        _drop(m)
