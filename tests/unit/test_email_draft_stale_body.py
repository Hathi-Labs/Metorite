"""Task 6416 — a stored draft body that an edit in Outlook made stale.

``email_ingestion/draft_stale.py`` holds the cause and the fix. With
``EMAIL_DRAFT_STALE_BODY_ORGS`` on:

* The sync upsert (``persist._DRAFT_STALE``) empties the stored body of a
  draft when the incoming body is empty, the date is no estimate, and the
  date moved forward by more than ``DRAFT_STALE_MARGIN``.
* ``GET /email/drafts/seal`` and ``POST /email/drafts/send`` read an empty
  draft body live (``draft_body.live_body_of_empty_draft``). A failed read
  answers 502, and the send writes nothing over the provider draft.
* The local copy of a save takes ``clock_timestamp()`` as its date.

R7 fences named here:

* ``draft-stale-flag`` (:class:`TestTheFlag`). The reader fails closed.
* ``draft-stale-sql`` (:class:`TestTheSqlShape`). Both body columns carry
  the clear, and the guard compares the same CASE.
* ``draft-stale-r8`` (:class:`TestTheUpsertOnARealDatabase`, R8, ``xmin``).
* ``draft-stale-routes`` (the R8 route tests at the end).

Run (real Postgres)::

    export METORITE_SCRATCH_SLOT=17 && eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_email_draft_stale_body.py -v -rs
"""

from __future__ import annotations

import json
import uuid
from contextlib import asynccontextmanager
from dataclasses import replace
from datetime import timedelta
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock

import pytest
from acb_common.db import bind_tenant, release_tenant
from acb_common.settings import get_settings
from email_ingestion import draft_stale, persist
from fastapi import HTTPException
from gateway.routes.email import draft_body
from gateway.routes.email.automation import drafting
from sqlalchemy import text

from tests.unit import test_email_upsert_guard as _guard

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
from tests.unit.test_email_upsert_guard import _DB_GATE, _Msg, _pmid, _tenant_conn

ORG = "33333333-3333-4333-8333-333333333333"

#: The private database of the upsert guard, with the whole tenant ladder.
private_db = _guard.private_db


def _flag(monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    monkeypatch.setattr(get_settings(), "email_draft_stale_body_orgs", value, raising=False)


# ── 1. The flag ─────────────────────────────────────────────────────────────


class TestTheFlag:
    def test_empty_is_off(self, monkeypatch) -> None:
        _flag(monkeypatch, "")
        assert draft_stale.draft_stale_body_on(ORG) is False

    def test_star_is_on(self, monkeypatch) -> None:
        _flag(monkeypatch, "*")
        assert draft_stale.draft_stale_body_on(None) is True

    def test_a_list_holds_its_org_only(self, monkeypatch) -> None:
        _flag(monkeypatch, ORG)
        assert draft_stale.draft_stale_body_on(ORG) is True
        assert draft_stale.draft_stale_body_on(str(uuid.uuid4())) is False

    def test_a_list_reads_the_bound_tenant(self, monkeypatch) -> None:
        _flag(monkeypatch, ORG)
        assert draft_stale.draft_stale_body_on() is False
        token = bind_tenant(ORG)
        try:
            assert draft_stale.draft_stale_body_on() is True
        finally:
            release_tenant(token)

    def test_a_fault_is_off(self, monkeypatch) -> None:
        def _boom() -> Any:
            raise RuntimeError("no settings")

        monkeypatch.setattr("acb_common.get_settings", _boom)
        assert draft_stale.draft_stale_body_on(ORG) is False


# ── 2. The shape of the SQL, DB-free ────────────────────────────────────────


class TestTheSqlShape:
    def test_both_bodies_carry_the_clear_in_the_set_and_the_guard(self) -> None:
        cols = dict(persist._SYNCED_COLUMNS)
        _, where = persist._ON_CONFLICT_UPDATE.split("\n   WHERE ", 1)
        for col in ("body_text", "body_html"):
            assert cols[col].startswith(f"CASE WHEN {persist._DRAFT_STALE} THEN ")
            assert cols[col] in where
        assert persist._DRAFT_STALE.count(":draft_stale_clear") == 1
        # The snippet is a preview, and it stays.
        assert "draft_stale" not in cols["snippet"]

    def test_the_bind_is_false_by_default(self) -> None:
        params = persist._message_params("acc", _Msg())
        assert params["draft_stale_clear"] is False

    async def test_the_mirror_takes_the_clock_under_the_flag(self, monkeypatch) -> None:
        seen: list[str] = []

        class _Db:
            async def execute(self, stmt: Any, _params: Any = None) -> Any:
                seen.append(str(stmt))
                return SimpleNamespace(fetchone=lambda: SimpleNamespace(id="r-1"))

        for value, want in (("", "now()"), ("*", "clock_timestamp()")):
            _flag(monkeypatch, value)
            seen.clear()
            await drafting._upsert_local_draft(
                _Db(),
                "acc",
                "pm-1",
                thread_id=None,
                owner_email="me@x.test",
                to_email="you@x.test",
                subject="s",
                body="b",
            )
            [sql] = seen
            assert f":has_att, {want}, now())" in sql
            assert f"received_at = {want}," in sql


# ── 3. R8: the upsert on a real database ────────────────────────────────────


def _draft(**kw: Any) -> _Msg:
    base = {
        "provider_message_id": _pmid(),
        "internet_message_id": None,
        "folder": "drafts",
        "body_text": "the old body",
        "body_html": "<p>the old body</p>",
        "snippet": "the old body",
        "attachments": [],
        "has_attachments": False,
    }
    return _Msg(**{**base, **kw})


def _edited(msg: _Msg, *, by: timedelta = timedelta(minutes=5), **kw: Any) -> _Msg:
    """The list of Graph after an edit in Outlook: headers only, a new date."""
    return replace(
        msg,
        body_text="",
        body_html=None,
        snippet="the new body",
        received_at=msg.received_at + by,
        **kw,
    )


def _body(db: Any, pmid: str) -> Any:
    with db.engine.connect() as c:
        return c.execute(
            text(
                "SELECT xmin::text AS xmin, body_text, body_html, snippet, "
                "received_at FROM email_messages "
                "WHERE account_id = :a AND provider_message_id = :p"
            ),
            {"a": db.account, "p": pmid},
        ).one()


async def _upsert(db: Any, msg: Any) -> bool:
    async with _tenant_conn(db) as conn:
        return await persist.upsert_message(conn, db.account, msg)


@_DB_GATE
class TestTheUpsertOnARealDatabase:
    async def test_an_edited_draft_clears_and_a_second_tick_writes_nothing(
        self, private_db, monkeypatch
    ) -> None:
        _flag(monkeypatch, "*")
        msg = _draft()
        await _upsert(private_db, msg)
        edited = _edited(msg)

        assert await _upsert(private_db, edited) is True
        first = _body(private_db, msg.provider_message_id)
        assert (first.body_text, first.body_html) == ("", None)
        assert first.snippet == "the new body"
        assert first.received_at == edited.received_at

        # The next tick: the same headers and the same date. No new version.
        assert await _upsert(private_db, edited) is False
        assert _body(private_db, msg.provider_message_id).xmin == first.xmin

    async def test_the_org_of_a_list_is_the_bound_tenant(self, private_db, monkeypatch) -> None:
        _flag(monkeypatch, private_db.org)
        msg = _draft()
        await _upsert(private_db, msg)
        await _upsert(private_db, _edited(msg))
        assert _body(private_db, msg.provider_message_id).body_text == "the old body"

        token = bind_tenant(private_db.org)
        try:
            await _upsert(private_db, _edited(msg, by=timedelta(minutes=9)))
        finally:
            release_tenant(token)
        assert _body(private_db, msg.provider_message_id).body_text == ""

    @pytest.mark.parametrize("case", ["inbox", "estimate", "margin", "flag-off"])
    async def test_the_body_stays(self, private_db, monkeypatch, case) -> None:
        """An inbox mail, an estimated date, a date inside the margin and the
        flag off each keep the stored body, as main does."""
        _flag(monkeypatch, "" if case == "flag-off" else "*")
        msg = _draft(folder="inbox" if case == "inbox" else "drafts")
        await _upsert(private_db, msg)
        edited = _edited(
            msg,
            by=timedelta(seconds=5) if case == "margin" else timedelta(minutes=5),
            received_at_estimated=case == "estimate",
        )

        await _upsert(private_db, edited)

        row = _body(private_db, msg.provider_message_id)
        assert (row.body_text, row.body_html) == ("the old body", "<p>the old body</p>")
        want = msg.received_at if case == "estimate" else edited.received_at
        assert row.received_at == want

    async def test_an_incoming_body_replaces_as_before(self, private_db, monkeypatch) -> None:
        """A Gmail draft carries its body, so the clear never runs for it."""
        _flag(monkeypatch, "*")
        msg = _draft()
        await _upsert(private_db, msg)
        new = replace(
            msg,
            body_text="the new body",
            body_html="<p>the new body</p>",
            received_at=msg.received_at + timedelta(minutes=5),
        )

        assert await _upsert(private_db, new) is True
        row = _body(private_db, msg.provider_message_id)
        assert (row.body_text, row.body_html) == ("the new body", "<p>the new body</p>")
        assert await _upsert(private_db, new) is False
        assert _body(private_db, msg.provider_message_id).xmin == row.xmin


# ── 4. R8: the seal and the send of a draft with an empty body ──────────────

LIVE_HTML = "<p>The text from Outlook.</p>"
LIVE_TEXT = "The text from Outlook."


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


def _live(provider: Any, *, fails: bool = False) -> AsyncMock:
    read = provider.get_message_body
    if fails:
        read.side_effect = RuntimeError("the read failed")
    else:
        read.return_value = SimpleNamespace(body_text="", body_html=LIVE_HTML)
    return read


def _make(m: Any, *, fails: bool = False) -> None:
    """Each provider of the box answers its live read as asked."""
    original = drafting.provider_session

    @asynccontextmanager
    async def _session(*a: Any, **kw: Any) -> Any:
        async with original(*a, **kw) as sess:
            _live(sess.provider, fails=fails)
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
    async def test_an_empty_body_is_read_live_and_stored(self, box, monkeypatch) -> None:
        _flag(monkeypatch, "*")
        _make(box)
        local = _seed(box, "")

        card = await _seal(box, local)

        assert card["body_text"] == LIVE_TEXT
        assert _row(box.admin, local).body_text == LIVE_TEXT
        # The live read of the body, then the read of the seal.
        assert box.providers[0].get_message_body.await_count == 2

    async def test_a_failed_read_shows_nothing(self, box, monkeypatch) -> None:
        _flag(monkeypatch, "*")
        _make(box, fails=True)
        local = _seed(box, "")

        with pytest.raises(HTTPException) as caught:
            await _seal(box, local)

        assert caught.value.status_code == 502
        assert caught.value.detail == drafting.DRAFT_TEXT_READ_FAILED_DETAIL
        assert _row(box.admin, local).body_text == ""

    async def test_the_flag_off_is_main(self, box, monkeypatch) -> None:
        _flag(monkeypatch, "")
        _make(box)
        local = _seed(box, "")

        card = await _seal(box, local)

        assert card["body_text"] == ""
        assert _row(box.admin, local).body_text == ""
        assert box.providers[0].get_message_body.await_count == 1


@_DB_GATE
class TestTheSend:
    async def test_a_signed_send_signs_the_live_text(self, box, monkeypatch) -> None:
        _flag(monkeypatch, "*")
        _sign(box, SIG)
        _make(box)
        local = _seed(box, "")

        assert await _send(box, local) == {"sent": True}

        [provider] = box.providers
        update = provider.update_draft.await_args.kwargs
        assert LIVE_TEXT in update["body_text"]
        assert SIG_TEXT in update["body_text"]
        provider.send_draft.assert_awaited_once_with("AAMk-1")
        assert _row(box.admin, local) is None

    async def test_a_failed_read_refuses_and_writes_nothing(self, box, monkeypatch) -> None:
        _flag(monkeypatch, "*")
        _sign(box, SIG)
        _make(box, fails=True)
        local = _seed(box, "")

        with pytest.raises(HTTPException) as caught:
            await _send(box, local)

        assert caught.value.status_code == 502
        assert caught.value.detail == draft_body.DRAFT_BODY_UNREAD_DETAIL
        [provider] = box.providers
        provider.update_draft.assert_not_awaited()
        provider.send_draft.assert_not_awaited()
        assert _row(box.admin, local).body_text == ""

    async def test_a_stored_body_makes_no_read(self, box, monkeypatch) -> None:
        _flag(monkeypatch, "*")
        _sign(box, SIG)
        _make(box)
        local = _seed(box, "The stored text.")

        await _send(box, local)

        [provider] = box.providers
        provider.get_message_body.assert_not_awaited()
        assert "The stored text." in provider.update_draft.await_args.kwargs["body_text"]

    async def test_an_unsigned_send_makes_no_read(self, box, monkeypatch) -> None:
        """An unsigned send with no chat card writes no body: Outlook sends
        its own draft."""
        _flag(monkeypatch, "*")
        _make(box)
        local = _seed(box, "")

        await _send(box, local)

        [provider] = box.providers
        provider.get_message_body.assert_not_awaited()
        provider.update_draft.assert_not_awaited()
        provider.send_draft.assert_awaited_once_with("AAMk-1")

    async def test_the_flag_off_is_main(self, box, monkeypatch) -> None:
        """Main signs the empty row: the signature alone goes over the draft."""
        _flag(monkeypatch, "")
        _sign(box, SIG)
        _make(box)
        local = _seed(box, "")

        await _send(box, local)

        [provider] = box.providers
        provider.get_message_body.assert_not_awaited()
        assert LIVE_TEXT not in provider.update_draft.await_args.kwargs["body_text"]
