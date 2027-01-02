"""EM-T4a-4 slice 5 (task 599, and the send half of task 7266): ``POST
/email/drafts/send`` holds no database session while a mail provider answers,
and a stored claim keeps one draft to one mail (``email_app_master_plan.md``,
"Slice 5"). Migration ``email_draft_sends``.

A real database (R8): it needs ``TENANT_LADDER_DATABASE_URL``, and a skip is not
a pass. The box, the counted sessions and the owner checks are the ones of
``test_email_attachment_no_session_r8``. Every name and address is made up.

Mutations (R7). Each one turns the named tests red:

* Put the ``signed_in_provider`` block of ``send_draft_endpoint`` inside the
  session above it: ``no_session``.
* Take ``claim_draft_send`` out of the route: ``two_sends``.
* Let a cancel in ``sending`` delete the claim: ``cancel``.
* Take over an ``unsure`` claim without the check of the provider id:
  ``crash_rule`` and ``new_provider_draft``.
* Read the claim after the draft row: ``another_one_ends``.
* Raise the 409 of the warning inside the session: ``warning_is_stored``.
* Drop the token from ``CLAIM_STAGE_SQL``: ``lost_its_claim``.
* Drop the claim for each fault of a send: ``fault_of_the_send``.
* Put the last session below the ``signed_in_provider`` block:
  ``row_goes_before_the_token``.
* Take ``organization_id`` out of the key: ``two_organizations``.

Run: ``uv run pytest tests/unit/test_email_draft_send_no_session_r8.py -q``
"""
from __future__ import annotations

import asyncio
import smtplib
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("asyncpg")

import httpx
from acb_common import member_actions
from acb_common.db import tenant_session
from email_ingestion.providers.base import ProviderDidNotAnswer, ProviderMailTooLarge
from fastapi import BackgroundTasks, HTTPException
from gateway.routes.email import core
from gateway.routes.email.automation import draft_claim, drafting
from gateway.routes.email.signature import SignatureForms
from gateway.routes.email.transport import send as snd
from sqlalchemy import text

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

SIGNED = SignatureForms(stored="<p>Mia of Acme</p>", full="<p>Mia of Acme</p>")
PLAIN = SignatureForms(stored="", full="")
KINDS = ("gmail", "outlook", "imap")


def _status_error(code: int) -> httpx.HTTPStatusError:
    asked = httpx.Request("POST", "https://mail.example/send")
    return httpx.HTTPStatusError(
        str(code), request=asked, response=httpx.Response(code, request=asked))


class _Sends:
    """The send calls of a provider, which keeps its drafts and its mails.

    ``gmail`` gives a new id at an update, ``outlook`` keeps the id, and both
    refuse a draft that went. ``imap`` has no draft send. ``open_at`` names
    each step that ran with a session open."""

    def __init__(self, w: Any, kind: str) -> None:
        self.w, self.kind = w, kind
        self.steps: list[str] = []
        self.mails: list[str] = []
        self.live: set[str] = set()
        #: Awaited inside the send, before the provider takes the mail.
        self.during: Any = None
        self.during_update: Any = None
        #: Raised by the send. ``late`` raises it after the provider took the mail.
        self.error: BaseException | None = None
        self.late = False
        self.html = "<p>From the provider.</p>"
        self.last_refused: frozenset[str] = frozenset()
        if kind == "imap":
            self.mail_started = False

    def _step(self, name: str) -> None:
        self.steps.append(name)
        _idle(self.w, name)

    async def authenticate(self) -> bool:
        self._step("sign-in")
        return self.w.mail.signed_in

    async def get_message_body(self, _pmid: str) -> Any:
        self._step("html read")
        return SimpleNamespace(body_text="", body_html=self.html)

    async def get_draft_recipients(self, _pmid: str) -> dict[str, list[str]]:
        self._step("people read")
        return {"to": [RAVI], "cc": [], "bcc": []}

    async def update_draft(self, pmid: str, **_kw: Any) -> str:
        if self.kind == "imap":
            raise NotImplementedError
        self._step("update")
        self._known(pmid)
        if self.during_update is not None:
            await self.during_update()
        if self.kind == "outlook":
            return pmid
        self.live.discard(pmid)
        new = f"pd-{uuid.uuid4().hex[:10]}"
        self.live.add(new)
        return new

    def _known(self, pmid: str) -> None:
        if pmid in self.live:
            return
        if self.kind == "gmail":
            raise drafting.GmailDraftNotFound("gone")
        raise _status_error(404)

    async def _take(self, name: str, pmid: str | None) -> None:
        self._step(name)
        if self.during is not None:
            await self.during()
        if self.error is not None and not self.late:
            raise self.error
        if pmid is not None:
            self._known(pmid)
            self.live.discard(pmid)
        self.mails.append(pmid or "new")
        if self.error is not None:
            raise self.error
        _idle(self.w, f"end of the {name}")

    async def send_draft(self, pmid: str) -> None:
        if self.kind == "imap":
            raise NotImplementedError
        await self._take("send", pmid)

    async def send_message(self, **_kw: Any) -> str:
        await self._take("new mail", None)
        return "sent-1"

    def credentials_dirty(self) -> bool:
        return self.w.mail.credentials_dirty()

    def export_credentials(self) -> dict[str, str]:
        return self.w.mail.export_credentials()


@pytest.fixture
def w(post, monkeypatch):  # noqa: F811 — the fixture of slice 3
    """``w.go()`` sends the draft through the real loaders and owner checks."""
    w = post
    real = draft_claim._tenant_session

    @asynccontextmanager
    async def _counted(*a: Any, **kw: Any):
        async with real(*a, **kw) as db:
            w.mail.open_sessions += 1
            try:
                yield db
            finally:
                w.mail.open_sessions -= 1

    monkeypatch.setattr(draft_claim, "_tenant_session", _counted)
    monkeypatch.setattr(drafting, "_is_gmail", lambda p: p.kind == "gmail")

    async def _trash(provider: Any, *_a: Any) -> None:
        provider._step("trash")

    monkeypatch.setattr(drafting, "trash_checked", _trash)
    w.forms = PLAIN

    async def _forms(db: Any, _account: str) -> SignatureForms:
        await db.execute(text("SELECT 1"))
        return w.forms

    monkeypatch.setattr(drafting, "signature_forms", _forms)
    w.draft = h.mail(w.p, w.org, w.aid, folder="drafts")
    h.seed(w.p, "UPDATE email_messages SET to_addresses = CAST(:t AS jsonb) "
           "WHERE id = CAST(:d AS uuid)", t=f'[{{"email": "{RAVI}"}}]', d=w.draft)

    def _be(kind: str) -> _Sends:
        w.sender = _Sends(w, kind)
        w.sender.live.add(_row(w).provider_message_id)
        return w.sender

    async def _raw(*, who: str | None = None, org: str | None = None, **fields: Any) -> Any:
        w.tasks = BackgroundTasks()
        return await drafting.send_draft_endpoint(
            drafting.DraftSendRequest(
                **{"account_id": w.aid, "draft_id": w.draft, **fields}),
            w.tasks, h.user(who or w.owner, org or w.org))

    async def _go(**fields: Any) -> Any:
        async with h.as_app(w.p, fields.get("org") or w.org):
            return await _raw(**fields)

    w.be, w.raw, w.go = _be, _raw, _go
    _be("gmail")
    return w


def _row(w: Any) -> Any:
    found = h.rows(w.p, "SELECT * FROM email_messages WHERE id = CAST(:d AS uuid)", d=w.draft)
    return found[0] if found else None


def _claim(w: Any) -> Any:
    found = h.rows(w.p, "SELECT * FROM email_draft_sends WHERE draft_id = "
                   "CAST(:d AS uuid)", d=w.draft)
    return found[0] if found else None


def _leave(w: Any, stage: str, *, age: float, pid: str | None = None) -> str:
    """The claim that a send left, *age* seconds ago."""
    token = str(uuid.uuid4())
    h.seed(w.p, "INSERT INTO email_draft_sends (organization_id, draft_id, account_id, "
           "token, stage, provider_message_id, stage_at) VALUES (CAST(:o AS uuid), "
           "CAST(:d AS uuid), CAST(:a AS uuid), CAST(:t AS uuid), :s, :p, "
           "clock_timestamp() - make_interval(secs => :age))",
           o=w.org, d=w.draft, a=w.aid, t=token, s=stage, p=pid, age=age)
    return token


def _older(w: Any, secs: float) -> None:
    h.seed(w.p, "UPDATE email_draft_sends SET stage_at = stage_at - "
           "make_interval(secs => :s) WHERE draft_id = CAST(:d AS uuid)", s=secs, d=w.draft)


async def _refused(call: Any, status: int, detail: Any = None) -> None:
    with pytest.raises(HTTPException) as err:
        await call
    assert err.value.status_code == status, err.value.detail
    if detail is not None:
        assert err.value.detail == detail


# ── 1: no session at the provider ───────────────────────────────────────────

SENDS = {
    ("gmail", "plain"): ["sign-in", "send"],
    ("outlook", "plain"): ["sign-in", "send"],
    ("imap", "plain"): ["sign-in", "new mail", "trash"],
    ("gmail", "signed"): ["sign-in", "html read", "update", "send"],
    ("outlook", "signed"): ["sign-in", "update", "send"],
    ("imap", "signed"): ["sign-in", "new mail", "trash"],
}


@pytest.mark.parametrize(("kind", "how"), SENDS, ids=lambda v: v)
async def test_r8_no_session_is_open_while_a_draft_is_sent(w, kind, how) -> None:
    """The provider fails each step that comes with a session open. The rotated
    token lands, and the row and the claim go."""
    w.be(kind)
    w.forms = SIGNED if how == "signed" else PLAIN
    w.mail.dirty = True
    assert await w.go() == {"sent": True}
    assert w.sender.steps == SENDS[kind, how] and len(w.sender.mails) == 1
    assert _row(w) is None and _claim(w) is None
    assert w.mail.open_sessions == 0 and "rotated" in _token(w)
    assert len(w.tasks.tasks) == 3


@pytest.mark.parametrize("kind", KINDS)
async def test_r8_no_session_is_open_while_a_card_send_is_checked(w, kind) -> None:
    """With ``expect`` the route reads the people of the provider draft too."""
    w.be(kind)
    expect = drafting.DraftExpect(to=[RAVI], cc=[], bcc=[])
    assert await w.go(expect=expect) == {"sent": True}
    assert w.sender.steps[0] == "sign-in" and len(w.sender.mails) == 1
    assert "people read" in w.sender.steps or kind == "imap"


async def test_r8_the_send_fence_can_fail(w) -> None:
    """The companion: a send inside a session of its caller goes red."""
    async with h.as_app(w.p, w.org), drafting._tenant_session():
        with pytest.raises(AssertionError, match="a session is open across the sign-in"):
            await w.raw()
    assert w.sender.mails == []


async def test_r8_the_pool_half_of_the_send_fence_can_fail(w) -> None:
    """The companion: a session of a module that no counter knows goes red."""
    async with h.as_app(w.p, w.org), tenant_session() as db:
        await db.execute(text("SELECT 1"))
        with pytest.raises(AssertionError, match="connections are out across the sign-in"):
            await w.raw()
    assert w.sender.mails == []


# ── 2: one draft, one mail ──────────────────────────────────────────────────


@pytest.mark.parametrize("kind", KINDS)
async def test_r8_two_sends_at_one_time_send_one_mail(w, kind) -> None:
    """The second send comes while the first one waits in the provider."""
    w.be(kind)
    got: list[Any] = []

    async def _second() -> None:
        w.sender.during = None
        try:
            got.append(await w.raw())
        except HTTPException as exc:
            got.append((exc.status_code, exc.detail))

    w.sender.during = _second
    assert await w.go() == {"sent": True}
    assert got == [(409, draft_claim.DRAFT_SENDING_DETAIL)]
    assert len(w.sender.mails) == 1 and _claim(w) is None


async def test_r8_six_sends_that_start_together_send_one_mail(w) -> None:
    w.be("imap")
    w.mail.together = True
    w.sender.during = lambda: asyncio.sleep(0.3)
    async with h.as_app(w.p, w.org):
        got = await asyncio.gather(*[w.raw() for _ in range(6)], return_exceptions=True)
    assert got.count({"sent": True}) == 1, got
    assert all(g.status_code in (404, 409) for g in got if isinstance(g, HTTPException))
    assert len(w.sender.mails) == 1


@pytest.mark.parametrize("when", ["before-the-claim", "before-the-row"])
@pytest.mark.parametrize("kind", KINDS)
async def test_r8_a_send_that_starts_as_another_one_ends_sends_nothing(w, kind, when) -> None:
    """The first send deletes its row and its claim in one commit, between two
    reads of the second one. Mutation: read the claim after the row."""
    w.be(kind)
    _leave(w, "sending", age=1, pid=_row(w).provider_message_id)

    def _ends() -> None:
        with w.p.admin_engine.begin() as c:
            for table, key in (("email_messages", "id"), ("email_draft_sends", "draft_id")):
                c.execute(text(f"DELETE FROM {table} WHERE {key} = CAST(:d AS uuid)"),
                          {"d": w.draft})

    if when == "before-the-claim":
        real = drafting.claim_draft_send

        async def _claim_after(*a: Any, **kw: Any) -> Any:
            _ends()
            return await real(*a, **kw)

        w.patch.setattr(drafting, "claim_draft_send", _claim_after)
    else:
        real_read = drafting.read_claim

        async def _read_then(*a: Any) -> Any:
            held = await real_read(*a)
            _ends()
            return held

        w.patch.setattr(drafting, "read_claim", _read_then)
    with pytest.raises(HTTPException) as err:
        await w.go()
    assert err.value.status_code == (409 if when == "before-the-claim" else 404)
    assert w.sender.steps == [] and w.sender.mails == [] and _claim(w) is None


async def test_r8_a_send_of_the_gateway_of_before_keeps_a_new_one_out(w, app_engine) -> None:  # noqa: F811
    """That one holds the advisory lock through its provider call (a deploy)."""
    with app_engine.connect() as c, c.begin():
        c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": w.org})
        assert c.execute(text(drafting.DRAFT_SEND_LOCK_SQL), {"id": w.draft}).scalar()
        await _refused(w.go(), 409, draft_claim.DRAFT_SENDING_DETAIL)
    assert w.sender.steps == [] and _claim(w) is None
    assert await w.go() == {"sent": True}


async def test_r8_a_send_that_lost_its_claim_sends_nothing(w) -> None:
    """Another send took the claim over during the signing update."""
    w.forms = SIGNED
    other = str(uuid.uuid4())

    async def _taken() -> None:
        h.seed(w.p, "UPDATE email_draft_sends SET token = CAST(:t AS uuid) "
               "WHERE draft_id = CAST(:d AS uuid)", t=other, d=w.draft)

    w.sender.during_update = _taken
    await _refused(w.go(), 409, draft_claim.DRAFT_SENDING_DETAIL)
    assert w.sender.mails == []
    assert str(_claim(w).token) == other, "a send must not delete the claim of another one"


# ── 3: the crash rule ───────────────────────────────────────────────────────

SENDING, UNSURE = draft_claim.DRAFT_SENDING_DETAIL, draft_claim.DRAFT_UNSURE_DETAIL
#: (stage, age, the claim names the provider draft of the row) → the answer.
CRASHES = {
    "checking-young": ("checking", 20, False, SENDING),
    "checking-old": ("checking", 200, False, None),
    "sending-young": ("sending", 170, True, SENDING),
    "sending-old-same-draft": ("sending", 200, True, None),
    "sending-old-no-draft": ("sending", 200, False, UNSURE),
    "unsure-same-draft": ("unsure", 1, True, None),
    "unsure-no-draft": ("unsure", 1, False, UNSURE),
    "warned-young": ("warned", 1, False, UNSURE),
    "warned-old": ("warned", 30, False, None),
}


@pytest.mark.parametrize("name", CRASHES)
@pytest.mark.parametrize("kind", KINDS)
async def test_r8_the_crash_rule(w, kind, name) -> None:
    stage, age, same, answer = CRASHES[name]
    w.be(kind)
    _leave(w, stage, age=age, pid=_row(w).provider_message_id if same else None)
    if answer is None:
        assert await w.go() == {"sent": True}
        assert len(w.sender.mails) == 1 and _claim(w) is None
        return
    await _refused(w.go(), 409, answer)
    assert w.sender.steps == []
    assert _claim(w).stage == ("warned" if answer == UNSURE else stage)


@pytest.mark.parametrize("kind", ["gmail", "outlook"])
async def test_r8_a_draft_that_went_before_the_crash_does_not_go_again(w, kind) -> None:
    """The gateway died after the provider took the draft. The claim is taken
    over, and the provider refuses the draft."""
    w.be(kind)
    pid = _row(w).provider_message_id
    _leave(w, "sending", age=200, pid=pid)
    w.sender.live.discard(pid)
    with pytest.raises(HTTPException if kind == "gmail" else httpx.HTTPStatusError):
        await w.go()
    assert w.sender.mails == []


async def test_r8_a_new_provider_draft_on_the_row_is_no_proof(w) -> None:
    """The chat wrote a fresh provider draft on the same row after the send
    that stopped. Its id is alive, and the first mail can still have gone."""
    w.be("outlook")
    _leave(w, "sending", age=200, pid="the-draft-of-before")
    await _refused(w.go(), 409, UNSURE)
    assert w.sender.mails == []


async def test_r8_the_warning_is_stored_and_the_next_press_sends(w) -> None:
    w.be("imap")
    _leave(w, "unsure", age=1)
    await _refused(w.go(), 409, UNSURE)
    await _refused(w.go(), 409, UNSURE)  # a double click
    assert w.sender.mails == []
    _older(w, draft_claim.WARNED_WAIT_S + 1)
    assert await w.go() == {"sent": True}
    assert len(w.sender.mails) == 1


async def test_r8_a_job_does_not_use_up_the_warning(w) -> None:
    """A schedule meets the claim at night. The member still reads the warning."""
    w.be("imap")
    _leave(w, "sending", age=200)
    with member_actions.job_acts():
        await _refused(w.go(), 409, UNSURE)
    assert _claim(w).stage == "sending"
    await _refused(w.go(), 409, UNSURE)
    _older(w, 60)
    with member_actions.job_acts():  # the press of the member, not of the job
        await _refused(w.go(), 409, UNSURE)
    assert _claim(w).stage == "warned" and w.sender.mails == []


@pytest.mark.parametrize("held", ["checking", "sending", None])
async def test_r8_a_claim_that_moves_after_the_read_is_not_taken(w, held) -> None:
    """An old send wakes up, or a claim appears, between the read and the write.
    The signed IMAP send writes ``sending`` two times, first with its draft.
    Mutations: drop the stage or the provider draft from ``CLAIM_TAKE_SQL``, or
    the 409 of a lost insert."""
    w.be("imap")
    pid = _row(w).provider_message_id if held == "sending" else None
    token = _leave(w, held, age=200, pid=pid) if held else ""
    real = drafting.claim_draft_send

    async def _moved_first(*a: Any, **kw: Any) -> Any:
        if held:
            h.seed(w.p, "UPDATE email_draft_sends SET stage = 'sending', stage_at = now(), "
                   "provider_message_id = NULL "
                   "WHERE draft_id = CAST(:d AS uuid)", d=w.draft)
        else:
            _leave(w, "sending", age=0)
        return await real(*a, **kw)

    w.patch.setattr(drafting, "claim_draft_send", _moved_first)
    await _refused(w.go(), 409, SENDING)
    assert w.sender.steps == [] and _claim(w).stage == "sending"
    assert not token or str(_claim(w).token) == token


async def test_r8_a_save_does_not_clear_the_claim(w) -> None:
    """The composer saves and then sends, so a save is no answer to the warning."""
    w.be("imap")
    _leave(w, "sending", age=200)
    h.seed(w.p, "UPDATE email_messages SET body_text = 'A new text.' "
           "WHERE id = CAST(:d AS uuid)", d=w.draft)
    await _refused(w.go(), 409, UNSURE)
    assert w.sender.mails == []


async def test_r8_an_old_claim_with_no_draft_is_swept(w) -> None:
    gone = str(uuid.uuid4())
    kept, w.draft = w.draft, gone
    _leave(w, "sending", age=8 * 86400)
    w.draft = kept
    assert await w.go() == {"sent": True}
    assert h.rows(w.p, "SELECT 1 FROM email_draft_sends WHERE draft_id = "
                  "CAST(:d AS uuid)", d=gone) == []


async def test_r8_an_old_claim_of_a_live_draft_stays(w) -> None:
    w.be("imap")
    _leave(w, "sending", age=8 * 86400)
    await _refused(w.go(), 409, UNSURE)
    assert _claim(w).stage == "warned" and w.sender.mails == []


# ── 4: a stop and a fault ───────────────────────────────────────────────────


async def _stop_at(w: Any, place: str) -> None:
    at = asyncio.Event()

    async def _hang() -> None:
        at.set()
        await asyncio.sleep(30)

    setattr(w.sender, place, _hang)
    async with h.as_app(w.p, w.org):
        job = asyncio.create_task(w.raw())
        await asyncio.wait_for(at.wait(), 10)
        job.cancel()
        with pytest.raises(asyncio.CancelledError):
            await job


async def test_r8_a_cancel_before_the_send_frees_the_draft(w) -> None:
    w.forms = SIGNED
    await _stop_at(w, "during_update")
    assert _claim(w) is None and w.sender.mails == []
    w.sender.during_update = None
    assert await w.go() == {"sent": True}


@pytest.mark.parametrize("kind", KINDS)
async def test_r8_a_cancel_in_the_send_keeps_the_claim(w, kind) -> None:
    """🔴 The SMTP thread goes on after a cancel, so the claim must stay."""
    w.be(kind)
    await _stop_at(w, "during")
    claim = _claim(w)
    assert claim.stage == "sending"
    assert (claim.provider_message_id is None) == (kind == "imap")
    w.sender.during = None
    await _refused(w.go(), 409, SENDING)
    assert w.sender.mails == []


NOT_SENT = {
    "400": ("outlook", lambda: _status_error(400)),
    "429": ("gmail", lambda: _status_error(429)),
    "too-large": ("outlook", lambda: HTTPException(status_code=413, detail="large")),
    "too-slow": ("gmail", lambda: snd.ProviderTooSlow()),
    "smtp-too-large": ("imap", lambda: ProviderMailTooLarge(1, None)),
    "smtp-too-slow": ("imap", lambda: snd.ProviderTooSlow()),
    "no-smtp-host": ("imap", lambda: ValueError("Missing SMTP configuration: smtp_host")),
    "smtp-no": ("imap", lambda: smtplib.SMTPDataError(554, b"no")),
    "smtp-people": ("imap", lambda: smtplib.SMTPRecipientsRefused({RAVI: (550, b"no")})),
    "smtp-not-started": ("imap", lambda: ConnectionRefusedError("no server")),
}
MAYBE_SENT = {
    "no-answer": ("gmail", lambda: ProviderDidNotAnswer("Gmail", "send")),
    "dropped": ("outlook", lambda: httpx.ReadError("dropped")),
    "408": ("outlook", lambda: _status_error(408)),
    "502": ("outlook", lambda: _status_error(502)),
    "smtp-dropped": ("imap", lambda: smtplib.SMTPServerDisconnected("closed")),
}


@pytest.mark.parametrize("name", [*NOT_SENT, *MAYBE_SENT])
async def test_r8_the_fault_of_the_send_sets_the_claim(w, name) -> None:
    sure = name in NOT_SENT
    kind, fault = (NOT_SENT if sure else MAYBE_SENT)[name]
    w.be(kind)
    w.sender.error = fault()
    if kind == "imap":
        w.sender.mail_started = name not in ("smtp-not-started", "no-smtp-host")
    with pytest.raises(Exception) as err:
        await w.go()
    assert not isinstance(err.value, AssertionError)
    if name in ("smtp-too-large", "smtp-too-slow"):  # words for the member, never a 500
        assert err.value.status_code == (413 if name == "smtp-too-large" else 504)
    assert _row(w) is not None
    if sure:
        assert _claim(w) is None
        w.sender.error = None
        assert await w.go() == {"sent": True}
    else:
        assert _claim(w).stage == "unsure"
        assert _claim(w).provider_message_id == (
            None if kind == "imap" else _row(w).provider_message_id)


async def test_r8_an_imap_mail_that_went_with_no_answer_does_not_go_twice(w) -> None:
    """The member presses Send again after the server took the mail."""
    w.be("imap")
    w.sender.mail_started = True
    w.sender.error, w.sender.late = smtplib.SMTPServerDisconnected("closed"), True
    with pytest.raises(smtplib.SMTPServerDisconnected):
        await w.go()
    w.sender.error = None
    await _refused(w.go(), 409, UNSURE)
    assert len(w.sender.mails) == 1


async def test_r8_a_failed_send_keeps_the_row_on_the_signed_draft(w) -> None:
    w.forms = SIGNED
    before = _row(w).provider_message_id
    w.sender.error = _status_error(400)
    with pytest.raises(httpx.HTTPStatusError):
        await w.go()
    now = _row(w).provider_message_id
    assert now != before and w.sender.live == {now}
    w.sender.error = None
    assert await w.go() == {"sent": True}


# ── 5: after the mail went ──────────────────────────────────────────────────


def _break_stores(w: Any, faults: list[Any]) -> None:
    """From now, each session of the drafting module meets the next fault."""
    real = drafting._tenant_session

    @asynccontextmanager
    async def _session(*a: Any, **kw: Any):
        if faults:
            raise faults.pop(0)
        async with real(*a, **kw) as db:
            yield db

    w.patch.setattr(drafting, "_tenant_session", _session)


@pytest.mark.parametrize("times", [1, 2])
async def test_r8_a_lost_database_after_the_send_still_answers_sent(w, times) -> None:
    """Once: the second write removes the row and the claim. Twice: the answer
    says ``recorded`` False, and the claim stays and guards the draft."""
    w.be("imap")
    faults = [FAULTS["no-connection"]() for _ in range(times)]

    async def _during() -> None:
        _break_stores(w, faults)

    w.sender.during = _during
    got = await w.go()
    assert got["sent"] is True and len(w.sender.mails) == 1
    if times == 1:
        assert _row(w) is None and _claim(w) is None
        return
    assert got["recorded"] is False and _claim(w).stage == "sending"
    w.sender.during = None
    await _refused(w.go(), 409, SENDING)
    _older(w, 200)
    await _refused(w.go(), 409, UNSURE)
    assert len(w.sender.mails) == 1


async def test_r8_the_sync_takes_the_row_during_the_send(w) -> None:
    async def _sync() -> None:
        h.seed(w.p, "DELETE FROM email_messages WHERE id = CAST(:d AS uuid)", d=w.draft)

    w.sender.during = _sync
    assert await w.go() == {"sent": True}
    assert len(w.sender.mails) == 1 and _claim(w) is None


async def test_r8_the_row_goes_before_the_token_is_stored(w) -> None:
    """The store of a rotated token can wait, and a draft that stays invites a
    second send."""
    w.mail.dirty = True
    seen: list[Any] = []
    real = core._persist_rotated_creds

    async def _store(*a: Any) -> None:
        seen.append((_row(w), _claim(w)))
        await real(*a)

    w.patch.setattr(core, "_persist_rotated_creds", _store)
    assert await w.go() == {"sent": True}
    assert seen == [(None, None)]


async def test_r8_a_rotated_token_lands_after_a_failed_send(w) -> None:
    w.mail.dirty = True
    w.sender.error = _status_error(400)
    with pytest.raises(httpx.HTTPStatusError):
        await w.go()
    assert "rotated" in _token(w)


# ── 6: the refusals, and the tenants ────────────────────────────────────────


async def test_r8_a_refusal_leaves_no_claim(w) -> None:
    people = drafting.DraftExpect(to=["someone@else.example"], cc=[], bcc=[])
    await _refused(w.go(expect=people), 409, drafting.DRAFT_RECIPIENTS_CHANGED_DETAIL)
    files = drafting.DraftExpect(to=[RAVI], cc=[], bcc=[], files_digest="x" * 64)
    await _refused(w.go(expect=files), 409, drafting.DRAFT_FILES_CHANGED_DETAIL)
    await _refused(w.go(who=f"zoe{h.SUFFIX}"), 404)
    assert w.sender.steps == [] and _claim(w) is None
    w.mail.signed_in = False
    await _refused(w.go(), 401, core.SIGN_IN_REFUSED)
    assert _claim(w) is None and w.sender.mails == []
    w.mail.signed_in = True
    unknown = str(uuid.uuid4())
    await _refused(w.go(draft_id=unknown), 404, "Draft not found")
    assert h.rows(w.p, "SELECT 1 FROM email_draft_sends WHERE draft_id = "
                  "CAST(:d AS uuid)", d=unknown) == []


@pytest.mark.parametrize("how", ["plain", "signed"])
@pytest.mark.parametrize("kind", KINDS)
async def test_r8_a_send_with_too_little_time_sends_nothing(w, kind, how) -> None:
    w.be(kind)
    w.forms = SIGNED if how == "signed" else PLAIN
    w.patch.setattr(drafting, "SEND_MAX_S", 1.0)
    began = time.monotonic()
    await _refused(w.go(), 504, snd.SEND_TOO_SLOW)
    assert time.monotonic() - began < 20
    assert w.sender.mails == [] and _claim(w) is None


async def test_r8_two_organizations_with_one_draft_id_do_not_meet(w) -> None:
    """``draft_id`` comes from a request. A claim of organization B never blocks
    a send of organization A, and A never reads or deletes it."""
    other = h.account(w.p, w.p.org_b, f"ben-{uuid.uuid4().hex[:6]}{h.SUFFIX}")
    mine = (w.org, w.aid)
    w.org, w.aid = w.p.org_b, other
    token = _leave(w, "sending", age=1)
    w.org, w.aid = mine
    assert await w.go() == {"sent": True}
    [left] = h.rows(w.p, "SELECT organization_id, token FROM email_draft_sends "
                    "WHERE draft_id = CAST(:d AS uuid)", d=w.draft)
    assert (str(left.organization_id), str(left.token)) == (str(w.p.org_b), token)


def test_r8_the_migration_runs_twice(w) -> None:
    [sql] = [f for f in (Path(__file__).parents[2] / "infra" / "postgres").glob("*.sql")
             if "CREATE TABLE IF NOT EXISTS email_draft_sends" in f.read_text(encoding="utf-8")
             and f.name != "schema.generated.sql"]
    _leave(w, "sending", age=1)
    raw = w.p.admin_engine.raw_connection()
    try:
        raw.cursor().execute(sql.read_text(encoding="utf-8"))
        raw.commit()
    finally:
        raw.close()
    assert _claim(w).stage == "sending"
