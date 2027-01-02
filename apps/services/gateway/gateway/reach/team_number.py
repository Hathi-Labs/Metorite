"""The linked WhatsApp number of a company and its own team (WN-10, D286).

Spec: ``project-docs/specs/team_chats.md`` §7.12.8. It lives in ``reach``, because
it opens its own sessions, and ``team_channels`` may not. The link service holds the
device and its own rules (``wa_group_trial/direct.go``). This module holds the
half of the gateway: who may get a message, and what the service answered.

**Who may get a message** (:func:`_recipient`). One read in the bound org, right
before each send. It gives a row only when each of these is true now:

* the member is active in that org,
* the member holds the current link of that phone, and the link came through
  the device that the org has now,
* the device is connected, and an admin turned "Send to the team" on for it,
* for a nudge that the member did not ask for: the member said yes, and no stop
  came later (``reach.consent``).

The phone of the send is the phone of that row. No caller can give another one.

**The path of a link never changes.** A link with ``device_jid`` uses that device. A
link with none uses the bot of Metorite (``whatsapp_channel``). With no healthy
number, a send answers ``number_not_ready`` and goes nowhere.

**One id, one send.** The id comes from the thing that is sent (:func:`send_id`),
so a repeat of one request has the same id, and the service refuses it.

Fences: ``tests/unit/test_wa_direct.py`` (database-free) and
``tests/unit/test_wa_direct_r8.py`` (R8, two orgs).
"""

from __future__ import annotations

import asyncio
import hashlib
from dataclasses import dataclass
from typing import Any

from acb_common import get_logger
from acb_common.db import bind_tenant, release_tenant, tenant_session
from sqlalchemy import text

from gateway.team_channels import wa_control, wa_link
from gateway.team_channels.flags import team_number_allowed

_log = get_logger("gateway.reach.team_number")

NOT_READY = "number_not_ready"
SENT = "sent"
UNSURE = "unsure"
#: The service did not run, so it surely sent nothing (WN-10b).
RETRY = "send_retry"

#: The refusals of the service that end by themselves, and the wait before the
#: next try. The gap of a nudge is 20 seconds in the service.
_WAITS = {"answer": (1.0, 3.0, 3.0, 5.0), "nudge": (5.0, 15.0, 20.0)}
_SOON = frozenset({"busy", "too_soon"})

#: How often the gateway sends the mode of a device that has just connected.
_MODE_WAITS = (0.0, 5.0, 30.0)

_NUMBER_SQL = """
SELECT device_jid, state,
       COALESCE(team_send_jid = device_jid, false) AS team
  FROM team_chat_wa_devices
 WHERE organization_id = CAST(:org AS uuid)
"""


def _recipient_sql() -> str:
    from gateway.reach.consent import yes_sql

    return f"""
SELECT l.wa_id
  FROM whatsapp_member_links l
  JOIN app_user u ON u.organization_id = l.organization_id
                 AND lower(u.email) = lower(l.member_email)
                 AND u.status = 'active'
  JOIN team_chat_wa_devices d ON d.organization_id = l.organization_id
                             AND d.device_jid = l.device_jid
                             AND d.team_send_jid = d.device_jid
                             AND d.state = 'connected'
 WHERE l.organization_id = CAST(:org AS uuid)
   AND lower(l.member_email) = lower(:m)
   AND l.wa_id = :wa
   AND l.status = 'active' AND l.is_current
   AND (NOT CAST(:needs_yes AS boolean) OR {yes_sql("l")})
"""


@dataclass(frozen=True)
class Number:
    """The number of one org. ``ready`` is True when a message can go now.
    The ``repr`` holds no number."""

    device_jid: str | None = None
    state: str = "none"
    team: bool = False

    @property
    def ready(self) -> bool:
        return self.team and self.state == "connected" and self.device_jid is not None

    @property
    def phone(self) -> str | None:
        """The digits of the number, for the ``wa.me`` link."""
        user = str(self.device_jid or "").partition("@")[0].partition(":")[0]
        return user if user.isdigit() else None

    def __repr__(self) -> str:
        return f"Number(state={self.state}, team={self.team})"


async def read(org: str, db: Any = None) -> Number:
    """The number of *org*. An org off the flag has none. A caller that holds a
    session of *org* gives it as *db*, because a second one beside it can use up
    the pool."""
    if not team_number_allowed(org):
        return Number()
    if db is None:
        async with tenant_session(org) as own:
            return await read(org, own)
    row = (await db.execute(text(_NUMBER_SQL), {"org": org})).mappings().first()
    if row is None:
        return Number()
    return Number(row["device_jid"], str(row["state"]), row["team"] is True)


def send_id(*parts: str) -> str:
    """The id of one message, as WhatsApp writes one. The same *parts* always
    give the same id."""
    digest = hashlib.sha256("\x1f".join(parts).encode("utf-8")).hexdigest()
    return "3EB0" + digest[:18].upper()


async def _recipient(org: str, member: str, wa_id: str, *, needs_yes: bool) -> bool:
    async with tenant_session(org) as db:
        row = (await db.execute(text(_recipient_sql()), {
            "org": org, "m": member, "wa": wa_id, "needs_yes": needs_yes})).first()
    return row is not None and row[0] == wa_id


async def send(org: str, member: str, wa_id: str, *, kind: str, message_id: str, body: str,
               needs_yes: bool = True) -> str:
    """Send one plain text to one member of *org*. Never raises.

    *kind* is ``nudge`` or ``answer``. It gives :data:`SENT`, :data:`UNSURE`
    (WhatsApp may have it, so nobody sends it again), or the code of a refusal.
    A refusal sent nothing. *needs_yes* is False only for an answer, and for a
    message that the member asked for now."""
    code = NOT_READY
    for wait in (*_WAITS[kind], None):
        # Look again before each try: a STOP can come in while this one waits, or
        # the flag can go off.
        if not team_number_allowed(org):
            return NOT_READY
        try:
            if not await _recipient(org, member, wa_id, needs_yes=needs_yes):
                return NOT_READY
        except Exception as exc:
            _log.warning("team_number.read_failed", error=type(exc).__name__)
            return "read_failed"
        code = await _ask(org, wa_id, kind, message_id, body)
        if code not in _SOON or wait is None:
            break
        await asyncio.sleep(wait)
    _log.info("team_number.send", kind=kind, code=code, organization_id=org)
    return code


async def _ask(org: str, wa_id: str, kind: str, message_id: str, body: str) -> str:
    token = bind_tenant(org)
    try:
        got = await wa_control.call("/v2/direct", {
            "to": wa_id, "id": message_id, "kind": kind, "text": body})
    except wa_control.ControlError as exc:
        if exc.unreached:
            return RETRY
        # No answer, or one that nobody can read: WhatsApp may have it.
        return UNSURE if exc.code in ("unavailable", "bad_answer") else NOT_READY
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        _log.warning("team_number.send_failed", error=type(exc).__name__)
        return UNSURE
    finally:
        release_tenant(token)
    if got.status == 200:
        return SENT
    code = str(got.body.get("error") or UNSURE)
    if code == "sent":
        # The service had this id before, so the message went, or it may have.
        return UNSURE
    if code not in ("not_connected", "off", "not_linked", "store"):
        return code
    # The service and the gateway do not agree. The code says who must act: for
    # `not_linked` the member links again.
    _log.warning("team_number.refused", code=code, organization_id=org)
    if code == "off":
        push_mode_soon(org)  # the switch is on here, so the service missed it
    return NOT_READY


# ── The mode of the device ──────────────────────────────────────────────────

_MODES: set[asyncio.Task[None]] = set()
#: One push at a time for one org, so the last one reads the newest switch.
_MODE_LOCKS: dict[str, asyncio.Lock] = {}


async def push_mode(org: str, waits: tuple[float, ...] = _MODE_WAITS) -> bool:
    """Tell the service the switch of the device of *org*. Never raises.

    The service keeps the mark in the store of the device. A device that did not
    run could not take it, so each ``connected`` sends it again. The gateway
    checks its own two switches before each send too, so a mark that is late
    opens nothing."""
    if not team_number_allowed(org):
        return False
    for wait in waits:
        if wait:
            await asyncio.sleep(wait)
        token = bind_tenant(org)
        try:
            async with _MODE_LOCKS.setdefault(org, asyncio.Lock()):
                number = await read(org)
                got = await wa_control.call("/v2/direct-mode", {"on": number.ready})
            if got.status == 200:
                return True
        except wa_control.ControlError as exc:
            _log.info("team_number.mode_refused", code=exc.code, organization_id=org)
        except Exception as exc:
            _log.warning("team_number.mode_failed", error=type(exc).__name__)
        finally:
            release_tenant(token)
    return False


def push_mode_soon(org: str) -> None:
    """:func:`push_mode` beside the caller. Off the flag it starts nothing."""
    if not team_number_allowed(org):
        return
    task = asyncio.get_running_loop().create_task(push_mode(org))
    _MODES.add(task)
    task.add_done_callback(_MODES.discard)


async def is_device(db: Any, device: str) -> bool:
    """True when *device* is the device of the bound org now, and its switch is on."""
    if not await wa_link.device_is(db, device):
        return False
    row = (await db.execute(text(
        "SELECT team_send_jid = device_jid FROM team_chat_wa_devices WHERE device_jid = :d"),
        {"d": device})).first()
    return row is not None and row[0] is True
