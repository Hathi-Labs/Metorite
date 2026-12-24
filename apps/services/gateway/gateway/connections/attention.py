"""The items of a connection that need an admin (WS-STU I8b-1a).

Spec: ``project-docs/specs/ai_studio.md`` §8.2 and §14 I8b-1a. Migration: the
file that adds ``integration_attention`` (449 at build). The routes are
``routes/studio/connections.py``. ``tests/unit/test_studio_connection_ask_r8.py``
runs this SQL on a real Postgres.

**One module names the table.** This is the one module that runs SQL on
``integration_attention``. The member purge names the table in its clause
list (``routes/admin/members.py``), and no other Python does. This module
never names the credential column of the registry, and it reads no row of the
registry. Fence: ``test_studio_connection_ask.py``.

**The kinds.** ``ask`` is the ask of one member for one provider that the
member may not connect (I8b). ``broken`` (I10a-1) is an org connection that a
live org install names, and that no ``connected`` org row meets now.
:func:`on_break` writes it, and only ``connections/store._on_break`` calls it.

**The life of a break (I10a-1).** One row for each org and provider, held by
the partial unique index of ``kind = 'broken'``. :func:`on_break` takes the
lock :data:`_BROKEN_LOCK`, then writes the row only when no ``connected`` org
row of the provider is left (``store.met_providers``) and a live org install
names it (``resolve.named_in_org``). :func:`clear_on_connect` takes the same
lock and deletes the row. So a reconnect and a break of two rows of one
provider cannot leave a row that no break holds.

**The life of an ask.** One row for each org, provider and member, held by the
partial unique index. A second ask within :data:`ASK_DAYS` days keeps the row
and its ``asked_at``. A read ignores an older row, and a new ask makes it live
again. :func:`clear_on_connect` (the hook of ``connections/store.py``),
:func:`withdraw`, the cascade of a package delete and the member purge delete
it. :func:`prune` deletes a row older than :data:`ASK_DAYS` days.

**Tenancy (R5).** Each function except :func:`open_asks`, :func:`open_breaks`
and :func:`break_audience` takes a session that the caller opened with
``tenant_session()``, so RLS binds each statement. Each
statement also names ``organization_id``. A function that takes *org* binds
it, and :func:`prune` binds the tenant of the session. The org and the member
come from the session of the caller, never from request input.

**No free text.** A row holds a provider name, an address, a package id and a
time. An ask holds no note of a member.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

from acb_common import get_logger
from sqlalchemy import text

from gateway.db import tenant_session

__all__ = [
    "ASK_DAYS",
    "KIND_ASK",
    "KIND_BROKEN",
    "MAX_LIVE_ASKS",
    "OPEN_ASKS_LIMIT",
    "OPEN_BREAKS_LIMIT",
    "OpenAsk",
    "OpenBreak",
    "TooManyAsks",
    "ask",
    "asked_by",
    "break_audience",
    "clear_on_connect",
    "on_break",
    "open_asks",
    "open_breaks",
    "prune",
    "prune_hook",
    "register_prune",
    "withdraw",
]

_log = get_logger("connections.attention")

#: The kind of an ask of a member (I8b).
KIND_ASK = "ask"
#: The kind of a broken org connection (I10a-1). A row holds no member and no
#: package.
KIND_BROKEN = "broken"
#: The days that an ask stays live. An older ask reads as not asked, a new
#: ask makes it live again, and the prune deletes it.
ASK_DAYS = 30
#: The most rows that one read of the open asks of an org returns.
OPEN_ASKS_LIMIT = 200
#: The most rows that one read of the open breaks of an org returns
#: (I10a-2b). One row exists for each provider, so the cap is never near.
OPEN_BREAKS_LIMIT = 200
#: The most live asks that one member holds in one org. The 11th new ask is
#: refused, so a member cannot fill the list of the admins.
MAX_LIVE_ASKS = 10

_LIVE = f"asked_at > now() - interval '{ASK_DAYS} days'"
_EXPIRED = f"asked_at <= now() - interval '{ASK_DAYS} days'"
#: The tenant that the session binds. NULL when no tenant is bound, and then a
#: statement matches no row.
_BOUND_ORG = "CAST(NULLIF(current_setting('app.tenant_id', true), '') AS uuid)"

#: The lock of the asks of one member in the bound org, until the transaction
#: ends. It orders two presses of one member, so the count of the cap is exact.
#: It names the bound org, as ``packages_store._CREATE_LOCK_SQL`` does.
_ASK_LOCK = (
    f"SELECT {_BOUND_ORG} IS NOT NULL, pg_advisory_xact_lock(hashtextextended("
    f"'integration_ask:' || CAST({_BOUND_ORG} AS text) || ':' || :member, 0))"
)

#: The lock of the ``broken`` row of one provider in the bound org, until the
#: transaction ends (I10a-1). :func:`on_break` and :func:`clear_on_connect`
#: both take it, so a break and a reconnect of one provider run one after the
#: other. The first column is False when no tenant is bound.
_BROKEN_LOCK = (
    f"SELECT {_BOUND_ORG} IS NOT NULL, pg_advisory_xact_lock(hashtextextended("
    f"'integration_broken:' || CAST({_BOUND_ORG} AS text) || ':' || :provider, 0))"
)

#: The live asks of the member, and whether one of them is for the provider.
_COUNT_SQL = (
    "SELECT count(*) AS n, COALESCE(bool_or(provider = :provider), false) AS has "
    "FROM integration_attention "
    f"WHERE organization_id = CAST(:org AS uuid) AND kind = '{KIND_ASK}' "
    f"AND member_email = :member AND {_LIVE}"
)

#: A second ask of a live row moves the row to the newest draft and keeps
#: ``asked_at``. So the delete of the first draft does not take the ask.
_TOUCH_SQL = (
    "UPDATE integration_attention SET package_id = CAST(:pid AS uuid) "
    f"WHERE organization_id = CAST(:org AS uuid) AND kind = '{KIND_ASK}' "
    f"AND provider = :provider AND member_email = :member AND {_LIVE}"
)

#: One ask. An expired row takes the new time and package, and returns its id.
#: The conflict target names the partial unique index by its columns and its
#: predicate.
_ASK_SQL = (
    "INSERT INTO integration_attention "
    "(organization_id, kind, provider, member_email, package_id) "
    f"VALUES (CAST(:org AS uuid), '{KIND_ASK}', :provider, :member, CAST(:pid AS uuid)) "
    f"ON CONFLICT (organization_id, provider, member_email) WHERE kind = '{KIND_ASK}' "
    "DO UPDATE SET asked_at = now(), package_id = EXCLUDED.package_id "
    f"WHERE integration_attention.{_EXPIRED} "
    "RETURNING id"
)

_WITHDRAW_SQL = (
    "DELETE FROM integration_attention "
    f"WHERE organization_id = CAST(:org AS uuid) AND kind = '{KIND_ASK}' "
    "AND provider = :provider AND member_email = :member"
)

_ASKED_BY_SQL = (
    "SELECT provider FROM integration_attention "
    f"WHERE organization_id = CAST(:org AS uuid) AND kind = '{KIND_ASK}' "
    f"AND member_email = :member AND provider = ANY(CAST(:providers AS text[])) AND {_LIVE}"
)

_OPEN_SQL = (
    "SELECT provider, member_email, package_id::text AS package_id, asked_at "
    "FROM integration_attention "
    f"WHERE organization_id = CAST(:org AS uuid) AND kind = '{KIND_ASK}' AND {_LIVE} "
    "ORDER BY asked_at DESC, provider, member_email LIMIT :limit"
)

#: WS-STU I10a-2b. The open ``broken`` rows of the org, the oldest first. A
#: ``broken`` row has no ``created_at``, so ``asked_at`` is its time.
_OPEN_BREAKS_SQL = (
    "SELECT provider, asked_at FROM integration_attention "
    f"WHERE organization_id = CAST(:org AS uuid) AND kind = '{KIND_BROKEN}' "
    "ORDER BY asked_at, provider LIMIT :limit"
)

#: The clear of a connect: each ask of the provider and its ``broken`` row.
_CLEAR_SQL = (
    "DELETE FROM integration_attention "
    f"WHERE organization_id = CAST(:org AS uuid) AND kind IN ('{KIND_ASK}', '{KIND_BROKEN}') "
    "AND provider = :provider"
)

#: One ``broken`` row. The conflict target names the partial unique index of
#: the kind by its columns and its predicate, so a second break writes nothing.
_BROKEN_SQL = (
    "INSERT INTO integration_attention (organization_id, kind, provider) "
    f"VALUES (CAST(:org AS uuid), '{KIND_BROKEN}', :provider) "
    f"ON CONFLICT (organization_id, provider) WHERE kind = '{KIND_BROKEN}' DO NOTHING "
    "RETURNING id"
)

_PRUNE_SQL = (
    "DELETE FROM integration_attention "
    f"WHERE organization_id = {_BOUND_ORG} AND kind = '{KIND_ASK}' AND {_EXPIRED}"
)


@dataclass(frozen=True)
class OpenAsk:
    """One live ask of a member, for the Needs-you item of the admins (I8b-1b)."""

    provider: str
    member_email: str
    package_id: str
    asked_at: datetime


@dataclass(frozen=True)
class OpenBreak:
    """One open ``broken`` row, for the Needs-you item of I10a-2b. It holds the
    provider and the time of the break, and no member."""

    provider: str
    asked_at: datetime


class TooManyAsks(Exception):
    """The member holds :data:`MAX_LIVE_ASKS` live asks, and the ask is new."""


def _org(org: str) -> str:
    return str(uuid.UUID(str(org)))


def _member(member: str) -> str:
    value = (member or "").strip().lower()
    if not value:
        raise ValueError("an ask names a member")
    return value


async def ask(db: Any, org: str, member: str, provider: str, package_id: str) -> bool:
    """Record the ask of *member* for *provider*, from the draft *package_id*.

    True when the ask is new: no live row existed, so the admins see a new
    item. False when a live ask of the member exists: that row keeps its time
    and moves to the newest draft. An expired row takes the new time and
    package. A new ask past :data:`MAX_LIVE_ASKS` live asks of the member
    raises :class:`TooManyAsks` and writes no row. A lock on the org and the
    member makes the count exact for two presses at once."""
    args = {"org": _org(org), "provider": provider, "member": _member(member),
            "pid": str(uuid.UUID(str(package_id)))}
    bound = (await db.execute(text(_ASK_LOCK), {"member": args["member"]})).first()
    if bound is None or not bound[0]:
        raise ValueError("an ask needs a session bound to a tenant")
    seen = (await db.execute(text(_COUNT_SQL), args)).first()
    if seen is not None and seen.has:
        await db.execute(text(_TOUCH_SQL), args)
        return False
    if seen is not None and seen.n >= MAX_LIVE_ASKS:
        raise TooManyAsks(provider)
    row = (await db.execute(text(_ASK_SQL), args)).first()
    return row is not None


async def withdraw(db: Any, org: str, member: str, provider: str) -> bool:
    """Delete the ask of *member* for *provider*. The row of another member
    stays. True when a row went."""
    result = await db.execute(text(_WITHDRAW_SQL), {
        "org": _org(org), "provider": provider, "member": _member(member)})
    return bool(result.rowcount)


async def asked_by(db: Any, org: str, member: str, providers: Iterable[str]) -> frozenset[str]:
    """The providers of *providers* that *member* asked for, and whose ask is
    live. An empty *providers* sends no statement."""
    wanted = sorted({str(p) for p in providers})
    if not wanted:
        return frozenset()
    rows = (await db.execute(text(_ASKED_BY_SQL), {
        "org": _org(org), "member": _member(member), "providers": wanted})).all()
    return frozenset(str(r[0]) for r in rows)


async def open_asks(org: str, *, limit: int = OPEN_ASKS_LIMIT) -> list[OpenAsk]:
    """The live asks of *org*, the newest first, at most *limit*.

    It opens its own ``tenant_session(org)``, as ``reminders.my_open_cards``
    does, so the needs provider of I8b-1b holds no session of its own. *org*
    is the org of the session of the caller."""
    org = _org(org)
    bound = max(1, min(int(limit), OPEN_ASKS_LIMIT))
    async with tenant_session(org) as db:
        rows = (await db.execute(text(_OPEN_SQL), {"org": org, "limit": bound})).all()
    return [OpenAsk(provider=str(r.provider), member_email=str(r.member_email),
                    package_id=str(r.package_id), asked_at=r.asked_at) for r in rows]


async def open_breaks(org: str, *, limit: int = OPEN_BREAKS_LIMIT) -> list[OpenBreak]:
    """The open ``broken`` rows of *org*, the oldest first, at most *limit*
    (WS-STU I10a-2b).

    It opens its own ``tenant_session(org)``, as :func:`open_asks` does, so
    the needs source ``studio_connections`` holds no session of its own. *org*
    is the org of the session of the caller."""
    org = _org(org)
    bound = max(1, min(int(limit), OPEN_BREAKS_LIMIT))
    async with tenant_session(org) as db:
        rows = (await db.execute(text(_OPEN_BREAKS_SQL), {"org": org, "limit": bound})).all()
    return [OpenBreak(provider=str(r.provider), asked_at=r.asked_at) for r in rows]


async def break_audience(org: str, providers: Iterable[str]) -> frozenset[tuple[str, str]]:
    """The ``(provider, member)`` pairs that get the item of a break of
    *providers* in *org* (WS-STU I10a-2b, decision 2).

    A member is in a pair when the member is the ``connected_by`` of an org
    row of the provider that is not ``connected`` (``store.broken_by``), or
    the owner of a Studio app that a live org install names
    (``resolve.owners_naming``). Each member is in lower case. It opens ONE
    ``tenant_session(org)`` for both reads. An empty *providers* opens no
    session and sends no SQL. *org* is the org of the session of the caller."""
    from gateway.connections import store
    from gateway.package_host import resolve

    wanted = sorted({str(p) for p in providers})
    if not wanted:
        return frozenset()
    org = _org(org)
    async with tenant_session(org) as db:
        by = await store.broken_by(db, org, wanted)
        owners = await resolve.owners_naming(db, wanted)
    return frozenset(by | owners)


async def clear_on_connect(db: Any, org: str, provider: str) -> int:
    """Delete each ask of *provider* in *org*, and its ``broken`` row: an
    admin connected it. The count of the rows that went. Only
    ``connections/store._clear_asks`` calls it, for a ``connected`` org row.
    It takes :data:`_BROKEN_LOCK` first, as :func:`on_break` does."""
    await db.execute(text(_BROKEN_LOCK), {"provider": provider})
    result = await db.execute(text(_CLEAR_SQL), {"org": _org(org), "provider": provider})
    return int(result.rowcount or 0)


async def on_break(db: Any, org: str, provider: str) -> bool:
    """Write the ``broken`` row of *provider* in *org* (I10a-1). True when a
    new row went in.

    Only ``connections/store._on_break`` calls it, after the writer's
    statement left an org row of *provider* not ``connected``. Under
    :data:`_BROKEN_LOCK`, it writes no row when a ``connected`` org row of the
    provider is still there (``store.met_providers``), or when no live org
    install names it (``resolve.named_in_org``). A second break writes
    nothing (``ON CONFLICT ... DO NOTHING``). *db* is a session bound to
    *org*. A session with no bound tenant raises ``ValueError``."""
    from gateway.connections import store
    from gateway.package_host import resolve

    org = _org(org)
    bound = (await db.execute(text(_BROKEN_LOCK), {"provider": provider})).first()
    if bound is None or not bound[0]:
        raise ValueError("a break needs a session bound to a tenant")
    org_met, _member_met = await store.met_providers(db, org, "")
    if provider in org_met:
        return False
    if not await resolve.named_in_org(db, provider):
        return False
    row = (await db.execute(text(_BROKEN_SQL), {"org": org, "provider": provider})).first()
    return row is not None


async def prune(db: Any) -> int:
    """Delete each ask of the bound org older than :data:`ASK_DAYS` days. The
    count of the rows that went. No bound tenant deletes nothing."""
    result = await db.execute(text(_PRUNE_SQL))
    return int(result.rowcount or 0)


async def prune_hook(db: Any, today: date) -> None:
    """The ``worker.prune_hooks`` hook. It never raises: a hook that raises
    fails the whole prune of the org. A savepoint keeps the transaction of the
    prune usable after a failure, and the log names the class only."""
    try:
        async with db.begin_nested():
            deleted = await prune(db)
    except Exception as exc:  # the class only: a DB message can echo a value
        _log.warning("connections.attention.prune_failed", error=type(exc).__name__)
        return
    if deleted:
        _log.info("connections.attention.pruned", deleted=deleted)


def register_prune() -> None:
    """Add :func:`prune_hook` to the prune of the job worker, once."""
    from gateway.jobs import worker

    if prune_hook not in worker.prune_hooks:
        worker.prune_hooks.append(prune_hook)


register_prune()
