"""The digest, the bulk apply and the Graph subscription hold no session across I/O.

Spec: ``email_app_master_plan.md`` §10.4.6, "PR 2, the design" (EM-T4a-3 PR 2,
task 6488, items 5, 6 and 7). Before PR 2, each of the three jobs held one
database connection for its model call, its sign-in and its provider calls.

R7 fences:

* ``email-sync-tail-no-session-across-io``. The model ask, each sign-in,
  ``send_message``, ``bulk_apply``, each sleep and each Graph call see zero
  open blocks, and no two blocks are open at once. The dashboard and "send
  now" ask the model with zero open blocks too. A companion plants a call in
  a block and shows that the fence fails.
* ``email-digest-one-send``. The claim comes before the send, and a send that
  raises gives it back. R8: two runs at once send one mail.
* ``email-subscription-guarded-write``. The write lands only while the row
  holds the subscription that the run read. The loser deletes only what it
  created. R8: two runs at once leave one subscription.

Run (real Postgres)::

    bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_email_sync_tail_split.py -v -rs
"""
from __future__ import annotations

import asyncio
import json
from collections.abc import Awaitable, Callable
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest

pytest.importorskip("sqlalchemy")

import acb_llm.context as llm_context
import structlog
from acb_auth import UserContext
from acb_common import get_settings
from acb_common.db import BackgroundSlotTimeout
from email_ingestion.providers.base import ProviderSignInUnchecked
from gateway.routes.email import core as core_mod
from gateway.routes.email import digest as digest_mod
from gateway.routes.email.automation import senders as senders_mod
from gateway.routes.email.transport import sync as sync_mod
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.exc import TimeoutError as PoolTimeout

from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_email_automation_tenancy import (
    _BY_ACCOUNT,
    _bound,
    _isolated,
    _patch_providers,
    _rows,
    _scalar,
    _seed_message,
    _seed_settings,
    _watch_sessions,
)
from tests.unit.test_email_scheduler_tenancy import (
    _assert_non_priv,
    _count_as,
    _seed_account,
)
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

ORG = "11111111-2222-3333-4444-555555555555"
_ACC = "a0000000-0000-4000-8000-000000000001"
_ME = "me@tail.test"
_NO_CONNECTION = pytest.mark.parametrize("error", [
    BackgroundSlotTimeout(4, 30.0), PoolTimeout("full")], ids=["gate", "pool"])

#: The check of the sign-in got no answer (task 4211).
_UNCHECKED = ProviderSignInUnchecked("microsoft", "me", "http_503")

_Hook = Callable[[], Awaitable[None]]


class _Box:
    """A provider that records ``(call, open blocks)``. ``rotate_in`` names the
    call that refreshes the token. ``on`` runs code inside a named call."""

    def __init__(self, state: dict, *, rotate_in: str = "") -> None:
        self.state = state
        self.calls: list[tuple[str, int]] = []
        self.rotate_in = rotate_in
        self.token = 1
        self.on: dict[str, _Hook] = {}
        self.signs_in: bool | Exception = True
        #: One ``(new ids, failed ids)`` or one error for each ``bulk_apply``.
        self.tries: list[Any] = []
        self.renewable = True
        self.deleted: list[str] = []
        self.created: list[str] = []

    async def _call(self, name: str) -> None:
        self.calls.append((name, self.state["open"]))
        if name == self.rotate_in:
            self.token += 1
        if name in self.on:
            await self.on[name]()

    def names(self) -> list[str]:
        return [name for name, _open in self.calls]

    def credentials_dirty(self) -> bool:
        return self.token > 1

    def export_credentials(self) -> dict:
        return {"v": self.token}

    async def authenticate(self) -> bool:
        await self._call("authenticate")
        if isinstance(self.signs_in, Exception):
            raise self.signs_in
        return self.signs_in

    async def send_message(self, **_kw: Any) -> None:
        await self._call("send_message")

    async def bulk_apply(self, pmids, action, failed_out=None, **_kw):
        await self._call("bulk_apply")
        got = self.tries.pop(0)
        if isinstance(got, Exception):
            raise got
        rekeys, failed = got
        failed_out.extend(failed)
        return dict(rekeys)

    async def renew_subscription(self, sub_id, notification_url=None):
        await self._call("renew")
        if not self.renewable:
            raise RuntimeError("Graph refused the PATCH")
        return {"id": sub_id, "expirationDateTime": "2027-01-04T00:00:00Z"}

    async def create_subscription(self, url, client_state, resource=None):
        new = f"sub-new-{len(self.created) + 1}"
        self.created.append(new)
        await self._call("create")
        return {"id": new, "expirationDateTime": "2027-01-04T00:00:00Z"}

    async def delete_subscription(self, sub_id):
        self.deleted.append(sub_id)
        await self._call("delete")


def _raises(exc: BaseException) -> _Hook:
    async def _hook() -> None:
        raise exc
    return _hook


class _World:
    """The rows that the three jobs read and write, with the guards of their
    statements. ``fail`` maps the number of a block to the error of its open."""

    def __init__(self) -> None:
        self.settings = SimpleNamespace(
            digest_frequency="DAILY", last_digest_at=None,
            digest_time_of_day="00:00", digest_day_of_week=1,
            digest_categories=None, digest_send_to_email=True,
            morning_brief_enabled=True)
        self.account = SimpleNamespace(
            provider="microsoft", credentials_encrypted="x", email_address=_ME,
            user_id=_ME, webhook_subscription_id=None,
            webhook_client_state=None, webhook_expires_at=None)
        self.gone = False
        self.inbox = 3
        self.mails: dict[str, str] = {}
        self.tokens: list[str] = []
        self.state = {"open": 0, "opens": 0, "most": 0}
        self.fail: dict[int, Exception] = {}
        self.db = AsyncMock()
        self.db.execute = AsyncMock(side_effect=self._execute)

    @asynccontextmanager
    async def session(self, org=None):
        self.state["opens"] += 1
        if self.state["opens"] in self.fail:
            raise self.fail[self.state["opens"]]
        self.state["open"] += 1
        self.state["most"] = max(self.state["most"], self.state["open"])
        try:
            yield self.db
        finally:
            self.state["open"] -= 1

    async def _execute(self, stmt, params=None):
        sql, q = str(stmt), params or {}
        one = (self._on_settings(sql, q) if "email_assistant_settings" in sql
               else self._on_mail(sql, q) if "UPDATE email_messages" in sql
               else self._on_account(sql, q))
        if "COUNT(*) AS inbox" in sql:
            one = SimpleNamespace(inbox=self.inbox, unread=0, attachments=0)
        return MagicMock(fetchone=MagicMock(return_value=one),
                         fetchall=MagicMock(return_value=[]),
                         scalar=MagicMock(return_value=0))

    def _on_settings(self, sql: str, q: dict) -> Any:
        s = self.settings
        if "RETURNING last_digest_at" in sql:
            if (s.last_digest_at, s.digest_frequency, s.digest_send_to_email) \
                    == (q["was"], q["freq"], True):
                s.last_digest_at = datetime.now(UTC)
                return SimpleNamespace(last_digest_at=s.last_digest_at)
        elif "CAST(:claim" in sql:
            if s.last_digest_at == q["claim"]:
                s.last_digest_at = q["was"]
        elif "SET last_digest_at = now()" in sql:
            s.last_digest_at = datetime.now(UTC)
        else:
            return SimpleNamespace(**vars(s))
        return None

    def _on_account(self, sql: str, q: dict) -> Any:
        acc = self.account
        if "SET credentials_encrypted" in sql:
            self.tokens.append(q["creds"])
        elif "SET webhook_subscription_id" in sql:
            if self.gone or acc.webhook_subscription_id != q["was"]:
                return None
            acc.webhook_subscription_id = q["sid"]
            acc.webhook_client_state = q["cs"]
            acc.webhook_expires_at = q["exp"]
            return SimpleNamespace(id=_ACC)
        elif "SELECT provider, credentials_encrypted" in sql and not self.gone:
            return SimpleNamespace(**vars(acc))
        return None

    def _on_mail(self, sql: str, q: dict) -> None:
        if "SET provider_message_id = :new" in sql:
            if q["new"] in self.mails:
                raise IntegrityError(sql, q, Exception("unique"))
            if q["old"] in self.mails:
                self.mails[q["new"]] = self.mails.pop(q["old"])
        elif "SET folder = 'inbox'" in sql:
            for pmid in q["pmids"]:
                if self.mails.get(pmid) in ("archive", "trash"):
                    self.mails[pmid] = "inbox"


def _watch_brief(monkeypatch, state: dict, *,
                 raises: Exception | None = None,
                 on_ask: _Hook | None = None) -> list[int]:
    """The open blocks of each model ask, at the leaf of ``_llm_json``."""
    asks: list[int] = []

    async def _completion(model=None, messages=None, **_kw):
        asks.append(state["open"])
        if on_ask is not None:
            await on_ask()
        if raises is not None:
            raise raises
        msg = SimpleNamespace(content='{"brief": "Reply to Ada first."}')
        return SimpleNamespace(choices=[SimpleNamespace(message=msg)]), model

    monkeypatch.setattr(llm_context, "acompletion_with_fallback", _completion)
    return asks


@pytest.fixture()
def world(monkeypatch) -> SimpleNamespace:
    """The three jobs, real, over the fakes. ``slept`` holds the open blocks of
    each sleep."""
    w = _World()
    box = _Box(w.state)
    _watch_sessions(monkeypatch, w.state, w.db, double=w.session)
    _patch_providers(monkeypatch, box)
    monkeypatch.setattr(sync_mod, "_instantiate_provider", lambda *_a: box)
    monkeypatch.setattr(get_settings(), "gateway_session_secret", "wh", raising=False)
    monkeypatch.setenv("GATEWAY_PUBLIC_URL", "https://api.example.test")
    monkeypatch.setattr(digest_mod, "_digest_backlog_aging", AsyncMock(
        return_value=[{"subject": "Invoice?", "who": "Ada", "age_days": 3}]))
    monkeypatch.setattr(digest_mod, "_assert_account_owner", AsyncMock())
    monkeypatch.setattr(digest_mod, "resolve_account_filter",
                        AsyncMock(return_value=_ACC))
    slept: list[int] = []

    async def _sleep(_secs: float) -> None:
        slept.append(w.state["open"])

    monkeypatch.setattr(senders_mod.asyncio, "sleep", _sleep)
    return SimpleNamespace(w=w, box=box, slept=slept, state=w.state,
                           settings=w.settings, account=w.account)


async def _digest() -> None:
    await digest_mod._maybe_send_digest(_ACC)


async def _bulk(*pmids: str, action: str = "archive") -> None:
    await senders_mod._bulk_reconcile_provider(_ACC, list(pmids), action)


async def _subscribe() -> None:
    with _bound(ORG):
        await sync_mod._ensure_subscription(_ACC)


def _user() -> Any:
    return MagicMock(spec=UserContext, email=_ME)


def _assert_no_session_across_io(world: SimpleNamespace, asks: list[int]) -> None:
    """The one test of the fence ``email-sync-tail-no-session-across-io``."""
    held = [c for c in world.box.calls if c[1]]
    assert held == [], f"a session was open during {held}"
    assert not any(asks), "a session was open during the model ask"
    assert not any(world.slept), "a session was open during a sleep"
    assert world.state["most"] <= 1, "two sessions were open at once"


# ── 1. no session across I/O ────────────────────────────────────────────────


async def test_the_scheduled_digest_holds_no_session(world, monkeypatch) -> None:
    asks = _watch_brief(monkeypatch, world.state)
    await _digest()
    assert len(asks) == 1
    assert world.box.names() == ["authenticate", "send_message"]
    assert world.settings.last_digest_at is not None
    _assert_no_session_across_io(world, asks)


async def test_the_bulk_apply_holds_no_session(world) -> None:
    world.w.mails = {"m1": "archive"}
    world.box.tries = [({}, ["m1"])] * 3
    await _bulk("m1")
    assert world.box.names() == ["authenticate"] + ["bulk_apply"] * 3
    assert len(world.slept) == 2
    _assert_no_session_across_io(world, [])


@pytest.mark.parametrize("renewable", [True, False])
async def test_the_subscription_holds_no_session(renewable, world) -> None:
    world.account.webhook_subscription_id = "sub-old"
    world.account.webhook_expires_at = datetime.now(UTC) + timedelta(hours=1)
    world.box.renewable = renewable
    await _subscribe()
    assert world.box.names() == ["authenticate", "renew"] + (
        [] if renewable else ["delete", "create"])
    assert world.account.webhook_subscription_id == (
        "sub-old" if renewable else "sub-new-1")
    _assert_no_session_across_io(world, [])


async def test_the_two_request_digests_ask_with_no_session(world, monkeypatch) -> None:
    """The sign-in and the send of "send now" hold none too (EM-T4a-4 slice 6)."""
    asks = _watch_brief(monkeypatch, world.state)
    shown = await digest_mod.get_digest(
        account_id=_ACC, period="day", user=_user())
    sent = await digest_mod.send_digest(
        digest_mod.DigestSendRequest(account_id=_ACC), user=_user())
    assert shown["brief"] == "Reply to Ada first."
    assert sent == {"sent": True, "to": _ME}
    assert asks == [0, 0]
    _assert_no_session_across_io(world, asks)
    assert world.state["most"] == 1


async def test_the_fence_can_fail(world, monkeypatch) -> None:
    """The plant is the shape before PR 2: the job inside a block."""
    asks = _watch_brief(monkeypatch, world.state)
    async with world.w.session():
        await _digest()
    assert asks == [1]
    with pytest.raises(AssertionError, match="a session was open during"):
        _assert_no_session_across_io(world, asks)


# ── 2 to 4. the digest: one send ────────────────────────────────────────────


async def test_a_model_that_raises_costs_only_the_brief(world, monkeypatch) -> None:
    asks = _watch_brief(monkeypatch, world.state, raises=RuntimeError("down"))
    bodies: list[str] = []
    real = world.box.send_message

    async def _send(**kw):
        bodies.append(kw["body_text"])
        await real(**kw)

    world.box.send_message = _send
    await _digest()
    await _digest()  # the claim stands, so the next cycle sends nothing
    assert asks and len(bodies) == 1 and "Inbox digest" in bodies[0]
    assert world.settings.last_digest_at is not None


async def test_a_brief_that_is_off_asks_nothing(world, monkeypatch) -> None:
    asks = _watch_brief(monkeypatch, world.state)
    world.settings.morning_brief_enabled = False
    await _digest()
    assert asks == [] and "send_message" in world.box.names()


@pytest.mark.parametrize("was", [None, "old"])
async def test_a_send_that_raises_gives_the_claim_back(
        was, world, monkeypatch) -> None:
    _watch_brief(monkeypatch, world.state)
    old = datetime.now(UTC) - timedelta(days=3) if was else None
    world.settings.last_digest_at = old
    world.box.on["send_message"] = _raises(RuntimeError("Graph 503"))
    await _digest()
    assert world.settings.last_digest_at == old
    del world.box.on["send_message"]
    await _digest()
    await _digest()
    assert world.box.names().count("send_message") == 2
    assert world.settings.last_digest_at not in (None, old)


async def test_the_claim_is_there_before_the_send(world, monkeypatch) -> None:
    """A stamp after the send needs a new connection. A full pool would lose
    it, and each later cycle would send the digest again."""
    _watch_brief(monkeypatch, world.state)
    seen: list[Any] = []

    async def _look() -> None:
        seen.append(world.settings.last_digest_at)

    world.box.on["send_message"] = _look
    await _digest()
    assert len(seen) == 1 and seen[0] is not None


@pytest.mark.parametrize("why", ["refused", "unchecked", "empty"])
async def test_a_run_that_cannot_send_claims_nothing(
        why, world, monkeypatch) -> None:
    asks = _watch_brief(monkeypatch, world.state)
    if why == "empty":
        world.w.inbox = 0
        monkeypatch.setattr(digest_mod, "_digest_backlog_aging",
                            AsyncMock(return_value=[]))
    else:
        world.box.signs_in = (
            False if why == "refused" else _UNCHECKED)
    await _digest()
    assert world.settings.last_digest_at is None
    assert "send_message" not in world.box.names()
    assert len(asks) == (0 if why == "empty" else 1)


@pytest.mark.parametrize("change", [
    {"last_digest_at": datetime(2026, 1, 1, tzinfo=UTC)},
    {"digest_frequency": "OFF"}, {"digest_frequency": "WEEKLY"},
    {"digest_send_to_email": False}],
    ids=["another-send", "off", "weekly", "no-email"])
async def test_a_change_during_the_sign_in_stops_the_send(
        change, world, monkeypatch) -> None:
    _watch_brief(monkeypatch, world.state)

    async def _change() -> None:
        vars(world.settings).update(change)

    world.box.on["authenticate"] = _change
    await _digest()
    assert world.box.names() == ["authenticate"]
    assert world.settings.last_digest_at == change.get("last_digest_at")


@_NO_CONNECTION
async def test_a_claim_with_no_connection_sends_nothing(
        error, world, monkeypatch) -> None:
    _watch_brief(monkeypatch, world.state)
    world.w.fail = {3: error}  # blocks 1 and 2 read
    await _digest()
    assert world.box.names() == ["authenticate"]
    assert world.settings.last_digest_at is None
    await _digest()
    assert world.box.names().count("send_message") == 1


@_NO_CONNECTION
@pytest.mark.parametrize("times", [1, 2])
async def test_a_release_gets_one_more_try(
        times, error, world, monkeypatch) -> None:
    _watch_brief(monkeypatch, world.state)
    world.box.on["send_message"] = _raises(RuntimeError("Graph 503"))
    world.w.fail = {4 + i: error for i in range(times)}
    with structlog.testing.capture_logs() as caps:
        await _digest()
    events = [c["event"] for c in caps]
    assert (world.settings.last_digest_at is None) is (times == 1)
    assert ("email.digest_claim_kept" in events) is (times == 2)
    assert "email.digest_send_failed" in events, "the error of the send is lost"


async def test_the_sign_in_uses_the_token_of_after_the_ask(
        world, monkeypatch) -> None:
    """Another job rotates the token while the model thinks. The credentials of
    the first block are old then."""
    fresh = _Box(world.state)
    boxes = {"x": world.box, "rotated": fresh}
    monkeypatch.setattr(core_mod, "_decrypt_credentials",
                        lambda raw: ({"raw": raw}, MagicMock()))
    monkeypatch.setattr(core_mod, "_instantiate_provider",
                        lambda _name, creds: boxes[creds["raw"]])

    async def _rotate() -> None:
        world.account.credentials_encrypted = "rotated"

    _watch_brief(monkeypatch, world.state, on_ask=_rotate)
    await _digest()
    assert world.box.calls == []
    assert fresh.calls == [("authenticate", 0), ("send_message", 0)]


@pytest.mark.parametrize("why", ["gone", "gate", "pool"])
async def test_a_mailbox_that_cannot_be_read_again_claims_nothing(
        why, world, monkeypatch) -> None:
    async def _purge() -> None:
        world.w.gone = why == "gone"

    asks = _watch_brief(monkeypatch, world.state, on_ask=_purge)
    if why != "gone":
        world.w.fail = {2: BackgroundSlotTimeout(4, 30.0) if why == "gate"
                        else PoolTimeout("full")}
    await _digest()
    assert asks == [0] and world.box.calls == []
    assert world.settings.last_digest_at is None


# ── 5. the bulk apply ───────────────────────────────────────────────────────


async def test_a_rekey_is_written_before_the_next_sleep(world, monkeypatch) -> None:
    world.w.mails = {"m1": "archive", "m2": "archive", "m3": "archive"}
    world.box.tries = [({"m1": "n1"}, ["m2", "m3"]),
                       ({"m2": "n2"}, ["m3"]), ({}, ["m3"])]
    seen: list[set[str]] = []

    async def _sleep(_secs: float) -> None:
        seen.append(set(world.w.mails))

    monkeypatch.setattr(senders_mod.asyncio, "sleep", _sleep)
    await _bulk("m1", "m2", "m3")
    assert seen == [{"n1", "m2", "m3"}, {"n1", "n2", "m3"}]
    # The mail that failed three times goes back to the inbox.
    assert world.w.mails == {"n1": "archive", "n2": "archive", "m3": "inbox"}


@_NO_CONNECTION
async def test_the_next_block_writes_the_ids_of_a_block_with_no_connection(
        error, world) -> None:
    world.w.mails = {"m1": "archive", "m2": "archive"}
    world.box.tries = [({"m1": "n1"}, ["m2"]), ({"m2": "n2"}, [])]
    world.w.fail = {2: error, 3: error}  # block 1 reads
    await _bulk("m1", "m2")
    assert world.w.mails == {"n1": "archive", "n2": "archive"}
    assert world.state["opens"] == 4


@_NO_CONNECTION
@pytest.mark.parametrize("lost", [False, True])
async def test_a_last_block_writes_the_ids_that_are_left(
        lost, error, world) -> None:
    world.w.mails = {"m1": "archive"}
    world.box.tries = [({"m1": "n1"}, [])]
    world.w.fail = dict.fromkeys((2, 3, 4, 5) if lost else (2, 3), error)
    with structlog.testing.capture_logs() as caps:
        await _bulk("m1")
    assert world.w.mails == ({"m1": "archive"} if lost else {"n1": "archive"})
    assert ("email.bulk_rekeys_lost" in [c["event"] for c in caps]) is lost


async def test_an_id_that_another_row_holds_stops_no_other_id(world) -> None:
    world.w.mails = {"m1": "archive", "taken": "inbox", "m2": "archive",
                     "m3": "archive"}
    world.box.tries = [({"m1": "taken", "m2": "n2"}, ["m3"]),
                       ({}, ["m3"]), ({}, ["m3"])]
    await _bulk("m1", "m2", "m3")
    assert world.w.mails == {"m1": "archive", "taken": "inbox",
                             "n2": "archive", "m3": "inbox"}


@_NO_CONNECTION
@pytest.mark.parametrize("lost", [False, True])
async def test_a_bulk_apply_that_raises_still_writes_the_waiting_ids(
        lost, error, world) -> None:
    world.w.mails = {"m1": "archive", "m2": "archive"}
    world.box.tries = [({"m1": "n1"}, ["m2"]), RuntimeError("Graph 503")]
    world.w.fail = dict.fromkeys((2, 3, 4, 5) if lost else (2, 3), error)
    with structlog.testing.capture_logs() as caps:
        await _bulk("m1", "m2")
    assert set(world.w.mails) == {"m1" if lost else "n1", "m2"}
    events = {c["event"]: c for c in caps}
    assert ("email.bulk_rekeys_lost" in events) is lost
    assert events["email.bulk_reconcile_failed"]["error"] == "Graph 503"


@pytest.mark.parametrize("refusal", [
    False, _UNCHECKED], ids=["refused", "unchecked"])
async def test_a_bulk_apply_with_no_sign_in_reverts(refusal, world) -> None:
    world.w.mails = {"m1": "archive"}
    world.box.signs_in = refusal
    await _bulk("m1")
    assert world.box.names() == ["authenticate"]
    assert world.w.mails == {"m1": "inbox"}


@_NO_CONNECTION
async def test_a_revert_gets_one_more_try(error, world) -> None:
    world.w.mails = {"m1": "archive"}
    world.box.signs_in = False
    world.w.fail = {2: error}
    await _bulk("m1")
    assert world.w.mails == {"m1": "inbox"}


async def test_a_flag_action_reverts_nothing(world) -> None:
    world.w.mails = {"m1": "archive"}
    world.box.tries = [({}, ["m1"])] * 3
    await _bulk("m1", action="read")
    assert world.w.mails == {"m1": "archive"}
    assert world.state["opens"] == 1


# ── 6. the subscription: the guarded write ──────────────────────────────────


@pytest.mark.parametrize("stored", ["other", None], ids=["another-run", "purged"])
@pytest.mark.parametrize("created", [True, False], ids=["created", "renewed"])
async def test_a_lost_guard_deletes_only_what_this_run_created(
        created, stored, world) -> None:
    """R7 fence ``email-subscription-guarded-write``."""
    if not created:
        world.account.webhook_subscription_id = "sub-old"

    async def _race() -> None:
        world.w.gone = stored is None
        world.account.webhook_subscription_id = stored

    world.box.on["create" if created else "renew"] = _race
    await _subscribe()
    assert world.account.webhook_subscription_id == stored
    assert world.box.deleted == (["sub-new-1"] if created else [])


async def test_a_graph_error_writes_no_subscription(world) -> None:
    world.box.on["create"] = _raises(RuntimeError("Graph 503"))
    await _subscribe()
    assert world.account.webhook_subscription_id is None
    assert world.state["opens"] == 1


@_NO_CONNECTION
async def test_the_subscription_write_gets_one_more_try(error, world) -> None:
    world.w.fail = {2: error}
    await _subscribe()
    assert world.account.webhook_subscription_id == "sub-new-1"
    assert world.box.deleted == []


@_NO_CONNECTION
@pytest.mark.parametrize("delete_fails", [False, True])
@pytest.mark.parametrize("created", [True, False], ids=["created", "renewed"])
async def test_a_write_that_raises_deletes_only_what_this_run_created(
        created, delete_fails, error, world) -> None:
    """No row names the new subscription, so nobody would renew or delete it."""
    if not created:
        world.account.webhook_subscription_id = "sub-old"
    if delete_fails:
        world.box.on["delete"] = _raises(RuntimeError("Graph 503"))
    world.w.fail = {2: error, 3: error}
    with structlog.testing.capture_logs() as caps:
        await _subscribe()
    assert world.box.deleted == (["sub-new-1"] if created else [])
    assert world.account.webhook_subscription_id == (None if created else "sub-old")
    [failed] = [c for c in caps if c["event"] == "email.subscription_failed"]
    assert failed["error"] == str(error)[:200]


async def test_a_write_that_fails_another_way_keeps_the_subscription(world) -> None:
    """The commit can land and lose its answer. Then the row names the new id."""
    world.w.fail = {2: RuntimeError("the connection closed at the commit")}
    with structlog.testing.capture_logs() as caps:
        await _subscribe()
    assert world.box.deleted == []
    assert [c for c in caps if c["event"] == "email.subscription_failed"]


# ── 7. the token ────────────────────────────────────────────────────────────


@pytest.mark.parametrize(("job", "call"), [
    ("digest", "send_message"), ("bulk", "bulk_apply"), ("sub", "create")])
@pytest.mark.parametrize("where", ["sign-in", "call"])
async def test_a_rotated_token_is_stored_when_the_call_raises(
        where, job, call, world, monkeypatch) -> None:
    _watch_brief(monkeypatch, world.state)
    world.box.rotate_in = "authenticate" if where == "sign-in" else call
    world.box.on[call] = _raises(RuntimeError("Graph 503"))
    world.w.mails = {"m1": "archive"}
    await {"digest": _digest, "bulk": lambda: _bulk("m1"),
           "sub": _subscribe}[job]()
    assert call in world.box.names()
    assert world.w.tokens == ["enc:" + json.dumps({"v": 2})]
    _assert_no_session_across_io(world, [])


# ── R8 ──────────────────────────────────────────────────────────────────────


def _meeting(count: int = 2) -> _Hook:
    """A barrier: each caller waits until *count* of them are inside."""
    inside, both = [], asyncio.Event()

    async def _meet() -> None:
        inside.append(1)
        if len(inside) >= count:
            both.set()
        await asyncio.wait_for(both.wait(), 30)
    return _meet


_ACCOUNT_SQL = ("SELECT webhook_subscription_id AS sid, credentials_encrypted "
                "AS creds FROM email_accounts WHERE id = CAST(:a AS uuid)")


@_DB_GATE
class TestTheSyncTailOnPostgres:
    """On a real Postgres, as the non-owner role ``acb_app_h3rls`` under FORCE
    RLS. Only the provider and the model leaf are fakes."""

    @asynccontextmanager
    async def _org_b(self, p, app_engine, monkeypatch):  # noqa: F811
        """The real sessions of org B, counted, and one provider for the jobs."""
        _assert_non_priv(app_engine)
        state = {"open": 0, "most": 0}
        real = digest_mod._tenant_session

        @asynccontextmanager
        async def _counted(*a, **kw):
            async with real(*a, **kw) as db:
                state["open"] += 1
                state["most"] = max(state["most"], state["open"])
                try:
                    yield db
                finally:
                    state["open"] -= 1

        _watch_sessions(monkeypatch, state, None, double=_counted)
        box = _Box(state)
        _patch_providers(monkeypatch, box)
        monkeypatch.setattr(sync_mod, "_instantiate_provider", lambda *_a: box)
        monkeypatch.setattr(get_settings(), "gateway_session_secret", "wh",
                            raising=False)
        monkeypatch.setenv("GATEWAY_PUBLIC_URL", "https://api.example.test")
        async with tenant_engine_scope(
                p.app_url.render_as_string(hide_password=False)):
            with _bound(p.org_b):
                yield box

    @staticmethod
    def _digest_box(p, **settings) -> str:
        acc = _seed_account(p.admin_engine, org=p.org_b, owner="b@tail.test")
        _seed_settings(p.admin_engine, org=p.org_b, account_id=acc, **{
            "digest_frequency": "DAILY", "digest_time_of_day": "00:00", **settings})
        _seed_message(p.admin_engine, org=p.org_b, account_id=acc,
                      sender="new@ext-tail.test")
        return acc

    @staticmethod
    def _stamp(p, acc: str) -> datetime | None:
        return _scalar(p.admin_engine, "SELECT last_digest_at FROM "
                       f"email_assistant_settings {_BY_ACCOUNT}", {"a": acc})

    async def test_two_digest_runs_at_once_send_one_mail(
        self, promoted, app_engine, monkeypatch,  # noqa: F811
    ):
        """R7 fence ``email-digest-one-send``. Both runs read a digest that is
        due before either one claims it."""
        p, acc = promoted, self._digest_box(promoted)
        async with self._org_b(p, app_engine, monkeypatch) as box:
            box.on["authenticate"] = _meeting()
            await asyncio.wait_for(asyncio.gather(
                digest_mod._maybe_send_digest(acc),
                digest_mod._maybe_send_digest(acc)), 60)
        assert box.names().count("authenticate") == 2, "the runs did not overlap"
        assert box.names().count("send_message") == 1
        assert self._stamp(p, acc) is not None
        _isolated(p, "email_assistant_settings", acc, expect_b=1)
        stamped = ("SELECT count(*) FROM email_assistant_settings "
                   f"{_BY_ACCOUNT} AND last_digest_at IS NOT NULL")
        assert _count_as(p.app_url, p.org_b, stamped, {"a": acc}) == 1
        assert _count_as(p.app_url, p.org_a, stamped, {"a": acc}) == 0

    @pytest.mark.parametrize("change", [
        "digest_frequency = 'OFF'", "digest_frequency = 'WEEKLY'",
        "digest_send_to_email = false"], ids=["off", "weekly", "no-email"])
    async def test_a_change_of_the_member_during_the_sign_in_wins(
        self, change, promoted, app_engine, monkeypatch,  # noqa: F811
    ):
        """The real SQL of ``_claim_digest``: each guard of the settings."""
        p, acc = promoted, self._digest_box(promoted)

        async def _change() -> None:
            with p.admin_engine.begin() as c:
                assert c.execute(text(
                    f"UPDATE email_assistant_settings SET {change} {_BY_ACCOUNT}"),
                    {"a": acc}).rowcount == 1

        async with self._org_b(p, app_engine, monkeypatch) as box:
            box.on["authenticate"] = _change
            await digest_mod._maybe_send_digest(acc)
        assert box.names() == ["authenticate"]
        assert self._stamp(p, acc) is None

    async def test_a_failed_read_of_the_brief_switch_keeps_the_block(
        self, promoted, app_engine, monkeypatch,  # noqa: F811
    ):
        """The read fails on a REAL statement. Its savepoint rolls back, and the
        block still reads in org B. Without it, the block is aborted."""
        p, acc = promoted, self._digest_box(promoted)
        async with self._org_b(p, app_engine, monkeypatch), \
                digest_mod._tenant_session() as db:
            with monkeypatch.context() as broken:
                broken.setattr(digest_mod, "text", lambda _sql: text("SELECT 1/0"))
                assert await digest_mod._morning_brief_on(db, acc) is False
            seen = (await db.execute(text(
                "SELECT count(*) FROM email_accounts WHERE id = CAST(:a AS uuid)"),
                {"a": acc})).scalar()
        assert seen == 1

    async def test_a_failed_send_puts_the_old_stamp_back(
        self, promoted, app_engine, monkeypatch,  # noqa: F811
    ):
        old = datetime.now(UTC) - timedelta(days=3)
        p, acc = promoted, self._digest_box(promoted, last_digest_at=old)
        async with self._org_b(p, app_engine, monkeypatch) as box:
            during: list[Any] = []

            async def _fails() -> None:
                during.append(self._stamp(p, acc))
                raise RuntimeError("Graph 503")

            box.on["send_message"] = _fails
            await digest_mod._maybe_send_digest(acc)
            assert during and during[0] > old, "the claim came after the send"
            assert self._stamp(p, acc) == old
            del box.on["send_message"]
            await digest_mod._maybe_send_digest(acc)
        assert self._stamp(p, acc) > old

    async def test_a_release_keeps_a_newer_stamp(
        self, promoted, app_engine, monkeypatch,  # noqa: F811
    ):
        """"Send now" stamps while the scheduled send hangs, and then the
        scheduled send fails."""
        p, acc = promoted, self._digest_box(promoted)
        newer = datetime.now(UTC) + timedelta(minutes=1)
        async with self._org_b(p, app_engine, monkeypatch) as box:
            async def _send_now() -> None:
                with p.admin_engine.begin() as c:
                    c.execute(text("UPDATE email_assistant_settings SET "
                                   f"last_digest_at = :n {_BY_ACCOUNT}"),
                              {"n": newer, "a": acc})
                raise RuntimeError("Graph 503")

            box.on["send_message"] = _send_now
            await digest_mod._maybe_send_digest(acc)
        assert self._stamp(p, acc) == newer

    async def test_a_model_that_raises_still_sends_in_b(
        self, promoted, app_engine, monkeypatch,  # noqa: F811
    ):
        """Before PR 2 the rollback after a failed ask ended the tenant of the
        block, so the digest found no mailbox and sent nothing."""
        p, acc = promoted, self._digest_box(promoted, morning_brief_enabled=True)
        monkeypatch.setattr(digest_mod, "_digest_backlog_aging", AsyncMock(
            return_value=[{"subject": "Invoice?", "age_days": 3}]))
        async with self._org_b(p, app_engine, monkeypatch) as box:
            asks = _watch_brief(monkeypatch, box.state, raises=RuntimeError("down"))
            await digest_mod._maybe_send_digest(acc)
        assert asks and not any(asks)
        assert box.names().count("send_message") == 1
        assert box.state["most"] == 1
        assert self._stamp(p, acc) is not None

    async def test_a_failed_commitments_read_still_sends_in_b(
        self, promoted, app_engine, monkeypatch,  # noqa: F811
    ):
        """``_digest_commitments`` rolls the read block back, and that ends its
        tenant. The mailbox is read before it, so the digest still goes out."""
        async def _broken(db, *_a, **_kw):
            await db.execute(text("SELECT 1/0"))

        monkeypatch.setattr(digest_mod, "_commitments_core", _broken)
        p, acc = promoted, self._digest_box(promoted)
        async with self._org_b(p, app_engine, monkeypatch) as box:
            await digest_mod._maybe_send_digest(acc)
        assert box.names() == ["authenticate", "send_message"]
        assert self._stamp(p, acc) is not None

    @staticmethod
    def _mail(p, acc: str, pmid: str, folder: str = "archive") -> str:
        mid = _seed_message(p.admin_engine, org=p.org_b, account_id=acc,
                            folder=folder)
        with p.admin_engine.begin() as c:
            c.execute(text("UPDATE email_messages SET provider_message_id = :p "
                           "WHERE id = CAST(:m AS uuid)"), {"p": pmid, "m": mid})
        return mid

    @staticmethod
    def _mails(p, acc: str) -> dict[str, tuple[str, str]]:
        return {r["id"]: (r["pmid"], r["folder"]) for r in _rows(
            p.admin_engine, "SELECT id::text AS id, provider_message_id AS pmid, "
            f"folder FROM email_messages {_BY_ACCOUNT}", {"a": acc})}

    async def test_a_taken_id_stops_no_other_rekey_and_no_revert(
        self, promoted, app_engine, monkeypatch,  # noqa: F811
    ):
        p = promoted
        acc = _seed_account(p.admin_engine, org=p.org_b, owner="b@tail.test")
        clash, taken, moved, failed = (
            self._mail(p, acc, "m1"), self._mail(p, acc, "taken", "inbox"),
            self._mail(p, acc, "m2"), self._mail(p, acc, "m3"))
        async with self._org_b(p, app_engine, monkeypatch) as box:
            box.rotate_in = "bulk_apply"
            box.tries = [({"m1": "taken", "m2": "n2"}, ["m3"])]
            monkeypatch.setattr(senders_mod, "_RECONCILE_ATTEMPTS", 1)
            await senders_mod._bulk_reconcile_provider(
                acc, ["m1", "m2", "m3"], "archive")
        assert self._mails(p, acc) == {
            clash: ("m1", "archive"), taken: ("taken", "inbox"),
            moved: ("n2", "archive"), failed: ("m3", "inbox")}
        assert box.state["most"] == 1
        # The rotated token landed too, in org B.
        [row] = _rows(p.admin_engine, _ACCOUNT_SQL, {"a": acc})
        assert row["creds"] == "enc:" + json.dumps({"v": 2})
        rekeyed = ("SELECT count(*) FROM email_messages "
                   f"{_BY_ACCOUNT} AND provider_message_id = 'n2'")
        assert _count_as(p.app_url, p.org_b, rekeyed, {"a": acc}) == 1
        assert _count_as(p.app_url, p.org_a, rekeyed, {"a": acc}) == 0

    async def test_no_row_is_locked_during_the_back_off(
        self, promoted, app_engine, monkeypatch,  # noqa: F811
    ):
        """Before PR 2 a re-keyed row stayed locked across the sleeps, so the
        member could not touch that mail."""
        p = promoted
        acc = _seed_account(p.admin_engine, org=p.org_b, owner="b@tail.test")
        mid = self._mail(p, acc, "m1")
        self._mail(p, acc, "m2")
        touched: list[int] = []

        async def _sleep(_secs: float) -> None:
            with p.admin_engine.begin() as c:
                c.execute(text("SET LOCAL lock_timeout = '500ms'"))
                touched.append(c.execute(text(
                    "UPDATE email_messages SET is_read = true WHERE "
                    "id = CAST(:m AS uuid) AND provider_message_id = 'n1'"),
                    {"m": mid}).rowcount)

        async with self._org_b(p, app_engine, monkeypatch) as box:
            box.tries = [({"m1": "n1"}, ["m2"]), ({}, [])]
            monkeypatch.setattr(senders_mod.asyncio, "sleep", _sleep)
            await senders_mod._bulk_reconcile_provider(
                acc, ["m1", "m2"], "archive")
            monkeypatch.undo()
        assert touched == [1]

    async def test_two_subscription_runs_leave_one_subscription(
        self, promoted, app_engine, monkeypatch,  # noqa: F811
    ):
        p = promoted
        acc = _seed_account(p.admin_engine, org=p.org_b, owner="b@tail.test")
        async with self._org_b(p, app_engine, monkeypatch) as box:
            box.on["create"] = _meeting()
            await asyncio.wait_for(asyncio.gather(
                sync_mod._ensure_subscription(acc),
                sync_mod._ensure_subscription(acc)), 60)
        assert sorted(box.created) == ["sub-new-1", "sub-new-2"]
        [row] = _rows(p.admin_engine, _ACCOUNT_SQL, {"a": acc})
        assert {row["sid"], *box.deleted} == set(box.created)
        assert len(box.deleted) == 1
        stored = ("SELECT count(*) FROM email_accounts WHERE id = CAST(:a AS uuid) "
                  "AND webhook_subscription_id IS NOT NULL")
        assert _count_as(p.app_url, p.org_b, stored, {"a": acc}) == 1
        assert _count_as(p.app_url, p.org_a, stored, {"a": acc}) == 0

    async def test_a_purged_mailbox_gets_its_new_subscription_deleted(
        self, promoted, app_engine, monkeypatch,  # noqa: F811
    ):
        p = promoted
        acc = _seed_account(p.admin_engine, org=p.org_b, owner="b@tail.test")

        async def _purge() -> None:
            with p.admin_engine.begin() as c:
                c.execute(text("DELETE FROM email_accounts "
                               "WHERE id = CAST(:a AS uuid)"), {"a": acc})

        async with self._org_b(p, app_engine, monkeypatch) as box:
            box.on["create"] = _purge
            await sync_mod._ensure_subscription(acc)
        assert box.deleted == ["sub-new-1"]
        assert _rows(p.admin_engine, _ACCOUNT_SQL, {"a": acc}) == []

    async def test_a_renewal_replaces_the_expiry_in_b(
        self, promoted, app_engine, monkeypatch,  # noqa: F811
    ):
        """The guard compares a stored id too, not only NULL."""
        p = promoted
        acc = _seed_account(p.admin_engine, org=p.org_b, owner="b@tail.test")
        with p.admin_engine.begin() as c:
            c.execute(text(
                "UPDATE email_accounts SET webhook_subscription_id = 'sub-old', "
                "webhook_expires_at = now() WHERE id = CAST(:a AS uuid)"), {"a": acc})
        async with self._org_b(p, app_engine, monkeypatch) as box:
            await sync_mod._ensure_subscription(acc)
        assert box.names() == ["authenticate", "renew"] and box.deleted == []
        assert _scalar(p.admin_engine, "SELECT webhook_expires_at FROM "
                       "email_accounts WHERE id = CAST(:a AS uuid)", {"a": acc}
                       ) == datetime(2027, 1, 4, tzinfo=UTC)
