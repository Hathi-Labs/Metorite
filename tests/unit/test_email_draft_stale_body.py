"""Task 6416 — a draft edited in Outlook kept and sent its OLD stored body.

``gateway/routes/email/draft_body.py`` holds the cause and the fix. With
``EMAIL_DRAFT_STALE_BODY_ORGS`` on, ``GET /email/drafts/seal``, a
``POST /email/drafts/send`` that uses the body (a signed send, or ``expect``
from a chat card) and the held card (``held_card.seal_of``) read the body of
the draft live, and use it in memory. A failed read answers 502, and the send
writes nothing over the provider draft. The sync is as on main.

🔴 No route writes ``email_messages`` for it (fix round 1, P0). A row lock in
the send transaction made ``_commit_draft_move`` wait for ever in its second
session, and held the lock across the provider calls.

R7 fences named here:

* ``draft-stale-flag`` (:class:`TestTheFlag`). The reader fails closed.
* ``draft-stale-routes`` (:class:`TestTheSeal`, :class:`TestTheSend`, R8).
  The real routes and the real SQL under FORCE RLS, with an Outlook fake.
  No ``UPDATE email_messages`` runs, and a send whose update gives a new id
  ends (a hang guard).
* ``draft-stale-held`` (:class:`TestTheHeldCard`). The card and the send
  seal the same pair, so a held send and a schedule go once with no 409.
* ``draft-stale-narrow`` (:class:`TestTheNarrowedHeldSend`, R8, fix round 2).
  A held send with an unticked person saves the live text that the card
  sealed, for Gmail and for Outlook, and never the stored text.

Run (real Postgres)::

    export METORITE_SCRATCH_SLOT=17 && eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_email_draft_stale_body.py -v -rs
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import uuid
from contextlib import asynccontextmanager
from types import SimpleNamespace
from typing import Any

import pytest
from acb_common.db import bind_tenant, release_tenant
from acb_common.settings import get_settings
from fastapi import BackgroundTasks, HTTPException
from gateway.routes.email import draft_body
from gateway.routes.email.automation import drafting
from sqlalchemy import text

from tests.unit import _held_card_fakes as F
from tests.unit._draft_send_lock import draft_lock_answer

# ``gmail``, ``outlook``, ``promoted``, ``app_engine`` and ``fake`` are
# fixtures, used by name.
from tests.unit.test_email_drafts_keep_html import (  # noqa: F401
    SIG,
    SIG_TEXT,
    _as_member,
    _parts,
    _row,
    _send,
    _sign,
    app_engine,
    fake,
    gmail,
    outlook,
    promoted,
)
from tests.unit.test_gmail_send_and_drafts import RAVI, _decode, _statements
from tests.unit.test_h3_rls_promotion_rehearsal import _DB_GATE

ORG = "33333333-3333-4333-8333-333333333333"
STALE = "The old text that Metorite wrote."
LIVE_HTML = "<p>The text after the edit in Outlook.</p>"
LIVE_TEXT = "The text after the edit in Outlook."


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


def _live(m: Any, *, fails: bool = False, imap: bool = False, new_id: str = "") -> None:
    """Each provider of the box answers its live read as asked."""
    original = drafting.provider_session

    async def _read(_pmid: str) -> Any:
        if fails:
            raise RuntimeError("the read failed")
        return SimpleNamespace(body_text="", body_html=LIVE_HTML)

    @asynccontextmanager
    async def _session(*a: Any, **kw: Any) -> Any:
        async with original(*a, **kw) as sess:
            sess.provider.get_message_body.side_effect = _read
            if imap:
                sess.provider.READS_CHECK_STORED_MAIL = True
            if new_id:  # Gmail gives the draft a new id at each update
                sess.provider.update_draft.return_value = new_id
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
    async def test_the_card_shows_the_live_text_and_writes_no_row(self, box, monkeypatch) -> None:
        _flag(monkeypatch, "*")
        _live(box)
        local = _seed(box, STALE)

        async with _as_member(box), _statements("UPDATE email_messages") as seen:
            card = await drafting.draft_seal(account_id=box.aid, draft_id=local, user=box.me)

        assert card["body_text"] == LIVE_TEXT
        # The GET writes no row: the open refreshes the stored body.
        assert seen == []
        assert _row(box.admin, local).body_text == STALE
        # One read: the seal folds the read of the card.
        assert box.providers[0].get_message_body.await_count == 1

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

        req = drafting.DraftSendRequest(account_id=box.aid, draft_id=local)
        async with _as_member(box), _statements("UPDATE email_messages") as seen:
            sent = await drafting.send_draft_endpoint(req, BackgroundTasks(), user=box.me)

        assert sent == {"sent": True}
        assert seen == [], "the send wrote the row inside its transaction"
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

    async def test_a_send_whose_update_gives_a_new_id_ends(self, box, monkeypatch) -> None:
        """P0 of fix round 1. The update of a Gmail draft gives a new id, and
        ``_commit_draft_move`` moves the row from a second session. A row lock
        of the send would make it wait for ever. ``wait_for`` is a hang guard
        only: the send ends at once, or the lock is back."""
        _flag(monkeypatch, "*")
        _sign(box, SIG)
        _live(box, new_id="AAMk-2")
        local = _seed(box, STALE)

        sent = await asyncio.wait_for(_send(box, local), timeout=30)

        assert sent == {"sent": True}
        [provider] = box.providers
        provider.send_draft.assert_awaited_once_with("AAMk-2")
        assert LIVE_TEXT in provider.update_draft.await_args.kwargs["body_text"]
        assert _row(box.admin, local) is None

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


# ── 3. The held card (fix round 1, P1), hermetic ────────────────────────────

HELD_STALE = "Hi Kim,\n\nThe old quote."
HELD_LIVE = "Hi Kim,\n\nThe new quote from Outlook."
HELD_SIG = "Jane | Acme"


class _HeldProvider:
    def __init__(self, *, fails: bool = False) -> None:
        self.fails = fails
        self.reads = 0
        self.sent: list[str] = []
        self.updated: list[dict[str, Any]] = []

    async def get_message_body(self, _pmid: str) -> Any:
        self.reads += 1
        if self.fails:
            raise RuntimeError("down")
        return SimpleNamespace(body_text=HELD_LIVE, body_html="")

    async def get_draft_recipients(self, _pmid: str) -> dict[str, list[str]]:
        return {"to": [F.KNOWN], "cc": [], "bcc": []}

    async def send_draft(self, pmid: str) -> None:
        self.sent.append(pmid)

    async def update_draft(self, *_a: Any, **k: Any) -> str:
        self.updated.append(k)
        return "pm-1"


class _HeldDb:
    """One session for each block: the draft row, a signature, and a record
    of each statement."""

    def __init__(self, sql: list[str]) -> None:
        self.sql = sql

    async def execute(self, stmt: Any, _params: Any = None) -> Any:
        q = " ".join(str(stmt).split())
        self.sql.append(q)
        if (lock := draft_lock_answer(stmt)) is not None:
            return lock
        if "FROM email_assistant_settings" in q:
            return SimpleNamespace(fetchone=lambda: SimpleNamespace(signature=HELD_SIG))
        if q.startswith("DELETE"):
            return SimpleNamespace(fetchone=lambda: None)
        row = SimpleNamespace(
            provider_message_id="pm-1",
            subject="Quote",
            body_text=HELD_STALE,
            to_addresses=[{"email": F.KNOWN}],
            cc_addresses=[],
            bcc_addresses=[],
            thread_id=None,
            internet_message_id=None,
            thread_refs=None,
            has_attachments=False,
        )
        return SimpleNamespace(fetchone=lambda: row)


@pytest.fixture()
def held(monkeypatch):
    from gateway.routes.email import core
    from gateway.routes.email.automation import held_card as hc

    sql: list[str] = []
    world = SimpleNamespace(provider=_HeldProvider(), sql=sql, scheduled=[], hc=hc)

    @contextlib.asynccontextmanager
    async def tenant() -> Any:
        yield _HeldDb(sql)

    @contextlib.asynccontextmanager
    async def provider_session(*_a: Any, **_k: Any) -> Any:
        yield SimpleNamespace(provider=world.provider)

    async def owner(*_a: Any, **_k: Any) -> None:
        return None

    async def schedule(req: Any, _user: Any) -> Any:
        world.scheduled.append(req)
        return SimpleNamespace(id="s-1", send_at=req.send_at)

    from gateway.routes.email.automation import send_later

    monkeypatch.setattr(drafting, "_tenant_session", tenant)
    monkeypatch.setattr(drafting, "provider_session", provider_session)
    monkeypatch.setattr(drafting, "_assert_account_owner", owner)
    monkeypatch.setattr(hc, "_tenant_session", tenant)
    monkeypatch.setattr(core, "provider_session", provider_session)
    monkeypatch.setattr(send_later, "schedule_draft", schedule)
    return world


_USER = SimpleNamespace(email=F.MEMBER, organization_id=None)
_HELD = {"to": [F.KNOWN], "cc": [], "bcc": []}


async def _held_act(world: Any, kind: str = "draft") -> dict[str, Any]:
    """The card records its seal, then the member ticks every row."""
    seal = await world.hc.seal_of(F.MEMBER, F.BOX, F.DRAFT)
    rec = {
        "kind": kind,
        "account_id": F.BOX,
        "draft_id": F.DRAFT,
        "held": _HELD,
        "seal": seal,
        "send_at": "2026-12-23T09:00:00+00:00",
    }
    return await world.hc._act_draft(
        rec, dict(_HELD), SimpleNamespace(add_task=lambda *a, **k: None), _USER
    )


class TestTheHeldCard:
    async def test_the_card_shows_and_seals_the_live_text(self, held, monkeypatch) -> None:
        _flag(monkeypatch, "*")
        req = SimpleNamespace(account_id=F.BOX, draft_id=F.DRAFT)

        seal, text_ = await held.hc._live_seal(F.MEMBER, req, _USER)

        assert text_ == HELD_LIVE
        assert seal == await held.hc.seal_of(F.MEMBER, F.BOX, F.DRAFT)
        assert held.provider.reads == 2
        _flag(monkeypatch, "")
        assert await held.hc._live_seal(F.MEMBER, req, _USER) == (None, "")

    async def test_a_held_send_goes_once_with_the_live_text(self, held, monkeypatch) -> None:
        _flag(monkeypatch, "*")

        assert (await _held_act(held))["action"] == "send"

        assert held.provider.sent == ["pm-1"]
        [update] = held.provider.updated
        assert "new quote" in update["body_text"] and "old quote" not in update["body_text"]
        assert not [q for q in held.sql if q.startswith("UPDATE email_messages")]

    async def test_a_held_schedule_fires_once_with_no_409(self, held, monkeypatch) -> None:
        _flag(monkeypatch, "*")

        assert (await _held_act(held, kind="schedule"))["action"] == "schedule"
        [req] = held.scheduled
        # The fire of the schedule runs the one draft send, with the stored expect.
        await drafting.send_draft_endpoint(
            drafting.DraftSendRequest(account_id=F.BOX, draft_id=F.DRAFT, expect=req.expect),
            SimpleNamespace(add_task=lambda *a, **k: None),
            user=_USER,
        )

        assert held.provider.sent == ["pm-1"]
        assert "new quote" in held.provider.updated[0]["body_text"]

    async def test_the_flag_off_is_main(self, held, monkeypatch) -> None:
        """Main seals the stored text and the live text, and the signed send
        writes the stored text over the edit."""
        _flag(monkeypatch, "")

        await _held_act(held)

        assert held.provider.sent == ["pm-1"]
        assert "old quote" in held.provider.updated[0]["body_text"]

    async def test_a_failed_read_at_the_send_writes_nothing(self, held, monkeypatch) -> None:
        _flag(monkeypatch, "*")
        seal = await held.hc.seal_of(F.MEMBER, F.BOX, F.DRAFT)
        held.provider.fails = True
        rec = {
            "kind": "draft",
            "account_id": F.BOX,
            "draft_id": F.DRAFT,
            "held": _HELD,
            "seal": seal,
        }

        with pytest.raises(HTTPException) as caught:
            await held.hc._act_draft(
                rec, dict(_HELD), SimpleNamespace(add_task=lambda *a, **k: None), _USER
            )

        assert caught.value.status_code == 502
        assert held.provider.sent == [] and held.provider.updated == []


# ── 4. R8: a held send with an unticked person (fix round 2) ────────────────

LEE = "lee@contoso-em-g3a.test"
_NARROW_HELD = {"to": [RAVI], "cc": [LEE], "bcc": []}
_NARROW_TICKED = {"to": [RAVI], "cc": [], "bcc": []}


def _seed_narrow(m: Any, pmid: str) -> str:
    with m.admin.begin() as c:
        return str(
            c.execute(
                text(
                    "INSERT INTO email_messages (account_id, provider_message_id, "
                    "thread_id, folder, subject, body_text, body_html, from_address, "
                    "to_addresses, cc_addresses, organization_id) VALUES "
                    "(CAST(:a AS uuid), :p, 't-c', 'drafts', 'Quote', :bt, NULL, "
                    "'{}'::jsonb, CAST(:to AS jsonb), CAST(:cc AS jsonb), "
                    "CAST(:o AS uuid)) RETURNING id::text"
                ),
                {
                    "a": m.aid,
                    "p": pmid,
                    "bt": STALE,
                    "o": m.org,
                    "to": json.dumps([{"name": "", "email": RAVI}]),
                    "cc": json.dumps([{"name": "", "email": LEE}]),
                },
            ).scalar_one()
        )


def _gmail_live_draft() -> bytes:
    """The draft after the member edited it in Gmail web: the live text."""
    from email.mime.text import MIMEText

    mail = MIMEText(LIVE_TEXT, "plain", "utf-8")
    mail["To"], mail["Cc"], mail["Subject"] = RAVI, LEE, "Quote"
    return mail.as_bytes()


#: What the fake ``get_full_body`` answers. On main it is a live read too, so
#: this marks only WHICH text the narrowing saved.
FULL_BODY = "The text of the full-body route."


def _full_body_calls(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Each ``get_full_body`` of the narrowing."""
    from gateway.routes.email.transport import messages

    calls: list[str] = []

    async def _full(message_id: str, _user: Any) -> dict[str, Any]:
        calls.append(message_id)
        return {"body_text": FULL_BODY}

    monkeypatch.setattr(messages, "get_full_body", _full)
    return calls


async def _held_narrow_send(m: Any, local: str, monkeypatch: pytest.MonkeyPatch) -> Any:
    """The card sealed the draft, then the member unticked Lee."""
    from gateway.routes.email import core
    from gateway.routes.email.automation import held_card as hc

    monkeypatch.setattr(core, "provider_session", drafting.provider_session)
    async with _as_member(m):
        seal = await hc.seal_of(m.owner, m.aid, local)
        rec = {
            "kind": "draft",
            "account_id": m.aid,
            "draft_id": local,
            "held": _NARROW_HELD,
            "seal": seal,
        }
        return await asyncio.wait_for(
            hc._act_draft(rec, dict(_NARROW_TICKED), BackgroundTasks(), m.me), timeout=30
        )


def _gmail_texts(m: Any) -> list[str]:
    """The text of each draft that the fake Gmail saved."""
    return [_parts(_decode(b["message"]["raw"]))[0] for b in m.fake.saved]


@pytest.fixture()
def gbox(gmail):  # noqa: F811
    return gmail


@_DB_GATE
class TestTheNarrowedHeldSend:
    async def test_gmail_saves_and_sends_the_live_text(self, gbox, monkeypatch) -> None:
        _flag(monkeypatch, "*")
        gbox.fake.add_raw_draft("r-c", "m-c", _gmail_live_draft(), thread="t-c")
        local = _seed_narrow(gbox, "m-c")
        calls = _full_body_calls(monkeypatch)

        assert (await _held_narrow_send(gbox, local, monkeypatch))["action"] == "send"

        texts = _gmail_texts(gbox)
        assert texts and all(LIVE_TEXT in t and STALE not in t for t in texts)
        assert not any(FULL_BODY in t for t in texts)
        assert gbox.fake.sent_drafts == ["r-c"]
        # The narrowing reuses the read of the seal check.
        assert calls == []

    async def test_gmail_flag_off_is_main(self, gbox, monkeypatch) -> None:
        _flag(monkeypatch, "")
        gbox.fake.add_raw_draft("r-c", "m-c", _gmail_live_draft(), thread="t-c")
        local = _seed_narrow(gbox, "m-c")
        calls = _full_body_calls(monkeypatch)

        await _held_narrow_send(gbox, local, monkeypatch)

        assert calls == [local]
        assert any(FULL_BODY in t for t in _gmail_texts(gbox))
        assert gbox.fake.sent_drafts == ["r-c"]

    async def test_outlook_keeps_and_signs_the_live_text(self, box, monkeypatch) -> None:
        _flag(monkeypatch, "*")
        _sign(box, SIG)
        _live(box)
        local = _seed_narrow(box, "AAMk-1")
        calls = _full_body_calls(monkeypatch)

        assert (await _held_narrow_send(box, local, monkeypatch))["action"] == "send"

        texts = [p.update_draft.await_args_list for p in box.providers]
        bodies = [c.kwargs.get("body_text") for calls_ in texts for c in calls_]
        assert bodies and all(b is None or (LIVE_TEXT in b and STALE not in b) for b in bodies)
        assert any(b and SIG_TEXT in b for b in bodies)
        assert sum(p.send_draft.await_count for p in box.providers) == 1
        assert calls == []
