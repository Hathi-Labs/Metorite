"""The Zoho source adapter against a fake Zoho (WS-53 CRM-Z1, ``crm_platform.md`` §5).

Hermetic: every request goes to an ``httpx.MockTransport``. No test reaches
Zoho, and no test reads a setting, the environment or a file.

The acceptance of the slice, in order:

3. Rate limits back off on HTTP 429 and on the body code ``TOO_MANY_REQUESTS``.
4. Paging reads every page in order, follows ``next_page_token``, and ends on
   204 or 304.
5. The data centre comes from the token response, and a host off the allowlist
   raises before a request leaves.
6. A dead refresh token raises ``NeedsReconnect`` with no retry.
7. Each API call costs one credit, and the budget refuses the call past it.
8. No log line and no exception text holds a planted token or secret. The
   ``leaks`` fixture checks that in every test of 3 to 6.
"""

from __future__ import annotations

import asyncio
import inspect
import json
import logging
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field, fields
from datetime import UTC, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from typing import Any

import httpx
import pytest
import structlog
from gateway.crm_sources import (
    BudgetExhausted,
    CrmSource,
    NeedsReconnect,
    OAuthClientConfig,
    RateLimited,
    SourceCredential,
    SourceCursor,
    SourceError,
    UntrustedHost,
)
from gateway.crm_sources.registry import SOURCES, source_class
from gateway.crm_sources.zoho import ZohoSource, auth
from gateway.crm_sources.zoho.client import (
    ZohoModuleUnavailable,
    ZohoScopeError,
    ZohoTieTooWide,
)

SECRET = "planted-client-secret-7f3a91"
ACCESS = "planted-access-token-91c2e0"
NEW_ACCESS = "planted-new-access-token-5b8d"
REFRESH = "planted-refresh-token-44d7a2"
CODE = "planted-consent-code-1203bf"
PLANTED = (SECRET, ACCESS, NEW_ACCESS, REFRESH, CODE)

NOW = datetime(2026, 10, 11, 12, 0, tzinfo=UTC)
CONFIG = OAuthClientConfig(
    client_id="1000.CLIENTID",
    client_secret=SECRET,
    redirect_uri="https://app.metorite.com/api/crm/oauth/zoho/callback",
)


def credential(
    *,
    api_domain: str = "https://www.zohoapis.com",
    accounts_server: str = "https://accounts.zoho.com",
    expires_at: datetime = NOW + timedelta(hours=1),
) -> SourceCredential:
    return SourceCredential(
        access_token=ACCESS,
        refresh_token=REFRESH,
        expires_at=expires_at,
        scopes=("ZohoCRM.modules.READ",),
        provider_meta={"accounts_server": accounts_server, "api_domain": api_domain},
    )


def callback(server: str = "https://accounts.zoho.eu", **extra: str) -> dict[str, str]:
    """The query of Zoho's consent redirect, as CRM-Z2 hands it over."""
    return {"code": CODE, "accounts-server": server, "state": "signed", **extra}


Handler = Callable[[httpx.Request], httpx.Response]


@dataclass
class Fake:
    """A fake Zoho. ``script`` answers the requests in order."""

    script: list[httpx.Response | Handler | Exception] = field(default_factory=list)
    requests: list[httpx.Request] = field(default_factory=list)
    sleeps: list[float] = field(default_factory=list)

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if not self.script:
            raise AssertionError(f"unexpected request {request.method} {request.url}")
        step = self.script.pop(0)
        if isinstance(step, Exception):
            raise step
        return step(request) if callable(step) else step

    async def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)

    def source(
        self,
        cred: SourceCredential | None = None,
        **kw: Any,
    ) -> ZohoSource:
        return ZohoSource(
            CONFIG,
            credential() if cred is None else cred,
            transport=httpx.MockTransport(self.handle),
            sleep=self.sleep,
            clock=lambda: NOW,
            **kw,
        )


def ok(body: dict[str, Any] | None = None, status: int = 200, **headers: str) -> httpx.Response:
    return httpx.Response(status, json=body if body is not None else {}, headers=headers)


def rows(*ids: str, more: bool = False, token: str | None = None) -> httpx.Response:
    info: dict[str, Any] = {"more_records": more, "per_page": 200}
    if token:
        info["next_page_token"] = token
    return ok(
        {
            "data": [{"id": i, "Modified_Time": "2026-10-01T10:00:00+05:30"} for i in ids],
            "info": info,
        }
    )


def too_many(status: int = 429, **headers: str) -> httpx.Response:
    return ok({"code": "TOO_MANY_REQUESTS", "status": "error"}, status=status, **headers)


@pytest.fixture
def leaks(caplog: pytest.LogCaptureFixture) -> Iterator[list[str]]:
    """Collect every log line and exception text. Fail if one holds a secret.

    A test appends exception texts to the list it gets. The teardown adds every
    stdlib record (httpx logs each request URL) and every structlog event.
    """
    caplog.set_level(logging.DEBUG)
    # Something in the test process sets the httpx logger to WARNING, and
    # httpx logs each request URL at INFO. Lower it here, or a secret in a URL
    # passes unseen.
    caplog.set_level(logging.DEBUG, logger="httpx")
    texts: list[str] = []
    with structlog.testing.capture_logs() as events:
        yield texts
    # In teardown, ``caplog.records`` holds only the teardown records.
    texts.extend(r.getMessage() for r in caplog.get_records("call"))
    texts.extend(json.dumps(e, default=str) for e in events)
    assert texts, "the capture saw nothing, so the check would be vacuous"
    for text in texts:
        for secret in PLANTED:
            assert secret not in text, f"a secret leaked into: {text[:200]}"


def exc_texts(exc: BaseException) -> list[str]:
    return [str(exc), repr(exc), repr(exc.args)]


# ── 3. Rate limits ──────────────────────────────────────────────────────────


async def test_two_429s_then_a_200_send_three_requests_with_waits_1_and_2(
    leaks: list[str],
) -> None:
    fake = Fake([too_many(), too_many(), rows("1")])
    page = await fake.source().list_changed("deal")
    assert len(fake.requests) == 3
    assert fake.sleeps == [1.0, 2.0]
    assert [r.ext_id for r in page.records] == ["1"]


async def test_five_429s_raise_rate_limited_after_exactly_five_requests(
    leaks: list[str],
) -> None:
    fake = Fake([too_many() for _ in range(5)])
    with pytest.raises(RateLimited) as caught:
        await fake.source().list_changed("deal")
    assert len(fake.requests) == 5
    assert fake.sleeps == [1.0, 2.0, 4.0, 8.0]
    assert caught.value.tries == 5
    leaks.extend(exc_texts(caught.value))


@pytest.mark.parametrize("status", [200, 400])
async def test_the_body_code_too_many_requests_backs_off_at_any_status(
    leaks: list[str],
    status: int,
) -> None:
    fake = Fake([too_many(status), too_many(status), rows("1")])
    page = await fake.source().list_changed("contact")
    assert len(fake.requests) == 3
    assert fake.sleeps == [1.0, 2.0]
    assert len(page.records) == 1


async def test_five_body_codes_raise_rate_limited(leaks: list[str]) -> None:
    fake = Fake([too_many(200) for _ in range(5)])
    with pytest.raises(RateLimited) as caught:
        await fake.source().list_users()
    assert len(fake.requests) == 5
    leaks.extend(exc_texts(caught.value))


@pytest.mark.parametrize(("header", "wait"), [("7", 7.0), ("300", 60.0)])
async def test_retry_after_sets_the_wait_and_60_is_the_cap(
    leaks: list[str],
    header: str,
    wait: float,
) -> None:
    fake = Fake([too_many(**{"Retry-After": header}), rows("1")])
    await fake.source().list_changed("lead")
    assert fake.sleeps == [wait]


@pytest.mark.parametrize("header", ["nan", "inf", "-inf", "NaN"])
async def test_a_non_finite_retry_after_falls_back_to_the_step(
    leaks: list[str],
    header: str,
) -> None:
    """``asyncio.sleep(nan)`` never returns, so a non-finite value must not reach it."""
    fake = Fake([too_many(**{"Retry-After": header}), rows("1")])
    await fake.source().list_changed("lead")
    assert fake.sleeps == [1.0]


async def test_the_backoff_writes_a_log_line_with_no_token() -> None:
    """A positive control for the ``leaks`` capture: the warning is caught."""
    fake = Fake([too_many(), rows("1")])
    with structlog.testing.capture_logs() as events:
        await fake.source().list_changed("deal")
    warned = [e for e in events if e["event"] == "crm_sources.zoho.backoff"]
    assert len(warned) == 1
    assert warned[0]["reason"] == "rate limit"
    assert not any(s in json.dumps(warned, default=str) for s in PLANTED)


# ── Transport errors and server errors (fix round 1) ───────────────────────


def timeout() -> httpx.TimeoutException:
    return httpx.ReadTimeout("timed out")


@pytest.mark.parametrize(
    "first",
    [
        [ok({}, status=503), ok({}, status=504)],
        [timeout(), timeout()],
        [ok({}, status=502), timeout()],
    ],
    ids=["503-504", "two-timeouts", "502-timeout"],
)
async def test_a_5xx_or_a_timeout_backs_off_like_a_429(
    leaks: list[str],
    first: list[httpx.Response | Exception],
) -> None:
    fake = Fake([*first, rows("1")])
    source = fake.source()
    page = await source.list_changed("deal")
    assert len(fake.requests) == 3
    assert fake.sleeps == [1.0, 2.0]
    assert source.credits_used == 3
    assert [r.ext_id for r in page.records] == ["1"]


@pytest.mark.parametrize("kind", ["502", "timeout"])
async def test_five_5xx_or_timeouts_raise_a_source_error(leaks: list[str], kind: str) -> None:
    def failure() -> httpx.Response | Exception:
        return ok({}, status=502) if kind == "502" else timeout()

    fake = Fake([failure() for _ in range(5)])
    source = fake.source()
    with pytest.raises(SourceError) as caught:
        await source.list_changed("deal")
    assert not isinstance(caught.value, RateLimited)
    assert len(fake.requests) == 5
    assert fake.sleeps == [1.0, 2.0, 4.0, 8.0]
    assert source.credits_used == 5
    leaks.extend(exc_texts(caught.value))


async def test_a_connect_error_is_a_source_error_with_no_retry(leaks: list[str]) -> None:
    fake = Fake([httpx.ConnectError("refused"), rows("1")])
    source = fake.source()
    with pytest.raises(SourceError) as caught:
        await source.list_changed("deal")
    assert len(fake.requests) == 1
    assert fake.sleeps == []
    assert source.credits_used == 1
    leaks.extend(exc_texts(caught.value))


async def test_a_transport_error_on_the_token_call_is_a_source_error(leaks: list[str]) -> None:
    fake = Fake([httpx.ConnectError("refused")])
    with pytest.raises(SourceError) as caught:
        await fake.source().refresh()
    assert not isinstance(caught.value, NeedsReconnect)
    assert len(fake.requests) == 1
    leaks.extend(exc_texts(caught.value))


# ── 4. Paging ───────────────────────────────────────────────────────────────


@dataclass
class ZohoStore:
    """A fake Zoho module that sorts its rows again on each call.

    It answers like ``GET /crm/v2/{module}`` sorted by ``Modified_Time``
    ascending: it applies ``If-Modified-Since`` (strictly after, or at-or-after
    when ``inclusive``), then a page of ``page_size`` rows. An edit between
    two calls moves a row to the end, which is what Zoho does.
    """

    times: dict[str, datetime]
    page_size: int = 2
    inclusive: bool = False
    tokens: bool = False
    #: When set, the store sorts and filters on ``times`` (the hidden
    #: ``Modified_Time``) but sends only ``Created_Time``, like the old
    #: Fracktal tenant (``crm_app.md`` 1483-1488).
    created: dict[str, datetime] | None = None
    requests: list[httpx.Request] = field(default_factory=list)

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        items = sorted(self.times.items(), key=lambda kv: (kv[1], kv[0]))
        header = request.headers.get("If-Modified-Since")
        if header:
            since = parsedate_to_datetime(header)
            items = [kv for kv in items if (kv[1] >= since if self.inclusive else kv[1] > since)]
        if not items:
            return httpx.Response(304)
        token = request.url.params.get("page_token")
        page = int(token.removeprefix("tok-")) if token else int(request.url.params["page"])
        chunk = items[(page - 1) * self.page_size : page * self.page_size]
        info: dict[str, Any] = {"more_records": page * self.page_size < len(items)}
        if info["more_records"] and self.tokens:
            info["next_page_token"] = f"tok-{page + 1}"
        if self.created is not None:
            data = [{"id": i, "Created_Time": self.created[i].isoformat()} for i, _ in chunk]
        else:
            data = [{"id": i, "Modified_Time": t.isoformat()} for i, t in chunk]
        return ok({"data": data, "info": info})

    def source(self, **kw: Any) -> ZohoSource:
        return ZohoSource(
            CONFIG,
            credential(),
            transport=httpx.MockTransport(self.handle),
            clock=lambda: NOW,
            **kw,
        )


T0 = datetime(2026, 10, 1, 10, 0, tzinfo=UTC)


def at(seconds: int) -> datetime:
    return T0 + timedelta(seconds=seconds)


async def read_all(
    source: ZohoSource,
    cursor: SourceCursor | None = None,
    after_page: Callable[[int], None] | None = None,
) -> list[str]:
    got: list[str] = []
    step: SourceCursor | None = cursor or SourceCursor()
    n = 0
    while step is not None:
        page = await source.list_changed("deal", step)
        got.extend(r.ext_id for r in page.records)
        # A cursor that does not move would loop for ever. Fail instead.
        assert page.next_cursor != step, f"the cursor did not advance: {step}"
        assert n < 50, "the read did not end"
        step = page.next_cursor
        n += 1
        if after_page is not None:
            after_page(n)
    return got


async def test_three_pages_return_every_row_in_order_then_stop(leaks: list[str]) -> None:
    # Each resume reads the boundary row again, so a page of 3 brings 2 new
    # rows after the first. With Zoho pages of 200 that costs 1 row in 200.
    store = ZohoStore({k: at(i) for i, k in enumerate("abcdef")}, page_size=3)
    got = await read_all(store.source())
    assert got == ["a", "b", "c", "d", "e", "f"]
    assert len(store.requests) == 3
    assert store.requests[0].url.params["page"] == "1"
    for r in store.requests:
        assert r.url.path == "/crm/v2/Deals"
        assert r.url.params["per_page"] == "200"
        assert r.url.params["sort_by"] == "Modified_Time"
        assert r.url.params["sort_order"] == "asc"
        assert r.headers["Authorization"] == f"Zoho-oauthtoken {ACCESS}"


@pytest.mark.parametrize("inclusive", [False, True], ids=["after", "at-or-after"])
async def test_an_edit_between_pages_skips_no_record(leaks: list[str], inclusive: bool) -> None:
    """Fix round 1, P1. The engine stops at its budget after page 1, and an
    edit moves ``a`` to the end before it resumes. With offset paging, page 2
    of the new order starts at ``d``, and ``c`` is lost for good."""
    store = ZohoStore({k: at(i) for i, k in enumerate("abcdef")}, inclusive=inclusive)
    first = store.source(credit_budget=1)
    page = await first.list_changed("deal")
    assert [r.ext_id for r in page.records] == ["a", "b"]
    with pytest.raises(BudgetExhausted):
        await first.list_changed("deal", page.next_cursor)
    store.times["a"] = at(90)
    got = await read_all(store.source(), page.next_cursor)
    assert got == ["c", "d", "e", "f", "a"]


@pytest.mark.parametrize("inclusive", [False, True], ids=["after", "at-or-after"])
async def test_an_edit_on_every_page_skips_no_record(leaks: list[str], inclusive: bool) -> None:
    store = ZohoStore({k: at(i) for i, k in enumerate("abcdefgh")}, inclusive=inclusive)
    edits = iter(["a", "c", "e"])

    def edit(n: int) -> None:
        key = next(edits, None)
        if key is not None:
            store.times[key] = at(100 + n)

    got = await read_all(store.source(), after_page=edit)
    assert set("abcdefgh") <= set(got)
    assert list(dict.fromkeys(got))[:2] == ["a", "b"]


@pytest.mark.parametrize("tokens", [False, True], ids=["page", "page_token"])
@pytest.mark.parametrize("inclusive", [False, True], ids=["after", "at-or-after"])
async def test_a_tie_at_one_second_wider_than_a_page_reads_each_row_once(
    leaks: list[str],
    inclusive: bool,
    tokens: bool,
) -> None:
    """Five rows share one second, and a page holds two. The keyset cannot
    pass that second, so the cursor pages inside it and skips the ids it
    has seen. ``a`` sits one second before, at the edge of the re-read."""
    times = {"a": at(1), "b": at(2), "c": at(2), "d": at(2), "e": at(2), "f": at(2), "g": at(3)}
    store = ZohoStore(times, inclusive=inclusive, tokens=tokens)
    got = await read_all(store.source())
    assert got == ["a", "b", "c", "d", "e", "f", "g"]
    if tokens:
        sent = [r.url.params for r in store.requests if "page_token" in r.url.params]
        assert sent, "the tie never used the page token"
        assert all("page" not in params for params in sent)


@pytest.mark.parametrize("inclusive", [False, True], ids=["after", "at-or-after"])
async def test_a_tie_wider_than_the_offset_limit_raises_and_never_ends_the_read(
    leaks: list[str],
    inclusive: bool,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """CRM-Q24 item 3 and item 7. Seven rows share one second. A page holds
    two rows, and Zoho serves four by offset with no page token. The read
    must raise ``ZohoTieTooWide`` before the page that starts past the limit,
    and never return a last page (``next_cursor`` None) that ends it as done."""
    from gateway.crm_sources.zoho import client

    monkeypatch.setattr(client, "PER_PAGE", 2)
    monkeypatch.setattr(client, "OFFSET_LIMIT", 4)
    times = {"a": at(1), **{k: at(2) for k in "bcdefgh"}, "z": at(3)}
    store = ZohoStore(times, inclusive=inclusive)
    with pytest.raises(ZohoTieTooWide) as caught:
        await read_all(store.source())
    leaks.extend(exc_texts(caught.value))
    assert isinstance(caught.value, SourceError)
    assert caught.value.code == "tie_too_wide"
    assert caught.value.read == 4
    # The page that would start past the limit is never asked for.
    asked = [int(r.url.params["page"]) for r in store.requests if "page" in r.url.params]
    assert max(asked) * 2 <= 4


async def test_a_tie_with_a_page_token_reads_past_the_offset_limit(
    leaks: list[str], monkeypatch: pytest.MonkeyPatch,
) -> None:
    """CRM-Q24 item 7: the error applies only when Zoho sends no token."""
    from gateway.crm_sources.zoho import client

    monkeypatch.setattr(client, "PER_PAGE", 2)
    monkeypatch.setattr(client, "OFFSET_LIMIT", 4)
    times = {"a": at(1), **{k: at(2) for k in "bcdefgh"}, "z": at(3)}
    got = await read_all(ZohoStore(times, tokens=True).source())
    assert got == ["a", "b", "c", "d", "e", "f", "g", "h", "z"]


async def test_a_resume_reads_the_boundary_second_again(leaks: list[str]) -> None:
    """The keyset sends one second before ``since``, so a strict Zoho filter
    still returns the rows at ``since`` that the last page did not reach."""
    store = ZohoStore({"a": at(1), "b": at(2), "c": at(2)})
    page = await store.source().list_changed("deal")
    assert page.next_cursor is not None
    assert page.next_cursor.since == at(2)
    assert page.next_cursor.seen_ids == ("b",)
    assert page.next_cursor.page == 1
    await store.source().list_changed("deal", page.next_cursor)
    assert parsedate_to_datetime(store.requests[1].headers["If-Modified-Since"]) == at(1)


async def test_a_hidden_modified_time_loses_no_row(leaks: list[str]) -> None:
    """Fix round 2, P1. Zoho sorts and filters on ``Modified_Time``, and this
    tenant sends only ``Created_Time``. ``old`` was created long ago and edited
    after ``y``, so it sits on page 2 with a ``Created_Time`` older than any
    key the read could hold. A keyset on ``Created_Time`` dropped it."""
    store = ZohoStore(
        {"x": at(5), "y": at(6), "old": at(7), "z": at(8)},
        created={"x": at(5), "y": at(6), "old": at(-400 * 86400), "z": at(8)},
    )
    got = await read_all(store.source())
    assert sorted(got) == ["old", "x", "y", "z"]


async def test_created_time_is_shown_but_never_keys_the_cursor(leaks: list[str]) -> None:
    """``Created_Time`` stands in on the record, for a reader. The cursor
    pages by offset, because the server does not key on ``Created_Time``."""
    body = {
        "data": [
            {"id": "1", "Modified_Time": None, "Created_Time": "2026-10-01T10:00:05+00:00"},
            {"id": "2", "Created_Time": "2026-10-01T10:00:07+00:00"},
        ],
        "info": {"more_records": True},
    }
    fake = Fake([ok(body)])
    page = await fake.source().list_changed("deal")
    assert [r.modified_at for r in page.records] == [at(5), at(7)]
    assert page.next_cursor == SourceCursor(since=None, page=2, page_token=None, seen_ids=())


async def test_if_modified_since_is_sent_in_utc(leaks: list[str]) -> None:
    """A Zoho time carries its own offset (``+05:30`` for an IN tenant). The
    header is sent in UTC, the one form the live check covered."""
    ist = timezone(timedelta(hours=5, minutes=30))
    fake = Fake([httpx.Response(304)])
    since = datetime(2026, 10, 1, 15, 30, tzinfo=ist)
    await fake.source().list_changed("deal", SourceCursor(since=since))
    assert fake.requests[0].headers["If-Modified-Since"] == "Thu, 01 Oct 2026 10:00:00 +0000"


@pytest.mark.parametrize("status", [204, 304])
async def test_a_204_or_304_ends_the_read_with_no_error(leaks: list[str], status: int) -> None:
    fake = Fake([httpx.Response(status)])
    since = datetime(2026, 1, 1, tzinfo=UTC)
    page = await fake.source().list_changed("deal", SourceCursor(since=since))
    assert page.records == ()
    assert page.next_cursor is None
    assert fake.requests[0].headers["If-Modified-Since"] == "Thu, 01 Jan 2026 00:00:00 +0000"


async def test_more_records_with_an_empty_page_stops(leaks: list[str]) -> None:
    fake = Fake([ok({"data": [], "info": {"more_records": True}})])
    page = await fake.source().list_changed("deal")
    assert page.next_cursor is None


async def test_deleted_records_page_on_the_deleted_path(leaks: list[str]) -> None:
    body = {
        "data": [{"id": "9", "deleted_time": "2026-10-02T08:00:00+00:00", "type": "recycle"}],
        "info": {"more_records": False},
    }
    fake = Fake([ok(body)])
    page = await fake.source().list_deleted("company")
    assert fake.requests[0].url.path == "/crm/v2/Accounts/deleted"
    assert fake.requests[0].url.params["type"] == "all"
    assert page.records[0].ext_id == "9"
    assert page.records[0].modified_at == datetime(2026, 10, 2, 8, 0, tzinfo=UTC)


async def test_a_server_error_raises_a_source_error_with_no_token(leaks: list[str]) -> None:
    fake = Fake([ok({"code": "INTERNAL_ERROR"}, status=500)])
    with pytest.raises(SourceError) as caught:
        await fake.source().list_changed("deal")
    assert "500" in str(caught.value)
    leaks.extend(exc_texts(caught.value))


async def test_an_unknown_entity_sends_nothing() -> None:
    fake = Fake()
    with pytest.raises(ValueError):
        await fake.source().list_changed("invoice")
    assert fake.requests == []


# ── 5. Data centre ──────────────────────────────────────────────────────────


def token_body(**extra: Any) -> dict[str, Any]:
    return {
        "access_token": NEW_ACCESS,
        "refresh_token": REFRESH,
        "api_domain": "https://www.zohoapis.eu",
        "token_type": "Bearer",
        "expires_in": 3600,
        **extra,
    }


async def test_the_api_domain_of_the_token_response_takes_the_next_call(
    leaks: list[str],
) -> None:
    fake = Fake([ok(token_body()), rows("1")])
    source = ZohoSource(
        CONFIG,
        None,
        transport=httpx.MockTransport(fake.handle),
        sleep=fake.sleep,
        clock=lambda: NOW,
    )
    cred = await source.finish_consent(
        params=callback(location="eu"),
        scopes=["ZohoCRM.modules.READ"],
    )
    assert cred.provider_meta["api_domain"] == "https://www.zohoapis.eu"
    assert cred.provider_meta["accounts_server"] == "https://accounts.zoho.eu"
    assert cred.provider_meta["location"] == "eu"
    assert cred.scopes == ("ZohoCRM.modules.READ",)
    await source.list_changed("deal")
    token_req, api_req = fake.requests
    assert token_req.method == "POST"
    assert token_req.url.host == "accounts.zoho.eu"
    assert token_req.url.path == "/oauth/v2/token"
    assert SECRET not in str(token_req.url)
    assert CODE not in str(token_req.url)
    assert api_req.url.host == "www.zohoapis.eu"
    assert api_req.headers["Authorization"] == f"Zoho-oauthtoken {NEW_ACCESS}"
    # A token call costs no credit.
    assert source.credits_used == 1
    leaks.append(repr(cred))


@pytest.mark.parametrize(
    "domain",
    [
        "https://evil.example.com",
        "http://www.zohoapis.com",
        "https://www.zohoapis.com.evil.io",
        "https://www.zohoapis.com@evil.io",
        "https://www.zohoapis.com:8443",
        "https://www.zohoapis.com/crm",
        "",
    ],
)
async def test_an_api_domain_off_the_allowlist_raises_before_a_request(
    leaks: list[str],
    domain: str,
) -> None:
    fake = Fake([rows("1")])
    with pytest.raises(UntrustedHost) as caught:
        await fake.source(credential(api_domain=domain)).list_changed("deal")
    assert fake.requests == []
    leaks.extend(exc_texts(caught.value))


@pytest.mark.parametrize(
    "server",
    ["https://accounts.evil.com", "http://accounts.zoho.eu", "https://accounts.zoho.eu.evil.io"],
)
async def test_an_accounts_server_off_the_allowlist_raises_before_a_request(
    leaks: list[str],
    server: str,
) -> None:
    fake = Fake([ok(token_body())])
    source = fake.source()
    with pytest.raises(UntrustedHost) as caught:
        await source.finish_consent(params=callback(server), scopes=["s"])
    assert fake.requests == []
    leaks.extend(exc_texts(caught.value))


@pytest.mark.parametrize(
    ("server", "location"),
    [
        ("https://accounts.zoho.eu", "xx"),
        ("https://accounts.zoho.in", "eu"),
        ("https://accounts.zoho.com", "evil.example.com"),
    ],
    ids=["unknown-location", "location-of-another-centre", "a-host-as-location"],
)
async def test_a_location_off_the_allowlist_raises_before_a_request(
    leaks: list[str],
    server: str,
    location: str,
) -> None:
    fake = Fake([ok(token_body())])
    with pytest.raises(UntrustedHost) as caught:
        await fake.source().finish_consent(params=callback(server, location=location), scopes=["s"])
    assert fake.requests == []
    leaks.extend(exc_texts(caught.value))


@pytest.mark.parametrize(("location", "stored"), [("EU", "eu"), (None, "eu")])
async def test_the_location_is_normalised_or_derived_from_the_server(
    leaks: list[str],
    location: str | None,
    stored: str,
) -> None:
    fake = Fake([ok(token_body())])
    params = callback() if location is None else callback(location=location)
    cred = await fake.source().finish_consent(params=params, scopes=["s"])
    assert cred.provider_meta["location"] == stored


async def test_a_token_response_off_the_allowlist_is_refused(leaks: list[str]) -> None:
    fake = Fake([ok(token_body(api_domain="https://www.zohoapis.example"))])
    with pytest.raises(UntrustedHost) as caught:
        await fake.source().finish_consent(
            params=callback("https://accounts.zoho.com"),
            scopes=["s"],
        )
    assert len(fake.requests) == 1
    leaks.extend(exc_texts(caught.value))


def test_each_data_centre_is_on_the_allowlist() -> None:
    for dc in auth.ZOHO_DATA_CENTRES.values():
        assert auth.check_accounts_server(f"https://{dc.accounts_host}") == (
            f"https://{dc.accounts_host}"
        )
        assert auth.check_api_domain(f"https://{dc.api_host}/") == f"https://{dc.api_host}"
    # The eight of zoho.com/developer/oauth/multi-dc-support.html (2026-10-11).
    assert set(auth.ZOHO_DATA_CENTRES) == {"us", "eu", "in", "au", "jp", "ca", "sa", "uk"}
    assert auth.ZOHO_DATA_CENTRES["sa"] == auth.DataCentre("accounts.zoho.sa", "www.zohoapis.sa")
    assert auth.ZOHO_DATA_CENTRES["uk"] == auth.DataCentre("accounts.zoho.uk", "www.zohoapis.uk")


def test_the_consent_url_starts_at_the_us_server_and_holds_no_secret() -> None:
    url = httpx.URL(
        ZohoSource(CONFIG).consent_url(
            scopes=["ZohoCRM.modules.READ", "ZohoCRM.users.READ"], state="signed-state"
        )
    )
    assert url.scheme == "https"
    assert url.host == "accounts.zoho.com"
    assert url.path == "/oauth/v2/auth"
    assert url.params["scope"] == "ZohoCRM.modules.READ,ZohoCRM.users.READ"
    assert url.params["access_type"] == "offline"
    assert url.params["state"] == "signed-state"
    assert url.params["redirect_uri"] == CONFIG.redirect_uri
    assert SECRET not in str(url)


# ── 6. Refresh ──────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "answer",
    [
        ok({"error": "invalid_grant"}),
        ok({"error": "invalid_code"}),
        ok({"error": "invalid_grant"}, status=400),
        ok({"error": "invalid_code"}, status=401),
    ],
    ids=["invalid_grant", "invalid_code", "invalid_grant-400", "invalid_code-401"],
)
async def test_a_dead_refresh_token_raises_needs_reconnect_with_no_retry(
    leaks: list[str],
    answer: httpx.Response,
) -> None:
    fake = Fake([answer, answer, answer])
    source = fake.source()
    with pytest.raises(NeedsReconnect) as caught:
        await source.refresh()
    assert len(fake.requests) == 1
    assert fake.sleeps == []
    # The secret and the refresh token go in the form body, never in the URL.
    assert SECRET not in str(fake.requests[0].url)
    assert REFRESH not in str(fake.requests[0].url)
    assert REFRESH in fake.requests[0].content.decode()
    # The old credential stays as it was. The caller decides what to store.
    assert source.credential == credential()
    leaks.extend(exc_texts(caught.value))


@pytest.mark.parametrize(
    "answer",
    [
        ok({}, status=400),
        ok({}, status=401),
        ok({"error": "invalid_client"}, status=400),
        ok({"error": "invalid_redirect_uri"}, status=400),
    ],
    ids=["bare-400", "bare-401", "invalid_client", "invalid_redirect_uri"],
)
async def test_another_4xx_on_refresh_is_not_a_reconnect(
    leaks: list[str],
    answer: httpx.Response,
) -> None:
    """Only a dead refresh token asks an admin to connect again (fix round 1)."""
    fake = Fake([answer])
    source = fake.source()
    with pytest.raises(SourceError) as caught:
        await source.refresh()
    assert not isinstance(caught.value, NeedsReconnect)
    assert len(fake.requests) == 1
    leaks.extend(exc_texts(caught.value))


async def test_a_throttle_on_refresh_is_rate_limited(leaks: list[str]) -> None:
    """Zoho's accounts server throttles with ``Access Denied`` and HTTP 400."""
    throttle = ok(
        {
            "error": "Access Denied",
            "error_description": "You have made too many requests continuously. "
            "Please try again after some time.",
            "status": "failure",
        },
        status=400,
    )
    fake = Fake([throttle])
    with pytest.raises(RateLimited) as caught:
        await fake.source().refresh()
    assert len(fake.requests) == 1
    leaks.extend(exc_texts(caught.value))


async def test_a_server_error_on_refresh_is_not_a_reconnect(leaks: list[str]) -> None:
    fake = Fake([ok({}, status=503)])
    with pytest.raises(SourceError) as caught:
        await fake.source().refresh()
    assert not isinstance(caught.value, NeedsReconnect)
    leaks.extend(exc_texts(caught.value))


async def test_an_expired_token_refreshes_before_the_call(leaks: list[str]) -> None:
    expired = credential(expires_at=NOW + timedelta(minutes=2))
    fake = Fake([ok(token_body(api_domain="https://www.zohoapis.com")), rows("1")])
    source = fake.source(expired)
    await source.list_changed("deal")
    token_req, api_req = fake.requests
    assert token_req.url.path == "/oauth/v2/token"
    assert token_req.url.host == "accounts.zoho.com"
    assert api_req.headers["Authorization"] == f"Zoho-oauthtoken {NEW_ACCESS}"
    assert source.credential is not None
    assert source.credential.access_token == NEW_ACCESS
    assert source.credential.refresh_token == REFRESH
    assert source.credential.expires_at == NOW + timedelta(seconds=3600)
    assert source.credits_used == 1


@pytest.mark.parametrize("dead", [False, True], ids=["alive", "dead"])
async def test_concurrent_calls_at_expiry_send_one_token_request(
    leaks: list[str],
    dead: bool,
) -> None:
    """Single flight: N calls that find the token expired share one refresh.

    The token handler yields to the loop, so without the lock every call
    starts its own refresh. A dead token is asked about once, too.
    """
    calls = {"token": 0, "api": 0}

    async def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/oauth/v2/token":
            calls["token"] += 1
            for _ in range(3):
                await asyncio.sleep(0)
            if dead:
                return ok({"error": "invalid_grant"})
            return ok(token_body(api_domain="https://www.zohoapis.com"))
        calls["api"] += 1
        assert request.headers["Authorization"] == f"Zoho-oauthtoken {NEW_ACCESS}"
        return rows("1")

    source = ZohoSource(
        CONFIG,
        credential(expires_at=NOW - timedelta(minutes=1)),
        transport=httpx.MockTransport(handler),
        clock=lambda: NOW,
    )
    results = await asyncio.gather(
        *(source.list_changed("deal") for _ in range(5)),
        return_exceptions=True,
    )
    assert calls["token"] == 1
    if dead:
        assert all(isinstance(r, NeedsReconnect) for r in results), results
        assert calls["api"] == 0
        leaks.extend(t for r in results if isinstance(r, BaseException) for t in exc_texts(r))
    else:
        assert not [r for r in results if isinstance(r, BaseException)], results
        assert calls["api"] == 5


async def test_an_expired_token_that_cannot_refresh_sends_no_api_call(
    leaks: list[str],
) -> None:
    expired = credential(expires_at=NOW - timedelta(minutes=1))
    fake = Fake([ok({"error": "invalid_grant"}), rows("1")])
    source = fake.source(expired)
    with pytest.raises(NeedsReconnect) as caught:
        await source.list_changed("deal")
    assert len(fake.requests) == 1
    assert source.credits_used == 0
    leaks.extend(exc_texts(caught.value))


# ── 7. Credits ──────────────────────────────────────────────────────────────


async def test_n_calls_spend_n_credits() -> None:
    fake = Fake([rows("1") for _ in range(4)])
    source = fake.source()
    for _ in range(4):
        await source.list_changed("deal")
    assert source.credits_used == 4


async def test_the_call_past_the_budget_raises_and_sends_nothing() -> None:
    fake = Fake([rows("1") for _ in range(4)])
    source = fake.source(credit_budget=3)
    for _ in range(3):
        await source.list_changed("deal")
    with pytest.raises(BudgetExhausted) as caught:
        await source.list_changed("deal")
    assert len(fake.requests) == 3
    assert source.credits_used == 3
    assert (caught.value.used, caught.value.budget) == (3, 3)


async def test_a_retry_spends_a_credit_and_the_budget_stops_it() -> None:
    fake = Fake([too_many(), too_many(), rows("1")])
    source = fake.source(credit_budget=2)
    with pytest.raises(BudgetExhausted):
        await source.list_changed("deal")
    assert len(fake.requests) == 2


async def test_a_zero_budget_sends_nothing_and_does_not_refresh() -> None:
    fake = Fake([ok(token_body()), rows("1")])
    expired = credential(expires_at=NOW - timedelta(minutes=1))
    with pytest.raises(BudgetExhausted):
        await fake.source(expired, credit_budget=0).list_changed("deal")
    assert fake.requests == []


# ── Field definitions, pipelines, users ─────────────────────────────────────


async def test_field_defs_read_the_settings_api() -> None:
    fake = Fake([ok({"fields": [{"api_name": "Deal_Name"}]})])
    got = await fake.source().list_field_defs("deal")
    assert got == [{"api_name": "Deal_Name"}]
    assert fake.requests[0].url.path == "/crm/v8/settings/fields"
    assert fake.requests[0].url.params["module"] == "Deals"


async def test_pipelines_read_each_deal_layout() -> None:
    fake = Fake(
        [
            ok({"layouts": [{"id": "L1"}, {"id": "L2"}]}),
            ok({"pipeline": [{"id": "P1"}]}),
            ok({"pipelines": [{"id": "P2"}]}),
        ]
    )
    got = await fake.source().list_pipelines("deal")
    assert got == [{"id": "P1", "layout_id": "L1"}, {"id": "P2", "layout_id": "L2"}]
    assert fake.requests[1].url.params["layout_id"] == "L1"
    assert await fake.source().list_pipelines("contact") == []


async def test_a_scope_refusal_names_the_scope() -> None:
    fake = Fake([ok({"code": "OAUTH_SCOPE_MISMATCH", "message": "invalid scope"}, status=401)])
    with pytest.raises(ZohoScopeError) as caught:
        await fake.source().list_deal_layouts()
    assert caught.value.scope == "ZohoCRM.settings.layouts.READ"


@pytest.mark.parametrize("code", ["INVALID_MODULE", "NO_PERMISSION"])
async def test_a_module_the_account_refuses_is_a_module_refusal(code: str) -> None:
    """CRM-Q15. Measured 2026-10-15: a module turned off in Zoho answers
    INVALID_MODULE on v2 and NO_PERMISSION on v8, with HTTP 400."""
    fake = Fake([ok({"code": code, "message": "x", "status": "error"}, status=400)])
    with pytest.raises(ZohoModuleUnavailable) as caught:
        await fake.source().list_changed("company")
    assert (caught.value.module, caught.value.code) == ("Accounts", code)
    fake = Fake([ok({"code": code, "message": "x", "status": "error"}, status=400)])
    with pytest.raises(ZohoModuleUnavailable):
        await fake.source().list_deleted("deal")


async def test_another_400_and_a_401_are_not_a_module_refusal() -> None:
    fake = Fake([ok({"code": "INVALID_DATA", "message": "x"}, status=400)])
    with pytest.raises(SourceError) as caught:
        await fake.source().list_changed("company")
    assert not isinstance(caught.value, ZohoModuleUnavailable)
    fake = Fake([ok({"code": "INVALID_MODULE", "message": "x"}, status=401)])
    with pytest.raises(SourceError) as caught:
        await fake.source().list_changed("company")
    assert not isinstance(caught.value, ZohoModuleUnavailable)


async def test_users_become_source_records() -> None:
    fake = Fake([ok({"users": [{"id": "u1", "email": "a@x.com"}, {"email": "no-id"}]})])
    users = await fake.source().list_users()
    assert [u.ext_id for u in users] == ["u1"]
    assert users[0].entity == "user"
    assert fake.requests[0].url.params["type"] == "AllUsers"


def users_page(*ids: str, more: bool) -> httpx.Response:
    return ok({"users": [{"id": i} for i in ids], "info": {"more_records": more}})


async def test_users_read_every_page(leaks: list[str]) -> None:
    fake = Fake([users_page("u1", "u2", more=True), users_page("u3", more=False)])
    source = fake.source()
    users = await source.list_users()
    assert [u.ext_id for u in users] == ["u1", "u2", "u3"]
    assert [r.url.params["page"] for r in fake.requests] == ["1", "2"]
    assert all(r.url.params["per_page"] == "200" for r in fake.requests)
    assert source.credits_used == 2


async def test_users_stop_on_an_empty_page() -> None:
    fake = Fake([users_page("u1", more=True), users_page(more=True)])
    users = await fake.source().list_users()
    assert [u.ext_id for u in users] == ["u1"]
    assert len(fake.requests) == 2


async def test_users_paging_stops_at_the_budget() -> None:
    fake = Fake([users_page("u1", more=True), users_page("u2", more=False)])
    with pytest.raises(BudgetExhausted):
        await fake.source(credit_budget=1).list_users()
    assert len(fake.requests) == 1


# ── The seam ────────────────────────────────────────────────────────────────


def test_the_credential_is_provider_neutral() -> None:
    """Zoho's data-centre words live in ``provider_meta``, not in the shape."""
    names = {f.name for f in fields(SourceCredential)}
    # ``client_secret`` (WS-54 IN-8a) is the sealed secret of a DCR client.
    # It names no provider either, and it is empty for Zoho. ``issued_at``
    # (WS-54 IN-8b) is when the token was issued: no provider word, and None
    # for Zoho. ``server_url`` (INT-SEC-1 release 1) is the sealed URL of an
    # MCP server: no provider word, and empty for Zoho. ``resource_url``
    # (INT-SEC-1 release 2) is the sealed OAuth resource of an MCP server: no
    # provider word, and empty for Zoho.
    assert names == {"access_token", "refresh_token", "expires_at", "scopes",
                     "provider_meta", "client_secret", "issued_at", "server_url",
                     "resource_url"}
    params = inspect.signature(CrmSource.finish_consent).parameters
    assert set(params) == {"self", "params", "scopes"}


@pytest.mark.parametrize(
    "params",
    [
        {"error": "access_denied", "state": "signed"},
        {"accounts-server": "https://accounts.zoho.eu"},
        {"code": CODE},
    ],
    ids=["denied", "no-code", "no-accounts-server"],
)
async def test_a_callback_with_no_code_sends_nothing(
    leaks: list[str],
    params: dict[str, str],
) -> None:
    fake = Fake([ok(token_body())])
    with pytest.raises(SourceError) as caught:
        await fake.source().finish_consent(params=params, scopes=["s"])
    assert fake.requests == []
    leaks.extend(exc_texts(caught.value))


def test_the_protocol_exposes_the_current_credential() -> None:
    """The engine reads it after a call, to store a token the adapter refreshed."""
    assert isinstance(inspect.getattr_static(CrmSource, "credential"), property)


def test_the_registry_has_one_line_for_each_provider() -> None:
    """Zoho, and since MIR-1a the Salesforce mirror adapter."""
    from gateway.crm_sources.salesforce import SalesforceSource

    assert dict(SOURCES) == {"zoho": ZohoSource, "salesforce": SalesforceSource}
    assert source_class("zoho") is ZohoSource
    assert source_class("salesforce") is SalesforceSource
    with pytest.raises(KeyError):
        source_class("hubspot")


async def test_the_deep_link_needs_the_org_domain() -> None:
    """CRM-Q1 built it. Without ``domain_name`` there is no link to build, and
    ``test_crm_discovery.py`` holds the rest."""
    source = ZohoSource(CONFIG, credential())
    with pytest.raises(SourceError, match="domain"):
        source.deep_link("deal", "1")


async def test_credits_left_is_none_until_zoho_reports_it() -> None:
    """§5.2 item 6: Zoho sends the header after half of the credits are spent."""
    fake = Fake([
        ok({"data": []}), ok({"data": []}),
        ok({"data": []}, **{"X-API-CREDITS-REMAINING": "1234"}),
    ])
    source = fake.source()
    assert await source.credits_remaining() is None
    await source.list_changed("deal")
    assert await source.credits_remaining() is None
    await source.list_changed("deal")
    await source.list_changed("deal")
    assert await source.credits_remaining() == 1234


async def test_the_deleted_list_costs_two_credits() -> None:
    """§5.2 item 5. A refused call still costs its credits, so the count is the safe one."""
    fake = Fake([ok({"data": []})])
    source = fake.source()
    await source.list_deleted("company")
    assert source.credits_used == 2
    with pytest.raises(BudgetExhausted):
        await Fake([]).source(credit_budget=1).list_deleted("company")


async def test_the_record_count_reads_one_number() -> None:
    fake = Fake([ok({"count": 42}), ok({"count": "many"})])
    source = fake.source()
    assert await source.count_records("lead") == 42
    assert fake.requests[0].url.path.endswith("/Leads/actions/count")
    assert await source.count_records("lead") is None


def test_no_repr_holds_a_secret() -> None:
    texts = [repr(CONFIG), repr(credential()), str(credential())]
    for text in texts:
        for secret in PLANTED:
            assert secret not in text


# ── 12. Records by id (CRM-Q23b) ─────────────────────────────────────────────


async def test_a_read_by_ids_sends_one_call_and_keeps_only_the_asked_records(
    leaks: list[str],
) -> None:
    """The shape a probe on a live tenant measured on 2026-10-16: the read
    lists the module with ``ids=a,b,c``, and each row carries ``$se_module``."""
    answer = ok({"data": [
        {"id": "11", "Note_Title": "x", "$se_module": "Operator_Associates",
         "Modified_Time": "2026-10-01T10:00:00+05:30"},
        {"id": "12", "$se_module": "Operator_Associates"},
        {"id": "99", "$se_module": "Leads"},  # not asked: never returned
    ]})
    fake = Fake([answer])
    source = fake.source()
    records = await source.list_by_ids("note", ["11", "12", "13"])
    assert [r.ext_id for r in records] == ["11", "12"]
    assert records[0].fields["$se_module"] == "Operator_Associates"
    assert records[0].modified_at is not None
    request = fake.requests[0]
    assert request.url.path == "/crm/v2/Notes"
    assert request.url.params["ids"] == "11,12,13"
    assert "If-Modified-Since" not in request.headers
    assert source.credits_used == 1


async def test_a_read_by_ids_reads_a_generic_module_and_an_empty_answer() -> None:
    fake = Fake([ok(status=204)])
    assert await fake.source().list_by_ids("call", ["1"]) == ()
    assert fake.requests[0].url.path == "/crm/v2/Calls"
    assert await Fake([]).source().list_by_ids("note", []) == ()


async def test_a_read_by_ids_in_any_state_asks_for_unapproved_records() -> None:
    """Task 4254. ``approved`` defaults to ``true`` at Zoho, so only this read
    sends ``both``. A lead sends ``converted=both`` too."""
    row = {"id": "1", "$approved": False}
    fake = Fake([ok({"data": [row]}), ok({"data": [row]}), ok({"data": [row]})])
    source = fake.source()
    records = await source.list_by_ids("module:Quotes", ["1", "2"], any_state=True)
    assert [r.ext_id for r in records] == ["1"]
    assert dict(fake.requests[0].url.params) == {"ids": "1,2", "approved": "both"}
    await source.list_by_ids("lead", ["1"], any_state=True)
    assert dict(fake.requests[1].url.params) == {
        "ids": "1", "approved": "both", "converted": "both"}
    await source.list_by_ids("lead", ["1"])
    assert dict(fake.requests[2].url.params) == {"ids": "1"}, "a plain read is unchanged"


async def test_the_reads_of_the_normal_sync_send_no_approved_parameter() -> None:
    """The list decides what the mirror imports, and the walk compares it with
    the count. Both keep Zoho's default, so they stay one set of records."""
    fake = Fake([ok({"data": []}), ok({"count": 1})])
    source = fake.source()
    await source.list_changed("module:Quotes")
    await source.count_records("module:Quotes")
    assert all("approved" not in r.url.params for r in fake.requests)


@pytest.mark.parametrize(("status", "body"), [
    (400, {"code": "INVALID_DATA", "message": "approved"}),
    (200, {"info": {}}),
    (200, {"data": [{"Name": "no id"}]}),
    # A row that nobody asked for says that Zoho did not apply ``ids``.
    (200, {"data": [{"id": "999"}]}),
    (304, {}),
    # Task 6467: an answer that says it is cut.
    (200, {"data": [], "info": {"more_records": True}}),
])
async def test_a_read_in_any_state_never_takes_an_odd_answer_as_empty(
    status: int, body: dict[str, Any],
) -> None:
    """The caller deletes what the answer lacks (task 4254)."""
    fake = Fake([ok(body, status=status)])
    with pytest.raises(SourceError):
        await fake.source().list_by_ids("module:Quotes", ["1"], any_state=True)


async def test_a_whole_answer_in_any_state_passes_also_with_more_records() -> None:
    fake = Fake([ok({"data": [{"id": "1"}], "info": {"more_records": True}})])
    got = await fake.source().list_by_ids("module:Quotes", ["1"], any_state=True)
    assert [r.ext_id for r in got] == ["1"]


async def test_a_read_by_ids_refuses_more_than_the_cap_and_an_odd_id() -> None:
    from gateway.crm_sources.base import IDS_PER_CALL

    fake = Fake([])
    with pytest.raises(ValueError):
        await fake.source().list_by_ids("note", [str(i) for i in range(IDS_PER_CALL + 1)])
    with pytest.raises(SourceError):
        await fake.source().list_by_ids("note", ["1", "2&ids=3"])
    assert fake.requests == [], "nothing leaves"


async def test_a_read_by_ids_names_a_scope_and_a_module_refusal() -> None:
    fake = Fake([ok({"code": "OAUTH_SCOPE_MISMATCH", "message": "invalid scope"}, status=401)])
    with pytest.raises(ZohoScopeError) as caught:
        await fake.source().list_by_ids("note", ["1"])
    assert caught.value.scope == "ZohoCRM.modules.notes.READ"
    fake = Fake([ok({"code": "INVALID_MODULE", "message": "x"}, status=400)])
    with pytest.raises(ZohoModuleUnavailable):
        await fake.source().list_by_ids("note", ["1"])
    fake = Fake([ok({"code": "INTERNAL_ERROR"}, status=500)] * 5)
    with pytest.raises(SourceError):
        await fake.source().list_by_ids("note", ["1"])
