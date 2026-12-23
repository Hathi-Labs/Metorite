"""The sent-mail mark at the send seam of the email app (task 6226).

Each outbound send writes the member's mark BEFORE its provider call while
``CHAT_LATE_PLAIN_SEND_ORGS`` names the org (``transport/sent_mark.py``). The
late act of a parked plain card reads it (``late_card._refuse_sent_mail``).
With the flag off, no send path reads or writes Redis for it.

Every send here is a fake provider. No mail leaves.
"""
from __future__ import annotations

import ast
import asyncio
import inspect
import json
import time
from contextlib import asynccontextmanager
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi import BackgroundTasks
from gateway.routes.email.automation import drafting as d
from gateway.routes.email.automation import send_later
from gateway.routes.email.transport import forward as fwd
from gateway.routes.email.transport import send as snd
from gateway.routes.email.transport import sent_mark
from gateway.routes.email.transport.send import SendEmailRequest

from tests.unit import _held_card_fakes as F

TO = ["Kim@Contoso.test"]
CC = ["lee@contoso.test"]
BCC = ["records@contoso.test"]


@pytest.fixture()
def flag(monkeypatch) -> Any:
    from acb_common import get_settings

    def set_(value: str) -> None:
        monkeypatch.setattr(get_settings(), "chat_late_plain_send_orgs", value)

    set_(F.ORG)
    return set_


@pytest.fixture()
def redis(monkeypatch) -> F.FakeRedis:
    return F.install_redis(monkeypatch)


def _no_redis(monkeypatch) -> list[str]:
    """Each touch of Redis by the mark, recorded. The flag off must leave it empty."""
    touched: list[str] = []

    def client() -> Any:
        touched.append("redis")
        raise AssertionError("the flag is off, and the mark touched Redis")

    monkeypatch.setattr(sent_mark, "_tenant_redis", client)
    return touched


def _hash(redis: F.FakeRedis, subject: str = "Rates") -> dict[str, str]:
    from acb_common.tenant_redis import key, organization_scope

    with organization_scope(F.ORG):
        k = key(sent_mark.NAMESPACE, sent_mark._member(F.MEMBER),
                sent_mark.subject_digest(subject)).value
    return redis.hashes.get(k, {})


# ── 1. The mark ─────────────────────────────────────────────────────────────


async def test_the_mark_holds_digests_only_and_lives_as_long_as_a_card(flag, redis) -> None:
    from gateway.routes.email.automation.card_sent import card_record_ttl_s

    assert await sent_mark.note_send(F.ORG, F.MEMBER, subject="Rates", to=TO, cc=CC, bcc=BCC)
    [(k, fields)] = list(redis.hashes.items())
    assert len(fields) == 3
    assert redis.ttls[k] >= card_record_ttl_s()
    blob = json.dumps([k, fields])
    for word in ("kim", "lee", "records", "contoso", "Rates", F.MEMBER):
        assert word.lower() not in blob.lower(), word


async def test_with_the_flag_off_the_mark_touches_nothing(flag, monkeypatch) -> None:
    touched = _no_redis(monkeypatch)
    flag("")
    assert not await sent_mark.note_send(F.ORG, F.MEMBER, subject="Rates", to=TO)
    flag("another-org")
    assert not await sent_mark.note_send(F.ORG, F.MEMBER, subject="Rates", to=TO)
    assert touched == []


async def test_a_fault_of_the_write_logs_and_never_raises(flag, monkeypatch) -> None:
    logged: list[tuple[str, dict[str, Any]]] = []

    class _Log:
        def warning(self, event: str, **kw: Any) -> None:
            logged.append((event, kw))

    def client() -> Any:
        raise ConnectionError("redis down")

    monkeypatch.setattr(sent_mark, "_tenant_redis", client)
    monkeypatch.setattr(sent_mark, "_log", _Log())
    assert not await sent_mark.note_send(F.ORG, F.MEMBER, subject="Rates", to=TO)
    assert logged == [("email.sent_mark_failed", {"error": "ConnectionError"})]


async def test_the_read_counts_a_send_after_the_card_and_a_shared_person(flag, redis) -> None:
    await sent_mark.note_send(F.ORG, F.MEMBER, subject=" rates ", to=TO, cc=CC)
    since = "2000-01-01T00:00:00+00:00"
    assert await sent_mark.sent_since(F.ORG, F.MEMBER.upper(), subject="RATES",
                                      people=["kim@contoso.test"], since=since)
    assert not await sent_mark.sent_since(F.ORG, F.MEMBER, subject="Rates",
                                          people=["z@contoso.test"], since=since)
    assert not await sent_mark.sent_since(F.ORG, F.MEMBER, subject="Notes",
                                          people=TO, since=since)
    assert not await sent_mark.sent_since(F.ORG, "other@contoso.test", subject="Rates",
                                          people=TO, since=since)
    assert not await sent_mark.sent_since(F.ORG, F.MEMBER, subject="Rates", people=TO,
                                          since="2999-01-01T00:00:00+00:00")
    with pytest.raises(ValueError):
        await sent_mark.sent_since(F.ORG, F.MEMBER, subject="Rates", people=TO, since="")


async def test_the_late_claim_covers_the_race_window_only(flag, redis) -> None:
    """Review of a2d71d65, P1. Two presses of two cards of one mail in the
    same window: one claim. A card asked AFTER an earlier claim takes it over,
    so a late send on Monday never locks out the card of Tuesday. Mutation:
    drop the time test, or the takeover."""
    from datetime import UTC, datetime, timedelta

    now = datetime.now(UTC)
    asked = (now - timedelta(minutes=5)).isoformat()
    kw = {"subject": "Rates", "people": TO}
    assert await sent_mark.claim_late(F.ORG, F.MEMBER, card_id="a" * 32, since=asked, **kw)
    assert not await sent_mark.claim_late(F.ORG, F.MEMBER, card_id="b" * 32, since=asked, **kw)
    [(k, value)] = [(k, v) for k, v in redis.keys.items() if sent_mark.CLAIM_NAMESPACE in k]
    assert json.loads(value)["card"] == "a" * 32
    assert redis.ttls[k] == sent_mark.CLAIM_TTL_S <= 900
    later = (now + timedelta(minutes=2)).isoformat()
    assert await sent_mark.claim_late(F.ORG, F.MEMBER, card_id="c" * 32, since=later, **kw)
    assert json.loads(redis.keys[k])["card"] == "c" * 32
    redis.keys[k] = "not json"  # a value that does not parse is no claim
    assert await sent_mark.claim_late(F.ORG, F.MEMBER, card_id="d" * 32, since=asked, **kw)


# ── 2. POST /email/send: the real route ─────────────────────────────────────


class _Db:
    async def execute(self, statement: Any, params: Any = None) -> Any:
        return SimpleNamespace(fetchone=lambda: None, fetchall=lambda: [])


async def _route_send(monkeypatch, redis: F.FakeRedis | None) -> list[dict[str, str]]:
    """One send through the real route. Answers the mark as the provider saw
    it at its call."""
    seen: list[dict[str, str]] = []

    class _Provider:
        async def send_message(self, **_kw: Any) -> str:
            seen.append(dict(_hash(redis)) if redis is not None else {})
            return "msg-1"

    @asynccontextmanager
    async def session(*_a: Any, **_k: Any):
        yield _Db()

    @asynccontextmanager
    async def provider_session(*_a: Any, **_k: Any):
        yield SimpleNamespace(provider=_Provider())

    async def target(*_a: Any) -> Any:
        return None, None

    from acb_common import get_settings

    monkeypatch.setattr(get_settings(), "email_signature_templates_orgs", "", raising=False)
    monkeypatch.setattr(snd, "_tenant_session", session)
    monkeypatch.setattr(snd, "provider_session", provider_session)
    monkeypatch.setattr(snd, "_reply_target", target)
    await snd.send_email(SendEmailRequest(
        account_id="acc-1", to=TO, cc=CC, bcc=BCC, subject="Rates", body_text="Hi"),
        BackgroundTasks(), user=F.user())
    return seen


async def test_the_send_route_writes_the_mark_before_the_provider(flag, redis,
                                                                  monkeypatch) -> None:
    """Mutation: write the mark after the provider call, or drop it."""
    [at_call] = await _route_send(monkeypatch, redis)
    assert len(at_call) == 3


async def test_with_the_flag_off_the_send_route_touches_no_mark(flag, monkeypatch) -> None:
    touched = _no_redis(monkeypatch)
    flag("")
    assert len(await _route_send(monkeypatch, None)) == 1, "the mail did not go"
    assert touched == []


async def test_a_fault_of_the_mark_never_stops_a_live_send(flag, monkeypatch) -> None:
    def client() -> Any:
        raise ConnectionError("redis down")

    monkeypatch.setattr(sent_mark, "_tenant_redis", client)
    assert len(await _route_send(monkeypatch, None)) == 1


async def test_a_mark_never_refuses_a_live_send(flag, redis, monkeypatch) -> None:
    """A live send only writes the mark. A second live send of the same mail
    goes too: the live path is out of scope (§18.9.2, known gap 1)."""
    assert len(await _route_send(monkeypatch, redis)) == 1
    assert len(await _route_send(monkeypatch, redis)) == 1


# ── 3. POST /email/drafts/send: the real route ──────────────────────────────


async def _draft_send(monkeypatch, redis: F.FakeRedis | None) -> list[dict[str, str]]:
    from tests.unit._draft_send_lock import draft_lock_answer

    drow = SimpleNamespace(
        provider_message_id="pm-1", subject="Rates", body_text="Hi", thread_id=None,
        internet_message_id=None, to_addresses=json.dumps([{"email": TO[0]}]),
        cc_addresses=[{"email": CC[0]}], bcc_addresses=[])
    seen: list[dict[str, str]] = []

    class _Db2:
        async def execute(self, stmt: Any, params: Any = None) -> Any:
            if (lock := draft_lock_answer(stmt)) is not None:
                return lock
            return SimpleNamespace(fetchone=lambda: drow, fetchall=lambda: [])

    class _Provider:
        async def send_draft(self, _pmid: str) -> None:
            seen.append(dict(_hash(redis)) if redis is not None else {})

    @asynccontextmanager
    async def session(*_a: Any, **_k: Any):
        yield _Db2()

    @asynccontextmanager
    async def provider_session(*_a: Any, **_k: Any):
        yield SimpleNamespace(provider=_Provider())

    async def nothing(*_a: Any, **_k: Any) -> None:
        return None

    async def forms(*_a: Any, **_k: Any) -> Any:
        return SimpleNamespace(rendered=None)

    monkeypatch.setattr(d, "_tenant_session", session)
    monkeypatch.setattr(d, "_assert_account_owner", nothing)
    monkeypatch.setattr(d, "provider_session", provider_session)
    monkeypatch.setattr(d, "signature_forms", forms)
    monkeypatch.setattr(d, "draft_form", lambda *_a, **_k: "")
    await d.send_draft_endpoint(
        d.DraftSendRequest(account_id=F.BOX, draft_id="b0000000-0000-4000-8000-0000000000d1"),
        BackgroundTasks(), user=F.user())
    return seen


async def test_the_draft_send_writes_the_mark_before_the_provider(flag, redis,
                                                                  monkeypatch) -> None:
    """The chat tool ``send_draft``, a schedule that fires and the held card
    send a draft here. Mutation: drop the mark of ``send_draft_endpoint``."""
    [at_call] = await _draft_send(monkeypatch, redis)
    assert len(at_call) == 2


async def test_with_the_flag_off_the_draft_send_touches_no_mark(flag, monkeypatch) -> None:
    touched = _no_redis(monkeypatch)
    flag("")
    assert len(await _draft_send(monkeypatch, None)) == 1
    assert touched == []


# ── 4. The other send paths ─────────────────────────────────────────────────


@pytest.mark.parametrize("fn,first_slow_step", [
    (fwd.forward_email, "signature_forms("),
    (snd.send_plain_as_owner, "provider_session("),
    (snd.send_plain_to_many_as_owner, "provider_session("),
    (snd.send_email, "_bodies_of("),
    (d.send_draft_endpoint, "check_draft_files("),
], ids=["forward", "plain_one", "plain_many", "send", "draft"])
def test_each_send_path_writes_the_mark_first(fn: Any, first_slow_step: str) -> None:
    """A structural fence over each send path of the email app (review of
    a2d71d65, P3). The mark comes before the first read of files, of the
    signature, and of the provider sign-in, so the race window stays short.
    Mutation: drop one ``note_send``, or move it back above the provider."""
    src = inspect.getsource(fn)
    call = "_note_draft_send(" if fn is d.send_draft_endpoint else "sent_mark.note_send("
    assert call in src
    mark = src.index(call)
    assert mark < src.index(first_slow_step)
    if "provider_session(" in src:
        assert mark < src.index("provider_session(")
    if fn is d.send_draft_endpoint:
        assert "await sent_mark.note_send(" in inspect.getsource(d._note_draft_send)
    assert "sent_mark.note_send(" not in inspect.getsource(fwd._send_forward)


async def test_a_schedule_writes_the_mark_and_the_flag_off_reads_nothing(
    flag, redis, monkeypatch,
) -> None:
    """``POST /email/drafts/schedule`` writes the mark at the time of the
    schedule: the send comes later. Off, it reads no column and no Redis."""
    draft = SimpleNamespace(subject="Rates", to_addresses=json.dumps([{"email": TO[0]}]),
                            cc_addresses=[], bcc_addresses=[{"email": BCC[0]}])
    await send_later._note_scheduled(F.user(), F.MEMBER, draft)
    assert len(_hash(redis)) == 2
    assert "_note_scheduled(" in inspect.getsource(send_later.schedule_draft)

    class _Raises:
        def __getattr__(self, name: str) -> Any:
            raise AssertionError(f"the flag is off, and the schedule read {name}")

    touched = _no_redis(monkeypatch)
    flag("")
    await send_later._note_scheduled(F.user(), F.MEMBER, _Raises())
    assert touched == []


# ── 5. Every provider send of the gateway: the fence of the AGENTS.md rule ──

ROUTES = Path(__file__).resolve().parents[2] / "apps/services/gateway/gateway/routes"

#: The provider sends of the gateway that write no sent-mail mark, each with
#: the reason. A NEW provider send needs ``note_send`` in its function, or a
#: line here that a reviewer reads (review of a2d71d65, R7).
UNMARKED: dict[tuple[str, str], str] = {
    ("email/transport/forward.py", "_send_forward"):
        "forward_email writes the mark before it calls _send_forward.",
    ("email/digest.py", "send_digest"):
        "The inbox digest goes to the member's own address, never a chat mail.",
    ("email/digest.py", "_maybe_send_digest"):
        "The scheduled inbox digest goes to the member's own address.",
    ("email/automation/senders.py", "_mailto_unsubscribe"):
        "An RFC 2369 unsubscribe to a list address, with the list's own words.",
    ("notes/dispatch.py", "_dispatch_email"):
        "The follow-up of a meeting in Notes, with its own one-send claim "
        "(task 4778). It is no mail of the email app, so no plain card records it.",
    ("tasks/invite_reply.py", "_send"):
        "An iCalendar REPLY to the organizer of an invite: Accepted or Declined.",
}

_SENDS = {"send_message", "send_draft", "forward_message"}


def _provider_sends() -> dict[tuple[str, str], bool]:
    """Each top-level function of the routes that calls a provider send, and
    whether it writes the mark itself."""
    found: dict[tuple[str, str], bool] = {}
    for path in sorted(ROUTES.rglob("*.py")):
        text = path.read_text(encoding="utf-8")
        for top in ast.parse(text).body:
            if not isinstance(top, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            calls = [n for n in ast.walk(top) if isinstance(n, ast.Call)
                     and isinstance(n.func, ast.Attribute) and n.func.attr in _SENDS
                     and "provider" in ast.unparse(n.func.value)]
            if calls:
                src = ast.get_source_segment(text, top) or ""
                rel = path.relative_to(ROUTES).as_posix()
                found[(rel, top.name)] = "note_send(" in src or "_note_draft_send(" in src
    return found


def test_each_provider_send_writes_the_mark_or_names_its_reason() -> None:
    """Mutation: add a provider send in a new route with no ``note_send``,
    or drop the mark of a marked route."""
    found = _provider_sends()
    unmarked = {k for k, marked in found.items() if not marked}
    assert unmarked - set(UNMARKED) == set(), "a provider send writes no sent-mail mark"
    assert set(UNMARKED) - unmarked == set(), "a stale line in UNMARKED"
    assert {k for k, marked in found.items() if marked} >= {
        ("email/transport/send.py", "send_email"),
        ("email/automation/drafting.py", "send_draft_endpoint"),
        ("email/transport/send.py", "send_plain_as_owner"),
        ("email/transport/send.py", "send_plain_to_many_as_owner")}


# ── 6. A Redis that hangs never holds a live send ───────────────────────────


class _SlowRedis(F.FakeRedis):
    """Each write waits far past the limit, as a Redis that hangs does."""

    async def set(self, *_a: Any, **_k: Any) -> bool:
        await asyncio.sleep(5)
        return True

    def pipeline(self, transaction: bool = False) -> Any:
        fake = super().pipeline(transaction)

        async def execute() -> list[Any]:
            await asyncio.sleep(5)
            return []

        fake.execute = execute
        return fake


def _logged(monkeypatch, module: Any) -> list[tuple[str, dict[str, Any]]]:
    seen: list[tuple[str, dict[str, Any]]] = []

    class _Log:
        def warning(self, event: str, **kw: Any) -> None:
            seen.append((event, kw))

        def info(self, *_a: Any, **_k: Any) -> None:
            return None

    monkeypatch.setattr(module, "_log", _Log())
    return seen


async def test_a_redis_that_hangs_never_holds_a_live_send(flag, monkeypatch) -> None:
    """Review of a2d71d65, P2. Mutation: drop the ``wait_for`` of
    ``note_send``, and the send waits 5 seconds."""
    from acb_common.tenant_redis import TenantRedis

    monkeypatch.setattr(sent_mark, "_tenant_redis", lambda: TenantRedis(_SlowRedis()))
    seen = _logged(monkeypatch, sent_mark)
    start = time.monotonic()
    assert len(await _route_send(monkeypatch, None)) == 1, "the mail did not go"
    assert time.monotonic() - start < 1.5
    assert seen == [("email.sent_mark_failed", {"error": "TimeoutError"})]


async def test_a_redis_that_hangs_never_holds_the_live_mark(flag, monkeypatch) -> None:
    """``card_sent.note_live`` runs before the tool's own live send."""
    from acb_common.tenant_redis import TenantRedis
    from gateway.routes.email.automation import card_sent

    monkeypatch.setattr(card_sent, "_tenant_redis", lambda: TenantRedis(_SlowRedis()))
    seen = _logged(monkeypatch, card_sent)
    start = time.monotonic()
    assert not await card_sent.note_live(F.user(), "a" * 32, {"subject": "s", "people": []})
    assert time.monotonic() - start < 1.5
    assert seen == [("email.card_live_mark_failed", {"error": "TimeoutError"})]
