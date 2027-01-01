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
* ``draft-stale-outlook-html`` (:class:`TestRealOutlookBodies`, fix round 3).
  An Outlook on the web body and a desktop Outlook body give the card, the
  held card and a signed send the exact text with no CSS and no 422. A signed
  Outlook send with the flag off flattens the HTML to that text.
* ``draft-stale-outlook-keeps-html`` (:class:`TestOutlookKeepsItsHtml`, R8,
  task 6457). A signed send keeps the links and the formatting of an Outlook
  draft. The signature goes above the quote and inside the body.
* ``draft-stale-narrow`` (:class:`TestTheNarrowedHeldSend`, R8, fix round 2).
  A held send with an unticked person saves the live text that the card
  sealed, for Gmail and for Outlook, and never the stored text.
* ``draft-stale-one-signature`` (:class:`TestOneSignatureOnALiveSend` and
  the Gmail narrowing, R8, fix rounds 5 to 7). A live send of a signed draft, its retry after a failed
  send, a card send, the held card and its schedule carry one signature for
  an NBSP signature and a ``-- `` signature. With the flag off, the send is
  as on main.
* ``draft-stale-template-signature`` (:class:`TestOneTemplateSignature`, R8,
  task 6469). With ``EMAIL_SIGNATURE_TEMPLATES_ORGS`` on too, a live draft
  that holds the compact, the full or the stored form keeps that one form, on
  a send, a retry, a card send and a held send with an unticked person.
* ``draft-stale-source-lines`` (fix rounds 5 and 6). A source line end of
  desktop Outlook inside a paragraph is one space, and one beside the tag of
  a block element stays a line end. A ``<pre>`` part and a text body
  keep their lines, and the join is linear.

* ``draft-stale-reflowed-signature`` (:class:`TestOneReflowedSignature`, R8,
  task 6457). One signature also when the provider changed the white space of
  the signature, on an IMAP draft, and when Gmail wrote the text part again.

Run (real Postgres)::

    export METORITE_SCRATCH_SLOT=17 && eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_email_draft_stale_body.py -v -rs
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import time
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

from tests.unit import _attachment_provider
from tests.unit import _held_card_fakes as F
from tests.unit._attachment_provider import put_saver, put_session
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


#: A signature with NBSP, and one with the space of ``-- ``. The live text has
#: neither: ``visible_spacing`` makes NBSP a plain space and drops a line-end
#: space. So the dedupe of main found no signature and added a second one.
_SPACED_SIGS = pytest.mark.parametrize(
    "sig",
    [
        "<p>Asha&nbsp;|&nbsp;Contoso</p>",
        "-- \nAsha\nContoso",
        # Fix round 6: source lines after ``<br>``, and a wrapped line.
        "<p>John Smith<br>\nHead of Sales<br>\nContoso Ltd</p>",
        "<p>John Smith, Head of\nSales, Contoso</p>",
    ],
    ids=["nbsp", "dashdash", "br-lines", "wrapped"],
)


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


def _live(
    m: Any, *, fails: bool = False, imap: bool = False, new_id: str = "", html: str = LIVE_HTML
) -> None:
    """Each provider of the box answers its live read as asked."""
    original = _attachment_provider.draft_session

    async def _read(_pmid: str) -> Any:
        if fails:
            raise RuntimeError("the read failed")
        return SimpleNamespace(body_text="", body_html=html)

    @asynccontextmanager
    async def _session(*a: Any, **kw: Any) -> Any:
        async with original(*a, **kw) as sess:
            sess.provider.get_message_body.side_effect = _read
            if imap:
                sess.provider.READS_CHECK_STORED_MAIL = True
            if new_id:  # Gmail gives the draft a new id at each update
                sess.provider.update_draft.return_value = new_id
            yield sess

    put_session(m.monkeypatch, _session)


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
        self.html = ""
        self.fails = fails
        self.reads = 0
        self.sent: list[str] = []
        self.updated: list[dict[str, Any]] = []

    async def get_message_body(self, _pmid: str) -> Any:
        self.reads += 1
        if self.fails:
            raise RuntimeError("down")
        if self.html:
            return SimpleNamespace(body_text="", body_html=self.html)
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
    put_session(monkeypatch, provider_session)
    monkeypatch.setattr(drafting, "_assert_account_owner", owner)
    monkeypatch.setattr(hc, "_tenant_session", tenant)
    monkeypatch.setattr(core, "provider_session", provider_session)
    put_saver(monkeypatch)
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

    monkeypatch.setattr(core, "provider_session", _attachment_provider.draft_session)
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

    @_SPACED_SIGS
    async def test_gmail_signs_a_signed_draft_once(self, gbox, monkeypatch, sig) -> None:
        """Fix round 7: the Gmail draft holds the signature once. The save of
        the narrowing and the send each find it in the live text."""
        from email.mime.text import MIMEText

        from gateway.routes.email.signature import build_signed_bodies

        _flag(monkeypatch, "*")
        _sign(gbox, sig)
        signed = build_signed_bodies(sig, "Hi Ravi,\n\nThe price is 40.", None)[0]
        mail = MIMEText(signed, "plain", "utf-8")
        mail["To"], mail["Cc"], mail["Subject"] = RAVI, LEE, "Quote"
        gbox.fake.add_raw_draft("r-c", "m-c", mail.as_bytes(), thread="t-c")
        local = _seed_narrow(gbox, "m-c")
        _full_body_calls(monkeypatch)

        assert (await _held_narrow_send(gbox, local, monkeypatch))["action"] == "send"

        texts = _gmail_texts(gbox)
        assert texts and all(t.count("Contoso") == 1 for t in texts), texts
        assert gbox.fake.sent_drafts == ["r-c"]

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


# ── 5. Real Outlook bodies (fix round 3) ────────────────────────────────────

#: Outlook on the web: a ``<style>`` block in the head, ``<div>`` lines, a
#: ``<br>`` blank line, a link and ``\r\n`` line ends.
OUTLOOK_WEB = (
    '<html><head>\r\n<meta http-equiv="Content-Type" content="text/html; charset=utf-8">\r\n'
    '<style type="text/css" style="display:none;"> P {margin-top:0;margin-bottom:0;} </style>\r\n'
    '</head>\r\n<body dir="ltr">\r\n<div class="elementToProof" style="font-family: Aptos; '
    'font-size: 12pt; color: rgb(0, 0, 0);">\r\nHi Ravi,</div>\r\n'
    '<div class="elementToProof" style="font-family: Aptos;">\r\n<br>\r\n</div>\r\n'
    '<div class="elementToProof">\r\nPlease see <a href="https://example.com/plan" '
    'id="LPlnk">the plan</a> before Friday.</div>\r\n</body>\r\n</html>\r\n'
)
OUTLOOK_WEB_TEXT = "Hi Ravi,\n\nPlease see the plan before Friday."

#: Desktop Outlook: Word CSS in a comment, Office XML in a conditional
#: comment, ``<o:p>&nbsp;</o:p>`` blank lines, ``.&nbsp; `` and ``\r\n``.
OUTLOOK_DESKTOP = (
    '<html xmlns:v="urn:schemas-microsoft-com:vml" '
    'xmlns:o="urn:schemas-microsoft-com:office:office"><head>'
    '<meta http-equiv="Content-Type" content="text/html; charset=utf-8">'
    '<meta name="Generator" content="Microsoft Word 15 (filtered medium)">'
    "<style><!--\r\n/* Style Definitions */\r\np.MsoNormal, li.MsoNormal\r\n"
    "\t{margin:0cm;\r\n\tfont-size:11.0pt;}\r\n--></style>"
    '<!--[if gte mso 9]><xml>\r\n<o:shapedefaults v:ext="edit" spidmax="1026" />\r\n'
    "</xml><![endif]--></head>"
    '<body lang="EN-GB" link="#0563C1"><div class="WordSection1">\r\n'
    '<p class="MsoNormal">Hi Ravi,<o:p></o:p></p>\r\n'
    '<p class="MsoNormal"><o:p>&nbsp;</o:p></p>\r\n'
    '<p class="MsoNormal">The quote is attached.&nbsp; Call me on Friday.<o:p></o:p></p>\r\n'
    '<p class="MsoNormal"><o:p>&nbsp;</o:p></p>\r\n'
    '<p class="MsoNormal">Asha<o:p></o:p></p>\r\n</div>\r\n</body>\r\n</html>\r\n'
)
OUTLOOK_DESKTOP_TEXT = "Hi Ravi,\n\nThe quote is attached.  Call me on Friday.\n\nAsha"

_BODIES = pytest.mark.parametrize(
    ("html", "want"),
    [(OUTLOOK_WEB, OUTLOOK_WEB_TEXT), (OUTLOOK_DESKTOP, OUTLOOK_DESKTOP_TEXT)],
    ids=["outlook-web", "outlook-desktop"],
)


def _signed_document(html: str, sig: str) -> str:
    """The document of Outlook with the signature at the end of its body, and
    each other byte as it was (task 6457)."""
    from gateway.routes.email.signature import signature_html

    before, after = html.split("</body>")
    return f"{before}<br><br>{signature_html(sig)}</body>{after}"


def _no_css(*texts: Any) -> None:
    for t in texts:
        for mark in ("margin", "MsoNormal", "Style Definitions", "shapedefaults", "\r"):
            assert mark not in str(t or ""), (mark, t)


@_BODIES
def test_the_live_text_of_a_real_outlook_body(html: str, want: str) -> None:
    got = draft_body.live_draft_text(SimpleNamespace(body_text="", body_html=html))
    assert got == want
    _no_css(got)
    drafting.check_draft_send("Quote", got)  # the card refuses no spacing


def test_the_unseen_parts_go_and_a_header_stays() -> None:
    html = "<header>Top</header><style>x{}</style><!-- a --><p>Body</p><script>1"
    assert draft_body._drop_unseen_html(html) == "<header>Top</header><p>Body</p>"


#: Each letter changes its length under ``str.lower``: "İ" gives two
#: characters. A cut at an offset of a lowercased copy moved one character
#: for each such letter before it (fix round 4).
_LONGER_LOWER = ["İ", "ẞ", "ﬃ"]


@pytest.mark.parametrize("ch", _LONGER_LOWER)
@pytest.mark.parametrize(
    ("html", "want"),
    [
        (
            "<p>{c}{c}{c} list</p><!--[if !supportLists]--><span>1.</span>"
            "<!--[endif]-->Dear Ahmet, please sign.",
            "{c}{c}{c} list\n1.Dear Ahmet, please sign.",
        ),
        ("<p>{c}stanbul</p><style>x</style>Hello world", "{c}stanbul\nHello world"),
        ("<p>{c}{c}</p><STYLE type=x>p{{}}</STYLE ><p>Hi</p>", "{c}{c}\nHi"),
        ("<p>{c}</p><!-- note -->Hello <B>you</B>", "{c}\nHello you"),
        ("<HEAD><TITLE>t</TITLE><META x></HEAD><BODY><p>{c} Text</p>", "{c} Text"),
    ],
    ids=["supportlists", "style", "upper-style", "comment", "upper-head"],
)
def test_a_letter_that_lowers_longer_moves_no_cut(ch: str, html: str, want: str) -> None:
    msg = SimpleNamespace(body_text="", body_html=html.format(c=ch))
    assert draft_body.live_draft_text(msg) == want.format(c=ch)


def test_an_unclosed_head_ends_at_the_body_and_an_unclosed_style_runs_on() -> None:
    drop = draft_body._drop_unseen_html
    assert drop("<head><meta x>İ<style>p{}</style><body><p>Text</p>") == "<body><p>Text</p>"
    assert drop("<head><meta x><p>No body tag</p>") == "<meta x><p>No body tag</p>"
    assert drop("<p>A</p><style>p{} and the rest") == "<p>A</p>"
    assert drop("<p>A</p><!-- no end <p>B</p>") == "<p>A</p>"


@_DB_GATE
class TestRealOutlookBodies:
    @_BODIES
    async def test_the_card_shows_the_exact_text(self, box, monkeypatch, html, want) -> None:
        _flag(monkeypatch, "*")
        _live(box, html=html)
        local = _seed(box, STALE)

        card = await _seal(box, local)

        assert card["body_text"] == want

    @_BODIES
    async def test_a_signed_send_signs_the_exact_text(self, box, monkeypatch, html, want) -> None:
        from gateway.routes.email.signature import build_signed_bodies

        _flag(monkeypatch, "*")
        _sign(box, SIG)
        _live(box, html=html)
        local = _seed(box, STALE)

        await _send(box, local)

        update = box.providers[0].update_draft.await_args.kwargs
        assert update["body_text"] == build_signed_bodies(SIG, want, None)[0]
        assert update["body_html"] == _signed_document(html, SIG)
        _no_css(update["body_text"])
        # Task 6457: the links of the member go out. Main dropped them.
        assert update["body_html"].count("href") == html.count("href")

    @_BODIES
    async def test_a_card_send_goes_with_the_exact_text(self, box, monkeypatch, html, want) -> None:
        from gateway.routes.email.signature import build_signed_bodies

        _flag(monkeypatch, "*")
        _sign(box, SIG)
        _live(box, html=html)
        local = _seed(box, STALE)
        card = await _seal(box, local)
        box.providers.clear()
        expect = {"to": ["ravi@em-g3a-f7.test"], "text_digest": card["text_digest"]}

        assert await _send(box, local, expect=expect) == {"sent": True}

        update = box.providers[0].update_draft.await_args.kwargs
        assert update["body_text"] == build_signed_bodies(SIG, want, None)[0]
        assert update["body_html"] == _signed_document(html, SIG)

    async def test_main_flattens_a_row_that_holds_the_html(self, box, monkeypatch) -> None:
        """The parity proof: with the flag off and the HTML in the row, main
        signs the stored text and sends HTML made from it, with no link."""
        from gateway.routes.email.signature import build_signed_bodies

        _flag(monkeypatch, "")
        _sign(box, SIG)
        _live(box, html=OUTLOOK_WEB)
        local = _seed(box, OUTLOOK_WEB_TEXT)
        with box.admin.begin() as c:
            c.execute(
                text("UPDATE email_messages SET body_html = :h WHERE id = CAST(:i AS uuid)"),
                {"h": OUTLOOK_WEB, "i": local},
            )

        await _send(box, local)

        update = box.providers[0].update_draft.await_args.kwargs
        assert (update["body_text"], update["body_html"]) == build_signed_bodies(
            SIG, OUTLOOK_WEB_TEXT, None
        )
        assert "href" not in update["body_html"]


class TestRealOutlookBodiesOnTheHeldCard:
    @_BODIES
    async def test_the_held_card_shows_and_sends_the_exact_text(
        self, held, monkeypatch, html, want
    ) -> None:
        from gateway.routes.email.signature import build_signed_bodies

        _flag(monkeypatch, "*")
        held.provider.html = html
        req = SimpleNamespace(account_id=F.BOX, draft_id=F.DRAFT)

        seal, shown = await held.hc._live_seal(F.MEMBER, req, _USER)
        assert shown == want and seal

        assert (await _held_act(held))["action"] == "send"
        [update] = held.provider.updated
        assert update["body_text"] == build_signed_bodies(HELD_SIG, want, None)[0]
        assert update["body_html"] == _signed_document(html, HELD_SIG)
        assert held.provider.sent == ["pm-1"]


# ── 6. One signature on a live send (fix round 5, F1) ───────────────────────


def _provider_draft(m: Any, state: dict[str, Any]) -> None:
    """Each provider of the box acts as one draft: an update stores the HTML
    that a read gives back, and the first send fails when ``fail`` is set."""
    original = _attachment_provider.draft_session

    @asynccontextmanager
    async def _session(*a: Any, **kw: Any) -> Any:
        async with original(*a, **kw) as sess:

            async def read(_pmid: str) -> Any:
                return SimpleNamespace(body_text=state.get("text", ""), body_html=state["html"])

            async def update(pid: str, **k: Any) -> str:
                state.update(text="", html=k["body_html"])
                state["sent"].append(k["body_text"])
                return pid

            async def send(_pmid: str) -> None:
                if state.pop("fail", False):
                    raise RuntimeError("send failed")

            sess.provider.get_message_body.side_effect = read
            sess.provider.update_draft.side_effect = update
            sess.provider.send_draft.side_effect = send
            yield sess

    put_session(m.monkeypatch, _session)


@_DB_GATE
class TestOneSignatureOnALiveSend:
    @_SPACED_SIGS
    async def test_a_signed_draft_goes_with_one_signature(self, box, monkeypatch, sig) -> None:
        """The composer saved the draft with the signature (``_signed_draft``),
        and nobody edited it. The first send adds no second signature."""
        from gateway.routes.email.signature import build_signed_bodies

        _flag(monkeypatch, "*")
        _sign(box, sig)
        stored = build_signed_bodies(sig, "Hi Ravi,\n\nThe price is 40.", None)[0]
        state = {"text": stored, "html": None, "sent": []}
        _provider_draft(box, state)
        local = _seed(box, stored)

        assert await _send(box, local) == {"sent": True}

        assert state["sent"][-1].count("Contoso") == 1, repr(state["sent"][-1])

    @_SPACED_SIGS
    async def test_an_html_draft_goes_with_one_signature(self, box, monkeypatch, sig) -> None:
        """The provider draft holds the signed HTML, as a signed update left
        it. The live read gives the text by the steps of the dedupe."""
        from gateway.routes.email.signature import build_signed_bodies

        _flag(monkeypatch, "*")
        _sign(box, sig)
        text_, html = build_signed_bodies(sig, "Hi Ravi,\n\nThe price is 40.", None)
        state = {"html": html, "sent": []}
        _provider_draft(box, state)
        local = _seed(box, text_)

        assert await _send(box, local) == {"sent": True}

        assert state["sent"][-1].count("Contoso") == 1, repr(state["sent"][-1])

    @_SPACED_SIGS
    async def test_a_retry_after_a_failed_send_adds_no_second_one(
        self, box, monkeypatch, sig
    ) -> None:
        """The update signed the provider draft, and the send failed. The
        member sends again, and the read gives the signed HTML back."""
        _flag(monkeypatch, "*")
        _sign(box, sig)
        state = {"html": "<p>Hi Ravi,</p>", "fail": True, "sent": []}
        _provider_draft(box, state)
        local = _seed(box, "Hi Ravi,")

        with pytest.raises(Exception):  # noqa: B017 - the failed send of the fake
            await _send(box, local)
        assert await _send(box, local) == {"sent": True}

        assert len(state["sent"]) == 2
        for sent in state["sent"]:
            assert sent.count("Contoso") == 1, repr(sent)

    @_SPACED_SIGS
    async def test_a_card_send_goes_with_one_signature(self, box, monkeypatch, sig) -> None:
        """The card of the chat checks the live text, and the send signs it."""
        from gateway.routes.email.signature import build_signed_bodies

        _flag(monkeypatch, "*")
        _sign(box, sig)
        stored = build_signed_bodies(sig, "Hi Ravi,", None)[0]
        state = {"text": stored, "html": None, "sent": []}
        _provider_draft(box, state)
        local = _seed(box, stored)
        card = await _seal(box, local)
        expect = {"to": ["ravi@em-g3a-f7.test"], "text_digest": card["text_digest"]}

        assert await _send(box, local, expect=expect) == {"sent": True}

        assert state["sent"][-1].count("Contoso") == 1, repr(state["sent"][-1])

    @_SPACED_SIGS
    async def test_the_flag_off_is_main(self, box, monkeypatch, sig) -> None:
        """Main signs the stored text, which holds the signature bytes."""
        from gateway.routes.email.signature import build_signed_bodies

        _flag(monkeypatch, "")
        _sign(box, sig)
        stored = build_signed_bodies(sig, "Hi Ravi,", None)[0]
        state = {"text": stored, "html": None, "sent": []}
        _provider_draft(box, state)
        local = _seed(box, stored)

        assert await _send(box, local) == {"sent": True}

        assert state["sent"] == [stored]


@_SPACED_SIGS
@pytest.mark.parametrize("kind", ["draft", "schedule"])
async def test_the_held_card_and_its_schedule_sign_once(held, monkeypatch, sig, kind) -> None:
    """The held card and the fire of its schedule use the one draft send."""
    from gateway.routes.email.signature import build_signed_bodies

    _flag(monkeypatch, "*")
    monkeypatch.setattr(__import__(__name__, fromlist=["_"]), "HELD_SIG", sig)
    held.provider.html = build_signed_bodies(sig, HELD_LIVE, None)[1]

    act = await _held_act(held, kind=kind)
    if kind == "schedule":
        [req] = held.scheduled
        await drafting.send_draft_endpoint(
            drafting.DraftSendRequest(account_id=F.BOX, draft_id=F.DRAFT, expect=req.expect),
            SimpleNamespace(add_task=lambda *a, **k: None),
            user=_USER,
        )

    assert act["action"] == ("schedule" if kind == "schedule" else "send")
    [update] = held.provider.updated
    assert update["body_text"].count("Contoso") == 1, repr(update["body_text"])
    assert held.provider.sent == ["pm-1"]


# ── 6a. A template signature on a live send (task 6469) ─────────────────────

#: The renderer writes each field with single plain spaces, so a live text
#: holds the bytes of the full and the compact form.
_TEMPLATE_FIELDS = {
    "name": "Asha Rao",
    "title": "Head of Sales",
    "company": "Contoso",
    "phone": "+91 98450 12345",
}
#: The signature of the mailbox before its owner chose a template. A draft of
#: that time holds it. The live text has no NBSP and no source line end, so
#: the byte search of ``for_body`` missed it, and the send added the full form.
_OLD_SIG = "<p>Asha&nbsp;|&nbsp;Contoso<br>\nPune</p>"


def _template_forms(reply_mode: str = "full") -> Any:
    from gateway.routes.email import signature, signature_render

    return signature.SignatureForms(
        stored=_OLD_SIG,
        full=signature_render.render("classic", _TEMPLATE_FIELDS)[0],
        short=signature_render.render("compact", _TEMPLATE_FIELDS)[0],
        reply_mode=reply_mode,
        rendered=True,
    )


def _template_box(m: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    """Both flags on, and a ``template`` row for the mailbox."""
    _flag(monkeypatch, "*")
    monkeypatch.setattr(get_settings(), "email_signature_templates_orgs", "*", raising=False)
    _sign(m, _OLD_SIG)
    with m.admin.begin() as c:
        c.execute(
            text(
                "INSERT INTO email_signature_settings (account_id, organization_id, mode, "
                "layout, fields, reply_mode) VALUES (CAST(:a AS uuid), CAST(:o AS uuid), "
                "'template', 'classic', CAST(:f AS jsonb), 'short')"
            ),
            {"a": m.aid, "o": m.org, "f": json.dumps(_TEMPLATE_FIELDS)},
        )


_FORMS = pytest.mark.parametrize("form", ["full", "short", "stored"])


@_DB_GATE
class TestOneTemplateSignature:
    @_FORMS
    @pytest.mark.parametrize("as_html", [False, True], ids=["text", "html"])
    async def test_a_send_and_a_card_send_keep_the_one_form(
        self, box, monkeypatch, form, as_html
    ) -> None:
        """The send, then its retry after a failed send, then a card send."""
        from gateway.routes.email.signature import build_signed_bodies

        _template_box(box, monkeypatch)
        body, html = build_signed_bodies(
            getattr(_template_forms(), form), "Hi Ravi,\n\nThe price is 40.", None)
        state = {"text": "" if as_html else body, "html": html, "sent": [], "fail": True}
        _provider_draft(box, state)
        local = _seed(box, body)

        with pytest.raises(Exception):  # noqa: B017 - the failed send of the fake
            await _send(box, local)
        card = await _seal(box, local)
        expect = {"to": ["ravi@em-g3a-f7.test"], "text_digest": card["text_digest"]}
        assert await _send(box, local, expect=expect) == {"sent": True}

        assert len(state["sent"]) == 2
        for sent in state["sent"]:
            assert sent.count("Contoso") == 1, repr(sent)

    async def test_an_edit_of_a_none_reply_is_what_goes(self, box, monkeypatch) -> None:
        """SG-5b part 2. In ``none`` mode the row holds a form in the spacing
        of a live read, and the member edited the draft in Outlook. The skip
        of the live read must see that form as the send does. Else the send
        writes the stored text over the edit."""
        _template_box(box, monkeypatch)
        sig = draft_body.live_html_text(_OLD_SIG)
        local = _seed(box, f"The price is 40.\n\n{sig}")
        with box.admin.begin() as c:
            c.execute(text("UPDATE email_signature_settings SET reply_mode = 'none'"
                           " WHERE account_id = CAST(:a AS uuid)"), {"a": box.aid})
            c.execute(text("UPDATE email_messages SET draft_kind = 'reply'"
                           " WHERE id = CAST(:i AS uuid)"), {"i": local})
        state = {"text": "", "html": f"<p>The price is 50.</p>{_OLD_SIG}", "sent": []}
        _provider_draft(box, state)

        assert await _send(box, local) == {"sent": True}

        [sent] = state["sent"]
        assert "The price is 50." in sent and "40" not in sent
        assert sent.count("Contoso") == 1

    @_FORMS
    async def test_the_held_card_seals_as_the_chat_card(self, box, monkeypatch, form) -> None:
        """The send checks the digest of either card, so the two are equal."""
        from gateway.routes.email import core
        from gateway.routes.email.automation import held_card as hc
        from gateway.routes.email.signature import build_signed_bodies

        _template_box(box, monkeypatch)
        body, html = build_signed_bodies(getattr(_template_forms(), form), "Hi Ravi,", None)
        _provider_draft(box, {"html": html, "sent": []})
        monkeypatch.setattr(core, "provider_session", _attachment_provider.draft_session)
        local = _seed(box, body)

        card = await _seal(box, local)
        async with _as_member(box):
            held_seal = await hc.seal_of(box.owner, box.aid, local)

        assert held_seal == card["text_digest"]

    async def test_an_imap_draft_seals_the_same_on_both_cards_and_the_send(
        self, box, monkeypatch
    ) -> None:
        """IMAP makes no live read. The draft holds the exact short form. The
        full form has the same words with other white space, so the search of
        a send finds it first. The seal takes only an exact form out of the
        text, so a card that searches as main does gives another digest, and
        the send answers 409."""
        from gateway.routes.email import core
        from gateway.routes.email.automation import held_card as hc
        from gateway.routes.email.signature import SignatureForms, build_signed_bodies

        forms = SignatureForms(
            stored=_BLOCK_SIG, full="<div>Asha Rao</div><div>Contoso</div>",
            short="<div>Asha Rao</div><br><div>Contoso</div>", rendered=True)

        async def _forms(*_a: Any, **_k: Any) -> Any:
            return forms

        _flag(monkeypatch, "*")
        _sign(box, _BLOCK_SIG)
        _live(box, imap=True)
        monkeypatch.setattr(drafting, "signature_forms", _forms)
        monkeypatch.setattr(core, "provider_session", _attachment_provider.draft_session)
        local = _seed(box, build_signed_bodies(forms.short, "Hi Ravi,", None)[0])

        card = await _seal(box, local)
        async with _as_member(box):
            held_seal = await hc.seal_of(box.owner, box.aid, local)
        assert held_seal == card["text_digest"]
        expect = {"to": ["ravi@em-g3a-f7.test"], "text_digest": held_seal}
        assert await _send(box, local, expect=expect) == {"sent": True}

    @_FORMS
    async def test_a_narrowed_held_send_keeps_the_one_form(
        self, gbox, monkeypatch, form
    ) -> None:
        from email.mime.text import MIMEText

        from gateway.routes.email.signature import build_signed_bodies

        _template_box(gbox, monkeypatch)
        signed = build_signed_bodies(getattr(_template_forms(), form), "Hi Ravi,", None)[0]
        mail = MIMEText(signed, "plain", "utf-8")
        mail["To"], mail["Cc"], mail["Subject"] = RAVI, LEE, "Quote"
        gbox.fake.add_raw_draft("r-c", "m-c", mail.as_bytes(), thread="t-c")
        local = _seed_narrow(gbox, "m-c")
        _full_body_calls(monkeypatch)

        assert (await _held_narrow_send(gbox, local, monkeypatch))["action"] == "send"

        texts = _gmail_texts(gbox)
        assert texts and all(t.count("Contoso") == 1 for t in texts), texts


@_FORMS
@pytest.mark.parametrize("reply_mode", ["full", "short", "none"])
def test_for_body_finds_each_form_of_a_live_text(form: str, reply_mode: str) -> None:
    """``spaced`` finds the form, and the default is the search of main, which
    misses the stored form (the defect of task 6469)."""
    forms = _template_forms(reply_mode)
    want = getattr(forms, form)
    live = "Hi Ravi,\n\n" + draft_body.live_html_text(want)

    assert drafting.draft_form(forms, live, "new", spaced=True) == want
    assert drafting._signed_draft(forms, live, "new", spaced=True) == live
    main = forms.full if form == "stored" else want
    assert drafting.draft_form(forms, live, "new") == main


def test_a_form_in_the_quote_never_counts_as_held() -> None:
    """The quote holds the byte form of the signature, and the new text holds
    the form of an HTML read. The new text counts. With the form in the quote
    only, the send still signs above the quote."""
    from gateway.routes.email.signature import SignatureForms, signature_text

    sig = "<p>Asha Rao, Head of\nSales, Contoso</p>"  # one line for a reader
    forms = SignatureForms(stored="", full=sig, short="", rendered=True)
    raw, live = signature_text(sig), draft_body.live_html_text(sig)
    assert raw != live
    quote = f"-----Original Message-----\nFrom: Asha\n\nOld text\n\n{raw}"

    signed = f"Hi Ravi,\n\n{live}\n\n{quote}"
    assert drafting._signed_draft(forms, signed, "new", spaced=True) == signed

    bare = drafting._signed_draft(forms, f"Hi Ravi,\n\n{quote}", "new", spaced=True)
    assert "Contoso" in bare.split("-----Original")[0], bare


# ── 6b. A signature that the provider wrote again (task 6457) ──────────────

#: Two blocks and no white space between them, as a signature editor saves it.
_BLOCK_SIG = "<div>Asha Rao</div><div>Contoso</div><div>Pune</div>"


def _with_source_lines(html: str) -> str:
    """The HTML as Outlook can store it: a source line end after each block."""
    return html.replace("</div>", "</div>\r\n")


@_DB_GATE
class TestOneReflowedSignature:
    @pytest.mark.parametrize("template", [False, True], ids=["custom", "template"])
    async def test_source_lines_between_the_blocks_add_no_second_one(
        self, box, monkeypatch, template
    ) -> None:
        from gateway.routes.email.signature import build_signed_bodies

        if template:
            _template_box(box, monkeypatch)
            sig = _template_forms().full
        else:
            _flag(monkeypatch, "*")
            _sign(box, _BLOCK_SIG)
            sig = _BLOCK_SIG
        body, html = build_signed_bodies(sig, "Hi Ravi,\n\nThe price is 40.", None)
        state = {"html": _with_source_lines(html), "sent": []}
        _provider_draft(box, state)
        local = _seed(box, body)
        card = await _seal(box, local)
        expect = {"to": ["ravi@em-g3a-f7.test"], "text_digest": card["text_digest"]}

        assert await _send(box, local, expect=expect) == {"sent": True}

        assert state["sent"][-1].count("Contoso") == 1, repr(state["sent"][-1])

    @pytest.mark.parametrize("new, names", [
        ("Hi Ravi, yes, Friday works.", ("From", "Sent", "To", "Subject")),
        ("Hi Ravi, yes, Friday works.", ("Von", "Gesendet", "An", "Betreff")),
        ("Hi Ravi, yes, Friday works.",
         ("De\u00a0", "Envoy\u00e9\u00a0", "\u00c0\u00a0", "Objet\u00a0")),
        ("", ("From", "Sent", "To", "Subject")),
        ("", ("Von", "Gesendet", "An", "Betreff")),
    ], ids=["english", "german", "french", "forward", "german-forward"])
    async def test_a_reflowed_signature_in_the_quote_only_still_signs(
        self, box, monkeypatch, new, names
    ) -> None:
        """The member replies in Outlook with no signature, under an earlier
        mail of the member that holds it. Or the member forwards that mail
        with no new text."""
        _flag(monkeypatch, "*")
        _sign(box, _BLOCK_SIG)
        html = (
            f"<div>{new}</div><div>{names[0]}: Asha</div><div>{names[1]}: Monday, 10:30</div>"
            f"<div>{names[2]}: Ravi</div><div>{names[3]}: Quote</div><div>The price is 40.</div>"
            f"{_with_source_lines(_BLOCK_SIG)}"
        )
        state = {"html": html, "sent": []}
        _provider_draft(box, state)
        local = _seed(box, "Hi")

        assert await _send(box, local) == {"sent": True}

        # The one of the quote, and the one that the send adds.
        assert state["sent"][-1].count("Contoso") == 2, state["sent"][-1]
        # The text split of main knows the English headers only, so in another
        # language the added one goes to the end, as on main.
        if new and names[0] == "From":
            assert "Contoso" in state["sent"][-1].split(": Asha")[0], state["sent"][-1]

    @_SPACED_SIGS
    async def test_an_imap_draft_of_a_chat_save_signs_once(self, box, monkeypatch, sig) -> None:
        """A chat save normalised the spacing of the stored text, and IMAP
        makes no live read."""
        from acb_skills.reply_card import strip_invisible_spacing
        from gateway.routes.email.signature import build_signed_bodies

        _flag(monkeypatch, "*")
        _sign(box, sig)
        _live(box, imap=True)
        stored = strip_invisible_spacing(build_signed_bodies(sig, "Hi Ravi,", None)[0])
        local = _seed(box, stored)
        card = await _seal(box, local)
        expect = {"to": ["ravi@em-g3a-f7.test"], "text_digest": card["text_digest"]}

        assert await _send(box, local, expect=expect) == {"sent": True}

        [update] = [c for p in box.providers for c in p.update_draft.await_args_list]
        assert update.kwargs["body_text"].count("Contoso") == 1, update.kwargs["body_text"]
        assert all(p.get_message_body.await_count <= 1 for p in box.providers)

    @_FORMS
    async def test_a_gmail_text_part_with_its_marks_adds_no_second_one(
        self, gbox, monkeypatch, form
    ) -> None:
        """Gmail web writes bold as ``*...*`` in the text part. The HTML part
        holds the form, so the draft goes with its own two parts."""
        from email.mime.multipart import MIMEMultipart
        from email.mime.text import MIMEText

        from gateway.routes.email.signature import build_signed_bodies

        _template_box(gbox, monkeypatch)
        body, html = build_signed_bodies(getattr(_template_forms(), form), "Hi Ravi,", None)
        marked = body.replace("Asha", "*Asha*")
        mail = MIMEMultipart("alternative")
        mail.attach(MIMEText(marked, "plain", "utf-8"))
        mail.attach(MIMEText(html, "html", "utf-8"))
        mail["To"], mail["Subject"] = RAVI, "Quote"
        gbox.fake.add_raw_draft("r-c", "m-c", mail.as_bytes(), thread="t-c")
        local = _seed_narrow(gbox, "m-c")

        assert await _send(gbox, local) == {"sent": True}

        sent_text, sent_html = _parts(_decode(gbox.fake.saved[-1]["message"]["raw"]))
        assert sent_text.count("Contoso") == 1, sent_text
        assert sent_html.count("Contoso") == 1, sent_html


# ── 6c. A signed Outlook send keeps the HTML (task 6457 part B) ─────────────

_RICH_SIG = '<div>Asha Rao</div><div><a href="https://contoso.example">Contoso</a></div>'
_QUOTE_HTML = (
    '<hr tabindex="-1"><div id="divRplyFwdMsg"><b>From:</b> Ravi<br><b>Sent:</b> Monday<br>'
    '<b>To:</b> Asha<br><b>Subject:</b> Plan</div><div>Old text of Asha Rao'
    ' Contoso</div>'
)


@_DB_GATE
class TestOutlookKeepsItsHtml:
    async def _sent(self, box: Any, html: str, seed: str = "Hi") -> dict[str, Any]:
        _live(box, html=html)
        local = _seed(box, seed)
        assert await _send(box, local) == {"sent": True}
        return box.providers[-1].update_draft.await_args.kwargs

    async def test_the_signature_goes_above_the_quote(self, box, monkeypatch) -> None:
        _flag(monkeypatch, "*")
        _sign(box, _RICH_SIG)
        new = '<html><body><div>See <a href="https://example.com/p">the plan</a>.</div>'
        update = await self._sent(box, f"{new}{_QUOTE_HTML}</body></html>")
        assert update["body_html"] == f"{new}<br><br>{_RICH_SIG}{_QUOTE_HTML}</body></html>"

    async def test_a_signed_formatted_draft_goes_as_it_is(self, box, monkeypatch) -> None:
        """The retry after a failed send reads the signed HTML back."""
        _flag(monkeypatch, "*")
        _sign(box, _RICH_SIG)
        html = f"<html><body><div>Hi <b>Ravi</b></div>\r\n{_with_source_lines(_RICH_SIG)}</body></html>"
        update = await self._sent(box, html)
        assert update["body_html"] == html
        assert update["body_text"].count("Contoso") == 1

    async def test_a_text_draft_of_metorite_keeps_its_rich_signature(
        self, box, monkeypatch
    ) -> None:
        """The composer saved a text with the signature as text, and Exchange
        turned it into HTML with no formatting. The signature goes as HTML."""
        _flag(monkeypatch, "*")
        _sign(box, _RICH_SIG)
        html = (
            '<html><head><meta name="Generator" content="Microsoft Exchange Server">\r\n'
            "<!-- converted from text --><style><!-- .EmailQuote { margin-left: 1pt; } --></style>"
            '</head>\r\n<body><font size="2"><span style="font-size:11pt;"><div class="PlainText">'
            "Hi Ravi,<br>\r\n<br>\r\nAsha Rao<br>\r\nContoso</div></span></font></body></html>"
        )
        update = await self._sent(box, html)
        assert update["body_html"].count("Contoso</a>") == 1, update["body_html"]
        assert update["body_text"].count("Contoso") == 1, update["body_text"]

    async def test_the_flag_off_flattens_as_main(self, box, monkeypatch) -> None:
        from gateway.routes.email.signature import build_signed_bodies

        _flag(monkeypatch, "")
        _sign(box, _RICH_SIG)
        update = await self._sent(box, "<body><b>Hi</b></body>", "The stored text")
        assert (update["body_text"], update["body_html"]) == build_signed_bodies(
            _RICH_SIG, "The stored text", None)


_DESKTOP_QUOTE = (
    '<div><div style="border:none;border-top:solid #E1E1E1 1.0pt;padding:3.0pt 0in 0in 0in">'
    '<p class="MsoNormal"><b>From:</b> Ravi &lt;ravi@example.com&gt;<br><b>Sent:</b> Monday<br>'
    '<b>To:</b> Asha<br><b>Subject:</b> Price</p></div></div><p class="MsoNormal">Old words</p>'
)
_OLDER_WEB_QUOTE = '<div id="divRplyFwdMsg"><b>From:</b> Asha</div><div>Older words</div>'
_INDENT = '<blockquote style="margin-left:40px"><div>Net 30</div></blockquote>'
_SIG = "<div><b>Asha Rao</b></div>\n<div>Contoso</div>"


def _signed_live(html: str, sig: str = _SIG, *, rendered: bool = False) -> tuple[str, str]:
    """The text and the HTML that a send makes of the live *html*."""
    from gateway.routes.email.signature import build_signed_bodies, sign_live_html

    unsigned = draft_body.live_html_text(html)
    signed = build_signed_bodies(sig, unsigned, None, above_quote=rendered, spaced=True)
    out = sign_live_html(sig, signed, html, unsigned=unsigned, above_quote=rendered)
    # The two parts always agree on the words and their order.
    assert "".join(draft_body.live_html_text(out[1]).split()) == "".join(out[0].split()), out
    return out


@pytest.mark.parametrize("rendered", [False, True])
@pytest.mark.parametrize("before, after", [
    # Desktop Outlook marks no quote at all.
    ('<body><div class="WordSection1"><p>New <b>text</b></p>', f"{_DESKTOP_QUOTE}</div></body>"),
    # An older reply of Outlook on the web is deeper in the thread.
    ("<body><p>New <b>text</b></p>", f"{_DESKTOP_QUOTE}{_OLDER_WEB_QUOTE}</body>"),
    # The quote holds an earlier signed mail of the member.
    ("<body><p>New <b>text</b></p>", f"{_DESKTOP_QUOTE}<p>Asha Rao</p><p>Contoso Ltd</p></body>"),
    # An indented paragraph of the member is no quote.
    (f"<body><div>Terms:</div>{_INDENT}<div>Please sign.</div>", "</body></html>"),
    # A picture under the new text is new too.
    ("<body><div>See this:</div><div><img src=cid:1></div>", f"{_DESKTOP_QUOTE}</body>"),
    # The body ends once, and a comment can hold the same words.
    ("<body><p><b>Hi</b></p>", "</body><!-- </body> -->"),
    ("<p><b>\u0130yi</b> g\u00fcnler</p>", ""),
], ids=["desktop", "desktop-over-web", "own-sig-in-quote", "indent", "picture", "comment", "part"])
def test_the_signature_goes_right_after_the_new_text(before, after, rendered) -> None:
    from gateway.routes.email.signature import signature_html

    assert _signed_live(before + after, rendered=rendered)[1] == (
        f"{before}<br><br>{signature_html(_SIG)}{after}")


@pytest.mark.parametrize("rendered", [False, True])
@pytest.mark.parametrize("html", [
    f"<body><div>Terms:</div>{_INDENT}<div>Please sign.</div>{_SIG}</body>",
    f"<body><p>Hello</p>{_SIG}{_DESKTOP_QUOTE}<table><tr><td>40</td></tr></table></body>",
], ids=["indent", "table-in-quote"])
def test_a_formatted_draft_with_its_signature_goes_as_it_is(html, rendered) -> None:
    assert _signed_live(html, rendered=rendered)[1] == html


def test_a_plain_signature_keeps_the_table_of_the_thread_on_a_retry() -> None:
    html = f"<body><p>Hello</p>{_DESKTOP_QUOTE}<table><tr><td>40</td></tr></table></body>"
    once = _signed_live(html, "Asha Rao")[1]
    assert "<table>" in once and _signed_live(once, "Asha Rao")[1] == once


def test_a_picture_signature_goes_once() -> None:
    sig = '<img src="https://contoso.example/logo.png" width="90" alt="">'
    once = _signed_live(f"<body><p><b>Hi</b></p>{_DESKTOP_QUOTE}</body>", sig)[1]
    again = once.replace('width="90" alt=""', 'alt="" width="90"')
    assert _signed_live(again, sig)[1] == again


@pytest.mark.parametrize("link", [
    '<a href="https://docs.example/d/plan-v7">plan</a>',
    '<a href="https://somewhere.example/a">here</a>',
    "<a href=https://x.example><span>the offer</span></a>",
    '<a href="https://x.example/a" title="offer">offer</a>',
], ids=["word-of-address", "letters-of-address", "nested", "title"])
def test_a_link_alone_is_formatting(link) -> None:
    assert link in _signed_live(f"<body><div>See {link}</div></body>")[1]


@pytest.mark.parametrize("link", [
    '<a href="mailto:asha@contoso.example">asha@contoso.example</a>',
    "<a href='http://www.contoso.example/'>www.contoso.example</a>",
    '<a name="top"></a>',
], ids=["mail", "web", "anchor"])
def test_a_link_that_a_server_makes_is_no_formatting(link) -> None:
    from gateway.routes.email.signature import _is_formatted

    assert not _is_formatted(f"<div>Hi {link}</div>")


def test_a_blank_outlook_draft_goes_as_main_sends_it() -> None:
    from gateway.routes.email.signature import build_signed_bodies

    html = '<html><head></head><body><div class="elementToProof"><br></div></body></html>'
    assert _signed_live(html) == build_signed_bodies(_SIG, "", None)


def test_a_picture_signature_goes_under_a_draft_that_is_a_picture() -> None:
    sig = '<img src="https://contoso.example/logo.png">'
    out = _signed_live("<body><div><img src=cid:1></div></body>", sig)[1]
    assert out == f"<body><div><img src=cid:1></div><br><br>{sig}</body>"


@pytest.mark.parametrize("html", [
    f"<p>Hi</p><p><b>Von:</b> Ravi</p><p>Alt &#{'9' * 5000};</p>",
    f'<p>Hi <a href="https://x.example/&#{"9" * 5000};">us</a></p>',
], ids=["thread", "link"])
def test_a_long_number_code_never_stops_the_send(html) -> None:
    """``html.unescape`` raises on it, and a stranger can write it."""
    _signed_live(html)


@pytest.mark.parametrize("html", [
    "<body><div>Hi<br>Asha Rao<br>Contoso<br>"
    '<a href="https://x.example/?a=1&amp;b=2">https://x.example/?a=1&amp;b=2</a></div></body>',
    "<body><div>Hi</div><div>Asha Rao</div><div>Contoso</div></body>",
    '<body><font size="2"><span style="font-size:11pt"><div class="PlainText">Hi<br><br>Asha Rao'
    '<br>Contoso<br><a href="http://www.contoso.example">www.contoso.example</a></div></span>'
    "</font></body>",
], ids=["server-link-with-two-fields", "plain", "server-link"])
def test_html_with_no_formatting_goes_as_main_sends_it(html) -> None:
    assert "<b>Asha Rao</b>" in _signed_live(html)[1]


def test_html_that_does_not_agree_with_the_text_goes_as_main_sends_it() -> None:
    from gateway.routes.email.signature import sign_live_html

    assert sign_live_html("Asha", ("Other\n\nAsha", "PAIR"), "<p><b>Hi</b></p>",
                          unsigned="Other", above_quote=False) == ("Other\n\nAsha", "PAIR")
    assert sign_live_html("Asha", ("t", "PAIR"), "", unsigned="u", above_quote=False)[1] == "PAIR"


@pytest.mark.parametrize("part", ["<a", "<div>", "</div>", "<!--", "<b>x", "<img src=", "&amp", "<a href=x>", "<a href=x>x</a>", "<a "])
def test_the_cut_of_the_live_html_is_linear(part) -> None:
    html = f"<p><b>Hi</b></p>{part * (300_000 // len(part))}"
    start = time.perf_counter()
    _signed_live_free(html)
    assert time.perf_counter() - start < 5


def _signed_live_free(html: str) -> None:
    from gateway.routes.email.signature import sign_live_html

    sign_live_html(_SIG, ("s", "PAIR"), html, unsigned="Hi", above_quote=False)


def test_a_reflowed_form_is_whole_lines_in_the_new_text() -> None:
    from gateway.routes.email.signature import _spaced_form, build_signed_bodies

    text_ = "Asha Rao\nContoso"
    reflowed = "Asha  Rao\n\n Contoso"
    assert _spaced_form(text_, f"Hi,\n\n{reflowed}", text_) == reflowed
    # The words inside a sentence are no signature, so the send signs.
    for prose in ("Ask Asha\u00a0Rao Contoso", "Asha\u00a0Rao Contoso called."):
        assert build_signed_bodies(text_, prose, None, spaced=True)[0].endswith(text_)
    # A form in the quote only does not count, so a new reply gets its own.
    quoted = f"Hi,\n\n-----Original Message-----\nFrom: Asha\n\n{reflowed}"
    for above_quote in (True, False):  # a rendered and a ``custom`` signature
        signed = build_signed_bodies(
            text_, quoted, None, spaced=True, above_quote=above_quote)[0]
        assert signed.startswith(f"Hi,\n\n{text_}\n\n-----Original"), signed


@pytest.mark.parametrize("text_, new", [
    ("Hi,\n\nPrice: 40\nQty: 3\nTotal: 120\n\nThanks", None),
    ("Hi,\nName: X\nAccount: 1\nIFSC: A\nBank: B\nThanks", None),
    ("Date: Friday\nTime: 10:30\nPlace: Pune\nAgenda: price", None),
    ("Hi\n\u53d1\u4ef6\u4eba\uff1aA\n\u53d1\u9001\u65f6\u95f4: B\n\u6536\u4ef6\u4eba: C\n\u4e3b\u9898: x", "Hi\n"),
    ("Hi\n\nVon: A\n\nGesendet: B\nAn:\nBetreff: x\nAlt", "Hi\n\n"),
    ("Hi\n*De :* A\n*Envoy\u00e9 :* B\n*\u00c0 :* C\n*Objet :* x\nAlt", "Hi\n"),
])
def test_the_end_of_the_new_text_in_each_language(text_, new) -> None:
    from gateway.routes.email.signature import _new_text_end

    assert text_[:_new_text_end(text_)] == (text_ if new is None else new)


@pytest.mark.parametrize("above_quote", [False, True])
@pytest.mark.parametrize("new, sig", [
    ("Price: 40\nQty: 3\nTotal: 120\nDelivery: Friday\n\nThanks", _BLOCK_SIG),
    ("Name: X Ltd\nAccount: 1\nIFSC: ABC\nBank: B", _BLOCK_SIG),
    ("Hi", "<div>Name: Asha</div><div>Phone: 1</div><div>Email: a@b.example</div><div>Web: b</div>"),
], ids=["order", "bank", "labelled-signature"])
def test_labelled_lines_never_hide_a_signature(new, sig, above_quote) -> None:
    from gateway.routes.email.signature import build_signed_bodies, signature_text

    body = f"{new}\n\n" + "\n\n".join(signature_text(sig).split("\n"))
    assert build_signed_bodies(
        sig, body, None, spaced=True, above_quote=above_quote)[0] == body


@pytest.mark.parametrize("piece", ["Asha ", "Asha\n", " \n", "Asha Rao\n"])
def test_the_reflowed_search_is_linear(piece: str) -> None:
    from gateway.routes.email.signature import _reflowed_forms

    from tests.unit._linear_time import assert_linear

    def _setup(size: int) -> Any:
        body = piece * size
        return lambda: _reflowed_forms("Asha Rao\nContoso", body)

    assert_linear(_setup, 40_000)


@pytest.mark.parametrize("on", [True, False], ids=["on", "off"])
async def test_the_learning_ignores_the_signature_of_a_live_text(monkeypatch, on) -> None:
    """The sent text is a live read, and the member edited it. With the flag
    off, the strip is main's, so the model reads the signature too."""
    from unittest.mock import AsyncMock, MagicMock

    from gateway.routes.email.signature import SignatureForms

    from tests.unit._email_fakes import bind_db

    _flag(monkeypatch, "*" if on else "")
    sig = "<p>Asha&nbsp;|&nbsp;Contoso</p>"
    learned: list[Any] = []

    async def extract(*a: Any, **k: Any) -> list[Any]:
        learned.append(a)
        return []

    db = AsyncMock()
    row = MagicMock()
    row.fetchone.return_value = SimpleNamespace(
        draft_text="Hi Ravi,\n\nThanks!", from_address={"email": RAVI}, body_text="Hi", snippet="")
    db.execute.return_value = row
    monkeypatch.setattr(drafting, "_tenant_session", bind_db(db))
    monkeypatch.setattr(
        drafting, "_account_forms", AsyncMock(return_value=SignatureForms(stored=sig, full=sig)))
    monkeypatch.setattr(drafting, "_llm_extract_reply_memories", extract)

    await drafting._learn_from_sent(
        "acc", "t1", "Hi Ravi,\n\nMany thanks!\n\nAsha | Contoso")

    kept = "" if on else "\n\nAsha | Contoso"
    assert [a[2] for a in learned] == [f"Hi Ravi,\n\nMany thanks!{kept}"]


@pytest.mark.parametrize("flag, sig, held", [
    # The live read lost the blank line. Only the `spaced` strip of the first
    # compare finds a form of two or more lines there.
    ("*", "Asha Rao\n\nContoso", "Asha Rao\nContoso"),
    # With the flag off, only the fold of the second compare reads the spacing.
    ("", "<p>Asha&nbsp;|&nbsp;Contoso</p>", "Asha | Contoso"),
], ids=["on-two-lines", "off-one-line"])
async def test_the_learning_skips_a_draft_that_differs_by_spacing(
        monkeypatch, flag: str, sig: str, held: str) -> None:
    """The member changed no word, so no model call is made (task 6661)."""
    from unittest.mock import AsyncMock, MagicMock

    from gateway.routes.email.signature import SignatureForms

    from tests.unit._email_fakes import bind_db

    _flag(monkeypatch, flag)
    db = AsyncMock()
    row = MagicMock()
    row.fetchone.return_value = SimpleNamespace(
        draft_text="Hi Ravi,\n\nThanks!", from_address={"email": RAVI}, body_text="Hi", snippet="")
    db.execute.return_value = row
    extract = AsyncMock(return_value=[])
    monkeypatch.setattr(drafting, "_tenant_session", bind_db(db))
    monkeypatch.setattr(
        drafting, "_account_forms", AsyncMock(return_value=SignatureForms(stored=sig, full=sig)))
    monkeypatch.setattr(drafting, "_llm_extract_reply_memories", extract)

    await drafting._learn_from_sent("acc", "t1", f"Hi Ravi,\n\nThanks!\n\n{held}")

    extract.assert_not_awaited()


def test_main_keeps_its_dedupe_with_no_spaced_keyword() -> None:
    """``spaced`` False is the search of main, byte for byte."""
    from gateway.routes.email.signature import build_signed_bodies

    sig = "<p>Asha&nbsp;|&nbsp;Contoso</p>"
    body = "Hi Ravi,\n\nAsha | Contoso"
    assert build_signed_bodies(sig, body, None)[0] == body + "\n\nAsha\xa0|\xa0Contoso"
    assert build_signed_bodies(sig, body, None, spaced=True)[0] == body


# ── 7. The source line ends of desktop Outlook (fix round 5, F2) ────────────

#: Desktop Outlook wraps its HTML source near 76 characters, inside a
#: paragraph. A reader sees one paragraph.
OUTLOOK_WRAPPED = (
    '<html><body><div class="WordSection1">\r\n<p class="MsoNormal">Please send the signed'
    " copy of the agreement to our\r\noffice before the end of the month, so that we can"
    ' start the work on\r\n  time.<o:p></o:p></p>\r\n<p class="MsoNormal">Asha<br>\r\nContoso'
    "<o:p></o:p></p>\r\n</div></body></html>"
)


def test_a_wrapped_desktop_paragraph_is_one_line() -> None:
    got = draft_body.live_draft_text(SimpleNamespace(body_text="", body_html=OUTLOOK_WRAPPED))
    assert got == (
        "Please send the signed copy of the agreement to our office before the end of the"
        " month, so that we can start the work on time.\n\nAsha\nContoso"
    )


def test_a_pre_part_and_a_text_body_keep_their_lines() -> None:
    html = "<p>One\r\ntwo</p><PRE class=x>  a\r\n    b\n</PRE ><p>three\nfour</p><pre>c\nd"
    got = draft_body.live_draft_text(SimpleNamespace(body_text="", body_html=html))
    assert got == "One two\n  a\n    b\nthree four\nc\nd"
    text_body = "Line one of the text\nline two"
    assert draft_body.live_draft_text(SimpleNamespace(body_text=text_body)) == text_body


def test_a_line_end_beside_a_block_tag_stays_a_line() -> None:
    """Fix round 6: the converter does not break on ``</blockquote>``, so a
    join ran the quote into the next line."""
    html = "<blockquote>q</blockquote>\n<p>after</p>"
    got = draft_body.live_draft_text(SimpleNamespace(body_text="", body_html=html))
    assert got == "q\nafter"


def test_a_pre_after_a_line_end_keeps_its_first_line_and_indent() -> None:
    html = "bar\n<pre>   x = 1\n   y = 2</pre>"
    got = draft_body.live_draft_text(SimpleNamespace(body_text="", body_html=html))
    assert got == "bar\n   x = 1\n   y = 2"


@pytest.mark.parametrize(
    ("html", "want"),
    [
        ("<div>Asha<br\r\n/>Contoso<br\r\n>Pune</div>", "Asha\nContoso\nPune"),
        ("<p>one</p\r\n><p>two</p>", "one\ntwo"),
        ('<p\r\nclass="x"\r\nid="y">Hi\r\nthere</p>', "Hi there"),
    ],
    ids=["br", "block-end", "attributes"],
)
def test_a_line_end_inside_a_tag_keeps_the_tag(html: str, want: str) -> None:
    got = draft_body.live_draft_text(SimpleNamespace(body_text="", body_html=html))
    assert got == want


def test_the_live_text_and_the_dedupe_have_one_maker() -> None:
    html = "<p>John Smith<br>\nHead of\nSales</p>"
    assert draft_body.live_html_text(html) == "John Smith\nHead of Sales"
    assert draft_body.live_draft_text(
        SimpleNamespace(body_text="", body_html=html)
    ) == draft_body.live_html_text(html)


@pytest.mark.parametrize(
    "piece",
    [" ", "</pre", "<pre", "<br> ", " \r\n "],
    ids=["spaces", "pre-end", "pre", "br", "breaks"],
)
def test_the_join_is_linear_on_hostile_input(piece: str) -> None:
    from tests.unit._linear_time import assert_linear

    def _setup(size: int) -> Any:
        html = piece * size + "x"
        return lambda: draft_body._join_source_lines(html)

    assert_linear(_setup, 40_000)
