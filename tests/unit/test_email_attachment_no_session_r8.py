"""EM-T4a-4 slice 1 (task 599): no database session is open while the mail
provider signs in or gives a file (``email_app_master_plan.md`` §10.4.6).

A real database (R8). The provider is the fake ``Mailbox`` of
``_miq_mail_files``. It fails each call that comes with a session open, and
it records its calls. Every name and address is made up.

Mutation: put ``got = await read_pending(got)`` of ``download_attachment``
inside its ``async with _tenant_session()`` block, and ``download`` goes red.

Run: ``uv run pytest tests/unit/test_email_attachment_no_session_r8.py -q``
"""
from __future__ import annotations

import base64
import uuid
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("asyncpg")

import httpx
from acb_common import get_settings
from acb_common.tenant_redis import TenantRedis
from email_ingestion.providers.base import ProviderSignInUnchecked
from fastapi import HTTPException
from gateway.routes.email import core
from gateway.routes.email.automation import draft_files, held_card, insights_job
from gateway.routes.email.transport import attachments as att_mod
from gateway.routes.email.transport import imap_files

from tests.unit import _miq_mail_files as h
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

    box.patch.setattr(att_mod, "_persist_rotated_creds", _down)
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


async def test_r8_a_send_keeps_its_one_session_and_stores_the_token_in_it(box) -> None:
    """``owned_attachment_files`` keeps the session of the send (a later slice).
    A second session there takes a second connection of the pool."""
    box.patch.setattr(box.mail, "open_sessions", -1)  # the one of the send
    box.mail.dirty = True
    async with h.as_app(box.p, box.org), att_mod._tenant_session() as db:
        def _second() -> Any:
            raise AssertionError("a second session opened")

        box.patch.setattr(att_mod, "_tenant_session", _second)
        [got] = await att_mod.owned_attachment_files(
            db, h.user(box.owner, box.org), [box.att])
    assert got["content"] == WORDS and "rotated" in _token(box)


async def test_r8_the_session_fence_can_fail(box) -> None:
    """The companion: a read inside the session of its caller goes red."""
    async with h.as_app(box.p, box.org), att_mod._tenant_session() as db:
        got = await att_mod._fetch_owned_attachment(db, box.att, h.user(box.owner, box.org))
        with pytest.raises(AssertionError, match="a session is open across the sign-in"):
            await imap_files.read_pending(got)
    assert box.mail.calls == []
