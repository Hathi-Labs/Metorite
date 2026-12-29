"""The press on **Join**: a person joins a company by its mail domain (SGN-4c).

Spec: ``project-docs/specs/signin_and_joining.md`` §3.2 and §4.4 (task 6946). The
route is ``POST /signin/join`` in ``signin.py``. This module holds the write and
the call of the Console door. The rules are in ``acb_auth.domain_join``.

The order of one press:

1. ``signin.py`` asks the landing. Only a person with a proved address, no row
   and no company on the Console goes on (``Landing.may_join``).
2. :func:`press` finds the company in the list of the server, and writes the
   ``invited`` member in ONE tenant transaction, through ``provision_member``.
3. After the commit: the two identity mirrors, then the Console door, once.
4. ``signin.py`` asks the landing again. The person holds an invited row now, so
   the seat step and the promotion of a sign-in do the rest.

🔴 **The first lock is the** ``organization`` **row.** The count of the last 24
hours is right only under it, and a purge takes the same lock first
(``_common.ORG_RULE_LOCKS``). An invite takes no lock on that row, so no cycle
can form with it.

🔴 **A doubt never says yes, and never says "request sent".**

Fences: ``tests/unit/test_domain_join_r8.py`` (R8),
``tests/unit/test_domain_join_route.py``, ``tests/unit/test_member_writers.py``.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from acb_auth import EffectiveAccess, UserContext, UserRole
from acb_auth.access import (
    companies_open_to_domain,
    domain_is_open,
    mirror_identity_membership,
    mirror_membership_status,
    repair_shadow_membership,
    request_to_join,
)
from acb_auth.console_resolve import CONSOLE_UNAVAILABLE, SEAT_WAITING
from acb_auth.domain_join import (
    JOINED_BY_DOMAIN,
    JOINS_A_DAY,
    barred_from_company,
    console_knows_company,
    joinable_address,
    joins_today,
    tell_console,
)
from acb_auth.landing import Landing, LandingCase
from acb_auth.public_mail import domain_of
from acb_common import get_logger
from fastapi import HTTPException
from gateway.db import tenant_session as _tenant_session
from gateway.routes.admin import _run_as
from gateway.routes.admin._common import (
    AddressHeld,
    find_member,
    invalidate_for,
    org_integration_rules,
    provision_member,
    write_admin_change,
)
from gateway.routes.admin.access_requests import close_request_of_joiner
from gateway.routes.admin.members import remove_member_rows
from sqlalchemy import text

_log = get_logger("gateway.signin_join")

#: The proof mode of each join (answer 2A). SGN-4f adds ``directory``.
PROOF_MODE = "verified_address"


class JoinWord(StrEnum):
    """What the person can do next. No word says WHY an admin must act, because
    the reason (removed, suspended, denied) is for the admins of the company."""

    #: The company is open for the person.
    OPEN = "open"
    #: A member, with no free seat, in a company with the waiting card (SGN-7).
    SEAT_WAITING = "seat-waiting"
    #: Ten people joined today. An admin of the company sees the request.
    REQUESTED = "requested"
    #: Only an admin of the company can help. A second try gives the same answer.
    ASK_ADMIN = "ask-admin"
    #: An outage. The same press can pass later.
    TRY_AGAIN = "try-again"
    #: The Console does not know the company yet. It is no fact about the person.
    NOT_READY = "not-ready"
    #: The company is not on the list of the server for this address.
    NOT_OPEN = "not-open"
    #: This sign-in holds no proof of the address.
    SIGN_IN_AGAIN = "sign-in-again"


@dataclass(frozen=True)
class Pressed:
    """The end of :func:`press`. ``word`` is None when the landing decides."""

    word: JoinWord | None = None
    #: Another request wrote the row first, such as a second press or an invite.
    raced: bool = False
    #: The company whose door said "already active". The next landing tells what
    #: that means: see :func:`settle`.
    already_active_in: str | None = None


def word_of(landing: Landing, *, raced: bool = False) -> JoinWord:
    """The word for the answer of a landing. An answer that it cannot place says
    "ask an admin", so nothing unknown reads as a yes or as "try again"."""
    if landing.case is LandingCase.OPEN and landing.admit:
        return JoinWord.OPEN
    if landing.case is LandingCase.UNPROVED:
        return JoinWord.SIGN_IN_AGAIN
    if landing.code == SEAT_WAITING:
        return JoinWord.SEAT_WAITING
    if landing.code == CONSOLE_UNAVAILABLE:
        return JoinWord.TRY_AGAIN
    if raced and landing.case is LandingCase.REFUSED:
        # The other request did not tell the Console yet.
        return JoinWord.TRY_AGAIN
    return JoinWord.ASK_ADMIN


def _joiner_context() -> UserContext:
    """The acting context of a join, for the rank check of ``provision_member``.

    No admin acts, so it names nobody: ``invited_by`` and ``assigned_by`` stay
    NULL. It holds ``*`` so that the rank check passes. It is safe because
    ``provision_member`` refuses each role but ``member`` for a join. It never
    leaves this module.
    """
    return UserContext(
        email=None,
        role=UserRole.EMPLOYEE,
        access=EffectiveAccess(roles=frozenset({"owner"}), role_granted=frozenset({"*"})),
    )


async def press(*, email: str, display_name: str, provider: str, company: str) -> Pressed:
    """Write the join of a person whom the landing let through. Never raises.

    Args:
        email: the address of the session, which the landing proved.
        display_name: a label from the identity provider.
        provider: the provider of the proof, for the audit row.
        company: the choice of the person. 🔴 It is request input, so it only
            picks one entry of the server's own list (contract R11, the second
            corollary). It is never used as an org id.
    """
    address = joinable_address(email)
    if address is None:
        _log.warning("signin_join.address_not_joinable")
        return Pressed(JoinWord.ASK_ADMIN)
    try:
        listed = await companies_open_to_domain(address)
        picked = [c["id"] for c in listed if c["id"] == company.strip().lower()]
        if not picked:
            return Pressed(JoinWord.NOT_OPEN)
        stopped = await _write(picked[0], address, display_name, provider)
    except AddressHeld:
        return await _held(picked[0], address, display_name)
    except HTTPException as exc:
        # Such as no `member` role in the company. A second try does not help.
        _log.error("signin_join.write_refused", status_code=exc.status_code)
        return Pressed(JoinWord.ASK_ADMIN)
    except Exception as exc:
        _log.error("signin_join.write_failed", error=str(exc)[:200])
        return Pressed(JoinWord.TRY_AGAIN)
    if stopped is JoinWord.REQUESTED:
        sent = await request_to_join(address, display_name, picked[0])
        return Pressed(JoinWord.REQUESTED if sent else JoinWord.ASK_ADMIN)
    if stopped is not None:
        return Pressed(stopped)
    return await _tell(picked[0], address, display_name)


async def _write(
    org_id: str, email: str, display_name: str, provider: str
) -> JoinWord | None:
    """The one transaction of a join. A word means that it wrote nothing."""
    async with _tenant_session(org_id) as db:
        # The first lock, before the count and before each other row.
        await org_integration_rules(db, org_id, lock="update")
        if not await domain_is_open(db, org_id, email):
            return JoinWord.NOT_OPEN
        if not await console_knows_company(db, org_id):
            _log.warning("signin_join.company_not_ready", org=org_id)
            return JoinWord.NOT_READY
        barred = await barred_from_company(db, org_id, email)
        if barred is not None:
            _log.warning("signin_join.barred", org=org_id, reason=barred)
            return JoinWord.ASK_ADMIN
        if await find_member(db, org_id, email) is not None:
            # Another press or an invite committed first. Look BEFORE the count:
            # the row of this person can be the tenth join, and then a member
            # would get a request in the queue.
            raise AddressHeld
        if await joins_today(db, org_id) >= JOINS_A_DAY:
            _log.warning("signin_join.limit", org=org_id)
            return JoinWord.REQUESTED
        await provision_member(
            db, org_id,
            email=email,
            display_name=display_name,
            roles=["member"],
            admin=_joiner_context(),
            status="invited",
            joined_by=JOINED_BY_DOMAIN,
        )
        await close_request_of_joiner(db, email)
        # In the transaction: the join and its record land together, or not.
        await write_admin_change(
            db, email, "org.member_joined_by_domain", f"user:{email}",
            proof_mode=PROOF_MODE, provider=provider, domain=domain_of(email))
    return None


async def _held(org_id: str, email: str, display_name: str) -> Pressed:
    """A row exists after all. This press wrote nothing, and the landing decides.

    The landing found no row, so the identity mirror of that row can be missing.
    Repair it, only for a live row of THIS company. Without it, the person reads
    the join screen at each sign-in and never gets in.
    """
    await repair_shadow_membership(email=email, org_id=org_id, display_name=display_name)
    invalidate_for(email)
    _log.info("signin_join.address_held", org=org_id)
    return Pressed(raced=True)


async def _tell(org_id: str, email: str, display_name: str) -> Pressed:
    """After the commit: the mirrors, as an invite does, and then the Console."""
    await mirror_identity_membership(
        email=email, display_name=display_name, org_id=org_id, status="invited")
    await mirror_membership_status(email=email, org_id=org_id, status="invited")
    invalidate_for(email)
    told = await tell_console(org_id, email)
    _log.info("signin_join.told", org=org_id, outcome=told.outcome, reason=told.reason)
    if told.outcome == "added" or (told.outcome == "already" and told.status == "invited"):
        return Pressed()
    if told.outcome == "unavailable":
        # The row stays `invited`, and a later sign-in finishes the join
        # (`domain_join.finish_join`). There is no second call here.
        if told.reason == "unwired":
            # Only a dev box gets here: the landing refuses each other one.
            return Pressed()
        if told.reason == "unknown_org":
            return Pressed(JoinWord.NOT_READY)
        if told.reason == "no_answer":
            return Pressed(JoinWord.TRY_AGAIN)
        # A setting of this box, or an answer that nobody can read.
        return Pressed(JoinWord.ASK_ADMIN)
    if told.outcome == "already" and told.status == "active":
        return Pressed(already_active_in=org_id)
    if told.reason != "org_locked":
        # An admin took the mailbox out on the Console.
        await _take_back(org_id, email, told.reason or f"console_{told.status}")
    return Pressed(JoinWord.ASK_ADMIN)


async def settle(pressed: Pressed, after: Landing, email: str) -> JoinWord:
    """The word for a press that needed a second landing.

    "Already active" from the door has two meanings, and only the landing tells
    them apart. The first landing found no company on the Console.

    * The Console lists the person NOW: a sign-in in another tab finished this
      join first. The landing gives the word, and the row stays.
    * The Console still lists nobody: the door found an old row, of a person whom
      an admin purged while the Console did not hear. That is never a yes, so the
      row goes back.
    """
    if pressed.already_active_in is not None and after.unlisted:
        await _take_back(
            pressed.already_active_in, joinable_address(email) or email, "console_active")
        return JoinWord.ASK_ADMIN
    return word_of(after, raced=pressed.raced)


async def _take_back(org_id: str, email: str, reason: str) -> None:
    """Remove the invited row again, so that only an admin lets the person in.

    An invited row would let the next sign-in open the company, because the
    Console already lists the person. It uses the ONE removal body, so the row
    stays as ``removed`` and an admin sees it.
    """
    try:
        async with _tenant_session(org_id) as db:
            await org_integration_rules(db, org_id, lock="update")
            # The install lock comes before the member row, as in each admin
            # writer. The other order can deadlock with an admin act.
            await _run_as.end_lost_run_as(db, member=email, actor_email=None)
            # Lock the row before its status is read. The promotion of a sign-in
            # takes no lock on the company, and an active member must stay.
            await db.execute(text(
                "SELECT 1 FROM app_user WHERE organization_id = CAST(:org AS uuid) "
                "AND lower(email) = lower(:email) FOR UPDATE"),
                {"org": org_id, "email": email})
            member = await find_member(db, org_id, email)
            if member is None or member["status"] != "invited":
                return
            await remove_member_rows(db, org_id, member, actor_email=None)
            await write_admin_change(
                db, email, "org.domain_join_taken_back", f"user:{email}", reason=reason)
        await mirror_membership_status(email=email, org_id=org_id, status="removed")
    except Exception as exc:
        _log.error("signin_join.take_back_failed", org=org_id, error=str(exc)[:200])
    finally:
        invalidate_for(email)
