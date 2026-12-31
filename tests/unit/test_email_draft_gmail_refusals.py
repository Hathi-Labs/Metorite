"""Task 4965: a draft write that Gmail refuses answers words, not a bare 500.

R7 fences named here:

* ``gmail-draft-gone-404``: a Gmail 404 on a draft update answers 404 with
  ``DRAFT_GONE_DETAIL``.
* ``gmail-draft-refused-502``: a Gmail 4xx on a create or an update answers 502
  with Gmail's ``error.message``.
* The log line names the status and the reason. It holds no mail text, no
  address and no subject.
* A rate limit stays a 429, and a refused sign-in stays the 409 "reconnect".

The tests drive the real ``PUT /email/drafts`` function and the real
``GmailProvider`` against a fake Gmail on ``httpx.MockTransport``. The
database is a fake: no SQL of the route changed. All names are synthetic.
"""
from __future__ import annotations

from contextlib import asynccontextmanager
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from acb_auth.roles import UserContext, UserRole
from email_ingestion.providers.base import guard_client
from email_ingestion.providers.gmail import GMAIL_API_BASE, GmailProvider, _write_kind
from fastapi import HTTPException
from gateway.routes.email import provider_errors as pe
from gateway.routes.email.automation import drafting

from tests.unit._attachment_provider import put_saver

MEMBER = "member@example.test"
RECIPIENT = "recipient@example.test"
SUBJECT = "Synthetic subject words"
BODY = "Synthetic body words"
DRAFT_ID = "00000000-0000-4000-8000-000000004965"
GMAIL_WORDS = "Invalid value for the message."


def _gmail(status: int, *, reason: str = "invalidArgument") -> GmailProvider:
    """A real provider whose writes get *status* from the fake Gmail."""

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if request.method == "GET" and path.endswith("/drafts"):
            return httpx.Response(200, json={
                "drafts": [{"id": "r-1", "message": {"id": "m-1"}}]})
        if request.method == "GET":
            return httpx.Response(200, json={})
        return httpx.Response(status, json={"error": {
            "code": status, "message": GMAIL_WORDS,
            "errors": [{"reason": reason}]}})

    provider = GmailProvider({"access_token": "t", "refresh_token": "r"})
    provider._http = guard_client(httpx.AsyncClient(
        base_url=GMAIL_API_BASE, transport=httpx.MockTransport(handler)),
        "Gmail", _write_kind, retry_reads=False)
    return provider


class _Db:
    async def execute(self, *_a: Any, **_kw: Any) -> Any:
        row = SimpleNamespace(provider_message_id="m-1", thread_id=None,
                              subject=SUBJECT, body_text=BODY)
        return SimpleNamespace(fetchone=lambda: row)


@pytest.fixture()
def route(monkeypatch):
    """The real route with one Gmail mailbox, and the log lines that it wrote."""
    lines: list[tuple[str, dict[str, Any]]] = []

    async def _noop(*_a: Any, **_kw: Any) -> None:
        return None

    async def _no_forms(*_a: Any, **_kw: Any) -> Any:
        return drafting._NO_FORMS

    @asynccontextmanager
    async def _session():
        yield _Db()

    def _use(provider: GmailProvider) -> None:
        @asynccontextmanager
        async def _provider_session(*_a: Any, **_kw: Any):
            yield SimpleNamespace(provider=provider, owner_email=MEMBER)

        monkeypatch.setattr(drafting, "provider_session", _provider_session)
        put_saver(monkeypatch)

    monkeypatch.setattr(drafting, "_tenant_session", _session)
    monkeypatch.setattr(drafting, "_assert_account_owner", _noop)
    monkeypatch.setattr(drafting, "_account_forms", _no_forms)
    monkeypatch.setattr(drafting, "_signed_draft", lambda _forms, body, *_a, **_k: body)
    monkeypatch.setattr(pe, "_log", SimpleNamespace(
        warning=lambda event, **kw: lines.append((event, kw))))

    async def _save(provider: GmailProvider, **fields: Any) -> HTTPException:
        _use(provider)
        req = drafting.DraftUpsertRequest(
            account_id="a-1", to=[RECIPIENT], subject=SUBJECT, body=BODY, **fields)
        with pytest.raises(HTTPException) as got:
            await drafting.upsert_draft(req, UserContext(
                email=MEMBER, role=UserRole.EMPLOYEE))
        return got.value

    return SimpleNamespace(save=_save, lines=lines)


async def test_a_gmail_404_on_an_update_says_the_draft_is_gone(route) -> None:
    err = await route.save(_gmail(404, reason="notFound"), draft_id=DRAFT_ID)
    assert err.status_code == 404
    assert err.detail == (
        "This draft is no longer in Gmail. Copy your text and start a new reply.")


@pytest.mark.parametrize("fields", [{}, {"draft_id": DRAFT_ID}], ids=["create", "update"])
async def test_a_gmail_400_answers_502_with_gmails_words(route, fields) -> None:
    err = await route.save(_gmail(400), **fields)
    assert err.status_code == 502
    assert err.detail == f"Gmail did not accept this draft. {GMAIL_WORDS}"


async def test_a_gmail_404_on_a_create_is_not_a_gone_draft(route) -> None:
    err = await route.save(_gmail(404, reason="notFound"))
    assert err.status_code == 502


async def test_the_log_names_the_status_and_reason_and_no_mail(route) -> None:
    await route.save(_gmail(400), draft_id=DRAFT_ID)
    assert route.lines == [("email.gmail_draft_refused", {
        "route": "draft_update", "status": 400, "reason": "invalidArgument"})]
    assert not any(word in str(route.lines)
                   for word in (RECIPIENT, SUBJECT, BODY, GMAIL_WORDS))


async def test_a_reason_that_is_not_a_code_stays_out_of_the_log(route) -> None:
    await route.save(_gmail(400, reason=f"bad address {RECIPIENT}"))
    assert route.lines[0][1]["reason"] is None


@pytest.mark.parametrize("status,reason,want,detail", [
    (401, "authError", 409, pe.RECONNECT_DETAIL),
    (403, "insufficientPermissions", 409, pe.RECONNECT_DETAIL),
    (429, "rateLimitExceeded", 429, None),
])
async def test_sign_in_and_rate_limit_keep_their_answers(
    route, status, reason, want, detail,
) -> None:
    err = await route.save(_gmail(status, reason=reason))
    assert err.status_code == want
    if detail:
        assert err.detail == detail
    else:
        assert err.headers and err.headers["Retry-After"]


def test_a_5xx_is_not_mapped() -> None:
    request = httpx.Request("PUT", f"{GMAIL_API_BASE}/users/me/drafts/r-1")
    exc = httpx.HTTPStatusError(
        "x", request=request, response=httpx.Response(500, request=request))
    assert pe.gmail_draft_error(exc, route="t", updating=True) is None


async def test_a_provider_that_is_not_gmail_keeps_its_error() -> None:
    request = httpx.Request("PATCH", "https://graph.microsoft.com/v1.0/me/messages/1")
    exc = httpx.HTTPStatusError(
        "x", request=request, response=httpx.Response(400, request=request))
    with pytest.raises(httpx.HTTPStatusError), drafting._gmail_refused(
            object(), route="t", updating=True):
        raise exc
