"""Transport · accounts — connected-mailbox CRUD (list/create/update/delete).

Also the admin count of connected mailboxes (``GET /email/admin/connections``,
EM-T3d), which returns integers only.
"""

from __future__ import annotations

import asyncio
import imaplib
import json
from collections.abc import Awaitable, Callable
from contextlib import AbstractAsyncContextManager, nullcontext
from typing import Any
from uuid import uuid4

from acb_auth import UserContext, get_current_user, require_permission
from acb_common.brand import branded, product_name
from email_ingestion.auth_failure import is_auth_failure, needs_reconnect
from email_ingestion.import_window import (
    DEFAULT_IMPORT_MONTHS,
    MAX_IMPORT_MONTHS,
    first_connect_columns,
    is_import_months,
    since_for_months,
)
from email_ingestion.storage import at_limit, storage_limit_bytes
from fastapi import Depends, HTTPException, status
from gateway.routes.email.account_ref import resolve_account_filter
from gateway.routes.email.core import (
    MAILBOX_LIMIT_DETAIL,
    MAX_MAILBOXES_PER_MEMBER,
    _account_scope,
    _bound_org,
    _default_label,
    _log,
    _tenant_session,
    enforce_mailbox_limit,
    member_mailbox_count,
    router,
)
from gateway.routes.email.mailbox_access import (
    connector_predicate,
    mailbox_predicate,
    private_predicate,
)
from gateway.routes.email.mailbox_identity import (
    NEXT_SLOT_SQL,
    default_labels,
    display_labels,
    reserved_label,
    valid_slot,
    work_domain,
)
from gateway.routes.email.memory_purge import (
    RECORD_PURGE_SQL,
    TASK_LEASE_S,
    schedule_mailbox_memory_purge,
)
from gateway.routes.email.teardown import (
    MailboxScope,
    finish_teardowns,
    read_teardown_plans,
    stop_sync,
)
from gateway.routes.email.transport.storage import (
    REMOVAL_BUSY_DETAIL,
    REMOVAL_LOCK_WAIT_S,
)
from pydantic import BaseModel, Field, StrictBool, StrictInt
from sqlalchemy import text

#: The bound on the row locks that the DELETE of a disconnect waits for
#: (EM-T4f). A sync outside the loop holds a KEY SHARE lock on the account row
#: until its phase commits. Without a bound, the DELETE waits for the whole
#: statement timeout (2 minutes in production). ``SET LOCAL`` ends with the
#: block, as the tenant binding does.
DISCONNECT_LOCK_TIMEOUT_SQL = "SET LOCAL lock_timeout = '5s'"

#: SQLSTATE ``lock_not_available``: a statement waited longer than its
#: ``lock_timeout``.
_LOCK_NOT_AVAILABLE = "55P03"

#: The 409 detail of a disconnect that a sync holds back. A member reads it.
DISCONNECT_BUSY_DETAIL = (
    "A sync is still writing mail for this mailbox. Try again in a moment."
)


class EmailAccountModel(BaseModel):
    id: str
    provider: str  # 'gmail' | 'microsoft' | 'imap'
    email_address: str
    label: str = ""
    avatar_color: str = "#6366f1"
    sync_enabled: bool = True
    sync_status: str = "idle"
    sync_error: str | None = None
    last_synced_at: str | None = None
    unread_count: int = 0
    is_default: bool = False
    #: False until the first deep sync of the mailbox completes. The connect
    #: UI shows first-sync progress from it (EM-T3a item 5).
    initial_sync_done: bool = False
    #: The import floor that the member chose at the first connect, as ISO
    #: text. ``None`` for a mailbox that connected before EM-T6a.
    import_since: str | None = None
    #: True when the member closed the guided setup (EM-T6a item 11).
    onboarding_done: bool = False
    #: The progress of the first import (EM-T6b item 11). The phase is
    #: ``counting``, ``importing``, ``done`` or ``limit`` (EM-T6c), and
    #: ``None`` before the first import or for a mailbox from before EM-T6.
    #: ``import_reached_at`` is the oldest mail written so far, as ISO text.
    #: ``import_estimate`` is ``None`` when the provider gives no count.
    import_phase: str | None = None
    import_count: int | None = None
    import_estimate: int | None = None
    import_reached_at: str | None = None
    #: The slot of the categorical ramp of the mailbox chip, 1 to 12. ``None``
    #: for a row that old code wrote, and the UI hashes the id (EM-T8b).
    color_slot: int | None = None
    #: The label to show, by the rules of §11.4: the label the member chose,
    #: else one made from the address. Unique among the mailboxes of the
    #: member unless the member chose two equal labels (EM-T8b, D-EM-21).
    display_label: str = ""
    #: The label the mailbox shows when the member clears its name. The
    #: rename dialog draws it for a blank name (EM-T8b).
    default_label: str = ""
    #: The domain of the address when it is an organization domain, else
    #: ``None``. The From row warns from it (EM-T8c, §11.4).
    work_domain: str | None = None
    #: True when the last sync failed on the sign-in of the provider, so the
    #: mailbox cannot send until the member reconnects it. Any other sync
    #: error leaves it False: a send does not read the sync status (EM-T8c).
    needs_reconnect: bool = False
    #: The most mailboxes one member connects (Q-MB-1). The chat reads it here,
    #: so the number has one copy: ``core.MAX_MAILBOXES_PER_MEMBER``.
    mailbox_limit: int = MAX_MAILBOXES_PER_MEMBER
    #: When the member connected the mailbox, as ISO text with six digits of
    #: microseconds, so two values sort as text in the order of time. A
    #: disconnect makes the oldest mailbox that is left the default
    #: (``ORDER BY created_at, id`` in ``delete_account``). The UI names that
    #: mailbox before the removal (EM-T8f-1 item 3). ``None`` for a NULL.
    created_at: str | None = None
    #: False when the member keeps the mailbox separate (EM-T8g-1, D-EM-28).
    #: A read of more than one mailbox then leaves it out. Migration 229 gives
    #: each row true, so the model default is true too.
    in_all_inboxes: bool = True
    #: The storage meter of the mailbox in bytes, and its limit (EM-T6c item
    #: 14). ``stored_bytes`` is ``None`` before the first meter run.
    stored_bytes: int | None = None
    storage_limit_bytes: int = Field(default_factory=storage_limit_bytes)
    #: EM-S11 (D-EM-73): ``{phase, processed, total}`` while a run of the rules
    #: that applies is in flight, and only on the list read. Absent otherwise.
    rules_job: dict[str, Any] | None = Field(
        default=None, exclude_if=lambda v: v is None)
    #: EM-S11b: the same shape while a sweep of the Email Cleaner runs. It is
    #: its own field, so an open page of EM-S11 reads no sweep as a rules run.
    sweep_job: dict[str, Any] | None = Field(
        default=None, exclude_if=lambda v: v is None)


#: The longest label a member can give a mailbox (EM-T8b).
MAX_LABEL_LEN = 40

#: The account columns that every account read returns, after the base ones.
_PROGRESS_COLUMNS = (
    "import_phase, import_count, import_estimate, import_reached_at, "
    "stored_bytes")


def _progress(row: Any) -> dict[str, Any]:
    """The import progress and the meter of an account row."""
    return {
        "import_phase": row.import_phase,
        "import_count": row.import_count,
        "import_estimate": row.import_estimate,
        "import_reached_at": _iso(row.import_reached_at),
        "stored_bytes": row.stored_bytes,
    }


class AccountUpdateModel(BaseModel):
    #: A blank label goes back to the default label (EM-T8b).
    label: str | None = None
    sync_enabled: bool | None = None
    #: True closes the guided setup, and false opens it again (EM-T6a).
    onboarding_done: bool | None = None
    #: The slot of the mailbox chip, 1 to 12 (EM-T8b). Strict, so JSON
    #: ``true`` or ``"3"`` answers 422 instead of turning into a slot.
    color_slot: StrictInt | None = None
    #: False keeps the mailbox separate, and true puts it back in All inboxes
    #: (EM-T8g-1, D-EM-28). Strict, so ``"yes"``, ``"false"`` or ``0`` answers
    #: 422 instead of turning into a choice the member did not make.
    in_all_inboxes: StrictBool | None = None
    #: Task 5225: 1 to 6. Import the mail of an IMAP mailbox back that many
    #: months. It goes alone. Strict, as ``color_slot`` is.
    import_months: StrictInt | None = None


#: The refusals of ``import_months`` on a connected mailbox (task 5225).
IMPORT_RANGE_DETAIL = "import_months is a whole number of months from 1 to 6."
IMPORT_RANGE_ALONE_DETAIL = "An import range changes nothing else. Send it alone."
IMPORT_RANGE_PROVIDER_DETAIL = (
    "Only an IMAP mailbox can change its import range here."
)
IMPORT_RANGE_FULL_DETAIL = (
    "This mailbox is at its storage limit. Remove older mail first."
)


def _iso(value: Any) -> str | None:
    return value.isoformat() if value else None


def _iso_us(value: Any) -> str | None:
    """ISO text that always holds microseconds (EM-T8f-1).

    ``isoformat()`` drops the fraction when it is zero, so two values would
    not compare as text. The fixed form keeps the order of time.
    """
    return value.isoformat(timespec="microseconds") if value else None


#: The providers that connect through the OAuth flow only (WS-17 EM-G7 review
#: round 1). ``POST /email/accounts`` refuses each one with 403. Fence:
#: ``tests/unit/test_email_gmail_connect.py``.
_OAUTH_ONLY_PROVIDERS: frozenset[str] = frozenset({"gmail", "microsoft"})
_OAUTH_ONLY_DETAIL = (
    "Gmail and Microsoft 365 mailboxes connect through the sign-in flow only. "
    "This route adds an IMAP mailbox."
)


class CreateAccountRequest(BaseModel):
    """Manual account creation (IMAP/SMTP). Gmail and Microsoft are refused."""
    provider: str  # 'imap' only. 'gmail' and 'microsoft' answer 403.
    email_address: str
    label: str = ""
    credentials: dict[str, Any]  # Provider-specific credential dict
    #: The import range, 0 to 6 months, and 1 when absent (D-EM-11, task
    #: 5225). Strict, so ``true`` or ``"3"`` answers 422.
    import_months: StrictInt | None = None


class OrgConnectionCounts(BaseModel):
    """How many members of the organization connected a mailbox (EM-T3d).

    D-EM-4: an admin sees this count and never the mail. Every field is an
    ``int`` on purpose. A string field could carry an address, a member or an
    account id out of a read across members, so
    ``tests/unit/test_email_org_connection_counts.py`` fails on one.
    """
    #: Distinct members, by ``lower(user_id)``. A removed member counts until
    #: a purge deletes their mailbox (no join to ``app_user``).
    members: int
    mailboxes: int
    microsoft: int
    gmail: int
    imap: int
    #: Mailboxes in sync status ``error``. The error text never leaves.
    sync_errors: int
    #: Mailboxes whose first deep sync has not finished.
    first_sync_pending: int


#: One SELECT for all seven counts. The organization predicate holds on top of
#: FORCE RLS, so a binding that disagrees with the session reads no row. The
#: owner predicate of every other email route is absent on purpose: this read
#: crosses members, and the admin gate on the route is what permits that.
_ORG_CONNECTION_COUNTS_SQL = """
    SELECT count(DISTINCT lower(user_id))                      AS members,
           count(*)                                            AS mailboxes,
           count(*) FILTER (WHERE provider = 'microsoft')      AS microsoft,
           count(*) FILTER (WHERE provider = 'gmail')          AS gmail,
           count(*) FILTER (WHERE provider = 'imap')           AS imap,
           count(*) FILTER (WHERE sync_status = 'error')       AS sync_errors,
           count(*) FILTER (WHERE NOT initial_sync_done)       AS first_sync_pending
      FROM email_accounts
     WHERE organization_id = CAST(:org AS uuid)
"""


async def _unread_counts(
    db: Any, owner: str, account_id: str | None = None,
) -> dict[str, int]:
    """The unread count of each mailbox of ``owner``, in ONE grouped read.

    EM-T4e (``email_app_master_plan.md`` §10.4.6). Before it, each account
    row cost one ``COUNT``. Both account reads that return ``unread_count``
    call this. ``_account_scope`` holds the owner predicate, so the read
    counts only the mailboxes of ``owner``. ``account_id`` narrows it to one
    of them. A mailbox with no unread mail has no row here, and reads 0.

    EM-T8d (MB-13): the count is the unread mail of the INBOX that the member
    sees, so junk, deleted mail and snoozed mail do not count. The switcher
    shows it for each mailbox, and All inboxes shows the sum.
    """
    params: dict[str, Any] = {"uid": owner}
    scope = _account_scope(account_id, params, level="read")
    rows = (await db.execute(text(
        "SELECT em.account_id, count(*) AS unread FROM email_messages em "
        f"WHERE {scope} AND em.is_read = false "
        "AND LOWER(COALESCE(em.folder, '')) = 'inbox' "
        "AND (em.snoozed_until IS NULL OR em.snoozed_until <= now()) "
        "GROUP BY em.account_id"
    ), params)).fetchall()
    return {str(r.account_id): int(r.unread) for r in rows}


async def _display_labels(db: Any, owner: str) -> tuple[dict[str, str], dict[str, str]]:
    """The display label of each mailbox of ``owner``, in one read.

    A default label depends on the other mailboxes of the member, so a route
    that returns one mailbox still reads them all (EM-T8b, §11.4).

    The read names the bound tenant, as :func:`list_accounts` does (R5,
    H-334c). So a role that bypasses RLS counts no mailbox of another
    organization. Each caller reads inside ``_tenant_session``.
    """
    rows = (await db.execute(text(
        "SELECT id, email_address, label FROM email_accounts "
        "WHERE " + mailbox_predicate(uid="uid", level="read")
        + f" AND organization_id = {_bound_org()}"
    ), {"uid": owner})).fetchall()
    triples = [(str(r.id), r.email_address, r.label) for r in rows]
    return display_labels(triples), default_labels(triples)


@router.get("/accounts", response_model=list[EmailAccountModel])
async def list_accounts(
    user: UserContext = Depends(get_current_user),
):
    """List all connected email accounts for the current user.

    Two reads for any number of accounts: the rows, then one grouped count
    (EM-T4e). The rows read names the bound tenant, so a role that bypasses
    RLS still lists one organization only (R5, H-334b).

    ``rules_job`` comes from the memory of the process (EM-S11), so it adds no
    query.
    """
    from gateway.routes.email.automation.cleanup import sweep_job_of
    from gateway.routes.email.automation.runner import rules_job_of

    owner = user.email or "anonymous"
    async with _tenant_session() as db:
        result = await db.execute(
            text(
                f"""SELECT id, provider, email_address, label, avatar_color,
                          sync_enabled, sync_status, sync_error, last_synced_at,
                          is_default, initial_sync_done, import_since,
                          onboarding_done_at, color_slot, created_at,
                          in_all_inboxes, {_PROGRESS_COLUMNS}
                   FROM email_accounts
                   WHERE {mailbox_predicate(uid="user_id", level="read")}
                     AND organization_id = {_bound_org()}
                   ORDER BY is_default DESC, created_at"""
            ),
            {"user_id": owner},
        )
        rows = result.fetchall()
        unread_by_account = await _unread_counts(db, owner) if rows else {}
        triples = [(str(r.id), r.email_address, r.label) for r in rows]
        labels, defaults = display_labels(triples), default_labels(triples)
        accounts: list[EmailAccountModel] = []
        for row in rows:
            unread = unread_by_account.get(str(row.id), 0)

            accounts.append(EmailAccountModel(
                id=str(row.id),
                provider=row.provider,
                email_address=row.email_address,
                label=row.label or "",
                avatar_color=row.avatar_color or "#6366f1",
                sync_enabled=row.sync_enabled,
                sync_status=row.sync_status or "idle",
                sync_error=row.sync_error,
                last_synced_at=row.last_synced_at.isoformat()
                if row.last_synced_at else None,
                unread_count=unread,
                is_default=bool(row.is_default),
                initial_sync_done=bool(row.initial_sync_done),
                import_since=_iso(row.import_since),
                onboarding_done=row.onboarding_done_at is not None,
                color_slot=row.color_slot,
                display_label=labels.get(str(row.id), row.email_address),
                default_label=defaults.get(str(row.id), row.email_address),
                work_domain=work_domain(row.email_address),
                needs_reconnect=needs_reconnect(row.sync_status, row.sync_error),
                created_at=_iso_us(row.created_at),
                in_all_inboxes=bool(row.in_all_inboxes),
                rules_job=rules_job_of(str(row.id), owner),
                sweep_job=sweep_job_of(str(row.id), owner),
                **_progress(row),
            ))
        return accounts


async def feed_mailboxes(user: UserContext) -> list[dict[str, Any]]:
    """The member's own mailboxes, as the shell's needs feed reads them.

    One read of ``email_accounts``, with the owner predicate of
    :func:`list_accounts` and in its order. It gives the two fields the
    feed uses, ``id`` and ``in_all_inboxes``. ⚠️ It runs no unread count:
    ``list_accounts`` counts the unread mail of every mailbox
    (``_unread_counts``), and the feed threw that count away on each read.

    Not a route. The shell calls it after its own ``feature:email`` check.
    The read names the bound tenant, as :func:`list_accounts` does (R5,
    H-334b).
    """
    owner = user.email or "anonymous"
    async with _tenant_session() as db:
        rows = (await db.execute(
            text(
                f"""SELECT id, in_all_inboxes FROM email_accounts
                   WHERE {mailbox_predicate(uid="user_id", level="read")}
                     AND organization_id = {_bound_org()}
                   ORDER BY is_default DESC, created_at"""
            ),
            {"user_id": owner},
        )).fetchall()
    return [{"id": str(r.id), "in_all_inboxes": bool(r.in_all_inboxes)} for r in rows]


async def dead_mailboxes(user: UserContext) -> list[dict[str, Any]]:
    """The member's PRIVATE mailboxes that need a new sign-in, for the bell
    (OB-16a, ``onboarding.md`` §12.5).

    ``is_auth_failure`` decides, the rule under the banner of the Email page, so
    a 429 or a 503 gives no row. A retry of the loop writes ``syncing`` and keeps
    the error, so the row stays then. A reconnect clears the error. A shared mailbox is never here, because a
    reader of it cannot sign in for it. ``at`` is the last good sync, so a retry
    of the loop does not move the row. The error text stays in this function:
    it can hold a URL of the provider. Not a route. The read names the bound
    tenant, as :func:`list_accounts` does (R5, H-334b).
    """
    owner = user.email or "anonymous"
    async with _tenant_session() as db:
        rows = (await db.execute(
            text(
                f"""SELECT id, email_address, sync_error,
                          COALESCE(last_synced_at, created_at) AS at
                   FROM email_accounts
                   WHERE {private_predicate(uid="user_id")}
                     AND organization_id = {_bound_org()}
                     AND sync_status IN ('error', 'syncing')
                   ORDER BY is_default DESC, created_at"""
            ),
            {"user_id": owner},
        )).fetchall()
    return [{"id": str(r.id), "address": r.email_address, "at": r.at}
            for r in rows if is_auth_failure(r.sync_error)]


@router.get(
    "/admin/connections",
    response_model=OrgConnectionCounts,
    dependencies=[require_permission("admin:members:read")],
)
async def org_connection_counts(
    user: UserContext = Depends(get_current_user),
) -> OrgConnectionCounts:
    """How many members of the caller's organization connected a mailbox.

    Owning spec: ``email_app_master_plan.md`` §10.4.3, EM-T3d. The one email
    route that reads every mailbox row of an organization, so three things
    limit it. ``admin:members:read`` is the gate, the same test that
    ``/auth/me`` reports as ``is_admin``. The router adds ``feature:email``.
    The organization comes from the session only (R11). The SQL names it on
    top of FORCE RLS. The answer is seven integers and nothing else.
    """
    if not user.organization_id:
        raise HTTPException(
            status_code=403,
            detail="Mailbox counts need a signed-in admin of an organization.",
        )
    org = str(user.organization_id)
    async with _tenant_session() as db:
        row = (await db.execute(
            text(_ORG_CONNECTION_COUNTS_SQL), {"org": org})).one()
    return OrgConnectionCounts(
        members=int(row.members),
        mailboxes=int(row.mailboxes),
        microsoft=int(row.microsoft),
        gmail=int(row.gmail),
        imap=int(row.imap),
        sync_errors=int(row.sync_errors),
        first_sync_pending=int(row.first_sync_pending),
    )


#: The wall-clock limit, in seconds, for the whole login test of a new IMAP
#: mailbox (connect, TLS and login together).
_IMAP_LOGIN_TIMEOUT = 10.0
#: Login tests that one member may start in 10 minutes. A wrong guess costs one.
_IMAP_LOGIN_ATTEMPTS = 5
_IMAP_LOGIN_WINDOW_S = 600
#: Login tests in flight in THIS gateway process. Each process has its own
#: 4-worker pool (``LOGIN_POOL``), so a process-local cap matches the pool and
#: needs no shared state. One semaphore makes the check and the take ONE step.
_IMAP_LOGINS_IN_FLIGHT_MAX = 4
_imap_login_slots = asyncio.Semaphore(_IMAP_LOGINS_IN_FLIGHT_MAX)
#: The busy key outlives the worst case of one test: 3 name lookups, a 10 s
#: connect and login, and the queue wait. A late release never frees a newer key.
_IMAP_LOGIN_BUSY_TTL_S = 60


async def _release_if_mine(redis: Any, busy_key: Any, token: str) -> None:
    """Delete the busy key only when it still holds OUR token, so a release
    that comes after the key expired cannot free a newer request's key. The
    tenant client has no script call, so this is a read then a delete. The
    window is a few microseconds and the 60 s TTL makes it rare."""
    held = await redis.get(busy_key)
    if isinstance(held, bytes):
        held = held.decode("utf-8", errors="replace")
    if held == token:
        await redis.delete(busy_key)


async def _guard_imap_login(org: str, member: str) -> Callable[[], Awaitable[None]]:
    """Admit ONE login test for this member, or answer 429. Returns the release.

    Two limits through the tenant-prefixed Redis client (R5): one test in
    flight for each member, and five attempts for each member in 10 minutes.
    A Redis fault refuses the test (fail closed): the test makes a network
    call for a member, so no limit means no call.
    """
    import hashlib
    import secrets

    from acb_common.tenant_redis import get_tenant_redis, key, organization_scope

    token = secrets.token_hex(8)
    who = hashlib.sha256(member.lower().encode("utf-8")).hexdigest()[:24]
    try:
        with organization_scope(org):
            redis = get_tenant_redis()
            busy_key = key("imap-login-busy", who)
            count_key = key("imap-login-attempts", who)
            if not await redis.set(busy_key, token, nx=True, ex=_IMAP_LOGIN_BUSY_TTL_S):
                raise HTTPException(
                    status_code=429,
                    detail="A login test for your mailbox is already running. Wait and try again.")
            attempts = int(await redis.incr(count_key))
            if attempts == 1:
                await redis.expire(count_key, _IMAP_LOGIN_WINDOW_S)
            if attempts > _IMAP_LOGIN_ATTEMPTS:
                await _release_if_mine(redis, busy_key, token)
                raise HTTPException(
                    status_code=429,
                    detail="Too many tries to connect a mailbox. Wait 10 minutes and try again.")
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001 - fail closed, say nothing of the fault
        _log.warning("email.imap_login_guard_unavailable", error=type(exc).__name__)
        raise HTTPException(
            status_code=503,
            detail=branded("Metorite cannot test a mailbox login now. Try again soon.")) from None

    async def _release() -> None:
        try:
            with organization_scope(org):
                await _release_if_mine(get_tenant_redis(), busy_key, token)
        except Exception:  # noqa: BLE001 - the key expires by itself
            pass

    return _release


async def _verify_imap_login(
    credentials: dict[str, Any], *, org: str, member: str,
) -> None:
    """Log in to the IMAP server with the credentials before anything is saved.

    Order: the per-member guard (429), then the address check on the IMAP and
    SMTP hosts (a private address answers 422), then the login. A refused user
    name or password answers 422. A server that Metorite cannot reach answers
    502. The messages are fixed text: they never carry the password, the
    server's own words or the credentials, and the log line holds the host,
    the port and the error class only.
    """
    from acb_common.public_address import PublicAddressRefused, pinned_public_address
    from email_ingestion.providers.imap import LOGIN_POOL, IMAPProvider

    try:  # take a slot at once or answer 429: no check-then-take gap
        await asyncio.wait_for(_imap_login_slots.acquire(), timeout=0.05)
    except TimeoutError:
        raise HTTPException(
            status_code=429,
            detail=branded("Metorite is testing many mailboxes now. Try again in a minute."),
        ) from None
    try:
        release = await _guard_imap_login(org, member)
    except BaseException:
        _imap_login_slots.release()
        raise
    host = str(credentials.get("imap_host", ""))
    port = credentials.get("imap_port", 993)
    try:
        loop = asyncio.get_running_loop()
        for name, p in (("imap", port), ("smtp", credentials.get("smtp_port", 587))):
            h = str(credentials.get(f"{name}_host", ""))
            try:
                await loop.run_in_executor(LOGIN_POOL, pinned_public_address, h, int(p))
            except (PublicAddressRefused, ValueError, TypeError):
                _log.info("email.imap_host_refused", which=name, host=h[:100])
                raise HTTPException(
                    status_code=422,
                    detail=f"{product_name()} cannot connect to {h[:100]}. Use the public address of your mail server.",
                ) from None
        try:
            await IMAPProvider(dict(credentials)).verify_login(_IMAP_LOGIN_TIMEOUT)
        except imaplib.IMAP4.error as exc:
            _log.info("email.imap_login_refused", host=host, port=port,
                      error=type(exc).__name__)
            raise HTTPException(
                status_code=422,
                detail="The mail server refused the user name or password.",
            ) from None
        except (OSError, ValueError) as exc:
            _log.info("email.imap_unreachable", host=host, port=port,
                      error=type(exc).__name__)
            raise HTTPException(
                status_code=502,
                detail=f"{product_name()} could not reach {host}:{port}.",
            ) from None
    finally:
        _imap_login_slots.release()
        await release()


@router.post("/accounts", response_model=EmailAccountModel, status_code=201)
async def create_account(
    req: CreateAccountRequest,
    user: UserContext = Depends(get_current_user),
):
    """Add a new IMAP/SMTP account manually.

    Gmail and Microsoft connect through the OAuth flow only
    (``/oauth/{provider}/authorize``). This route answers 403 for either one,
    before it reads, encrypts or writes anything (WS-17 EM-G7 review round 1).
    A body with tokens would skip each check of the flow: the signed state,
    the member of the session, the scopes of D-EM-31, the refresh token and
    ``EMAIL_GMAIL_CONNECT``. No caller sends either provider here.

    The organization and the member come from the session and from nowhere
    else (``user_management_contract.md`` R11). With either one missing, the
    route refuses with 403, as the OAuth authorize leg does (EM-T2a item 7).

    ``import_months`` is the import range, 0 to 6 months, and 1 when absent
    (D-EM-11, task 5225). The row takes the columns that the OAuth callback
    writes (``import_window.first_connect_columns``).
    """
    if not user.organization_id or not user.email:
        raise HTTPException(
            status_code=403,
            detail="Connecting a mailbox needs a signed-in member of an organization.",
        )
    org = str(user.organization_id)

    if req.provider in _OAUTH_ONLY_PROVIDERS:
        _log.info("email.manual_oauth_account_refused", provider=req.provider)
        raise HTTPException(status_code=403, detail=_OAUTH_ONLY_DETAIL)

    # Validate provider
    if req.provider != "imap":
        raise HTTPException(
            status_code=400,
            detail=f"Unknown provider: {req.provider}. Supported: imap",
        )

    # For IMAP, validate required credential fields
    if req.provider == "imap":
        required = ["imap_host", "imap_port", "imap_username", "imap_password",
                     "smtp_host", "smtp_port"]
        missing = [k for k in required if k not in req.credentials]
        if missing:
            raise HTTPException(
                status_code=400,
                detail=f"Missing IMAP credential fields: {', '.join(missing)}",
            )

    months = (DEFAULT_IMPORT_MONTHS if req.import_months is None
              else req.import_months)
    if not is_import_months(months):
        raise HTTPException(
            status_code=400,
            detail="import_months is a whole number of months from 0 to 6.",
        )
    columns = first_connect_columns(months)

    # ``imap_timeout`` is read by the provider, and a member must not set it.
    creds = {k: v for k, v in req.credentials.items() if k != "imap_timeout"}

    # The cheap checks run BEFORE any network call: the duplicate (409), then
    # the mailbox limit of Q-MB-1 (a plain count, with no lock). The locked
    # check runs again at the insert below, because two tabs can race.
    async with _tenant_session(org) as db:
        if (await db.execute(
            text(
                # The duplicate check of a connect mirrors the unique index
                # of migration 223, which counts each row of user_id, a
                # shared row of the connector too (WS-65 SM-2).
                f"""SELECT id FROM email_accounts
                   WHERE organization_id = CAST(:org AS uuid)
                     AND {connector_predicate(uid="user_id")} AND provider = :provider
                     AND email_address = :email"""
            ),
            {"org": org, "user_id": user.email, "provider": req.provider,
             "email": req.email_address},
        )).fetchone():
            raise HTTPException(
                status_code=409,
                detail=f"Account {req.email_address} already exists",
            )
        if await member_mailbox_count(db, user.email) >= MAX_MAILBOXES_PER_MEMBER:
            raise HTTPException(status_code=409, detail=MAILBOX_LIMIT_DETAIL)

    # Test the login BEFORE anything is encrypted or saved, so a wrong
    # password is an error and not a mailbox that never syncs.
    await _verify_imap_login(creds, org=org, member=user.email)

    # Encrypt credentials
    from acb_llm.key_store import get_key_store
    store = get_key_store()
    encrypted_creds = store.encrypt(json.dumps(creds))

    async with _tenant_session(org) as db:
        # Check for duplicate account. The organization is in the predicate
        # as well as in the bound tenant, so the check matches the per-tenant
        # unique index of migration 223 with or without row level security.
        existing = await db.execute(
            text(
                # private-only: the same index as the cheap check above.
                """SELECT id FROM email_accounts
                   WHERE organization_id = CAST(:org AS uuid)
                     AND user_id = :user_id
                     AND provider = :provider
                     AND email_address = :email"""
            ),
            {
                "org": org,
                "user_id": user.email,
                "provider": req.provider,
                "email": req.email_address,
            },
        )
        if existing.fetchone():
            raise HTTPException(
                status_code=409,
                detail=f"Account {req.email_address} already exists",
            )

        await enforce_mailbox_limit(db, user.email)
        account_id = str(uuid4())
        # The member's FIRST mailbox in this organization becomes the default
        # (the inbox the UI lands on). The partial unique index of migration
        # 223 allows one default per member per organization. The INSERT
        # names organization_id: a write names its tenant (R5).
        is_default_row = await db.execute(
            text(
                # The first-mailbox test mirrors the partial unique index of
                # one default for each user_id (migration 223).
                f"""INSERT INTO email_accounts
                   (id, user_id, provider, email_address, label,
                    avatar_color, credentials_encrypted, is_default,
                    organization_id, import_since, initial_sync_done,
                    import_phase, color_slot)
                   VALUES (:id, :user_id, :provider, :email, :label,
                           :color, :creds,
                           NOT EXISTS (SELECT 1 FROM email_accounts
                                       WHERE {connector_predicate(uid="user_id")}
                                         AND organization_id = CAST(:org AS uuid)),
                           CAST(:org AS uuid), :import_since,
                           :initial_sync_done, :import_phase,
                           {NEXT_SLOT_SQL})
                   RETURNING is_default, color_slot, created_at,
                             in_all_inboxes"""
            ),
            {
                "id": account_id,
                "user_id": user.email,
                "member": user.email,
                "org": org,
                "provider": req.provider,
                "email": req.email_address,
                "label": req.label or _default_label(req.provider),
                "color": "#6366f1",
                "creds": encrypted_creds,
                **columns,
            },
        )
        created = is_default_row.one()
        created_default = bool(created.is_default)
        labels, defaults = await _display_labels(db, user.email)

    # Start background sync for this account. It runs AFTER the tenant block,
    # so the row is committed and the interval read of the scheduler sees it.
    # The loop binds the organization of the session (EM-T1b-1 item 5).
    try:
        from email_ingestion.scheduler import refresh_account_sync
        await refresh_account_sync(
            account_id, organization_id=user.organization_id)
    except Exception as exc:
        _log.warning("email.refresh_sync_failed", error=str(exc)[:200])

    return EmailAccountModel(
        id=account_id,
        provider=req.provider,
        email_address=req.email_address,
        label=req.label or _default_label(req.provider),
        avatar_color="#6366f1",
        sync_enabled=True,
        sync_status="idle",
        last_synced_at=None,
        unread_count=0,
        is_default=created_default,
        initial_sync_done=columns["initial_sync_done"],
        import_since=_iso(columns["import_since"]),
        import_phase=columns["import_phase"],
        color_slot=created.color_slot,
        display_label=labels.get(account_id, req.email_address),
        default_label=defaults.get(account_id, req.email_address),
        work_domain=work_domain(req.email_address),
        created_at=_iso_us(created.created_at),
        in_all_inboxes=bool(created.in_all_inboxes),
    )


@router.post("/accounts/{account_id}/default", response_model=EmailAccountModel)
async def set_default_account(
    account_id: str,
    user: UserContext = Depends(get_current_user),
):
    """Make this account the user's default mailbox (the inbox the UI opens on).

    Clears the flag on the user's other accounts first so the partial unique
    index (one default per user) is never violated, then sets it on this one.
    """
    async with _tenant_session() as db:
        account_id = await resolve_account_filter(
            db, account_id, user.email or "anonymous", required=True)
        owner = user.email or "anonymous"
        # Verify ownership before mutating anything.
        # A default is the member's own private mailbox (WS-65 SM-2).
        owned = await db.execute(
            text("SELECT 1 FROM email_accounts WHERE id = :id AND "
                 + private_predicate(uid="uid")),
            {"id": account_id, "uid": owner},
        )
        if not owned.fetchone():
            raise HTTPException(status_code=404, detail="Account not found")

        # Demote the current default(s), then promote this one — same txn so the
        # one-default-per-user index can't transiently see two.
        await db.execute(
            text(
                # private-only: the demote mirrors the partial unique index of
                # one default for each user_id (migration 223).
                """UPDATE email_accounts SET is_default = false, updated_at = now()
                   WHERE user_id = :uid AND is_default AND id <> :id"""
            ),
            {"uid": owner, "id": account_id},
        )
        result = await db.execute(
            text(
                f"""UPDATE email_accounts
                   SET is_default = true, updated_at = now()
                   WHERE id = :id AND {private_predicate(uid="uid")}
                   RETURNING id, provider, email_address, label, avatar_color,
                             sync_enabled, sync_status, sync_error,
                             last_synced_at, is_default, initial_sync_done,
                             import_since, onboarding_done_at, color_slot,
                             created_at, in_all_inboxes, {_PROGRESS_COLUMNS}"""
            ),
            {"id": account_id, "uid": owner},
        )
        row = result.fetchone()

        unread = (await _unread_counts(db, owner, account_id)).get(
            str(row.id), 0)
        labels, defaults = await _display_labels(db, owner)
        return EmailAccountModel(
            id=str(row.id),
            provider=row.provider,
            email_address=row.email_address,
            label=row.label or "",
            avatar_color=row.avatar_color or "#6366f1",
            sync_enabled=row.sync_enabled,
            sync_status=row.sync_status or "idle",
            sync_error=row.sync_error,
            last_synced_at=row.last_synced_at.isoformat()
            if row.last_synced_at else None,
            unread_count=unread,
            is_default=bool(row.is_default),
            initial_sync_done=bool(row.initial_sync_done),
            import_since=_iso(row.import_since),
            onboarding_done=row.onboarding_done_at is not None,
            color_slot=row.color_slot,
            display_label=labels.get(str(row.id), row.email_address),
            default_label=defaults.get(str(row.id), row.email_address),
            work_domain=work_domain(row.email_address),
            needs_reconnect=needs_reconnect(row.sync_status, row.sync_error),
            created_at=_iso_us(row.created_at),
            in_all_inboxes=bool(row.in_all_inboxes),
            **_progress(row),
        )


@router.delete("/accounts/{account_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_account(
    account_id: str,
    user: UserContext = Depends(get_current_user),
):
    """Remove an email account and all its synced messages.

    EM-T4f (``email_app_master_plan.md`` §10.4.6), part 1:

    1. A short block reads the row with the owner predicate. A row that is
       absent, or that another member owns, gives 404 and stops no loop. The
       organization of the row is the one a restart of the loop uses.
    2. With NO block open, the sync loop stops. ``remove_account_sync`` waits
       for the task. Before EM-T4f that wait ran inside the block of the
       ``DELETE``, so the ``DELETE`` held its locks until the task ended.
    3. A new block sets ``lock_timeout`` and runs the ``DELETE`` and the
       default re-election. A sync outside the loop holds a KEY SHARE lock on
       the row until its phase commits. When the wait passes the bound, the
       route answers 409 with ``DISCONNECT_BUSY_DETAIL``. On any failure of
       this block, the loop that step 2 stopped starts again, so a failed
       disconnect does not leave a mailbox with no sync. ``RETURNING`` reads
       the subscription id after the loop stopped, because the loop can
       replace the subscription until then.

    Then, with no block open, a best-effort Graph call removes the push
    subscription of a Microsoft mailbox. Each phase is one block with no
    ``commit()`` (mechanism (A) of §10.4.2). EM-T4f part 2 makes one sync
    run at a time for each mailbox (``email_ingestion.scheduler``). The fence
    is ``tests/unit/test_email_disconnect_order.py``.

    EM-T8f-1 (MB-17): after the block of step 3 commits, a task deletes the
    Mem0 drafting memory of the mailbox (``memory_purge.py``). A 404, a 409 or
    a failed ``DELETE`` raises first, so it starts no purge. The route does
    not wait for the task. The fence is
    ``tests/unit/test_email_disconnect_memory_purge.py``.

    EM-G11f2 (§12.3.13.9): the block of step 3 also writes one
    ``email_mailbox_purges`` row (migration 264), so the purge commits with
    the delete. The task closes that row after its two passes. When the
    process stops first, the sweeper of ``memory_purge.py`` finishes it. The
    fence is ``tests/unit/test_email_mailbox_purge_durable.py``.

    EM-G11f1 and EM-G11f1b (``email_app_master_plan.md`` §12.3.13.9 and
    §12.3.13.9.2) put the disconnect on the two calls of
    ``routes/email/teardown.py``. ``read_teardown_plans`` IS the ownership
    read: it reads the plan of the mailbox, with the filter ids that Metorite
    made, because the cascade deletes them. ``finish_teardowns`` runs only
    after the ``DELETE`` commits, so a 404, a 409 or a failed ``DELETE``
    changes nothing at Google or at Microsoft. No await sits between the stop
    and the ``try`` that starts the loop again. After the commit, the filters
    go at Gmail or at Outlook, the Google grant is revoked unless another
    Metorite mailbox uses the same Gmail account, the Graph subscription goes,
    and last the Redis keys of the mailbox go. No leg blocks the 204. The
    fence is ``tests/unit/test_email_mailbox_teardown.py``.
    """
    owner = user.email or "anonymous"

    # ── 1. the ownership read: the plan of the mailbox, with its filter ids ─
    async with _tenant_session() as db:
        account_id = await resolve_account_filter(
            db, account_id, user.email or "anonymous", required=True)
        plans = await read_teardown_plans(db, MailboxScope(account_id, owner))
    if not plans:
        raise HTTPException(status_code=404, detail="Account not found")
    [plan] = plans
    org = plan.org

    # ── 2. stop the sync loop, with no session open ─────────────────────────
    had_loop = await stop_sync(account_id)

    # ── 3. the delete and the default re-election, with a lock bound ────────
    try:
        async with _tenant_session() as db:
            await db.execute(text(DISCONNECT_LOCK_TIMEOUT_SQL))
            result = await db.execute(
                text(
                    """DELETE FROM email_accounts
                       WHERE id = :id AND """
                    + mailbox_predicate(uid="user_id", level="manage")
                    + """
                       RETURNING is_default, provider, credentials_encrypted,
                                 webhook_subscription_id, email_address"""
                ),
                {"id": account_id, "user_id": owner},
            )
            deleted = result.fetchone()
            if deleted is None:
                raise HTTPException(status_code=404, detail="Account not found")
            # EM-G11f2: the purge that this delete owes, in the SAME
            # transaction. A stop after the commit leaves the row, and the
            # sweeper of memory_purge.py runs the purge.
            await db.execute(text(RECORD_PURGE_SQL), {
                "owner": owner, "aid": account_id, "lease": TASK_LEASE_S})
            # If the deleted account was the default, re-elect the
            # earliest-created remaining account so the user always has a
            # default to land on.
            if bool(deleted.is_default):
                await db.execute(
                    text(
                        # The re-election mirrors the partial unique index of
                        # one default for each user_id.
                        f"""UPDATE email_accounts
                           SET is_default = true, updated_at = now()
                           WHERE id = (
                               SELECT id FROM email_accounts
                               WHERE {connector_predicate(uid="uid")}
                               ORDER BY created_at, id
                               LIMIT 1
                           )"""
                    ),
                    {"uid": owner},
                )
    except HTTPException:
        # The row is gone, so there is no loop to start again.
        raise
    except (Exception, asyncio.CancelledError) as exc:
        # A cancel rolls the DELETE back too, so it also starts the loop again.
        # The restart is shielded: a cancel scope can cancel each later await
        # of this task again, and the restart must still finish.
        if had_loop:
            await _restart_sync_shielded(account_id, org)
        if _is_lock_timeout(exc):
            _log.warning("email.disconnect.busy", account_id=account_id)
            raise HTTPException(
                status_code=409, detail=DISCONNECT_BUSY_DETAIL) from None
        raise

    # ── 4. the Mem0 memory of the mailbox, in a task, after the commit ──────
    # The owner predicate of the DELETE matched, so the row's user_id is
    # ``owner``. The writers key the memory on that member (EM-T8f-1).
    # The task closes the purge row of step 3 with the same session seam.
    schedule_mailbox_memory_purge(owner, account_id, open_session=_tenant_session)

    # ── 5. the teardown, after the commit (EM-G11f1, EM-G11f1b) ─────────────
    # After the purge task starts, so a cancel of these awaits cannot skip it.
    # The RETURNING row wins over the plan: it was read after the loop
    # stopped, and the loop can rotate the credentials or the subscription
    # until then. The loop is already stopped, and the owner still exists.
    await finish_teardowns(
        org, [plan.with_deleted_row(deleted)], open_session=_tenant_session,
        stop_loops=False, bump_owners=True)


#: Restarts of a sync loop that a failed disconnect started. The set holds a
#: strong reference to each task until it ends, so a shielded restart runs on
#: after the request that started it is cancelled.
_RESTARTS: set[asyncio.Task[None]] = set()


async def _restart_sync_shielded(account_id: str, org: str | None) -> None:
    """Run ``_restart_sync`` in its own task, and shield the wait for it.

    A failed disconnect restarts the loop from inside an ``except`` block,
    and that block can run because the request was cancelled. Under a cancel
    scope, each later await of the request task is cancelled again. So the
    restart runs as a task of its own, and ``asyncio.shield`` keeps a second
    cancel of the request from cancelling it (EM-T4f fix round 2).
    """
    task = asyncio.ensure_future(_restart_sync(account_id, org))
    _RESTARTS.add(task)
    task.add_done_callback(_RESTARTS.discard)
    await asyncio.shield(task)


async def _restart_sync(account_id: str, org: str | None) -> None:
    """Start the loop again after a failed disconnect, best effort.

    The organization comes from the row that step 1 read, never from request
    input. A failure logs ``email.disconnect.restart_sync_failed``.
    """
    try:
        from email_ingestion.scheduler import refresh_account_sync
        await refresh_account_sync(account_id, organization_id=org)
    except Exception as exc:
        _log.warning("email.disconnect.restart_sync_failed",
                     account_id=account_id, error=type(exc).__name__)
        return
    _log.info("email.disconnect.sync_restarted", account_id=account_id)


def _is_lock_timeout(err: BaseException) -> bool:
    """True when ``err``, or a driver error under it, is SQLSTATE 55P03.

    SQLAlchemy wraps the asyncpg error, and the adapted error carries
    ``sqlstate``. So the check walks ``orig`` and ``__cause__``.
    """
    seen: BaseException | None = err
    for _ in range(5):
        if seen is None:
            return False
        code = getattr(seen, "sqlstate", None) or getattr(seen, "pgcode", None)
        if code == _LOCK_NOT_AVAILABLE:
            return True
        seen = getattr(seen, "orig", None) or seen.__cause__
    return False


async def _check_import_range(
    account_id: str, owner: str,
) -> tuple[str, AbstractAsyncContextManager[None]]:
    """The refusals of a new import range, and the lock that its write holds.

    The ownership read runs first, with the owner predicate, so a stranger
    gets 404 and never learns that a sync runs. Then it refuses a provider
    other than IMAP (400) and a mailbox at its storage limit (409), because
    the import would stop at once. It returns the canonical id and the lock
    of the sync (``scheduler.hold_mailbox``), which the caller enters with no
    session open.
    """
    async with _tenant_session() as db:
        account_id = await resolve_account_filter(
            db, account_id, owner, required=True)
        found = (await db.execute(
            text(
                """SELECT provider, stored_bytes FROM email_accounts
                   WHERE id = :id AND """
                + mailbox_predicate(uid="uid", level="manage")
            ),
            {"id": account_id, "uid": owner},
        )).fetchone()
    from email_ingestion.scheduler import hold_mailbox

    if found is None:
        raise HTTPException(status_code=404, detail="Account not found")
    if found.provider != "imap":
        raise HTTPException(status_code=400, detail=IMPORT_RANGE_PROVIDER_DETAIL)
    if at_limit(found.stored_bytes):
        raise HTTPException(status_code=409, detail=IMPORT_RANGE_FULL_DETAIL)
    return account_id, hold_mailbox(account_id, wait_secs=REMOVAL_LOCK_WAIT_S)


#: The writes of a new import range (task 5225). The right side reads the old
#: row. A mailbox from before EM-T6 has ``import_since`` NULL, so it also
#: closes its guided setup, which it never saw. The first import then starts
#: again from now (``initial_sync_done`` false, no point reached), and an
#: upsert makes each mail that it reads again harmless.
_IMPORT_RANGE_CLAUSES: tuple[str, ...] = (
    "onboarding_done_at = CASE WHEN import_since IS NULL "
    "THEN COALESCE(onboarding_done_at, now()) ELSE onboarding_done_at END",
    "import_since = :import_since",
    "initial_sync_done = false",
    "import_phase = NULL",
    "import_reached_at = NULL",
    "import_count = NULL",
    "import_estimate = NULL",
)


def _account_set_clauses(
    updates: AccountUpdateModel, *, extended: bool = False,
) -> tuple[list[str], dict[str, Any]]:
    """The SET clauses of one account update, and their values.

    ``extended`` is true when the extend act of HIST-2 wrote the new range
    already, so the range writes no clause here."""
    set_clauses: list[str] = []
    params: dict[str, Any] = {}
    if updates.label is not None:
        set_clauses.append("label = :label")
        params["label"] = updates.label.strip() or None
    if updates.color_slot is not None:
        set_clauses.append("color_slot = :color_slot")
        params["color_slot"] = updates.color_slot
    if updates.sync_enabled is not None:
        set_clauses.append("sync_enabled = :sync_enabled")
        params["sync_enabled"] = updates.sync_enabled
    if updates.onboarding_done is not None:
        set_clauses.append(
            "onboarding_done_at = now()" if updates.onboarding_done
            else "onboarding_done_at = NULL")
    if updates.in_all_inboxes is not None:
        set_clauses.append("in_all_inboxes = :in_all_inboxes")
        params["in_all_inboxes"] = updates.in_all_inboxes
    if updates.import_months is not None and not extended:
        set_clauses.extend(_IMPORT_RANGE_CLAUSES)
        params["import_since"] = since_for_months(updates.import_months)
    return set_clauses, params


async def _extend_if_on(
    account_id: str, owner: str, user: UserContext, months: int,
    lock: AbstractAsyncContextManager[None],
) -> tuple[AbstractAsyncContextManager[None], bool]:
    """WS-17 HIST-2: while ``EMAIL_HISTORY_EXTEND`` is on, a new range is an
    extend. It calls ``import_history.extend_window``, the one extend
    function, and returns no lock and True. With the flag off, it returns
    ``lock`` and False, and the PATCH writes the range of today (§14.4.5b)."""
    from email_ingestion import window_policy

    if not window_policy.history_on():
        return lock, False
    from gateway.routes.email.transport.import_history import (
        extend_window,
        owner_proof,
    )

    # The owner proof, built once in this body (HIST-2b).
    owned = owner_proof(mailbox_predicate(uid="uid", level="manage"))
    await extend_window(account_id, owner, user.organization_id,
                        owned=owned, months=months)
    return nullcontext(), True


@router.patch("/accounts/{account_id}", response_model=EmailAccountModel)
async def update_account(
    account_id: str,
    updates: AccountUpdateModel,
    user: UserContext = Depends(get_current_user),
):
    """Update account settings (label, colour, sync toggle, the guided setup).

    ``onboarding_done`` true writes ``onboarding_done_at = now()``, and false
    writes NULL (EM-T6a item 11). The owner predicate binds every field.

    EM-T8b: a blank ``label`` writes NULL, so the mailbox takes its default
    label again. A label longer than ``MAX_LABEL_LEN`` answers 400.
    ``color_slot`` must be 1 to 12, or the route answers 400. Neither field
    restarts the sync loop.

    EM-T8g-1: ``in_all_inboxes`` false keeps the mailbox separate, and true
    puts it back in All inboxes (D-EM-28). The owner predicate binds it, so
    the mailbox of another member answers 404 and changes nothing. It does
    not restart the sync loop, because the loop does not read it.

    Task 5225: ``import_months`` (1 to 6) imports the mail of an IMAP mailbox
    back that many months. It goes alone. ``_check_import_range`` refuses
    another provider and a mailbox at its storage limit. The write holds the
    mailbox lock of the sync, so a running import cannot write its progress
    over the new range (409 when a sync holds it). The first import then runs
    again from now, with progress, and the loop starts at once.

    WS-17 HIST-2: while ``EMAIL_HISTORY_EXTEND`` is on, ``import_months``
    calls ``import_history.extend_window``, the one extend function, after
    the refusals above. It then starts the history run, and no longer
    restarts the first import (§14.4.5b).
    """
    if updates.color_slot is not None and not valid_slot(updates.color_slot):
        raise HTTPException(status_code=400, detail="color_slot is a whole number from 1 to 12.")
    if updates.label is not None and len(updates.label.strip()) > MAX_LABEL_LEN:
        raise HTTPException(
            status_code=400,
            detail=f"A mailbox name has at most {MAX_LABEL_LEN} characters.",
        )
    if updates.label is not None and reserved_label(updates.label):
        raise HTTPException(
            status_code=400,
            detail=(
                "Outlook, Gmail and Email are kept for the default name. "
                "Choose another name, or leave it blank."
            ),
        )
    months = updates.import_months
    if months is not None:
        if not 1 <= months <= MAX_IMPORT_MONTHS:
            raise HTTPException(status_code=400, detail=IMPORT_RANGE_DETAIL)
        if updates.model_dump(exclude_none=True).keys() != {"import_months"}:
            raise HTTPException(
                status_code=400, detail=IMPORT_RANGE_ALONE_DETAIL)
    owner = user.email or "anonymous"
    from email_ingestion.scheduler import MailboxBusy

    lock: AbstractAsyncContextManager[None] = nullcontext()
    extended = False
    if months is not None:
        account_id, lock = await _check_import_range(account_id, owner)
        # The extend holds the mailbox lock itself, and restarts the loop.
        lock, extended = await _extend_if_on(account_id, owner, user, months, lock)
    try:
        # The lock first, so no session waits for it.
        async with lock, _tenant_session() as db:
            account_id = await resolve_account_filter(
                db, account_id, user.email or "anonymous", required=True)
            set_clauses, params = _account_set_clauses(updates, extended=extended)
            if not set_clauses and not extended:
                raise HTTPException(status_code=400, detail="No fields to update")
            set_clauses.append("updated_at = now()")

            result = await db.execute(
                text(
                    f"""UPDATE email_accounts
                        SET {', '.join(set_clauses)}
                        WHERE id = :id AND {mailbox_predicate(uid="user_id", level="manage")}
                        RETURNING id, provider, email_address, label, avatar_color,
                                  sync_enabled, sync_status, sync_error, last_synced_at,
                                  initial_sync_done, import_since,
                                  onboarding_done_at, color_slot, created_at,
                                  in_all_inboxes, {_PROGRESS_COLUMNS}"""
                ),
                {**params, "id": account_id, "user_id": owner},
            )
            row = result.fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="Account not found")
            labels, defaults = await _display_labels(db, owner)
    except MailboxBusy:
        _log.info("email.import_range.busy", account_id=account_id)
        raise HTTPException(
            status_code=409, detail=REMOVAL_BUSY_DETAIL) from None

    model = EmailAccountModel(
        id=str(row.id),
        provider=row.provider,
        email_address=row.email_address,
        label=row.label or "",
        avatar_color=row.avatar_color or "#6366f1",
        sync_enabled=row.sync_enabled,
        sync_status=row.sync_status or "idle",
        sync_error=row.sync_error,
        last_synced_at=row.last_synced_at.isoformat()
        if row.last_synced_at else None,
        initial_sync_done=bool(row.initial_sync_done),
        import_since=_iso(row.import_since),
        onboarding_done=row.onboarding_done_at is not None,
        color_slot=row.color_slot,
        display_label=labels.get(str(row.id), row.email_address),
        default_label=defaults.get(str(row.id), row.email_address),
        work_domain=work_domain(row.email_address),
        needs_reconnect=needs_reconnect(row.sync_status, row.sync_error),
        created_at=_iso_us(row.created_at),
        in_all_inboxes=bool(row.in_all_inboxes),
        **_progress(row),
    )
    # Only the sync toggle and a new import range change what the sync loop
    # reads. A restart cancels a sync in flight, so a rename, a colour, the
    # guided setup or "Keep separate" does not restart it (EM-T8b, EM-T8g-1;
    # before, a rename did).
    # The extend restarted the loop itself, when the sync is on (HIST-2).
    if updates.sync_enabled is None and (months is None or extended):
        return model
    if months is not None:
        _log.info("email.import_range.set", account_id=account_id, months=months)

    # Refresh background sync: start/stop loop for this account. It runs AFTER
    # the tenant block, so the update is committed first (EM-T1b-1 item 5).
    try:
        from email_ingestion.scheduler import refresh_account_sync, remove_account_sync
        if row.sync_enabled:
            await refresh_account_sync(
                account_id, organization_id=user.organization_id)
        else:
            await remove_account_sync(account_id)
    except Exception as exc:
        _log.warning("email.refresh_sync_failed", error=str(exc)[:200])

    return model
