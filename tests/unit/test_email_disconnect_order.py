"""EM-T4f — a disconnect stops the sync first, then deletes, then drops Graph.

Spec: ``project-docs/specs/email_app_master_plan.md`` §10.4.6, EM-T4f.

Production, 2026-10-02. A member clicked Disconnect during the first sync of
an Outlook mailbox. The member waited about 2 minutes, and Microsoft kept
posting for the deleted mailbox. Two syncs of one mailbox ran at once, and the
old route waited for the loop task inside the block of its ``DELETE``. Part 1
(this file) bounds the wait of the ``DELETE``, starts the loop again when the
delete fails, and reads the Graph status. Part 2 (one sync for each mailbox)
has its fence in ``test_email_sync_one_at_a_time.py``.

R7 fence named here: ``email-disconnect-order``.

**Hermetic.** A watched ``_tenant_session`` counts the open blocks, and every
fake records that count when it runs.

* a. ``remove_account_sync`` runs with no block open, after the ownership read
  and before the ``DELETE``. A companion test proves the order check can fail.
* b. A member who does not own the mailbox gets 404, and no loop stops.
* c. A Microsoft row with a subscription id gets ``delete_subscription`` with
  that id. A Graph call that raises, or that is slow, still gives 204. The
  REAL ``OutlookProvider`` over ``httpx.MockTransport`` shows that 204 and 404
  log ``subscription_deleted``, and 403 and 500 log the failure with the
  status. No log line holds a token.
* d. A row with no subscription id, or a row of another provider, builds no
  provider and makes no Graph call.
* e. The ``DELETE`` runs under ``SET LOCAL lock_timeout``. A lock timeout
  answers 409, and any failure of the delete block starts the loop again with
  the organization of the row. With the real scheduler, a failed ``DELETE``
  leaves a running loop. A cancel, and a second cancel during the restart,
  still let the restart finish (fix round 2).

**R8.** The real SQL against the phase-4-promoted two-org catalog of
``test_h3_rls_promotion_rehearsal``, as the role ``acb_app_h3rls``
(NOSUPERUSER, NOBYPASSRLS). The Graph call is a fake. One case holds a KEY
SHARE lock on the row from a second connection, and the 409 comes back after
about 5 seconds, not 2 minutes.

Run (real Postgres)::

    bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_email_disconnect_order.py -v -rs
"""
from __future__ import annotations

import asyncio
import json
import time
import uuid
from contextlib import asynccontextmanager
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

import acb_llm.key_store as key_store_mod
import email_ingestion.scheduler as sched
import httpx
from acb_auth.roles import UserContext, UserRole
from acb_common.db import bind_tenant, release_tenant
from email_ingestion.providers.outlook import GRAPH_API_BASE, OutlookProvider
from fastapi import HTTPException
from gateway.routes.email import teardown
from gateway.routes.email.transport import accounts
from sqlalchemy import exc as sa_exc
from sqlalchemy import text

from tests.unit._tenant_ladder import tenant_engine_scope

# ``promoted`` and ``app_engine`` are fixtures, used by name, so the import is
# load-bearing even though it reads as unused.
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

#: A value that must never reach a log line.
TOKEN = "tok-em-t4f-must-not-leak"
OWNER = "owner@em-t4f.test"
OTHER = "other@em-t4f.test"
ROW_ORG = "11111111-2222-3333-4444-555555555555"


# ── hermetic doubles ─────────────────────────────────────────────────────────


class _Ledger:
    """The ordered record of what ran, and how many blocks were open."""

    def __init__(self) -> None:
        self.events: list[tuple[Any, ...]] = []
        self.open = 0
        self.logs: list[tuple[str, str, dict[str, Any]]] = []

    def kinds(self) -> list[str]:
        return [e[0] for e in self.events]

    def first(self, kind: str) -> tuple[Any, ...]:
        for event in self.events:
            if event[0] == kind:
                return event
        raise AssertionError(f"no {kind!r} event ran; saw {self.kinds()}")

    def index(self, kind: str) -> int:
        return self.kinds().index(kind)

    def log_names(self) -> list[str]:
        return [name for _level, name, _kw in self.logs]


class _Result:
    def __init__(self, row: Any, rows: list[Any] | None = None) -> None:
        self._row = row
        self._rows = rows or []

    def fetchone(self) -> Any:
        return self._row

    def fetchall(self) -> list[Any]:
        return self._rows

    def scalar(self) -> Any:
        return self._row


class _DriverError(Exception):
    """Stands in for the adapted asyncpg error, which carries ``sqlstate``."""

    def __init__(self, sqlstate: str) -> None:
        super().__init__(f"sqlstate {sqlstate}")
        self.sqlstate = sqlstate


def _lock_timeout_error() -> sa_exc.OperationalError:
    """The shape SQLAlchemy raises for SQLSTATE 55P03 over asyncpg."""
    return sa_exc.OperationalError(
        "DELETE FROM email_accounts", {}, _DriverError("55P03"))


class _FakeDB:
    """Answers the statements of ``delete_account`` from a dict."""

    def __init__(self, ledger: _Ledger, rows: dict[str, dict[str, Any]],
                 delete_fails: BaseException | None,
                 delete_gate: asyncio.Event | None = None,
                 shared: Any = False) -> None:
        self.ledger = ledger
        self.rows = rows
        self.delete_fails = delete_fails
        # EM-G11f1: the answer of migration 263's shared-grant function, or
        # "raise" for a check that fails.
        self.shared = shared
        # When set, the DELETE waits on this event, so a test can cancel the
        # route while the DELETE runs.
        self.delete_gate = delete_gate

    async def execute(self, stmt: Any, params: dict[str, Any] | None = None):
        sql = " ".join(str(stmt).split())
        p = params or {}
        if sql.startswith("SELECT organization_id, provider, credentials_encrypted"):
            # EM-G11f1b: the ownership read is ``teardown.MAILBOX_PLAN_SQL``.
            self.ledger.events.append(("read", self.ledger.open))
            row = self.rows.get(p["id"])
            owned = row is not None and row["user_id"] == p["uid"]
            return _Result(SimpleNamespace(
                organization_id=row["org"], provider=row["provider"],
                credentials_encrypted=row["creds"], user_id=row["user_id"],
                email_address=row.get("email", "box@em-t4f.test"),
                webhook_subscription_id=row["sub"]) if owned else None)
        if sql.startswith("SELECT n.auto_archive_filter_id"):
            # EM-G11f1: the Gmail filter ids, in the block of the ownership read.
            self.ledger.events.append(("filter_read", self.ledger.open))
            row = self.rows.get(p["id"])
            ids = row.get("filters", []) if row and row["user_id"] == p["uid"] else []
            return _Result(None, [SimpleNamespace(fid=f) for f in ids])
        if sql.startswith("SET LOCAL lock_timeout"):
            self.ledger.events.append(("lock_timeout", self.ledger.open, sql))
            return _Result(None)
        if sql.startswith("DELETE FROM email_accounts"):
            self.ledger.events.append(("delete", self.ledger.open))
            if self.delete_gate is not None:
                await self.delete_gate.wait()
            if self.delete_fails is not None:
                raise self.delete_fails
            row = self.rows.get(p["id"])
            if row is None or row["user_id"] != p["user_id"]:
                return _Result(None)
            del self.rows[p["id"]]
            return _Result(SimpleNamespace(
                is_default=row["is_default"],
                provider=row["provider"],
                credentials_encrypted=row["creds"],
                webhook_subscription_id=row["sub"],
                email_address=row.get("email", "box@em-t4f.test"),
            ))
        if sql.startswith("SELECT public.email_gmail_grant_shared"):
            self.ledger.events.append(("grant_check", self.ledger.open, p))
            if self.shared == "raise":
                raise RuntimeError("function email_gmail_grant_shared does not exist")
            return _Result(self.shared)
        if sql.startswith("UPDATE email_accounts SET is_default = true"):
            self.ledger.events.append(("reelect", self.ledger.open))
            return _Result(None)
        if sql.startswith("INSERT INTO email_mailbox_purges"):
            # EM-G11f2: the purge row, in the block of the DELETE.
            self.ledger.events.append(
                ("purge_row", self.ledger.open, p["owner"], p["aid"]))
            return _Result(None)
        if sql.startswith("UPDATE email_mailbox_purges"):
            # EM-G11f2: the purge task closes its row.
            self.ledger.events.append(("purge_done", self.ledger.open, p["aid"]))
            return _Result(None)
        raise AssertionError(f"unexpected SQL: {sql[:80]}")


def _watched_session(ledger: _Ledger, db: _FakeDB):
    """A ``_tenant_session`` double that counts the open blocks."""

    @asynccontextmanager
    async def _tenant_session(*args: Any):
        # The route takes the ambient tenant. It names no organization.
        assert not args, "delete_account named a tenant: it must use the ambient one"
        ledger.open += 1
        ledger.events.append(("open", ledger.open))
        try:
            yield db
        finally:
            ledger.open -= 1
            ledger.events.append(("close", ledger.open))

    return _tenant_session


class _FakeGraph:
    def __init__(self, ledger: _Ledger, behaviour: str) -> None:
        self.ledger = ledger
        self.behaviour = behaviour

    async def delete_subscription(self, subscription_id: str) -> int:
        self.ledger.events.append(("graph_delete", self.ledger.open, subscription_id))
        if self.behaviour == "raise":
            raise RuntimeError(f"Graph refused, bearer {TOKEN}")
        if self.behaviour == "slow":
            await asyncio.sleep(30)
        return 204


class _RecordingLog:
    def __init__(self, ledger: _Ledger) -> None:
        self.ledger = ledger

    def info(self, event: str, **kw: Any) -> None:
        self.ledger.logs.append(("info", event, kw))

    def warning(self, event: str, **kw: Any) -> None:
        self.ledger.logs.append(("warning", event, kw))


def _row(*, user_id: str = OWNER, provider: str = "microsoft",
         sub: str | None = "sub-em-t4f-1", is_default: bool = True,
         filters: tuple[str, ...] = ()) -> dict[str, Any]:
    return {"user_id": user_id, "provider": provider, "sub": sub,
            "is_default": is_default, "creds": "blob-em-t4f", "org": ROW_ORG,
            "filters": list(filters)}


class _NoKeys:
    """A tenant Redis double with no key. EM-G11f1 deletes the mailbox keys
    after the Graph call, and a hermetic test reaches no real Redis."""

    def __init__(self) -> None:
        self.deleted: list[Any] = []

    async def scan_iter(self, pattern: Any, *, count: int = 200):
        for _ in ():
            yield _

    async def delete(self, *keys: Any) -> int:
        self.deleted.extend(keys)
        return len(keys)


def _stub_teardown_network(monkeypatch, record) -> None:
    """EM-G11f1: no hermetic test reaches Google or Redis. ``record`` gets
    the token of each revoke POST."""

    async def _post(token: str) -> int:
        record(token)
        return 200

    monkeypatch.setattr(teardown, "_post_revoke", _post)
    monkeypatch.setattr(teardown, "_redis", _NoKeys)


@pytest.fixture()
def wired(monkeypatch):
    """Wire the doubles into ``accounts``, and return a setup function.

    With ``fake_scheduler=False`` the scheduler stays real, so a test can see
    the loop bookkeeping of ``remove_account_sync`` and ``refresh_account_sync``.
    """

    def _setup(rows: dict[str, dict[str, Any]], *, graph: Any = "ok",
               stop_raises: bool = False, decrypt_raises: bool = False,
               delete_fails: BaseException | None = None,
               loops: tuple[str, ...] = ("a0000000-0000-4000-8000-000000000001",),
               fake_scheduler: bool = True,
               delete_gate: asyncio.Event | None = None,
               shared: Any = False):
        ledger = _Ledger()
        db = _FakeDB(ledger, rows, delete_fails, delete_gate, shared)
        monkeypatch.setattr(accounts, "_tenant_session", _watched_session(ledger, db))
        monkeypatch.setattr(accounts, "_log", _RecordingLog(ledger))
        # EM-G11f1b: the stop and the Graph call live in ``teardown.py`` now,
        # so its log lines land in the same ledger.
        monkeypatch.setattr(teardown, "_log", _RecordingLog(ledger))

        if fake_scheduler:
            async def _remove(account_id: str) -> None:
                ledger.events.append(("stop", ledger.open, account_id))
                if stop_raises:
                    raise RuntimeError("the scheduler lock is broken")

            async def _refresh(account_id: str, organization_id: str | None = None) -> None:
                ledger.events.append(("restart", ledger.open, account_id, organization_id))

            monkeypatch.setattr(sched, "remove_account_sync", _remove)
            monkeypatch.setattr(sched, "refresh_account_sync", _refresh)
            monkeypatch.setattr(sched, "get_scheduler_status",
                                lambda: {"accounts": list(loops)})

        def _decrypt(blob: str) -> str:
            ledger.events.append(("decrypt", ledger.open, blob))
            if decrypt_raises:
                raise ValueError("bad blob")
            return json.dumps({"access_token": TOKEN, "refresh_token": TOKEN})

        monkeypatch.setattr(
            key_store_mod, "get_key_store", lambda: SimpleNamespace(decrypt=_decrypt))

        provider = graph if not isinstance(graph, str) else _FakeGraph(ledger, graph)

        def _build(name: str, creds: dict[str, Any]) -> Any:
            ledger.events.append(("build", ledger.open, name, creds))
            return provider

        monkeypatch.setattr(teardown, "_instantiate_provider", _build)
        _stub_teardown_network(monkeypatch, lambda token: ledger.events.append(
            ("revoke", ledger.open)))
        return ledger

    return _setup


def _user(email: str = OWNER) -> UserContext:
    # The session org differs from the row org on purpose: a restart must
    # take the org of the row.
    return UserContext(email=email, role=UserRole.EMPLOYEE,
                       organization_id=str(uuid.uuid4()))


def _order_violations(events: list[tuple[Any, ...]]) -> list[str]:
    """What is wrong with the order of a disconnect. Empty means correct."""
    kinds = [e[0] for e in events]
    problems: list[str] = []
    if "stop" not in kinds:
        return ["the sync loop never stopped"]
    stop = kinds.index("stop")
    if events[stop][1] != 0:
        problems.append(f"the loop stopped with {events[stop][1]} block(s) open")
    if "read" not in kinds or kinds.index("read") > stop:
        problems.append("the loop stopped before the ownership read")
    if "delete" in kinds and kinds.index("delete") < stop:
        problems.append("the DELETE ran before the loop stopped")
    return problems


# ── hermetic: a. the order ───────────────────────────────────────────────────


class TestTheLoopStopsFirstWithNoSessionOpen:

    async def test_the_loop_stops_after_the_read_and_before_the_delete(self, wired):
        ledger = wired({"a0000000-0000-4000-8000-000000000001": _row()})
        result = await accounts.delete_account("a0000000-0000-4000-8000-000000000001", user=_user())
        assert result is None
        assert _order_violations(ledger.events) == []
        assert ledger.first("stop") == ("stop", 0, "a0000000-0000-4000-8000-000000000001")
        assert ledger.first("delete")[1] == 1, "the DELETE ran outside a block"
        assert "restart" not in ledger.kinds(), "a good disconnect restarted the loop"

    async def test_the_order_check_fails_on_the_old_shape(self):
        # The shape before EM-T4f: DELETE, then the stop, in ONE block.
        old = [("open", 1), ("delete", 1), ("reelect", 1), ("stop", 1, "a"),
               ("close", 0)]
        problems = _order_violations(old)
        assert any("block(s) open" in p for p in problems)
        assert any("DELETE ran before" in p for p in problems)

    async def test_each_phase_is_its_own_block(self, wired):
        ledger = wired({"a0000000-0000-4000-8000-000000000001": _row()})
        await accounts.delete_account("a0000000-0000-4000-8000-000000000001", user=_user())
        opens = [e for e in ledger.events if e[0] == "open"]
        assert len(opens) == 2, "expected one block to read and one to delete"
        assert all(e[1] == 1 for e in opens), "a block opened inside another"

    async def test_a_failed_stop_still_deletes_and_is_logged(self, wired):
        rows = {"a0000000-0000-4000-8000-000000000001": _row()}
        ledger = wired(rows, stop_raises=True)
        await accounts.delete_account("a0000000-0000-4000-8000-000000000001", user=_user())
        assert "a0000000-0000-4000-8000-000000000001" not in rows
        assert ("warning", "email.disconnect.stop_sync_failed",
                {"account_id": "a0000000-0000-4000-8000-000000000001", "error": "RuntimeError"}) in ledger.logs

    def test_the_route_answers_204(self):
        routes = [r for r in accounts.router.routes
                  if getattr(r, "path", "") == "/email/accounts/{account_id}"
                  and "DELETE" in getattr(r, "methods", set())]
        assert len(routes) == 1
        assert routes[0].status_code == 204


# ── hermetic: b. ownership comes first ───────────────────────────────────────


class TestOwnershipComesBeforeTheStop:

    @pytest.mark.parametrize("rows", [
        {"a0000000-0000-4000-8000-000000000001": _row(user_id=OTHER)},
        {},
    ], ids=["another-members-mailbox", "no-such-mailbox"])
    async def test_a_non_owner_gets_404_and_stops_no_loop(self, wired, rows):
        ledger = wired(rows)
        with pytest.raises(HTTPException) as err:
            await accounts.delete_account("a0000000-0000-4000-8000-000000000001", user=_user(OWNER))
        assert err.value.status_code == 404
        assert "stop" not in ledger.kinds(), "a non-owner stopped a sync loop"
        assert "delete" not in ledger.kinds()
        assert "graph_delete" not in ledger.kinds()
        assert "restart" not in ledger.kinds()
        assert ledger.open == 0


# ── hermetic: c. the Graph subscription ──────────────────────────────────────


def _real_outlook(status: int | None, seen: list[httpx.Request]) -> OutlookProvider:
    """The REAL provider, with a MockTransport client in place of Graph.

    ``status=None`` makes the transport raise ``httpx.ConnectError``.
    """

    def _handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if status is None:
            raise httpx.ConnectError("graph unreachable", request=request)
        return httpx.Response(status)

    provider = OutlookProvider({"access_token": TOKEN, "refresh_token": TOKEN})
    provider._http = httpx.AsyncClient(
        base_url=GRAPH_API_BASE, transport=httpx.MockTransport(_handler))
    return provider


class TestTheGraphSubscriptionIsDeleted:

    async def test_a_microsoft_row_with_a_subscription_gets_the_delete(self, wired):
        ledger = wired({"a0000000-0000-4000-8000-000000000001": _row(sub="sub-abc")})
        await accounts.delete_account("a0000000-0000-4000-8000-000000000001", user=_user())
        assert ledger.first("graph_delete") == ("graph_delete", 0, "sub-abc")
        assert ledger.first("decrypt") == ("decrypt", 0, "blob-em-t4f")
        build = ledger.first("build")
        assert build[1] == 0 and build[2] == "microsoft"
        assert ledger.index("graph_delete") > ledger.index("delete"), (
            "the Graph call must read the subscription id after the loop stopped")
        assert ("info", "email.disconnect.subscription_deleted") in [
            log[:2] for log in ledger.logs]

    @pytest.mark.parametrize("status,level,event", [
        (204, "info", "email.disconnect.subscription_deleted"),
        (404, "info", "email.disconnect.subscription_deleted"),
        (403, "warning", "email.disconnect.subscription_delete_failed"),
        (500, "warning", "email.disconnect.subscription_delete_failed"),
    ])
    async def test_the_real_provider_reports_the_graph_status(
        self, wired, status, level, event,
    ):
        seen: list[httpx.Request] = []
        rows = {"a0000000-0000-4000-8000-000000000001": _row(sub="sub-real")}
        ledger = wired(rows, graph=_real_outlook(status, seen))
        assert await accounts.delete_account("a0000000-0000-4000-8000-000000000001", user=_user()) is None
        assert "a0000000-0000-4000-8000-000000000001" not in rows
        assert [(r.method, r.url.path) for r in seen] == [
            ("DELETE", "/v1.0/subscriptions/sub-real")]
        graph_logs = [log for log in ledger.logs if "subscription" in log[1]]
        assert len(graph_logs) == 1
        assert graph_logs[0][:2] == (level, event)
        assert graph_logs[0][2]["status"] == status
        assert TOKEN not in repr(ledger.logs)

    async def test_a_transport_error_of_the_real_provider_is_logged(self, wired):
        seen: list[httpx.Request] = []
        ledger = wired({"a0000000-0000-4000-8000-000000000001": _row()}, graph=_real_outlook(None, seen))
        assert await accounts.delete_account("a0000000-0000-4000-8000-000000000001", user=_user()) is None
        [failed] = [log for log in ledger.logs if "subscription" in log[1]]
        assert failed[:2] == ("warning", "email.disconnect.subscription_delete_failed")
        assert failed[2]["error"] == "ConnectError"
        assert failed[2]["status"] is None

    @pytest.mark.parametrize("status", [204, 404, 403, 500])
    async def test_delete_subscription_returns_the_graph_status(self, status):
        seen: list[httpx.Request] = []
        provider = _real_outlook(status, seen)
        assert await provider.delete_subscription("sub-x") == status
        assert [(r.method, r.url.path) for r in seen] == [
            ("DELETE", "/v1.0/subscriptions/sub-x")]

    async def test_delete_subscription_raises_on_a_transport_error(self):
        provider = _real_outlook(None, [])
        with pytest.raises(httpx.ConnectError):
            await provider.delete_subscription("sub-x")

    @pytest.mark.parametrize("graph,decrypt_raises,error", [
        ("raise", False, "RuntimeError"),
        ("slow", False, "TimeoutError"),
        ("ok", True, "ValueError"),
    ], ids=["graph-raises", "graph-is-slow", "decrypt-fails"])
    async def test_a_failed_graph_call_still_gives_204(
        self, wired, monkeypatch, graph, decrypt_raises, error,
    ):
        monkeypatch.setattr(teardown, "SUBSCRIPTION_DELETE_TIMEOUT_S", 0.05)
        rows = {"a0000000-0000-4000-8000-000000000001": _row()}
        ledger = wired(rows, graph=graph, decrypt_raises=decrypt_raises)
        started = time.monotonic()
        result = await accounts.delete_account("a0000000-0000-4000-8000-000000000001", user=_user())
        assert result is None
        assert time.monotonic() - started < 5, "the bound did not hold"
        assert "a0000000-0000-4000-8000-000000000001" not in rows, "the mailbox was not deleted"
        warnings = [log for log in ledger.logs if log[0] == "warning"]
        assert [w[1] for w in warnings] == [
            "email.disconnect.subscription_delete_failed"]
        assert warnings[0][2]["error"] == error
        assert warnings[0][2]["account_id"] == "a0000000-0000-4000-8000-000000000001"

    async def test_no_log_line_holds_a_token(self, wired):
        ledger = wired({"a0000000-0000-4000-8000-000000000001": _row()}, graph="raise")
        await accounts.delete_account("a0000000-0000-4000-8000-000000000001", user=_user())
        assert ledger.logs, "expected a log line"
        assert TOKEN not in repr(ledger.logs)

    def test_the_bound_is_five_seconds(self):
        assert teardown.SUBSCRIPTION_DELETE_TIMEOUT_S == 5.0


# ── hermetic: d. no Graph call without a subscription ────────────────────────


class TestNoGraphCallWithoutASubscription:

    @pytest.mark.parametrize("provider,sub", [
        ("microsoft", None),
        ("microsoft", ""),
        ("gmail", "sub-not-graph"),
        ("imap", None),
    ], ids=["microsoft-no-sub", "microsoft-empty-sub", "gmail", "imap"])
    async def test_no_provider_is_built(self, wired, provider, sub):
        rows = {"a0000000-0000-4000-8000-000000000001": _row(provider=provider, sub=sub)}
        ledger = wired(rows)
        await accounts.delete_account("a0000000-0000-4000-8000-000000000001", user=_user())
        assert "a0000000-0000-4000-8000-000000000001" not in rows
        # EM-G11f1: a Gmail row decrypts its grant for the revoke. It still
        # builds no provider, because it has no filter and no subscription.
        kinds = (("build", "graph_delete") if provider == "gmail"
                 else ("decrypt", "build", "graph_delete"))
        for kind in kinds:
            assert kind not in ledger.kinds(), f"{kind} ran for {provider}"


# ── hermetic: e. the lock bound, the 409 and the restart ─────────────────────


class TestAFailedDeleteStartsTheLoopAgain:

    async def test_the_delete_runs_under_a_lock_timeout(self, wired):
        ledger = wired({"a0000000-0000-4000-8000-000000000001": _row()})
        await accounts.delete_account("a0000000-0000-4000-8000-000000000001", user=_user())
        bound = ledger.first("lock_timeout")
        assert bound[1] == 1, "SET LOCAL ran outside the delete block"
        assert bound[2] == "SET LOCAL lock_timeout = '5s'"
        assert ledger.index("lock_timeout") < ledger.index("delete")
        assert ledger.index("lock_timeout") > ledger.index("stop")

    async def test_a_lock_timeout_answers_409_and_restarts_the_loop(self, wired):
        rows = {"a0000000-0000-4000-8000-000000000001": _row()}
        ledger = wired(rows, delete_fails=_lock_timeout_error())
        with pytest.raises(HTTPException) as err:
            await accounts.delete_account("a0000000-0000-4000-8000-000000000001", user=_user())
        assert err.value.status_code == 409
        assert err.value.detail == accounts.DISCONNECT_BUSY_DETAIL
        assert "a0000000-0000-4000-8000-000000000001" in rows, "a refused disconnect deleted the mailbox"
        assert ledger.first("restart") == ("restart", 0, "a0000000-0000-4000-8000-000000000001", ROW_ORG), (
            "the loop must start again, with the org of the row and no block open")
        assert ledger.index("restart") > ledger.index("delete")
        assert "graph_delete" not in ledger.kinds()
        assert "email.disconnect.busy" in ledger.log_names()

    async def test_any_failed_delete_restarts_the_loop_and_raises(self, wired):
        rows = {"a0000000-0000-4000-8000-000000000001": _row()}
        ledger = wired(rows, delete_fails=RuntimeError("connection reset"))
        with pytest.raises(RuntimeError, match="connection reset"):
            await accounts.delete_account("a0000000-0000-4000-8000-000000000001", user=_user())
        assert "a0000000-0000-4000-8000-000000000001" in rows
        assert ledger.first("restart") == ("restart", 0, "a0000000-0000-4000-8000-000000000001", ROW_ORG)
        assert "graph_delete" not in ledger.kinds()

    async def test_no_restart_when_no_loop_ran_before(self, wired):
        # Sync off, or EMAIL_SYNC_ENABLED off: a failed disconnect must not
        # start a loop that did not run.
        rows = {"a0000000-0000-4000-8000-000000000001": _row()}
        ledger = wired(rows, delete_fails=_lock_timeout_error(), loops=())
        with pytest.raises(HTTPException) as err:
            await accounts.delete_account("a0000000-0000-4000-8000-000000000001", user=_user())
        assert err.value.status_code == 409
        assert "restart" not in ledger.kinds()

    def test_only_sqlstate_55p03_is_a_lock_timeout(self):
        assert accounts._is_lock_timeout(_lock_timeout_error())
        assert not accounts._is_lock_timeout(sa_exc.OperationalError(
            "DELETE", {}, _DriverError("40P01")))
        assert not accounts._is_lock_timeout(RuntimeError("no sqlstate"))

    async def test_with_the_real_scheduler_a_failed_delete_leaves_a_running_loop(
        self, wired, monkeypatch,
    ):
        started: list[tuple[str, int, str]] = []

        async def _sleeper(account_id: str, interval: int, *, organization_id: str):
            started.append((account_id, interval, organization_id))
            await asyncio.sleep(3600)

        async def _interval(account_id: str, organization_id: str) -> int:
            return 300

        monkeypatch.setattr(sched, "_account_sync_loop", _sleeper)
        monkeypatch.setattr(sched, "_get_account_sync_interval", _interval)
        old = asyncio.create_task(asyncio.sleep(3600))
        monkeypatch.setitem(sched._scheduler_tasks, "a0000000-0000-4000-8000-000000000001", old)
        rows = {"a0000000-0000-4000-8000-000000000001": _row()}
        wired(rows, delete_fails=RuntimeError("connection reset"),
              fake_scheduler=False)
        try:
            with pytest.raises(RuntimeError):
                await accounts.delete_account("a0000000-0000-4000-8000-000000000001", user=_user())
            await asyncio.sleep(0)
            assert old.cancelled(), "step 2 did not stop the old loop"
            new = sched._scheduler_tasks.get("a0000000-0000-4000-8000-000000000001")
            assert new is not None and new is not old and not new.done(), (
                "a failed DELETE left the mailbox with no running loop")
            assert started == [("a0000000-0000-4000-8000-000000000001", 300, ROW_ORG)]
        finally:
            await sched.remove_account_sync("a0000000-0000-4000-8000-000000000001")
            if not old.done():
                old.cancel()

    async def test_a_cancel_and_a_second_cancel_still_restart_the_loop(
        self, wired, monkeypatch,
    ):
        """Fix round 2 (F-4). A cancel during the DELETE restarts the loop. A
        cancel scope can cancel each later await again, so the test cancels
        the route a second time while the restart runs. The restart must
        still finish."""
        gate = asyncio.Event()
        rows = {"a0000000-0000-4000-8000-000000000001": _row()}
        ledger = wired(rows, delete_gate=gate)
        restart_began = asyncio.Event()
        restarted: list[str | None] = []

        async def _slow_refresh(account_id: str, organization_id: str | None = None):
            restart_began.set()
            await asyncio.sleep(0.2)
            restarted.append(organization_id)

        monkeypatch.setattr(sched, "refresh_account_sync", _slow_refresh)
        route = asyncio.create_task(accounts.delete_account("a0000000-0000-4000-8000-000000000001", user=_user()))
        while "delete" not in ledger.kinds():
            await asyncio.sleep(0)
        route.cancel()
        await asyncio.wait_for(restart_began.wait(), timeout=5)
        route.cancel()
        with pytest.raises(asyncio.CancelledError):
            await route
        await asyncio.wait_for(
            asyncio.gather(*accounts._RESTARTS), timeout=5)
        assert restarted == [ROW_ORG], (
            "the second cancel stopped the restart, so the mailbox has no loop")
        assert "a0000000-0000-4000-8000-000000000001" in rows, "the cancelled DELETE removed the mailbox"
        assert not accounts._RESTARTS, "a finished restart kept its task"


# ── R8: the real SQL under FORCE RLS ─────────────────────────────────────────


def _assert_non_priv(app_eng) -> None:
    with app_eng.connect() as c:
        role = c.execute(text(
            "SELECT rolsuper, rolbypassrls FROM pg_roles "
            "WHERE rolname = current_user")).first()
    assert role is not None and not role[0] and not role[1], (
        "this suite connects as a SUPERUSER/BYPASSRLS role — RLS is bypassed"
    )


def _seed_account(admin, *, org: str, owner: str, default: bool,
                  sub: str | None, provider: str = "microsoft",
                  email: str | None = None) -> str:
    with admin.begin() as c:
        return str(c.execute(text(
            "INSERT INTO email_accounts (user_id, provider, email_address, "
            "credentials_encrypted, is_default, webhook_subscription_id, "
            "created_at, organization_id) "
            "VALUES (:u, :p, :m, 'blob-r8', :d, :s, "
            "now() - CAST(:age AS interval), CAST(:o AS uuid)) RETURNING id"),
            {"u": owner, "p": provider,
             "m": email or f"box-{uuid.uuid4().hex[:8]}@em-t4f.test",
             "d": default, "s": sub, "age": "1 hour" if default else "1 minute",
             "o": org}).scalar_one())


def _seed_newsletter(admin, *, org: str, account_id: str,
                     filter_id: str | None) -> None:
    """One sender row of a mailbox. ``filter_id`` is the Gmail filter that
    Metorite made for it (``senders.py::_create_block_filter``)."""
    with admin.begin() as c:
        c.execute(text(
            "INSERT INTO email_newsletters (account_id, email, status, "
            "auto_archive_filter_id, organization_id) VALUES (CAST(:a AS uuid), "
            ":e, 'AUTO_ARCHIVED', :f, CAST(:o AS uuid))"),
            {"a": account_id, "e": f"news-{uuid.uuid4().hex[:8]}@sender.test",
             "f": filter_id, "o": org})


def _seed_message(admin, *, org: str, account_id: str) -> None:
    with admin.begin() as c:
        c.execute(text(
            "INSERT INTO email_messages (account_id, provider_message_id, "
            "from_address, to_addresses, subject, organization_id) "
            "VALUES (CAST(:a AS uuid), :pm, CAST(:f AS jsonb), "
            "CAST(:t AS jsonb), 'hello', CAST(:o AS uuid))"),
            {"a": account_id, "pm": f"pm-{uuid.uuid4().hex[:12]}",
             "f": json.dumps({"email": "s@sender.test"}),
             "t": json.dumps([{"email": "to@em-t4f.test"}]), "o": org})


class _TeardownLog:
    """Records the log lines of ``teardown.py``."""

    def __init__(self) -> None:
        self.lines: list[tuple[str, str, dict[str, Any]]] = []

    def info(self, event: str, **kw: Any) -> None:
        self.lines.append(("info", event, kw))

    def warning(self, event: str, **kw: Any) -> None:
        self.lines.append(("warning", event, kw))


def _grant_check_to_app_role(admin) -> None:
    """Migration 263 grants its function to ``acb_app`` only. The rehearsal
    role has a suite-private name, so it gets the same grant here."""
    from tests.unit.test_h3_rls_promotion_rehearsal import _APP_ROLE

    with admin.begin() as c:
        c.execute(text(
            "GRANT EXECUTE ON FUNCTION public.email_gmail_grant_shared(text, uuid) "
            f"TO {_APP_ROLE}"))


def _admin_read(admin, sql: str, **params: Any) -> list[Any]:
    with admin.connect() as c:
        return list(c.execute(text(sql), params).fetchall())


@pytest.fixture()
def r8_doubles(monkeypatch):
    """Fake the loop stop and the Graph call. The SQL stays real."""
    seen: dict[str, list[Any]] = {"stop": [], "graph": []}

    async def _remove(account_id: str) -> None:
        seen["stop"].append(account_id)

    class _Graph:
        async def delete_subscription(self, subscription_id: str) -> int:
            seen["graph"].append(subscription_id)
            return 204

    monkeypatch.setattr(sched, "remove_account_sync", _remove)
    monkeypatch.setattr(key_store_mod, "get_key_store", lambda: SimpleNamespace(
        decrypt=lambda blob: json.dumps({"access_token": TOKEN})))
    monkeypatch.setattr(teardown, "_instantiate_provider",
                        lambda name, creds: _Graph())
    seen["revoke"] = []
    _stub_teardown_network(monkeypatch, seen["revoke"].append)
    return seen


def _lend_create(conn, role: str) -> bool:
    """Grant *role* CREATE on schema public when it lacks it, and say so
    (task 5473). PG16 lets a login that is not a superuser give an object
    only to a role with CREATE on its schema. The caller revokes it in the
    same transaction, so a right the role already had stays."""
    if conn.execute(text("SELECT has_schema_privilege(:r, 'public', 'CREATE')"),
                    {"r": role}).scalar():
        return False
    conn.execute(text(f'GRANT CREATE ON SCHEMA public TO "{role}"'))
    return True


#: The function that the blind-owner case gives away (task 5473).
_GRANT_CHECK_SIG = "public.email_gmail_grant_shared(text, uuid)"


def _give_function(admin_engine, sig: str, owner: str, to: str) -> None:
    """Give the function *sig*, which *owner* owns, to the role *to*.

    Task 5473. A superuser (CI) just runs ALTER FUNCTION. Cloud SQL's
    ``postgres`` is not one. Migration 550 gave it ``acb_definer`` WITH
    INHERIT FALSE, SET TRUE, so it is not the owner of the function, and
    PG16 refuses: "must be owner of function". So the move runs under
    ``SET LOCAL ROLE owner``. PG16 also lets the owner give the function
    only to a role it may SET ROLE to, so *owner* gets ``to`` WITH SET TRUE,
    INHERIT FALSE for this one transaction. The REVOKE in the same
    transaction takes it back, and a failure rolls the GRANT back too. The
    membership options of the login do not change."""
    from tests.unit.r8_roles import member_of, session_is_superuser

    with admin_engine.connect() as c:
        superuser = session_is_superuser(c)
        is_login = c.execute(text("SELECT current_user = :r"), {"r": owner}).scalar()
    if superuser:
        with admin_engine.begin() as c:
            c.execute(text(f'ALTER FUNCTION {sig} OWNER TO "{to}"'))
        return
    if is_login:
        with member_of(admin_engine, to), admin_engine.begin() as c:
            lent = _lend_create(c, to)
            c.execute(text(f'ALTER FUNCTION {sig} OWNER TO "{to}"'))
            if lent:
                c.execute(text(f'REVOKE CREATE ON SCHEMA public FROM "{to}"'))
        return
    with admin_engine.begin() as c:
        lent = _lend_create(c, to)
        held = c.execute(text(
            "SELECT 1 FROM pg_auth_members a JOIN pg_roles r ON r.oid = a.roleid "
            "JOIN pg_roles m ON m.oid = a.member WHERE r.rolname = :to "
            "AND m.rolname = :owner"), {"to": to, "owner": owner}).first()
        if held is None:
            c.execute(text(f'GRANT "{to}" TO "{owner}" WITH INHERIT FALSE, SET TRUE'))
        c.execute(text(f'SET LOCAL ROLE "{owner}"'))
        c.execute(text(f'ALTER FUNCTION {sig} OWNER TO "{to}"'))
        c.execute(text("RESET ROLE"))
        if held is None:
            c.execute(text(f'REVOKE "{to}" FROM "{owner}"'))
        if lent:
            c.execute(text(f'REVOKE CREATE ON SCHEMA public FROM "{to}"'))


@_DB_GATE
class TestTheDisconnectUnderForceRLS:

    async def test_the_delete_cascades_and_moves_the_default(
        self, promoted, app_engine, r8_doubles,  # noqa: F811
    ):
        _assert_non_priv(app_engine)
        p = promoted
        owner = f"member-{uuid.uuid4().hex[:8]}@em-t4f.test"
        gone = _seed_account(p.admin_engine, org=p.org_b, owner=owner,
                             default=True, sub="sub-r8-em-t4f")
        kept = _seed_account(p.admin_engine, org=p.org_b, owner=owner,
                             default=False, sub=None)
        _seed_message(p.admin_engine, org=p.org_b, account_id=gone)
        user = UserContext(email=owner, role=UserRole.EMPLOYEE,
                           organization_id=p.org_b)
        app_dsn = p.app_url.render_as_string(hide_password=False)
        token = bind_tenant(p.org_b)
        try:
            async with tenant_engine_scope(app_dsn):
                assert await accounts.delete_account(gone, user=user) is None
            assert r8_doubles["stop"] == [gone]
            assert r8_doubles["graph"] == ["sub-r8-em-t4f"], (
                "the RETURNING did not carry the subscription id")
            assert _admin_read(p.admin_engine,
                               "SELECT 1 FROM email_accounts WHERE id = CAST(:a AS uuid)",
                               a=gone) == []
            assert _admin_read(p.admin_engine,
                               "SELECT 1 FROM email_messages "
                               "WHERE account_id = CAST(:a AS uuid)", a=gone) == []
            [(is_default,)] = _admin_read(
                p.admin_engine,
                "SELECT is_default FROM email_accounts WHERE id = CAST(:a AS uuid)",
                a=kept)
            assert is_default is True, "the default did not move to the other mailbox"
        finally:
            release_tenant(token)
            with p.admin_engine.begin() as c:
                c.execute(text("DELETE FROM email_accounts WHERE user_id = :u"),
                          {"u": owner})

    async def test_the_filter_ids_are_read_under_force_rls_before_the_delete(
        self, promoted, app_engine, r8_doubles, monkeypatch,  # noqa: F811
    ):
        """EM-G11f1 (§12.3.13.9, gap D2). The ownership read of a Gmail row
        reads its filter ids as the non-privileged role, under FORCE RLS. A
        sender row of the mailbox that carries ANOTHER organization stays out
        of the read. The ids live through the cascade, so each filter goes at
        Gmail after the DELETE commits (review round 1). With no other row of
        the address, migration 263 answers false, and the revoke runs."""
        _assert_non_priv(app_engine)
        p = promoted
        _grant_check_to_app_role(p.admin_engine)
        owner = f"member-{uuid.uuid4().hex[:8]}@em-t4f.test"
        acc = _seed_account(p.admin_engine, org=p.org_b, owner=owner,
                            default=True, sub=None, provider="gmail")
        _seed_newsletter(p.admin_engine, org=p.org_b, account_id=acc,
                         filter_id="flt-r8-one")
        _seed_newsletter(p.admin_engine, org=p.org_b, account_id=acc,
                         filter_id="flt-r8-two")
        _seed_newsletter(p.admin_engine, org=p.org_b, account_id=acc,
                         filter_id=None)
        # A row that names the mailbox but carries org A: RLS must hide it.
        _seed_newsletter(p.admin_engine, org=p.org_a, account_id=acc,
                         filter_id="flt-r8-other-org")
        removed: list[tuple[str, bool]] = []

        class _Gmail:
            async def delete_filter(self, filter_id: str) -> None:
                still_there = _admin_read(
                    p.admin_engine,
                    "SELECT 1 FROM email_accounts WHERE id = CAST(:a AS uuid)",
                    a=acc) != []
                removed.append((filter_id, still_there))

        monkeypatch.setattr(teardown, "_instantiate_provider",
                            lambda name, creds: _Gmail())
        user = UserContext(email=owner, role=UserRole.EMPLOYEE,
                           organization_id=p.org_b)
        app_dsn = p.app_url.render_as_string(hide_password=False)
        token = bind_tenant(p.org_b)
        try:
            async with tenant_engine_scope(app_dsn):
                assert await accounts.delete_account(acc, user=user) is None
            assert sorted(removed) == [("flt-r8-one", False), ("flt-r8-two", False)], (
                "the filters were not read under RLS, or went before the commit")
            assert r8_doubles["revoke"] == [TOKEN], "the Gmail grant was not revoked"
            assert r8_doubles["graph"] == [], "a Gmail row reached Graph"
            assert _admin_read(p.admin_engine,
                               "SELECT 1 FROM email_accounts WHERE id = CAST(:a AS uuid)",
                               a=acc) == []
            assert _admin_read(p.admin_engine,
                               "SELECT 1 FROM email_newsletters "
                               "WHERE account_id = CAST(:a AS uuid)", a=acc) == []
        finally:
            release_tenant(token)
            with p.admin_engine.begin() as c:
                c.execute(text("DELETE FROM email_accounts WHERE user_id = :u"),
                          {"u": owner})

    @pytest.mark.parametrize("sibling_org", ["same", "other"])
    async def test_a_shared_gmail_grant_is_not_revoked(
        self, promoted, app_engine, r8_doubles, sibling_org,  # noqa: F811
    ):
        """Review round 1, P1. Google keeps ONE grant for a Gmail account and
        the app. Member A of org B disconnects ``shared@``, and another row of
        that address lives in the same org (a second member) or in org A.
        The real function, called as the non-privileged role, sees the other
        row through RLS, so the revoke is skipped. The row of A still goes."""
        _assert_non_priv(app_engine)
        p = promoted
        _grant_check_to_app_role(p.admin_engine)
        address = f"Shared-{uuid.uuid4().hex[:8]}@em-g11f1.test"
        owner = f"member-{uuid.uuid4().hex[:8]}@em-t4f.test"
        other = f"member-{uuid.uuid4().hex[:8]}@em-t4f.test"
        acc = _seed_account(p.admin_engine, org=p.org_b, owner=owner,
                            default=True, sub=None, provider="gmail",
                            email=address.lower())
        kept = _seed_account(
            p.admin_engine, org=p.org_b if sibling_org == "same" else p.org_a,
            owner=other, default=True, sub=None, provider="gmail",
            email=address.upper())
        user = UserContext(email=owner, role=UserRole.EMPLOYEE,
                           organization_id=p.org_b)
        app_dsn = p.app_url.render_as_string(hide_password=False)
        token = bind_tenant(p.org_b)
        try:
            async with tenant_engine_scope(app_dsn):
                assert await accounts.delete_account(acc, user=user) is None
            assert r8_doubles["revoke"] == [], (
                "a disconnect revoked a grant that another mailbox uses")
            assert _admin_read(p.admin_engine,
                               "SELECT 1 FROM email_accounts WHERE id = CAST(:a AS uuid)",
                               a=acc) == []
            assert _admin_read(p.admin_engine,
                               "SELECT 1 FROM email_accounts WHERE id = CAST(:a AS uuid)",
                               a=kept) != []
        finally:
            release_tenant(token)
            with p.admin_engine.begin() as c:
                c.execute(text("DELETE FROM email_accounts WHERE user_id IN (:u, :o)"),
                          {"u": owner, "o": other})

    def test_the_shared_grant_function_answers_one_bit_to_the_app_role_only(
        self, promoted, app_engine,  # noqa: F811
    ):
        """Migration 263: a SECURITY DEFINER function with a fixed search_path,
        a boolean result, no grant to PUBLIC, and EXECUTE for the app role.
        Bound to org B, the app role reads no row of org A, and the function
        still answers true for the address of that row. It leaks one bit."""
        _assert_non_priv(app_engine)
        p = promoted
        _grant_check_to_app_role(p.admin_engine)
        from tests.unit.test_h3_rls_promotion_rehearsal import _APP_ROLE

        [(definer, result, config, acl, args)] = _admin_read(
            p.admin_engine,
            "SELECT prosecdef, prorettype::regtype::text, proconfig, proacl::text, "
            "pg_get_function_identity_arguments(oid) FROM pg_proc "
            "WHERE proname = 'email_gmail_grant_shared'")
        assert definer is True
        assert result == "boolean", "the function must return one bit, never a row"
        assert args == "p_email text, p_exclude uuid"
        assert any(c.startswith("search_path=pg_catalog") for c in config or [])
        entries = (acl or "").strip("{}").split(",")
        assert not [e for e in entries if e.startswith("=")], acl
        assert f"{_APP_ROLE}=X/" in acl
        address = f"hidden-{uuid.uuid4().hex[:8]}@em-g11f1.test"
        owner = f"member-{uuid.uuid4().hex[:8]}@em-t4f.test"
        hidden = _seed_account(p.admin_engine, org=p.org_a, owner=owner,
                               default=True, sub=None, provider="gmail",
                               email=address)
        try:
            with app_engine.connect() as c, c.begin():
                c.execute(text("SELECT set_config('app.tenant_id', :o, true)"),
                          {"o": p.org_b})
                assert c.execute(text(
                    "SELECT count(*) FROM email_accounts WHERE id = CAST(:a AS uuid)"),
                    {"a": hidden}).scalar() == 0, "RLS let org B read a row of org A"
                ask = text("SELECT public.email_gmail_grant_shared(:e, CAST(:x AS uuid))")
                assert c.execute(ask, {"e": address.upper(), "x": None}).scalar() is True
                assert c.execute(ask, {"e": address, "x": hidden}).scalar() is False
                assert c.execute(ask, {"e": "", "x": None}).scalar() is None
        finally:
            with p.admin_engine.begin() as c:
                c.execute(text("DELETE FROM email_accounts WHERE user_id = :u"),
                          {"u": owner})

    async def test_a_function_that_cannot_see_through_rls_skips_the_revoke(
        self, promoted, app_engine, r8_doubles, monkeypatch,  # noqa: F811
    ):
        """Owned by a role that cannot bypass RLS, the function answers NULL.
        NULL is "cannot tell", so the revoke is skipped. It fails safe toward
        a mailbox of another member. Review round 2: the test reads the NULL
        straight from the function as the app role, and the route logs
        ``owner_blind`` with no ``grant_check_failed`` line, so an error
        cannot pass for a blind owner."""
        _assert_non_priv(app_engine)
        p = promoted
        _grant_check_to_app_role(p.admin_engine)
        from tests.unit.test_h3_rls_promotion_rehearsal import _APP_ROLE

        [(prior,)] = _admin_read(
            p.admin_engine,
            "SELECT pg_get_userbyid(proowner) FROM pg_proc "
            "WHERE proname = 'email_gmail_grant_shared'")
        owner = f"member-{uuid.uuid4().hex[:8]}@em-t4f.test"
        acc = _seed_account(p.admin_engine, org=p.org_b, owner=owner,
                            default=True, sub=None, provider="gmail")
        user = UserContext(email=owner, role=UserRole.EMPLOYEE,
                           organization_id=p.org_b)
        app_dsn = p.app_url.render_as_string(hide_password=False)
        _give_function(p.admin_engine, _GRANT_CHECK_SIG, prior, _APP_ROLE)
        log = _TeardownLog()
        monkeypatch.setattr(teardown, "_log", log)
        token = bind_tenant(p.org_b)
        try:
            with app_engine.connect() as c, c.begin():
                c.execute(text("SELECT set_config('app.tenant_id', :o, true)"),
                          {"o": p.org_b})
                assert c.execute(text(
                    "SELECT public.email_gmail_grant_shared(:e, NULL)"),
                    {"e": "any@em-g11f1.test"}).scalar() is None, (
                    "a blind owner must answer NULL, not raise and not guess")
            async with tenant_engine_scope(app_dsn):
                assert await accounts.delete_account(acc, user=user) is None
            assert r8_doubles["revoke"] == [], "a check that cannot tell still revoked"
            assert ("warning", "email.revoke_skipped",
                    {"account_id": acc, "provider": "gmail",
                     "reason": "owner_blind"}) in log.lines
            assert "email.disconnect.grant_check_failed" not in [
                name for _lvl, name, _kw in log.lines], (
                "the check raised, so the skip came from an error, not a blind owner")
            assert _admin_read(p.admin_engine,
                               "SELECT 1 FROM email_accounts WHERE id = CAST(:a AS uuid)",
                               a=acc) == []
        finally:
            release_tenant(token)
            from tests.unit.r8_roles import member_of

            # The app role owns the function now. The login takes it back
            # with the privileges of that role (task 5473). It may SET ROLE
            # to *prior* (`acb_definer`: migration 550 gave it SET TRUE).
            with member_of(p.admin_engine, _APP_ROLE), p.admin_engine.begin() as c:
                lent = _lend_create(c, prior)
                c.execute(text(
                    f'ALTER FUNCTION {_GRANT_CHECK_SIG} OWNER TO "{prior}"'))
                if lent:
                    c.execute(text(f'REVOKE CREATE ON SCHEMA public FROM "{prior}"'))
            with p.admin_engine.begin() as c:
                c.execute(text("DELETE FROM email_accounts WHERE user_id = :u"),
                          {"u": owner})

    async def test_another_member_and_another_org_get_404(
        self, promoted, app_engine, r8_doubles,  # noqa: F811
    ):
        _assert_non_priv(app_engine)
        p = promoted
        owner = f"member-{uuid.uuid4().hex[:8]}@em-t4f.test"
        acc = _seed_account(p.admin_engine, org=p.org_b, owner=owner,
                            default=True, sub="sub-r8-keep")
        app_dsn = p.app_url.render_as_string(hide_password=False)
        callers = [
            (p.org_b, UserContext(email=f"x-{owner}", role=UserRole.EMPLOYEE,
                                  organization_id=p.org_b)),
            (p.org_a, UserContext(email=owner, role=UserRole.EMPLOYEE,
                                  organization_id=p.org_a)),
        ]
        try:
            for org, user in callers:
                token = bind_tenant(org)
                try:
                    async with tenant_engine_scope(app_dsn):
                        with pytest.raises(HTTPException) as err:
                            await accounts.delete_account(acc, user=user)
                    assert err.value.status_code == 404
                finally:
                    release_tenant(token)
            assert r8_doubles["stop"] == [], "a non-owner stopped a sync loop"
            assert r8_doubles["graph"] == []
            assert _admin_read(p.admin_engine,
                               "SELECT 1 FROM email_accounts WHERE id = CAST(:a AS uuid)",
                               a=acc) != [], "a non-owner deleted the mailbox"
        finally:
            with p.admin_engine.begin() as c:
                c.execute(text("DELETE FROM email_accounts WHERE user_id = :u"),
                          {"u": owner})

    async def test_a_held_key_share_lock_gives_409_in_seconds_and_the_loop_runs(
        self, promoted, app_engine, monkeypatch,  # noqa: F811
    ):
        """A second connection holds the KEY SHARE lock that an FK check of a
        sync outside the loop holds. The real scheduler stops the loop, the
        DELETE gives up after about 5 seconds, and the loop starts again with
        the organization of the row."""
        _assert_non_priv(app_engine)
        p = promoted
        started: list[tuple[str, int, str]] = []

        async def _sleeper(account_id: str, interval: int, *, organization_id: str):
            started.append((account_id, interval, organization_id))
            await asyncio.sleep(3600)

        monkeypatch.setattr(sched, "_account_sync_loop", _sleeper)
        monkeypatch.setattr(teardown, "_instantiate_provider", lambda *_a: pytest.fail(
            "a refused disconnect reached Graph"))
        owner = f"member-{uuid.uuid4().hex[:8]}@em-t4f.test"
        acc = _seed_account(p.admin_engine, org=p.org_b, owner=owner,
                            default=True, sub="sub-r8-held")
        old = asyncio.create_task(asyncio.sleep(3600))
        monkeypatch.setitem(sched._scheduler_tasks, acc, old)
        user = UserContext(email=owner, role=UserRole.EMPLOYEE,
                           organization_id=p.org_b)
        app_dsn = p.app_url.render_as_string(hide_password=False)
        holder = p.admin_engine.connect()
        held = holder.begin()
        token = bind_tenant(p.org_b)
        try:
            holder.execute(text(
                "SELECT 1 FROM email_accounts WHERE id = CAST(:a AS uuid) "
                "FOR KEY SHARE"), {"a": acc})
            async with tenant_engine_scope(app_dsn):
                try:
                    t0 = time.monotonic()
                    with pytest.raises(HTTPException) as err:
                        # Fix round 2 (F-2): a bound on the call, so a route
                        # with no lock_timeout fails here in 20 seconds and
                        # never hangs the suite.
                        await asyncio.wait_for(
                            accounts.delete_account(acc, user=user), timeout=20)
                    waited = time.monotonic() - t0
                    await asyncio.sleep(0)
                    assert err.value.status_code == 409
                    assert err.value.detail == accounts.DISCONNECT_BUSY_DETAIL
                    assert 3.0 < waited < 15.0, f"the DELETE waited {waited:.1f}s"
                    assert old.cancelled(), "step 2 did not stop the old loop"
                    new = sched._scheduler_tasks.get(acc)
                    assert new is not None and new is not old and not new.done(), (
                        "the refused disconnect left the mailbox with no loop")
                    assert started and started[0][0] == acc
                    assert started[0][2] == str(p.org_b)
                finally:
                    # Free the row before the scope closes its engine, so a
                    # failed case cannot leave a DELETE blocked on it.
                    if held.is_active:
                        held.rollback()
            assert _admin_read(p.admin_engine,
                               "SELECT 1 FROM email_accounts WHERE id = CAST(:a AS uuid)",
                               a=acc) != [], "the refused DELETE removed the row"
        finally:
            if held.is_active:
                held.rollback()
            holder.close()
            release_tenant(token)
            await sched.remove_account_sync(acc)
            if not old.done():
                old.cancel()
            with p.admin_engine.begin() as c:
                c.execute(text("DELETE FROM email_accounts WHERE user_id = :u"),
                          {"u": owner})
