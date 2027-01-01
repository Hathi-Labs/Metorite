"""EM-T4a-4 slice 4b (task 599): ``PUT /email/drafts`` holds no database session
while a mail provider takes a draft (``email_app_master_plan.md`` §10.4.6).

A real database (R8): it needs ``TENANT_LADDER_DATABASE_URL``, and a skip is not
a pass. The box, the counted sessions and the owner checks are the ones of
``test_email_attachment_no_session_r8``. Every name and address is made up.

Mutations (R7). Each one turns the named tests red:

* Put the ``signed_in_provider`` block of ``upsert_draft`` inside the session
  above it: ``no_session``.
* Take ``_save_turn`` out of ``upsert_draft``: ``two_saves`` and ``old_digest``.
* Move ``_store_draft_save`` below the ``signed_in_provider`` block:
  ``row_is_stored_before_the_token``.
* Drop the second run of ``_store_draft_save``: ``runs_once_more``.
* Give the move a session of its own: ``no_part_of_the_row``.
* Take ``_in_time`` out of ``upsert_draft``: ``takes_too_long`` and ``limit_of_a_save``.
* Count ``save_by`` from inside the turn: ``limit_of_a_save``.

Run: ``uv run pytest tests/unit/test_email_draft_save_no_session_r8.py -q``
"""
from __future__ import annotations

import asyncio
import uuid
from contextlib import asynccontextmanager
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("asyncpg")

import httpx
from acb_common.db import tenant_session
from email_ingestion.providers.base import ProviderSignInUnchecked
from fastapi import HTTPException
from gateway.routes.email import core
from gateway.routes.email.automation import drafting
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from structlog.testing import capture_logs

from tests.unit import _miq_mail_files as h
from tests.unit.test_email_attachment_no_session_r8 import (  # noqa: F401
    FAULTS,
    RAVI,
    _idle,
    _token,
    box,
    post,
)
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE


class _Drafts:
    """The draft calls of a provider. Each step fails when a session is open.

    ``kind`` is ``outlook`` (an update keeps the id), ``gmail`` (an update gives
    a new id, and a dead id is refused) or ``imap`` (no update)."""

    def __init__(self, w: Any, kind: str = "outlook") -> None:
        self.w, self.kind = w, kind
        self.steps: list[str] = []
        self.writes: list[dict[str, Any]] = []
        self.error: Exception | None = None
        self.html: Any = "<p>From the provider.</p>"
        #: Awaited inside each write, before the provider takes it.
        self.during: Any = None
        self.running = 0
        self.live: set[str] = set()

    def _step(self, name: str) -> None:
        _idle(self.w, name)
        self.steps.append(name)

    async def authenticate(self) -> bool:
        self._step("sign-in")
        return self.w.mail.signed_in

    async def get_message_body(self, _pmid: str) -> Any:
        self._step("html read")
        if isinstance(self.html, Exception):
            raise self.html
        return SimpleNamespace(body_text="", body_html=self.html)

    async def _take(self, name: str, pmid: str, kw: dict[str, Any]) -> None:
        self._step(name)
        assert self.running == 0 or self.w.may_overlap, "two writes run at one time"
        self.running += 1
        try:
            if self.during is not None:
                await self.during(kw)
            if self.error is not None:
                raise self.error
            self.writes.append({"call": name, "pmid": pmid, **kw})
        finally:
            self.running -= 1
        _idle(self.w, f"end of the {name}")

    async def create_draft(self, **kw: Any) -> str:
        await self._take("create", "", kw)
        return self._new_id()

    async def update_draft(self, pmid: str, **kw: Any) -> str:
        if self.kind == "imap":
            raise NotImplementedError
        if self.kind == "gmail" and self.live and pmid not in self.live:
            raise drafting.GmailDraftNotFound("gone")
        await self._take("update", pmid, kw)
        if self.kind == "outlook":
            return pmid
        self.live.clear()
        return self._new_id()

    async def trash_message(self, pmid: str) -> None:
        self._step("trash")
        self.writes.append({"call": "trash", "pmid": pmid})

    def _new_id(self) -> str:
        new = f"pd-{uuid.uuid4().hex[:10]}"
        self.live.add(new)
        return new

    def credentials_dirty(self) -> bool:
        return self.w.mail.credentials_dirty()

    def export_credentials(self) -> dict[str, str]:
        return self.w.mail.export_credentials()


@pytest.fixture
def w(post, monkeypatch):  # noqa: F811 — the fixture of slice 3
    """``w.save(...)`` saves a draft through the real loaders and owner checks."""
    w = post
    w.may_overlap = False
    w.sender = _Drafts(w)
    monkeypatch.setattr(drafting, "_is_gmail", lambda p: p.kind == "gmail")

    async def _save(*, who: str | None = None, org: str | None = None, **fields: Any) -> Any:
        return await drafting.upsert_draft(drafting.DraftUpsertRequest(**{
            "account_id": w.aid, "to": [RAVI], "subject": "Quote", "body": "Hello.",
            **fields}), user=h.user(who or w.owner, org or w.org))

    async def _in_app(**fields: Any) -> Any:
        async with h.as_app(w.p, fields.get("org") or w.org):
            return await _save(**fields)

    w.raw, w.save = _save, _in_app
    w.draft = h.mail(w.p, w.org, w.aid, folder="drafts")
    return w


def _row(w: Any, draft: str) -> Any:
    found = h.rows(w.p, "SELECT * FROM email_messages WHERE id = CAST(:d AS uuid)", d=draft)
    return found[0] if found else None


def _drafts(w: Any) -> list[Any]:
    return h.rows(w.p, "SELECT id, provider_message_id, body_text FROM email_messages "
                  "WHERE account_id = CAST(:a AS uuid) AND folder = 'drafts'", a=w.aid)


def _break_stores(w: Any, faults: list[Any], *, after_commit: bool = False) -> list[str]:
    """From now, each session of the drafting module meets the next fault. With
    *after_commit* the block commits, and then the connection drops."""
    real = drafting._tenant_session
    tried: list[str] = []

    @asynccontextmanager
    async def _session(*a: Any, **kw: Any):
        tried.append("try")
        fault = faults.pop(0) if faults else None
        if fault is not None and not after_commit:
            raise fault
        async with real(*a, **kw) as db:
            yield db
        if fault is not None:
            raise fault

    w.patch.setattr(drafting, "_tenant_session", _session)
    return tried


def _then_break(w: Any, faults: list[Any], **kw: Any) -> list[list[str]]:
    """Break the stores at the time that the provider takes the draft."""
    got: list[list[str]] = []

    async def _during(_kw: Any) -> None:
        got.append(_break_stores(w, faults, **kw))

    w.sender.during = _during
    return got


#: name → (the provider, the fields of the save, the steps in order).
SAVES = {
    "new": ("outlook", {}, ["sign-in", "create"]),
    "reply": ("outlook", {"reply": True}, ["sign-in", "create"]),
    "outlook-update": ("outlook", {"draft": True}, ["sign-in", "update"]),
    "keep-body": ("outlook", {"draft": True, "keep_body": True}, ["sign-in", "update"]),
    "gmail-update": ("gmail", {"draft": True}, ["sign-in", "update"]),
    "gmail-html": ("gmail", {"draft": True, "keep_html": True},
                   ["sign-in", "html read", "update"]),
    "imap-update": ("imap", {"draft": True}, ["sign-in", "create", "trash"]),
}


def _fields(w: Any, name: str) -> dict[str, Any]:
    kind, fields, _steps = SAVES[name]
    w.sender.kind = kind
    fields = dict(fields)
    if fields.pop("draft", False):
        fields["draft_id"] = w.draft
    if fields.pop("reply", False):
        fields["reply_to_message_id"] = w.mid
    return fields


# ── 1 and 2: no session at the provider ─────────────────────────────────────


@pytest.mark.parametrize("name", SAVES)
async def test_r8_no_session_is_open_while_a_draft_is_saved(w, name) -> None:
    """The provider fails each step that comes with a session open. The rotated
    token and the row land."""
    w.mail.dirty = True
    saved = await w.save(**_fields(w, name))
    assert w.sender.steps == SAVES[name][2] and w.mail.open_sessions == 0
    row = _row(w, saved["id"])
    assert row.body_text == ("See the file." if name == "keep-body" else "Hello.")
    assert "rotated" in _token(w)
    if "draft_id" in _fields(w, name):
        assert saved["id"] == w.draft and len(_drafts(w)) == 1
    assert saved.get("html") == {"gmail-update": "none", "gmail-html": "kept"}.get(name)


@pytest.mark.parametrize("name", ["new", "outlook-update"])
async def test_r8_the_draft_fence_can_fail(w, name) -> None:
    """The companion: a save inside a session of its caller goes red."""
    fields = _fields(w, name)
    async with h.as_app(w.p, w.org), drafting._tenant_session():
        with pytest.raises(AssertionError, match="a session is open across the sign-in"):
            await w.raw(**fields)
    assert w.sender.writes == []


async def test_r8_the_pool_half_of_the_draft_fence_can_fail(w) -> None:
    """The companion: a session of a module that no counter knows goes red."""
    async with h.as_app(w.p, w.org), tenant_session() as db:
        await db.execute(text("SELECT 1"))
        with pytest.raises(AssertionError, match="connections are out across the sign-in"):
            await w.raw()
    assert w.sender.writes == []


async def test_r8_the_count_is_the_one_of_the_task(w) -> None:
    """With two writers, a session of the writer beside this one does not count
    here. A session of the caller counts in the task that it starts."""
    w.mail.together = True
    opened, done = asyncio.Event(), asyncio.Event()

    async def _beside() -> None:
        async with drafting._tenant_session():
            opened.set()
            await done.wait()

    async def _started() -> None:
        _idle(w, "sign-in")

    async with h.as_app(w.p, w.org):
        other = asyncio.create_task(_beside())
        await asyncio.wait_for(opened.wait(), 10)
        _idle(w, "sign-in")
        w.mail.together = False
        assert w.mail.open_sessions == 1  # one writer: a session of any task counts
        w.mail.together = True
        done.set()
        await other
        async with drafting._tenant_session():
            with pytest.raises(AssertionError, match="a session is open across"):
                await asyncio.create_task(_started())


# ── 3: the id of the draft moves ────────────────────────────────────────────


@pytest.mark.parametrize("synced", [False, True], ids=["alone", "sync-first"])
async def test_r8_a_gmail_update_keeps_the_row_and_takes_the_new_id(w, synced) -> None:
    """With ``synced`` the sync stores the new id as a row of its own first."""
    w.sender.kind = "gmail"
    new_id = "pd-known"
    w.sender._new_id = lambda: new_id

    async def _sync(_kw: Any) -> None:
        if synced:
            copy = h.mail(w.p, w.org, w.aid, folder="drafts")
            h.seed(w.p, "UPDATE email_messages SET provider_message_id = :p "
                   "WHERE id = CAST(:d AS uuid)", p=new_id, d=copy)

    w.sender.during = _sync
    saved = await w.save(draft_id=w.draft, body="Second text.")
    assert saved["id"] == w.draft
    [row] = _drafts(w)
    assert (str(row.id), row.provider_message_id, row.body_text) == (
        w.draft, new_id, "Second text.")


# ── 4, 5 and 6: the crash rule of the store ─────────────────────────────────


@pytest.mark.parametrize("fault", FAULTS)
@pytest.mark.parametrize("name", SAVES)
async def test_r8_a_store_that_loses_the_database_runs_once_more(w, name, fault) -> None:
    fields = _fields(w, name)
    before = len(_drafts(w))
    tried = _then_break(w, [FAULTS[fault]()])
    saved = await w.save(**fields)
    assert len(tried[0]) == 2
    assert [c["call"] for c in w.sender.writes].count("trash") <= 1
    assert len([c for c in w.sender.writes if c["call"] != "trash"]) == 1
    assert _row(w, saved["id"]) is not None
    assert len(_drafts(w)) == before + (0 if "draft_id" in fields else 1)


@pytest.mark.parametrize("fault", FAULTS)
@pytest.mark.parametrize("name", ["new", "gmail-update"])
async def test_r8_two_lost_stores_raise_and_leave_no_part_of_the_row(w, name, fault) -> None:
    """The provider write runs once. No row holds the new id with the old text.
    The log names the class only."""
    fields = _fields(w, name)
    before = [tuple(r) for r in _drafts(w)]
    _then_break(w, [FAULTS[fault](), FAULTS[fault]()])
    with capture_logs() as logs, pytest.raises(type(FAULTS[fault]())):
        await w.save(**fields)
    assert len(w.sender.writes) == 1 and [tuple(r) for r in _drafts(w)] == before
    [line] = [e for e in logs if e["event"] == "email.draft_not_stored"]
    assert line["error"] == type(FAULTS[fault]()).__name__
    assert set(line) == {"event", "error", "log_level"}


async def test_r8_a_store_that_stops_after_the_move_leaves_no_part_of_the_row(w) -> None:
    """The move and the upsert are one block: the upsert loses the database, and
    the move goes back too."""
    w.sender.kind = "gmail"
    before = [tuple(r) for r in _drafts(w)]

    async def _lost(*_a: Any, **_k: Any) -> str:
        raise FAULTS["no-connection"]()

    w.patch.setattr(drafting, "_upsert_local_draft", _lost)
    with pytest.raises(type(FAULTS["no-connection"]())):
        await w.save(draft_id=w.draft, body="New text.")
    assert [tuple(r) for r in _drafts(w)] == before


async def test_r8_a_copy_that_the_sync_commits_late_does_not_fail_the_save(w) -> None:
    """The sync commits the new id between the drop of its copy and the move.
    The move meets the unique key, and the second run drops the copy."""
    w.sender.kind = "gmail"
    real, runs = drafting._move_local_draft, []

    async def _late(db: Any, aid: str, local: str, pmid: str) -> None:
        runs.append(pmid)
        if len(runs) > 1:
            return await real(db, aid, local, pmid)
        copy = h.mail(w.p, w.org, w.aid, folder="drafts")
        h.seed(w.p, "UPDATE email_messages SET provider_message_id = :p "
               "WHERE id = CAST(:d AS uuid)", p=pmid, d=copy)
        await db.execute(text(drafting._MOVE_LOCAL_DRAFT_SQL),
                         {"aid": aid, "id": local, "pmid": pmid})

    w.patch.setattr(drafting, "_move_local_draft", _late)
    assert (await w.save(draft_id=w.draft, body="New."))["id"] == w.draft
    [row] = _drafts(w)
    assert (str(row.id), row.provider_message_id, row.body_text) == (w.draft, runs[0], "New.")
    assert len(runs) == 2 and len(w.sender.writes) == 1


@pytest.mark.parametrize("name", ["new", "gmail-update", "outlook-update"])
async def test_r8_a_store_that_committed_and_then_lost_its_answer(w, name) -> None:
    """The connection drops at the commit, so the block runs again. One row
    stays, with one id."""
    fields = _fields(w, name)
    before = len(_drafts(w))
    tried = _then_break(w, [FAULTS["no-connection"]()], after_commit=True)
    saved = await w.save(**fields)
    assert len(tried[0]) == 2 and len(w.sender.writes) == 1
    assert len(_drafts(w)) == before + (0 if "draft_id" in fields else 1)
    if "draft_id" in fields:
        assert saved["id"] == w.draft


# ── 7, 8 and 9: the turn ────────────────────────────────────────────────────


async def _two(w: Any, first: dict[str, Any], second: dict[str, Any]) -> list[Any]:
    """Start *first*, and *second* when the provider holds the first one."""
    inside = asyncio.Event()

    async def _slow(kw: dict[str, Any]) -> None:
        if kw["body_text"] == "First.":
            inside.set()
            await asyncio.sleep(0.3)

    w.sender.during, w.mail.together = _slow, True
    async with h.as_app(w.p, w.org):
        one = asyncio.create_task(w.raw(body="First.", **first))
        await asyncio.wait_for(inside.wait(), 10)
        two = asyncio.create_task(w.raw(body="Second.", **second))
        return await asyncio.gather(one, two, return_exceptions=True)


@pytest.mark.parametrize("kind", ["outlook", "gmail", "imap"])
async def test_r8_two_saves_of_one_draft_run_in_turn(w, kind) -> None:
    """The provider fails two writes at one time. The row holds the second
    text, and the second save names the id that the first one gave."""
    w.sender.kind = kind
    got = await _two(w, {"draft_id": w.draft}, {"draft_id": w.draft.upper().replace("-", "")})
    assert [g["id"] for g in got] == [w.draft, w.draft]
    writes = [c for c in w.sender.writes if c["call"] != "trash"]
    assert [c["body_text"] for c in writes] == ["First.", "Second."]
    [row] = _drafts(w)
    assert row.body_text == "Second."
    if kind != "outlook":
        assert row.provider_message_id in w.sender.live


async def test_r8_the_turn_fence_can_fail(w) -> None:
    """The companion: with no turn, the two writes run at one time."""
    @asynccontextmanager
    async def _no_turn(_draft_id: Any):
        yield

    w.patch.setattr(drafting, "_save_turn", _no_turn)
    got = await _two(w, {"draft_id": w.draft}, {"draft_id": w.draft})
    assert any(isinstance(g, AssertionError) and "two writes" in str(g) for g in got)


async def test_r8_two_drafts_do_not_wait_for_each_other(w) -> None:
    w.may_overlap = True
    other = h.mail(w.p, w.org, w.aid, folder="drafts")
    await _two(w, {"draft_id": w.draft}, {"draft_id": other})
    assert [c["body_text"] for c in w.sender.writes] == ["Second.", "First."]


async def test_r8_a_save_past_the_wait_goes_on(w) -> None:
    w.may_overlap = True
    w.patch.setattr(drafting, "SAVE_TURN_WAIT_S", 0.05)
    got = await _two(w, {"draft_id": w.draft}, {"draft_id": w.draft})
    assert [g["id"] for g in got] == [w.draft, w.draft]
    assert [c["body_text"] for c in w.sender.writes] == ["Second.", "First."]
    assert not any(t.locked() for t in drafting._SAVE_TURNS.values())


async def test_r8_a_failed_save_gives_its_turn_back(w) -> None:
    w.sender.error = httpx.ConnectError("the provider is down")
    with pytest.raises(httpx.ConnectError):
        await w.save(draft_id=w.draft)
    w.sender.error = None
    async with asyncio.timeout(5):
        assert (await w.save(draft_id=w.draft))["id"] == w.draft


@pytest.mark.parametrize("name", SAVES)
async def test_r8_a_save_that_takes_too_long_stores_nothing(w, name) -> None:
    """Task 7265: a slow provider ends the save with 504. No row changes, no
    session stays open, the rotated token lands, and the turn is free."""
    w.mail.dirty = True
    fields = _fields(w, name)
    before = [tuple(r) for r in _drafts(w)]

    # A strong reference: a lock that nobody waits for leaves the weak dict.
    turns: list[asyncio.Lock] = []

    async def _hangs(_kw: Any) -> None:
        turns.extend(t for t in drafting._SAVE_TURNS.values() if t.locked())
        await asyncio.sleep(30)

    w.sender.during = _hangs
    with w.patch.context() as limit:
        limit.setattr(drafting, "SAVE_MAX_S", 3.0)
        async with asyncio.timeout(15):
            with pytest.raises(HTTPException) as caught:
                await w.save(**fields)
    assert (caught.value.status_code, caught.value.detail) == (
        504, drafting.SAVE_TOO_SLOW_DETAIL)
    # The provider had the write: the limit did not end a slow read before it.
    assert w.sender.steps[-1] in ("create", "update")
    assert w.sender.writes == [] and [tuple(r) for r in _drafts(w)] == before
    assert w.mail.open_sessions == 0 and "rotated" in _token(w)
    assert len(turns) == ("draft_id" in fields) and not any(t.locked() for t in turns)
    w.sender.during = None
    async with asyncio.timeout(5):
        assert (await w.save(**fields))["id"]


async def test_r8_the_wait_for_a_turn_counts_in_the_limit_of_a_save(w) -> None:
    """The Next proxy counts from the request, so the limit does too."""
    w.patch.setattr(drafting, "SAVE_MAX_S", 4.0)

    async def _slow(_kw: Any) -> None:
        await asyncio.sleep(2.5)

    w.sender.during, w.mail.together = _slow, True
    async with h.as_app(w.p, w.org):
        got = await asyncio.gather(
            *(w.raw(draft_id=w.draft) for _ in range(2)), return_exceptions=True)
    late = [g for g in got if isinstance(g, HTTPException)]
    assert [g.status_code for g in late] == [504] and len(w.sender.writes) == 1


async def test_r8_an_old_digest_after_the_save_before_it_is_412(w) -> None:
    """The digest is read inside the turn, so the text of the first save counts."""
    async with h.as_app(w.p, w.org), drafting._tenant_session() as db:
        digest = drafting.draft_digest(await drafting._fetch_message_dict(db, w.draft))
    first, second = await _two(
        w, {"draft_id": w.draft}, {"draft_id": w.draft, "expect_digest": digest})
    assert first["id"] == w.draft
    assert isinstance(second, HTTPException) and second.status_code == 412
    assert w.sender.steps == ["sign-in", "update"]


# ── 10: the token ───────────────────────────────────────────────────────────


async def test_r8_a_failed_write_still_stores_the_token(w) -> None:
    w.mail.dirty = True
    w.sender.error = httpx.ConnectError("the provider is down")
    before = [tuple(r) for r in _drafts(w)]
    with pytest.raises(httpx.ConnectError):
        await w.save(draft_id=w.draft, body="New.")
    assert "rotated" in _token(w) and [tuple(r) for r in _drafts(w)] == before


@pytest.mark.parametrize("hangs", [False, True], ids=["fails", "hangs"])
async def test_r8_the_row_is_stored_before_the_token(w, hangs) -> None:
    """A token store that fails or hangs changes no answer. The row is
    committed when it starts."""
    w.mail.dirty = True
    seen: list[str] = []

    async def _store(*_a: Any, **_k: Any) -> None:
        seen.append(_row(w, w.draft).body_text)
        if hangs:
            await asyncio.sleep(60)
        raise ConnectionRefusedError("the database is away")

    w.patch.setattr(core, "_persist_rotated_creds", _store)
    w.patch.setattr(core, "TOKEN_STORE_LIMIT_S", 0.1)
    assert (await w.save(draft_id=w.draft, body="New."))["id"] == w.draft
    assert seen == ["New."]


# ── 11 and 12: who may save ─────────────────────────────────────────────────


async def test_r8_a_foreign_save_is_404_with_no_sign_in(w) -> None:
    """Another member, the same address in another organization, and a draft
    of another mailbox."""
    noah = f"noah{h.SUFFIX}"
    theirs = h.mail(w.p, w.org, h.account(w.p, w.org, noah), folder="drafts")
    for fields in ({"who": noah}, {"org": w.p.org_b}, {"draft_id": theirs},
                   {"who": noah, "draft_id": w.draft}):
        with pytest.raises(HTTPException) as err:
            await w.save(**fields)
        assert err.value.status_code == 404
    assert w.sender.steps == []


async def test_r8_access_that_ends_during_the_write_still_stores_the_row(w) -> None:
    """The row mirrors a write that happened. A 404 would leave a dead id."""
    async def _moved(_kw: Any) -> None:
        h.seed(w.p, "UPDATE email_accounts SET user_id = :u WHERE id = CAST(:a AS uuid)",
               u=f"noah{h.SUFFIX}", a=w.aid)

    w.sender.kind, w.sender.during = "gmail", _moved
    assert (await w.save(draft_id=w.draft, body="New."))["id"] == w.draft
    assert _row(w, w.draft).provider_message_id in w.sender.live
    with pytest.raises(HTTPException) as err:
        await w.save(draft_id=w.draft, body="Newer.")
    assert err.value.status_code == 404


async def test_r8_a_mailbox_removed_during_the_write_leaves_no_row(w) -> None:
    async def _gone(_kw: Any) -> None:
        h.seed(w.p, "DELETE FROM email_accounts WHERE id = CAST(:a AS uuid)", a=w.aid)
        w.tried = _break_stores(w, [])

    w.sender.during = _gone
    with pytest.raises(IntegrityError):
        await w.save(draft_id=w.draft)
    assert len(w.tried) == 1 and _drafts(w) == []


# ── 13 and 14: the answers of before ────────────────────────────────────────


async def test_r8_a_refused_sign_in_is_401_and_an_unchecked_one_goes_up(w) -> None:
    w.mail.signed_in = False
    with pytest.raises(HTTPException) as err:
        await w.save()
    assert (err.value.status_code, err.value.detail) == (401, core.SIGN_IN_REFUSED)

    async def _no_answer() -> bool:
        raise ProviderSignInUnchecked("Outlook", "token endpoint", "timeout")

    w.patch.setattr(w.sender, "authenticate", _no_answer)
    with pytest.raises(ProviderSignInUnchecked):
        await w.save()
    assert w.sender.writes == []


async def test_r8_a_draft_that_left_gmail_is_409_and_keeps_the_row(w) -> None:
    w.sender.kind, w.sender.live = "gmail", {"another-id"}
    before = [tuple(r) for r in _drafts(w)]
    with pytest.raises(HTTPException) as err:
        await w.save(draft_id=w.draft)
    assert (err.value.status_code, err.value.detail) == (409, drafting.DRAFT_CHANGED_DETAIL)
    assert [tuple(r) for r in _drafts(w)] == before


async def test_r8_a_failed_html_read_is_lost_and_still_saves(w) -> None:
    fields = _fields(w, "gmail-html")
    w.sender.html = httpx.ConnectError("the provider is down")
    saved = await w.save(**fields)
    assert saved["html"] == "lost" and "body_html" not in w.sender.writes[0]


async def test_r8_an_imap_update_names_the_stored_parent(w) -> None:
    """The parent is read in the first block, because no session is open later."""
    h.seed(w.p, "UPDATE email_messages SET thread_refs = :r "
           "WHERE id = CAST(:d AS uuid)", r=["<a@acme.example>", "<b@acme.example>"], d=w.draft)
    await w.save(**_fields(w, "imap-update"))
    assert w.sender.writes[0]["reply_to_message_id"] == "<b@acme.example>"
