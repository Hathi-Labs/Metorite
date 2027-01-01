"""EM-T4a-4 slices 1 and 3 (task 599): no database session is open while the
mail provider signs in, gives a file or a body, or takes a mail
(``email_app_master_plan.md`` §10.4.6).

A real database (R8). The provider is the fake ``Mailbox`` of
``_miq_mail_files``. It fails each call that comes with a session open, and
it records its calls. Every name and address is made up.

Mutations (R7). Each one turns the named tests red:

* Put ``got = await read_pending(got)`` of ``download_attachment`` inside its
  ``async with _tenant_session()`` block: ``download``.
* Put the ``signed_in_provider`` block of ``send_email`` inside the session above
  it: ``new``, ``reply`` and ``pasted`` of the send tests.
* Do the same in ``forward._send_forward``: the three forwards.
* Put ``read_pending(got)`` of ``owned_attachment_files`` inside its session:
  ``pasted``, and the pasted file of a draft save.

Run: ``uv run pytest tests/unit/test_email_attachment_no_session_r8.py -q``
"""
from __future__ import annotations

import base64
import uuid
from contextlib import asynccontextmanager
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock

import pytest

pytest.importorskip("asyncpg")

import asyncpg
import httpx
from acb_common import get_settings
from acb_common.db import get_engine, tenant_session
from acb_common.tenant_redis import TenantRedis
from email_ingestion.providers.base import ProviderSignInUnchecked
from fastapi import BackgroundTasks, HTTPException
from gateway.routes.email import core
from gateway.routes.email.automation import draft_files, drafting, held_card, insights_job
from gateway.routes.email.transport import attachments as att_mod
from gateway.routes.email.transport import forward as fwd
from gateway.routes.email.transport import imap_files, messages
from gateway.routes.email.transport import send as snd
from sqlalchemy import text

from tests.unit import _miq_mail_files as h
from tests.unit._attachment_provider import put_saver
from tests.unit.test_email_attachment_cache_tenancy import _BytesRedis
from tests.unit.test_email_keep_separate import _assert_non_priv
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

WORDS = b"Order PO-1187, total 5000 INR"
#: The stored size of the file of the large read. The fake gives a few bytes.
LARGE = 16 * 1024 * 1024


async def _download(w: Any, who: Any) -> bytes:
    res = await att_mod.download_attachment(w.att, user=who, format_=None)
    return b"".join([part async for part in res.body_iterator])


async def _text(w: Any, who: Any) -> bytes:
    got = await att_mod.attachment_text(w.att, user=who, offset=0, ocr=False)
    return got.text.encode()


async def _text_ocr(w: Any, who: Any) -> bytes:
    w.patch.setattr(att_mod.attachment_ocr, "ocr_enabled", lambda: True)
    got = await att_mod.attachment_text(w.att, user=who, offset=0, ocr=True)
    return got.text.encode()


async def _large(w: Any, who: Any) -> bytes:
    w.patch.setattr(get_settings(), "email_large_attachment_read_orgs", "*", raising=False)
    h.seed(w.p, "UPDATE email_attachments SET size_bytes = :s WHERE id = CAST(:a AS uuid)",
           s=LARGE, a=w.att)
    got = await att_mod.attachment_text(w.att, user=who, offset=0, ocr=False, large_read=True)
    return got.text.encode()


async def _draft_image(w: Any, who: Any) -> bytes:
    url = await draft_files._read_image(w.att, who, "image/png")
    return base64.b64decode(str(url).partition("base64,")[2])


async def _held(w: Any, who: Any) -> bytes:
    [got] = await held_card.file_payloads(who, [w.att])
    return base64.b64decode(got["content_b64"])


async def _insights(w: Any, _who: Any) -> bytes:
    got = await insights_job._read_file(w.aid, SimpleNamespace(id=w.att, filename="a.txt"))
    return got.text.encode()


#: Each reader of an attachment that keeps no session over the provider.
MEMBER_READS = {"download": _download, "text": _text, "text_ocr": _text_ocr, "large": _large,
                "draft_image": _draft_image, "held_card": _held}
READS = {**MEMBER_READS, "insights": _insights}


@pytest.fixture
def box(promoted, app_engine, monkeypatch):  # noqa: F811 — fixtures
    """One member with one Outlook mailbox and one text file."""
    _assert_non_priv(app_engine)
    p = promoted
    h.wipe(p)
    h.switches(monkeypatch, orgs="")
    monkeypatch.setattr(att_mod.attachment_ocr, "ocr_enabled", lambda: False)
    redis = _BytesRedis()
    monkeypatch.setattr(att_mod, "get_tenant_redis", lambda *, binary=False: TenantRedis(redis))
    att_mod._READING.clear()
    owner = f"mia-{uuid.uuid4().hex[:8]}{h.SUFFIX}"
    aid = h.account(p, p.org_a, owner)
    mid = h.mail(p, p.org_a, aid)
    w = SimpleNamespace(p=p, org=p.org_a, owner=owner, aid=aid, patch=monkeypatch, redis=redis,
                        att=h.attach(p, p.org_a, mid, "a.txt", mime="text/plain", pid="a1"))
    w.mail = h.mailbox(monkeypatch, also=(core, held_card, insights_job), a1=WORDS)
    try:
        yield w
    finally:
        h.wipe(p)


async def _read(w: Any, name: str, *, who: str | None = None) -> bytes:
    async with h.as_app(w.p, w.org):
        return await READS[name](w, h.user(who or w.owner, w.org))


def _token(w: Any) -> str:
    return str(h.rows(w.p, "SELECT credentials_encrypted FROM email_accounts "
                      "WHERE id = CAST(:a AS uuid)", a=w.aid)[0][0])


@pytest.mark.parametrize("name", READS)
async def test_r8_no_session_is_open_at_the_provider(box, name) -> None:
    """The fake raises on a call with a session open. A rotated token is stored."""
    box.mail.dirty = True
    assert WORDS in await _read(box, name)
    assert box.mail.calls == ["a1"] and box.mail.open_sessions == 0
    assert _token(box).startswith("sealed:") and "rotated" in _token(box)


@pytest.mark.parametrize("name", READS)
async def test_r8_a_rotated_token_is_stored_when_the_download_fails(box, name) -> None:
    box.mail.dirty = True
    box.mail.files["a1"] = httpx.ConnectError("the provider is down")
    with pytest.raises(Exception) as err:
        await _read(box, name)
    assert box.mail.calls == ["a1"] and "rotated" in _token(box)
    want = {"download": (500, "Failed to download attachment"),
            "text": (502, att_mod._FAILED_FETCH), "text_ocr": (502, att_mod._FAILED_FETCH),
            "large": (502, att_mod._FAILED_FETCH)}.get(name)
    if want is not None:
        assert (err.value.status_code, err.value.detail) == want


@pytest.mark.parametrize("name", READS)
async def test_r8_a_failed_store_never_fails_the_read(box, name) -> None:
    box.mail.dirty = True

    async def _down(*_a: Any, **_k: Any) -> None:
        raise ConnectionRefusedError("the database is away")

    box.patch.setattr(core, "_persist_rotated_creds", _down)
    assert WORDS in await _read(box, name)
    assert _token(box) == "x"


@pytest.mark.parametrize("name", MEMBER_READS)
async def test_r8_a_foreign_file_is_404_before_the_cache_and_the_provider(box, name) -> None:
    """The bytes are in the cache, and the other member still gets 404."""
    await _read(box, "download")
    assert len(box.redis.store) == 1 and box.mail.calls == ["a1"]
    box.redis.calls.clear()
    with pytest.raises(HTTPException) as err:
        await _read(box, name, who=f"noah{h.SUFFIX}")
    assert err.value.status_code == 404
    assert box.redis.calls == [] and box.mail.calls == ["a1"]


@pytest.mark.parametrize("name", MEMBER_READS)
async def test_r8_a_refused_sign_in_is_401(box, name) -> None:
    box.mail.signed_in = False
    with pytest.raises(HTTPException) as err:
        await _read(box, name)
    assert err.value.status_code == 401 and box.mail.calls == []


async def test_r8_an_unchecked_sign_in_of_a_download_reaches_the_503_of_main(box) -> None:
    async def _no_answer() -> bool:
        raise ProviderSignInUnchecked("Outlook", "token endpoint", "timeout")

    box.patch.setattr(box.mail, "authenticate", _no_answer)
    with pytest.raises(ProviderSignInUnchecked):
        await _read(box, "download")


async def test_r8_the_session_fence_can_fail(box) -> None:
    """The companion: a read inside the session of its caller goes red."""
    async with h.as_app(box.p, box.org), att_mod._tenant_session() as db:
        got = await att_mod._fetch_owned_attachment(db, box.att, h.user(box.owner, box.org))
        with pytest.raises(AssertionError, match="a session is open across the sign-in"):
            await imap_files.read_pending(got)
    assert box.mail.calls == []


# ── Slice 3: a send, a forward and the pasted file of a draft save ──────────

RAVI = "ravi@acme.example"
#: The errors of a database that goes away after the send. The last two are no
#: database fault for ``sent_anyway.keeps_the_send``.
FAULTS = {
    "no-connection": lambda: asyncpg.exceptions.ConnectionDoesNotExistError("closed"),
    "refused": lambda: OSError("connect call failed"),
    "timeout": lambda: TimeoutError(),
}


def _idle(w: Any, step: str) -> None:
    """Fail when a session is open. The count of the modules names the block,
    and the pool finds a connection that no counted module opened. The pool knows
    no task, so two writers ``together`` have the count of their own task only."""
    assert w.mail.open_sessions == 0, f"a session is open across the {step}"
    if w.mail.together:
        return
    out = get_engine().sync_engine.pool.checkedout()
    assert out == 0, f"{out} connections are out across the {step}"


class _Sender:
    """The member's mail provider: the files of ``h.Mailbox``, one body and
    the send. Each step fails when a session is open."""

    def __init__(self, w: Any, *, native: bool = False) -> None:
        self.w, self.forwards_natively = w, native
        self.steps: list[str] = []
        self.sent: list[dict[str, Any]] = []
        self.error: Exception | None = None
        #: What to do when the mail has gone.
        self.then: Any = None

    def _step(self, name: str) -> None:
        _idle(self.w, name)
        self.steps.append(name)

    async def authenticate(self) -> bool:
        self._step("sign-in")
        return self.w.mail.signed_in

    async def get_attachment(self, mail: str, pid: str) -> bytes:
        self._step("file read")
        return await self.w.mail.get_attachment(mail, pid)

    async def get_message_body(self, _pmid: str) -> Any:
        self._step("body read")
        return SimpleNamespace(body_text="", body_html="<p>From the provider.</p>")

    async def get_checked_mail(self, _pmid: str, wanted: list[Any], **_k: Any) -> Any:
        self._step("file read")
        return [WORDS for _ in wanted], "The words of the mail.", None

    async def close_open_connection(self) -> None:
        return None

    async def _take(self, *args: Any, **kw: Any) -> str:
        self._step("send")
        if self.error is not None:
            raise self.error
        self.sent.append({"args": args, **kw})
        if self.then is not None:
            self.then()
        return "sent-1"

    send_message = forward_message = _take

    def credentials_dirty(self) -> bool:
        return self.w.mail.credentials_dirty()

    def export_credentials(self) -> dict[str, str]:
        return self.w.mail.export_credentials()


async def _post(w: Any, who: Any, **fields: Any) -> Any:
    w.background = BackgroundTasks()
    return await snd.send_email(snd.SendEmailRequest(**{
        "account_id": w.aid, "to": [RAVI], "subject": "Quote", "body_text": "Hello.",
        **fields}), w.background, user=who)


async def _new(w: Any, who: Any) -> Any:
    return await _post(w, who)


async def _reply(w: Any, who: Any) -> Any:
    return await _post(w, who, reply_to_message_id=w.mid)


async def _pasted(w: Any, who: Any) -> Any:
    return await _post(w, who, artifacts=[_paste(w)])


async def _forward(w: Any, who: Any) -> Any:
    return await fwd.forward_email(
        fwd.ForwardEmailRequest(message_id=w.mid, to=[RAVI]), user=who)


def _paste(w: Any) -> Any:
    return snd.ArtifactAttachment(path=att_mod.EMAIL_ATTACHMENT_PREFIX + w.att)


#: Each way to send: the call, and the steps of the provider in order.
SENDS = {
    "new": (_new, ["sign-in", "send"]),
    "reply": (_reply, ["sign-in", "send"]),
    "pasted": (_pasted, ["sign-in", "sign-in", "file read", "send"]),
    "forward_native": (_forward, ["sign-in", "send"]),
    "forward_rebuilt": (_forward, ["sign-in", "sign-in", "file read", "body read", "send"]),
    "forward_imap": (_forward, ["sign-in", "file read", "sign-in", "send"]),
}


@pytest.fixture
def post(box, monkeypatch):
    """``post(name)`` sends one mail the way of :data:`SENDS`. The owner checks
    are the real loaders, and only the credentials and the provider are fakes."""
    w = box
    w.mid = str(h.rows(w.p, "SELECT message_id FROM email_attachments WHERE id = "
                       "CAST(:a AS uuid)", a=w.att)[0][0])
    w.sender = _Sender(w)
    monkeypatch.setattr(core, "_decrypt_credentials", lambda _blob: ({}, h.Store()))
    monkeypatch.setattr(core, "_instantiate_provider", lambda *_a: w.sender)
    monkeypatch.setattr(att_mod, "_provider_for_account", core._provider_for_account)
    monkeypatch.setattr(get_settings(), "member_actions_orgs", "*", raising=False)
    monkeypatch.setattr(imap_files, "get_tenant_redis",
                        lambda *, binary=False: TenantRedis(w.redis))

    async def _no_cache(*_a: Any) -> tuple[bool, None]:
        return False, None

    monkeypatch.setattr(messages, "_cached_html", _no_cache)
    for module in (snd, fwd, drafting):
        real = module._tenant_session

        @asynccontextmanager
        async def _counted(*a: Any, _real: Any = real, **kw: Any):
            async with _real(*a, **kw) as db:
                w.mail.open_sessions += 1
                try:
                    yield db
                finally:
                    w.mail.open_sessions -= 1

        monkeypatch.setattr(module, "_tenant_session", _counted)

    async def _send(name: str, *, who: str | None = None, org: str | None = None) -> Any:
        w.sender.forwards_natively = name == "forward_native"
        if name == "forward_imap":
            h.seed(w.p, "UPDATE email_accounts SET provider = 'imap' WHERE id = "
                   "CAST(:a AS uuid)", a=w.aid)
            h.seed(w.p, "UPDATE email_messages SET internet_message_id = '<m1@acme.example>' "
                   "WHERE id = CAST(:m AS uuid)", m=w.mid)
        async with h.as_app(w.p, org or w.org):
            return await SENDS[name][0](w, h.user(who or w.owner, org or w.org))

    w.post = _send
    return w


def _acts(w: Any) -> list[str]:
    return [r[0] for r in h.rows(w.p, "SELECT act FROM member_action WHERE member_email = :m",
                                 m=w.owner)]


@pytest.mark.parametrize("name", SENDS)
async def test_r8_no_session_is_open_while_a_mail_goes(post, name) -> None:
    """The sign-in, the file read, the body read and the send. The rotated
    token and the act record land after it."""
    post.mail.dirty = True
    out = await post.post(name)
    assert (out["id"], out["ok"], len(post.sender.sent)) == ("sent-1", True, 1)
    assert post.sender.steps == SENDS[name][1]
    if name in ("pasted", "forward_rebuilt", "forward_imap"):
        assert [a["content"] for a in post.sender.sent[0]["attachments"]] == [WORDS]
    assert "rotated" in _token(post)
    assert _acts(post) == [{"new": "send", "pasted": "send"}.get(name, name.split("_")[0])]


@pytest.mark.parametrize("name", SENDS)
async def test_r8_a_failed_send_still_stores_the_token(post, name) -> None:
    post.mail.dirty = True
    post.sender.error = httpx.ConnectError("the provider is down")
    with pytest.raises((HTTPException, httpx.ConnectError)):
        await post.post(name)
    assert post.sender.steps[-1] == "send" and post.sender.sent == []
    assert "rotated" in _token(post) and _acts(post) == []


@pytest.mark.parametrize("fault", FAULTS)
@pytest.mark.parametrize("name", SENDS)
async def test_r8_no_session_after_the_send_can_change_the_answer(post, name, fault) -> None:
    """The provider took the mail, and then no session opens: not for the
    token, and not for the act record. The answer is the one of a good send."""
    tried: list[str] = []

    def _gone() -> None:
        post.mail.dirty = True  # the read of a file stored an earlier token
        for module in (core, snd, fwd, att_mod):
            def _refuse(*_a: Any, _name: str = module.__name__, **_k: Any) -> Any:
                tried.append(_name.rpartition(".")[2])
                raise FAULTS[fault]()

            post.patch.setattr(module, "_tenant_session", _refuse)

    post.sender.then = _gone
    out = await post.post(name)
    assert (out["id"], out["ok"], len(post.sender.sent)) == ("sent-1", True, 1)
    assert sorted(tried) == ["core", "send"], "the token store and the act record tried"
    if name == "reply":
        assert [t.func.__name__ for t in post.background.tasks] == [
            "_cleanup_thread_drafts", "_learn_from_sent", "_mark_thread_replied"]


@pytest.mark.parametrize("name", SENDS)
async def test_r8_a_foreign_mailbox_is_404_and_sends_nothing(post, name) -> None:
    """Another member of the organization, and the same address in another
    organization."""
    for who, org in ((f"noah{h.SUFFIX}", post.org), (post.owner, post.p.org_b)):
        with pytest.raises(HTTPException) as err:
            await post.post(name, who=who, org=org)
        assert err.value.status_code == 404
    assert post.sender.steps == [] and post.sender.sent == []


async def test_r8_a_foreign_pasted_file_is_404_and_sends_nothing(post) -> None:
    """The mailbox is the member's own, and the file is of another member."""
    other = h.account(post.p, post.org, f"noah{h.SUFFIX}")
    mid = h.mail(post.p, post.org, other)
    post.att = h.attach(post.p, post.org, mid, "b.txt", mime="text/plain", pid="a1")
    with pytest.raises(HTTPException) as err:
        await post.post("pasted")
    assert err.value.status_code == 404
    assert "file read" not in post.sender.steps and post.sender.sent == []


@pytest.mark.parametrize("name", SENDS)
async def test_r8_a_refused_sign_in_of_a_send_is_401(post, name) -> None:
    post.mail.signed_in = False
    with pytest.raises(HTTPException) as err:
        await post.post(name)
    assert (err.value.status_code, err.value.detail) == (401, core.SIGN_IN_REFUSED)
    assert post.sender.sent == []


@pytest.mark.parametrize("step", ["_new", "_forward"])
async def test_r8_the_send_fence_can_fail(post, step) -> None:
    """The companion: a send inside a session of its caller goes red."""
    async with h.as_app(post.p, post.org), snd._tenant_session():
        with pytest.raises(AssertionError, match="a session is open across the sign-in"):
            await globals()[step](post, h.user(post.owner, post.org))
    assert post.sender.sent == []


async def test_r8_the_pool_half_of_the_fence_can_fail(post) -> None:
    """The companion: a session of a module that no counter knows goes red."""
    async with h.as_app(post.p, post.org), tenant_session() as db:
        await db.execute(text("SELECT 1"))
        with pytest.raises(AssertionError, match="connections are out across the sign-in"):
            await _new(post, h.user(post.owner, post.org))
    assert post.sender.sent == []


# ── The pasted file of a draft save ─────────────────────────────────────────


@pytest.fixture
def save(post, monkeypatch):
    """``save(...)`` saves a draft with the pasted file. The provider of the
    draft call is another fake: ``test_email_draft_save_no_session_r8`` holds
    that part (slice 4b)."""
    w = post
    w.drafts = SimpleNamespace(create_draft=AsyncMock(return_value="pd-1"),
                               update_draft=AsyncMock(return_value="pd-1"))

    @asynccontextmanager
    async def _draft_session(*_a: Any, **_k: Any):
        yield SimpleNamespace(provider=w.drafts, owner_email=w.owner)

    monkeypatch.setattr(drafting, "provider_session", _draft_session)
    put_saver(monkeypatch)

    async def _save(*, who: str | None = None, **fields: Any) -> Any:
        async with h.as_app(w.p, w.org):
            return await drafting.upsert_draft(drafting.DraftUpsertRequest(**{
                "account_id": w.aid, "to": [RAVI], "subject": "Quote", "body": "Hello.",
                "artifacts": [_paste(w)], **fields}), user=h.user(who or w.owner, w.org))

    w.save = _save
    return w


async def test_r8_the_pasted_file_of_a_draft_is_read_with_no_session(save) -> None:
    save.mail.dirty = True
    await save.save()
    assert save.sender.steps == ["sign-in", "file read"] and "rotated" in _token(save)
    [call] = save.drafts.create_draft.await_args_list
    assert [a["content"] for a in call.kwargs["attachments"]] == [WORDS]


async def test_r8_a_refused_draft_save_reads_no_pasted_file(save) -> None:
    """The short block runs both checks first: the mailbox, and the digest."""
    draft = h.mail(save.p, save.org, save.aid, folder="drafts")
    for fields, status in (({"who": f"noah{h.SUFFIX}"}, 404),
                           ({"draft_id": draft, "expect_digest": "0" * 64}, 412)):
        with pytest.raises(HTTPException) as err:
            await save.save(**fields)
        assert err.value.status_code == status
    assert save.sender.steps == []


async def test_r8_a_draft_that_changes_during_the_file_read_is_412(save) -> None:
    """The main block checks the digest again, so the save writes nothing."""
    draft = h.mail(save.p, save.org, save.aid, folder="drafts")
    async with h.as_app(save.p, save.org), drafting._tenant_session() as db:
        digest = drafting.draft_digest(await drafting._fetch_message_dict(db, draft))
    real = save.sender.get_attachment

    async def _edited(mail: str, pid: str) -> bytes:
        h.seed(save.p, "UPDATE email_messages SET body_text = 'An edit.' WHERE id = "
               "CAST(:d AS uuid)", d=draft)
        return await real(mail, pid)

    save.sender.get_attachment = _edited
    with pytest.raises(HTTPException) as err:
        await save.save(draft_id=draft, expect_digest=digest)
    assert err.value.status_code == 412 and save.sender.steps == ["sign-in", "file read"]
    save.drafts.update_draft.assert_not_awaited()
