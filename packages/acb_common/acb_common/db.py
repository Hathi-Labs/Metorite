"""The one shared async database seam for a process (BO-10).

The gateway had **twelve** module-level ``create_async_engine`` call sites, one
per app package, each with its own pool that nobody could size, drain or observe
as a whole. Their ceilings summed to ~165 connections from a single process,
against a stock Postgres ``max_connections`` of 100 that Langfuse, LiteLLM and
the ingestion services also draw from — so the old arrangement could not
actually be spent, it could only fail. This module is the single seam they now
all resolve through: **one engine, one pool, per process.**

It lives in ``acb_common`` rather than in the gateway because ``acb_common`` is
the one package every service and every ``acb_*`` library already depends on.
``acb_auth.access`` resolves permissions from Postgres on the request path and
runs *inside* the gateway process; while the seam lived in ``gateway.db`` it
could not reach it, so the gateway had two pools no matter how many route
packages were converted. Putting the seam here is what makes "one pool" true
rather than approximately true.

Two rules worth keeping:

* ``sqlalchemy.ext.asyncio`` is imported **inside** the functions, not at module
  scope. Every caller does it that way and the import graphs depend on it —
  importing this module must not drag SQLAlchemy's async stack into a process
  that never opens a connection. That is also why importing ``acb_common`` does
  not import this module.
* The engine is created on first use and cached for the process. It is never
  disposed here: the pool's lifetime is the process's, and a ``dispose()`` seam
  would be a way to close connections other request handlers are still using.
  A process that genuinely owns a short-lived engine (the ingestion scheduler's
  per-run engines) should keep building its own and disposing it, not reach for
  this one.
"""

from __future__ import annotations

import contextlib
import os
import sys
import weakref
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from contextvars import ContextVar, Token
from dataclasses import dataclass
from typing import Any

from acb_common.settings import get_settings

#: Process-wide, created on first use. Module-level rather than app-state so a
#: background loop or a broker handler with no ``Request`` reaches the same pool.
_ENGINE: Any = None
_SESSION_FACTORY: Any = None


def async_database_url() -> str:
    """The configured database URL, coerced onto the asyncpg driver.

    ``DATABASE_URL`` wins over the setting because LiteLLM's Prisma client needs
    the plain ``postgresql://`` form in the environment, so the two disagree by
    design and the environment is the one deploy sets.
    """
    settings = get_settings()
    db_url = os.environ.get("DATABASE_URL", settings.database_url)
    if "postgresql+psycopg" in db_url:
        db_url = db_url.replace("postgresql+psycopg", "postgresql+asyncpg")
    elif db_url.startswith("postgresql://"):
        db_url = db_url.replace("postgresql://", "postgresql+asyncpg://")
    return _translate_sslmode_for_asyncpg(db_url)


def _translate_sslmode_for_asyncpg(url: str) -> str:
    """Rename a ``sslmode=`` query param to asyncpg's ``ssl=``.

    SQLAlchemy's asyncpg dialect forwards URL query params verbatim as
    ``asyncpg.connect()`` keyword arguments, and asyncpg spells the TLS knob
    ``ssl=`` where libpq spells it ``sslmode=``. Left untranslated, a DSN like
    ``…/db?sslmode=require`` — the exact form managed Postgres providers hand
    out, and one psycopg accepts — makes EVERY async connection raise
    ``TypeError: connect() got an unexpected keyword argument 'sslmode'``
    while ``/health`` (which never touches the DB) stays green. asyncpg
    accepts the libpq mode names as ``ssl`` string values, so the rename is
    lossless. Fence: ``tests/unit/test_dsn.py``.
    """
    if "sslmode=" not in url:
        return url
    scheme, sep, rest = url.partition("://")
    if not sep or "?" not in rest:
        return url
    base, _, query = rest.partition("?")
    parts = [
        ("ssl" + p[len("sslmode"):]) if p.startswith("sslmode=") else p
        for p in query.split("&")
        if p
    ]
    return f"{scheme}://{base}?{'&'.join(parts)}"


#: Ceiling on how long one of OUR sessions may sit `idle in transaction`, in ms.
#:
#: This is a lock-release deadline, not a performance knob. SQLAlchemy's
#: ``AsyncSession`` opens a transaction on first ``execute()`` and holds it until
#: commit/rollback/close, so a handler that reads a row and then awaits a slow
#: network call is `idle in transaction` — holding an ACCESS SHARE lock — for the
#: whole call. That is normal and fine. What is not fine is an await that never
#: returns: on 2026-08-06 a hung LLM call pinned one such transaction for 14h44m,
#: a migration's ``ALTER TABLE`` queued behind its lock, and because Postgres's
#: lock queue is FIFO every later reader of that table queued behind the *waiting*
#: ALTER. Sending mail stopped, and the pool drained behind the blocked readers.
#:
#: ⚠️ MUST stay comfortably above the LLM wall-clock worst case, because the email
#: automation package legitimately awaits completions with a session open.
#: ``acb_llm.client`` bounds one call at 3 attempts x 90s + 6s backoff ≈ 276s. At
#: 600s a genuine retrying completion can never trip this, while a hang is capped
#: at ten minutes instead of unbounded. Raise ``LLM_REQUEST_TIMEOUT_SECS`` and you
#: must raise this too — that coupling is the whole reason both numbers are
#: written down next to their reasoning.
_IDLE_IN_TXN_TIMEOUT_MS = "600000"  # 10 minutes


def engine_connect_args() -> dict[str, Any]:
    """Driver-level connect args every engine from this seam shares.

    Two bounds, both about failing instead of hanging:

    * ``timeout`` — asyncpg's CONNECT-phase ceiling, so a slow or unreachable DB
      fails fast rather than stalling request handlers.
    * ``idle_in_transaction_session_timeout`` — the server-side deadline above.
      Set through asyncpg's ``server_settings`` so it rides the connection's
      startup packet and applies to every session from this pool, with no
      migration and no ``ALTER ROLE``. Scoping it to the app's own connections is
      deliberate: ``pg_dump`` and the migration runner connect as the same role
      and must NOT inherit an app-tuned deadline.
    """
    settings = get_settings()
    args: dict[str, Any] = {
        "timeout": settings.db_connect_timeout,
        "server_settings": {
            "idle_in_transaction_session_timeout": _IDLE_IN_TXN_TIMEOUT_MS,
        },
    }
    # Transaction-mode poolers (PgBouncer / Supabase :6543) break asyncpg's
    # server-side prepared statements; DB_STATEMENT_CACHE_SIZE=0 disables the
    # cache for exactly that topology. None = driver default, no override.
    if settings.db_statement_cache_size is not None:
        args["statement_cache_size"] = settings.db_statement_cache_size
    return args


# ── The background lane (H-390) ─────────────────────────────────────────────
#
# Sync, rule, classify and embed jobs share the ONE pool with member reads. A
# burst of jobs filled it (``QueuePool limit of size 7 overflow 2``) and a
# member read answered 503. The pooler in front has no spare slot for a second
# pool, so the jobs are BOUNDED instead: a task marked as background holds at
# most ``db_background_max`` connections at once, and the rest of the pool stays
# free for members. A task that already holds a slot passes through a nested
# ``tenant_session`` with no second wait, so a job that opens two sessions
# cannot deadlock against its own kind.

_BACKGROUND: ContextVar[bool] = ContextVar("acb_db_background", default=False)
#: The task that holds a background slot, or None. A copied context (a child
#: task started inside a held session) sees the holder and shares its slot:
#: it never waits on the gate, because its parent may be waiting on it, and a
#: child that needed its own slot could hang the job until the timeout. So
#: the cap counts JOBS, not connections; no email job fans out today.
_BACKGROUND_HELD: ContextVar[Any] = ContextVar("acb_db_background_held", default=None)
_GATES: dict[Any, Any] = {}


def mark_background() -> Token[bool]:
    """Mark the current task (and the tasks it starts) as background work.

    Pass the token to :func:`release_background`. A loop calls it once at the
    top. A job wrapper calls it around the job.
    """
    return _BACKGROUND.set(True)


def release_background(token: Token[bool] | None) -> None:
    if token is not None:
        _BACKGROUND.reset(token)


def background_slots() -> int:
    """How many connections background work may hold at once."""
    settings = get_settings()
    total = settings.db_pool_size + settings.db_max_overflow
    return max(1, min(settings.db_background_max, total - 1))


class BackgroundSlotTimeout(TimeoutError):
    """No background slot came free in time (task 5528).

    It is a ``TimeoutError``, so each ``except TimeoutError`` still catches
    it. Its text names the slot count and the wait, so a job that logs
    ``str(exc)`` never logs an empty error."""

    def __init__(self, slots: int, wait_seconds: float) -> None:
        self.slots = slots
        self.wait_seconds = wait_seconds
        super().__init__(
            f"no background database slot came free: all {slots} slots "
            f"held for {wait_seconds:g} s (db_background_max, db_pool_timeout)")


def _background_gate() -> Any:
    import asyncio

    loop = asyncio.get_running_loop()
    gate = _GATES.get(loop)
    if gate is None:
        _GATES.clear()  # a loop that ended (tests) never returns
        gate = _GATES[loop] = asyncio.Semaphore(background_slots())
    return gate


@asynccontextmanager
async def _background_slot() -> AsyncIterator[None]:
    """Hold one background slot for a ``tenant_session``, if the task is background."""
    import asyncio

    if not _BACKGROUND.get():
        yield
        return
    task = asyncio.current_task()
    if _BACKGROUND_HELD.get() is not None:
        # A nested session of the holder, or a child task it started: no
        # second wait, so a job can never deadlock on its own kind.
        yield
        return

    gate = _background_gate()
    # Waiting here costs nothing from the pool. The wait is bounded like the
    # pool's own, so a stuck job fails instead of waiting for ever.
    wait = get_settings().db_pool_timeout * 3
    try:
        await asyncio.wait_for(gate.acquire(), timeout=wait)
    except TimeoutError:
        # Task 5528: ``wait_for`` raises a TimeoutError with no text, and each
        # job then logged an empty error. Name the gate and the wait.
        slots = background_slots()
        from acb_common._log import get_logger

        get_logger("acb_common.db").warning(
            "db.background_slot_timeout", slots=slots, wait_seconds=wait)
        raise BackgroundSlotTimeout(slots, wait) from None
    token = _BACKGROUND_HELD.set(task)
    try:
        yield
    finally:
        # Release the slot FIRST. A reset in a foreign Context raises
        # ValueError, and the slot must not leak when it does.
        gate.release()
        try:
            _BACKGROUND_HELD.reset(token)
        except ValueError:
            pass


# ── Background work of the lowest rank (task 5595) ──────────────────────────
#
# Some background work can wait for hours with no loss: the mail history run
# is the first. It must never take a connection that a chat or a request
# needs. So before each session it asks :func:`pool_pressure`, with NO
# session open, and waits while the answer is not None. This is not a second
# gate. It reads the ONE background gate above, the ONE pool, and the ONE
# record of a refused connect (``db_busy``).


def pool_pressure() -> str | None:
    """Why work of the lowest rank must not open a session now, or None.

    * ``"refused"``: the pooler refused a connect in the last
      ``db_busy.BUSY_WINDOW_S`` seconds (EMAXCONNSESSION).
    * ``"gate"``: every background slot is held.
    * ``"pool"``: the pool has ``background_slots()`` or more connections
      out. One more would cut into the share that members keep.

    It opens no connection and never raises.
    """
    import asyncio

    from acb_common import db_busy

    if db_busy.recently_busy():
        return "refused"
    try:
        gate = _GATES.get(asyncio.get_running_loop())
    except RuntimeError:
        gate = None
    if gate is not None and gate.locked():
        return "gate"
    pool = getattr(_ENGINE, "pool", None) if _ENGINE is not None else None
    checkedout = getattr(pool, "checkedout", None)
    if callable(checkedout):
        try:
            if int(checkedout()) >= background_slots():
                return "pool"
        except Exception:  # a pool with no count: no answer, never a failure
            return None
    return None


async def wait_for_quiet_pool(max_wait: float, *, poll: float = 0.5) -> str | None:
    """Wait until :func:`pool_pressure` is None, for *max_wait* seconds at most.

    Call it with NO session open. A wait that holds a connection takes the
    very thing it waits for. It returns None when the pool is quiet, else
    the last reason when the wait ran out. The caller then stops its share
    and tries again later. It never raises.
    """
    import asyncio
    import time

    deadline = time.monotonic() + max(0.0, max_wait)
    while True:
        reason = pool_pressure()
        if reason is None:
            return None
        left = deadline - time.monotonic()
        if left <= 0:
            return reason
        await asyncio.sleep(min(poll, left))


def get_engine() -> Any:
    """The shared pooled async engine, created on first use."""
    global _ENGINE
    if _ENGINE is None:
        from sqlalchemy.ext.asyncio import create_async_engine

        settings = get_settings()
        _ENGINE = create_async_engine(
            async_database_url(), echo=False, pool_pre_ping=True,
            pool_size=settings.db_pool_size,
            max_overflow=settings.db_max_overflow,
            # ⚠️ Bounded on purpose. The ceiling above sits deliberately below
            # the pooler's client cap, so waiting for a free connection is an
            # ORDINARY state now. SQLAlchemy's 30s default turns that wait
            # into a page that hangs and then fails — by which time the person
            # has reloaded and taken another slot. See `db_pool_timeout`.
            pool_timeout=settings.db_pool_timeout,
            pool_recycle=1800,
            connect_args=engine_connect_args(),
        )
        _mark_statement_errors(_ENGINE.sync_engine)
    return _ENGINE


def get_session_factory() -> Any:
    """The shared ``async_sessionmaker`` over :func:`get_engine`."""
    global _SESSION_FACTORY
    if _SESSION_FACTORY is None:
        from sqlalchemy.ext.asyncio import async_sessionmaker

        _SESSION_FACTORY = async_sessionmaker(get_engine(), expire_on_commit=False)
    return _SESSION_FACTORY


async def get_db() -> Any:
    """Return a new async session from the shared, pooled engine.

    ⚠️ **Not tenant-bound.** Under D15 (`saas_multitenancy.md` §1) tenant
    isolation is a Postgres RLS policy keyed on the ``app.tenant_id`` setting,
    and this session sets nothing — so once phase-4 policies apply it reads
    **zero rows**, by design (§0.1's fail-closed property). Reach for
    :func:`tenant_session` instead. This entry point stays for the ~200 existing
    call sites, which MT-1c converts; it is not a second sanctioned way in.
    """
    return get_session_factory()()


# ── Tenant binding (MT-1c) ──────────────────────────────────────────────────
#
# `saas_multitenancy.md` §0.1 / §1.3. RLS enforces isolation server-side, but
# only against a session that has told the server which tenant it is acting for.
# This is that seam — and it is the ONE place the binding happens, which is what
# makes the pooled decision defensible across ten connection paths nobody can
# hold in their head (§0.1's inventory was itself wrong twice).

_TENANT: ContextVar[str | None] = ContextVar("acb_tenant", default=None)


#: The least ``statement_timeout`` of one statement, in milliseconds. Postgres
#: runs this timer from Parse to Sync, and asyncpg prepares a statement with no
#: Sync. A limit as short as the prepare can end before Bind. asyncpg then
#: closes the connection, and the member gets a server error (task 6880).
MIN_STATEMENT_MS = 50


def statement_ms(left: float) -> str:
    """The ``statement_timeout`` of one statement when *left* seconds remain:
    that time, and never less than :data:`MIN_STATEMENT_MS`. Use it for each
    limit that comes from a rest of time."""
    return str(max(MIN_STATEMENT_MS, int(left * 1000)))


class TenantUnbound(RuntimeError):
    """No tenant in context and none supplied. **Never defaulted.**

    A session that cannot say which tenant it acts for must not open. The
    alternative — picking "the usual one" — is how a background job writes one
    customer's data into another customer's account.
    """


class TenantTransactionAborted(RuntimeError):
    """The block of a ``tenant_session`` ended with an aborted transaction.

    A caller caught the error of a failed statement and went on. Postgres then
    refuses every later statement (SQLSTATE 25P02), and the commit rolls back.
    So every write of the block is lost. ``tenant_session`` rolls back and
    raises this only when ``TENANT_SESSION_ABORT_MODE`` is ``raise`` (H-249).
    The fix is in the caller: a savepoint around the statement that may fail.
    """


# ── The aborted transaction (H-249) ────────────────────────────────────────
#
# A block that catches the error of a failed statement and goes on leaves the
# transaction aborted. The commit then commits nothing, and Postgres says no
# error. The detection costs no round trip on a clean block: a ``handle_error``
# listener marks the connection when a statement fails, and only a marked
# session sends the ``SELECT 1`` probe at its end. A savepoint that recovered
# also marks, and its probe then succeeds. ``tenant_session`` clears the mark at
# its start, so a pooled connection never carries a mark to its next borrower.

#: The key of the mark in the ``info`` dict of the pooled connection.
_STMT_ERROR = "acb_stmt_error"
#: SQLSTATE ``in_failed_sql_transaction``.
_IN_FAILED_SQL_TRANSACTION = "25P02"
#: The engines that carry the listener, so a second listen never happens.
_MARKED_ENGINES: weakref.WeakSet[Any] = weakref.WeakSet()


def _on_statement_error(ctx: Any) -> None:
    """``handle_error`` listener: mark the connection of the failed statement.

    It never raises. An exception from this listener would replace the error of
    the caller.
    """
    try:
        conn = ctx.connection
        if conn is not None:
            conn.info[_STMT_ERROR] = True
    except Exception:  # an invalidated connection has no info to mark
        pass


def _mark_statement_errors(sync_engine: Any) -> None:
    """Attach :func:`_on_statement_error` to *sync_engine*, one time only."""
    if sync_engine in _MARKED_ENGINES:
        return
    from sqlalchemy import event

    event.listen(sync_engine, "handle_error", _on_statement_error)
    _MARKED_ENGINES.add(sync_engine)


def _caller_site() -> str:
    """The ``file:line`` of the code that holds the ``tenant_session``.

    Only the abort path calls it. It skips this module, ``contextlib`` and any
    wrapper whose name holds ``tenant_session``, so that a helper such as
    ``_tenant_session`` names the code that called it.
    """
    try:
        frame: Any = sys._getframe(1)
        here = __file__
        for _ in range(16):
            if frame is None:
                break
            code = frame.f_code
            if (
                code.co_filename != here
                and not code.co_filename.endswith("contextlib.py")
                and "tenant_session" not in code.co_name
            ):
                return f"{code.co_filename}:{frame.f_lineno}"
            frame = frame.f_back
    except Exception:  # the label is a help, never a failure
        pass
    return "unknown"


def _is_in_failed_transaction(exc: BaseException) -> bool:
    orig = getattr(exc, "orig", None)
    code = getattr(orig, "sqlstate", None) or getattr(orig, "pgcode", None)
    return code == _IN_FAILED_SQL_TRANSACTION


async def _watch(session: Any) -> tuple[Any, Any]:
    """Clear the mark of the connection of a new session. Return what to watch.

    It returns the ``AsyncConnection`` and the root transaction of the session,
    or ``(None, None)`` for a session that is not a real ``AsyncSession``. The
    connection is already bound by ``set_config``, so this costs no round trip.
    """
    from sqlalchemy.ext.asyncio import AsyncSession

    if not isinstance(session, AsyncSession):
        return None, None
    conn: Any = await session.connection()
    _mark_statement_errors(conn.sync_engine)
    conn.sync_connection.info.pop(_STMT_ERROR, None)
    return conn, session.sync_session.get_transaction()


def _marked(session: Any, conn: Any, root: Any) -> bool:
    """True when a statement of this transaction failed.

    A block that ended the first transaction itself (a commit or a rollback in
    the block) is not watched. Its connection can belong to another borrower
    now, and the mark of that borrower is not ours to read or clear.
    """
    if session.sync_session.get_transaction() is not root:
        return False
    try:
        return bool(conn.sync_connection.info.get(_STMT_ERROR))
    except Exception:  # an invalidated connection: the commit reports it
        return False


async def _end_aborted(session: Any, conn: Any, tenant: str) -> None:
    """Probe a marked session. Report when it is aborted.

    The probe goes through the connection and not through the session, so it
    does not flush the pending objects of the session.

    In ``log`` mode this only logs. It does not roll back. The commit that
    follows then runs as it did before H-249. A flush with work raises the
    25P02 error. A commit with no work becomes a rollback in Postgres. The
    session keeps its loaded objects, because ``expire_on_commit`` is off.
    In ``raise`` mode it rolls back and raises.

    Raises:
        TenantTransactionAborted: the transaction is aborted and the mode is
            ``raise``.
    """
    from sqlalchemy.exc import DBAPIError

    try:
        await conn.exec_driver_sql("SELECT 1")
    except DBAPIError as exc:
        if not _is_in_failed_transaction(exc):
            raise
        aborted = exc
    else:
        # A savepoint recovered the failed statement. The commit is safe.
        conn.sync_connection.info.pop(_STMT_ERROR, None)
        return

    from acb_common._log import get_logger
    from acb_common.settings import tenant_session_abort_mode

    # The probe marked the connection again. Clear it before the connection
    # goes back to the pool.
    with contextlib.suppress(Exception):
        conn.sync_connection.info.pop(_STMT_ERROR, None)
    mode = tenant_session_abort_mode()
    caller = _caller_site()
    get_logger("acb_common.db").warning(
        "db.tenant_session_aborted",
        tenant=str(tenant),
        caller=caller,
        mode=mode,
    )
    if mode != "raise":
        # Log mode: change nothing. A rollback here would expire the loaded
        # objects, and the close would then detach them.
        return
    await session.rollback()
    raise TenantTransactionAborted(
        f"the transaction of a tenant_session at {caller} was aborted "
        "by a failed statement that the block caught, so the block wrote "
        "nothing (H-249). Put a savepoint around that statement."
    ) from aborted


# ── The actor of a transaction (LOG-2) ──────────────────────────────────────
#
# ``project_management_app.md`` §3.8a.4. Each ``tenant_session`` tells the
# server who acts, for whom and through what, beside the tenant. A trigger
# reads the four settings. They are transaction-local, as the tenant is.
#
# The rules that a change here must keep:
#
# * The actor comes from the signed-in identity or from a job's own name. It
#   never comes from a header, a body or a query (R5).
# * Nobody known gives an EMPTY actor and the channel ``automation``. The value
#   never guesses a member. An empty CHANNEL means a direct SQL write, so a
#   session of ours never sends one.
# * Fence: ``tests/unit/test_session_actor_r8.py``.

#: The raw ``X-Actor-Via`` stamp of the current act (D-PM-36). It moved here
#: from ``gateway.routes.projects.core``, which re-exports it. The variable
#: keeps its old name.
ACTOR_VIA: ContextVar[str] = ContextVar("projects_actor_via", default="")

#: The channels that a session of ours can send. A direct write sends none.
ACTOR_CHANNELS: frozenset[str] = frozenset({"app", "chat", "agent", "import", "automation"})

#: The longest value of one setting. A longer one is not an address or a name.
_ACTOR_VALUE_MAX = 400


@dataclass(frozen=True, slots=True)
class BoundActor:
    """Who acts in this async context. ``channel`` is ``None`` when the actor
    and the stamp decide it (:func:`current_actor`)."""

    actor: str = ""
    on_behalf_of: str = ""
    channel: str | None = None


_ACTOR: ContextVar[BoundActor | None] = ContextVar("acb_actor", default=None)


@dataclass(frozen=True, slots=True)
class TenantScope:
    """The reset token of :func:`bind_tenant` and :func:`clear_tenant`.

    It holds the tenant token, and the actor and the stamp of the OUTER scope.
    So the release of a nested bind gives the outer actor back (pin 1)."""

    tenant: Token[str | None]
    actor: BoundActor | None
    via: str


def _actor_value(value: object) -> str:
    """*value* as Postgres can store it, or ``""``.

    A NUL, a lone surrogate or a very long text would fail the setup statement,
    and then the request. An unknown actor is honest, and a failed write is not.
    """
    text_ = str(value or "").strip()
    if len(text_) > _ACTOR_VALUE_MAX or "\x00" in text_:
        return ""
    try:
        text_.encode("utf-8")
    except UnicodeEncodeError:
        return ""
    return text_


def _channel_of(bound: BoundActor | None, stamp: str) -> str:
    """The channel of §3.8a.4 item 3. Never empty.

    ``github`` and ``whatsapp`` read as ``automation`` through the ``system:``
    actor that their writers bind. A member with one of those two stamps sent
    it in a header, so it reads as ``app`` as each unknown stamp does.
    """
    if bound is not None and bound.channel in ACTOR_CHANNELS:
        return str(bound.channel)
    actor = bound.actor if bound is not None else ""
    if not actor or actor.startswith("system:"):
        return "automation"
    if actor.startswith("agent:") or stamp.startswith(("mcp:", "dispatch:")):
        return "agent"
    return "chat" if stamp.startswith("chat:") else "app"


def current_actor() -> dict[str, str]:
    """The four values that the next session sends, by their parameter name."""
    bound = _ACTOR.get()
    stamp = _actor_value(ACTOR_VIA.get(""))
    return {
        "actor": _actor_value(bound.actor) if bound is not None else "",
        "on_behalf_of": _actor_value(bound.on_behalf_of) if bound is not None else "",
        "channel": _channel_of(bound, stamp),
        "stamp": stamp,
    }


def bind_actor(actor: str | None, *, on_behalf_of: str | None = None,
               channel: str | None = None, via: str | None = None) -> None:
    """Name who acts for the rest of the current tenant scope.

    It sits beside :func:`bind_tenant`, and :func:`release_tenant` ends it. The
    auth dependency calls it with the signed-in address, and a job with its own
    name. **Never pass a value from a header, a body or a query (R5).** Leave
    *channel* out unless the actor and the stamp cannot say it, as an import.
    *via* sets the stamp too. A job passes ``""``, because its context can hold
    the stamp of a request.

    A writer that binds for a part of a scope uses :func:`acting_as`.
    """
    if channel is not None and channel not in ACTOR_CHANNELS:
        raise ValueError(f"no such channel: {channel!r}")
    _ACTOR.set(BoundActor(str(actor or "").strip(), str(on_behalf_of or "").strip(), channel))
    if via is not None:
        ACTOR_VIA.set(via)


@asynccontextmanager
async def acting_as(actor: str | None, *, channel: str | None = None,
                    via: str = "") -> AsyncIterator[None]:
    """Bind a job's own name for one block, then give the outer actor back.

    A task that ``create_task`` starts copies the context of its caller, so a
    job would inherit the member of a request (pin 5). *via* is the stamp of
    the block. It is empty by default, because the stamp of that request does
    not belong to the job.

    Enter it BEFORE the session: ``async with acting_as(X), tenant_session(o)
    as db``. A session that is already open does not see the change. Use
    :func:`session_actor` there.
    """
    outer, outer_via = _ACTOR.get(), ACTOR_VIA.get("")
    bind_actor(actor, channel=channel, via=via)
    try:
        yield
    finally:
        _ACTOR.set(outer)
        ACTOR_VIA.set(outer_via)


@asynccontextmanager
async def acting_through(channel: str) -> AsyncIterator[None]:
    """Keep the bound actor and the stamp, and set *channel* for one block."""
    outer = _ACTOR.get()
    kept = outer or BoundActor()
    bind_actor(kept.actor, on_behalf_of=kept.on_behalf_of, channel=channel)
    try:
        yield
    finally:
        _ACTOR.set(outer)


_ACTOR_SETTINGS = (
    "set_config('app.actor', :actor, true), "
    "set_config('app.on_behalf_of', :on_behalf_of, true), "
    "set_config('app.channel', :channel, true), "
    "set_config('app.stamp', :stamp, true)"
)


async def set_session_actor(db: Any) -> None:
    """Send the bound actor to a session that is already open.

    It changes the current transaction only. A savepoint that rolls back also
    takes back a change that this made inside it.
    """
    from sqlalchemy import text

    await db.execute(text(f"SELECT {_ACTOR_SETTINGS}"), current_actor())


@asynccontextmanager
async def session_actor(db: Any, actor: str | None, *, channel: str | None = None,
                        via: str = "") -> AsyncIterator[None]:
    """:func:`acting_as` for a block of a session that is already open.

    At the end the session gets the outer actor back, also after an error that
    the caller may catch. Neither statement can fail the caller. When the
    transaction is aborted, the server refuses the statement, and the first
    error stays the one that the caller sees. A cancelled block sends nothing.
    """
    async def send() -> None:
        with contextlib.suppress(Exception):
            await set_session_actor(db)

    try:
        async with acting_as(actor, channel=channel, via=via):
            await send()
            yield
    except Exception:
        await send()
        raise
    await send()


def bind_tenant(organization_id: str) -> TenantScope:
    """Bind *organization_id* for this async context. Returns a reset token.

    Request handlers bind from the authenticated session; jobs bind from their
    own record (MT-1d). **Never from a header, query parameter or body field** —
    `user_management_contract.md` **R11**.

    It keeps the bound actor: a nested bind inside a request is still an act of
    that member.
    """
    scope = _ACTOR.get(), ACTOR_VIA.get("")
    return TenantScope(_TENANT.set(str(organization_id)), *scope)


def clear_tenant() -> TenantScope:
    """Open a fresh, empty tenant scope. Returns a reset token.

    The gateway's request middleware calls this at the top of every HTTP
    request and :func:`release_tenant` after the response, so one request can
    never inherit another's binding — whatever the server's task model does
    with context propagation. Inside the scope, the auth dependency's
    :func:`bind_tenant` is what fills it in. It empties the actor and the
    stamp too, so a refused request keeps no actor.
    """
    outer = _ACTOR.get(), ACTOR_VIA.get("")
    _ACTOR.set(None)
    ACTOR_VIA.set("")
    return TenantScope(_TENANT.set(None), *outer)


def release_tenant(token: TenantScope | None) -> None:
    """Undo :func:`bind_tenant` / :func:`clear_tenant`. Never raises.

    The tenant, the actor and the stamp go back to the values from before the
    bind. A token that is used up or that comes from another context gives no
    tenant and no actor."""
    if token is None:
        return
    try:
        _TENANT.reset(token.tenant)
    except (ValueError, RuntimeError):
        _TENANT.set(None)
        _ACTOR.set(None)
        ACTOR_VIA.set("")
    else:
        _ACTOR.set(token.actor)
        ACTOR_VIA.set(token.via)


def current_tenant() -> str | None:
    """The tenant bound to this context, if any."""
    return _TENANT.get()


@asynccontextmanager
async def tenant_session(organization_id: str | None = None, *,
                         isolation: str | None = None) -> AsyncIterator[Any]:
    """A session bound to a tenant for the life of one transaction.

    ⚠️ **``SET LOCAL``, never ``SET`` — this is the highest-consequence line in
    the whole tenancy migration.** The engine pools connections
    (``pool_size`` + ``max_overflow`` above). A session-scoped ``SET`` survives
    the connection's return to the pool, so the *next* borrower — a different
    request, a different customer — inherits it and reads their data. ``SET
    LOCAL`` is transaction-scoped and resets on commit or rollback.

    ⚠️ **And it needs a real transaction.** ``SET LOCAL`` outside one is a silent
    no-op: Postgres warns, the policy then sees an unset GUC, and every query
    returns nothing. That presents as *"the feature is broken"*, not as
    *"tenancy is broken"*, which is why ``begin()`` is explicit here rather than
    left to SQLAlchemy's autobegin.

    Usage::

        async with tenant_session() as db:          # tenant from context
            rows = await db.execute(text("SELECT ..."))

        async with tenant_session(org_id) as db:    # explicit, e.g. a job
            ...

    The same statement names the actor (:func:`current_actor`, LOG-2). A writer
    that changes the actor inside a session calls :func:`set_session_actor`.

    *isolation* sets the isolation level of this one transaction, and only
    ``REPEATABLE READ`` is legal (STU-MCP S3a: a backup reads one state of the
    data). The caller must run the block again after SQLSTATE 40001.

    ⚠️ **A caught statement error aborts the transaction** (H-249). The block
    goes on, and the commit then writes nothing. At the clean end of the block
    the session finds that and logs ``db.tenant_session_aborted``.
    Put a savepoint (``begin_nested``) around a statement that may fail.

    Raises:
        TenantUnbound: nothing bound and nothing supplied.
        TenantTransactionAborted: the transaction is aborted at the end of the
            block, and ``TENANT_SESSION_ABORT_MODE`` is ``raise``.
    """
    from sqlalchemy import text

    if isolation not in (None, "REPEATABLE READ"):
        raise ValueError("isolation must be REPEATABLE READ, or None")
    tenant = organization_id or _TENANT.get()
    if not tenant:
        raise TenantUnbound(
            "no tenant bound — a caller outside a request or job must pass one "
            "explicitly (saas_multitenancy.md §0.1 / MT-1c)"
        )

    async with _background_slot():
        session = get_session_factory()()
        try:
            await session.begin()
            if isolation is not None:
                # It must come before each query of the transaction. It ends
                # with the transaction, as SET LOCAL does.
                await session.execute(text(f"SET TRANSACTION ISOLATION LEVEL {isolation}"))
            # ``set_config(..., is_local := true)`` IS ``SET LOCAL`` — same
            # transaction-scoped reset on commit/rollback — but it is a function
            # call, so the tenant can be a BOUND parameter. The literal
            # ``SET LOCAL app.tenant_id = :tenant`` form is a Postgres syntax
            # error through the extended protocol (``SET`` takes no bind
            # parameters), which every hermetic test missed because a Python fake
            # does not parse SQL; the first live run found it (2026-08-10, the
            # same lesson as WS-27r's CAST). Interpolating the id into the
            # statement instead would be the injection seam this module exists to
            # avoid handing out.
            # LOG-2: the actor goes in the SAME statement, so a session costs no
            # more round trips. Each value is sent, empty ones too.
            await session.execute(
                text("SELECT set_config('app.tenant_id', :tenant, true), " + _ACTOR_SETTINGS),
                {"tenant": str(tenant), **current_actor()},
            )
            # H-249: watch for an aborted transaction. Only a real session has
            # one. A hermetic test double runs as before.
            conn, root = await _watch(session)
            yield session
            if conn is not None and _marked(session, conn, root):
                await _end_aborted(session, conn, tenant)
            await session.commit()
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()
