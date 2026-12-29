"""Calendar · connections — connect Google or Outlook, sync now, disconnect (CE-10).

Spec: ``project-docs/specs/calendar_events_reminders.md`` §8.1.

    POST    /tasks/calendar/entries/{id}/rsvp              answer a meeting (CE-19)
    GET     /tasks/calendar/connections                    the member's accounts
    POST    /tasks/calendar/connections/{provider}/connect the consent URL
    POST    /tasks/calendar/connections/{id}/sync          sync now
    DELETE  /tasks/calendar/connections/{id}               disconnect

``{provider}`` is ``google`` or ``outlook``. There is no calendar callback
route: the flow shares the MAIL redirect URI (D215 point 2). The mail callback
(``routes/email/transport/oauth.py``) asks ``is_calendar_state`` and hands a
calendar state to ``finish_consent``.

⚠️ **Dark.** Every route answers 404 unless ``CALENDAR_SYNC_READ`` names the
org (and ``CALENDAR_SYNC_MEMBERS`` the member, if set). Off sends no request.

**The org and the member come from the session (R5, R11).** The callback
refuses, with 400 and NO call to the provider, a state that is forged, expired,
signed for another purpose, or made for another org or member than the
session's. A member sees and changes their own connections only. A row of
another member answers 404.

**Disconnect** runs the three steps of §8.1 item 3 in ONE transaction, under
the row lock that a sync takes before it writes. It sends no revoke (see
``calendar_sync/google.py``).
"""

from __future__ import annotations

import asyncio
import json
import re
import uuid
from dataclasses import replace
from typing import Any, Literal
from urllib.parse import quote

from acb_auth import UserContext, get_current_user
from fastapi import Depends, HTTPException
from fastapi.responses import RedirectResponse
from gateway import connect_cause
from gateway.calendar_sync import connections, engine, flags
from gateway.calendar_sync.google import can_send as google_can_send
from gateway.calendar_sync.outlook import RsvpRefused, RsvpUnknown
from gateway.calendar_sync.provider import (
    OWNING_APP,
    AccountIdentity,
    CalendarProvider,
    NeedsReconnect,
    ProviderError,
)
from gateway.calendar_sync.scheduler import PROVIDERS
from gateway.calendar_sync.writer import ANSWER_SQL
from gateway.connections import store
from gateway.routes.email.mailbox_access import private_predicate
from gateway.routes.email.transport.signing import (
    SigningUnavailable,
    sign_state,
    verify_state,
)
from gateway.routes.tasks.core import _tenant_session, router
from gateway.routes.tasks.entries import events_enabled, same_meeting
from gateway.routes.tasks.settings import _BOUND_ORG
from pydantic import BaseModel, ConfigDict, Field, StrictBool
from sqlalchemy import text

#: The purpose of each signed state. A value signed for one never verifies for
#: another (``signing.py``).
STATE_PURPOSE = {"google": "calendar_google", "outlook": "calendar_microsoft"}

#: The provider word of the API -> the provider name of the connection row.
ROWS = connections.PROVIDER_ROWS

RETURN_OK = "/calendar?calendar_connected="
RETURN_FAILED = "/calendar?calendar_error="
RETURN_RECONNECT = "&calendar_reconnect="

#: The cap of D267: live accounts of one provider for one member. The return
#: code and the 409 of a connect past it.
MAX_ACCOUNTS = 5
TOO_MANY_ACCOUNTS = "too_many_accounts"

_CODE = re.compile(r"^[a-z0-9_]{1,64}$")
_CONNECT_LOCK_SQL = "SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"


async def _require_on(user: UserContext = Depends(get_current_user)) -> None:
    """404 while the flag is off. A route dependency, so nothing else runs."""
    if not flags.read_allowed(
            str(user.organization_id) if user.organization_id else None, user.email):
        raise HTTPException(status_code=404, detail="Not Found")


_ON = [Depends(_require_on)]

#: The most offers one answer holds (CE-10d).
MAX_OFFERS = 10
_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+$")

#: The member's PRIVATE mail boxes only (CE-10d). Never reads a credential.
#: ``private_predicate`` is the one rule of "mine", and the org is bound too,
#: so the read holds for a role that bypasses RLS.
_OWN_MAILBOXES_SQL = (
    "SELECT provider, email_address FROM email_accounts "
    f"WHERE {private_predicate()} AND organization_id = {_BOUND_ORG} "
    "AND provider IN ('gmail', 'microsoft')")


def _scope(user: UserContext) -> tuple[str, str]:
    if not user.organization_id:
        raise HTTPException(status_code=403, detail="Forbidden: you are in no organization.")
    me = (user.email or "").strip().lower()
    if not me:
        raise HTTPException(status_code=403, detail="Forbidden: a connection needs a member.")
    return str(user.organization_id), me


def _provider(word: str) -> tuple[str, CalendarProvider]:
    row = ROWS.get(word)
    factory = PROVIDERS.get(row or "")
    prov = None
    if factory is not None:
        try:
            prov = factory()
        except Exception:  # a client that is not set up
            prov = None
    if prov is None:
        raise HTTPException(status_code=503, detail=f"{word}_not_configured")
    return word, prov


def _failed(code: str, base: str = "") -> RedirectResponse:
    raw = (code or "").strip().lower()
    safe = raw if _CODE.match(raw) else "failed"
    return RedirectResponse(f"{base}{RETURN_FAILED}{safe}", status_code=302)


def _connection_id(value: str) -> str:
    try:
        return str(uuid.UUID(str(value)))
    except ValueError:
        raise HTTPException(status_code=404, detail="Connection not found.") from None


def _iso(value: Any) -> str | None:
    return value.isoformat() if value is not None else None


def connection_dict(
    conn: store.Connection, count: int, *, asks_more: bool = False,
) -> dict[str, Any]:
    return {
        "id": conn.id,
        "provider": connections.PROVIDER_WORDS.get(conn.provider, conn.provider),
        "account_email": conn.provider_meta.get(connections.META_ACCOUNT_EMAIL),
        "status": conn.status,
        "last_sync_at": _iso(conn.last_sync_at),
        "last_error": conn.last_error,
        "metorite_calendar": connections.metorite_calendar_id(conn) is not None,
        "push_tasks": connections.push_tasks_enabled(conn),
        "entry_count": count,
        "calendars": calendar_choices(conn),
        "asks_more": asks_more,  # OB-16c: the panel shows before this Reconnect
    }


def calendar_choices(conn: store.Connection) -> list[dict[str, Any]]:
    """CE-10e. The tick list of a connection: each calendar the sync may read,
    primary first, and whether the member left it ticked. Empty until the first
    sync lists them."""
    off = connections.calendars_off(conn)
    return [{"id": c["id"], "name": c["name"] or ("Calendar" if not c["primary"] else
                                                  "Main calendar"),
             "primary": c["primary"], "on": c["id"] not in off}
            for c in connections.stored_calendars(conn) or ()]


async def _own(db: Any, org: str, me: str, connection_id: str) -> store.Connection:
    conn = await connections.get_connection(db, org, connection_id)
    if conn is None or (conn.member_email or "").lower() != me:
        raise HTTPException(status_code=404, detail="Connection not found.")
    return conn


async def _own_mailboxes(db: Any, uid: str) -> list[tuple[str, str]]:
    """``(provider word, lower-case address)`` of the member's private mailboxes.

    *uid* is the session address AS WRITTEN (``user.email`` stripped), as the
    email package binds it: ``email_accounts.user_id`` keeps the case.
    """
    out: set[tuple[str, str]] = set()
    for row in (await db.execute(text(_OWN_MAILBOXES_SQL), {"uid": uid})).fetchall():
        word = MAIL_PROVIDER_WORD.get(row[0])
        address = (row[1] or "").strip().lower()
        if word and address:
            out.add((word, address))
    return sorted(out)


@router.get("/calendar/connections", dependencies=_ON)
async def list_connections(user: UserContext = Depends(get_current_user)) -> dict[str, Any]:
    org, me = _scope(user)
    async with _tenant_session() as db:
        rows = [c for c in await connections.member_connections(db, org, me)
                if c.status != store.STATUS_DISCONNECTED]
        counts = await connections.entry_counts(db, org, [c.id for c in rows])
        multi = flags.multi_account_allowed(org, me)
        # One account for each provider (the flag off): a connected or
        # needs_reconnect row hides EVERY offer of its provider. A press on
        # another account would swap it and delete its entries. With several
        # accounts (CE-10i-2) a row hides the offer of its own address, and a
        # provider at the cap offers nothing.
        taken = [(connections.PROVIDER_WORDS.get(c.provider, c.provider),
                  connections.account_address(c)) for c in rows]
        full = {w for w in ROWS
                if sum(t[0] == w for t in taken) >= (MAX_ACCOUNTS if multi else 1)}
        offers = [{"provider": w, "address": a}
                  for w, a in await _own_mailboxes(db, (user.email or "").strip())
                  if w not in full and (w, a) not in taken]
    available: dict[str, dict[str, bool]] = {}
    for word, row in ROWS.items():
        factory = PROVIDERS.get(row)
        try:
            available[word] = {"available": bool(factory and factory() is not None)}
        except Exception:
            available[word] = {"available": False}
    return {"enabled": True, "providers": available,
            "multi_account": multi, "account_limit": MAX_ACCOUNTS if multi else 1,
            "connections": [connection_dict(c, counts.get(c.id, 0),
                                            asks_more=_asks_more(c, org, me)) for c in rows],
            "mailbox_offers": offers[:MAX_OFFERS]}


class ConnectBody(BaseModel):
    """The optional body of a connect. A hint names one OWN mailbox (CE-10d)."""

    model_config = ConfigDict(extra="forbid")
    login_hint: str | None = Field(default=None, max_length=254)


@router.post("/calendar/connections/{provider}/connect", dependencies=_ON)
async def connect(
    provider: Literal["google", "outlook"], body: ConnectBody | None = None,
    user: UserContext = Depends(get_current_user),
) -> dict[str, str]:
    """The consent URL, with a signed state. The member follows it.

    ``login_hint`` must be the address of one of the member's own private
    mailboxes of this provider, else 422 ``unknown_mailbox``, with no provider
    call and no state signed. A provider with a live calendar connection
    answers 409 ``already_connected``. With several accounts on (CE-10i-2), the
    hint may also be the address of one of the member's own calendar accounts,
    for a reconnect. Then the 409 is for that address only, and a new address
    past the cap answers 409 ``too_many_accounts``. Mail and calendar stay separate grants (D215).
    """
    org, me = _scope(user)
    hint: str | None = me
    if body is None or body.login_hint is None:
        # CE-10i-3: "Add another ... calendar". My own address as the hint would
        # sign me in to the account that is already here, so the provider asks.
        if flags.multi_account_allowed(org, me):
            async with _tenant_session() as db:
                if any(c.provider == ROWS[provider] and c.status != store.STATUS_DISCONNECTED
                       for c in await connections.member_connections(db, org, me)):
                    hint = None
    else:
        want = body.login_hint.strip().lower()
        if not _EMAIL.match(want):
            raise HTTPException(status_code=422, detail="unknown_mailbox")
        async with _tenant_session() as db:
            mine = await _own_mailboxes(db, (user.email or "").strip())
            live = [c for c in await connections.member_connections(db, org, me)
                    if c.status != store.STATUS_DISCONNECTED
                    and connections.PROVIDER_WORDS.get(c.provider, c.provider) == provider]
        if flags.multi_account_allowed(org, me):
            # One address may be a personal and a work account, so two rows. The
            # one that needs the consent is meant.
            here = max((c for c in live if connections.account_address(c) == want),
                       key=lambda c: _needs_consent(c, org, me), default=None)
            if here is None and (provider, want) not in mine:
                raise HTTPException(status_code=422, detail="unknown_mailbox")
            if here is None and len(live) >= MAX_ACCOUNTS:
                raise HTTPException(status_code=409, detail=TOO_MANY_ACCOUNTS)
            if here is not None and not _needs_consent(here, org, me):
                raise HTTPException(status_code=409, detail="already_connected")
        elif (provider, want) not in mine:
            raise HTTPException(status_code=422, detail="unknown_mailbox")
        elif live:
            raise HTTPException(status_code=409, detail="already_connected")
        hint = want
    word, prov = _provider(provider)
    try:
        state = sign_state(purpose=STATE_PURPOSE[word], org=org, member=me)
    except SigningUnavailable as exc:
        raise HTTPException(status_code=503, detail="signing_unavailable") from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="invalid_member") from exc
    # MEET-1 (§8.5 rule 8): the Google send scope only for an org that the
    # send flag names. Outlook asks nothing new.
    send = flags.send_invites_allowed(org, me)
    url = prov.consent_url(state=state, login_hint=hint, send=send)
    connect_cause.started("calendar", word, state)  # OB-16b
    return {"url": url}


def _needs_consent(conn: store.Connection, org: str, me: str) -> bool:
    """True when a new consent for this account does something: the row needs a
    reconnect, or the org may send invites and the Google grant lacks the send
    scope (MEET-1, ``needs_permission``)."""
    if conn.status != store.STATUS_CONNECTED:
        return True
    return _asks_more(conn, org, me)


def _asks_more(conn: store.Connection, org: str, me: str) -> bool:
    """True when the consent page asks for a scope that this grant lacks: the
    org may send invites, and the member connected Google before that."""
    return (conn.provider == ROWS["google"] and flags.send_invites_allowed(org, me)
            and not google_can_send(conn.scopes))


#: The word of the mail callback path -> the calendar provider word. The
#: mail callback is the one redirect URI (D215 point 2).
MAIL_PROVIDER_WORD = {"gmail": "google", "microsoft": "outlook"}


def is_calendar_state(state: str | None, provider_word: str, user: UserContext) -> bool:
    """True when *state* is a valid calendar state of THIS session's member.

    The mail callback asks this first. A false answer leaves the mail path to
    run as before, and it never reveals why (no oracle). The flag is checked
    here, so a flag-off org never reaches the calendar code.
    """
    if provider_word not in STATE_PURPOSE or not state:
        return False
    if not user.organization_id or not (user.email or "").strip():
        return False
    if not flags.read_allowed(str(user.organization_id), user.email):
        return False
    org, me = str(user.organization_id), (user.email or "").strip().lower()
    purpose = STATE_PURPOSE[provider_word]
    payload = verify_state(state, purpose=purpose)
    if payload is None:
        # OB-16b: the log learns that the state is too old. The caller does not.
        connect_cause.note_expired(
            "calendar", provider_word, state, purpose=purpose, org=org, member=me)
        return False
    return payload["org"] == org and payload["member"] == me


#: The code of the return when a Microsoft 365 company must approve the app
#: first (CE-10f). The Calendar settings panel shows the admin consent link.
ADMIN_CONSENT = "admin_consent"


def consent_error_code(
    provider: str, error: str, error_description: str | None = None,
) -> str:
    """The ``calendar_error`` code of a provider refusal (CE-10f).

    Outlook reads the Entra codes through the one map of the mail callback
    (``is_admin_consent_error``), so the two legs never disagree. The
    description is only searched. It never reaches the Location.
    """
    if provider == "outlook":
        from gateway.routes.email.transport.oauth import is_admin_consent_error

        if is_admin_consent_error(error, error_description):
            return ADMIN_CONSENT
    return error if error != "access_denied" else "consent_declined"


def _row_of_account(
    rows: list[store.Connection], who: AccountIdentity,
) -> store.Connection | None:
    """The row of the account that consented, in any status. The account id
    decides. A row from before the id was stored (CE-10a) matches by its
    address, and one with no address matches any account, as it did before."""
    for row in rows:
        if connections.account_id(row) == who.account_id:
            return row
    for row in rows:
        if not connections.account_id(row) and connections.account_address(row) in (
                "", who.email.strip().lower()):
            return row
    return None


async def finish_consent(
    user: UserContext, provider: str, code: str | None, state: str | None,
    error: str | None, *, base: str = "", error_description: str | None = None,
) -> RedirectResponse:
    """Finish the consent and save the token. The sync loop reads the rest.

    The mail callback calls this for a calendar state (``is_calendar_state``
    was true). *base* is the workbench origin, so the Location is absolute and
    the mail BFF route can check its origin.
    """
    org, me = _scope(user)
    # 1. The state, before any other work. Every refusal is the same 400.
    payload = verify_state(state, purpose=STATE_PURPOSE[provider])
    if payload is None or payload["org"] != org or payload["member"] != me:
        raise HTTPException(status_code=400, detail="invalid_state")
    with connect_cause.our_fault("calendar", provider, state):  # OB-16b
        return await _finish_proved(
            org, me, provider, code, state, error, base=base, error_description=error_description)


async def _finish_proved(
    org: str, me: str, provider: str, code: str | None, state: str | None,
    error: str | None, *, base: str, error_description: str | None,
) -> RedirectResponse:
    """The rest of ``finish_consent``, for a state that is proved."""

    def _refused(reason: str) -> RedirectResponse:
        connect_cause.failed("calendar", provider, state, reason)  # OB-16b
        return _failed(reason, base)

    if error:
        return _refused(consent_error_code(provider, error, error_description))
    if not code:
        return _refused("no_code")
    word, prov = _provider(provider)
    # 2. The code for tokens, and the grant check. No session is open.
    try:
        cred = await prov.exchange_code(code)
        who = await prov.account_identity(cred)
    except ProviderError as exc:
        return _refused(exc.code or "exchange_failed")
    except Exception:  # a transport or token failure
        return _refused("exchange_failed")
    meta = {**dict(cred.provider_meta),
            connections.META_ACCOUNT_EMAIL: who.email,
            connections.META_ACCOUNT_ID: who.account_id}
    cred = replace(cred, provider_meta=meta)
    # 3. The token, in one transaction. With CALENDAR_MULTI_ACCOUNT_ORGS on, a
    # new account adds a row (CE-10i-2). Off, it replaces the first one.
    multi = flags.multi_account_allowed(org, me)
    async with _tenant_session() as db:
        await db.execute(text(_CONNECT_LOCK_SQL),
                         {"key": f"calendar.connect:{org}:{me}:{prov.provider}"})
        if multi:
            # "First account" counts both providers, so a Google and an Outlook
            # consent at the same time must not both read "no account yet".
            await db.execute(text(_CONNECT_LOCK_SQL), {"key": f"calendar.connect:{org}:{me}"})
        mine = await connections.member_connections(db, org, me)
        rows = sorted((c for c in mine if c.provider == prov.provider),
                      key=lambda c: (c.status == store.STATUS_DISCONNECTED,
                                     str(c.created_at or ""), c.id))
        live = [c for c in rows if c.status != store.STATUS_DISCONNECTED]
        same = _row_of_account(rows, who)
        back = same is not None and same.status != store.STATUS_DISCONNECTED
        if multi and not back and len(live) >= MAX_ACCOUNTS:
            return _refused(TOO_MANY_ACCOUNTS)
        # *before* is the row whose settings carry over. *into* is the row that
        # takes the consent BY ID, or None for a new row.
        before = same
        if not multi and not back:
            # The switch of one account: the first live row goes.
            before = live[0] if live else (same or (rows[0] if rows else None))
        into = same or before
        switch: Any = connections.ABSENT
        unticked: Any = connections.ABSENT
        if before is not None:
            # The row lock a PATCH and a sync take, so a switch that commits
            # during the callback is read here, and an in-flight sync of an
            # account that goes cannot add rows after the delete.
            held = await store.lock_by_id(db, org, before.id) or before
            switch = held.provider_meta.get(connections.META_PUSH_TASKS, connections.ABSENT)
            old = connections.account_id(held)
            if old == who.account_id:
                # CE-10e. The calendars the member unticked stay unticked across
                # a reconnect of the SAME account. Another account has other ids.
                unticked = held.provider_meta.get(
                    connections.META_CALENDARS_OFF, connections.ABSENT)
            elif not multi and (old or (into is not None and into.id != before.id)):
                await connections.disconnect_connection(db, org, held)
        elif multi and any(c.status != store.STATUS_DISCONNECTED for c in mine):
            switch = False  # D267: task blocks go to the first account only
        saved = None
        if into is not None:
            saved = await store.save_credential_by_id(
                db, org, into.id, cred, connected_by=me, scopes=cred.scopes)
        if saved is None:
            saved = await store.save_credential(
                db, org, prov.provider, OWNING_APP, cred, connected_by=me,
                scope_kind=store.SCOPE_MEMBER, member_email=me, scopes=cred.scopes)
        if switch is not connections.ABSENT:
            # ``save_credential`` REPLACES provider_meta. A member who switched the
            # write-out off must not get it back on by reconnecting. The value
            # goes to the COLUMN, never into ``cred`` (the sealed blob stringifies
            # it, and a token refresh would merge "False" back).
            await store.merge_provider_meta(
                db, org, saved.id, {connections.META_PUSH_TASKS: switch})
        if isinstance(unticked, str) and unticked:
            await store.merge_provider_meta(
                db, org, saved.id, {connections.META_CALENDARS_OFF: unticked})
    connect_cause.finished("calendar", provider, state)
    # The member may have picked another account at the provider than the one
    # that needs the reconnect. The return names that one (§8.1a point 5).
    still = "" if not multi else next(
        (a for c in live if c.id != saved.id and c.status == store.STATUS_NEEDS_RECONNECT
         and (a := connections.account_address(c))), "")
    tail = f"{RETURN_RECONNECT}{quote(still, safe='')}" if still else ""
    return RedirectResponse(f"{base}{RETURN_OK}{word}{tail}", status_code=302)


class CalendarTick(BaseModel):
    """One row of the tick list (CE-10e)."""

    model_config = ConfigDict(extra="forbid")
    id: str = Field(min_length=1, max_length=1024)
    on: StrictBool


class ConnectionSettings(BaseModel):
    """The member's settings of one calendar connection (CE-13d, CE-10e).

    Each field is optional. A body with neither is a 422."""

    model_config = ConfigDict(extra="forbid")
    push_tasks: StrictBool | None = None
    calendars: list[CalendarTick] | None = Field(default=None, max_length=50)


#: What the member is told when the write-out goes off. The events stay.
PUSH_OFF_NOTE = "Your tasks no longer go to this calendar. The events already there stay."


@router.patch("/calendar/connections/{connection_id}", dependencies=_ON)
async def update_connection(
    connection_id: str, body: ConnectionSettings, user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Switch the write-out of task blocks on or off for ONE connection.

    The member comes from the session, and the connection is found inside the
    member's own tenant session and filtered on the member, so nobody changes a
    colleague's switch. The row is locked, as a sync locks it, so the change waits
    for a token refresh or a pull in progress and the callback of a reconnect
    reads it. A push loop already in progress finishes its pass (at most 100
    writes) and then reads the switch. Turning it off deletes nothing."""
    org, me = _scope(user)
    cid = _connection_id(connection_id)
    if body.push_tasks is None and body.calendars is None:
        raise HTTPException(status_code=422, detail="nothing_to_change")
    async with _tenant_session() as db:
        await _own(db, org, me, cid)
        locked = await store.lock_by_id(db, org, cid)
        if locked is None or locked.status == store.STATUS_DISCONNECTED:
            raise HTTPException(status_code=404, detail="Connection not found.")
        meta: dict[str, Any] = {}
        if body.push_tasks is not None:
            meta[connections.META_PUSH_TASKS] = bool(body.push_tasks)
        if body.calendars is not None:
            meta[connections.META_CALENDARS_OFF] = _ticks(locked, body.calendars)
        await store.merge_provider_meta(db, org, cid, meta)
        conn = await store.get_by_id(db, org, cid)
        counts = await connections.entry_counts(db, org, [cid])
    if conn is None:
        raise HTTPException(status_code=404, detail="Connection not found.")
    out = connection_dict(conn, counts.get(cid, 0))
    if body.push_tasks is False:
        out["note"] = PUSH_OFF_NOTE
    return out


def _ticks(conn: store.Connection, ticks: list[CalendarTick]) -> str:
    """The new unticked set, as stored (CE-10e). Only an id of the stored list
    counts, so a body cannot plant a value. An id the body does not name keeps
    its state. The rows of an unticked calendar go at the next sync."""
    known = {c["id"] for c in connections.stored_calendars(conn) or ()}
    off = connections.calendars_off(conn) & known
    for tick in ticks:
        if tick.id not in known:
            raise HTTPException(status_code=422, detail="unknown_calendar")
        if tick.on:
            off.discard(tick.id)
        else:
            off.add(tick.id)
    return json.dumps(sorted(off))


@router.post("/calendar/connections/{connection_id}/sync", dependencies=_ON)
async def sync_now(
    connection_id: str, user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    org, me = _scope(user)
    cid = _connection_id(connection_id)
    async with _tenant_session() as db:
        conn = await _own(db, org, me, cid)
    factory = PROVIDERS.get(conn.provider)
    prov = factory() if factory else None
    if prov is None:
        raise HTTPException(status_code=503, detail="not_configured")
    outcome = await engine.sync_connection(org, cid, prov)
    status = outcome.status if outcome.status in (
        "ok", "needs_reconnect", "busy", "error") else "error"
    return {"status": status, "added": outcome.added, "updated": outcome.updated,
            "removed": outcome.removed}


@router.delete("/calendar/connections/{connection_id}", dependencies=_ON)
async def disconnect(
    connection_id: str, user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    org, me = _scope(user)
    cid = _connection_id(connection_id)
    async with _tenant_session() as db:
        await _own(db, org, me, cid)
        locked = await store.lock_by_id(db, org, cid)  # the lock a sync takes
        if locked is None:
            raise HTTPException(status_code=404, detail="Connection not found.")
        removed = await connections.disconnect_connection(db, org, locked)
    return {"disconnected": True, "removed_entries": removed}


# ── CE-19: answer an Outlook meeting (§8.4 rule 7) ─────────────────────────
#
# ⚠️ A reply reaches a real person. Dark behind ``CALENDAR_RSVP_ORGS``, and the
# flip is the owner's. Google has no scope of ours that changes an answer on the
# member's main calendar, so a Google meeting is answered in Google Calendar.


async def _require_rsvp(user: UserContext = Depends(get_current_user)) -> None:
    """404 while a flag is off, before the body is checked. Nothing is sent."""
    org = str(user.organization_id) if user.organization_id else None
    if not (events_enabled() and flags.rsvp_allowed(org, user.email)):
        raise HTTPException(status_code=404, detail="Not Found")


class AnswerIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    answer: Literal["accepted", "tentative", "declined"]


#: The synced Outlook copies of the meeting *entry* that are mine and that ask
#: ME for an answer (my attendee row, CE-18). *entry* is the copy on screen. The
#: copy with my seat may be in another account (CE-10i-4), so *entry* itself
#: needs no seat. It comes first when it has one. The org is bound too, beside RLS.
_ANSWERABLE_SQL = (
    "SELECT e.id, e.external_id, e.connection_id FROM calendar_entries s "
    "JOIN calendar_entries e ON e.organization_id = s.organization_id "
    f"AND e.owner_email = s.owner_email AND (e.id = s.id OR ({same_meeting('e', 's')})) "
    "JOIN calendar_entry_attendees a ON a.organization_id = e.organization_id "
    "AND a.entry_id = e.id AND a.member_email = :me "
    "WHERE s.organization_id = CAST(:org AS uuid) AND s.id = CAST(:entry AS uuid) "
    "AND s.owner_email = :me AND s.kind = 'external' AND s.status <> 'cancelled' "
    "AND e.kind = 'external' AND e.source = 'outlook' "
    "AND e.status <> 'cancelled' AND e.external_id IS NOT NULL "
    "AND e.connection_id IS NOT NULL "
    "ORDER BY (e.id = s.id) DESC, e.id")

_WRITE_SCOPE = "calendars.readwrite"

#: The meetings with an answer in flight in THIS worker, so a double press
#: sends one reply.
_answering: set[tuple[str, str, str]] = set()

#: How long an answer waits for the read that follows it. The web proxy stops
#: at 30 seconds, so a slow full read must not turn a sent answer into "unknown".
_READ_WAIT_S = 8.0
_reads: set[asyncio.Task[Any]] = set()


async def _answerable(
    db: Any, org: str, me: str, entry_id: str,
) -> tuple[Any, store.Connection]:
    """The Outlook copy that takes my answer, and its account. A copy on screen
    with my seat always takes it, so no answer goes out from an account that I
    did not see. Else the first copy with an account that can send it."""
    rows = (await db.execute(
        text(_ANSWERABLE_SQL), {"org": org, "me": me, "entry": entry_id})).fetchall()
    found = [(row, await _own(db, org, me, str(row.connection_id))) for row in rows]
    if not found:
        raise HTTPException(status_code=404, detail="Meeting not found.")
    if str(found[0][0].id) == entry_id:
        return found[0]
    return next((f for f in found if _can_answer(f[1])), found[0])


def _can_answer(conn: store.Connection) -> bool:
    return conn.status == store.STATUS_CONNECTED and _WRITE_SCOPE in {
        s.rsplit("/", 1)[-1].lower() for s in conn.scopes}


@router.post("/calendar/entries/{entry_id}/rsvp", dependencies=[Depends(_require_rsvp)])
async def answer_meeting(
    entry_id: str, body: AnswerIn, user: UserContext = Depends(get_current_user),
) -> dict[str, str]:
    """Accept, Maybe or Decline one Outlook meeting, this instance only.

    The answer goes to Microsoft first, with no database session open. Only
    then is it stored. A call whose result is not known stores nothing and is
    never sent a second time.
    """
    org, me = _scope(user)
    eid = _connection_id(entry_id)  # a bad id is the same 404
    async with _tenant_session() as db:
        row, conn = await _answerable(db, org, me, eid)
    # The seat and not the copy on screen, so two copies send one answer.
    key = (org, me, str(row.id))
    if key in _answering:
        raise HTTPException(status_code=409, detail="in_progress")
    _answering.add(key)
    try:
        return await _answer(org, me, row, conn, body.answer)
    finally:
        _answering.discard(key)


async def _answer(
    org: str, me: str, row: Any, conn: store.Connection, answer: str,
) -> dict[str, str]:
    cid = conn.id
    if conn.provider != ROWS["outlook"] or conn.status == store.STATUS_DISCONNECTED:
        raise HTTPException(status_code=404, detail="Meeting not found.")
    if not _can_answer(conn):
        raise HTTPException(status_code=409, detail="needs_reconnect")
    _, prov = _provider("outlook")
    try:
        cred = await connections.fresh_credential(org, conn, prov)
        if cred is None:
            raise HTTPException(status_code=409, detail="needs_reconnect")
        sent = await prov.respond(cred, row.external_id, answer)  # type: ignore[attr-defined]
    except NeedsReconnect as exc:
        await engine.mark_reconnect(
            org, cid, store.safe_error_code(exc.code or "unauthorized"))
        raise HTTPException(status_code=409, detail="needs_reconnect") from None
    except RsvpRefused as exc:
        raise HTTPException(status_code=409, detail=exc.code) from None
    except RsvpUnknown:
        raise HTTPException(status_code=502, detail="unknown") from None
    except ProviderError as exc:
        if exc.code == "not_found":
            raise HTTPException(status_code=409, detail="gone") from None
        if str(exc.code).startswith("rate_limited"):
            raise HTTPException(status_code=429, detail="busy") from None
        raise HTTPException(status_code=502, detail="refused") from None
    await _store_answer(org, me, str(row.id), conn, answer)
    # The title look (tentative) and a removed meeting change only by a read.
    # The read goes on after the wait, and the answer does not depend on it.
    task = asyncio.create_task(engine.sync_connection(org, cid, prov))
    _reads.add(task)
    task.add_done_callback(_reads.discard)
    await asyncio.wait({task}, timeout=_READ_WAIT_S)
    return {"status": sent, "answer": answer}


async def _store_answer(
    org: str, me: str, entry_id: str, conn: store.Connection, answer: str,
) -> None:
    """My answer on my seat (the CE-18 writer's own statement). Nothing is
    written after a disconnect or a change of account during the call."""
    key = connections.META_ACCOUNT_ID
    async with _tenant_session() as db:
        locked = await store.lock_by_id(db, org, conn.id)  # the lock a sync takes
        if (locked is None or locked.status != store.STATUS_CONNECTED
                or locked.provider_meta.get(key) != conn.provider_meta.get(key)):
            return
        held = (await db.execute(
            text(_ANSWERABLE_SQL), {"org": org, "me": me, "entry": entry_id})).fetchall()
        if entry_id not in {str(r.id) for r in held}:
            return  # this copy is gone, or it has no seat of mine now
        await db.execute(text(ANSWER_SQL), {
            "org": org, "entry": entry_id, "owner": me, "rsvp": answer})
