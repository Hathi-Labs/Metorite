"""Task 6416 — a draft edited in Outlook kept and sent its OLD stored body.

``gateway/routes/email/draft_body.py`` holds the cause and the fix. With
``EMAIL_DRAFT_STALE_BODY_ORGS`` on, ``GET /email/drafts/seal`` and a
``POST /email/drafts/send`` that uses the body (a signed send, or ``expect``
from a chat card) read the body of the draft live, store it over the body
that they read (the ``:seen`` guard), and use it. A failed read answers 502,
and the send writes nothing over the provider draft. The sync is as on main.

R7 fences named here:

* ``draft-stale-flag`` (:class:`TestTheFlag`). The reader fails closed.
* ``draft-stale-routes`` (:class:`TestTheSeal`, :class:`TestTheSend`, R8).
  The real routes and the real SQL under FORCE RLS, with an Outlook fake.

Run (real Postgres)::

    export METORITE_SCRATCH_SLOT=17 && eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_email_draft_stale_body.py -v -rs
"""

from __future__ import annotations

import json
import uuid
from contextlib import asynccontextmanager
from types import SimpleNamespace
from typing import Any

import pytest
from acb_common.db import bind_tenant, release_tenant
from acb_common.settings import get_settings
from fastapi import HTTPException
from gateway.routes.email import draft_body
from gateway.routes.email.automation import drafting
from sqlalchemy import text

# ``outlook``, ``promoted``, ``app_engine`` and ``fake`` are
# fixtures, used by name.
from tests.unit.test_email_drafts_keep_html import (  # noqa: F401
    SIG,
    SIG_TEXT,
    _as_member,
    _row,
    _send,
    _sign,
    app_engine,
    fake,
    outlook,
    promoted,
)
from tests.unit.test_h3_rls_promotion_rehearsal import _DB_GATE

ORG = "33333333-3333-4333-8333-333333333333"
STALE = "The old text that Metorite wrote."
LIVE_HTML = "<p>The text after the edit in Outlook.</p>"
LIVE_TEXT = "The text after the edit in Outlook."
NEWER = "A newer save from the Email app."


def _flag(monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    monkeypatch.setattr(get_settings(), "email_draft_stale_body_orgs", value, raising=False)


# ── 1. The flag ─────────────────────────────────────────────────────────────


class TestTheFlag:
    def test_empty_is_off(self, monkeypatch) -> None:
        _flag(monkeypatch, "")
        assert draft_body.draft_stale_body_on(ORG) is False

    def test_star_is_on(self, monkeypatch) -> None:
        _flag(monkeypatch, "*")
        assert draft_body.draft_stale_body_on(None) is True

    def test_a_list_holds_its_org_only(self, monkeypatch) -> None:
        _flag(monkeypatch, ORG)
        assert draft_body.draft_stale_body_on(ORG) is True
        assert draft_body.draft_stale_body_on(str(uuid.uuid4())) is False

    def test_a_list_reads_the_bound_tenant(self, monkeypatch) -> None:
        _flag(monkeypatch, ORG)
        assert draft_body.draft_stale_body_on() is False
        token = bind_tenant(ORG)
        try:
            assert draft_body.draft_stale_body_on() is True
        finally:
            release_tenant(token)

    def test_a_fault_is_off(self, monkeypatch) -> None:
        def _boom() -> Any:
            raise RuntimeError("no settings")

        monkeypatch.setattr("acb_common.get_settings", _boom)
        assert draft_body.draft_stale_body_on(ORG) is False


# ── 2. R8: the seal and the send ────────────────────────────────────────────


def _seed(m: Any, body_text: str) -> str:
    with m.admin.begin() as c:
        return str(
            c.execute(
                text(
                    "INSERT INTO email_messages (account_id, provider_message_id, "
                    "thread_id, folder, subject, body_text, body_html, from_address, "
                    "to_addresses, organization_id) VALUES (CAST(:a AS uuid), 'AAMk-1', "
                    "'t-c', 'drafts', 'Quote', :bt, NULL, '{}'::jsonb, CAST(:to AS jsonb), "
                    "CAST(:o AS uuid)) RETURNING id::text"
                ),
                {
                    "a": m.aid,
                    "bt": body_text,
                    "o": m.org,
                    "to": json.dumps([{"name": "", "email": "ravi@em-g3a-f7.test"}]),
                },
            ).scalar_one()
        )


def _save_meanwhile(m: Any, local: str) -> None:
    """A save of the Email app that commits while the live read runs."""
    with m.admin.begin() as c:
        c.execute(
            text("UPDATE email_messages SET body_text = :b WHERE id = CAST(:i AS uuid)"),
            {"b": NEWER, "i": local},
        )


def _live(m: Any, *, fails: bool = False, imap: bool = False, during: Any = None) -> None:
    """Each provider of the box answers its live read as asked."""
    original = drafting.provider_session

    async def _read(_pmid: str) -> Any:
        if fails:
            raise RuntimeError("the read failed")
        if during is not None:
            during()
        return SimpleNamespace(body_text="", body_html=LIVE_HTML)

    @asynccontextmanager
    async def _session(*a: Any, **kw: Any) -> Any:
        async with original(*a, **kw) as sess:
            sess.provider.get_message_body.side_effect = _read
            if imap:
                sess.provider.READS_CHECK_STORED_MAIL = True
            yield sess

    m.monkeypatch.setattr(drafting, "provider_session", _session)


async def _seal(m: Any, local: str) -> dict[str, Any]:
    async with _as_member(m):
        return await drafting.draft_seal(account_id=m.aid, draft_id=local, user=m.me)


@pytest.fixture()
def box(outlook, monkeypatch):  # noqa: F811
    outlook.monkeypatch = monkeypatch
    return outlook


@_DB_GATE
class TestTheSeal:
    async def test_the_card_shows_the_live_text_and_the_row_follows(self, box, monkeypatch) -> None:
        _flag(monkeypatch, "*")
        _live(box)
        local = _seed(box, STALE)

        card = await _seal(box, local)

        assert card["body_text"] == LIVE_TEXT
        assert _row(box.admin, local).body_text == LIVE_TEXT
        # One read: the seal folds the read of the card.
        assert box.providers[0].get_message_body.await_count == 1

    async def test_a_save_meanwhile_keeps_the_newer_body(self, box, monkeypatch) -> None:
        _flag(monkeypatch, "*")
        local = _seed(box, STALE)
        _live(box, during=lambda: _save_meanwhile(box, local))

        with pytest.raises(HTTPException) as caught:
            await _seal(box, local)

        assert caught.value.status_code == 409
        assert _row(box.admin, local).body_text == NEWER

    async def test_a_failed_read_shows_nothing(self, box, monkeypatch) -> None:
        _flag(monkeypatch, "*")
        _live(box, fails=True)
        local = _seed(box, STALE)

        with pytest.raises(HTTPException) as caught:
            await _seal(box, local)

        assert caught.value.status_code == 502
        assert caught.value.detail == drafting.DRAFT_TEXT_READ_FAILED_DETAIL
        assert _row(box.admin, local).body_text == STALE

    async def test_the_flag_off_is_main(self, box, monkeypatch) -> None:
        _flag(monkeypatch, "")
        _live(box)
        local = _seed(box, STALE)

        card = await _seal(box, local)

        assert card["body_text"] == STALE
        assert _row(box.admin, local).body_text == STALE
        assert box.providers[0].get_message_body.await_count == 1


@_DB_GATE
class TestTheSend:
    async def test_a_signed_send_signs_the_live_text(self, box, monkeypatch) -> None:
        _flag(monkeypatch, "*")
        _sign(box, SIG)
        _live(box)
        local = _seed(box, STALE)

        assert await _send(box, local) == {"sent": True}

        [provider] = box.providers
        update = provider.update_draft.await_args.kwargs
        assert LIVE_TEXT in update["body_text"] and STALE not in update["body_text"]
        assert SIG_TEXT in update["body_text"]
        provider.send_draft.assert_awaited_once_with("AAMk-1")
        assert _row(box.admin, local) is None

    async def test_a_card_send_matches_the_live_seal(self, box, monkeypatch) -> None:
        """The card sealed the live text. The send checks that seal with its
        own one read, and signs the live text."""
        _flag(monkeypatch, "*")
        _sign(box, SIG)
        _live(box)
        local = _seed(box, STALE)
        card = await _seal(box, local)
        box.providers.clear()
        expect = {"to": ["ravi@em-g3a-f7.test"], "text_digest": card["text_digest"]}

        assert await _send(box, local, expect=expect) == {"sent": True}

        [provider] = box.providers
        assert provider.get_message_body.await_count == 1
        assert LIVE_TEXT in provider.update_draft.await_args.kwargs["body_text"]

    async def test_a_failed_read_refuses_and_writes_nothing(self, box, monkeypatch) -> None:
        _flag(monkeypatch, "*")
        _sign(box, SIG)
        _live(box, fails=True)
        local = _seed(box, STALE)

        with pytest.raises(HTTPException) as caught:
            await _send(box, local)

        assert caught.value.status_code == 502
        assert caught.value.detail == draft_body.DRAFT_BODY_UNREAD_DETAIL
        [provider] = box.providers
        provider.update_draft.assert_not_awaited()
        provider.send_draft.assert_not_awaited()
        assert _row(box.admin, local).body_text == STALE

    async def test_a_save_meanwhile_keeps_the_newer_body_and_sends_nothing(
        self, box, monkeypatch
    ) -> None:
        _flag(monkeypatch, "*")
        _sign(box, SIG)
        local = _seed(box, STALE)
        _live(box, during=lambda: _save_meanwhile(box, local))

        with pytest.raises(HTTPException) as caught:
            await _send(box, local)

        assert caught.value.status_code == 409
        [provider] = box.providers
        provider.update_draft.assert_not_awaited()
        provider.send_draft.assert_not_awaited()
        assert _row(box.admin, local).body_text == NEWER

    async def test_an_unsigned_send_makes_no_read(self, box, monkeypatch) -> None:
        """An unsigned send with no chat card writes no body: Outlook sends
        its own draft."""
        _flag(monkeypatch, "*")
        _live(box)
        local = _seed(box, STALE)

        await _send(box, local)

        [provider] = box.providers
        provider.get_message_body.assert_not_awaited()
        provider.update_draft.assert_not_awaited()
        provider.send_draft.assert_awaited_once_with("AAMk-1")

    async def test_imap_makes_no_read(self, box, monkeypatch) -> None:
        """IMAP checks each read of a UID, and its sync holds the body."""
        _flag(monkeypatch, "*")
        _sign(box, SIG)
        _live(box, imap=True)
        local = _seed(box, STALE)

        await _send(box, local)

        [provider] = box.providers
        provider.get_message_body.assert_not_awaited()
        assert STALE in provider.update_draft.await_args.kwargs["body_text"]

    async def test_the_flag_off_is_main(self, box, monkeypatch) -> None:
        """Main signs the stored text, so an edit in Outlook is lost."""
        _flag(monkeypatch, "")
        _sign(box, SIG)
        _live(box)
        local = _seed(box, STALE)

        await _send(box, local)

        [provider] = box.providers
        provider.get_message_body.assert_not_awaited()
        assert STALE in provider.update_draft.await_args.kwargs["body_text"]
